"""Render data/<platform>/insights.json into wrapped/ (hub + one page per platform, shared local assets)."""
import hashlib
import json
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "wrapped"
ASSETS = OUT / "assets"
CHART_JS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def download(url, name=None):
    if not url or not url.startswith("http"):
        return url
    name = name or hashlib.md5(url.encode()).hexdigest()[:16] + ".jpg"
    dest = ASSETS / name
    if not dest.exists():
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                dest.write_bytes(r.read())
        except Exception as e:
            print("  ! could not download %s (%s), using remote URL" % (url[:60], e))
            return url
    return "assets/" + name


def localize(insights):
    for p in insights["profiles"]:
        p["profile"]["pic"] = download(p["profile"]["pic"])
        for key in ("topViewed", "conversationStarter", "firstPost", "lastPost"):
            if p.get(key):
                p[key]["image"] = download(p[key]["image"])
        for post in p.get("topPosts", []):
            post["image"] = download(post["image"])
    pics = {p["username"]: p["profile"]["pic"] for p in insights["profiles"]}
    for row in insights["leaderboard"]:
        row["pic"] = pics.get(row["username"], row["pic"])


def hub_data(pages, year):
    platforms = []
    for ins in pages:
        accounts = [p for p in ins["profiles"] if not p["empty"]]
        monthly = [sum(p["monthly"]["posts"][i] for p in accounts) for i in range(12)]
        platforms.append({
            "name": ins["platform"], "label": ins["meta"]["label"], "colors": ins["meta"]["colors"], "likesWord": ins["meta"]["likes"],
            "posts": sum(p["totals"]["posts"] for p in accounts), "engagement": sum(p["totals"]["engagement"] for p in accounts),
            "likes": sum(p["totals"]["likes"] for p in accounts), "comments": sum(p["totals"]["comments"] for p in accounts),
            "views": sum(p["totals"]["views"] for p in accounts), "monthly": monthly,
            "accounts": [{
                "username": p["username"], "fullName": p["profile"]["fullName"], "pic": p["profile"]["pic"],
                "followers": p["profile"]["followers"], "empty": p["empty"],
                "posts": p.get("totals", {}).get("posts", 0), "engagement": p.get("totals", {}).get("engagement", 0),
                "engagementRate": p.get("totals", {}).get("engagementRate", 0),
                "persona": p.get("persona", {}).get("title"), "badges": p.get("badges", [])[:3],
                "top": p["topPosts"][0] if p.get("topPosts") else None,
            } for p in ins["profiles"]],
        })
    return {"year": year, "generatedAt": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "platforms": platforms}


def render(template, data, chart_src):
    html = (ROOT / "templates" / template).read_text()
    return html.replace("__CHART_SRC__", chart_src).replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))


def main():
    cfg = json.loads((ROOT / "config.json").read_text())
    ASSETS.mkdir(parents=True, exist_ok=True)
    pages = []
    for name in cfg["platforms"]:
        f = DATA / name / "insights.json"
        if f.exists():
            ins = json.loads(f.read_text())
            localize(ins)
            pages.append(ins)
    chart_src = download(CHART_JS, "chart.umd.min.js")
    nav = [{"name": p["platform"], "label": p["meta"]["label"], "colors": p["meta"]["colors"]} for p in pages]
    for ins in pages:
        ins["nav"] = nav
        (OUT / ins["platform"]).mkdir(exist_ok=True)
        (OUT / ins["platform"] / "index.html").write_text(render("wrapped.html", ins, chart_src))
        print("  built -> wrapped/%s/index.html" % ins["platform"])
    (OUT / "index.html").write_text(render("hub.html", hub_data(pages, cfg["year"]), chart_src))
    print("  built -> wrapped/index.html (hub)")


if __name__ == "__main__":
    main()
