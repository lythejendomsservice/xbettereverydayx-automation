"""Offline tests of scripts/xbe_pipeline.py - no network, nothing is posted.

The pipeline is exec'd together with prompts/renderer_inline.py, exactly as in the Composio workbench, with
fake run_composio_tool / upload_local_file / requests. Run: python scripts/test_pipeline.py
"""
import datetime as dt
import os
import re
import shutil
import sys
import tempfile
import types

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CPH_WINTER = dt.timezone(dt.timedelta(hours=1))
FAILED = []
FEED = {"xml": None}


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILED.append(name)


def ts(y, mo, d, h, mi, tz=CPH_WINTER):
    """Instagram-style UTC timestamp for a Copenhagen wall-clock time."""
    return dt.datetime(y, mo, d, h, mi, tzinfo=tz).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


def load(script=None, now=None, fake_reel=False, fb_images=True):
    """Fresh workbench-like namespace. script: dict slug -> list of responses (exceptions are raised).
    fake_reel: replace the (slow) video rendering with a stub that writes two small files."""
    os.makedirs("/tmp/xbe_assets", exist_ok=True)
    for f in ["brand/x_mark.png", "brand/wordmark.png", "fonts/Montserrat-ExtraBold.ttf",
              "fonts/Montserrat-Black.ttf", "fonts/Montserrat-SemiBold.ttf", "fonts/PlayfairDisplay.ttf"]:
        shutil.copy(os.path.join(ROOT, "assets", f), os.path.join("/tmp/xbe_assets", os.path.basename(f)))
    calls = []
    script = script or {}

    def run_composio_tool(slug, arguments, account=None):
        calls.append((slug, arguments, account))
        queue = script.get(slug)
        if not queue:
            return None, f"unexpected call {slug}"
        r = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(r, Exception):
            return None, str(r)
        return {"data": r, "successful": True}, None

    uploads = []

    def upload_local_file(path):
        uploads.append(path)
        n = len(uploads)
        return {"s3key": f"key{n}", "s3_url": f"https://backend.composio.dev/api/v3/sl/x{n}"}, None

    class FakeResp:
        def __init__(self, url):
            self.url = url
            self.content = b"x" * 2000

        def close(self):
            pass

    def fake_get(url, **kw):
        r = FakeResp(url.replace("backend.composio.dev/api/v3/sl", "temp.r2.cloudflarestorage.com"))
        if "feeds/videos.xml" in url and FEED.get("xml") is not None:  # the channel's public feed
            r.content = FEED["xml"].encode()
        if "cdn.example/reel" in url:  # an Instagram Reel video
            r.content = b"v" * 20000
        if "/assets/pins/" in url:  # product pins: the real file from this checkout
            r.content = open(os.path.join(ROOT, "assets", "pins", url.rsplit("/", 1)[1]), "rb").read()
        return r

    fake_requests = types.SimpleNamespace(get=fake_get)
    ns = {"__name__": "xbe_test"}
    exec(open(os.path.join(ROOT, "prompts", "renderer_inline.py")).read(), ns)
    exec(open(os.path.join(ROOT, "scripts", "xbe_reel.py")).read(), ns)
    exec(open(os.path.join(ROOT, "scripts", "xbe_endslide.py")).read(), ns)
    exec(open(os.path.join(ROOT, "scripts", "xbe_pipeline.py")).read(), ns)
    ns.update(run_composio_tool=run_composio_tool, upload_local_file=upload_local_file, requests=fake_requests)
    clock = {"t": 0.0}

    def sleep(s):
        clock["t"] += s

    def monotonic():
        clock["t"] += 0.01
        return clock["t"]

    ns["time"] = types.SimpleNamespace(sleep=sleep, monotonic=monotonic)
    ns["REEL_STATE_DIRS"] = [tempfile.mkdtemp(prefix="xbe_state_")]
    ns["FB_IMAGE_POSTS"] = fb_images  # the image path to Facebook stays tested; live it is off (Simon 15/12-2026)
    if now:
        ns["now_cph"] = lambda: now
        ns["_utc_now"] = lambda: now.astimezone(dt.timezone.utc)
    if fake_reel:
        def render_reel(text, style=None, theme_name="dark", out_dir="/tmp/xbe_reel", seed=None, sound=None,
                        template="classic"):
            ns["_last_sound"], ns["_last_template"] = sound, template
            os.makedirs(out_dir, exist_ok=True)
            for name in ("reel.mp4", "cover.jpg"):
                with open(os.path.join(out_dir, name), "wb") as fh:
                    fh.write(b"x" * 1000)
            return {"ok": True, "errors": [], "video": os.path.join(out_dir, "reel.mp4"),
                    "cover": os.path.join(out_dir, "cover.jpg"), "duration": 9.0, "sound": sound,
                    "template": template}
        ns["render_reel"] = render_reel
    return ns, calls, uploads


MORNING = {"type": "morning", "slides": [
    {"text": "Your excuses sound *reasonable* because you wrote them yourself."},
    {"text": "Every delay comes with a story that makes it feel smart: tired, busy, not ready. The story is good. "
             "The *result* is still nothing."},
    {"text": "Do the *first step* before the story starts today."}],
    "caption": "Your excuses sound reasonable because you wrote them yourself.\n\nThe story always makes the delay "
               "feel smart.\nThe result never changes.\n\nWhat's the story you tell yourself most often?",
    "hashtags": ["#xbettereverydayx", "#selfdiscipline", "#noexcuses", "#takeaction", "#mindsetshift"]}
EVENING = {"type": "evening", "slides": [
    {"text": "People who only call when they *need* something are telling you exactly where you stand."}],
    "caption": "People who only call when they need something are telling you exactly where you stand.\n\n"
               "Notice who reaches out when you have nothing to offer.\n\nWho checks on you just because?\n\n"
               "Not sure who's really in your corner? The Circle Audit helps you find out. Link in bio.",
    "hashtags": ["#xbettereverydayx", "#selfrespect", "#realfriends", "#boundaries", "#innercircle"]}

# ---------------------------------------------------------------- guard
ns, _, _ = load()
g = ns["check_guard"]
at = lambda h, mi, d=26: dt.datetime(2026, 11, d, h, mi, tzinfo=CPH_WINTER)  # noqa: E731
yesterday_evening = [{"timestamp": ts(2026, 11, 25, 20, 4), "permalink": "p0"}]
check("early 07:05, last post yesterday evening -> go", g("early", yesterday_evening, at(7, 5)) == [])
r = g("early", [{"timestamp": ts(2026, 11, 26, 7, 2), "permalink": "p1"}] + yesterday_evening, at(7, 9))
check("early 07:09, posted 07:02 -> stop (recent + slot)", len(r) == 2 and "already posted" in r[1], r)
check("early 09:30 -> too late", "too late" in " ".join(g("early", yesterday_evening, at(9, 30))))
check("early 06:40 -> too early", "too early" in " ".join(g("early", yesterday_evening, at(6, 40))))
check("early 06:55 -> within tolerance", g("early", yesterday_evening, at(6, 55)) == [])
today_early = [{"timestamp": ts(2026, 11, 26, 7, 3), "permalink": "e1"}] + yesterday_evening
check("midday 13:05 after early 07:03 -> go", g("midday", today_early, at(13, 5)) == [])
r = g("midday", [{"timestamp": ts(2026, 11, 26, 13, 2), "permalink": "m1"}] + today_early, at(13, 9))
check("midday 13:09, posted 13:02 -> stop", any("already posted" in x for x in r), r)
today_two = [{"timestamp": ts(2026, 11, 26, 13, 4), "permalink": "m1"}] + today_early
check("evening 20:05 after 07 and 13 -> go", g("evening", today_two, at(20, 5)) == [])
r = g("evening", [{"timestamp": ts(2026, 11, 26, 20, 1), "permalink": "v1"}] + today_two, at(20, 6))
check("evening 20:06, posted 20:01 -> stop", any("already posted" in x for x in r), r)
check("evening 22:30 -> too late", "too late" in " ".join(g("evening", today_two, at(22, 30))))
check("a post at 06:11 counts as today's early slot",
      any("already posted" in x for x in g("early", [{"timestamp": ts(2026, 11, 26, 6, 11), "permalink": "o"}], at(7, 30))))
so = ns["slot_of"]
check("slot_of boundaries", [so(at(h, m)) for h, m in [(9, 59), (10, 0), (16, 59), (17, 0), (20, 0)]]
      == ["early", "midday", "midday", "evening", "evening"])
check("dry run ignores the window", g("midday", yesterday_evening, at(23, 30), enforce_window=False) == [])
off = ns["_cph_offset_hours"]
U = dt.timezone.utc
check("DST fallback: winter", off(dt.datetime(2026, 11, 25, 12, tzinfo=U)) == 1)
check("DST fallback: summer", off(dt.datetime(2026, 7, 1, 12, tzinfo=U)) == 2)
check("DST fallback: 29/3 00:59 UTC", off(dt.datetime(2026, 3, 29, 0, 59, tzinfo=U)) == 1)
check("DST fallback: 29/3 01:00 UTC", off(dt.datetime(2026, 3, 29, 1, 0, tzinfo=U)) == 2)
check("DST fallback: 25/10 01:00 UTC", off(dt.datetime(2026, 10, 25, 1, 0, tzinfo=U)) == 1)
check("zoneinfo summer +2", ns["to_cph"](dt.datetime(2026, 7, 1, 4, 0, tzinfo=U)).hour == 6)

# ---------------------------------------------------------------- renderer: punctuation after a red word (26/11-2026)
tok = ns["_tokens"]
check("tokens: '*exits*.' keeps the period on the word", tok("fewer *exits*.") == [("fewer", False), ("exits.", True)])
check("tokens: '*Monday*,' keeps the comma", tok("*Monday*, again") == [("Monday,", True), ("again", False)])
check("tokens: no change without accents", tok("plain text, no accents.") == [("plain", False), ("text,", False),
                                                                              ("no", False), ("accents.", False)])
img, info = ns["render_slide"]("You don't need more motivation. You need fewer *exits*.", "hook", None, "dark", 0, 3)
check("render: no line is only punctuation", all(any(c.isalnum() for c in ln) for ln in info["lines"]), info["lines"])

# ---------------------------------------------------------------- Facebook caption
fb = ns["fb_caption"]
check("evening FB: the Circle Audit line gets its Gumroad link",
      fb("evening", EVENING["caption"]).endswith("Get it here: https://xbettereverydayx.gumroad.com/l/wzidk"))
check("FB: a general call to action gets the Linktree link", fb("midday", "Hook\n\nSerious about change? Link in bio.\n\n#x")
      == "Hook\n\nSerious about change? https://linktr.ee/xBetterEverydayx\n\n#x")
DR_LINE = "Want a plan for the next 30 days? The 30-Day Discipline Reset gives you one hard thing a day. Link in bio."
check("FB: the Discipline Reset line gets its Gumroad link",
      fb("midday", "Hook\n\n" + DR_LINE).endswith("Get it here: https://xbettereverydayx.gumroad.com/l/discipline-reset"))
igc = ns["ig_caption"]
cap = "Hook line\n\nShort line.\n\n" + DR_LINE + "\n\n#xbettereverydayx #discipline"
check("IG: the product line stays when the bio is the store", igc(cap, "https://xbettereverydayx.gumroad.com/")[0] == cap)
check("IG: ... or the product itself", igc(cap, "https://xbettereverydayx.gumroad.com/l/discipline-reset")[0] == cap)
txt, dropped = igc(cap, "https://xbettereverydayx.gumroad.com/l/mzopo")
check("IG: the product line goes when the bio leads to another product, no empty gap left",
      DR_LINE not in txt and dropped == [DR_LINE] and "\n\n\n" not in txt and txt.endswith("#discipline"), repr(txt))
CTA = "Hook line\n\nShort line.\n\nSerious about change? Link in bio.\n\n#xbettereverydayx"
check("IG: with the Linktree in bio, product lines and the call to action stay",
      igc(cap, "https://linktr.ee/xBetterEverydayx")[0] == cap and igc(CTA, "https://linktr.ee/xBetterEverydayx/")[0] == CTA)
check("IG: the call to action goes when the bio leads to a single product", igc(CTA, "https://xbettereverydayx.gumroad.com/l/mzopo")[1] != [])
check("IG: a Circle Audit line goes when the bio is the Discipline Reset",
      igc(EVENING["caption"], "https://xbettereverydayx.gumroad.com/l/discipline-reset")[1] != [])

# ---------------------------------------------------------------- dry run
MEDIA = [{"id": "1", "caption": "Old caption about something else entirely.", "timestamp": ts(2026, 11, 25, 19, 38),
          "media_type": "IMAGE", "like_count": 1, "comments_count": 0, "permalink": "p"}]
ns, calls, uploads = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}]}, now=at(23, 30))
r = ns["publish"](MORNING, "midday", dry_run=True)
check("dry run: ok and 3 images", r["ok"] and r["stage"] == "dry_run_done" and len(r["images"]) == 3, r)
check("dry run: no Instagram/Facebook writes", [c[0] for c in calls] == ["INSTAGRAM_GET_IG_USER_MEDIA"])
p = ns["prepare"]("midday", dry_run=True)
check("prepare dry run: not stopped, 1 recent post", p["stop"] is False and len(p["recent_posts"]) == 1, p)
ns, calls, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}]}, now=at(23, 30))
p = ns["prepare"]("midday")
check("prepare at 23:30: stop (late)", p["stop"] and "late" in p["reasons"][0], p)
r = ns["publish"](MORNING, "midday")
check("publish at 23:30 without dry run: blocked by guard", r["stage"] == "guard" and not r["ok"], r)
check("... and nothing written", all(c[0] in ("INSTAGRAM_GET_IG_USER_MEDIA", "GMAIL_FETCH_EMAILS") for c in calls))

# ---------------------------------------------------------------- real midday carousel run (faked API)
OK_SCRIPT = {
    "INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}],
    "INSTAGRAM_CREATE_CAROUSEL_CONTAINER": [{"id": "c1"}],
    "INSTAGRAM_GET_POST_STATUS": [{"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}],
    "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH": [{"id": "m1"}],
    "INSTAGRAM_GET_IG_MEDIA": [{"id": "m1", "media_type": "CAROUSEL_ALBUM", "permalink": "https://ig/p/m1",
                                "children": {"data": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}}],
    "FACEBOOK_CREATE_MULTI_PHOTO_POST": [{"post_id": "fb1"}],
    "PINTEREST_CREATE_PIN": [{"id": "pin1"}],
}
ns, calls, _ = load({k: list(v) for k, v in OK_SCRIPT.items()}, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
names = [c[0] for c in calls]
check("morning: ok, done, permalink", r["ok"] and r["stage"] == "done" and r["permalink"] == "https://ig/p/m1", r)
check("morning: exactly one container, one publish, one FB post",
      names.count("INSTAGRAM_CREATE_CAROUSEL_CONTAINER") == 1 and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1
      and names.count("FACEBOOK_CREATE_MULTI_PHOTO_POST") == 1, names)
cont = next(c for c in calls if c[0] == "INSTAGRAM_CREATE_CAROUSEL_CONTAINER")
check("morning: 3 children in order with s3 keys",
      [x["name"] for x in cont[1]["child_image_files"]] == ["morning_1.jpg", "morning_2.jpg", "morning_3.jpg"])
check("morning: caption has hashtags after a blank line", cont[1]["caption"].endswith("#mindsetshift")
      and "\n\n#xbettereverydayx" in cont[1]["caption"])
fbc = next(c for c in calls if c[0] == "FACEBOOK_CREATE_MULTI_PHOTO_POST")
check("morning: FB only to the xBE page with 3 direct links", fbc[1]["page_id"] == "1033703049835931"
      and len(fbc[1]["photo_urls"]) == 3 and all("r2.cloudflarestorage" in u for u in fbc[1]["photo_urls"]))
check("morning: accounts are the xBE accounts", all(c[2] in ("instagram_otto-dane", "facebook_stoff-riksha",
                                                              "pinterest_fand-whiles") for c in calls))
pin = next((c for c in calls if c[0] == "PINTEREST_CREATE_PIN"), None)
check("morning: one pin of slide 1 on the quotes board, after Facebook", r["pinterest"] == "ok pin1"
      and names.count("PINTEREST_CREATE_PIN") == 1 and names.index("PINTEREST_CREATE_PIN") > names.index(
          "FACEBOOK_CREATE_MULTI_PHOTO_POST") and pin[1]["board_id"] == "1040964970061175775"
      and pin[1]["media_source"]["source_type"] == "image_base64", (r.get("pinterest"), names))
check("morning: pin title = the hook, no hashtags, no AI label (Simon 28/11), link to Etsy", pin[1]["title"] ==
      MORNING["caption"].split("\n")[0] and "#" not in pin[1]["description"] and "AI" not in pin[1]["description"]
      and "ai_disclosure_values" not in pin[1] and pin[1]["link"].startswith("https://www.etsy.com/listing/"))
check("morning: no product pin at midday", "product_pin" not in r)

# Pinterest fails twice -> Instagram and Facebook stay ok, Pinterest reported as FAILED
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["PINTEREST_CREATE_PIN"] = [RuntimeError("401"), RuntimeError("401 again")]
s["PINTEREST_LIST_PINS"] = [{"items": []}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
check("Pinterest fails twice: IG + FB ok, Pinterest FAILED after one retry", r["ok"] and r["stage"] == "done"
      and r["facebook"].startswith("ok") and r["pinterest"].startswith("FAILED")
      and [c[0] for c in calls].count("PINTEREST_CREATE_PIN") == 2, r)
# Pinterest error, but the pin is there -> no second pin
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["PINTEREST_CREATE_PIN"] = [RuntimeError("timeout")]
s["PINTEREST_LIST_PINS"] = [{"items": [{"id": "p7", "title": MORNING["caption"].split("\n")[0]}]}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
check("Pinterest error + pin found: no second pin", r["pinterest"].startswith("ok (pinned despite")
      and [c[0] for c in calls].count("PINTEREST_CREATE_PIN") == 1, r)
pt = ns["pin_text"]
t, d, link = pt(EVENING["caption"] + "\n\n#xbettereverydayx #x")
check("pin_text: Circle Audit caption links to Gumroad, drops 'Link in bio.' and hashtags",
      link.endswith("/l/wzidk") and "Link in bio" not in d and "#" not in d and t.startswith("People who only call"))

# publish error, but the post went out -> no second publish
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH"] = [RuntimeError("timeout")]
s["INSTAGRAM_GET_IG_USER_MEDIA"] = [{"data": MEDIA}, {"data": [{"id": "m1", "timestamp": dt.datetime.now(
    dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")}]}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
names = [c[0] for c in calls]
check("publish error + post found: no retry", r["ok"] and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1
      and "went out" in " ".join(r["warnings"]), (r, names))

# publish error, nothing out -> exactly one retry
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH"] = [RuntimeError("500"), {"id": "m1"}]
s["INSTAGRAM_GET_IG_USER_MEDIA"] = [{"data": MEDIA}, {"data": MEDIA}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
names = [c[0] for c in calls]
check("publish error + nothing out: exactly one retry", r["ok"]
      and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 2, (r, names))

# container ERROR -> nothing published
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["INSTAGRAM_GET_POST_STATUS"] = [{"status_code": "ERROR"}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
check("container ERROR: not published", not r["ok"] and r["stage"] == "instagram"
      and "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH" not in [c[0] for c in calls], r)

# Facebook error but the post exists -> no second FB post
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["FACEBOOK_CREATE_MULTI_PHOTO_POST"] = [RuntimeError("bad url")]
s["FACEBOOK_GET_PAGE_POSTS"] = [{"data": [{"id": "fbX", "created_time": dt.datetime.now(dt.timezone.utc).strftime(
    "%Y-%m-%dT%H:%M:%S+0000")}]}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
check("FB error + post found: no second FB post", r["ok"] and r["facebook"].startswith("ok (posted despite")
      and [c[0] for c in calls].count("FACEBOOK_CREATE_MULTI_PHOTO_POST") == 1, r)

# Facebook fails twice -> Instagram stays ok, FB reported as FAILED
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["FACEBOOK_CREATE_MULTI_PHOTO_POST"] = [RuntimeError("bad url"), RuntimeError("bad url again")]
s["FACEBOOK_GET_PAGE_POSTS"] = [{"data": []}]
ns, calls, _ = load(s, now=at(13, 9))
r = ns["publish"](MORNING, "midday")
check("FB fails twice: IG ok, FB FAILED, two attempts", r["ok"] and r["facebook"].startswith("FAILED")
      and [c[0] for c in calls].count("FACEBOOK_CREATE_MULTI_PHOTO_POST") == 2, r)

# Friday promo while the bio link points to another product: Instagram without the line, Facebook with the link
PROMO = dict(MORNING, caption=MORNING["caption"] + "\n\n" + DR_LINE)
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["INSTAGRAM_GET_USER_INFO"] = [{"website": "https://xbettereverydayx.gumroad.com/l/mzopo"}]
ns, calls, _ = load(s, now=at(13, 5))
r = ns["publish"](PROMO, "midday")
cc = next(c for c in calls if c[0] == "INSTAGRAM_CREATE_CAROUSEL_CONTAINER")
fbm = next(c for c in calls if c[0] == "FACEBOOK_CREATE_MULTI_PHOTO_POST")
check("promo + wrong bio: posted, Instagram caption without the product line",
      r["ok"] and DR_LINE not in cc[1]["caption"] and cc[1]["caption"].endswith("#mindsetshift"), cc[1]["caption"][-160:])
check("promo + wrong bio: Facebook gets the direct product link, and a warning says why",
      "Get it here: https://xbettereverydayx.gumroad.com/l/discipline-reset" in fbm[1]["message"]
      and any(w.startswith("bio link does not lead") for w in r["warnings"]), r["warnings"])

# quality control failure -> nothing uploaded or posted
bad = dict(MORNING, slides=MORNING["slides"][:2])
ns, calls, uploads = load({k: list(v) for k, v in OK_SCRIPT.items()}, now=at(13, 9))
r = ns["publish"](bad, "midday")
check("QC failure: stage qc, no upload, no post", r["stage"] == "qc" and not uploads
      and [c[0] for c in calls] == ["INSTAGRAM_GET_IG_USER_MEDIA"], r)

# slot already posted today -> guard
s = {k: list(v) for k, v in OK_SCRIPT.items()}
s["INSTAGRAM_GET_IG_USER_MEDIA"] = [{"data": [{"id": "x", "caption": "", "timestamp": ts(2026, 11, 26, 13, 2),
                                               "permalink": "px"}] + MEDIA}]
ns, calls, _ = load(s, now=at(14, 30))
r = ns["publish"](MORNING, "midday")
check("slot already posted today: blocked", r["stage"] == "guard" and not r["ok"], r)

# ---------------------------------------------------------------- the evening Reel (faked API, fake video)
def reel_script(**over):
    s = {
        "INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}],
        "INSTAGRAM_POST_IG_USER_MEDIA": [{"id": "c9"}],
        "INSTAGRAM_GET_POST_STATUS": [{"status_code": "IN_PROGRESS"}, {"status_code": "FINISHED"}],
        "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH": [{"id": "m9"}],
        "INSTAGRAM_GET_IG_MEDIA": [{"id": "m9", "media_type": "VIDEO", "media_product_type": "REELS",
                                    "permalink": "https://ig/reel/m9"}],
        "FACEBOOK_CREATE_VIDEO_POST": [{"id": "v9"}],
        "INSTAGRAM_GET_USER_INFO": [{"website": "https://xbettereverydayx.gumroad.com"}],
        "PINTEREST_CREATE_PIN": [{"id": "rp1"}],
        "YOUTUBE_MULTIPART_UPLOAD_VIDEO": [{"video": {"id": "yt1"}}],
        "METRICOOL_MCP_CREATE_SCHEDULED_POST": [{"data": {"id": 77}}],
    }
    s.update(over)
    return s


ns, calls, uploads = load(reel_script(), now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
names = [c[0] for c in calls]
cont = next(c for c in calls if c[0] == "INSTAGRAM_POST_IG_USER_MEDIA")
fbv = next((c for c in calls if c[0] == "FACEBOOK_CREATE_VIDEO_POST"), None)
check("reel: ok, done, permalink", r["ok"] and r["stage"] == "done" and r["permalink"] == "https://ig/reel/m9"
      and not r["warnings"], r)
check("reel: container is a REELS video with cover, shared to the feed", cont[1]["media_type"] == "REELS"
      and cont[1]["share_to_feed"] is True and cont[1]["video_file"]["s3key"] and cont[1]["video_file"]["mimetype"]
      == "video/mp4" and "r2.cloudflarestorage" in cont[1]["cover_url"] and "alt_text" not in cont[1], cont[1])
check("reel: Instagram keeps 'Link in bio.'", "Link in bio." in cont[1]["caption"])
check("reel: today's sound is passed on (26/11 = calm, the day before the first Reel's march)",
      ns["_last_sound"] == "calm" and r["sound"] == "calm", (ns.get("_last_sound"), r.get("sound")))
check("reel: exactly one publish, video + cover uploaded", names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1
      and [os.path.basename(u) for u in uploads] == ["reel.mp4", "cover.jpg"], (names, uploads))
check("reel: Facebook gets the video with the Gumroad link", fbv and fbv[1]["page_id"] == "1033703049835931"
      and fbv[1]["video"]["s3key"] and "Get it here: https://xbettereverydayx.gumroad.com/l/wzidk" in fbv[1]["description"]
      and "FACEBOOK_CREATE_PHOTO_POST" not in names, fbv)
pins = [c for c in calls if c[0] == "PINTEREST_CREATE_PIN"]
yt = next((c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"), None)
mc = [c for c in calls if c[0] == "METRICOOL_MCP_CREATE_SCHEDULED_POST"]
check("reel: cover pinned (image URL, quotes board), YouTube Short public with #Shorts, after Facebook",
      r["pinterest"] == "ok rp1" and len(pins) == 1 and pins[0][1]["media_source"]["source_type"] == "image_url"
      and "r2.cloudflarestorage" in pins[0][1]["media_source"]["url"] and r["youtube"] == "ok https://youtube.com/shorts/yt1"
      and yt[1]["privacyStatus"] == "public" and yt[1]["title"].endswith("#Shorts") and len(yt[1]["title"]) <= 100
      and yt[1]["videoFile"]["s3key"] and "Link on our channel page." in yt[1]["description"]
      and "gumroad.com" not in yt[1]["description"]
      and names.index("FACEBOOK_CREATE_VIDEO_POST") < names.index("YOUTUBE_MULTIPART_UPLOAD_VIDEO"), (r, names))
d26 = dt.date(2026, 11, 26)
if ns["tiktok_today"](d26):
    import json as _json
    info = _json.loads(mc[0][1]["info"])
    check("reel: TikTok via Metricool, public, video link, no 'Link in bio.', no AI flag", r["tiktok"].startswith("ok scheduled")
          and len(mc) == 1 and info["providers"] == [{"network": "tiktok"}] and "r2.cloudflarestorage" in info["media"][0]
          and "Link in bio" not in info["text"] and "isAigc" not in info["tiktokData"]
          and info["tiktokData"]["privacyOption"] == "PUBLIC_TO_EVERYONE", (r.get("tiktok"), mc))
else:
    check("reel: TikTok skipped on the off day", r["tiktok"].startswith("skipped") and not mc, r.get("tiktok"))
check("tiktok every other day", [ns["tiktok_today"](d26 + dt.timedelta(days=i)) for i in range(4)].count(True) == 2)
fin = ns["finish"]("evening")
check("reel: finish() after done changes nothing", fin["stage"] == "done" and fin["ok"]
      and [c[0] for c in calls].count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1
      and [c[0] for c in calls].count("FACEBOOK_CREATE_VIDEO_POST") == 1, fin)

# Instagram still processing when the cell's time is up -> "processing"; finish() publishes once
s = reel_script(**{"INSTAGRAM_GET_POST_STATUS": [{"status_code": "IN_PROGRESS"}]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
check("reel slow: stage processing, nothing published", r["stage"] == "processing" and not r["ok"]
      and r["container"] == "c9" and "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH" not in [c[0] for c in calls], r)
s["INSTAGRAM_GET_POST_STATUS"] = [{"status_code": "FINISHED"}]
fin = ns["finish"]("evening")
names = [c[0] for c in calls]
check("reel slow: finish() publishes once and posts to Facebook", fin["ok"] and fin["stage"] == "done"
      and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1 and names.count("FACEBOOK_CREATE_VIDEO_POST") == 1
      and names.count("INSTAGRAM_POST_IG_USER_MEDIA") == 1, (fin, names))

# the time runs out after Instagram -> "facebook_pending"; finish() does only Facebook
s = reel_script(**{"INSTAGRAM_GET_POST_STATUS": [{"status_code": "IN_PROGRESS"}] * 22 + [{"status_code": "FINISHED"}]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
check("reel late: Instagram out, Facebook pending", r["ok"] and r["stage"] == "facebook_pending"
      and "FACEBOOK_CREATE_VIDEO_POST" not in [c[0] for c in calls], r)
fin = ns["finish"]("evening")
names = [c[0] for c in calls]
check("reel late: finish() does Facebook + the other platforms once, no second Instagram publish",
      fin["stage"] == "done" and fin["facebook"].startswith("ok") and fin["youtube"].startswith("ok")
      and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1 and names.count("FACEBOOK_CREATE_VIDEO_POST") == 1
      and names.count("YOUTUBE_MULTIPART_UPLOAD_VIDEO") == 1,
      (fin, names))

# the state is gone (new sandbox, nothing saved) -> "lost"
ns, calls, _ = load(reel_script(), now=at(20, 30), fake_reel=True)
fin = ns["finish"]("evening")
check("reel: finish() without a Reel in progress -> lost", fin["stage"] == "lost" and not fin["ok"] and not calls, fin)

# the container fails at Instagram -> nothing published
s = reel_script(**{"INSTAGRAM_GET_POST_STATUS": [{"status_code": "ERROR", "status": "Error: video too short"}]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
check("reel container ERROR: not published", not r["ok"] and r["stage"] == "instagram"
      and "video too short" in " ".join(r["errors"]) and "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH" not in [c[0] for c in calls], r)

# publish reports an error but the Reel went out -> no second publish
OUT = [{"id": "m9", "caption": "", "timestamp": ts(2026, 11, 26, 20, 5), "permalink": "https://ig/reel/m9"}] + MEDIA
s = reel_script(**{"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}, {"data": MEDIA}, {"data": OUT}],
                   "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH": [RuntimeError("timeout"), {"id": "m9"}]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
names = [c[0] for c in calls]
check("reel publish error + Reel found: no retry", r["ok"] and names.count("INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH") == 1
      and any("went out" in w for w in r["warnings"]), (r, names))

# YouTube upload fails in the evening (shared quota used up, 22-25/12-2026) -> deferred, no push-worthy FAILED
s = reel_script(**{"YOUTUBE_MULTIPART_UPLOAD_VIDEO": [RuntimeError("quotaExceeded")]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
check("reel YouTube fails: IG ok, YouTube deferred to tomorrow 13:00 (not FAILED), TikTok still runs",
      r["ok"] and r["stage"] == "done" and r["youtube"].startswith("deferred") and "quotaExceeded" in r["youtube"]
      and r["tiktok"].startswith("ok"), r)

# 13:00 catch-up: evening Reels missing on YouTube are uploaded from Instagram, oldest first, feed checked first
FEED["xml"] = ("<feed><title>x</title><entry><title>Already up there. #Shorts</title>"
               "<published>2026-11-23T20:00:00+00:00</published></entry>"
               "<entry><title>Some other title</title><published>2026-11-21T11:57:00+00:00</published></entry></feed>")
R_UP = {"id": "r1", "media_type": "VIDEO", "timestamp": ts(2026, 11, 23, 19, 56), "caption": "Already up there.\n\n#x"}
R_MISS1 = {"id": "r2", "media_type": "VIDEO", "timestamp": ts(2026, 11, 24, 19, 56),
           "caption": "Some people only call when they need you.\nSave this.\nLink in bio.\n\n#selfrespect #xbe"}
R_MISS2 = {"id": "r3", "media_type": "VIDEO", "timestamp": ts(2026, 11, 25, 19, 57), "caption": "Second missing one.\n\n#a"}
R_MISS3 = {"id": "r4", "media_type": "VIDEO", "timestamp": ts(2026, 11, 22, 19, 57), "caption": "Too old before start.\n\n#a"}
R_IMG = {"id": "i1", "media_type": "IMAGE", "timestamp": ts(2026, 11, 25, 6, 56), "caption": "A morning post.\n\n#a"}
ns, calls, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": [R_UP, R_MISS1, R_MISS2, R_MISS3, R_IMG]}],
                     "INSTAGRAM_GET_IG_MEDIA": [{"id": "r", "media_url": "https://cdn.example/reel.mp4"}],
                     "YOUTUBE_MULTIPART_UPLOAD_VIDEO": [{"video": {"id": "c1"}}, {"video": {"id": "c2"}}]},
                    now=at(13, 6))
ns["REEL_CATCHUP_FROM"] = dt.date(2026, 11, 23)
o = {"warnings": []}
ns["_reel_catchup"](o, *ns["_yt_titles"]())
yts = [c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]
check("catch-up: 2 missing evening Reels uploaded oldest first; the one on YouTube, the old one and images skipped",
      o.get("youtube_reels") == ["24/11: ok https://youtube.com/shorts/c1", "25/11: ok https://youtube.com/shorts/c2"]
      and len(yts) == 2 and yts[0][1]["title"].startswith("Some people only call")
      and "#selfrespect" not in yts[0][1]["description"] and "Link on our channel page." in yts[0][1]["description"], o)
o2 = {"warnings": []}
ttl, since = ns["_yt_titles"]()
ns["_reel_catchup"](o2, {ns["_norm_title"](y[1]["title"]) for y in yts} | ttl, since)
check("catch-up: nothing is uploaded twice", "youtube_reels" not in o2
      and len([c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]) == 2, o2)
ns, calls, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": [R_MISS1, R_MISS2]}],
                     "INSTAGRAM_GET_IG_MEDIA": [{"id": "r", "media_url": "https://cdn.example/reel.mp4"}],
                     "YOUTUBE_MULTIPART_UPLOAD_VIDEO": [RuntimeError("quotaExceeded")]}, now=at(13, 6))
ns["REEL_CATCHUP_FROM"] = dt.date(2026, 11, 23)
o3 = {"warnings": []}
ns["_reel_catchup"](o3, set(), dt.datetime(2026, 11, 20, tzinfo=dt.timezone.utc))
check("catch-up: a failed upload stops the catch-up for today (quota) - one attempt only",
      len(o3["youtube_reels"]) == 1 and o3["youtube_reels"][0].startswith("24/11: FAILED")
      and len([c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]) == 1, o3)
o4 = {"warnings": []}
ns["_reel_catchup"](o4, set(), dt.datetime(2026, 11, 25, 12, 0, tzinfo=dt.timezone.utc))
check("catch-up: a Reel older than the feed reaches is never uploaded (the feed cannot prove it is missing)",
      len(o4.get("youtube_reels", [])) == 1 and o4["youtube_reels"][0].startswith("25/11"), o4)
FEED["xml"] = None

# Facebook video fails and nothing appeared -> FAILED, no second copy
s = reel_script(**{"FACEBOOK_CREATE_VIDEO_POST": [RuntimeError("upload failed")], "FACEBOOK_GET_PAGE_POSTS": [{"data": []}]})
ns, calls, _ = load(s, now=at(20, 4), fake_reel=True)
r = ns["publish"](EVENING, "evening")
check("reel FB fails: IG ok, FB FAILED, one attempt", r["ok"] and r["stage"] == "done" and r["facebook"].startswith("FAILED")
      and [c[0] for c in calls].count("FACEBOOK_CREATE_VIDEO_POST") == 1, r)

# dry run: video + cover links, nothing written
ns, calls, uploads = load(reel_script(), now=at(23, 30), fake_reel=True)
r = ns["publish"](EVENING, "evening", dry_run=True)
check("reel dry run: links, no Instagram/Facebook writes", r["ok"] and r["stage"] == "dry_run_done" and r["video"]
      and r["cover"] and all(c[0] in ("INSTAGRAM_GET_IG_USER_MEDIA", "INSTAGRAM_GET_USER_INFO") for c in calls)
      and len(uploads) == 2, r)

# ---------------------------------------------------------------- the Reel itself (real rendering, no API)
ns, _, _ = load()
tl = ns["reel_timeline"]
check("reel timeline: 6 s minimum, ~9 s for 16 words, 13 s maximum",
      tl(5)[1] == 6.0 and 8.5 <= tl(16)[1] <= 9.5 and tl(25)[1] <= 13.0 and abs(tl(16)[0][1] - tl(16)[0][0] - 0.3) < 1e-9)
lay = ns["reel_layout"]("Most people quit right before the *habit* would have started paying them back for every hard "
                        "morning they gave it, so stay *one more week*.")
check("reel layout: 25 words fit the safe area at a readable size", ns["qc_reel_layout"](lay) == [] and lay["font_size"] >= 46,
      (ns["qc_reel_layout"](lay), lay.get("font_size")))
lay = ns["reel_layout"]("Your *standards* are what you do when nobody is *watching*.", "sans")
check("reel layout: sans is uppercase and fits", lay["lines"][0].isupper() and ns["qc_reel_layout"](lay) == [], lay.get("lines"))
import numpy as np  # noqa: E402
def _rms(x):
    return float(np.sqrt(np.mean(x ** 2)))


def _db(x):
    return 20 * np.log10(max(x, 1e-9))


ACC = 0.25 + 15 * 0.3 + 0.28  # 16 words: the last word is fully shown at 4.73 s
for style in ns["SOUND_STYLES"]:
    snd = ns["make_sound"](9.0, 7, style=style, accent=ACC)
    mono = snd.mean(axis=1)
    phone = _db(_rms(ns["_bandpass"](mono, 48000, 150, 5000)))
    seg = lambda a, b: _rms(mono[int(a * 48000):int(b * 48000)])  # noqa: E731
    check(f"reel sound {style}: 9 s stereo, no clipping, quiet start/end", snd.shape == (432000, 2)
          and np.max(np.abs(snd)) <= 0.9 and np.all(np.isfinite(snd)) and abs(snd[0]).max() < 1e-3
          and abs(snd[-1]).max() < 1e-3)
    check(f"reel sound {style}: loud enough on a phone, mono-safe", -19 <= phone <= -13
          and _rms(mono) / _rms(snd) > 0.8, (phone, _rms(mono) / _rms(snd)))
    if style == "grit":
        check("reel sound grit: the bass drops out, then the hit lands on the last word",
              _db(seg(ACC, ACC + 0.4)) - _db(seg(ACC - 0.4, ACC - 0.05)) >= 6)
    elif style != "calm":
        check(f"reel sound {style}: a hit when the last word lands",
              _db(seg(ACC, ACC + 0.4)) - _db(seg(ACC - 1.2, ACC - 0.6)) >= 3)
snd = ns["make_sound"](9.0, 7, style="march", accent=ACC)
check("reel sound: same seed same sound, new seed new sound",
      np.array_equal(snd, ns["make_sound"](9.0, 7, style="march", accent=ACC))
      and not np.array_equal(snd, ns["make_sound"](9.0, 8, style="march", accent=ACC)))
days = [ns["sound_for_day"](dt.date(2026, 11, 27) + dt.timedelta(days=i)) for i in range(30)]
check("reel sound: the first Reel (27/11) gets march, never the same two days in a row, all five used",
      days[0] == "march" and all(a != b for a, b in zip(days, days[1:])) and set(days) == set(ns["SOUND_STYLES"]))
if shutil.which("ffmpeg"):
    out_dir = tempfile.mkdtemp(prefix="xbe_reel_")
    rr = ns["render_reel"]("Some chapters end without *closure*. You either *grow* anyway, or you keep *rereading* "
                           "them forever.", None, "dark", out_dir)
    from PIL import Image  # noqa: E402
    check("reel render: H.264 + AAC, 1080x1920, length as planned", rr["ok"] and abs(rr["duration"] - 9.03) < 0.1
          and rr["size_mb"] < 50, rr)
    check("reel render: cover 1080x1920 with all words", Image.open(rr["cover"]).size == (1080, 1920)
          and rr["lines"][-1] == "forever.", rr.get("lines"))
else:
    print("skip reel render: no ffmpeg on this machine")

# ---------------------------------------------------------------- real early run (faked API)
EARLY = {"type": "early", "slides": [{"text": "Discipline is remembering what you *want* when you no longer feel like it."}],
         "caption": "Discipline is remembering what you want when you no longer feel like it.\n\nFeelings fade by noon. "
                    "Standards don't.\n\nWhat will you do today even if you don't feel like it?",
         "hashtags": ["#xbettereverydayx", "#selfdiscipline", "#morningmindset", "#standards", "#consistency"]}
s = {
    "INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}],
    "INSTAGRAM_POST_IG_USER_MEDIA": [{"id": "c3"}],
    "INSTAGRAM_GET_POST_STATUS": [{"status_code": "FINISHED"}],
    "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH": [{"id": "m3"}],
    "INSTAGRAM_GET_IG_MEDIA": [{"id": "m3", "media_type": "IMAGE", "permalink": "https://ig/p/m3"}],
    "FACEBOOK_CREATE_PHOTO_POST": [{"id": "2", "post_id": "fb3"}],
}
ns, calls, _ = load(s, now=at(7, 5))
r = ns["publish"](EARLY, "early")
names = [c[0] for c in calls]
check("early: one quote image on Instagram + Facebook", r["ok"] and r["stage"] == "done"
      and names.count("INSTAGRAM_POST_IG_USER_MEDIA") == 1 and names.count("FACEBOOK_CREATE_PHOTO_POST") == 1, (r, names))
check("early: no carousel calls", "INSTAGRAM_CREATE_CAROUSEL_CONTAINER" not in names)
check("early before 29/11: quote pinned (fails in this fake - no Pinterest script), no product pin yet",
      r["pinterest"].startswith("FAILED") and r["product_pin"].startswith("none"), r)

# early on 29/11 and 30/11: quote pin + the day's product pin (the real file, hash-checked)
s_pin = dict(s, PINTEREST_CREATE_PIN=[{"id": "q1"}, {"id": "pp1"}], PINTEREST_LIST_PINS=[{"items": []}])
ns, calls, _ = load({k: list(v) for k, v in s_pin.items()}, now=dt.datetime(2026, 11, 29, 7, 5, tzinfo=CPH_WINTER))
r = ns["publish"](EARLY, "early")
pins = [c for c in calls if c[0] == "PINTEREST_CREATE_PIN"]
check("early 29/11: quote pin + product pin 1 (Discipline Reset) on the products board",
      r["pinterest"] == "ok q1" and r["product_pin"] == "ok pp1 pin_rs_1.jpg" and len(pins) == 2
      and pins[1][1]["board_id"] == "1040964970061175774"
      and pins[1][1]["link"] == ns["ETSY"]["discipline reset"] + "?coupon=NOZERO50"
      and "AI" not in pins[1][1]["description"], r)
ns, calls, _ = load({k: list(v) for k, v in s_pin.items()}, now=dt.datetime(2026, 11, 30, 7, 5, tzinfo=CPH_WINTER))
r = ns["publish"](EARLY, "early")
check("early 30/11: product pin 2 is the 2027 Habit Tracker", r["product_pin"].endswith("pin_ht_1.jpg"), r)
s2 = dict(s_pin, PINTEREST_LIST_PINS=[{"items": [{"id": "x", "title": ns["PRODUCT_PINS"][1][4]}]}])
ns, calls, _ = load({k: list(v) for k, v in s2.items()}, now=dt.datetime(2026, 11, 30, 7, 5, tzinfo=CPH_WINTER))
r = ns["publish"](EARLY, "early")
check("early: today's product pin already on the board -> skipped, not pinned twice",
      r["product_pin"].startswith("skipped") and [c[0] for c in calls].count("PINTEREST_CREATE_PIN") == 1, r)
ppf = ns["product_pin_for"]
check("product pins: one a day from 29/11 (early only), New Year products from 11/12",
      ppf(dt.date(2026, 11, 28)) is None and ppf(dt.date(2026, 12, 10))[0] == "pin_nzd_4.jpg"
      and ppf(dt.date(2026, 12, 11))[0] == "pin_bd_1.jpg" and ppf(dt.date(2026, 12, 11), "midday") is None
      and len({p[0] for p in ns["PRODUCT_PINS"]}) == 24 and all(p[3] in ns["ETSY"] for p in ns["PRODUCT_PINS"]))
allp = ns["PRODUCT_PINS"] + ns["NY_PINS"]
days = [dt.date(2026, 12, 12) + dt.timedelta(days=k) for k in range(35)]
seq = [ppf(d, sl) for d in days for sl in ("early", "midday")]
check("New Year pins: two a day 12/12-15/1 (early + midday), the 11 unposted product pins first, never twice, "
      "none on the evening run or after 15/1",
      ppf(dt.date(2026, 12, 12))[0] == "pin_wp_1.jpg" and ppf(dt.date(2026, 12, 12), "midday")[0] == "pin_gw_1.jpg"
      and all(seq) and len({p[0] for p in seq}) == 70 and seq[11][0] == ns["NY_PINS"][0][0]
      and ppf(dt.date(2026, 12, 20), "evening") is None and ppf(dt.date(2027, 1, 16)) is None
      and len(ns["NY_PINS"]) == 60 and all(p[3] in ns["ETSY"] for p in ns["NY_PINS"])
      and all(seq[k][3] != seq[k + 1][3] for k in range(11, 69)))
import hashlib  # noqa: E402
check("product pins: every file exists and matches its hash, texts fit Pinterest limits", all(
    hashlib.sha256(open(os.path.join(ROOT, "assets", "pins", p[0]), "rb").read()).hexdigest() == p[1]
    for p in allp) and all(len(p[4]) <= 100 and len(p[5]) + 60 <= 800 for p in allp)
    and len({p[4] for p in allp}) == len(allp))

s_mid = dict(OK_SCRIPT, PINTEREST_CREATE_PIN=[{"id": "q2"}, {"id": "pp2"}], PINTEREST_LIST_PINS=[{"items": []}])
ns, calls, _ = load({k: list(v) for k, v in s_mid.items()}, now=dt.datetime(2026, 12, 12, 13, 9, tzinfo=CPH_WINTER))
r9 = ns["publish"](MORNING, "midday")
pins9 = [c for c in calls if c[0] == "PINTEREST_CREATE_PIN"]
check("midday 12/12: slide-1 pin + the day's second product pin (hash-checked), Etsy link with the coupon",
      r9.get("product_pin") == "ok pp2 pin_gw_1.jpg" and len(pins9) == 2
      and pins9[1][1]["link"].startswith(ns["ETSY"]["2027 goal workbook"]), r9)

# ---------------------------------------------------------------- prompts: which slot each routine posts
def slot_lines(name):
    text = open(os.path.join(ROOT, "prompts", name)).read()
    return [ln for ln in text.splitlines() if ln.startswith("SLOT = ")], text


lines, text = slot_lines("quote.md")
check("quote.md: the same slot line in all four cells (load, publish, finish, short)", len(lines) == 4
      and len(set(lines)) == 1 and "finish(SLOT)" in text and "short(SLOT)" in text and "@@" not in text, lines)
check("quote.md: no unfilled placeholders", "{{" not in text and "@@" not in text)


def quote_slot(h, mi):
    ns_q = {"now_cph": lambda: at(h, mi)}
    exec(lines[0], ns_q)
    return ns_q["SLOT"]


check("quote.md: 06:55 and 07:05 -> early, 20:05 -> evening",
      [quote_slot(6, 55), quote_slot(7, 5), quote_slot(20, 5)] == ["early", "early", "evening"])
check("quote.md: split at 14:00", [quote_slot(13, 59), quote_slot(14, 0)] == ["early", "evening"])
ns, _, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": yesterday_evening}]}, now=at(7, 5))
check("quote.md at 07:05: prepare(early) says go", ns["prepare"](quote_slot(7, 5))["stop"] is False)
ns, _, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": today_two}]}, now=at(20, 5))
check("quote.md at 20:05: prepare(evening) says go", ns["prepare"](quote_slot(20, 5))["stop"] is False)
for name, slot, cells in [("midday.md", "midday", 3), ("early.md", "early", 3), ("evening.md", "evening", 4)]:
    lines_s, text_s = slot_lines(name)
    check(f"{name}: SLOT = \"{slot}\" in all {cells} cells, finish step only for the Reel, Short step everywhere",
          lines_s == [f'SLOT = "{slot}"'] * cells and ("finish(SLOT)" in text_s) == (cells == 4)
          and "short(SLOT)" in text_s, lines_s)
mid = open(os.path.join(ROOT, "prompts", "midday.md")).read()
check("midday.md: Discipline Reset only on Tuesday and Friday, not posted to Facebook (Reels only since 15/12)",
      "The 30-Day Discipline Reset" in mid and "Tuesday (weekday 2) and Friday (weekday 5)" in mid
      and "Facebook gets only the evening Reel - this post is not posted there." in mid
      and 'turned into the Gumroad link' not in mid)
for name in ("early.md", "midday.md", "evening.md", "quote.md"):
    text_s = open(os.path.join(ROOT, "prompts", name)).read()
    check(f"{name}: pins the Reel module too", text_s.count('"scripts/xbe_reel.py"') == text_s.count("XBE_COMMIT = ") >= 2)

# ---------------------------------------------------------------- YouTube Shorts for 07 and 13 (5/12-2026)
day = dt.date(2026, 12, 5)
check("shorts: sounds differ from the day's Reel and from each other",
      len({ns["sound_for_day"](day), ns["sound_for_short"](day, "early"), ns["sound_for_short"](day, "midday")}) == 3)
s_sh = dict(s, YOUTUBE_MULTIPART_UPLOAD_VIDEO=[{"video": {"id": "yt7"}}])
ns, calls, _ = load({k: list(v) for k, v in s_sh.items()}, now=at(7, 5), fake_reel=True)
r = ns["publish"](EARLY, "early")
check("shorts: publish (early) saves the Short, does not upload it", r["short"].startswith("pending")
      and "YOUTUBE_MULTIPART_UPLOAD_VIDEO" not in [c[0] for c in calls], r)
r0 = ns["short"]("early")
r0b = ns["short"]("early")
check("shorts: at 07:05 the early Short waits for YouTube's quota reset (09:00) - nothing uploaded, no error",
      r0["ok"] and r0["youtube"].startswith("deferred") and r0b["youtube"].startswith("deferred")
      and "YOUTUBE_MULTIPART_UPLOAD_VIDEO" not in [c[0] for c in calls], (r0, r0b))
ns["now_cph"] = lambda: at(13, 5)
r1 = ns["short"]("early")
r2 = ns["short"]("early")
yt = [c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]
check("shorts: after 10:00 the early Short goes on YouTube exactly once, public, #Shorts title, Reel animation", r1["ok"]
      and r1["youtube"] == "ok https://youtube.com/shorts/yt7" and r2["youtube"] == r1["youtube"] and len(yt) == 1
      and yt[0][1]["privacyStatus"] == "public" and yt[0][1]["title"].endswith("#Shorts")
      and ns["_last_sound"] == ns["sound_for_short"](at(7, 5).date(), "early"), (r1, r2))
o = {"warnings": []}
ns["_early_catchup"](o)
check("shorts: the 13:00 catch-up skips an early Short that is already up", "youtube_early" not in o
      and len([c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]) == 1, o)
check("shorts: evening needs none, no saved post -> lost", ns["short"]("evening")["youtube"].startswith("not needed")
      and load(now=at(13, 5))[0]["short"]("midday")["stage"] == "lost")
st = ns["_load_key"](ns["_short_key"]("early"))
st["youtube"] = "started"
ns["_save_reel"](st)
r3 = ns["short"]("early")
check("shorts: a cut-off upload is never repeated", not r3["ok"] and r3["warnings"] and len(
      [c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"]) == 1, r3)
EARLY_IG = {"id": "e1", "caption": "Proof beats motivation.\nShow up anyway.\nReady to stop waiting? Link in bio.\n\n"
            "#motivation #xbettereverydayx", "timestamp": ts(2026, 11, 26, 7, 2), "media_type": "IMAGE",
            "like_count": 0, "comments_count": 0, "permalink": "pe"}
s_mid = dict(OK_SCRIPT, YOUTUBE_MULTIPART_UPLOAD_VIDEO=[{"video": {"id": "yt13"}}, {"video": {"id": "yt07"}}],
             INSTAGRAM_GET_IG_USER_MEDIA=[{"data": MEDIA}, {"data": [EARLY_IG] + MEDIA}],
             INSTAGRAM_GET_IG_MEDIA=OK_SCRIPT["INSTAGRAM_GET_IG_MEDIA"] + [
                 {"id": "e1", "media_type": "IMAGE", "media_url": "https://cdn.example/e1.jpg"}])
ns, calls, _ = load({k: list(v) for k, v in s_mid.items()}, now=at(13, 5), fake_reel=True)
seen = {}


def fake_slideshow(paths, theme_name="dark", out_dir="/tmp/xbe_short", seed=None, sound=None):
    seen.update(paths=list(paths), sound=sound)
    seen.setdefault("all", []).append(list(paths))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "short.mp4"), "wb") as fh:
        fh.write(b"x" * 1000)
    return {"ok": True, "errors": [], "video": os.path.join(out_dir, "short.mp4"), "duration": 11.2, "sound": sound}


ns["render_slideshow"] = fake_slideshow
r = ns["publish"](MORNING, "midday")
shutil.rmtree(ns["OUT_DIR"], ignore_errors=True)  # the Short must not depend on /tmp/xbe_out surviving
r1 = ns["short"]("midday")
check("shorts: midday carousel -> slideshow of the 3 kept slides -> YouTube once", r["ok"] and r1["ok"]
      and len(seen["all"][0]) == 3 and all(os.path.exists(x) for x in seen["all"][0])
      and r1["youtube"] == "ok https://youtube.com/shorts/yt13", (r, r1))
check("shorts: the 13:00 run also uploads the deferred 07:00 Short (state lost -> rebuilt from Instagram)",
      r1.get("youtube_early", "").startswith("ok") and [c[0] for c in calls].count("YOUTUBE_MULTIPART_UPLOAD_VIDEO") == 2
      and len(seen["paths"]) == 1 and any(c[0] == "INSTAGRAM_GET_IG_MEDIA" and "media_url" in c[1]["fields"]
                                          for c in calls), (r1, [c[0] for c in calls]))
ycap = [c for c in calls if c[0] == "YOUTUBE_MULTIPART_UPLOAD_VIDEO"][-1][1]
check("shorts: the rebuilt 07:00 Short keeps the caption, drops the hashtags", "#motivation" not in ycap["description"]
      and ycap["title"].startswith("Proof beats"), ycap)
ns, calls, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}]}, now=at(13, 5), fake_reel=True)
ns["render_slideshow"] = fake_slideshow
r = ns["publish"](MORNING, "midday", dry_run=True)
r1 = ns["short"]("midday", dry_run=True)
check("shorts: dry run renders and uploads the Short, posts nothing", r1["ok"] and r1["stage"] == "dry_run_done"
      and all(c[0] == "INSTAGRAM_GET_IG_USER_MEDIA" for c in calls), r1)
if shutil.which("ffmpeg"):
    ns, _, _ = load()
    out_dir = tempfile.mkdtemp(prefix="xbe_car_")
    res = ns["render"](dict(MORNING), out_dir, [])
    sr = ns["render_slideshow"](res["files"], "dark", os.path.join(out_dir, "short"), sound="calm")
    check("shorts render: carousel slideshow H.264 + AAC 1080x1920, 11.2 s", res["ok"] and sr["ok"]
          and abs(sr["duration"] - 11.2) < 0.1, sr)
    sr4 = ns["render_slideshow"](res["files"] + [res["files"][0]], "dark", os.path.join(out_dir, "short4"), sound="march")
    check("shorts render: 4 slides (carousel + end slide) fit the sound, <= 12.6 s", sr4["ok"]
          and sr4["duration"] <= 12.7, sr4)

# ---------------------------------------------------------------- weekly report collector (5/12-2026)
NOW_R = dt.datetime(2026, 12, 6, 9, 17, tzinfo=dt.timezone.utc)
FAKE = {
    "INSTAGRAM_GET_USER_INFO": {"followers_count": 424},
    "INSTAGRAM_GET_IG_USER_MEDIA": {"data": [
        {"id": "a", "caption": "Hook A\nmore", "media_type": "IMAGE", "media_product_type": "FEED",
         "timestamp": "2026-12-05T05:56:27+0000", "permalink": "pa", "like_count": 2, "comments_count": 1},
        {"id": "b", "caption": "Hook B", "media_type": "VIDEO", "media_product_type": "REELS",
         "timestamp": "2026-11-27T18:56:27+0000", "permalink": "pb", "like_count": 1, "comments_count": 0},
        {"id": "c", "caption": "Old", "media_type": "IMAGE", "timestamp": "2026-11-01T05:56:27+0000"}]},
    "INSTAGRAM_GET_IG_MEDIA_INSIGHTS": {"data": [{"name": "reach", "values": [{"value": 10}]},
                                                 {"name": "saved", "values": [{"value": 1}]}]},
    "FACEBOOK_GET_PAGE_POSTS": {"data": [{"created_time": "2026-12-05T12:00:00+0000", "message": "Hook F",
                                          "insights": {"data": [{"name": "post_media_view", "period": "lifetime",
                                                                 "values": [{"value": 40}]}]},
                                          "reactions": {"summary": {"total_count": 3}}}]},
    "YOUTUBE_LIST_CHANNELS": {"items": [{"statistics": {"subscriberCount": "36", "viewCount": "100"}}]},
    "YOUTUBE_LIST_CHANNEL_VIDEOS": {"items": [{"snippet": {"publishedAt": "2026-12-04T18:57:28Z",
                                                           "resourceId": {"videoId": "v1"}, "description": "Hook Y"}}]},
    "YOUTUBE_GET_VIDEO_DETAILS_BATCH": {"items": [{"id": "v1", "statistics": {"viewCount": "784", "likeCount": "9"}}]},
    "METRICOOL_MCP_GET_ANALYTICS_DATA_BY_METRICS": {"rows": [["20261202190829", "u", "Hook T", "512", "4", "0", "0",
                                                              "0", "0.1", "3.2", "500"]]},
    "PINTEREST_LIST_PINS": {"items": [{"title": "P", "pin_metrics": {"90d": {"impression": 5, "save": 1}}}]},
    "GUMROAD_GET_SALES": {"sales": [{"created_at": "2026-12-04T10:00:00Z", "product_name": "Bundle", "price": 899}]},
    "GMAIL_FETCH_EMAILS": {"messages": [{"subject": "You made a sale on Etsy", "messageTimestamp": "2026-12-03T10:00:00Z"},
                                        {"subject": "xBetterEverydayx: This week in your shop",
                                         "messageTimestamp": "2026-12-04T10:00:00Z",
                                         "messageText": "Visits to your\r\nshop\r\n\r\n-----\r\n2\r\n"}]},
}
rns = {"__name__": "xbe_report_test"}
exec(open(os.path.join(ROOT, "scripts", "xbe_report.py")).read(), rns)
rcalls = []


def fake_rc(slug, args, account=None):
    rcalls.append(slug)
    if slug == "PINTEREST_LIST_PINS" and rns.get("_pin_fail"):
        return None, "boom"
    return {"successful": True, "data": FAKE[slug]}, None


rns["run_composio_tool"] = fake_rc
R = rns["collect"](NOW_R)
S = rns["summary"](R)
check("report: every platform collected, nothing failed", R["errors"] == [] and all(R[k] for k in rns["PLATFORMS"]), R["errors"])
check("report: Instagram split into this week / last week, old posts left out, insights read",
      S["instagram"]["this_week"]["posts"] == 1 and S["instagram"]["last_week"]["posts"] == 1
      and S["instagram"]["this_week"]["reach"] == 10 and S["instagram"]["followers"] == 424, S["instagram"])
check("report: Facebook, YouTube, TikTok and Pinterest numbers", S["facebook"]["this_week"]["views"] == 40
      and S["youtube"]["this_week"]["views"] == 784 and S["youtube"]["subscribers"] == 36
      and S["tiktok"]["this_week"]["views"] == 512 and R["tiktok"]["videos"][0]["for_you_share"] == 0.98
      and S["pinterest"]["impressions"] == 5, S)
check("report: sales - Gumroad in dollars, Etsy sale and visits from the mails, KDP unknown",
      S["sales"]["gumroad_usd_this_week"] == 8.99 and S["sales"]["etsy_this_week"] == 1
      and S["sales"]["etsy_visits_week"] == 2 and S["sales"]["kdp"].startswith("unknown"), S["sales"])
check("report: only reads (no create/post/send/delete calls)",
      not any(re.search(r"CREATE|POST_IG|PUBLISH|SEND|DELETE|UPLOAD|UPDATE", c) for c in rcalls), rcalls)
rns["_pin_fail"] = True
R2 = rns["collect"](NOW_R)
check("report: a failing platform is reported, the rest still comes back",
      R2["pinterest"] is None and R2["errors"][0].startswith("pinterest") and R2["instagram"], R2["errors"])
rep_md = open(os.path.join(ROOT, "prompts", "weekly_report.md")).read()
check("weekly_report.md: pins xbe_report.py by commit + SHA-256, learnings markers, read-only",
      "scripts/xbe_report.py" in rep_md and "HASH MISMATCH" in rep_md and "XBE-LEARNINGS-START" in rep_md
      and "{{" not in rep_md and "KUN" in rep_md)

# ---------------------------------------------------------------- report lessons -> posts (5/12-2026)
lf = ns["learnings_from"]
html = ("<p>Rapport</p><p>XBE-LEARNINGS-START</p><ul><li>- Boundaries hooks did best on TikTok</li>"
        "<li>&nbsp;</li><li>Carousels: lead with a question</li></ul><p>XBE-LEARNINGS-END</p>")
check("learnings: lines between the markers, HTML stripped", lf(html) == ["Boundaries hooks did best on TikTok",
                                                                          "Carousels: lead with a question"], lf(html))
check("learnings: no markers -> nothing; at most 6 lines of 160 chars", lf("no markers") == [] and
      len(lf("XBE-LEARNINGS-START\n" + "\n".join("x" * 300 for _ in range(9)) + "\nXBE-LEARNINGS-END")) == 6
      and all(len(x) <= 160 for x in lf("XBE-LEARNINGS-START\n" + "y" * 300 + "\nXBE-LEARNINGS-END")))
ns_l, calls_l, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}],
                         "GMAIL_FETCH_EMAILS": [{"messages": [{"messageText": html}]}]}, now=at(13, 2))
p = ns_l["prepare"]("midday")
gm = [c for c in calls_l if c[0] == "GMAIL_FETCH_EMAILS"]
check("prepare: reads only our own report ('from:me') and returns its lessons",
      p["learnings"][0].startswith("Boundaries") and "from:me" in gm[0][1]["query"], p.get("learnings"))
ns_l, _, _ = load({"INSTAGRAM_GET_IG_USER_MEDIA": [{"data": MEDIA}]}, now=at(13, 2))
check("prepare: no report or an error -> empty lessons, the run goes on", ns_l["prepare"]("midday")["learnings"] == [])
boot_s = open(os.path.join(ROOT, "prompts", "midday.md")).read()
check("prompts: the pipeline is loaded fresh in every cell (no 'already loaded' shortcut)",
      "XBE_LOADED" not in boot_s and boot_s.count("exec(_b.decode") == boot_s.count("XBE_COMMIT = "))

# ---------------------------------------------------------------- comments + keyword DM (5/12-2026)
cns = {"__name__": "xbe_community_test"}
exec(open(os.path.join(ROOT, "scripts", "xbe_community.py")).read(), cns)
cns["STATE_DIRS"] = [tempfile.mkdtemp(prefix="xbe_comm_")]
check("community: the promo is switched on (tested 6/12, both shops have the code)", cns["PROMO"]["active"] is True)
cns["PROMO"]["active"] = False
NOW_C = dt.datetime(2026, 12, 6, 19, 40, tzinfo=dt.timezone.utc)
CF = {
    "INSTAGRAM_GET_IG_USER_MEDIA": {"data": [{"id": "m1", "caption": "Hook", "timestamp": "2026-12-06T12:00:00+0000",
                                              "permalink": "p1"}]},
    "INSTAGRAM_GET_IG_MEDIA_COMMENTS": {"data": [
        {"id": "c1", "text": "This hit hard, proof that I needed it", "username": "anna", "from": {"id": "u1"},
         "timestamp": "2026-12-06T13:00:00+0000"},
        {"id": "c2", "text": "Love it", "username": "bob", "from": {"id": "u2"}, "timestamp": "2026-12-06T13:00:00+0000",
         "replies": {"data": [{"username": "xbettereverydayx", "text": "Thanks Bob"}]}},
        {"id": "c3", "text": "mine", "username": "xbettereverydayx", "timestamp": "2026-12-06T13:00:00+0000"}]},
    "FACEBOOK_GET_PAGE_POSTS": {"data": [{"id": "1033703049835931_9", "message": "Hook F", "permalink_url": "pf"}]},
    "FACEBOOK_GET_COMMENTS": {"data": [{"id": "f1", "message": "PROOF", "from": {"id": "fu1", "name": "Carl"},
                                        "created_time": "2026-12-06T14:00:00+0000"}]},
    "YOUTUBE_LIST_CHANNEL_VIDEOS": {"items": [{"snippet": {"publishedAt": "2026-12-06T12:00:00Z", "title": "T",
                                                           "resourceId": {"videoId": "v1"}}}]},
    "YOUTUBE_LIST_COMMENT_THREADS2": {"items": [{"snippet": {"topLevelComment": {"id": "y1", "snippet": {
        "authorDisplayName": "Dee", "authorChannelId": {"value": "UCx"}, "textDisplay": "proof",
        "publishedAt": "2026-12-06T15:00:00Z"}}}}]},
    "INSTAGRAM_GET_IG_COMMENT_REPLIES": {"data": []},
    "INSTAGRAM_POST_IG_COMMENT_REPLIES": {"id": "r1"}, "FACEBOOK_CREATE_COMMENT": {"id": "r2"},
    "YOUTUBE_CREATE_COMMENT_REPLY": {"id": "r3"},
    "GMAIL_FETCH_EMAILS": {"messages": [
        {"subject": "IMPORTANT: Your payment failed", "messageText": "", "messageTimestamp": "2026-12-06T10:00:00Z"},
        {"subject": "Your account xBetterEverydayx has been suspended", "messageTimestamp": "2026-12-06T11:00:00Z"},
        {"subject": "You made a sale on Etsy - Ship by Dec 10 [$4.50, Order #123]", "messageTimestamp": "2026-12-06T12:00:00Z"},
        {"subject": "Etsy Conversations: new message from Anna", "messageTimestamp": "2026-12-06T13:00:00Z"},
        {"subject": "This week in your shop", "messageTimestamp": "2026-12-06T14:00:00Z"},
        {"subject": "You made a sale on Etsy - old", "messageTimestamp": "2026-12-01T12:00:00Z"}]},
}
ccalls, dms = [], []
cns["run_composio_tool"] = lambda slug, args, account=None: (ccalls.append(slug) or {"successful": True, "data": CF[slug]}, None)
IG_OWNER = ["xbettereverydayx"]
cns["proxy_execute"] = lambda method, ep, tk, body=None, **k: (({"username": IG_OWNER[0]}, None) if ep == "/me" else
                                                              (dms.append((tk, ep, body)) or {"message_id": "dm1"}, None))
check("community: keyword matches as a word only", cns["has_keyword"]("proof!") and cns["has_keyword"]("PROOF")
      and not cns["has_keyword"]("waterproof jacket") and not cns["has_keyword"]("proofread"))
check("community: reply rules (no links, hashtags, all caps; 3-25 words)",
      cns["valid_message"]("Glad it landed, Anna. Keep going.") is None and cns["valid_message"]("Thanks!") == "length"
      and cns["valid_message"]("See linktr.ee/x and https://x.com now ok") and cns["valid_message"]("YOU GOT THIS KING NOW"))
col = cns["collect"](NOW_C)
ids = {c["comment_id"] for c in col["comments"]}
check("community: collects IG, FB, YouTube; skips our own and already answered comments",
      ids == {"c1", "f1", "y1"} and col["errors"] == [], (ids, col["errors"]))
shop = col["shop"]
check("community: shop inbox sorts the last day's Etsy mail into billing / order / message, ignores the rest",
      [len(shop["billing"]), len(shop["order"]), len(shop["message"])] == [2, 1, 1]
      and "Order #123" in shop["order"][0]["subject"], (shop, NOW_C))
check("community: keyword only counts on Instagram and Facebook (YouTube has no DM)",
      {c["comment_id"]: c["keyword"] for c in col["comments"]} == {"c1": True, "f1": True, "y1": False})
plan = {"replies": [{"platform": "instagram", "comment_id": "c1", "message": "Glad it landed, Anna. Keep showing up."},
                    {"platform": "youtube", "comment_id": "y1", "message": "Proof beats motivation, Dee. Every day."}],
        "dm": ["c1", "f1"]}
r = cns["act"](plan, NOW_C)
check("community: replies posted once; no DM while the promo is not live",
      len(r["replied"]) == 2 and dms == [] and all(s["why"] == "promo not live" for s in r["skipped"]), r)
r2 = cns["act"](plan, NOW_C)
check("community: a second run never replies to the same comment again",
      r2["replied"] == [] and ccalls.count("INSTAGRAM_POST_IG_COMMENT_REPLIES") == 1, r2)
cns["PROMO"]["active"] = True
r3 = cns["act"]({"replies": [{"platform": "facebook", "comment_id": "f1", "message": "Check your DMs - the code is on its way."}],
                 "dm": ["c1", "f1", "y1"]}, NOW_C)
check("community: promo live -> DM only with a public reply; a keyword comment answered earlier counts as handled",
      [d["comment_id"] for d in r3["dms"]] == ["f1"] and len(dms) == 1 and dms[0][0] == "facebook"
      and dms[0][2]["recipient"]["comment_id"] == "f1" and "NOZERO50" in dms[0][2]["message"]["text"], r3)
r4 = cns["act"]({"dm": ["c1", "f1"]}, NOW_C)
check("community: the code is never sent twice", r4["dms"] == [] and len(dms) == 1, r4)
import shutil as _sh  # noqa: E402
_sh.rmtree(cns["STATE_DIRS"][0])  # the log is gone (another sandbox): the public replies still stop a second DM
CF["FACEBOOK_GET_COMMENTS"]["data"][0]["comments"] = {"data": [{"from": {"id": "1033703049835931"}}]}
c5 = {c["comment_id"]: c for c in cns["collect"](NOW_C)["comments"]}
r5 = cns["act"]({"replies": [{"platform": "facebook", "comment_id": "f1", "message": "Check your DMs - the code is on its way."}],
                 "dm": ["f1"]}, NOW_C)
check("community: without the log, a keyword comment we already answered never gets a second DM",
      r5["dms"] == [] and len(dms) == 1 and ("f1" not in c5 or c5["f1"]["code_sent"]), (r5, c5.get("f1")))
CF["INSTAGRAM_GET_IG_MEDIA_COMMENTS"]["data"].append({"id": "c7", "text": "PROOF", "username": "eve", "from": {"id": "u7"},
                                                     "timestamp": "2026-12-06T16:00:00+0000"})
IG_OWNER[0] = "missabby_02"  # 10/12-2026: another brand's Instagram became Composio's default connection
n_dm, n_rep = len(dms), ccalls.count("INSTAGRAM_POST_IG_COMMENT_REPLIES")
r7 = cns["act"]({"replies": [{"platform": "instagram", "comment_id": "c7", "message": "Check your DMs - the code is on its way."}],
                 "dm": ["c7"]}, NOW_C)
check("community: Instagram DM held back (and its 'check your DMs' reply too) when the default connection is not xBE",
      r7["dms"] == [] and r7["replied"] == [] and len(dms) == n_dm
      and ccalls.count("INSTAGRAM_POST_IG_COMMENT_REPLIES") == n_rep
      and any("missabby_02" in e for e in r7["errors"]), r7)
IG_OWNER[0] = "xbettereverydayx"
check("community: no DM without a public reply in the same run", cns["act"]({"dm": ["c9"]}, NOW_C)["dms"] == [])
check("community: promo ends after its last day", not cns["promo_live"](dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)))
cns["PROMO"]["active"] = False

com_md = open(os.path.join(ROOT, "prompts", "community.md")).read()
check("community.md: pins xbe_community.py in both cells, act() once, never calls platform tools directly",
      com_md.count('"scripts/xbe_community.py"') == 2 and com_md.count("HASH MISMATCH") == 2 and "act(PLAN)" in com_md
      and "ONCE" in com_md and "@@" not in com_md)

# ---------------------------------------------------------------- discount line in the IG/FB text (6/12-2026)
wp, D = ns["with_promo"], dt.date(2026, 12, 6)
cap_h = "Hook\n\nQuestion?\nSerious about change? Link in bio.\n\n#xbettereverydayx #discipline"
pw = wp(cap_h, "midday", D)
check("promo: one line before the hashtags on the 13:00 and 20:00 posts, never twice",
      pw.split("\n")[4] == ns["PROMO_LINE"] and pw.count(ns["PROMO_LINE"]) == 1 and wp(pw, "evening", D) == pw
      and pw.endswith("#discipline"), pw)
check("promo: not on the 07:00 post, gone after Dec 31", wp(cap_h, "early", D) == cap_h
      and wp(cap_h, "midday", dt.date(2027, 1, 1)) == cap_h)
cap_p = "Hook\n\nQuestion?\nWant a plan? The 30-Day Discipline Reset gives you one hard thing a day. Link in bio.\n\n#xbe"
check("promo: not on a product day - the product line stays the only sales line (also after fb_caption)",
      wp(cap_p, "midday", D) == cap_p and ns["PROMO_LINE"] not in wp(ns["fb_caption"]("midday", cap_p), "midday", D))
check("promo: coupon on Etsy links only, until Dec 31",
      ns["coupon_link"]("https://www.etsy.com/listing/1", D) == "https://www.etsy.com/listing/1?coupon=NOZERO50"
      and ns["coupon_link"]("https://x.gumroad.com/l/a", D) == "https://x.gumroad.com/l/a"
      and ns["coupon_link"]("https://www.etsy.com/listing/1", dt.date(2027, 1, 1)) == "https://www.etsy.com/listing/1")
check("promo: YouTube/TikTok text (social_text, fb_caption without promo) never carries the line",
      ns["PROMO_LINE"] not in ns["social_text"](cap_h) and ns["PROMO_LINE"] not in ns["fb_caption"]("evening", cap_h))

check("community: Instagram's own replies come without a username - they count as ours",
      cns["_ig_is_ours"]({"id": "1", "text": "Check your DMs"}) and cns["_ig_is_ours"]({"username": "xbettereverydayx"})
      and not cns["_ig_is_ours"]({"username": "anna"}))

# ---------------------------------------------------------------- Facebook: Reels only (Simon 15/12-2026)
check("live setting: Facebook gets no images or carousels", "FB_IMAGE_POSTS = False" in
      open(os.path.join(ROOT, "scripts", "xbe_pipeline.py")).read())
ns, calls, _ = load({k: list(v) for k, v in OK_SCRIPT.items()}, now=at(13, 9), fb_images=False)
r = ns["publish"](MORNING, "midday")
check("Facebook Reels only: the carousel goes to Instagram, nothing to Facebook",
      r["ok"] and r["facebook"].startswith("skipped") and not any(c[0].startswith("FACEBOOK_") for c in calls)
      and "INSTAGRAM_POST_IG_USER_MEDIA_PUBLISH" in [c[0] for c in calls], (r, [c[0] for c in calls]))
yc = ns["yt_caption"]("Line one.\nSerious about change? Link in bio.")
check("YouTube Shorts: no dead link - the call to action points to the channel page",
      yc.endswith("Serious about change? Link on our channel page.") and "http" not in yc, yc)

# ---------------------------------------------------------------- Reel templates (Simon 11/12-2026)
rtf = ns["reel_template_for"]
check("reel templates: classic until 18/12, then punch and classic take turns from 19/12",
      [rtf(dt.date(2026, 12, d)) for d in (18, 19, 20, 21, 22)] == ["classic", "punch", "classic", "punch", "classic"])
ns, calls, _ = load(reel_script(), now=dt.datetime(2026, 12, 19, 20, 4, tzinfo=CPH_WINTER), fake_reel=True)
long_q = dict(EVENING, slides=[{"text": "one two three four five six seven eight nine ten eleven twelve *thirteen*"}])
r = ns["publish"](long_q, "evening")
check("punch day: a line over 12 words falls back to classic and is still posted",
      not r.get("errors") and ns.get("_last_template") == "classic" and "classic" in r.get("reel_template_note", "")
      and "INSTAGRAM_POST_IG_USER_MEDIA" in [c[0] for c in calls], r)
ns, calls, _ = load(reel_script(), now=dt.datetime(2026, 12, 19, 20, 4, tzinfo=CPH_WINTER), fake_reel=True)
r = ns["publish"](dict(EVENING, slides=[{"text": "Comfort is the *slowest* way to lose."}]), "evening")
lay = ns["reel_layout"]("Nobody is coming. *Get up.*", "sans", "punch")
check("punch layout: the red phrase stays on one line and the last line is never one word",
      lay["lines"] == ["NOBODY IS", "COMING.", "GET UP."], lay.get("lines"))
check("punch day: a short line is rendered with the punch template", ns.get("_last_template") == "punch"
      and r.get("reel_template") == "punch", r)

# ---------------------------------------------------------------- product end slide (7/12-2026)
s_es = dict(OK_SCRIPT, INSTAGRAM_GET_IG_MEDIA=[{"id": "m1", "media_type": "CAROUSEL_ALBUM", "permalink": "p",
                                                "children": {"data": [{"id": x} for x in "abcd"]}}])
ns, calls, ups = load({k: list(v) for k, v in s_es.items()}, now=dt.datetime(2026, 12, 8, 13, 5, tzinfo=CPH_WINTER),
                      fake_reel=True)
seen_es = {}
ns["render_slideshow"] = lambda paths, *a, **k: (seen_es.update(paths=list(paths)) or fake_slideshow(paths, *a, **k))
r = ns["publish"](dict(MORNING, end_slide="habits"), "midday")
car = next(c for c in calls if c[0] == "INSTAGRAM_CREATE_CAROUSEL_CONTAINER")
fbm = next(c for c in calls if c[0] == "FACEBOOK_CREATE_MULTI_PHOTO_POST")
check("end slide: the carousel gets a 4th slide on Instagram and Facebook, verify expects 4",
      r["ok"] and r.get("end_slide") == "habits" and len(car[1]["child_image_files"]) == 4
      and len(fbm[1]["photo_urls"]) == 4 and not any(w.startswith("verify") for w in r["warnings"]), r)
ns["short"]("midday")
check("end slide: the YouTube slideshow gets the plain version (no 'comment PROOF')",
      len(seen_es.get("paths", [])) == 4 and seen_es["paths"][-1].endswith(".jpg"), seen_es)
s_e2 = dict(s, INSTAGRAM_CREATE_CAROUSEL_CONTAINER=[{"id": "c9"}],
            INSTAGRAM_GET_IG_MEDIA=[{"id": "m3", "media_type": "CAROUSEL_ALBUM", "permalink": "p",
                                     "children": {"data": [{"id": "a"}, {"id": "b"}]}}],
            FACEBOOK_CREATE_MULTI_PHOTO_POST=[{"post_id": "fb9"}])
ns, calls, _ = load({k: list(v) for k, v in s_e2.items()}, now=at(7, 5), fake_reel=True)
r = ns["publish"](dict(EARLY, end_slide="discipline"), "early")
names = [c[0] for c in calls]
check("end slide: the 07 quote becomes a 2-image carousel (quote + product), no single-image post",
      r["ok"] and "INSTAGRAM_CREATE_CAROUSEL_CONTAINER" in names and "INSTAGRAM_POST_IG_USER_MEDIA" not in names
      and "FACEBOOK_CREATE_MULTI_PHOTO_POST" in names and not any(w.startswith("verify") for w in r["warnings"]), r)
ns, calls, _ = load({k: list(v) for k, v in s.items()}, now=at(7, 5), fake_reel=True)
r = ns["publish"](dict(EARLY, end_slide="nonsense"), "early")
check("end slide: an unknown product is left out with a warning - the post still goes out as one image",
      r["ok"] and any(w.startswith("end slide left out") for w in r["warnings"])
      and "INSTAGRAM_POST_IG_USER_MEDIA" in [c[0] for c in calls], r)
esp = ns["end_slide_paused"]
check("end slide test: paused at 07:00 from 12/12 to 18/12 only, never at 13:00",
      esp("early", dt.date(2026, 12, 12)) and esp("early", dt.date(2026, 12, 18))
      and not esp("early", dt.date(2026, 12, 11)) and not esp("early", dt.date(2026, 12, 19))
      and not esp("midday", dt.date(2026, 12, 15)))
ns, calls, _ = load({k: list(v) for k, v in s.items()}, now=dt.datetime(2026, 12, 14, 7, 5, tzinfo=CPH_WINTER),
                    fake_reel=True)
r = ns["publish"](dict(EARLY, end_slide="discipline"), "early")
check("end slide test: the 07 post on 14/12 goes out as one image, no product slide, no warning",
      r["ok"] and "INSTAGRAM_POST_IG_USER_MEDIA" in [c[0] for c in calls] and r["end_slide"].startswith("paused")
      and not r["warnings"], r)
check("end slide: never on the evening Reel", "evening" not in ns["END_SLIDE_SLOTS"])
if shutil.which("ffmpeg"):
    ns_r, _, _ = load()
    d_es = tempfile.mkdtemp(prefix="xbe_es_")
    rr = ns_r["render_end_slide"]("bundle", os.path.join(ROOT, "assets", "pins", "pin_bd_1.jpg"), os.path.join(d_es, "e.jpg"))
    from PIL import Image as _I  # noqa: E402
    check("end slide render: 1080x1350 JPEG for every template", rr["ok"] and _I.open(rr["path"]).size == (1080, 1350)
          and all(ns_r["render_end_slide"](k, os.path.join(ROOT, "assets", "pins", v["pin"]),
                                           os.path.join(d_es, k + ".jpg"))["ok"] for k, v in ns_r["END_SLIDES"].items()))

print("\nall passed" if not FAILED else f"\n{len(FAILED)} FAILED: {FAILED}")
sys.exit(1 if FAILED else 0)
