"""Snapchat via the public profile page's schema.org data (free, no Apify).

Snapchat only exposes the most recent ~12 Spotlight videos and story highlights publicly,
so a Snapchat wrap covers those plus the subscriber count.
"""
import json
import re
import urllib.request

from apify import report
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Snapchat", "likes": "likes", "comments": "comments", "shares": "shares", "views": "views",
    "followers": "subscribers", "tags": "topics", "colors": ["#f7d000", "#ff9f1c", "#111111"],
}
LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def key(account):
    parts = url_parts(account.strip())
    name = parts[-1] if parts else account
    return name.lstrip("@").lower()


def fetch(accounts, pcfg, year):
    pages = {}
    for a in accounts:
        k = key(a)
        report("  snapchat: fetching @%s" % k)
        req = urllib.request.Request("https://www.snapchat.com/@%s" % k, headers={"User-Agent": UA, "Accept-Language": "en-US"})
        with urllib.request.urlopen(req, timeout=60) as r:
            html = r.read().decode("utf-8", "ignore")
        pages[k] = [json.loads(b) for b in LD_RE.findall(html)]
    return {"pages": pages}


def stats(obj):
    return {s["interactionType"]["@type"]: num(s.get("userInteractionCount")) for s in obj.get("interactionStatistic") or []}


def extract(raw, accounts):
    out = {}
    for a in accounts:
        k = key(a)
        blocks = raw["pages"].get(k) or []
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
    return out
