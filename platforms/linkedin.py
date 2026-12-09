import scraper
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "LinkedIn", "likes": "reactions", "comments": "comments", "shares": "reposts", "views": None,
    "followers": "followers", "tags": "hashtags", "colors": ["#0a66c2", "#004182", "#5aa9e6"],
}
REACTIONS = {"LIKE": "Like", "PRAISE": "Celebrate", "EMPATHY": "Love", "INTEREST": "Insightful",
             "APPRECIATION": "Support", "ENTERTAINMENT": "Funny"}


def key(account):
    parts = url_parts(account.strip())
    if len(parts) >= 2 and parts[0] in ("in", "company"):
        return (parts[1] if parts[0] == "in" else "company/" + parts[1]).lower()
    return "/".join(parts).lower()


def url(k):
    return "https://www.linkedin.com/%s/" % (k if k.startswith("company/") else "in/" + k)


def fetch(accounts, pcfg, year):
    keys = [key(a) for a in accounts]
    people = [k for k in keys if not k.startswith("company/")]
    jobs = [("harvestapi~linkedin-profile-posts", {
        "targetUrls": [url(k) for k in keys], "maxPosts": pcfg.get("max_posts", 200),
        "postedLimitDate": "%d-01-01T00:00:00Z" % year, "includeReposts": False, "includeQuotePosts": True,
    })]
    if people:
        jobs.append(("harvestapi~linkedin-profile-scraper", {"queries": people, "profileScraperMode": "Profile details no email ($4 per 1k)"}))
    res = scraper.run_many(jobs)
    return {"posts": res[0], "profiles": res[1] if people else []}


def fmt_type(r):
    imgs = r.get("postImages") or []
    if r.get("postVideo") or r.get("video"):
        return "Video"
    if r.get("document"):
        return "Document"
    if r.get("article"):
        return "Article"
    if r.get("repost"):
        return "Quote"
    return "Carousel" if len(imgs) > 1 else "Image" if imgs else "Text"


def mentions(r):
    text = r.get("content") or ""
    names = [text[a["start"]:a["start"] + a["length"]] for a in r.get("contentAttributes") or []
             if "MENTION" in (a.get("type") or "") and a.get("length")]
    return [n.strip().replace(" ", "") for n in names if n.strip()]


def extract(raw, accounts):
    out = {key(a): {"profile": profile(url=url(key(a))), "posts": {}} for a in accounts}
    for pr in raw["profiles"]:
        k = (pr.get("publicIdentifier") or "").lower()
        if k in out:
            out[k]["profile"] = profile(
                fullName=" ".join(filter(None, [pr.get("firstName"), pr.get("lastName")])), bio=pr.get("about") or "",
                followers=num(pr.get("followerCount")), following=num(pr.get("connectionsCount")), verified=bool(pr.get("verified")),
                category=pr.get("headline"), pic=pr.get("photo") or (pr.get("profilePicture") or {}).get("url"), url=pr.get("linkedinUrl"),
            )
    for r in raw["posts"]:
        if r.get("repostedBy") or not (r.get("postedAt") or {}).get("date"):
            continue
        k = key((r.get("query") or {}).get("targetUrl") or "")
        if k not in out:
            continue
        prof, author = out[k]["profile"], r.get("author") or {}
        if not prof["fullName"]:
            prof.update(fullName=author.get("name") or k, category=author.get("info") or "", pic=(author.get("avatar") or {}).get("url"))
        eng = r.get("engagement") or {}
        imgs = r.get("postImages") or []
        out[k]["posts"][r.get("id")] = post(
            id=r.get("id"), url=r.get("linkedinUrl"), image=imgs[0].get("url") if imgs else None, text=r.get("content") or "",
            likes=num(eng.get("likes")), comments=num(eng.get("comments")), shares=num(eng.get("shares")),
            type=fmt_type(r), mentions=mentions(r),
            collabs=[k] + [c.get("publicIdentifier") or c.get("name") for c in r.get("collaborators") or [] if isinstance(c, dict)],
            reactions={REACTIONS.get(x["type"], x["type"].title()): x["count"] for x in eng.get("reactions") or []},
            ts=iso(r["postedAt"]["date"]),
        )
    return {k: {"profile": v["profile"], "posts": list(v["posts"].values())} for k, v in out.items()}
