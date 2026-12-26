"""xBetterEverydayx - publishing pipeline for the Composio workbench (v2.2, 26/11-2026: three slots, evening Reel).

The scheduled tasks load this file, prompts/renderer_inline.py and scripts/xbe_reel.py from this repo at a PINNED
commit, check them against a SHA-256 in the task prompt, and exec them in the workbench. The model only writes the
text; everything deterministic runs here, in code:

    prepare(slot)            -> guard + history; returns whether to stop and the last 30 posts (short form)
    publish(content, slot)   -> guard again, render + quality control, upload, Instagram, verify, Facebook,
                                Pinterest (early + midday; the early run also posts the day's product pin)
    finish(slot)             -> Reels only: continue a Reel that publish() left at "processing"/"facebook_pending"
                                (after Facebook: cover pin, YouTube Short, TikTok via Metricool)

The evening slot is a Reel (Simon 26/11-2026): the quote as a 9:16 video with sound made by the system
(scripts/xbe_reel.py). Video takes Instagram 30-120 s to process and a workbench cell may run 180 s at most, so a
Reel is a small state machine: publish() renders, uploads and creates the container, then goes as far as it can in
~150 s; finish() carries on from the saved state. Each step runs at most once: before publishing it checks whether
the Reel already went out (a call that was cut off), and Facebook gets no blind retry for a video.

Why: the old prompts made the model copy ~15 KB of renderer code and drive ~18 tool calls per post
(~1.5 USD per run at list price). Now a run needs ~4-6 calls, and the safety rules are enforced by code,
not by the model's judgement:
  * publish only inside the slot window (early 07:00, midday 13:00, evening 20:00 - each +2 h, Copenhagen);
  * never if this slot already has a post today, or anything was posted in the last 3 hours;
  * never if quality control fails;
  * exactly one Instagram publish call - after an error it checks whether the post went out before it
    retries once;
  * Facebook only after a verified Instagram post, also checked before a retry;
  * dry_run=True renders and uploads, but never writes to Instagram or Facebook (and ignores the window).

Needs (from the workbench / renderer_inline.py): run_composio_tool, upload_local_file, render,
full_caption, history_from_captions.
"""
import base64
import contextlib
import datetime as _dt
import hashlib
import html
import io
import json
import os
import re
import shutil
import time

import requests

IG_ACCOUNT = "instagram_otto-dane"
IG_USER_ID = "30053245364263763"
FB_ACCOUNT = "facebook_stoff-riksha"
FB_PAGE_ID = "1033703049835931"  # Page "XBetterEverydayx" - never post anywhere else
FB_IMAGE_POSTS = False  # Simon 15/12-2026: Facebook gets the evening Reel only - no images or carousels
# Products that a caption may point to with "... Link in bio." - on Facebook that line gets the real link.
PRODUCTS = {
    "circle audit": "https://xbettereverydayx.gumroad.com/l/wzidk",
    "discipline reset": "https://xbettereverydayx.gumroad.com/l/discipline-reset",  # live 27/11-2026 (Dispatch)
}
# Pinterest (Simon 28/11-2026): the early quote and the first slide of the midday carousel go out as pins after a
# verified Instagram post, and the early run adds one product pin a day (assets/pins/, 24 pins, each posted once).
# The Reel follows later. Pinterest is a search engine for buyers, so the pins link to Etsy.
PIN_ACCOUNT = "pinterest_fand-whiles"
PIN_BOARDS = {"quotes": "1040964970061175775",    # Discipline & Self-Improvement
              "products": "1040964970061175774",  # Habit Trackers & Printables
              "nozero": "1040964970061175777"}    # No Zero Days
ETSY = {
    "discipline reset": "https://www.etsy.com/listing/4627520403/30-day-discipline-challenge-workbook",
    "no zero days": "https://www.etsy.com/listing/4627644079/no-zero-days-365-day-habit-tracker",
    "2027 habit tracker": "https://www.etsy.com/listing/4627644951/2027-habit-tracker-printable-monthly",
    "2027 weekly planner": "https://www.etsy.com/listing/4631581098",   # live 3/12-2026
    "2027 goal workbook": "https://www.etsy.com/listing/4631580833",
    "2027 bundle": "https://www.etsy.com/listing/4631586767",
}
PIN_SLOTS = ("early", "midday")
# The evening Reel also goes to YouTube Shorts and, through Metricool (an approved TikTok app), to TikTok (Simon
# 28/11-2026), and its cover is pinned. Metricool's free plan allows ~20 scheduled posts a month, so TikTok gets
# every other day until Simon decides on a paid plan.
YT_ACCOUNT = "youtube_pelon-slite"
MC_ACCOUNT = "metricool_mcp_slummy-offing"
MC_BRAND = "8426615"
TIKTOK_EVERY_OTHER_DAY = True
REEL_STEPS_AFTER_IG = ("facebook", "pinterest", "youtube", "tiktok")
# Simon 5/12-2026: the 07 quote and the 13 carousel go to YouTube too, as Shorts (the quote animated like the Reel,
# the carousel as a slideshow). publish() saves what short() needs; short() runs in its own cell, once.
SHORT_SLOTS = ("early", "midday")
# YouTube's upload quota (Composio's shared project) resets at midnight Pacific = 09:00 Copenhagen. At 07:00 it is
# often used up (429 RESOURCE_EXHAUSTED, 16-17/12-2026), so the 07:00 Short is uploaded by the 13:00 run instead.
YT_QUOTA_RESET_HOUR = 10  # Copenhagen hour from which an upload is safe (09:00 + margin)
# The shared quota is often used up again by the evening (22, 23 and 25/12-2026: the 20:00 Reel never reached
# YouTube). A failed evening upload is "deferred": the next 13:00 run uploads it from the Instagram Reel, at most
# REEL_CATCHUP_MAX a run, and never when the channel's public feed already has a video with that title.
YT_CHANNEL_ID = "UCIESZZxbsjDJnseIhfswVaQ"
REEL_CATCHUP_FROM = _dt.date(2026, 12, 22)
REEL_CATCHUP_DAYS = 5
REEL_CATCHUP_MAX = 2
SHORT_DIR = "/tmp/xbe_short"
# AI is disclosed only where the platform requires it (Etsy, KDP) - Simon 28/11-2026. Our posts are code-rendered
# text graphics, not realistic AI media, so pins, Shorts and TikToks carry no AI label.
PRODUCT_PINS_START = _dt.date(2026, 11, 29)  # day 0 posts PRODUCT_PINS[0]; after the last one: no more product pins
_RS = ("Printable 30-day self-discipline workbook: one hard thing a day, a daily check-in, weekly reflections and a "
       "No Zero Days tracker. Instant PDF download in US Letter and A4. Print it or fill it in on your tablet.")
_NZD = ("Undated 365-day habit tracker: pick one daily non-negotiable and log it every night for a year. Monthly logs, "
        "a 365-box year grid, streak log and quarterly reviews. Instant PDF download in US Letter and A4.")
_HT = ("Dated 2027 monthly habit tracker: every month of 2027 on one page with room for 10 habits, plus monthly "
       "reviews and a year calendar. Instant PDF download in US Letter and A4. Start the new year with a plan.")
_WP = ("Dated 2027 weekly planner, Monday start: one page per week with three priorities, daily habit boxes and a "
       "weekly review, plus quarterly goal pages. Instant PDF download in US Letter and A4.")
_GW = ("2027 goal setting workbook: look back at 2026, rate six areas of your life, pick three goals and turn each into "
       "a daily action, plus a 12-week sprint and quarterly check-ins. Instant PDF download in US Letter and A4.")
_BD = ("The 2027 Discipline Bundle: weekly planner, goal workbook, habit tracker, No Zero Days tracker and the 30-Day "
       "Discipline Reset in one download. 146 printable pages in US Letter and A4.")
# file, sha256 (the image is checked like the code), board, Etsy listing, title, description. Interleaved by product.
PRODUCT_PINS = [
    ("pin_rs_1.jpg", "2365862887a17c9d4a0cdd37d7aae739564d9f40ebd8edf11fe5ad7b56b624eb", "products", "discipline reset",
     "The 30-Day Discipline Reset: Printable Self-Discipline Workbook", _RS),
    ("pin_ht_1.jpg", "d0904e8a5c87a24c453f3b2901e71ec4166ccdae04bf7099e10b7d6311dbbe65", "products", "2027 habit tracker",
     "2027 Habit Tracker Printable: Monthly Habit Tracker PDF, January to December", _HT),
    ("pin_nzd_1.jpg", "419c0fd7cb7e8088da4532ab99d6839302ebae3fbd59cfdd0fca69f3debb2c82", "products", "no zero days",
     "No Zero Days: Printable 365-Day Habit Tracker, Undated", _NZD),
    ("pin_rs_2.jpg", "9b9d041eded7c6373bec8602c8f97e4f149cecb38245bf874b4b7cc79111a932", "quotes", "discipline reset",
     "Motivation fades. Proof doesn't. A 30-day discipline challenge you can print", _RS),
    ("pin_ht_2.jpg", "2a69c166e7f112c8b68cd01d30fae5b9b2de27ad50852a0a8d1415e1e8b3efd7", "products", "2027 habit tracker",
     "What gets tracked gets done: 2027 habit tracker printable", _HT),
    ("pin_nzd_2.jpg", "27d43a5040fa6314173c4af1cbab6b0f46c713d62f90ac2de3e46ecfe97f5467", "nozero", "no zero days",
     "Stop starting over: track one habit for a year, never a zero day", _NZD),
    ("pin_rs_3.jpg", "c20abb96265aa3920667f615427a508e6f931ec85eb5e15a864be7d74dffef7a", "products", "discipline reset",
     "What's inside the 30-Day Discipline Reset workbook", _RS),
    ("pin_ht_3.jpg", "cfa368e617fde814dc7dd2d806b2972e00cce90aa031b8b8c2a8c9a5f538f77a", "products", "2027 habit tracker",
     "What's inside the 2027 Habit Tracker: 12 dated monthly trackers", _HT),
    ("pin_nzd_3.jpg", "eec87a0b3e196a2bc1ee759949eff57d79ddf2f1a3510332d0c2d6a1e61afa8b", "nozero", "no zero days",
     "What's inside the No Zero Days 365-day tracker", _NZD),
    ("pin_rs_4.jpg", "35996993e5cd68bc609fafd5087cb55fac142fcd638da515577a40915d479dc8", "products", "discipline reset",
     "One challenge a day for 30 days: printable discipline workbook", _RS),
    ("pin_ht_4.jpg", "00b8f93f3e4e42dd2d04381e9736c2493cae53cd58624ed7f5582c2a471938c8", "products", "2027 habit tracker",
     "Every month of 2027 on one page: printable habit tracker", _HT),
    ("pin_nzd_4.jpg", "ccedc5d3541c6d63dbb1aab65df85494cd023b0492863aded59403c4b669e524", "nozero", "no zero days",
     "One line a day: the simplest habit tracker for a whole year", _NZD),
    # New Year products (live 3/12-2026), from 11/12
    ("pin_bd_1.jpg", "e16066824e045794cf7701414f8a307441d602ef32acf60f6e12e94df5ededc6", "products", "2027 bundle",
     "The 2027 Discipline Bundle: 5 printable planners and trackers in one", _BD),
    ("pin_wp_1.jpg", "b57f23f549629dd26ba3babd7dde3be22ba770378b1aab83cce6792219820300", "products", "2027 weekly planner",
     "2027 Weekly Planner Printable: dated, Monday start, minimalist black", _WP),
    ("pin_gw_1.jpg", "b23b81fd7be56ed58cfe10ccf8bfd58619e3464b80b829921d89337d6525b4bd", "products", "2027 goal workbook",
     "2027 Goal Setting Workbook: plan your new year in one evening", _GW),
    ("pin_bd_2.jpg", "577e3bf708a64d4cb9d3f2efc32703248e615f6cb202813a4debcd854d240763", "nozero", "2027 bundle",
     "5 tools, 1 system, no zero days: the 2027 planner bundle", _BD),
    ("pin_wp_2.jpg", "cc1ce5ff9c963335bdeadc1fba5a8f2189ae0f13e624848b51ef00c04c42ca24", "quotes", "2027 weekly planner",
     "Plan the week, win the day: 2027 weekly planner printable", _WP),
    ("pin_gw_2.jpg", "fe0c56e7be3dda83f2d8eff9834c730c96e173c0a22e68f33fe5392a939cf94a", "quotes", "2027 goal workbook",
     "Fewer goals, higher standard: the 2027 goal workbook", _GW),
    ("pin_bd_3.jpg", "a3b8c0669775eea787849e64ef15bb28bf57a3d01b1a0e0a705dd7c9912e0225", "products", "2027 bundle",
     "What's inside the 2027 Discipline Bundle", _BD),
    ("pin_wp_3.jpg", "7a1d76a4d77b3c0243844738d884bee78275b1f7e6b5b7d9ea41f159f69d5c39", "products", "2027 weekly planner",
     "What's inside the 2027 Weekly Planner: 53 dated weeks", _WP),
    ("pin_gw_3.jpg", "9a9fb8e06a892afb26520d8ad7143a88aa6ceedddd09b93313cd2a8d6666e158", "products", "2027 goal workbook",
     "What's inside the 2027 Goal Workbook", _GW),
    ("pin_bd_4.jpg", "b5c9a8a87351f62b367c408416b2dda38e7aeb0b43012a32ba832d37daa35485", "products", "2027 bundle",
     "Plan the year, never zero: printable 2027 planner set", _BD),
    ("pin_wp_4.jpg", "a2150a35fda04249b978ca3e9f564589b0be1fc618f844ae15a68c5c7aee6732", "products", "2027 weekly planner",
     "One week per page: printable 2027 weekly planner", _WP),
    ("pin_gw_4.jpg", "d7279a3ab1d0319c5263c9d41aa729adbdd69593b3cd161b92335e1309067efc", "products", "2027 goal workbook",
     "Three goals, not ten: printable 2027 goal planner", _GW),
]
# New Year pins (marketing plan point E, approved by Simon 9/12-2026): from 12/12 two product pins a day - the early
# and the midday run - until 15/1: first the product pins not yet posted, then 60 New Year pins (10 per product,
# assets/pins/pin_ny_*), alternating products. Titles carry the New Year search words.
_NY = " Made for New Year's goals and a fresh start in 2027."
NY_PINS = [
    ("pin_ny_rs_01.jpg", "5199eb1f3c7bf152006c5aa5d45c9489bfdd43c5fe45fb5b94f9a48cca08feb6", "products", "discipline reset",
     "New Year Discipline Challenge: 30-Day Printable Self-Discipline Workbook", _RS + _NY),
    ("pin_ny_nzd_01.jpg", "b4498ee8dbf4a991629dc854a1812fe93707ab9bae3546415857115892a36a08", "nozero", "no zero days",
     "2027 New Year Goal: Never Have a Zero Day - Printable 365-Day Habit Tracker", _NZD + _NY),
    ("pin_ny_ht_01.jpg", "e9488e06b4cd04dccbcf02c50c5f68e7459adb2fcf66612aaa88c38940e5b537", "products", "2027 habit tracker",
     "2027 Habit Tracker Printable: Monthly Habit Tracker PDF January to December", _HT + _NY),
    ("pin_ny_wp_01.jpg", "cbc4ab8d5ea565bb6101a81f5e4d0f5ad81dd602fd250c0a588ed74eabc40a4c", "products", "2027 weekly planner",
     "2027 Weekly Planner Printable: Dated, Monday Start, Minimalist Black", _WP + _NY),
    ("pin_ny_gw_01.jpg", "59beee17505d89d99c2041d886efeaa0a26da124e53190baf6c8dd0adfef8c6f", "products", "2027 goal workbook",
     "2027 Goal Setting Workbook Printable: Plan Your New Year in One Evening", _GW + _NY),
    ("pin_ny_bd_01.jpg", "f8667129b7fb2d0ba32e78b8dcaf9a74790e062f6998b450e1432dd08a702ff6", "products", "2027 bundle",
     "2027 Planner Bundle Printable: Weekly Planner, Goal Workbook, Habit Tracker", _BD + _NY),
    ("pin_ny_rs_02.jpg", "7f78359c5056407b329980d6ada6b7391f2b563b8c43ea3f968641dfa601cbf7", "products", "discipline reset",
     "30-Day Reset Printable: Start Your New Year Discipline Challenge Today", _RS + _NY),
    ("pin_ny_nzd_02.jpg", "648134f0896345ff475fe25c8d4101ea9c675ead4915a51c70db6443d8149637", "nozero", "no zero days",
     "No Zero Days 365-Day Habit Tracker Printable, Undated, Start Any Day", _NZD + _NY),
    ("pin_ny_ht_02.jpg", "c7384628a298eb28dbe9fff8ad7530975cf30551d45876461c76fcb8b98b0449", "products", "2027 habit tracker",
     "Dated 2027 Monthly Habit Tracker Printable, Minimalist Black and White", _HT + _NY),
    ("pin_ny_wp_02.jpg", "d03858152cb5cfafacf305d9bc89fe29b409827d99847a24020240d1f07a97d3", "products", "2027 weekly planner",
     "Minimalist 2027 Weekly Planner: Three Priorities a Week Printable PDF", _WP + _NY),
    ("pin_ny_gw_02.jpg", "125d025acd7681c52c1130ce6dc3ff933bea4f6cc7b2d571527bb2d816ddf452", "products", "2027 goal workbook",
     "New Year Goal Planner 2027: Three Goals Worksheet Printable PDF", _GW + _NY),
    ("pin_ny_bd_02.jpg", "5cd68fbffa21123fba2f1ce5ca76241a84b71ea17d147d71883ab01efcd8ba97", "products", "2027 bundle",
     "2027 Discipline Planner Bundle: 5 Printables for Goals and Habits", _BD + _NY),
    ("pin_ny_rs_03.jpg", "2d6d839889f631509b397a2aaa053c15efc12957d799662926fcfaf9a7e8cd79", "products", "discipline reset",
     "Beat New Year's Resolution Burnout: 30-Day Discipline Workbook PDF", _RS + _NY),
    ("pin_ny_nzd_03.jpg", "81aed7a445011a11d87a2e071c1d5d792279d13327a5c9554e3c485cc79f6b20", "nozero", "no zero days",
     "Simple Daily Habit Tracker Printable: One Line a Day for 365 Days", _NZD + _NY),
    ("pin_ny_ht_03.jpg", "9b4ba754a482b6b3d290acc50791dc06db596c34d367ae6f8c9231b3deec72bd", "products", "2027 habit tracker",
     "New Year Habit Tracker 2027: Monthly Review and Habit Planner Printable", _HT + _NY),
    ("pin_ny_wp_03.jpg", "bfc0c124c958d43c624616a8a78e805b5997aa87523a32e783c501a01d98cd64", "products", "2027 weekly planner",
     "Dated 2027 Weekly Planner Printable with Habit Boxes and Weekly Review", _WP + _NY),
    ("pin_ny_gw_03.jpg", "5b377d8f34cad28e5976b77dace15db2f43893ff0679b221982b1017a78a475e", "products", "2027 goal workbook",
     "2026 Year in Review and 2027 Goal Setting Worksheet Printable", _GW + _NY),
    ("pin_ny_bd_03.jpg", "2bdef4bff60881f053cc3775ca50cce19bbbf8ecf3b3ddcc5f082a56e3d7a862", "products", "2027 bundle",
     "New Year Printable Bundle 2027: Goal Setting, Planner and Trackers", _BD + _NY),
    ("pin_ny_rs_04.jpg", "4f2061ae8eb37df28a91ea5fe281e7c00749a1f7f1855be9a6d599f5ba57320e", "products", "discipline reset",
     "Start 2027 Disciplined: Printable 30-Day Self-Improvement Challenge", _RS + _NY),
    ("pin_ny_nzd_04.jpg", "fd32339145708a1684eeb6f0159bef21e7082ed18cf85cd17c4c26458ea0fe47", "nozero", "no zero days",
     "Keep Your New Year's Resolution: Printable 365-Day Streak Tracker", _NZD + _NY),
    ("pin_ny_ht_04.jpg", "1cfd3adf79655b15c0b249e6d8a47dc9d91b536189bced3be097719c4cc2d16a", "products", "2027 habit tracker",
     "What Gets Tracked Gets Done: 2027 Habit Tracker Printable PDF", _HT + _NY),
    ("pin_ny_wp_04.jpg", "c0b04abc42ef987f81a7f43d152ce87446d7b4ab1b2dc1649eabdc785d9cf148", "products", "2027 weekly planner",
     "2027 Weekly Planner with Quarterly Goals: Printable Agenda US Letter A4", _WP + _NY),
    ("pin_ny_gw_04.jpg", "2698a3993463896edd1ffa3382fec0a4b023fd68e8efeee473d1235436a9c248", "products", "2027 goal workbook",
     "Make 2027 Different: Printable Goal Workbook and Vision Worksheet", _GW + _NY),
    ("pin_ny_bd_04.jpg", "ed8fa6f20a61281b0e05fc9437f836d5b9e181a725121d9e3b9f0a5771a213be", "products", "2027 bundle",
     "Self Discipline Kit Printable: 2027 Planner Bundle PDF", _BD + _NY),
    ("pin_ny_rs_05.jpg", "b9d03a8397c27b60407c116fcbb85ab96c91477ce0ba09fc48f5a7346dc87cc7", "products", "discipline reset",
     "One Hard Thing a Day: Printable 30-Day Discipline Challenge for Men", _RS + _NY),
    ("pin_ny_nzd_05.jpg", "7cccf82a29e41bf23c069a3543567ceb40b4d5b5c5b8c252f8beab83ec176622", "nozero", "no zero days",
     "365-Day Habit Tracker Printable: Year at a Glance Streak Log PDF", _NZD + _NY),
    ("pin_ny_ht_05.jpg", "1b9ccfe185447e90fb21756e30aa5882d5b089f43ea9d92c1d6f7798b36c1569", "products", "2027 habit tracker",
     "2027 Habit Tracker Printable for New Year's Goals, US Letter and A4", _HT + _NY),
    ("pin_ny_wp_05.jpg", "31d24e790cc1363c6d68514eb0aca2dc7d368c3919ba75c8778e6d6d6dcc7c83", "products", "2027 weekly planner",
     "New Year Planner 2027: Printable Weekly Planner for Goals and Habits", _WP + _NY),
    ("pin_ny_gw_05.jpg", "e8765a53058daee9d13d09c290e954d87029a0ac4d53baf799db961d3812298c", "products", "2027 goal workbook",
     "New Year's Resolution Planner: 2027 Goal Workbook with If-Then Plans", _GW + _NY),
    ("pin_ny_bd_05.jpg", "cef2fadbe068b0af93954d41c05a9e8a5cd885e049ca217b2cd0045a9c7de1d8", "products", "2027 bundle",
     "New Year Starter Kit 2027: Printable Planner and Habit Tracker Bundle", _BD + _NY),
    ("pin_ny_rs_06.jpg", "42e7a0ec71af6586b0c582f51e891b0aa8a7ef0a5d799ab5ae0339014d945d24", "products", "discipline reset",
     "January Reset Workbook: 30-Day Self-Discipline Journal Printable", _RS + _NY),
    ("pin_ny_nzd_06.jpg", "ff3606682f0f6d17eed4ccf43f13610f09cb4720c3449c1409d42cbcb29749a9", "nozero", "no zero days",
     "Year Long Habit Tracker Printable for a Fresh Start in 2027", _NZD + _NY),
    ("pin_ny_ht_06.jpg", "aeb034fa3ead951be835bc8975b7496a15a6e6d75644a30e441b6cc55cf2987a", "products", "2027 habit tracker",
     "Monthly Habit Tracker 2027: Fill a Box Every Night - Printable PDF", _HT + _NY),
    ("pin_ny_wp_06.jpg", "28c6e7b5051debae0e36927b9d1038f332aa223b8f39dfc3dae97e6dacc519f3", "products", "2027 weekly planner",
     "Weekly Planner 2027 Printable for Men: Black Minimalist Design", _WP + _NY),
    ("pin_ny_gw_06.jpg", "5738faab727e4c7a6de8f856f249fe83ba22514c9df41187407a26898c55ee5c", "products", "2027 goal workbook",
     "Life Audit Worksheet 2027: Rate Your Life and Set Goals - Printable", _GW + _NY),
    ("pin_ny_bd_06.jpg", "8abad9146f13297790d66a40635645719afd67a5834b6b55a0ebff3b9b1a93be", "products", "2027 bundle",
     "Gift for Him: 2027 Printable Planner Bundle for Goals and Discipline", _BD + _NY),
    ("pin_ny_rs_07.jpg", "d3a8175c8f1e9924c4293afa4bdf77c3a31ee051013f5b7f4f8bc0128a30e2e6", "products", "discipline reset",
     "Stop Starting Over: 30-Day Habit and Discipline Workbook PDF", _RS + _NY),
    ("pin_ny_nzd_07.jpg", "9f162db2a3142dcfdcce1ad499b0d575f736a51ab44028697f7ee02ff0b5b9ee", "nozero", "no zero days",
     "Never Break the Chain: Undated Daily Habit Tracker Printable PDF", _NZD + _NY),
    ("pin_ny_ht_07.jpg", "7c240460d088463b75e322c6ebc61cf0324cf0959494438cc65f9dbbda62cd2e", "products", "2027 habit tracker",
     "2027 Routine Tracker Printable: Build Better Habits Month by Month", _HT + _NY),
    ("pin_ny_wp_07.jpg", "ef948f8520ff302ab2d870bfeab4d57f535c86144cdf3d58375de1cf35da41c6", "products", "2027 weekly planner",
     "Productivity Planner 2027: Weekly Priorities and Habit Tracker Printable", _WP + _NY),
    ("pin_ny_gw_07.jpg", "751e0be204f12d8fafea40332d74d1a1687057d33bf4068f044cbc52136f383b", "products", "2027 goal workbook",
     "12-Week Goal Sprint Printable: 2027 Goal Setting Workbook PDF", _GW + _NY),
    ("pin_ny_bd_07.jpg", "5375284a23df46c26aec7acd2151bd9e48adb0e5b907e5db5523d821b93d847f", "products", "2027 bundle",
     "2027 Goal Setting and Weekly Planning Bundle Printable PDF", _BD + _NY),
    ("pin_ny_rs_08.jpg", "48bafb25cb773c816f602c103688fafdafc81784644f57c39eb9fe4de878372b", "products", "discipline reset",
     "Gift for Him: Printable 30-Day Discipline Challenge Workbook", _RS + _NY),
    ("pin_ny_nzd_08.jpg", "c92df157e4fca2b85b84226e12a835c809764e30972772fec21ff59171d2eded", "nozero", "no zero days",
     "Daily Discipline Log Printable: Track Your Year in 365 Boxes", _NZD + _NY),
    ("pin_ny_ht_08.jpg", "7513a7e7e72286911dd2108e2d4ea11d803bcbf8e5fa524ed846ecb1ba3b33f2", "products", "2027 habit tracker",
     "Habits That Stick: 2027 Monthly Habit Tracker with Review Pages", _HT + _NY),
    ("pin_ny_wp_08.jpg", "288c90b4fe9f30c650f49118c5bb6bd3310deb3e0092129d1900719c3a20bb3c", "products", "2027 weekly planner",
     "Simple 2027 Weekly Planner Printable That You'll Actually Use", _WP + _NY),
    ("pin_ny_gw_08.jpg", "6ad1456ba69640dcbfcb64a2878d7b870d37c6a3924c5a05081b7dffe3ff0d16", "products", "2027 goal workbook",
     "Vision Worksheet 2027: Decide Who You'll Be by December - Printable", _GW + _NY),
    ("pin_ny_bd_08.jpg", "47cb54dcdf28b78e402d749624ccfb77c8e4c860acc059111a5c051f404ade4e", "products", "2027 bundle",
     "Printable 2027 Planner Set: Everything to Start the Year with a Plan", _BD + _NY),
    ("pin_ny_rs_09.jpg", "ed420a728b2b59a417e3ee10ff14ff69bea94be1a712a4ba5561c26e9b6dff4c", "products", "discipline reset",
     "Self-Discipline Journal Printable: 30 Daily Challenges and Tracker", _RS + _NY),
    ("pin_ny_nzd_09.jpg", "9ffc4b4a0ba7f1dda90af567b720232d0399bccbff9bf62767190455698b299e", "nozero", "no zero days",
     "Habit Streak Tracker Printable with Milestones, Undated 365 Days", _NZD + _NY),
    ("pin_ny_ht_09.jpg", "1b221be455b5c29368e258b3e2a86a67acf4450c28dd39d6fb63a3bffb6390e0", "products", "2027 habit tracker",
     "My 2027 Standard: Printable Habit Tracker and Year Planner", _HT + _NY),
    ("pin_ny_wp_09.jpg", "c15e7121b9b054c622f276ee19ebcb1f7f0392b3e9111ff46dde3b3ee9ab1971", "products", "2027 weekly planner",
     "2027 Dated Weekly Agenda Printable: 53 Weeks, Monday Start", _WP + _NY),
    ("pin_ny_gw_09.jpg", "d5e2d3fadf2710a27e6ef7e1ea9778a47085ecf929b2bef785757166b41e2e61", "products", "2027 goal workbook",
     "Goals That Last Past February: 2027 Goal Workbook Printable", _GW + _NY),
    ("pin_ny_bd_09.jpg", "c27456c76ceb80f4dcc20bbb1d74ef426a67c774942e77a29c984dcf5da38b91", "products", "2027 bundle",
     "Complete 2027 Planner Bundle Printable: Weekly, Monthly and Yearly", _BD + _NY),
    ("pin_ny_rs_10.jpg", "b86f0b69f1dfdc1b347c89249edaa479c1eed15da83d244fd4b77041c45950d2", "products", "discipline reset",
     "No Zero Days 30-Day Challenge: Printable Discipline Workbook US Letter A4", _RS + _NY),
    ("pin_ny_nzd_10.jpg", "982258930cc938c939a7d574e6d8418adac7231bc37aa02e7bbd1793a5f2ffea", "nozero", "no zero days",
     "Minimalist Habit Tracker Printable for Men: No Zero Days 365", _NZD + _NY),
    ("pin_ny_ht_10.jpg", "31a93a26b743440be9f0662387fb2ff3efef8c9cfa25a4c0796de4a73b12f263", "products", "2027 habit tracker",
     "2027 Printable Habit Tracker: Instant Download for the New Year", _HT + _NY),
    ("pin_ny_wp_10.jpg", "a30c1bba092c771bb92ca3ede52ed56c0bdc74d431c21111eb24beb70ea072a4", "products", "2027 weekly planner",
     "2027 Weekly Planner Printable Instant Download for a Fresh Start", _WP + _NY),
    ("pin_ny_gw_10.jpg", "ba75717cb78e87544a3966d59ac15487f68274030f52b721679677381f525241", "products", "2027 goal workbook",
     "2027 Goal Planner Printable Instant Download, US Letter and A4", _GW + _NY),
    ("pin_ny_bd_10.jpg", "cddee66bb9e1e1fd474ac2a066cbd07cea40d12e7d93258a7ffbc4e9251065ed", "products", "2027 bundle",
     "Minimalist Black 2027 Planner Bundle for Men: Printable Discipline Kit", _BD + _NY),
]
NY_PINS_START = _dt.date(2026, 12, 12)
NY_PINS_END = _dt.date(2027, 1, 15)
GUMROAD_URL = PRODUCTS["circle audit"]
STORE_URL = "https://xbettereverydayx.gumroad.com"  # the bio link should be the store, so every product is one tap away
# Simon set up Linktree 5/12-2026 (Etsy, Gumroad, Amazon): the bio link on every profile. A general call to action
# ("Serious about change? Link in bio.") ends every caption; Facebook and YouTube get this link instead.
LINKTREE_URL = "https://linktr.ee/xBetterEverydayx"
# Simon 5-6/12-2026: 50 % until New Year - "comment a word, get the code by DM" (scripts/xbe_community.py sends
# it). The code adds this one line to the Instagram and Facebook text of the 13:00 and 20:00 posts (DM works there;
# YouTube, TikTok and Pinterest never get it), and the product pins link to Etsy with the coupon built in.
PROMO_LINE = "Comment PROOF and we'll DM you 50% off everything until Dec 31."
PROMO_UNTIL = _dt.date(2026, 12, 31)
PROMO_SLOTS = ("midday", "evening")
PROMO_COUPON = "NOZERO50"


def promo_on(slot, day=None):
    return slot in PROMO_SLOTS and (day or now_cph().date()) <= PROMO_UNTIL


def with_promo(text, slot, day=None):
    """The promo line on its own line before the hashtags (or at the end) - once, and only while it runs. Not on a
    product day: a caption that already names a product keeps its one sales line (Simon 8/12-2026)."""
    if not promo_on(slot, day) or PROMO_LINE in (text or ""):
        return text
    if any(name in (text or "").lower() for name in PRODUCTS):
        return text
    lines = (text or "").split("\n")
    i = next((k for k, ln in enumerate(lines) if ln.strip().startswith("#")), len(lines))
    while i > 0 and not lines[i - 1].strip():
        i -= 1
    return "\n".join(lines[:i] + [PROMO_LINE] + lines[i:])


def coupon_link(url, day=None):
    if (day or now_cph().date()) > PROMO_UNTIL or "etsy.com" not in url:
        return url
    return url + ("&" if "?" in url else "?") + "coupon=" + PROMO_COUPON
REPO_RAW = "https://raw.githubusercontent.com/lythejendomsservice/xbettereverydayx-automation/"
ASSET_DIR = "/tmp/xbe_assets"
ASSET_FILES = ["brand/x_mark.png", "brand/wordmark.png", "fonts/Montserrat-ExtraBold.ttf",
               "fonts/Montserrat-Black.ttf", "fonts/Montserrat-SemiBold.ttf", "fonts/PlayfairDisplay.ttf"]
OUT_DIR = "/tmp/xbe_out"
# Three posts a day (Simon 26/11-2026: "3 posts om dagen ... 7-13-20"). "render" is the renderer's content type:
# "morning" = 3-slide carousel, "evening" = one quote. The evening quote is posted as a Reel (Simon 26/11-2026).
SLOTS = {
    "early": {"start": (7, 0), "media_type": "IMAGE", "images": 1, "render": "evening"},
    "midday": {"start": (13, 0), "media_type": "CAROUSEL_ALBUM", "images": 3, "render": "morning"},
    "evening": {"start": (20, 0), "media_type": "VIDEO", "images": 1, "render": "evening", "reel": True},
}
REEL_DIR = "/tmp/xbe_reel"
REEL_STATE_DIRS = ["/mnt/files/xbe_state", "/tmp/xbe_state"]  # first that works; /mnt/files survives a sandbox restart
REEL_BUDGET = 150          # s of work per workbench cell (hard limit 180 s)
REEL_AUDIO_NAME = "xBetterEverydayx - Original Sound"
_REELS = globals().get("_REELS", {})  # in-memory Reel state; kept if this file is exec'd again in the same sandbox
WINDOW = _dt.timedelta(hours=2)        # a run that starts later than this is a late/catch-up run
EARLY = _dt.timedelta(minutes=10)      # tolerance before the slot time
RECENT = _dt.timedelta(hours=3)        # nothing may have been posted this recently
JUST_NOW = _dt.timedelta(minutes=10)   # "it WAS published" window after an API error


# ---------------------------------------------------------------- time (Europe/Copenhagen)

def _cph_offset_hours(utc):
    """EU summer time: last Sunday of March 01:00 UTC to last Sunday of October 01:00 UTC."""
    def last_sunday(month):
        d = _dt.datetime(utc.year, month, 31, 1, 0, tzinfo=_dt.timezone.utc)
        while d.weekday() != 6:
            d -= _dt.timedelta(days=1)
        return d
    return 2 if last_sunday(3) <= utc < last_sunday(10) else 1


def to_cph(utc):
    utc = utc.astimezone(_dt.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return utc.astimezone(ZoneInfo("Europe/Copenhagen"))
    except Exception:
        return utc.astimezone(_dt.timezone(_dt.timedelta(hours=_cph_offset_hours(utc))))


def now_cph():
    return to_cph(_dt.datetime.now(_dt.timezone.utc))


def _utc_now():
    return _dt.datetime.now(_dt.timezone.utc)


def parse_ts(ts):
    """Instagram/Facebook timestamps: '2026-11-25T18:38:02+0000'."""
    return _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")


def slot_of(local_dt):
    """Which slot a post (Copenhagen time) belongs to: before 10:00 early, 10-17 midday, from 17:00 evening."""
    if local_dt.hour < 10:
        return "early"
    if local_dt.hour < 17:
        return "midday"
    return "evening"


# ---------------------------------------------------------------- Composio helpers

def _quiet(fn, *args, **kwargs):
    """The workbench helpers print a lot; keep it out of the model's context."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        return fn(*args, **kwargs)


def _call(slug, arguments, account):
    result, error = _quiet(run_composio_tool, slug, arguments, account=account)  # noqa: F821 (workbench)
    if error:
        raise RuntimeError(f"{slug}: {error}")
    if not isinstance(result, dict):
        raise RuntimeError(f"{slug}: unexpected response {str(result)[:200]}")
    if result.get("successful") is False or result.get("error"):
        raise RuntimeError(f"{slug}: {result.get('error') or result}")
    return result.get("data") or {}


def _items(data):
    """List payloads come as {'data': [...], 'paging': ...} - sometimes one level deeper."""
    while isinstance(data, dict) and "data" in data:
        data = data["data"]
    return data if isinstance(data, list) else []


def fetch_media(limit=100):
    data = _call("INSTAGRAM_GET_IG_USER_MEDIA", {
        "ig_user_id": "me", "limit": limit,
        "fields": "id,caption,timestamp,media_type,like_count,comments_count,permalink",
    }, IG_ACCOUNT)
    return _items(data)


# ---------------------------------------------------------------- guard

def check_guard(slot, media, now=None, enforce_window=True):
    """Return the reasons NOT to publish (empty list = go)."""
    now = now or now_cph()
    hour, minute = SLOTS[slot]["start"]
    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    reasons = []
    if enforce_window:
        if now < start - EARLY:
            reasons.append(f"too early ({now:%H:%M}) - the {slot} slot is {hour:02d}:{minute:02d}")
        elif now > start + WINDOW:
            reasons.append(f"started too late ({now:%H:%M}) - the {slot} slot is {hour:02d}:{minute:02d}")
    for m in media:
        t = to_cph(parse_ts(m["timestamp"]))
        if _dt.timedelta(0) <= now - t < RECENT:
            reasons.append(f"a post went out {int((now - t).total_seconds() // 60)} min ago ({m.get('permalink')})")
            break
    for m in media:
        t = to_cph(parse_ts(m["timestamp"]))
        if t.date() == now.date() and slot_of(t) == slot:
            reasons.append(f"the {slot} slot is already posted today ({t:%H:%M}, {m.get('permalink')})")
            break
    return reasons


def _summary_line(m):
    t = to_cph(parse_ts(m["timestamp"]))
    first = ((m.get("caption") or "").strip().split("\n") or [""])[0][:120]
    return (f"{t:%d/%m %H:%M} {slot_of(t)[:3]} likes={m.get('like_count', 0)} "
            f"comments={m.get('comments_count', 0)} | {first}")


# Simon 5/12-2026: the Sunday report's lessons feed the next week's posts. The report mail (sent by the report
# routine from the company inbox to itself) ends with 3-6 English lines between these markers.
REPORT_ACCOUNT = "gmail_ribbed-alpid"
LEARN_START, LEARN_END = "XBE-LEARNINGS-START", "XBE-LEARNINGS-END"


def learnings_from(text):
    """The lines between the markers, without HTML - at most 6 lines of 160 characters."""
    m = re.search(LEARN_START + r"(.*?)" + LEARN_END, text or "", re.S)
    if not m:
        return []
    body = re.sub(r"<[^>]+>", "\n", m.group(1)).replace("&nbsp;", " ").replace("&amp;", "&")
    lines = [ln.strip(" -*\u2022\t\r") for ln in body.split("\n")]
    return [ln[:160] for ln in lines if len(ln) > 3][:6]


def weekly_learnings():
    """Lessons from the latest weekly report sent by our own report routine ('from:me' - never a stranger's
    mail). Nothing found or any error: an empty list - the posts then simply go on as before."""
    try:
        data = _call("GMAIL_FETCH_EMAILS", {"query": 'from:me subject:"[xBetterEverydayx] Ugerapport" newer_than:9d',
                                            "max_results": 1, "include_payload": True}, REPORT_ACCOUNT)
        msgs = data.get("messages") or []
        return learnings_from(msgs[0].get("messageText") or "") if msgs else []
    except Exception:  # noqa: BLE001
        return []


def prepare(slot, dry_run=False):
    """Step 1: may this run publish, and what has been posted lately?"""
    assert slot in SLOTS, f"unknown slot {slot!r}"
    now = now_cph()
    media = fetch_media()
    reasons = check_guard(slot, media, now, enforce_window=not dry_run)
    return {
        "slot": slot,
        "dry_run": dry_run,
        "stop": bool(reasons) and not dry_run,
        "reasons": reasons,
        "now": f"{now:%Y-%m-%d %H:%M}",
        "weekday": now.isoweekday(),  # 1=Mon ... 7=Sun
        "recent_posts": [_summary_line(m) for m in media[:30]],  # newest first
        "learnings": weekly_learnings(),  # lessons from last Sunday's report (may be empty)
        "reel_template": reel_template_for(now.date()) if SLOTS[slot].get("reel") else None,  # noqa: F821
    }


# ---------------------------------------------------------------- render + upload

def ensure_assets(commit):
    os.makedirs(ASSET_DIR, exist_ok=True)
    for f in ASSET_FILES:
        path = os.path.join(ASSET_DIR, os.path.basename(f))
        if os.path.exists(path) and os.path.getsize(path) >= 1000:
            continue
        last = None
        for _ in range(2):
            try:
                data = requests.get(REPO_RAW + commit + "/assets/" + f, timeout=60).content
                if len(data) < 1000:
                    raise RuntimeError(f"only {len(data)} bytes")
                with open(path, "wb") as fh:
                    fh.write(data)
                break
            except Exception as ex:  # noqa: BLE001
                last = ex
        else:
            raise RuntimeError(f"brand asset {f} could not be downloaded: {last}")


def _direct_url(s3_url):
    """Facebook needs a direct image link; the s3_url redirects to it (sometimes only on a retry)."""
    for _ in range(3):
        try:
            r = requests.get(s3_url, allow_redirects=True, timeout=60, stream=True)  # headers only, not the file
            url = r.url
            r.close()
            if "r2.cloudflarestorage" in url:
                return url
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    return None


def upload(path):
    last = None
    for _ in range(3):
        res, err = _quiet(upload_local_file, path)  # noqa: F821 (workbench)
        if err or not res:
            last = err
            continue
        direct = _direct_url(res["s3_url"])
        if direct:
            return {"name": os.path.basename(path), "s3key": res["s3key"], "s3_url": res["s3_url"], "url": direct}
        last = "no direct link"
    raise RuntimeError(f"upload of {os.path.basename(path)} failed: {last}")


# ---------------------------------------------------------------- Instagram

def _wait_finished(creation_id):
    for _ in range(20):
        data = _call("INSTAGRAM_GET_POST_STATUS", {"creation_id": creation_id}, IG_ACCOUNT)
        status = str(data.get("status_code") or data.get("status") or "").upper()
        if "FINISHED" in status:
            return
        if "ERROR" in status or "EXPIRED" in status:
            raise RuntimeError(f"container {creation_id}: {status}")
        time.sleep(5)
    raise RuntimeError(f"container {creation_id} not ready after 100 s")


def _just_published():
    now = _dt.datetime.now(_dt.timezone.utc)
    for m in fetch_media(limit=5):
        if now - parse_ts(m["timestamp"]) < JUST_NOW:
            return m["id"]
    return None


def _publish_instagram(slot, caption, up, alt_text):
    if len(up) > 1:  # the carousel - or the 07 quote with its product end slide
        created = _call("INSTAGRAM_CREATE_CAROUSEL_CONTAINER", {
            "ig_user_id": IG_USER_ID, "caption": caption,
            "child_image_files": [{"name": u["name"], "mimetype": "image/jpeg", "s3key": u["s3key"]} for u in up],
        }, IG_ACCOUNT)
    else:
        created = _call("INSTAGRAM_POST_IG_USER_MEDIA", {
            "ig_user_id": IG_USER_ID, "caption": caption, "alt_text": alt_text,
            "image_file": {"name": up[0]["name"], "mimetype": "image/jpeg", "s3key": up[0]["s3key"]},
        }, IG_ACCOUNT)
    creation_id = created["id"]
    _wait_finished(creation_id)
    args = {"ig_user_id": IG_USER_ID, "creation_id": creation_id}
    try:
        return _call("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", args, IG_ACCOUNT)["id"], None
    except Exception as ex:  # noqa: BLE001
        published = _just_published()
        if published:
            return published, f"publish reported an error, but the post went out: {ex}"
        time.sleep(5)
        return _call("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", args, IG_ACCOUNT)["id"], f"published on retry after: {ex}"


# ---------------------------------------------------------------- Facebook

def fb_caption(slot, caption):
    """A '... Link in bio.' product line gets the product's Gumroad link on Facebook and YouTube (links are clickable
    there); any other '... Link in bio.' line (the general call to action) gets the Linktree link."""
    out = []
    for ln in caption.split("\n"):
        if ln.rstrip().endswith("Link in bio."):
            url = next((u for name, u in PRODUCTS.items() if name in ln.lower()), None)
            out.append(ln.replace("Link in bio.", f"Get it here: {url}" if url else LINKTREE_URL))
            continue
        out.append(ln)
    return "\n".join(out)


def _is_linktree(bio):
    return bio.startswith("https://linktr.ee/") or bio.startswith("http://linktr.ee/") or bio.startswith("linktr.ee/")


def ig_caption(caption, bio):
    """Instagram: a '... Link in bio.' line stays only when the bio link is the Linktree, the store or (for a product
    line) that product - otherwise the post would send people to the wrong place (seen 27/11-2026: the bio pointed to another
    product). Returns (caption, dropped lines)."""
    b = (bio or "").strip().rstrip("/").lower()
    out, dropped = [], []
    for ln in caption.split("\n"):
        if ln.rstrip().endswith("Link in bio."):
            url = next((u for name, u in PRODUCTS.items() if name in ln.lower()), None)
            ok = _is_linktree(b) or b == STORE_URL.lower() or (url and b == url.rstrip("/").lower())
            if not ok:
                dropped.append(ln.strip())
                continue
        out.append(ln)
    text = "\n".join(out)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip(), dropped


def _bio_link():
    return (_call("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me", "fields": "website"}, IG_ACCOUNT).get("website") or "")


def _instagram_caption(caption, out):
    """The caption for Instagram after the bio-link check (only looked up when a product line is there)."""
    if not any(ln.rstrip().endswith("Link in bio.") for ln in caption.split("\n")):
        return caption
    try:
        text, dropped = ig_caption(caption, _bio_link())
    except Exception as ex:  # noqa: BLE001
        out["warnings"].append(f"bio link check failed ({ex}) - caption unchanged")
        return caption
    if dropped:
        out["warnings"].append(f"bio link does not lead to the product - left out on Instagram: {dropped[0][:90]}")
    return text


def _fb_just_posted():
    now = _dt.datetime.now(_dt.timezone.utc)
    for p in _items(_call("FACEBOOK_GET_PAGE_POSTS", {"page_id": FB_PAGE_ID, "limit": 3}, FB_ACCOUNT)):
        ct = p.get("created_time")
        if ct and now - parse_ts(ct) < JUST_NOW:
            return p.get("id") or True
    return None


def _publish_facebook(slot, caption, up):
    message = with_promo(fb_caption(slot, caption), slot)

    def attempt():
        if len(up) > 1:
            return _call("FACEBOOK_CREATE_MULTI_PHOTO_POST", {
                "page_id": FB_PAGE_ID, "message": message, "photo_urls": [u["url"] for u in up],
            }, FB_ACCOUNT)
        return _call("FACEBOOK_CREATE_PHOTO_POST", {
            "page_id": FB_PAGE_ID, "message": message, "published": True,
            "photo": {"name": up[0]["name"], "mimetype": "image/jpeg", "s3key": up[0]["s3key"]},
        }, FB_ACCOUNT)

    try:
        r = attempt()
        return f"ok {r.get('post_id') or r.get('id')}"
    except Exception as ex:  # noqa: BLE001
        if _fb_just_posted():
            return f"ok (posted despite an error: {ex})"
        for u in up:  # the direct links expire after ~1 h - refresh them before the one retry
            u["url"] = _direct_url(u["s3_url"]) or u["url"]
        r = attempt()
        return f"ok after one retry {r.get('post_id') or r.get('id')} (first error: {ex})"


# ---------------------------------------------------------------- Pinterest
# Runs only after a verified Instagram post and never changes "ok": a Pinterest problem is reported, not retried
# blindly. Before the one retry it checks whether the pin went out anyway (same rule as Instagram and Facebook).

def pin_text(caption):
    """Title, description and Etsy/Gumroad link for a pin made from an Instagram caption."""
    lines = [ln.strip() for ln in caption.split("\n")]
    body = [ln for ln in lines if ln and not ln.startswith("#") and not ln.endswith("Link in bio.")]
    title = body[0] if body else "xBetterEverydayx"
    if len(title) > 100:
        title = title[:99].rsplit(" ", 1)[0] + "…"
    low = caption.lower()
    link = PRODUCTS["circle audit"] if "circle audit" in low else ETSY["discipline reset"]
    desc = " ".join(body[1:] + ["Daily discipline for people who are done waiting for motivation."])
    if len(desc) > 800:
        desc = desc[:799].rsplit(" ", 1)[0] + "…"
    return title, desc, link


def _pin_created_at(p):
    ts = str(p.get("created_at") or "")
    try:
        t = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=_dt.timezone.utc)


def _board_pins(board, n=25):
    data = _call("PINTEREST_LIST_PINS", {"board_id": PIN_BOARDS[board], "page_size": n}, PIN_ACCOUNT)
    return (data.get("items") if isinstance(data, dict) else None) or _items(data)


def _pin_just_created(board, title):
    now = _dt.datetime.now(_dt.timezone.utc)
    for p in _board_pins(board, 5):
        t = _pin_created_at(p)
        if p.get("title") == title or (t and now - t < JUST_NOW):
            return p.get("id") or True
    return None


def _create_pin(board, image_bytes, title, desc, link, alt):
    args = {"board_id": PIN_BOARDS[board], "title": title, "description": desc, "link": link,
            "alt_text": (alt or title)[:500],
            "media_source": {"source_type": "image_base64", "content_type": "image/jpeg",
                             "data": base64.b64encode(image_bytes).decode("ascii")}}
    try:
        return f"ok {_call('PINTEREST_CREATE_PIN', args, PIN_ACCOUNT).get('id')}"
    except Exception as ex:  # noqa: BLE001
        time.sleep(5)
        found = _pin_just_created(board, title)
        if found:
            return f"ok (pinned despite an error: {ex})"
        return f"ok after one retry {_call('PINTEREST_CREATE_PIN', args, PIN_ACCOUNT).get('id')} (first error: {ex})"


def _publish_pinterest(caption, image_path, alt):
    title, desc, link = pin_text(caption)
    with open(image_path, "rb") as f:
        return _create_pin("quotes", f.read(), title, desc, link, alt)


def _pin_queue():
    """From NY_PINS_START: the product pins not yet posted, then the New Year pins."""
    return PRODUCT_PINS[(NY_PINS_START - PRODUCT_PINS_START).days:] + NY_PINS


def product_pin_for(day, slot="early"):
    """The product pin for this day and run, or None. One a day (early) until 11/12; from 12/12 to 15/1 two a day
    (early and midday)."""
    if day < NY_PINS_START:
        i = (day - PRODUCT_PINS_START).days
        return PRODUCT_PINS[i] if slot == "early" and 0 <= i < len(PRODUCT_PINS) else None
    if day > NY_PINS_END or slot not in ("early", "midday"):
        return None
    q = _pin_queue()
    i = (day - NY_PINS_START).days * 2 + (slot == "midday")
    return q[i] if i < len(q) else None


def _product_pin(commit, slot="early"):
    """Today's product pin for this run from assets/pins/. Skips when it is already on its board."""
    pin = product_pin_for(now_cph().date(), slot)
    if not pin:
        return "none (all product pins posted)"
    fname, sha, board, product, title, desc = pin
    if any(p.get("title") == title for p in _board_pins(board)):
        return f"skipped ({fname} is already pinned)"
    data = requests.get(REPO_RAW + commit + "/assets/pins/" + fname, timeout=60).content
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError(f"{fname}: hash mismatch - not pinned")
    return _create_pin(board, data, title, desc, coupon_link(ETSY[product]), title) + f" {fname}"


# ---------------------------------------------------------------- Reels (the evening slot)

def _reel_key(slot):
    return f"{now_cph():%Y-%m-%d}_{slot}"


def _save_reel(st):
    _REELS[st["key"]] = st
    for d in REEL_STATE_DIRS:
        try:
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, f"reel_{st['key']}.json"), "w") as f:
                json.dump(st, f)
            return
        except OSError:
            continue


def _load_reel(slot):
    return _load_key(_reel_key(slot))


def _state_dir():
    for d in REEL_STATE_DIRS:
        try:
            os.makedirs(d, exist_ok=True)
            return d
        except OSError:
            continue
    raise RuntimeError("no writable state folder")


def _load_key(key):
    if key in _REELS:
        return _REELS[key]
    for d in REEL_STATE_DIRS:
        try:
            with open(os.path.join(d, f"reel_{key}.json")) as f:
                st = json.load(f)
            _REELS[key] = st
            return st
        except (OSError, ValueError):
            continue
    return None


def _left(t0):
    return REEL_BUDGET - (time.monotonic() - t0)


def _reel_out(st):
    """The Reel's media id if a post went out after its container was made (a cut-off call), else None."""
    since = parse_ts(st["created"]) - _dt.timedelta(minutes=1)
    for m in fetch_media(limit=5):
        if parse_ts(m["timestamp"]) >= since:
            return m["id"]
    return None


def _reel_status(creation_id, t0):
    """FINISHED, or PROCESSING when this cell's time is used up. Raises on ERROR/EXPIRED."""
    while True:
        data = _call("INSTAGRAM_GET_POST_STATUS", {"creation_id": creation_id}, IG_ACCOUNT)
        status = str(data.get("status_code") or data.get("status") or "").upper()
        if "FINISHED" in status:
            return "FINISHED"
        if "ERROR" in status or "EXPIRED" in status:
            raise RuntimeError(f"Reel container {creation_id}: {data.get('status') or status}")
        if _left(t0) < 30:
            return "PROCESSING"
        time.sleep(5)


def _reel_publish(st):
    args = {"ig_user_id": IG_USER_ID, "creation_id": st["container"], "max_wait_seconds": 10}
    try:
        return _call("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", args, IG_ACCOUNT)["id"], None
    except Exception as ex:  # noqa: BLE001
        time.sleep(5)
        published = _reel_out(st)
        if published:
            return published, f"publish reported an error, but the Reel went out: {ex}"
        time.sleep(5)
        return _call("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH", args, IG_ACCOUNT)["id"], f"published on retry after: {ex}"


def _publish_facebook_video(st):
    message = with_promo(fb_caption(st["slot"], st["caption"]), st["slot"])
    try:
        r = _call("FACEBOOK_CREATE_VIDEO_POST", {
            "page_id": FB_PAGE_ID, "description": message, "published": True,
            "video": {"name": st["video"]["name"], "mimetype": "video/mp4", "s3key": st["video"]["s3key"]},
        }, FB_ACCOUNT)
        return f"ok {r.get('post_id') or r.get('id')}"
    except Exception as ex:  # noqa: BLE001
        time.sleep(10)
        if _fb_just_posted():
            return f"ok (posted despite an error: {ex})"
        raise  # no blind retry for a video: a second copy on the page is worse than none


def _reel_continue(st, out, t0):
    """Instagram publish -> verify -> Facebook, each at most once, as far as this cell's time allows."""
    out["stage"] = "instagram"
    if not st.get("ig_media_id"):
        media_id, note = _reel_out(st), None
        if not media_id:
            if _reel_status(st["container"], t0) != "FINISHED":
                out.update(stage="processing", container=st["container"])
                return out
            media_id, note = _reel_publish(st)
        if note:
            out["warnings"].append(note)
        st["ig_media_id"] = media_id
        _save_reel(st)
    out["ok"] = True  # the Reel is out - nothing below may repeat or undo it
    out["ig_media_id"] = st["ig_media_id"]
    if not st.get("permalink"):
        out["stage"] = "verify"
        v = _call("INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": st["ig_media_id"],
                                             "fields": "id,media_type,media_product_type,permalink"}, IG_ACCOUNT)
        st["permalink"] = v.get("permalink") or "?"
        _save_reel(st)
        if v.get("media_type") != "VIDEO" or v.get("media_product_type", "REELS") != "REELS":
            out["warnings"].append(f"verify: media_type={v.get('media_type')}, product={v.get('media_product_type')}")
    out["permalink"] = st["permalink"]
    # Facebook, Pinterest, YouTube, TikTok: each at most once, no blind retry for video. "facebook_pending" means
    # "one of these is still to do" (the name is kept so the routine prompts stay valid).
    for step in REEL_STEPS_AFTER_IG:
        if not st.get(step):
            if _left(t0) < 45:
                out["stage"] = "facebook_pending"
                return out
            out["stage"] = step
            try:
                st[step] = REEL_STEP_FUNCS[step](st)
            except Exception as ex:  # noqa: BLE001
                st[step] = f"FAILED: {ex}"
            if step == "youtube" and str(st[step]).startswith("FAILED"):
                st[step] = "deferred - the 13:00 run uploads it tomorrow (" + str(st[step])[:160] + ")"
            _save_reel(st)
        out[step] = st[step]
    out["stage"] = "done"
    return out


def _fresh_url(f):
    """A direct link (valid ~1 h) to an uploaded file, made fresh - finish() may run minutes after publish()."""
    if not f or not f.get("s3_url"):
        raise RuntimeError("no uploaded file in the saved state")
    url = _direct_url(f["s3_url"])
    if not url:
        raise RuntimeError(f"no direct link for {f.get('name')}")
    return url


def social_text(caption):
    """Caption without '... Link in bio.' lines (TikTok: links are not clickable) and with tidy blank lines."""
    out = [ln for ln in caption.split("\n") if not ln.rstrip().endswith("Link in bio.")]
    text = "\n".join(out)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def short_title(caption):
    first = social_text(caption).split("\n")[0].strip()
    if len(first) > 88:
        first = first[:87].rsplit(" ", 1)[0] + "…"
    return first + " #Shorts"


def _reel_pinterest(st):
    title, desc, link = pin_text(st["caption"])
    args = {"board_id": PIN_BOARDS["quotes"], "title": title, "description": desc, "link": link, "alt_text": title,
            "media_source": {"source_type": "image_url", "url": _fresh_url(st.get("cover"))}}
    try:
        return f"ok {_call('PINTEREST_CREATE_PIN', args, PIN_ACCOUNT).get('id')}"
    except Exception as ex:  # noqa: BLE001
        time.sleep(5)
        if _pin_just_created("quotes", title):
            return f"ok (pinned despite an error: {ex})"
        raise


def yt_caption(caption):
    """YouTube Shorts: links in the description and comments are not clickable (YouTube, Aug 2023), so a
    '... Link in bio.' line points to the links on the channel page instead of printing a dead URL."""
    return "\n".join(ln.replace("Link in bio.", "Link on our channel page.") if ln.rstrip().endswith("Link in bio.")
                     else ln for ln in caption.split("\n"))


def _reel_youtube(st):
    desc = yt_caption(st["caption"]) + "\n\n#Shorts"
    r = _call("YOUTUBE_MULTIPART_UPLOAD_VIDEO", {
        "title": short_title(st["caption"]), "description": desc[:4900], "categoryId": "22", "privacyStatus": "public",
        "tags": ["xbettereverydayx", "motivation", "self improvement", "discipline", "mindset", "shorts"],
        "videoFile": {"name": st["video"]["name"], "mimetype": "video/mp4", "s3key": st["video"]["s3key"]},
    }, YT_ACCOUNT)
    vid = (r.get("video") or r).get("id")
    return f"ok https://youtube.com/shorts/{vid}"


def tiktok_today(day):
    return not TIKTOK_EVERY_OTHER_DAY or day.toordinal() % 2 == 0


def _reel_tiktok(st):
    now = now_cph()
    if not tiktok_today(now.date()):
        return "skipped (every other day on Metricool's free plan)"
    when = (now + _dt.timedelta(minutes=3)).replace(second=0, microsecond=0)
    text = social_text(st["caption"])
    info = {"autoPublish": True, "draft": False, "descendants": [], "firstCommentText": "", "hasNotReadNotes": False,
            "media": [_fresh_url(st["video"])], "mediaAltText": [], "providers": [{"network": "tiktok"}],
            "publicationDate": {"dateTime": when.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": "Europe/Copenhagen"},
            "shortener": False, "smartLinkData": {"ids": []}, "text": text,
            "tiktokData": {"disableComment": False, "disableDuet": False, "disableStitch": False,
                           "privacyOption": "PUBLIC_TO_EVERYONE", "commercialContentThirdParty": False,
                           "commercialContentOwnBrand": False, "title": text.split("\n")[0][:90],
                           "autoAddMusic": False}}
    r = _call("METRICOOL_MCP_CREATE_SCHEDULED_POST",
              {"date": when.isoformat(), "blogId": MC_BRAND, "info": json.dumps(info)}, MC_ACCOUNT)
    post = r.get("data") if isinstance(r.get("data"), dict) else r
    return f"ok scheduled {when:%H:%M} (Metricool {post.get('id')})"


REEL_STEP_FUNCS = {"facebook": _publish_facebook_video, "pinterest": _reel_pinterest,
                   "youtube": _reel_youtube, "tiktok": _reel_tiktok}


def _publish_reel(content, slot, caption, out, dry_run, t0, ig_text=None):
    slide = content["slides"][0]
    out["stage"] = "video"
    shutil.rmtree(REEL_DIR, ignore_errors=True)
    template = reel_template_for(now_cph().date())  # noqa: F821 (xbe_reel.py) - classic / punch take turns
    n_words = len(slide["text"].replace("*", " ").split())
    if template == "punch" and n_words > PUNCH_MAX_WORDS:  # noqa: F821
        # never lose the evening post: a line that is too long for punch runs as classic tonight
        template = "classic"
        out["reel_template_note"] = (f"punch day, but {n_words} words (max {PUNCH_MAX_WORDS}) - "  # noqa: F821
                                     "rendered as classic")
    rr = render_reel(slide["text"], slide.get("style"), content.get("theme", "dark"), REEL_DIR,  # noqa: F821
                     sound=sound_for_day(now_cph().date()),  # noqa: F821 (xbe_reel.py) - a new sound every day
                     template=template)
    if not rr["ok"]:
        out["errors"] = rr["errors"]
        return out
    out["video_seconds"], out["sound"], out["reel_template"] = rr["duration"], rr.get("sound"), rr.get("template")

    out["stage"] = "upload"
    vid, cov = upload(rr["video"]), upload(rr["cover"])
    out["video"], out["cover"] = vid["url"], cov["url"]  # direct links (valid ~1 h) - for checking the Reel
    if dry_run:
        out.update(ok=True, stage="dry_run_done", caption=caption, facebook_caption=fb_caption(slot, caption))
        return out

    out["stage"] = "instagram"
    created = _call("INSTAGRAM_POST_IG_USER_MEDIA", {
        "ig_user_id": IG_USER_ID, "media_type": "REELS", "caption": ig_text or caption, "share_to_feed": True,
        "audio_name": REEL_AUDIO_NAME, "cover_url": cov["url"],
        "video_file": {"name": vid["name"], "mimetype": "video/mp4", "s3key": vid["s3key"]},
    }, IG_ACCOUNT)
    st = {"key": _reel_key(slot), "slot": slot, "container": created["id"], "caption": caption,
          "created": _utc_now().strftime("%Y-%m-%dT%H:%M:%S+0000"),
          "video": {"name": vid["name"], "s3key": vid["s3key"], "s3_url": vid["s3_url"]},
          "cover": {"name": cov["name"], "s3key": cov["s3key"], "s3_url": cov["s3_url"]},
          "ig_media_id": None, "permalink": None, "facebook": None}
    _save_reel(st)
    return _reel_continue(st, out, t0)


def finish(slot):
    """Step 3b (Reels): carry on with today's Reel for this slot - publish, verify, Facebook - from where it stopped."""
    out = {"slot": slot, "dry_run": False, "ok": False, "stage": "finish", "errors": [], "warnings": []}
    t0 = time.monotonic()
    try:
        st = _load_reel(slot)
        if not st:
            out["stage"] = "lost"
            out["errors"] = ["no Reel in progress for this slot today"]
            return out
        return _reel_continue(st, out, t0)
    except Exception as ex:  # noqa: BLE001
        out["errors"].append(f"{type(ex).__name__}: {ex}")
        return out


# ---------------------------------------------------------------- product end slide (Simon 7/12-2026: approved)
END_SLIDE_SLOTS = ("early", "midday")  # the Reel gets none - it protects watch time
# Test (Simon 11/12-2026): the 07:00 post runs WITHOUT the product end slide for one week; 13:00 keeps it, so the
# Sunday report 20/12 can compare. Days inclusive, Copenhagen time.
END_SLIDE_PAUSE = {"early": (_dt.date(2026, 12, 12), _dt.date(2026, 12, 18))}


def end_slide_paused(slot, day=None):
    span = END_SLIDE_PAUSE.get(slot)
    day = day or now_cph().date()
    return bool(span) and span[0] <= day <= span[1]


def _end_slides(key, slot):
    """The product end slide twice: with the discount line (Instagram, Facebook) and plain (YouTube Short).
    The product picture is the product's own pin, fetched at the pinned commit and checked against its hash."""
    if slot not in END_SLIDE_SLOTS:
        raise ValueError(f"no end slide on the {slot} post")
    if key not in END_SLIDES:  # noqa: F821 (xbe_endslide.py)
        raise ValueError(f"unknown end slide {key!r} - use one of {sorted(END_SLIDES)}")  # noqa: F821
    fname = END_SLIDES[key]["pin"]  # noqa: F821
    pin = next(p for p in PRODUCT_PINS + NY_PINS if p[0] == fname)
    data = requests.get(REPO_RAW + globals().get("XBE_COMMIT", "main") + "/assets/pins/" + fname, timeout=60).content
    if hashlib.sha256(data).hexdigest() != pin[1]:
        raise RuntimeError(f"{fname}: hash mismatch")
    os.makedirs(OUT_DIR, exist_ok=True)
    pin_path = os.path.join(OUT_DIR, "end_pin.jpg")
    with open(pin_path, "wb") as f:
        f.write(data)
    paths = []
    for promo, name in ((now_cph().date() <= PROMO_UNTIL, "end_promo.jpg"), (False, "end_plain.jpg")):
        r = render_end_slide(key, pin_path, os.path.join(OUT_DIR, name), promo=promo)  # noqa: F821
        if not r["ok"]:
            raise RuntimeError("; ".join(r["errors"]))
        paths.append(r["path"])
    return paths[0], paths[1]


# ---------------------------------------------------------------- YouTube Shorts for 07 and 13

def _short_key(slot, dry_run=False):
    return f"{now_cph():%Y-%m-%d}_{slot}_short" + ("_dry" if dry_run else "")


def _save_short(slot, content, caption, files, dry_run=False):
    """Keep what short() needs - the text, or a copy of the slides - in the state folder (survives a restart)."""
    key = _short_key(slot, dry_run)
    d = _state_dir()
    kept = []
    for i, f in enumerate(files):
        dst = os.path.join(d, f"{key}_{i}{os.path.splitext(f)[1] or '.png'}")
        shutil.copyfile(f, dst)
        kept.append(dst)
    slide = content["slides"][0]
    _save_reel({"key": key, "slot": slot, "caption": caption, "text": slide["text"], "style": slide.get("style"),
                "theme": content.get("theme", "dark"), "files": kept, "youtube": None})
    return "pending - run short()"


def _short_upload(slot, st):
    """Render one saved Short and upload it to YouTube at most once. Returns the "youtube" result."""
    shutil.rmtree(SHORT_DIR, ignore_errors=True)
    sound = sound_for_short(now_cph().date(), slot)  # noqa: F821 (xbe_reel.py)
    if st.get("text") is None or slot == "midday":
        rr = render_slideshow(st["files"], st.get("theme", "dark"), SHORT_DIR, sound=sound)  # noqa: F821
    else:
        rr = render_reel(st["text"], st["style"], st["theme"], SHORT_DIR, sound=sound)  # noqa: F821
    if not rr["ok"]:
        raise RuntimeError("; ".join(rr["errors"]))
    vid = upload(rr["video"])
    st["youtube"] = "started"  # a cut-off call must never lead to a second copy
    _save_reel(st)
    try:
        st["youtube"] = _reel_youtube({"slot": slot, "caption": st["caption"],
                                       "video": {"name": vid["name"], "s3key": vid["s3key"]}})
    except Exception as ex:  # noqa: BLE001
        st["youtube"] = f"FAILED: {ex}"
    _save_reel(st)
    return st["youtube"], rr


def _early_from_instagram():
    """The 07:00 post rebuilt from Instagram (the workbench may have lost the saved state since 07:00): its images
    and its caption without the hashtag block. None when there is no 07:00 post today."""
    today = now_cph().date()
    post = next((m for m in fetch_media(10) if to_cph(parse_ts(m["timestamp"])).date() == today
                 and slot_of(to_cph(parse_ts(m["timestamp"]))) == "early"), None)
    if not post:
        return None
    v = _call("INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": post["id"], "fields": "id,media_type,media_url,children"},
              IG_ACCOUNT)
    ids = [c["id"] for c in _items(v.get("children"))] or [post["id"]]
    d = _state_dir()
    files = []
    for i, mid in enumerate(ids):
        url = v.get("media_url") if mid == post["id"] else _call(
            "INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": mid, "fields": "id,media_url"}, IG_ACCOUNT).get("media_url")
        data = requests.get(url, timeout=60).content
        if len(data) < 1000:
            raise RuntimeError(f"Instagram image {i + 1}: only {len(data)} bytes")
        path = os.path.join(d, f"{_short_key('early')}_ig_{i}.jpg")
        with open(path, "wb") as f:
            f.write(data)
        files.append(path)
    lines = (post.get("caption") or "").rstrip().split("\n")
    while lines and (not lines[-1].strip() or lines[-1].strip().startswith("#")):
        lines.pop()
    return {"key": _short_key("early"), "slot": "early", "caption": "\n".join(lines), "text": None, "style": None,
            "theme": "dark", "files": files, "youtube": None, "from": "instagram"}


def _norm_title(t):
    t = re.sub(r"#shorts", "", (t or "").lower())
    return re.sub(r"[^a-z0-9]+", "", t)[:50]


def _yt_titles():
    """Titles of the channel's latest videos from its public feed (no API quota). Raises if the feed fails."""
    r = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={YT_CHANNEL_ID}", timeout=30)
    text = r.content.decode("utf-8", "replace") if isinstance(r.content, bytes) else str(r.content)
    if "<feed" not in text:
        raise RuntimeError("YouTube feed not readable")
    titles = re.findall(r"<entry>.*?<title>(.*?)</title>", text, flags=re.S)
    published = [parse_ts(p) for p in re.findall(r"<entry>.*?<published>(.*?)</published>", text, flags=re.S)]
    found = {_norm_title(html.unescape(t)) for t in titles}
    found_since = min(published) if published else None  # the feed holds ~15 videos: it proves nothing older
    return found, found_since


def _caption_from_ig(caption):
    lines = (caption or "").rstrip().split("\n")
    while lines and (not lines[-1].strip() or lines[-1].strip().startswith("#")):
        lines.pop()
    return "\n".join(lines)


def _reel_catchup(out, on_youtube, feed_since=None):
    """13:00 run: upload up to REEL_CATCHUP_MAX evening Reels from the last days that never reached YouTube, taken
    from Instagram (the workbench forgets its files), oldest first. A Reel whose title is in the feed is skipped."""
    today = now_cph().date()
    done = []
    for m in sorted(fetch_media(25), key=lambda m: m["timestamp"]):
        t = to_cph(parse_ts(m["timestamp"]))
        if m.get("media_type") != "VIDEO" or slot_of(t) != "evening" or not (
                REEL_CATCHUP_FROM <= t.date() < today and (today - t.date()).days <= REEL_CATCHUP_DAYS):
            continue
        if feed_since is None or parse_ts(m["timestamp"]) <= feed_since:
            continue  # older than the feed reaches - it could be on YouTube already
        caption = _caption_from_ig(m.get("caption"))
        if _norm_title(short_title(caption)) in on_youtube:
            continue
        if len(done) >= REEL_CATCHUP_MAX:
            break
        try:
            v = _call("INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": m["id"], "fields": "id,media_url"}, IG_ACCOUNT)
            data = requests.get(v.get("media_url"), timeout=120).content
            if len(data) < 10000:
                raise RuntimeError(f"Instagram video: only {len(data)} bytes")
            os.makedirs(SHORT_DIR, exist_ok=True)
            path = os.path.join(SHORT_DIR, f"reel_{t:%Y%m%d}.mp4")
            with open(path, "wb") as f:
                f.write(data)
            vid = upload(path)
            res = _reel_youtube({"slot": "evening", "caption": caption,
                                 "video": {"name": vid["name"], "s3key": vid["s3key"]}})
        except Exception as ex:  # noqa: BLE001
            res = f"FAILED: {type(ex).__name__}: {ex}"
        done.append(f"{t:%d/%m}: {res}")
        on_youtube.add(_norm_title(short_title(caption)))
        if res.startswith("FAILED"):
            break  # quota or other trouble - try again tomorrow
    if done:
        out["youtube_reels"] = done


def _early_catchup(out):
    """13:00 run: upload the 07:00 Short that was held back for the quota (once)."""
    st = _load_key(_short_key("early"))
    if st and st.get("youtube") and st["youtube"] != "deferred":
        return
    try:
        st = st or _early_from_instagram()
        if not st:
            out["warnings"].append("no 07:00 post today - no 07:00 Short to upload")
            return
        if st.get("from") == "instagram" and _norm_title(short_title(st["caption"])) in out.get("_on_youtube", set()):
            return  # already on YouTube
        out["youtube_early"], _ = _short_upload("early", st)
    except Exception as ex:  # noqa: BLE001
        out["youtube_early"] = f"FAILED: {type(ex).__name__}: {ex}"


def short(slot, dry_run=False):
    """Step 3b (07 and 13): today's post as a YouTube Short - rendered, uploaded and posted at most once.
    Before YT_QUOTA_RESET_HOUR the 07:00 Short is held back; the 13:00 run uploads it after its own."""
    out = {"slot": slot, "dry_run": dry_run, "ok": False, "stage": "short", "errors": [], "warnings": []}
    try:
        if slot not in SHORT_SLOTS:
            out.update(ok=True, stage="done", youtube="not needed (the Reel goes to YouTube itself)")
            return out
        st = _load_key(_short_key(slot, dry_run))
        if not st:
            out["stage"] = "lost"
            out["errors"] = ["no post saved for a Short in this slot today - run publish() first"]
            return out
        if slot == "early" and not dry_run and now_cph().hour < YT_QUOTA_RESET_HOUR and st.get("youtube") in (None, "deferred"):
            st["youtube"] = "deferred"
            _save_reel(st)
            out.update(ok=True, stage="done",
                       youtube="deferred - the 13:00 run uploads it (YouTube's quota resets at 09:00)")
            return out
        if st.get("youtube") and st["youtube"] != "deferred":
            out.update(ok=str(st["youtube"]).startswith("ok"), stage="done", youtube=st["youtube"])
            if st["youtube"] == "started":
                out["warnings"].append("an earlier upload was cut off - check YouTube by hand, not uploaded again")
        else:
            out["stage"] = "video"
            if dry_run:
                shutil.rmtree(SHORT_DIR, ignore_errors=True)
                sound = sound_for_short(now_cph().date(), slot)  # noqa: F821
                rr = (render_slideshow(st["files"], st["theme"], SHORT_DIR, sound=sound) if slot == "midday"  # noqa: F821
                      else render_reel(st["text"], st["style"], st["theme"], SHORT_DIR, sound=sound))  # noqa: F821
                if not rr["ok"]:
                    out["errors"] = rr["errors"]
                    return out
                out["video"] = upload(rr["video"])["url"]
                out.update(ok=True, stage="dry_run_done", title=short_title(st["caption"]),
                           video_seconds=rr["duration"], sound=rr.get("sound"))
                return out
            out["stage"] = "youtube"
            try:
                yt, rr = _short_upload(slot, st)
                out["video_seconds"], out["sound"] = rr["duration"], rr.get("sound")
            except Exception as ex:  # noqa: BLE001
                out["errors"] = [str(ex)]
                return out
            out.update(ok=yt.startswith("ok"), stage="done", youtube=yt)
        if slot == "midday" and not dry_run:
            try:
                out["_on_youtube"], out["_feed_since"] = _yt_titles()
            except Exception as ex:  # noqa: BLE001
                out["warnings"].append(f"YouTube feed not readable ({ex}) - no catch-up of missing Reels today")
            _early_catchup(out)
            if "_on_youtube" in out:
                try:
                    _reel_catchup(out, out["_on_youtube"], out.get("_feed_since"))
                except Exception as ex:  # noqa: BLE001
                    out["youtube_reels"] = [f"FAILED: {type(ex).__name__}: {ex}"]
            out.pop("_on_youtube", None)
            out.pop("_feed_since", None)
        return out
    except Exception as ex:  # noqa: BLE001
        out["errors"].append(f"{type(ex).__name__}: {ex}")
        return out


# ---------------------------------------------------------------- the whole run

def publish(content, slot, dry_run=False):
    """Step 3: render + QC, then (unless dry_run) Instagram once, verify, Facebook once."""
    out = {"slot": slot, "dry_run": dry_run, "ok": False, "stage": "setup", "errors": [], "warnings": []}
    t0 = time.monotonic()
    try:
        assert slot in SLOTS, f"unknown slot {slot!r}"
        content = dict(content, type=SLOTS[slot]["render"])  # the renderer knows "morning" (carousel) / "evening" (quote)
        ensure_assets(globals().get("XBE_COMMIT", "main"))

        out["stage"] = "guard"  # again, right before posting: protects against a second run
        media = fetch_media()
        reasons = check_guard(slot, media, enforce_window=not dry_run)
        if reasons and not dry_run:
            out["errors"] = reasons
            return out
        out["warnings"] += [f"(dry run - ignored) {r}" for r in reasons]

        out["stage"] = "qc"
        shutil.rmtree(OUT_DIR, ignore_errors=True)
        res = render(content, OUT_DIR, history_from_captions([m.get("caption") or "" for m in media]))  # noqa: F821
        if not res["ok"]:
            out["errors"] = res["errors"]
            return out
        want = SLOTS[slot]["images"]
        if len(res["files"]) != want:
            out["errors"] = [f"expected {want} image(s), got {len(res['files'])}"]
            return out
        caption = full_caption(content)  # noqa: F821
        out["slides"] = [s.get("lines") for s in res["slides"]]
        ig_text = with_promo(_instagram_caption(caption, out), slot)
        if ig_text != caption:
            out["caption_instagram"] = ig_text
        if SLOTS[slot].get("reel"):
            return _publish_reel(content, slot, caption, out, dry_run, t0, ig_text)

        files, short_files = list(res["files"]), list(res["files"])
        if content.get("end_slide") and end_slide_paused(slot):
            out["end_slide"] = "paused (test 12-18/12: 07:00 without the product slide)"
        elif content.get("end_slide"):
            out["stage"] = "end_slide"
            try:
                promo_file, plain_file = _end_slides(content["end_slide"], slot)
                files.append(promo_file)
                short_files.append(plain_file)  # YouTube: no "comment PROOF" - no DM there
                out["end_slide"] = content["end_slide"]
            except Exception as ex:  # noqa: BLE001 - the post goes out without it
                out["warnings"].append(f"end slide left out: {ex}")

        out["stage"] = "upload"
        up = [upload(p) for p in files]
        out["images"] = [u["url"] for u in up]  # direct links (valid ~1 h) - for checking the slides
        if dry_run:
            out.update(ok=True, stage="dry_run_done", caption=caption, facebook_caption=fb_caption(slot, caption))
            if slot in SHORT_SLOTS:
                out["short"] = _save_short(slot, content, caption, short_files, dry_run=True)
            return out

        out["stage"] = "instagram"
        media_id, note = _publish_instagram(slot, ig_text, up, res["alt_texts"][0])
        if note:
            out["warnings"].append(note)
        out["ig_media_id"] = media_id
        out["ok"] = True  # the post is out - nothing below may repeat or undo it

        out["stage"] = "verify"
        v = _call("INSTAGRAM_GET_IG_MEDIA", {"ig_media_id": media_id, "fields": "id,media_type,permalink,children"},
                  IG_ACCOUNT)
        out["permalink"] = v.get("permalink")
        children = len(_items(v.get("children")))
        want_type = "CAROUSEL_ALBUM" if len(up) > 1 else "IMAGE"
        if v.get("media_type") != want_type or (len(up) > 1 and children != len(up)):
            out["warnings"].append(f"verify: media_type={v.get('media_type')}, children={children}")

        out["stage"] = "facebook"
        if not FB_IMAGE_POSTS:
            out["facebook"] = "skipped (Facebook gets Reels only)"
        else:
            try:
                out["facebook"] = _publish_facebook(slot, caption, up)
            except Exception as ex:  # noqa: BLE001
                out["facebook"] = f"FAILED: {ex}"

        if slot in PIN_SLOTS:
            out["stage"] = "pinterest"
            try:
                out["pinterest"] = _publish_pinterest(caption, res["files"][0], res["alt_texts"][0])
            except Exception as ex:  # noqa: BLE001
                out["pinterest"] = f"FAILED: {ex}"
            if product_pin_for(now_cph().date(), slot) or slot == "early":
                try:
                    out["product_pin"] = _product_pin(globals().get("XBE_COMMIT", "main"), slot)
                except Exception as ex:  # noqa: BLE001
                    out["product_pin"] = f"FAILED: {ex}"
        if slot in SHORT_SLOTS:
            try:
                out["short"] = _save_short(slot, content, caption, short_files)
            except Exception as ex:  # noqa: BLE001
                out["short"] = f"FAILED: {ex}"
        out["stage"] = "done"
        return out
    except Exception as ex:  # noqa: BLE001
        out["errors"].append(f"{type(ex).__name__}: {ex}")
        return out
