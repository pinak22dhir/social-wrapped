"""Vercel Python serverless entrypoint for Social Wrapped."""
import base64
import json
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import scraper  # noqa: E402
from platforms import PLATFORMS, facebook, linkedin, reddit, twitter  # noqa: E402

DIRECT_PLATFORMS = {"github", "hashnode", "snapchat"}


def _encode_job(data):
    raw = zlib.compress(json.dumps(data, separators=(",", ":")).encode())
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_job(token):
    try:
        padded = token + "=" * (-len(token) % 4)
        return json.loads(zlib.decompress(base64.urlsafe_b64decode(padded)).decode())
    except Exception:
        return None


def _apify_specs(platform, username, year, pcfg):
    k = PLATFORMS[platform].key(username)
    max_posts = pcfg.get("max_posts", app.MAX_POSTS)
    if platform == "instagram":
        return [
            ("profiles", "apify~instagram-profile-scraper", {"usernames": [k]}),
            ("posts", "apify~instagram-post-scraper", {
                "username": [k], "resultsLimit": max_posts,
                "onlyPostsNewerThan": "%d-01-01" % year,
                "dataDetailLevel": pcfg.get("data_detail_level", "basicData"),
            }),
        ]
    if platform == "facebook":
        urls = [{"url": facebook.page_url(k)}]
        return [
            ("profiles", "apify~facebook-pages-scraper", {"startUrls": urls}),
            ("posts", "apify~facebook-posts-scraper", {
                "startUrls": urls, "resultsLimit": max_posts,
                "onlyPostsNewerThan": "%d-01-01" % year,
                "onlyPostsOlderThan": "%d-01-01" % (year + 1),
            }),
        ]
    if platform == "linkedin":
        specs = [("posts", "harvestapi~linkedin-profile-posts", {
            "targetUrls": [linkedin.url(k)], "maxPosts": max_posts,
            "postedLimitDate": "%d-01-01T00:00:00Z" % year,
            "includeReposts": False, "includeQuotePosts": True,
        })]
        if not k.startswith("company/"):
            specs.append(("profiles", "harvestapi~linkedin-profile-scraper", {
                "queries": [k],
                "profileScraperMode": "Profile details no email ($4 per 1k)",
            }))
        return specs
    if platform == "reddit":
        sort = "new" if k.startswith("u/") else pcfg.get("sort", "top")
        return [("posts", "automation-lab~reddit-scraper", {
            "urls": [reddit.url(k)], "sort": sort, "timeFilter": "year",
            "maxPostsPerSource": max_posts, "includeComments": False,
            "postedAfter": "%d-01-01" % year, "postedBefore": "%d-01-01" % (year + 1),
        })]
    if platform == "twitter":
        window = "since:%d-01-01_00:00:00_UTC until:%d-01-01_00:00:00_UTC" % (year, year + 1)
        return [("posts", twitter.ACTOR, {
            "twitterContent": "from:%s %s" % (k, window),
            "maxItems": max_posts, "queryType": "Latest",
        })]
    raise ValueError("Unsupported platform: %s" % platform)


class handler(app.Handler):
    """Stateless Vercel request handler sharing routes with app.Handler."""

    def handle_start_wrap(self, platform, username, year):
        key = PLATFORMS[platform].key(username)
        f = app.cache_file(platform, key, year)
        if f.exists():
            return {"status": "done", "cached": True, "result": json.loads(f.read_text())}
        try:
            if platform in DIRECT_PLATFORMS:
                return {"status": "done", "result": app.build_wrap(platform, username, year)}
            _, pcfg = app.platform_config(platform)
            runs = []
            cur_ti = 0
            for k, actor, payload in _apify_specs(platform, username, year, pcfg):
                run, cur_ti = scraper.start_with_fallback(actor, payload, start_index=cur_ti)
                runs.append({"k": k, "id": run["id"], "ti": cur_ti})
            return {"id": _encode_job({"p": platform, "u": username, "y": year, "r": runs}), "status": "running"}
        except Exception as e:
            return {"error": str(e) or e.__class__.__name__}

    def handle_get_job(self, job_id):
        state = _decode_job(job_id)
        if not state:
            return None
        platform, username, year = state["p"], state["u"], state["y"]
        try:
            statuses = [(entry, scraper.token(entry.get("ti", 0))) for entry in state["r"]]
            statuses = [(entry, tok, scraper.run_status(entry["id"], tok=tok)) for entry, tok in statuses]
            pending = [run for _, _, run in statuses if run["status"] in ("READY", "RUNNING")]
            if pending:
                total = sum(scraper.dataset_count(run["defaultDatasetId"], tok=tok) for _, tok, run in statuses)
                return {"status": "running", "log": ["Collected %d items so far..." % total],
                        "result": None, "error": None}
            for _, _, run in statuses:
                if run["status"] != "SUCCEEDED":
                    return {"status": "error", "log": [], "result": None,
                            "error": "Run %s finished with status %s" % (run["id"], run["status"])}

            raw = {entry["k"]: scraper.fetch_dataset(run["defaultDatasetId"], tok=tok) for entry, tok, run in statuses}
            if platform == "twitter" and not raw.get("posts"):
                first_tok = scraper.token(state["r"][0].get("ti", 0))
                if not state.get("fb") and "at capacity" in scraper.run_log(state["r"][0]["id"], tok=first_tok):
                    _, pcfg = app.platform_config(platform)
                    k = twitter.key(username)
                    fb_run, fb_ti = scraper.start_with_fallback(twitter.FALLBACK, {
                        "twitterHandles": [k], "maxItems": pcfg.get("max_posts", app.MAX_POSTS),
                        "sort": "Latest", "start": "%d-01-01" % year, "end": "%d-01-01" % (year + 1),
                    })
                    next_id = _encode_job({"p": platform, "u": username, "y": year,
                                           "r": [{"k": "posts", "id": fb_run["id"], "ti": fb_ti}], "fb": True})
                    return {"id": next_id, "status": "running",
                            "log": ["X free-plan queue is busy, retrying with backup scraper (max 10 tweets)..."],
                            "result": None, "error": None}
                if state.get("fb"):
                    return {"status": "error", "log": [], "result": None,
                            "error": "X's free-plan scraper queue is full right now. Try again in a few minutes."}
            if platform == "linkedin":
                raw.setdefault("profiles", [])

            cfg, _ = app.platform_config(platform)
            result = app.finalize_wrap(platform, username, year, raw, cfg)
            return {"status": "done", "log": ["Done!"], "result": result, "error": None}
        except Exception as e:
            return {"status": "error", "log": [], "result": None, "error": str(e) or e.__class__.__name__}
