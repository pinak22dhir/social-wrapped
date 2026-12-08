"""Shared normalized schema for every platform."""
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

HASHTAG_RE = re.compile(r"#(\w+)")
MENTION_RE = re.compile(r"@([A-Za-z0-9_](?:[A-Za-z0-9_.]*[A-Za-z0-9_])?)")


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 0


def iso(value):
    """Accept ISO strings or epoch seconds/ms; return 'YYYY-MM-DDTHH:MM:SS' in UTC."""
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(secs, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if not isinstance(value, str):
        return None
    if value[:4].isdigit():
        return value[:19]
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %z %Y").astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


DOMAIN_RE = re.compile(r"^([a-z0-9-]+\.)*(instagram|linkedin|facebook|fb|x|twitter|reddit|snapchat|hashnode)\.(com|me)$", re.I)


def url_parts(value):
    """Path segments of a profile URL or handle; tolerates share links (?utm=...) and missing https://."""
    value = value.strip().split("#")[0].split("?")[0]
    path = urlparse(value).path if "://" in value else value
    parts = [p for p in path.strip("/").split("/") if p]
    return parts[1:] if parts and DOMAIN_RE.match(parts[0]) else parts


def post(**kw):
    text = kw.get("text") or ""
    p = {
        "id": None, "url": None, "image": None, "title": "", "text": text,
        "likes": 0, "comments": 0, "shares": 0, "views": 0, "saves": 0, "duration": 0,
        "type": "Post", "hashtags": None, "mentions": None, "collabs": [],
        "group": None, "reactions": {}, "ratio": None, "readMinutes": 0, "ts": None,
    }
    p.update(kw)
    p["hashtags"] = [h.lower() for h in (p["hashtags"] if p["hashtags"] is not None else HASHTAG_RE.findall(text))]
    p["mentions"] = [m.lower() for m in (p["mentions"] if p["mentions"] is not None else MENTION_RE.findall(text))]
    p["collabs"] = [c.lower() for c in dict.fromkeys(c for c in p["collabs"] if c)]
    return p


def profile(**kw):
    p = {"fullName": "", "bio": "", "followers": 0, "following": 0, "postsTotal": 0, "verified": False,
         "category": "", "pic": None, "url": None, "groupLabel": None}
    p.update({k: v for k, v in kw.items() if v is not None})
    return p
