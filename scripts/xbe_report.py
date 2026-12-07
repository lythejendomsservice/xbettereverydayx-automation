"""xBetterEverydayx - the Sunday report's numbers, collected by code (Simon 5/12-2026: one weekly report across
Instagram, Facebook, YouTube, TikTok and Pinterest, with sales, analysis and recommendations).

Loaded in the Composio workbench at a pinned commit (SHA-256 checked), like the posting pipeline. It only READS:

    collect(now=None) -> {"week": {...}, "instagram": {...}, "facebook": {...}, "youtube": {...}, "tiktok": {...},
                          "pinterest": {...}, "sales": {...}, "errors": [...]}

Each platform covers the last 7 days ("this_week") and the 7 days before ("last_week") where the platform allows.
A platform that fails is reported under "errors" and the rest still comes back - the report says what is missing
instead of guessing. The analysis and the mail are written by the routine (prompts/weekly_report.md).
"""
import datetime as _dt
import re
from concurrent.futures import ThreadPoolExecutor

IG = "instagram_stylet-manful"
FB = "facebook_stoff-riksha"
FB_PAGE = "1033703049835931"
YT = "youtube_pelon-slite"
YT_CHANNEL = "UCIESZZxbsjDJnseIhfswVaQ"
MC = "metricool_mcp_slummy-offing"
MC_BRAND = "8426615"
PIN = "pinterest_fand-whiles"
GUM = "gumroad_probal-uncome"
GMAIL_XBE = "gmail_osela-tare"   # getbettersimon@ - Etsy and KDP mails (read only)
BOT = re.compile(r"send (me )?(this|the) post|dm (me|us)|promote|collab", re.I)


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


def week_bounds(now=None):
    now = now or _dt.datetime.now(_dt.timezone.utc)
    end = now
    start = end - _dt.timedelta(days=7)
    return start - _dt.timedelta(days=7), start, end


def _which(t, b):
    prev, start, end = b
    return "this_week" if start <= t < end else ("last_week" if prev <= t < start else None)


def _slot(t):
    """07 / 13 / 20 from the UTC time (Copenhagen is UTC+1 in winter; the posts go out a few minutes early)."""
    h = (t + _dt.timedelta(hours=1)).hour
    return "07" if h < 10 else ("13" if h < 17 else "20")


def _first_line(text):
    return (text or "").strip().split("\n")[0][:90]


# ---------------------------------------------------------------- platforms

def instagram(b):
    info = _rc("INSTAGRAM_GET_USER_INFO", {"ig_user_id": "me", "fields": "followers_count,media_count"}, IG)
    media = _list(_rc("INSTAGRAM_GET_IG_USER_MEDIA", {"ig_user_id": "me", "limit": 60, "fields":
                      "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"}, IG))
    posts = []
    for m in media:
        t = _ts(m["timestamp"])
        w = _which(t, b)
        if w:
            posts.append({"id": m["id"], "week": w, "time": t.isoformat(), "slot": _slot(t),
                          "format": "reel" if m.get("media_product_type") == "REELS" else
                          ("carousel" if m.get("media_type") == "CAROUSEL_ALBUM" else "image"),
                          "hook": _first_line(m.get("caption")), "link": m.get("permalink"),
                          "likes": m.get("like_count", 0), "comments": m.get("comments_count", 0)})

    def insights(p):
        for metrics in (["reach", "views", "saved", "shares", "total_interactions"], ["reach", "saved", "shares"]):
            try:
                d = _rc("INSTAGRAM_GET_IG_MEDIA_INSIGHTS", {"ig_media_id": p["id"], "metric": metrics}, IG)
                for x in _list(d):
                    p[x["name"]] = (x.get("values") or [{}])[0].get("value", 0)
                return
            except Exception as ex:  # noqa: BLE001
                p["insights_error"] = str(ex)[:120]

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(insights, posts))
    return {"followers": info.get("followers_count"), "posts": posts}


def facebook(b):
    prev, _, end = b
    d = _rc("FACEBOOK_GET_PAGE_POSTS", {"page_id": FB_PAGE, "since": prev.strftime("%Y-%m-%dT%H:%M:%S"),
                                        "until": end.strftime("%Y-%m-%dT%H:%M:%S"), "limit": 100, "fields":
                                        "id,created_time,message,permalink_url,shares,"
                                        "reactions.summary(total_count).limit(0),comments.summary(true).limit(0),"
                                        "insights.metric(post_media_view,post_total_media_view_unique)"}, FB)
    posts = []
    for p in _list(d):
        t = _ts(p["created_time"])
        w = _which(t, b)
        if not w:
            continue
        ins = {}
        for x in _list(p.get("insights")):
            if x.get("period") == "lifetime":
                ins[x["name"]] = (x.get("values") or [{}])[0].get("value", 0)
        posts.append({"week": w, "time": t.isoformat(), "slot": _slot(t), "hook": _first_line(p.get("message")),
                      "link": p.get("permalink_url"), "views": ins.get("post_media_view", 0),
                      "viewers": ins.get("post_total_media_view_unique", 0),
                      "reactions": ((p.get("reactions") or {}).get("summary") or {}).get("total_count", 0),
                      "comments": ((p.get("comments") or {}).get("summary") or {}).get("total_count", 0),
                      "shares": (p.get("shares") or {}).get("count", 0)})
    return {"posts": posts}


def youtube(b):
    try:
        ch = (_rc("YOUTUBE_LIST_CHANNELS", {"mine": True, "part": "statistics"}, YT).get("items") or [{}])[0]
    except RuntimeError:
        ch = {}  # the channel lookup can be refused; the videos below still come back
    vids, token = [], None
    for _ in range(3):
        args = {"channelId": YT_CHANNEL, "maxResults": 50}  # "mine" can be refused
        if token:
            args["pageToken"] = token
        d = _rc("YOUTUBE_LIST_CHANNEL_VIDEOS", args, YT)
        for it in d.get("items") or []:
            sn = it.get("snippet") or {}
            t = _ts(sn.get("publishedAt"))
            w = _which(t, b)
            if w:
                vids.append({"id": (sn.get("resourceId") or {}).get("videoId"), "week": w, "time": t.isoformat(),
                             "slot": _slot(t), "hook": _first_line(sn.get("description"))})
        token = d.get("nextPageToken")
        if not token:
            break
    if vids:
        d = _rc("YOUTUBE_GET_VIDEO_DETAILS_BATCH", {"id": [v["id"] for v in vids], "parts": ["statistics"]}, YT)
        stats = {i["id"]: i.get("statistics") or {} for i in d.get("items") or []}
        for v in vids:
            s = stats.get(v["id"], {})
            v.update(link=f"https://youtube.com/shorts/{v['id']}", views=int(s.get("viewCount", 0)),
                     likes=int(s.get("likeCount", 0)), comments=int(s.get("commentCount", 0)))
    st = ch.get("statistics") or {}
    return {"subscribers": int(st.get("subscriberCount", 0)), "total_views": int(st.get("viewCount", 0)), "videos": vids}


TK_FIELDS = ["TKPO02", "TKPO03", "TKPO05", "TKPO07", "TKPO08", "TKPO09", "TKPO10", "TKPO11", "TKPO13", "TKPO15",
             "TKPO16"]
TK_NAMES = ["time", "link", "text", "views", "likes", "comments", "shares", "reach", "full_watch_rate",
            "avg_watch_seconds", "for_you"]


def tiktok(b):
    prev, _, end = b
    d = _rc("METRICOOL_MCP_GET_ANALYTICS_DATA_BY_METRICS", {"brandId": MC_BRAND, "from": prev.isoformat(),
                                                            "to": end.isoformat(), "metrics": TK_FIELDS}, MC)
    vids = []
    for row in d.get("rows") or []:
        v = dict(zip(TK_NAMES, row))
        t = _dt.datetime.strptime(str(v["time"])[:14], "%Y%m%d%H%M%S").replace(tzinfo=_dt.timezone.utc)
        w = _which(t, b)
        if not w:
            continue
        for k in TK_NAMES[3:]:
            try:
                v[k] = float(v[k]) if "." in str(v[k]) else int(v[k])
            except (TypeError, ValueError):
                v[k] = None
        v.update(week=w, time=t.isoformat(), hook=_first_line(v.pop("text")),
                 for_you_share=round(v["for_you"] / v["views"], 2) if v.get("views") and v.get("for_you") else None)
        vids.append(v)
    return {"videos": vids, "note": "Metricool's numbers can lag 1-2 days; every other day on the free plan"}


def pinterest(b):
    pins, cursor = [], None
    for _ in range(4):
        args = {"page_size": 100, "include_metrics": True}
        if cursor:
            args["bookmark"] = cursor
        d = _rc("PINTEREST_LIST_PINS", args, PIN)
        for p in d.get("items") or []:
            m = (p.get("pin_metrics") or {}).get("90d") or {}
            pins.append({"created": p.get("created_at"), "title": p.get("title") or _first_line(p.get("description")),
                         "board": p.get("board_id"), "link": p.get("link"),
                         "impressions": m.get("impression", 0) or 0, "saves": m.get("save", 0) or 0,
                         "pin_clicks": m.get("pin_click", 0) or 0, "outbound_clicks": m.get("outbound_click", 0) or 0})
        cursor = d.get("next_cursor") or d.get("bookmark")
        if not cursor:
            break
    tot = {k: sum(p[k] for p in pins) for k in ("impressions", "saves", "pin_clicks", "outbound_clicks")}
    top = sorted(pins, key=lambda p: (p["outbound_clicks"], p["impressions"]), reverse=True)[:5]
    return {"pins_total": len(pins), "last_90_days": tot, "top": top,
            "note": "Pinterest only gives 90-day and lifetime totals per pin, not per week"}


def sales(b):
    prev, start, end = b
    out = {"gumroad": None, "etsy": None, "kdp": "unknown - Amazon KDP has no API; check the KDP dashboard"}
    g = _rc("GUMROAD_GET_SALES", {"after": prev.strftime("%Y-%m-%dT%H:%M:%SZ")}, GUM)
    rows = []
    for s in g.get("sales") or []:
        t = _ts(s.get("created_at") or s.get("timestamp"))
        w = _which(t, b)
        if w:
            rows.append({"week": w, "product": s.get("product_name"), "price_usd": (s.get("price") or 0) / 100,
                         "offer_code": (s.get("offer_code") or {}).get("name") if isinstance(s.get("offer_code"), dict)
                         else s.get("offer_code"), "referrer": s.get("referrer")})
    out["gumroad"] = rows
    e = _rc("GMAIL_FETCH_EMAILS", {"query": "from:etsy.com newer_than:15d", "max_results": 40,
                                   "include_payload": True}, GMAIL_XBE)
    etsy = {"sales": [], "visits_week": None, "billing_warnings": []}
    for m in e.get("messages") or []:
        subj, text = m.get("subject") or "", m.get("messageText") or ""
        t = _ts(m.get("messageTimestamp"))
        if re.search(r"you made a sale|new order|order #", subj, re.I) and _which(t, b):
            etsy["sales"].append({"week": _which(t, b), "subject": subj[:120]})
        elif "this week in your shop" in subj.lower() and etsy["visits_week"] is None:
            mm = re.search(r"Visits to your\s+shop[\s\S]{0,80}?(\d+)", text)
            etsy["visits_week"] = int(mm.group(1)) if mm else None
        elif re.search(r"payment failed|outstanding balance|suspend", subj + text[:400], re.I) and _which(t, b):
            etsy["billing_warnings"].append(subj[:120])
    out["etsy"] = etsy
    return out


PLATFORMS = {"instagram": instagram, "facebook": facebook, "youtube": youtube, "tiktok": tiktok,
             "pinterest": pinterest, "sales": sales}


def collect(now=None):
    b = week_bounds(now)
    out = {"week": {"from": b[1].isoformat(), "to": b[2].isoformat(), "last_week_from": b[0].isoformat()},
           "errors": []}

    def run(name):
        try:
            return name, PLATFORMS[name](b), None
        except Exception as ex:  # noqa: BLE001
            return name, None, f"{name}: {type(ex).__name__}: {str(ex)[:200]}"

    with ThreadPoolExecutor(len(PLATFORMS)) as ex:
        for name, data, err in ex.map(run, PLATFORMS):
            out[name] = data
            if err:
                out["errors"].append(err)
    return out


def summary(data):
    """Per platform: posts, views/reach and interactions, this week vs last week - the table the mail starts with."""
    def tot(rows, week, *keys):
        return {k: sum((r.get(k) or 0) for r in rows if r.get("week") == week) for k in keys} | \
            {"posts": sum(1 for r in rows if r.get("week") == week)}
    s = {}
    if data.get("instagram"):
        rows = data["instagram"]["posts"]
        s["instagram"] = {w: tot(rows, w, "reach", "views", "likes", "comments", "saved", "shares")
                          for w in ("this_week", "last_week")}
        s["instagram"]["followers"] = data["instagram"]["followers"]
    if data.get("facebook"):
        s["facebook"] = {w: tot(data["facebook"]["posts"], w, "views", "viewers", "reactions", "comments", "shares")
                         for w in ("this_week", "last_week")}
    if data.get("youtube"):
        s["youtube"] = {w: tot(data["youtube"]["videos"], w, "views", "likes", "comments")
                        for w in ("this_week", "last_week")}
        s["youtube"]["subscribers"] = data["youtube"]["subscribers"]
    if data.get("tiktok"):
        s["tiktok"] = {w: tot(data["tiktok"]["videos"], w, "views", "likes", "comments", "shares")
                       for w in ("this_week", "last_week")}
    if data.get("pinterest"):
        s["pinterest"] = data["pinterest"]["last_90_days"] | {"pins": data["pinterest"]["pins_total"]}
    if data.get("sales"):
        g = data["sales"].get("gumroad") or []
        e = (data["sales"].get("etsy") or {})
        s["sales"] = {"gumroad_this_week": len([r for r in g if r["week"] == "this_week"]),
                      "gumroad_usd_this_week": round(sum(r["price_usd"] for r in g if r["week"] == "this_week"), 2),
                      "etsy_this_week": len([r for r in e.get("sales", []) if r["week"] == "this_week"]),
                      "etsy_visits_week": e.get("visits_week"), "etsy_billing_warnings": e.get("billing_warnings"),
                      "kdp": data["sales"].get("kdp")}
    return s
