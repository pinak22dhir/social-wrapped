"""Snapchat via public profile page (when allowed) with Apify fallback (`memo23~snapchat-scraper`)."""
import json
import re
import urllib.error
import urllib.request

import scraper
from scraper import report
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Snapchat", "likes": "likes", "comments": "comments", "shares": "shares", "views": "views",
    "followers": "subscribers", "tags": "topics", "colors": ["#f7d000", "#ff9f1c", "#111111"],
}
ACTOR = "memo23~snapchat-scraper"
LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def key(account):
    parts = url_parts(account.strip())
    name = parts[-1] if parts else account
    return name.lstrip("@").lower()


def apify_payload(usernames, pcfg):
    return {
        "usernames": usernames, "resultType": "all", "oneRowPerClip": True,
        "maxItems": min(pcfg.get("max_posts", 50), 100), "includeSpotlightComments": False,
    }


def fetch(accounts, pcfg, year):
    pages = {}
    need_apify = []
    for a in accounts:
        k = key(a)
        report("  snapchat: fetching @%s" % k)
        try:
            req = urllib.request.Request("https://www.snapchat.com/@%s" % k, headers={"User-Agent": UA, "Accept-Language": "en-US"})
            with urllib.request.urlopen(req, timeout=30) as r:
                html = r.read().decode("utf-8", "ignore")
            blocks = [json.loads(b) for b in LD_RE.findall(html)]
            if blocks:
                pages[k] = blocks
                continue
        except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError):
            pass
        need_apify.append(k)
    items = []
    if need_apify:
        report("  snapchat: direct fetch blocked, using backup scraper...")
        items, = scraper.run_many([(ACTOR, apify_payload(need_apify, pcfg))])
    return {"pages": pages, "items": items}


def stats(obj):
    return {s["interactionType"]["@type"]: num(s.get("userInteractionCount")) for s in obj.get("interactionStatistic") or []}


def _extract_apify(items, out):
    for it in items:
        row_type = it.get("rowType")
        k = (it.get("username2") or it.get("creatorUsername") or "").lower()
        if not k or k not in out:
            continue
        if row_type == "profile":
            out[k]["profile"] = profile(
                fullName=it.get("username1") or k, bio=it.get("profileDescription") or "",
                followers=num(it.get("subscribers")),
                pic=it.get("profileImageUrl") or it.get("ogImageUrl") or it.get("squareHeroImageUrl"),
                url=it.get("profileUrl") or ("https://www.snapchat.com/@" + k),
                category=it.get("category") or "Snapchat creator",
            )
            continue
        if not out[k]["profile"]["fullName"] and it.get("creatorDisplayName"):
            out[k]["profile"] = profile(
                fullName=it.get("creatorDisplayName") or k,
                followers=num(it.get("creatorSubscribers")),
                url=it.get("creatorProfileUrl") or ("https://www.snapchat.com/@" + k),
                category="Snapchat creator",
            )
        sid = it.get("storyId")
        clip_url = it.get("spotlightUrl") or (sid and ("https://www.snapchat.com/spotlight/" + sid)) or it.get("contentUrl") or it.get("creatorProfileUrl")
        cap = it.get("description") or it.get("embeddedTextCaption") or ""
        kw = it.get("hashtags") or []
        ts = iso(it.get("uploadDateMs") or it.get("timestampInSec"))
        if row_type in ("highlight", "story") and not it.get("viewCount") and not it.get("boostCount"):
            out[k]["extra"]["highlights"].append({"ts": ts, "title": cap})
            continue
        out[k]["posts"].append(post(
            id=sid or clip_url, url=clip_url, image=it.get("thumbnailUrl"), title=cap[:120],
            text=cap, likes=num(it.get("boostCount")) or num(it.get("recommendCount")) or num(it.get("likeCount")),
            comments=num(it.get("commentCount")), shares=num(it.get("shareCount")), views=num(it.get("viewCount")),
            duration=round(num(it.get("durationMs")) / 1000, 1) if num(it.get("durationMs")) else 0,
            type="Story" if row_type in ("story", "highlight") else "Spotlight",
            hashtags=[str(x).lstrip("#") for x in kw if x] if isinstance(kw, list) else None,
            collabs=[k], ts=ts,
        ))


def extract(raw, accounts):
    out = {key(a): {"profile": profile(url="https://www.snapchat.com/@" + key(a)), "posts": [],
                    "extra": {"highlights": []}} for a in accounts}
    pages = raw.get("pages") or {}
    for a in accounts:
        k = key(a)
        blocks = pages.get(k) or []
        if not blocks:
            continue
        person = next((b["mainEntity"] for b in blocks if b.get("@type") == "ProfilePage"), {})
        prof = profile(
            fullName=person.get("name") or k, bio=person.get("description") or "", followers=stats(person).get("FollowAction", 0),
            pic=person.get("image"), url="https://www.snapchat.com/@" + k, category="Snapchat creator",
        )
        posts = []
        for v in (b for b in blocks if b.get("@type") == "VideoObject"):
            s = stats(v)
            kw = v.get("keywords") or []
            caption = v.get("caption") if isinstance(v.get("caption"), str) else ""
            posts.append(post(
                id=v.get("url"), url=v.get("url"), image=v.get("thumbnailUrl"), title=v.get("name") or "",
                text=caption or v.get("name") or "", likes=s.get("LikeAction", 0), comments=s.get("CommentAction", 0),
                shares=s.get("ShareAction", 0), views=s.get("WatchAction", 0), type="Spotlight",
                hashtags=kw if isinstance(kw, list) else [x.strip() for x in str(kw).split(",") if x.strip()],
                collabs=[k], ts=iso(v.get("uploadDate")),
            ))
        highlights = [h for b in blocks if b.get("@type") == "ItemList" for h in b.get("itemListElement") or []]
        out[k] = {"profile": prof, "posts": posts,
                  "extra": {"highlights": [{"ts": iso(h.get("uploadDate")), "title": h.get("name")} for h in highlights]}}
    if raw.get("items"):
        _extract_apify(raw["items"], out)
    return out
