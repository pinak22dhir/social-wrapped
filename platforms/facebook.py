import scraper
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Facebook", "likes": "reactions", "comments": "comments", "shares": "shares", "views": "video views",
    "followers": "followers", "tags": "hashtags", "colors": ["#1877f2", "#0b4fb3", "#42b72a"],
}
REACTIONS = [("reactionLikeCount", "Like"), ("reactionLoveCount", "Love"), ("reactionCareCount", "Care"),
             ("reactionHahaCount", "Haha"), ("reactionWowCount", "Wow"), ("reactionSadCount", "Sad"), ("reactionAngryCount", "Angry")]


def key(account):
    parts = url_parts(account.strip())
    return (parts[0] if parts else account).lower()


def page_url(k):
    return "https://www.facebook.com/%s/" % k


def fetch(accounts, pcfg, year):
    urls = [{"url": page_url(key(a))} for a in accounts]
    pages, posts = scraper.run_many([
        ("apify~facebook-pages-scraper", {"startUrls": urls}),
        ("apify~facebook-posts-scraper", {"startUrls": urls, "resultsLimit": pcfg.get("max_posts", 300),
                                          "onlyPostsNewerThan": "%d-01-01" % year, "onlyPostsOlderThan": "%d-01-01" % (year + 1)}),
    ])
    return {"profiles": pages, "posts": posts}


def media_info(r):
    media = r.get("media") or []
    if not media:
        return ("Link" if r.get("link") else "Text"), None
    m = media[0]
    image = m.get("thumbnail") or (m.get("photo_image") or {}).get("uri") or (m.get("image") or {}).get("uri")
    kind = m.get("__typename") or ""
    if r.get("isVideo") or "Video" in kind:
        return "Video", image
    return ("Album" if len(media) > 1 else "Photo"), image


def extract(raw, accounts):
    out = {key(a): {"profile": profile(url=page_url(key(a))), "posts": {}} for a in accounts}
    for pg in raw["profiles"]:
        k = key(pg.get("facebookUrl") or pg.get("pageUrl") or "")
        if k in out:
            out[k]["profile"] = profile(
                fullName=pg.get("title") or pg.get("pageName"), bio=pg.get("intro") or "", followers=num(pg.get("followers")),
                following=num(pg.get("followings")), verified=bool(pg.get("showVerifiedBadge")), category=pg.get("category"),
                pic=pg.get("profilePictureUrl"), url=pg.get("pageUrl"),
            )
    for r in raw["posts"]:
        k = key(r.get("inputUrl") or r.get("facebookUrl") or "")
        if k not in out or not (r.get("time") or r.get("timestamp")):
            continue
        kind, image = media_info(r)
        out[k]["posts"][r.get("postId") or r.get("url")] = post(
            id=r.get("postId"), url=r.get("url"), image=image, text=r.get("text") or "",
            likes=num(r.get("likes")), comments=num(r.get("comments")), shares=num(r.get("shares")),
            views=num(r.get("viewsCount")), type=kind,
            collabs=[k] + [c.get("name") for c in r.get("collaborators") or [] if isinstance(c, dict)],
            reactions={label: num(r.get(f)) for f, label in REACTIONS if num(r.get(f))},
            ts=iso(r.get("time") or r.get("timestamp")),
        )
    return {k: {"profile": v["profile"], "posts": list(v["posts"].values())} for k, v in out.items()}
