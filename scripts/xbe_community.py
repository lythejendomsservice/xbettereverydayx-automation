"""xBetterEverydayx - comments once a day (Simon 5/12-2026: "en gang om aftenen ... svares på de ægte kommentarer")
on Instagram, Facebook and YouTube, plus the discount code by DM to people who comment the keyword (Instagram and
Facebook only - YouTube and TikTok have no DM API).

Loaded in the Composio workbench at a pinned commit (SHA-256 checked). The routine's model only CLASSIFIES and
WRITES the replies; this code reads, posts each reply at most once and sends each code at most once:

    collect()          -> {"comments": [...], "promo": {...}, "shop": {...}, "errors": [...]}   (reads only)
    act(plan)          -> {"replied": [...], "dms": [...], "skipped": [...], "errors": [...]}

plan = {"replies": [{"platform", "comment_id", "message"}], "dm": ["<comment_id>", ...]}
A comment id may be replied to once and DM'd once - the log in the state folder remembers it across runs.

"shop" (Simon 8/12-2026, after the Etsy shop was suspended 7/12 over an unpaid 4.11 DKK bill that sat unread for a
week): Etsy mails of the last 24 hours in the xBE inbox (read only) - billing problems, new orders and buyer
messages - so the routine can tell Simon the same evening.
"""
import datetime as _dt
import json
import os
import re

IG = "instagram_otto-dane"
IG_USER = "30053245364263763"
IG_NAME = "xbettereverydayx"
FB = "facebook_stoff-riksha"
FB_PAGE = "1033703049835931"
YT = "youtube_pelon-slite"
YT_CHANNEL = "UCIESZZxbsjDJnseIhfswVaQ"
HOURS = 72
MAX_REPLIES = 10           # per platform per run
STATE_DIRS = ["/mnt/files/xbe_state", "/tmp/xbe_state"]

# Simon 5/12-2026: 50 % until New Year, "comment a word, get the code by DM". Both shops have NOZERO50 (Gumroad 5/12,
# Etsy 5/12 until 31/12) and the DM was tested on Simon's own comment 6/12-2026. Ended 1/1-2027: code deleted on Gumroad.
PROMO = {
    "active": False,
    "word": "PROOF",
    "code": "NOZERO50",
    "until": "2026-12-31",
    "text": ("Here's your code: NOZERO50 - 50% off every xBetterEverydayx printable until Dec 31. "
             "Shop: linktr.ee/xBetterEverydayx. No zero days."),
}


def _rc(slug, args, account):
    result, error = run_composio_tool(slug, args, account=account)  # noqa: F821 (workbench)
    if error:
        raise RuntimeError(f"{slug}: {str(error)[:300]}")
    if not isinstance(result, dict) or result.get("successful") is False:
        raise RuntimeError(f"{slug}: {str(result)[:300]}")
    return result.get("data") or {}


def _list(data):
    while isinstance(data, dict) and "data" in data:
        data = data["data"]
    return data if isinstance(data, list) else []


def _ts(s):
    s = str(s).replace("Z", "+00:00")
    if re.match(r".*[+-]\d{4}$", s):
        s = s[:-2] + ":" + s[-2:]
    t = _dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=_dt.timezone.utc)


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


# ---------------------------------------------------------------- the shop inbox (Etsy mails, read only)
GMAIL_XBE = "gmail_osela-tare"   # the xBE inbox - Etsy and KDP mails (read only)
SHOP_HOURS = 24                  # the routine runs once a day
SHOP_KINDS = [  # first match wins: a billing problem is never filed as an order
    ("billing", r"payment failed|payment (was )?declined|outstanding balance|past due|unpaid|suspend|"
                r"update your (payment|billing)|couldn.t (charge|process)"),
    ("order", r"you made a sale|new order|order #|you.ve got an order|sold on etsy"),
    ("message", r"new message|sent you a message|message from|conversation|has a question|replied to your"),
]


def shop_inbox(now=None):
    """Etsy mails since yesterday's run, sorted into billing / order / message. Other Etsy mail is ignored."""
    now = now or _now()
    since = now - _dt.timedelta(hours=SHOP_HOURS, minutes=10)
    data = _rc("GMAIL_FETCH_EMAILS", {"query": f"from:etsy.com after:{int(since.timestamp())}", "max_results": 30,
                                      "include_payload": True}, GMAIL_XBE)
    out = {"billing": [], "order": [], "message": []}
    for m in data.get("messages") or []:
        subj = m.get("subject") or ""
        try:
            t = _ts(m.get("messageTimestamp"))
        except Exception:  # noqa: BLE001
            t = now
        if t < since:
            continue
        head = subj + " " + (m.get("messageText") or "")[:400]
        for kind, rx in SHOP_KINDS:
            if re.search(rx, head if kind == "billing" else subj, re.I):
                out[kind].append({"subject": subj[:140], "time": t.isoformat(timespec="minutes")})
                break
    return out


def has_keyword(text, word=None):
    return bool(re.search(r"(?<![A-Za-z])" + re.escape(word or PROMO["word"]) + r"(?![A-Za-z])", text or "", re.I))


def promo_live(now=None):
    now = now or _now()
    return bool(PROMO["active"]) and now.date() <= _dt.date.fromisoformat(PROMO["until"])


# ---------------------------------------------------------------- log (what was replied / DM'd)

def _log_path():
    for d in STATE_DIRS:
        try:
            os.makedirs(d, exist_ok=True)
            return os.path.join(d, "community_log.json")
        except OSError:
            continue
    raise RuntimeError("no writable state folder")


def load_log():
    try:
        with open(_log_path()) as f:
            log = json.load(f)
    except (OSError, ValueError):
        log = {}
    log.setdefault("replied", {})
    log.setdefault("dm", {})          # comment_id -> {"platform", "user", "at", "result"}
    log.setdefault("dm_users", {})    # "platform:user" -> code sent (one DM per user per code)
    return log


def save_log(log):
    with open(_log_path(), "w") as f:
        json.dump(log, f)


# ---------------------------------------------------------------- collect (reads only)

def _ig_is_ours(r):
    """Instagram leaves out the username on the account's own replies (seen 7/12-2026) - no name counts as ours."""
    name = (r.get("username") or (r.get("from") or {}).get("username") or "").lower()
    return name in ("", IG_NAME) or (r.get("from") or {}).get("id") == IG_USER


def _ig_we_replied(c):
    replies = _list(c.get("replies"))
    if not replies:  # the nested field is often empty - ask for the replies directly
        replies = _list(_rc("INSTAGRAM_GET_IG_COMMENT_REPLIES", {"ig_comment_id": c["id"],
                                                               "fields": "id,text,username,from"}, IG))
    return any(_ig_is_ours(r) for r in replies)


def _instagram(since):
    media = _list(_rc("INSTAGRAM_GET_IG_USER_MEDIA", {"ig_user_id": "me", "limit": 12,
                                                      "fields": "id,caption,timestamp,permalink"}, IG))
    out = []
    for m in media:
        if _ts(m["timestamp"]) < since:
            continue
        cs = _list(_rc("INSTAGRAM_GET_IG_MEDIA_COMMENTS", {"ig_media_id": m["id"], "limit": 100, "fields":
                                                           "id,text,username,timestamp,parent_id,from,"
                                                           "replies{id,username,from,text}"}, IG))
        for c in cs:
            name = c.get("username") or (c.get("from") or {}).get("username") or ""
            if c.get("parent_id") or name.lower() == IG_NAME:
                continue
            ours = _ig_we_replied(c)
            out.append({"platform": "instagram", "comment_id": c["id"], "author": name,
                        "user_id": (c.get("from") or {}).get("id") or c.get("username"), "text": c.get("text"),
                        "time": c.get("timestamp"), "we_replied": ours, "post": m.get("permalink"),
                        "post_hook": (m.get("caption") or "").split("\n")[0][:90]})
    return out


def _facebook(since):
    posts = _list(_rc("FACEBOOK_GET_PAGE_POSTS", {"page_id": FB_PAGE, "since": since.strftime("%Y-%m-%dT%H:%M:%S"),
                                                  "limit": 30, "fields": "id,message,created_time,permalink_url"}, FB))
    out = []
    for p in posts:
        cs = _list(_rc("FACEBOOK_GET_COMMENTS", {"object_id": p["id"], "limit": 100, "filter": "toplevel",
                                                 "fields": "id,message,created_time,from,comment_count,"
                                                           "comments{from}"}, FB))
        for c in cs:
            frm = c.get("from") or {}
            if frm.get("id") == FB_PAGE:
                continue
            ours = any((r.get("from") or {}).get("id") == FB_PAGE for r in _list(c.get("comments")))
            out.append({"platform": "facebook", "comment_id": c["id"], "author": frm.get("name"),
                        "user_id": frm.get("id") or c["id"], "text": c.get("message"), "time": c.get("created_time"),
                        "we_replied": ours, "post": p.get("permalink_url"),
                        "post_hook": (p.get("message") or "").split("\n")[0][:90]})
    return out


def _youtube(since):
    vids = []
    d = _rc("YOUTUBE_LIST_CHANNEL_VIDEOS", {"channelId": YT_CHANNEL, "maxResults": 25}, YT)  # "mine" can be refused
    for it in d.get("items") or []:
        sn = it.get("snippet") or {}
        if _ts(sn.get("publishedAt")) >= since - _dt.timedelta(days=4):  # Shorts keep getting comments for days
            vids.append(((sn.get("resourceId") or {}).get("videoId"), sn.get("title")))
    out = []
    for vid, title in vids:
        try:
            t = _rc("YOUTUBE_LIST_COMMENT_THREADS2", {"part": "snippet,replies", "videoId": vid, "maxResults": 50,
                                                      "textFormat": "plainText"}, YT)
        except RuntimeError as ex:
            if "disabled" in str(ex).lower() or "403" in str(ex):
                continue
            raise
        for th in t.get("items") or []:
            top = (th.get("snippet") or {}).get("topLevelComment") or {}
            sn = top.get("snippet") or {}
            if (sn.get("authorChannelId") or {}).get("value") == YT_CHANNEL or _ts(sn.get("publishedAt")) < since:
                continue
            ours = any(((r.get("snippet") or {}).get("authorChannelId") or {}).get("value") == YT_CHANNEL
                       for r in (th.get("replies") or {}).get("comments") or [])
            out.append({"platform": "youtube", "comment_id": top.get("id"), "author": sn.get("authorDisplayName"),
                        "user_id": (sn.get("authorChannelId") or {}).get("value"), "text": sn.get("textDisplay"),
                        "time": sn.get("publishedAt"), "we_replied": ours,
                        "post": f"https://youtube.com/shorts/{vid}", "post_hook": title})
    return out


def collect(now=None):
    now = now or _now()
    since = now - _dt.timedelta(hours=HOURS)
    log = load_log()
    comments, errors = [], []
    for name, fn in (("instagram", _instagram), ("facebook", _facebook), ("youtube", _youtube)):
        try:
            comments += fn(since)
        except Exception as ex:  # noqa: BLE001
            errors.append(f"{name}: {type(ex).__name__}: {str(ex)[:200]}")
    live = promo_live(now)
    for c in comments:
        c["replied_before"] = c["we_replied"] or c["comment_id"] in log["replied"]
        c["keyword"] = c["platform"] in ("instagram", "facebook") and has_keyword(c.get("text"))
    # The log may be gone (the workbench sandbox is not always the same one), so the platform itself is the record:
    # every code DM goes with a public reply, so a keyword comment we already answered has had its code - and so
    # has everyone else from the same person.
    done_users = {f"{c['platform']}:{c['user_id']}" for c in comments if c["keyword"] and c["replied_before"]}
    for c in comments:
        key = f"{c['platform']}:{c['user_id']}"
        c["code_sent"] = (c["comment_id"] in log["dm"] or key in log["dm_users"] or key in done_users)
    todo = [c for c in comments if not c["replied_before"] or (live and c["keyword"] and not c["code_sent"])]
    try:
        shop = shop_inbox(now)
    except Exception as ex:  # noqa: BLE001
        shop = None
        errors.append(f"shop inbox: {type(ex).__name__}: {str(ex)[:200]}")
    return {"comments": todo, "already_handled": len(comments) - len(todo),
            "promo": {"live": live, "word": PROMO["word"], "until": PROMO["until"]}, "shop": shop, "errors": errors}


# ---------------------------------------------------------------- act (each reply / DM at most once)

def _reply(c, message):
    if c["platform"] == "instagram":
        r = _rc("INSTAGRAM_POST_IG_COMMENT_REPLIES", {"ig_comment_id": c["comment_id"], "message": message}, IG)
    elif c["platform"] == "facebook":
        r = _rc("FACEBOOK_CREATE_COMMENT", {"object_id": c["comment_id"], "message": message}, FB)
    else:
        r = _rc("YOUTUBE_CREATE_COMMENT_REPLY", {"parentId": c["comment_id"], "textOriginal": message}, YT)
    return str((r or {}).get("id") or ((r or {}).get("data") or {}).get("id") or "ok")


def _ig_dm_owner():
    """Who the Instagram DM call would send as. proxy_execute cannot pick an account - it uses Composio's DEFAULT
    Instagram connection, which since 10/12-2026 can be another brand's (Misa). DMs go out only when it is xBE."""
    res, err = proxy_execute("GET", "/me", "instagram", query_params={"fields": "username"})  # noqa: F821
    if err or not isinstance(res, dict):
        return f"unknown ({str(err)[:100]})"
    return res.get("username") or "unknown"


def _private_reply(c):
    """Meta's private reply: one DM to the person behind a comment (allowed within 7 days of the comment)."""
    body = {"recipient": {"comment_id": c["comment_id"]}, "message": {"text": PROMO["text"]}}
    if c["platform"] == "instagram":
        res, err = proxy_execute("POST", "/me/messages", "instagram", body=body)  # noqa: F821 (workbench)
    else:
        res, err = proxy_execute("POST", f"/{FB_PAGE}/messages", "facebook", body=body)  # noqa: F821
    if err:
        raise RuntimeError(str(err)[:300])
    if isinstance(res, dict) and res.get("error"):
        raise RuntimeError(str(res["error"])[:300])
    return str((res or {}).get("message_id") or (res or {}).get("id") or "ok") if isinstance(res, dict) else "ok"


def valid_message(m):
    m = (m or "").strip()
    if not (3 <= len(m.split()) <= 25) or len(m) > 280:
        return "length"
    if re.search(r"https?://|www\.|#\w", m):
        return "no links or hashtags"
    if m.upper() == m and re.search(r"[A-Z]", m):
        return "not all caps"
    return None


def act(plan, now=None):
    now = now or _now()
    data = collect(now)
    by_id = {c["comment_id"]: c for c in data["comments"]}
    log = load_log()
    out = {"replied": [], "dms": [], "skipped": [], "errors": list(data["errors"])}
    per_platform = {}
    blocked = set()  # Instagram DMs that cannot go out as xBE: no DM and no "check your DMs" reply either
    ig_dms = [cid for cid in (plan or {}).get("dm") or [] if (by_id.get(cid) or {}).get("platform") == "instagram"]
    if ig_dms:
        owner = _ig_dm_owner()
        if owner != IG_NAME:
            blocked = set(ig_dms)
            out["errors"].append(f"instagram DM: Composio's default Instagram connection is {owner}, not {IG_NAME} - "
                                 f"{len(blocked)} code DM(s) and their replies held back")
    for item in (plan or {}).get("replies") or []:
        cid, msg = item.get("comment_id"), (item.get("message") or "").strip()
        c = by_id.get(cid)
        if cid in blocked:
            out["skipped"].append({"comment_id": cid, "why": "instagram DM unavailable (default connection is not xBE)"})
            continue
        if not c or c["replied_before"]:
            out["skipped"].append({"comment_id": cid, "why": "unknown or already answered"})
            continue
        bad = valid_message(msg)
        if bad:
            out["skipped"].append({"comment_id": cid, "why": bad})
            continue
        if per_platform.get(c["platform"], 0) >= MAX_REPLIES:
            out["skipped"].append({"comment_id": cid, "why": "max replies for this platform"})
            continue
        log["replied"][cid] = {"platform": c["platform"], "at": now.isoformat(), "result": "started"}
        save_log(log)  # written first: a cut-off call must never lead to a second reply
        try:
            log["replied"][cid]["result"] = "ok " + _reply(c, msg)
            out["replied"].append({"platform": c["platform"], "comment_id": cid, "message": msg})
            per_platform[c["platform"]] = per_platform.get(c["platform"], 0) + 1
        except Exception as ex:  # noqa: BLE001
            log["replied"][cid]["result"] = f"FAILED: {ex}"
            out["errors"].append(f"reply {c['platform']} {cid}: {ex}")
        save_log(log)
    replied_now = {r["comment_id"] for r in out["replied"]}
    for cid in (plan or {}).get("dm") or []:
        c = by_id.get(cid)
        why = ("instagram DM unavailable (default connection is not xBE)" if cid in blocked else
               "promo not live" if not data["promo"]["live"] else "unknown comment" if not c else
               "no keyword" if not c["keyword"] else "code already sent" if c["code_sent"] else
               "no public reply with it (it is what marks the code as sent)" if cid not in replied_now else None)
        if why:
            out["skipped"].append({"comment_id": cid, "why": why})
            continue
        key = f"{c['platform']}:{c['user_id']}"
        log["dm"][cid] = {"platform": c["platform"], "user": c.get("author"), "at": now.isoformat(), "result": "started"}
        log["dm_users"][key] = PROMO["code"]
        save_log(log)
        try:
            log["dm"][cid]["result"] = "ok " + _private_reply(c)
            out["dms"].append({"platform": c["platform"], "comment_id": cid, "user": c.get("author")})
        except Exception as ex:  # noqa: BLE001
            log["dm"][cid]["result"] = f"FAILED: {ex}"
            out["errors"].append(f"dm {c['platform']} {cid}: {ex}")
        save_log(log)
    return out
