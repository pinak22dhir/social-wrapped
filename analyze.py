"""Turn normalized posts into Wrapped insights for any platform."""
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
STADIUM = 90000
FORMAT_BADGES = {
    "Reel": ("The Reel Machine", "Over half your feed moved. Short video is your love language."),
    "Video": ("The Video Star", "You'd rather show it than say it."),
    "Photo": ("The Classic Shooter", "Still photos, timeless vibes."),
    "Image": ("The Visual Storyteller", "Every post comes with a picture worth a thousand words."),
    "Carousel": ("The Carousel Curator", "Why post one image when you can post ten?"),
    "Text": ("The Wordsmith", "No visuals needed. Your words do the heavy lifting."),
    "Link": ("The Curator", "You find the good stuff and share it first."),
    "Quote": ("The Commentator", "You add your take to the conversation."),
    "Deep dive": ("The Deep Diver", "Long reads, big ideas, no shortcuts."),
    "Quick read": ("The Snack Chef", "Bite-sized posts your readers finish in one sitting."),
    "Spotlight": ("The Spotlight Star", "Short, snappy and made for the Spotlight."),
    "Reply": ("The Reply Machine", "You live in the replies, and people love it."),
}
REACTION_BADGES = {
    "Insightful": ("The Thought Leader", "People don't just like your posts, they learn from them."),
    "Celebrate": ("The Hype Magnet", "Your wins become everybody's wins."),
    "Love": ("The Heart Winner", "Your audience doesn't like you, they love you."),
    "Funny": ("The Comedian", "You bring the laughs."), "Haha": ("The Comedian", "You bring the laughs."),
    "Wow": ("The Mind Blower", "Your posts make jaws drop."),
    "Sad": ("The Tearjerker", "You make people feel things."),
    "Angry": ("The Provocateur", "You're not afraid to stir the pot."),
    "Support": ("The Community Pillar", "Your people have your back."), "Care": ("The Community Pillar", "Your people have your back."),
}


def avg(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else 0


def hour_label(h):
    return "%d %s" % (h % 12 or 12, "AM" if h < 12 else "PM")


def public(p):
    if not p:
        return None
    cap = p["title"] or p["text"]
    return {
        "url": p["url"], "image": p["image"], "type": p["type"], "title": p["title"][:120],
        "caption": cap[:140] + ("..." if len(cap) > 140 else ""),
        "likes": p["likes"], "comments": p["comments"], "shares": p["shares"], "views": p["views"],
        "saves": p.get("saves", 0), "engagement": p["engagement"], "date": p["dt"].strftime("%b %d, %Y"),
    }


def persona(s):
    badges = []
    for fmt, share in sorted(s["share"].items(), key=lambda kv: -kv[1]):
        if share >= (0.4 if fmt == "Carousel" else 0.5):
            badges.append(FORMAT_BADGES.get(fmt, ("The %s Specialist" % fmt, "You found your format and owned it.")))
    total = sum(s["reactions"].values())
    for name, count in sorted(s["reactions"].items(), key=lambda kv: -kv[1]):
        if name != "Like" and total and count / total >= 0.1 and name in REACTION_BADGES:
            badges.append(REACTION_BADGES[name])
            break
    if s["ratio"] is not None:
        if s["ratio"] < 0.75:
            badges.append(("The Controversial One", "Your posts split the room, and that gets people talking."))
        elif s["ratio"] >= 0.95:
            badges.append(("The Crowd Favorite", "Almost nobody downvotes you."))
    if s["read"] >= 10:
        badges.append(("The Deep Diver", "Long reads, big ideas, no shortcuts."))
    h = s["best_hour"]
    if h >= 22 or h < 5:
        badges.append(("The Night Owl", "Your audience shows up after dark."))
    elif 5 <= h < 9:
        badges.append(("The Early Bird", "Your followers love you with their morning coffee."))
    if s["per_week"] >= 7:
        badges.append(("The Daily Driver", "A post a day keeps the algorithm happy."))
    elif s["per_week"] < 1:
        badges.append(("The Rare Gem", "You post rarely, so every drop is an event."))
    if s["viral"] >= 5:
        badges.append(("The Viral Hunter", "One post blew way past the rest."))
    if s["conv"] >= 0.05:
        badges.append(("The Conversation Starter", "People don't just react, they talk back."))
    if not badges:
        badges.append(("The Steady Creator", "Consistent and balanced, no wild swings."))
    seen = list(dict.fromkeys(badges))
    return {"title": seen[0][0], "desc": seen[0][1]}, [b[0] for b in seen]


def analyze(username, info, raw_posts, year, tz):
    posts = []
    for p in raw_posts:
        if not p.get("ts"):
            continue
        p = dict(p, dt=datetime.strptime(p["ts"], "%Y-%m-%dT%H:%M:%S") + timedelta(hours=tz))
        p["engagement"] = p["likes"] + p["comments"] + p["shares"]
        if p["dt"].year == year:
            posts.append(p)
    posts.sort(key=lambda p: p["dt"])
    out = {"username": username, "profile": info, "empty": not posts}
    if not posts:
        return out

    n = len(posts)
    eng = [p["engagement"] for p in posts]
    likes, comments = sum(p["likes"] for p in posts), sum(p["comments"] for p in posts)
    shares, views = sum(p["shares"] for p in posts), sum(p["views"] for p in posts)
    saves = sum(p.get("saves", 0) for p in posts)
    span_days = max((posts[-1]["dt"] - posts[0]["dt"]).days, 1)
    median_eng = statistics.median(eng)
    by_eng = sorted(posts, key=lambda p: p["engagement"], reverse=True)
    viewed = [p for p in posts if p["views"]]

    monthly_posts, monthly_eng = [0] * 12, defaultdict(list)
    heat = [[0] * 24 for _ in range(7)]
    hour_eng, day_eng, fmt_groups, tag_eng, group_eng = (defaultdict(list) for _ in range(5))
    for p in posts:
        m, d, h = p["dt"].month - 1, p["dt"].weekday(), p["dt"].hour
        monthly_posts[m] += 1
        monthly_eng[m].append(p["engagement"])
        heat[d][h] += 1
        hour_eng[h].append(p["engagement"])
        day_eng[d].append(p["engagement"])
        fmt_groups[p["type"]].append(p["engagement"])
        for t in set(p["hashtags"]):
            tag_eng[t].append(p["engagement"])
        if p["group"]:
            group_eng[p["group"]].append(p["engagement"])

    def best_of(groups):
        pool = {k: v for k, v in groups.items() if len(v) >= 2} or groups
        return max(pool, key=lambda k: avg(pool[k]))

    def ranked(groups, label, limit=10):
        return sorted(({label: k, "count": len(v), "avgEngagement": avg(v)} for k, v in groups.items()),
                      key=lambda x: (x["count"], x["avgEngagement"]), reverse=True)[:limit]

    best_hour, best_day = best_of(hour_eng), best_of(day_eng)
    formats = sorted(({"name": k, "count": len(v), "share": round(len(v) / n, 3), "avgEngagement": avg(v)}
                      for k, v in fmt_groups.items()), key=lambda f: f["count"], reverse=True)

    mentions = Counter(m for p in posts for m in p["mentions"] if m != username).most_common(10)
    collab_posts = [p for p in posts if len(p["collabs"]) > 1]
    collabs = Counter(c for p in collab_posts for c in p["collabs"] if c != username).most_common(10)
    emojis = Counter(e for p in posts for e in EMOJI_RE.findall(p["text"])).most_common(8)
    reactions = Counter()
    for p in posts:
        reactions.update(p["reactions"])
    ratios = [p["ratio"] for p in posts if p["ratio"]]
    reads = [p["readMinutes"] for p in posts if p["readMinutes"]]

    days = sorted({p["dt"].date() for p in posts})
    longest = cur = 1
    gap = 0
    for a, b in zip(days, days[1:]):
        diff = (b - a).days
        cur = cur + 1 if diff == 1 else 1
        longest, gap = max(longest, cur), max(gap, diff)

    cap_lens = [len(p["text"]) for p in posts]
    cap_median = statistics.median(cap_lens)
    short = [p["engagement"] for p in posts if len(p["text"]) <= cap_median]
    long_ = [p["engagement"] for p in posts if len(p["text"]) > cap_median]
    weekday = [p["engagement"] for p in posts if p["dt"].weekday() < 5]
    weekend = [p["engagement"] for p in posts if p["dt"].weekday() >= 5]
    busiest = max(range(12), key=lambda i: monthly_posts[i])
    best_month = max(monthly_eng, key=lambda i: avg(monthly_eng[i]))
    conv = max(posts, key=lambda p: p["comments"] / p["likes"] if p["likes"] else 0)
    viral = round(by_eng[0]["engagement"] / median_eng, 1) if median_eng else 0
    per_week = round(n / (span_days / 7), 1) if span_days >= 7 else float(n)
    pers, badges = persona({
        "share": {f["name"]: f["share"] for f in formats}, "reactions": dict(reactions), "ratio": avg(ratios) if ratios else None,
        "read": avg(reads), "best_hour": best_hour, "per_week": per_week, "viral": viral, "conv": comments / likes if likes else 0,
    })
    followers = info["followers"]

    out.update({
        "totals": {
            "posts": n, "likes": likes, "comments": comments, "shares": shares, "views": views, "saves": saves,
            "engagement": sum(eng), "avgViews": avg([p["views"] for p in viewed]),
            "avgLikes": avg([p["likes"] for p in posts]), "avgComments": avg([p["comments"] for p in posts]),
            "avgEngagement": avg(eng), "medianEngagement": median_eng,
            "engagementRate": round(avg(eng) / followers * 100, 3) if followers else 0,
            "postsPerWeek": per_week, "everyNDays": round(span_days / n, 1),
            "watchHours": round(sum(p["views"] * p["duration"] for p in viewed) / 3600),
            "stadiums": round(likes / STADIUM, 1),
            "readMinutes": sum(reads), "avgReadMinutes": avg(reads),
            "readerHours": round(sum(p["views"] * p["readMinutes"] for p in posts) / 60),
            "avgRatio": round(avg(ratios) * 100) if ratios else None,
        },
        "topPosts": [public(p) for p in by_eng[:6]],
        "topViewed": public(max(viewed, key=lambda p: p["views"])) if viewed else None,
        "conversationStarter": public(conv) if conv["comments"] else None,
        "firstPost": public(posts[0]), "lastPost": public(posts[-1]),
        "monthly": {"labels": MONTHS, "posts": monthly_posts,
                    "avgEngagement": [avg(monthly_eng[i]) if i in monthly_eng else None for i in range(12)]},
        "heatmap": heat, "days": DAYS,
        "hourly": [avg(hour_eng.get(h, [])) for h in range(24)],
        "best": {"day": DAYS[best_day], "hour": hour_label(best_hour), "dayEng": avg(day_eng[best_day]), "hourEng": avg(hour_eng[best_hour])},
        "weekdayVsWeekend": {"weekday": avg(weekday), "weekend": avg(weekend)},
        "formats": formats,
        "bestFormat": max(formats, key=lambda f: f["avgEngagement"]),
        "hashtags": ranked(tag_eng, "tag"),
        "groups": ranked(group_eng, "name"),
        "reactions": [{"name": k, "count": v} for k, v in reactions.most_common()],
        "mentions": [{"user": u, "count": c} for u, c in mentions],
        "collabs": {"posts": len(collab_posts), "avgEngagement": avg([p["engagement"] for p in collab_posts]),
                    "soloAvgEngagement": avg([p["engagement"] for p in posts if len(p["collabs"]) <= 1]),
                    "partners": [{"user": u, "count": c} for u, c in collabs]},
        "emojis": [{"emoji": e, "count": c} for e, c in emojis],
        "streak": {"longest": longest, "longestGapDays": gap, "activeDays": len(days)},
        "captions": {"avgLength": round(avg(cap_lens)), "shortAvgEng": avg(short), "longAvgEng": avg(long_),
                     "verdict": "Short & sweet wins" if avg(short) >= avg(long_) else "Storytelling wins"},
        "busiestMonth": {"name": MONTHS[busiest], "count": monthly_posts[busiest]},
        "bestMonth": {"name": MONTHS[best_month], "avgEngagement": avg(monthly_eng[best_month])},
        "viralFactor": viral,
        "persona": pers, "badges": badges,
    })
    return out


def analyze_platform(name, module, extracted, cfg):
    pcfg = cfg["platforms"][name]
    year, tz = cfg["year"], cfg.get("timezone_offset_hours", 0)
    results = [analyze(k, v["profile"], v["posts"], year, tz) for k, v in
               ((module.key(a), extracted[module.key(a)]) for a in pcfg["accounts"])]
    for r in results:
        r["profile"]["fullName"] = r["profile"]["fullName"] or r["username"]
    leaderboard = sorted(
        ({"username": r["username"], "pic": r["profile"]["pic"], "followers": r["profile"]["followers"],
          "posts": r.get("totals", {}).get("posts", 0), "avgEngagement": r.get("totals", {}).get("avgEngagement", 0),
          "engagementRate": r.get("totals", {}).get("engagementRate", 0), "persona": r.get("persona", {}).get("title", "-")}
         for r in results),
        key=lambda x: (x["engagementRate"], x["avgEngagement"]), reverse=True,
    )
    for r in results:
        t = r.get("totals")
        print("  %s %s: %s" % (name, r["username"], "no %d posts found" % year if r["empty"] else
              "%d posts, %d engagements, persona '%s'" % (t["posts"], t["engagement"], r["persona"]["title"])))
    return {"platform": name, "meta": module.META, "year": year,
            "generatedAt": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            "profiles": results, "leaderboard": leaderboard}
