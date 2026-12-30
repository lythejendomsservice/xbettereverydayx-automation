# xBetterEverydayx – content system

Three posts a day on @xbettereverydayx (since 27/11-2026; the followers are ~1/3 US, ~1/3 Asia/Australia):

| | Early (07:00) | Midday (13:00) | Evening (20:00) |
|---|---|---|---|
| Format | Single image | Carousel, exactly 3 slides | Reel: 9:16 video, 6-13 s, original sound (since 27/11-2026) |
| Structure | One punchy quote | Hook → Message → Action | One original quote, shown word by word |
| Audience | Europe morning, Asia midday | US morning, India evening | US afternoon, Europe evening |

## How it works (v2, 26/11-2026)

1. **Two scheduled Claude routines** (claude.ai) write the day's text, caption and hashtags:
   13:00 runs `prompts/midday.md`; 07:00 and 20:00 are ONE routine running `prompts/quote.md` - the clock picks
   the slot (a routine created from a Claude session can no longer get Composio access, so the two quote slots
   share the routine that has it). `early.md`/`evening.md` are the same slots for separate routines. All prompts
   are built from `prompts/task_template.md` with `python prompts/build_prompts.py <commit>`.
2. In the Composio workbench the task loads `prompts/renderer_inline.py`, `scripts/xbe_reel.py` and
   `scripts/xbe_pipeline.py` from this repo **at a pinned commit, checked by SHA-256**, and calls:
   - `prepare(slot)` - double-post guard + the last 30 posts (short form) for theme and performance choices;
   - `publish(content, slot)` - guard again, render + quality control, upload, Instagram, verify, Facebook,
     Pinterest (see below);
   - `finish(slot)` - Reels only: Instagram needs 30-120 s to process a video and a workbench cell may run
     180 s, so `publish` can stop at `processing`/`facebook_pending` and `finish` carries on from the saved state.
   The evening Reel (`scripts/xbe_reel.py`, Simon 26/11-2026): the quote fades in word by word with the brand
   fonts, red accents, X watermark and wordmark; the sound is generated with numpy (calm chords for phone
   speakers - no third-party music); ffmpeg is the imageio-ffmpeg wheel pinned by version and SHA-256.
3. The safety rules are code, not the model's judgement: publish only in the slot window (three posts a day
   since 27/11-2026: early 07:00, midday 13:00, evening 20:00 - each window 2 h, Copenhagen time), never if the slot already has a post today or anything
   went out in the last 3 hours, never if QC fails, exactly one publish call with a checked retry, Facebook
   only after a verified Instagram post, and `dry_run=True` never writes to Instagram or Facebook.

## Pinterest (since 29/11-2026)

After a verified Instagram post the early quote and slide 1 of the midday carousel are pinned to the board
"Discipline & Self-Improvement", linked to the Etsy listing (Circle Audit captions: Gumroad). The early run also
posts one product pin a day from `assets/pins/` (2:3, each once, hash-checked like the code; the New Year products from 11/12). From 12/12 to 15/1 (New Year plan, Simon 9/12-2026) the early and the midday run post one each: the unposted product pins, then 60 New Year pins `pin_ny_*` (10 per product, New Year search words in the titles)
to the product boards. A Pinterest error never touches the Instagram/Facebook
result; it is retried once, only after checking that the pin did not go out. The evening Reel's cover is pinned too.

## YouTube Shorts and TikTok (since 29/11-2026)

After Facebook the evening Reel is uploaded as a public YouTube Short and, through Metricool (an approved TikTok
app; free plan ~20 posts a month, so every other day for now), scheduled to TikTok three minutes later. No blind
retry for video: a failure is reported once. AI is disclosed only where a platform requires it (Etsy, KDP).

Since 5/12-2026 the 07:00 quote and the 13:00 carousel go to YouTube too: after the post, the routine runs
`short(slot)` once. The quote becomes a Short with the Reel's word-by-word animation, the carousel a slideshow of
its three slides (the swipe label painted out, a dip to black between slides), each with its own original sound.
`short()` uploads at most once - a cut-off upload is reported, never repeated.
Since 17/12-2026 (c2b4876) the 07:00 Short waits: YouTube's upload quota (Composio's shared project) resets at 09:00
Copenhagen time and was often used up at 07:00. Before 10:00 `short("early")` answers "deferred"; the 13:00 run's
`short("midday")` then uploads its own Short and the 07:00 one (`youtube_early`). If the workbench lost the saved
state since 07:00, the 07:00 Short is rebuilt from the Instagram post (its image(s) and caption without hashtags).
Since 30/12-2026 no routine uploads to YouTube except one daily run at 09:10 (`youtube_daily()`, the morning run
of the comments routine, `prompts/community.md`): the shared quota was used up before 13:00 too. It takes every Instagram post since 22/12 that
is not on the channel (checked against the channel's public feed, no quota), oldest first, at most 6 a run, and stops
at the first failure: the 20:00 Reel as its own video, the 07:00 and 13:00 posts as slideshows of their Instagram
images. A post older than the feed reaches is never uploaded. Only posts missing for over 2 days give a
notification. The direct upload path stays in the code (`YT_ONLY_DAILY = False`) for when xBE has its own Google
project.

Since 5/12-2026 every caption ends with one short call to action ending in "Link in bio." The bio link is the
Linktree (https://linktr.ee/xBetterEverydayx: Etsy, Gumroad, Amazon). Facebook gets the Linktree link (or the product
link on a product day); TikTok and Pinterest leave the line out. YouTube Shorts end the line with "Link on our channel
page." instead, because links in Shorts descriptions and comments are not clickable.

Since 15/12-2026 Facebook gets the evening Reel only (Simon): the 07:00 image and the 13:00 carousel go to Instagram
(and Pinterest/YouTube) but not to Facebook (`FB_IMAGE_POSTS = False`).

## Repo layout

| Path | What |
|---|---|
| `scripts/` | the pinned code (`xbe_pipeline.py`, `xbe_reel.py`), the renderer source and the offline tests |
| `prompts/` | the routine prompts, built from `task_template.md`; `archive/` holds v1 |
| `assets/brand/`, `assets/fonts/` | the original logo, wordmark and fonts (OFL) |
| `assets/pins/` | the 84 Pinterest product pins (marketing images only - the products themselves never go here) |
| `content/` | the test week for the render check |
| `legacy/` | the old GitHub Actions poster and its leftovers, for reference only |

v1 (until 25/11-2026) copied the whole renderer into every run and drove ~18 tool calls; it is kept in
`prompts/archive/` for rollback.

## Brand rules enforced in code (`scripts/xbe_render.py`)

- 1080×1350 (4:5) JPEG, safe margins, minimum readable font sizes.
- Original X mark from `assets/brand/x_mark.png` (cropped from the approved logo,
  never redrawn): 48 % of canvas width, 14 % opacity (11 % on the light variant).
- Original wordmark from `assets/brand/wordmark.png` as bottom signature.
- Colors: black #000000, white #FFFFFF, red #E10600, grey #777777, off-white #F1EEE9.
- Fonts: Montserrat (bold sans – discipline/action) and Playfair Display
  (serif – reflection). Both SIL Open Font License, bundled in `assets/fonts`.
- `*words*` in the text are drawn in brand red.

## Quality control

Rejects: wrong slide count, word counts outside the spec, non-English characters,
repeated words, slides repeating each other, 5–10 hashtag rule, caption limits,
text too similar to anything already published on the profile or to well-known
quotes, watermark size/opacity/proportions outside spec, text outside safe
margins, too-small text, low contrast. The double-post guard is in
`scripts/xbe_pipeline.py` (see "How it works").

## Testing

```
pip install -r requirements.txt
python scripts/render_test_week.py previews   # brand renderer + QC
python scripts/test_pipeline.py               # pipeline with fake Instagram/Facebook - nothing is posted
```

The GitHub workflow `render_check.yml` runs both on every change. It never publishes.

`legacy/` holds the old GitHub Actions poster (it never managed to post), its test images and logo copy, for reference.

## Discount until New Year (Simon 5-6/12-2026)

NOZERO50 gives 50 % on Etsy (coupon until 31/12) and Gumroad (7 products; removed 1/1). Until 31/12 the code adds
"Comment PROOF and we'll DM you 50% off everything until Dec 31." to the Instagram and Facebook text of the 13:00
and 20:00 posts (not on product days: then the product line is the only sales line), the product pins link to Etsy with the coupon built in, and the 20:40 comment routine
(`scripts/xbe_community.py`) sends the code once per person by Meta private reply to genuine PROOF comments.
The same 20:40 routine reads the last day's Etsy mail in the xBE inbox (read only) and tells Simon about billing
problems, new orders and buyer messages (Simon 8/12-2026, after the shop was suspended over an unread bill).

## Product end slide (Simon approved 7/12-2026)

The 07:00 quote and the 13:00 carousel can end with a product slide (`scripts/xbe_endslide.py`, five fixed
templates: discipline, habits, zero, goals, bundle). The writer only picks the key; the code fetches the product's
pin at the pinned commit (hash-checked) and draws the slide in the brand rules. Instagram and Facebook get the
version with "COMMENT PROOF · 50% OFF UNTIL DEC 31" (LINK IN BIO after the promo), the YouTube Short the plain one.
The evening Reel never gets one.

