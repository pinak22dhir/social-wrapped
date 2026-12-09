import scraper
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Reddit", "likes": "upvotes", "comments": "comments", "shares": None, "views": None,
    "followers": "members", "tags": "flairs", "colors": ["#ff4500", "#c23400", "#ff8b60"],
}


def key(account):
    parts = url_parts(account.strip())
    if len(parts) >= 2 and parts[0] in ("r", "u", "user"):
        return ("r/" if parts[0] == "r" else "u/") + parts[1].lower()
    return "u/" + parts[-1].lower() if parts else account.lower()


def url(k):
    kind, name = k.split("/", 1)
    return "https://www.reddit.com/%s/%s/" % ("r" if kind == "r" else "user", name)


def fetch(accounts, pcfg, year):
    keys = [key(a) for a in accounts]
    sort = "new" if all(k.startswith("u/") for k in keys) else pcfg.get("sort", "top")
    posts, = scraper.run_many([("automation-lab~reddit-scraper", {
        "urls": [url(k) for k in keys], "sort": sort, "timeFilter": "year",
        "maxPostsPerSource": pcfg.get("max_posts", 300), "includeComments": False,
        "postedAfter": "%d-01-01" % year, "postedBefore": "%d-01-01" % (year + 1),
    })])
    return {"posts": posts}


def fmt_type(r):
    link = r.get("link") or ""
    if r.get("isVideo"):
        return "Video"
    if r.get("isSelf"):
        return "Text"
    if "/gallery/" in link:
        return "Gallery"
    if r.get("domain") in ("i.redd.it", "i.imgur.com") or r.get("imageUrls"):
        return "Image"
    return "Link"


def extract(raw, accounts):
    out = {}
    for a in accounts:
        k = key(a)
        sub = k.startswith("r/")
        out[k] = {"profile": profile(fullName=k, url=url(k), category="Subreddit" if sub else "Redditor",
                                     groupLabel="Top contributors" if sub else "Where you posted"), "posts": {}}
    for r in raw["posts"]:
        if r.get("type") not in (None, "post") or not r.get("createdAt"):
            continue
        sub_key, user_key = "r/" + (r.get("subreddit") or "").lower(), "u/" + (r.get("author") or "").lower()
        thumb = r.get("thumbnail") if (r.get("thumbnail") or "").startswith("http") else None
        imgs = r.get("imageUrls") or []
        ratio = r.get("upvoteRatio") or None
        for k, group in ((sub_key, "u/" + (r.get("author") or "?")), (user_key, "r/" + (r.get("subreddit") or "?"))):
            if k in out:
                out[k]["posts"][r.get("id")] = post(
                    id=r.get("id"), url=r.get("permalink") or r.get("url"), image=imgs[0] if imgs else thumb,
                    title=r.get("title") or "", text=((r.get("title") or "") + "\n" + (r.get("selfText") or "")).strip(),
                    likes=num(r.get("score")), comments=num(r.get("numComments")), type=fmt_type(r),
                    hashtags=[r["linkFlairText"]] if r.get("linkFlairText") else [], mentions=[],
                    group=group, ratio=ratio, ts=iso(r["createdAt"]),
                )
    return {k: {"profile": v["profile"], "posts": list(v["posts"].values())} for k, v in out.items()}
