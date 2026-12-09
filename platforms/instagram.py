import scraper
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Instagram", "likes": "likes", "comments": "comments", "shares": None, "views": "plays",
    "followers": "followers", "tags": "hashtags", "colors": ["#962fbf", "#d62976", "#fa7e1e"],
}


def key(account):
    parts = url_parts(account)
    return (parts[0] if parts else account).strip().lstrip("@").lower()


def fetch(accounts, pcfg, year):
    users = [key(a) for a in accounts]
    profiles, posts = scraper.run_many([
        ("apify~instagram-profile-scraper", {"usernames": users}),
        ("apify~instagram-post-scraper", {
            "username": users, "resultsLimit": pcfg.get("max_posts", 400),
            "onlyPostsNewerThan": "%d-01-01" % year, "dataDetailLevel": pcfg.get("data_detail_level", "basicData"),
        }),
    ])
    return {"profiles": profiles, "posts": posts}


def owners(p):
    return [p.get("ownerUsername")] + [c.get("username") for c in p.get("coauthorProducers") or []]


def fmt_type(p):
    if p.get("productType") == "clips":
        return "Reel"
    return {"Video": "Video", "Sidecar": "Carousel", "Image": "Photo"}.get(p.get("type"), p.get("type") or "Other")


def extract(raw, accounts):
    out = {key(a): {"profile": profile(url="https://www.instagram.com/%s/" % key(a)), "posts": {}} for a in accounts}
    for pr in raw["profiles"]:
        k = (pr.get("username") or "").lower()
        if k in out:
            out[k]["profile"] = profile(
                fullName=pr.get("fullName") or k, bio=pr.get("biography"), followers=num(pr.get("followersCount")),
                following=num(pr.get("followsCount")), postsTotal=num(pr.get("postsCount")), verified=bool(pr.get("verified")),
                category=pr.get("businessCategoryName"), pic=pr.get("profilePicUrlHD") or pr.get("profilePicUrl"), url=pr.get("url"),
            )
    for r in raw["posts"]:
        if not r.get("timestamp"):
            continue
        collabs = owners(r)
        p = post(
            id=r.get("id"), url=r.get("url"), image=r.get("displayUrl"), text=r.get("caption") or "",
            likes=num(r.get("likesCount")), comments=num(r.get("commentsCount")),
            views=num(r.get("videoPlayCount")) or num(r.get("videoViewCount")), duration=num(r.get("videoDuration")),
            type=fmt_type(r), hashtags=r.get("hashtags") or None, mentions=r.get("mentions") or None,
            collabs=collabs, ts=iso(r["timestamp"]),
        )
        for o in collabs:
            if o and o.lower() in out:
                out[o.lower()]["posts"][p["id"] or p["url"]] = p
    return {k: {"profile": v["profile"], "posts": list(v["posts"].values())} for k, v in out.items()}
