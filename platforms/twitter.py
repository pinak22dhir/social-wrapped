import scraper
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "X", "likes": "likes", "comments": "replies", "shares": "reposts", "views": "views",
    "followers": "followers", "tags": "hashtags", "colors": ["#1d1d1f", "#3a3a40", "#1d9bf0"],
}


def key(account):
    parts = url_parts(account.strip())
    return (parts[0] if parts else account).lstrip("@").lower()


ACTOR = "kaitoeasyapi~twitter-x-data-tweet-scraper-pay-per-result-cheapest"
FALLBACK = "apidojo~tweet-scraper"


def fetch(accounts, pcfg, year):
    # On the scraper's free plan: kaitoeasyapi returns up to 50 tweets but its shared queue is sometimes full;
    # apidojo/tweet-scraper always runs but returns only 10. Try the first, fall back to the second.
    window = "since:%d-01-01_00:00:00_UTC until:%d-01-01_00:00:00_UTC" % (year, year + 1)
    tweets = []
    for a in accounts:
        items, = scraper.run_many([(ACTOR, {"twitterContent": "from:%s %s" % (key(a), window),
                                          "maxItems": pcfg.get("max_posts", 3000), "queryType": "Latest"})])
        if not items and "at capacity" in scraper.last_run_log():
            scraper.report("X free-plan queue is busy, retrying with the backup scraper (max 10 tweets)...")
            items, = scraper.run_many([(FALLBACK, {"twitterHandles": [key(a)], "maxItems": pcfg.get("max_posts", 3000),
                                                 "sort": "Latest", "start": "%d-01-01" % year, "end": "%d-01-01" % (year + 1)})])
            if not items:
                raise RuntimeError("X's free-plan scraper queue is full right now. Try again in a few minutes.")
        tweets += items
    return {"posts": tweets}


def fmt_type(t, media):
    if t.get("isReply"):
        return "Reply"
    if t.get("isQuote"):
        return "Quote"
    kinds = {m.get("type") for m in media}
    if kinds & {"video", "animated_gif"}:
        return "Video"
    return "Photo" if "photo" in kinds else "Text"


def extract(raw, accounts):
    out = {key(a): {"profile": profile(url="https://x.com/" + key(a)), "posts": {}, "retweets": 0} for a in accounts}
    for t in raw["posts"]:
        if t.get("type") not in (None, "tweet"):
            continue
        author = t.get("author") or {}
        k = (author.get("userName") or "").lower()
        if t.get("isRetweet"):
            k = next((a for a in out if ("/%s/" % a) in (t.get("url") or "").lower()), k)
            if k in out:
                out[k]["retweets"] += 1
            continue
        if k not in out:
            continue
        if not out[k]["profile"]["fullName"]:
            out[k]["profile"] = profile(
                fullName=author.get("name"), bio=author.get("description") or "", followers=num(author.get("followers")),
                following=num(author.get("following")), postsTotal=num(author.get("statusesCount")),
                verified=bool(author.get("isBlueVerified") or author.get("isVerified")), category=author.get("location") or "",
                pic=(author.get("profilePicture") or "").replace("_normal.", "_400x400.") or None, url=author.get("url"),
            )
        media = (t.get("extendedEntities") or {}).get("media") or []
        ent = t.get("entities") or {}
        out[k]["posts"][t.get("id")] = post(
            id=t.get("id"), url=t.get("url"), image=media[0].get("media_url_https") if media else None,
            text=t.get("fullText") or t.get("text") or "", likes=num(t.get("likeCount")), comments=num(t.get("replyCount")),
            shares=num(t.get("retweetCount")) + num(t.get("quoteCount")), views=num(t.get("viewCount")),
            saves=num(t.get("bookmarkCount")), type=fmt_type(t, media),
            hashtags=[h.get("text") for h in ent.get("hashtags") or [] if h.get("text")] or None,
            mentions=[m.get("screen_name") for m in ent.get("user_mentions") or [] if m.get("screen_name")] or None,
            collabs=[k], ts=iso(t.get("createdAt")),
        )
    return {k: {"profile": v["profile"], "posts": list(v["posts"].values()), "extra": {"retweetsMade": v["retweets"]}}
            for k, v in out.items()}
