"""GitHub via the official GraphQL API (free, needs a GITHUB_TOKEN with no scopes)."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import scraper
from scraper import report
from platforms.common import num, iso, post, profile, url_parts

META = {
    "label": "GitHub", "likes": "stars & reactions", "comments": "comments", "shares": "forks", "views": None,
    "followers": "followers", "tags": "languages", "colors": ["#24292f", "#6e40c9", "#2ea043"],
}
ENDPOINT = "https://api.github.com/graphql"
REPO = "repository { nameWithOwner primaryLanguage { name } }"
ITEM = "id title url createdAt body comments { totalCount } reactions { totalCount } " + REPO
CONNECTIONS = {
    "pullRequestContributions": "pullRequest { %s merged }" % ITEM,
    "issueContributions": "issue { %s }" % ITEM,
    "repositoryContributions": "repository { id nameWithOwner url createdAt description stargazerCount forkCount "
                               "openGraphImageUrl primaryLanguage { name } }",
}
PROFILE = """login name bio avatarUrl company url followers { totalCount } following { totalCount }
  repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }"""
TOTALS = """totalCommitContributions totalPullRequestContributions totalIssueContributions
  totalPullRequestReviewContributions totalRepositoryContributions restrictedContributionsCount
  contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
  commitContributionsByRepository(maxRepositories: 10) { repository { nameWithOwner } contributions { totalCount } }"""


def key(account):
    parts = url_parts(account.strip())
    return (parts[0] if parts else account).lstrip("@").lower()


def token():
    scraper.load_env()
    tok = os.environ.get("GITHUB_TOKEN")
    if not tok:
        raise RuntimeError("GITHUB_TOKEN missing. Create a token at github.com/settings/tokens (no scopes needed) "
                           "and add GITHUB_TOKEN=... to .env.")
    return tok


def gql(query, variables, attempts=3):
    req = urllib.request.Request(ENDPOINT, data=json.dumps({"query": query, "variables": variables}).encode(), headers={
        "Authorization": "Bearer " + token(), "Content-Type": "application/json", "User-Agent": "social-wrapped/1.0"})
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise RuntimeError("GitHub rejected GITHUB_TOKEN (401). Check the token in .env.")
            if i == attempts - 1 or e.code < 500:
                raise RuntimeError("GitHub API error %s: %s" % (e.code, e.read().decode()[:300]))
            time.sleep(2 ** i * 2)
            continue
        if data.get("errors"):
            raise RuntimeError("GitHub API: %s" % data["errors"][0].get("message"))
        return data["data"]


def window(year):
    end = min(datetime(year + 1, 1, 1, tzinfo=timezone.utc), datetime.now(timezone.utc))
    return {"from": "%d-01-01T00:00:00Z" % year, "to": end.strftime("%Y-%m-%dT%H:%M:%SZ")}


def page(login, year, field, after):
    q = ("query($login: String!, $from: DateTime!, $to: DateTime!, $after: String) { user(login: $login) { "
         "contributionsCollection(from: $from, to: $to) { %s(first: 100, after: $after) { "
         "pageInfo { hasNextPage endCursor } nodes { %s } } } } }" % (field, CONNECTIONS[field]))
    user = gql(q, dict(window(year), login=login, after=after))["user"]
    return user["contributionsCollection"][field]


def fetch(accounts, pcfg, year):
    users = {}
    for a in accounts:
        k = key(a)
        report("  github: fetching @%s" % k)
        q = ("query($login: String!, $from: DateTime!, $to: DateTime!) { user(login: $login) { %s "
             "contributionsCollection(from: $from, to: $to) { %s } } }" % (PROFILE, TOTALS))
        user = gql(q, dict(window(year), login=k))["user"]
        if not user:
            users[k] = None
            continue
        cc = user["contributionsCollection"]
        for field in CONNECTIONS:
            nodes, after = [], None
            while len(nodes) < pcfg.get("max_posts", 3000):
                conn = page(k, year, field, after)
                nodes += conn["nodes"]
                if not conn["pageInfo"]["hasNextPage"]:
                    break
                after = conn["pageInfo"]["endCursor"]
            cc[field] = nodes
            report("Collected %d %s so far..." % (len(nodes), {"pullRequestContributions": "pull requests",
                   "issueContributions": "issues", "repositoryContributions": "new repos"}[field]))
        users[k] = user
    return {"users": users}


def lang(repo):
    return [(repo.get("primaryLanguage") or {}).get("name")] if repo.get("primaryLanguage") else []


def item_post(k, it, kind):
    repo = it["repository"]
    return post(
        id=it["id"], url=it["url"], title=it["title"] or "", text=(it["title"] or "") + "\n" + (it.get("body") or "")[:500],
        likes=num(it["reactions"]["totalCount"]), comments=num(it["comments"]["totalCount"]), type=kind,
        hashtags=lang(repo), mentions=[], collabs=[k], group=repo["nameWithOwner"], ts=iso(it["createdAt"]),
    )


def streak(days):
    longest = cur = 0
    for d in days:
        cur = cur + 1 if d["contributionCount"] else 0
        longest = max(longest, cur)
    return longest


def extract(raw, accounts):
    out = {}
    for a in accounts:
        k = key(a)
        u = raw["users"].get(k)
        if not u:
            out[k] = {"profile": profile(fullName=k, url="https://github.com/" + k), "posts": []}
            continue
        cc = u["contributionsCollection"]
        prof = profile(
            fullName=u.get("name") or u["login"], bio=u.get("bio") or "", followers=num(u["followers"]["totalCount"]),
            following=num(u["following"]["totalCount"]), postsTotal=num(u["repositories"]["totalCount"]),
            category=u.get("company"), pic=u.get("avatarUrl"), url=u.get("url"), groupLabel="Repositories",
        )
        posts = [item_post(k, n["pullRequest"], "Merged PR" if n["pullRequest"]["merged"] else "Pull request")
                 for n in cc["pullRequestContributions"]]
        posts += [item_post(k, n["issue"], "Issue") for n in cc["issueContributions"]]
        posts += [post(
            id=r["id"], url=r["url"], image=r.get("openGraphImageUrl"), title=r["nameWithOwner"],
            text=r["nameWithOwner"] + "\n" + (r.get("description") or ""), likes=num(r["stargazerCount"]),
            shares=num(r["forkCount"]), type="New repo", hashtags=lang(r), mentions=[], collabs=[k],
            group=r["nameWithOwner"], ts=iso(r["createdAt"]),
        ) for r in (n["repository"] for n in cc["repositoryContributions"])]
        days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
        busiest = max(days, key=lambda d: d["contributionCount"]) if days else None
        extra = {
            "contributions": cc["contributionCalendar"]["totalContributions"], "commits": cc["totalCommitContributions"],
            "pullRequests": cc["totalPullRequestContributions"], "issues": cc["totalIssueContributions"],
            "reviews": cc["totalPullRequestReviewContributions"], "reposCreated": cc["totalRepositoryContributions"],
            "privateContributions": cc["restrictedContributionsCount"],
            "activeDays": sum(1 for d in days if d["contributionCount"]), "longestStreak": streak(days),
            "busiestDay": {"date": busiest["date"], "count": busiest["contributionCount"]} if busiest else None,
            "topCommitRepos": [{"name": r["repository"]["nameWithOwner"], "commits": r["contributions"]["totalCount"]}
                               for r in cc["commitContributionsByRepository"]],
        }
        out[k] = {"profile": prof, "posts": posts, "extra": extra}
    return out
