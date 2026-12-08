"""Hashnode via its free public GraphQL API (no Apify credits needed)."""
import json
import time
import urllib.request

from apify import report
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "Hashnode", "likes": "reactions", "comments": "responses", "shares": None, "views": "views",
    "followers": "followers", "tags": "tags", "colors": ["#2962ff", "#1e3a8a", "#38bdf8"],
}
ENDPOINT = "https://gql-beta.hashnode.com/"
QUERY = """query($u: String!, $after: String) { user(username: $u) {
  username name tagline profilePicture followersCount followingsCount dateJoined bio { text }
  posts(first: 20, after: $after) { totalDocuments pageInfo { hasNextPage endCursor } edges { node {
    id title brief url publishedAt reactionCount responseCount replyCount views readTimeInMinutes
    coverImage { url } tags { name } publication { title } coAuthors { username } } } } } }"""


def key(account):
    parts = url_parts(account)
    return (parts[-1] if parts else account).strip().lstrip("@").lower()


def gql(variables, attempts=4):
    req = urllib.request.Request(ENDPOINT, data=json.dumps({"query": QUERY, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "social-wrapped/1.0"})
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode())
            if data.get("errors"):
                raise RuntimeError("Hashnode API: %s" % data["errors"][0].get("message"))
            return data["data"]["user"]
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(2 ** i * 2)


def fetch(accounts, pcfg, year):
    users = {}
    for a in accounts:
        k, after, posts, user = key(a), None, [], None
        report("  hashnode: fetching @%s" % k)
        while len(posts) < pcfg.get("max_posts", 2000):
            try:
                page_user = gql({"u": k, "after": after})
            except Exception as e:
                if not posts:
                    raise
                report("  ! hashnode @%s: stopped paginating after %d posts (%s)" % (k, len(posts), e))
                break
            user = page_user or user
            if not page_user:
                break
            page = [e["node"] for e in user["posts"]["edges"]]
            posts += page
            report("Collected %d posts so far..." % len(posts))
            info = user["posts"]["pageInfo"]
            if not info["hasNextPage"] or not page or page[-1]["publishedAt"][:4] < str(year):
                break
            after = info["endCursor"]
        if user:
            user["posts"] = {"totalDocuments": user["posts"]["totalDocuments"], "items": posts}
        users[k] = user
    return {"users": users}


def read_type(minutes):
    return "Quick read" if minutes < 4 else "Deep dive" if minutes >= 10 else "Standard read"


def extract(raw, accounts):
    out = {}
    for a in accounts:
        k = key(a)
        u = raw["users"].get(k)
        if not u:
            out[k] = {"profile": profile(fullName=k, url="https://hashnode.com/@" + k), "posts": []}
            continue
        prof = profile(
            fullName=u.get("name") or k, bio=(u.get("bio") or {}).get("text") or "", followers=num(u.get("followersCount")),
            following=num(u.get("followingsCount")), postsTotal=num(u["posts"]["totalDocuments"]), category=u.get("tagline"),
            pic=u.get("profilePicture"), url="https://hashnode.com/@" + k, groupLabel="Publications",
        )
        posts = [post(
            id=n["id"], url=n["url"], image=(n.get("coverImage") or {}).get("url"), title=n.get("title") or "",
            text=(n.get("title") or "") + "\n" + (n.get("brief") or ""), likes=num(n.get("reactionCount")),
            comments=num(n.get("responseCount")), views=num(n.get("views")), readMinutes=num(n.get("readTimeInMinutes")),
            type=read_type(num(n.get("readTimeInMinutes"))), hashtags=[t["name"] for t in n.get("tags") or []], mentions=[],
            collabs=[k] + [c["username"] for c in n.get("coAuthors") or []], group=(n.get("publication") or {}).get("title"),
            ts=iso(n["publishedAt"]),
        ) for n in u["posts"]["items"]]
        out[k] = {"profile": prof, "posts": posts}
    return out
