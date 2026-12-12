"""Social Wrapped web app: type a username, get a story-style Wrapped for the whole year.

    python3 app.py            # http://127.0.0.1:8000
    python3 app.py --port 9000
"""
import argparse
import hashlib
import json
import os
import re
import threading
import traceback
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import analyze
import scraper
from platforms import HINTS, PLATFORMS

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DATA_DIR") or ("/tmp/social-wrapped-data" if os.environ.get("VERCEL") else ROOT / "data"))
CACHE = DATA / "cache"
IMG_CACHE = DATA / "imgcache"
VENDOR = DATA / "vendor"
CHART_JS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
IMG_HOSTS = ("cdninstagram.com", "fbcdn.net", "licdn.com", "redd.it", "redditmedia.com", "redditstatic.com",
             "hashnode.com", "twimg.com", "sc-cdn.net", "snapchat.com", "githubusercontent.com", "githubassets.com")
MAX_POSTS = 3000  # safety cap per wrap so a huge account can't run up a big scraping bill
JOBS = {}
LOCK = threading.Lock()


def config():
    f = ROOT / "config.json"
    return json.loads(f.read_text()) if f.exists() else {}


def cache_file(platform, key, year):
    safe = re.sub(r"[^a-z0-9_.-]+", "_", key.lower())
    return CACHE / platform / ("%s_%d.json" % (safe, year))


def platform_config(platform, cfg=None):
    cfg = cfg if cfg is not None else config()
    pcfg = dict((cfg.get("platforms") or {}).get(platform) or {})
    pcfg["max_posts"] = cfg.get("max_posts_per_wrap", MAX_POSTS)
    return cfg, pcfg


def finalize_wrap(platform, username, year, raw, cfg=None):
    mod = PLATFORMS[platform]
    key = mod.key(username)
    cfg = cfg if cfg is not None else config()
    scraper.report("Crunching the numbers...")
    data = mod.extract(raw, [username])[key]
    prof = data["profile"]
    if not data["posts"] and not (prof.get("followers") or prof.get("pic")):
        raise RuntimeError("%s returned no profile or posts for '%s' in %d. Check the username or link; the profile may "
                           "be private, renamed, have no posts that year, or not be visible to logged-out visitors."
                           % (mod.META["label"], key, year))
    result = analyze.analyze(key, data["profile"], data["posts"], year, cfg.get("timezone_offset_hours", 0))
    result["profile"]["fullName"] = result["profile"]["fullName"] or key
    result.update(platform=platform, meta=mod.META, year=year, extra=data.get("extra", {}),
                  generatedAt=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    f = cache_file(platform, key, year)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(result, ensure_ascii=False))
    (f.with_suffix(".raw.json")).write_text(json.dumps(raw, ensure_ascii=False))
    return result


def build_wrap(platform, username, year):
    mod = PLATFORMS[platform]
    cfg, pcfg = platform_config(platform)
    raw = mod.fetch([username], pcfg, year)
    return finalize_wrap(platform, username, year, raw, cfg)


def run_job(job_id, platform, username, year):
    job = JOBS[job_id]
    scraper.set_reporter(lambda m: job["log"].append(m))
    try:
        job["status"] = "running"
        job["result"] = build_wrap(platform, username, year)
        job["status"] = "done"
    except BaseException as e:
        traceback.print_exc()
        job["status"], job["error"] = "error", str(e) or e.__class__.__name__


def start_job(platform, username, year):
    key = PLATFORMS[platform].key(username)
    f = cache_file(platform, key, year)
    if f.exists():
        return {"status": "done", "cached": True, "result": json.loads(f.read_text())}
    with LOCK:
        for jid, j in JOBS.items():
            if j["sig"] == (platform, key, year) and j["status"] in ("queued", "running"):
                return {"id": jid, "status": j["status"]}
        jid = uuid.uuid4().hex[:12]
        JOBS[jid] = {"sig": (platform, key, year), "status": "queued", "log": [], "result": None, "error": None}
    threading.Thread(target=run_job, args=(jid, platform, username, year), daemon=True).start()
    return {"id": jid, "status": "queued"}


def fetch_bytes(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
        return r.read(), r.headers.get("Content-Type", "image/jpeg")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if "/api/jobs/" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def send(self, code, body, ctype="application/json", cache=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self.send(200, (ROOT / "templates" / "app.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/vendor/chart.js":
            f = VENDOR / "chart.umd.min.js"
            if not f.exists():
                VENDOR.mkdir(parents=True, exist_ok=True)
                f.write_bytes(fetch_bytes(CHART_JS)[0])
            return self.send(200, f.read_bytes(), "application/javascript", "max-age=86400")
        if u.path == "/api/platforms":
            return self.send(200, [{"id": k, "label": m.META["label"], "colors": m.META["colors"], "hint": HINTS[k]}
                                   for k, m in PLATFORMS.items()])
        if u.path == "/api/recent":
            items = []
            for f in sorted(CACHE.glob("*/*.json"), key=lambda f: -f.stat().st_mtime):
                if f.name.endswith(".raw.json"):
                    continue
                d = json.loads(f.read_text())
                items.append({"platform": d["platform"], "username": d["username"], "year": d["year"],
                              "pic": d["profile"].get("pic"), "label": d["meta"]["label"], "colors": d["meta"]["colors"]})
            return self.send(200, items[:24])
        if u.path.startswith("/api/jobs/"):
            job = self.handle_get_job(u.path.rsplit("/", 1)[-1])
            if not job:
                return self.send(404, {"error": "unknown job"})
            return self.send(200, {k: job.get(k) for k in ("id", "status", "log", "result", "error") if k in job})
        if u.path == "/img":
            return self.image(parse_qs(u.query).get("u", [""])[0])
        self.send(404, {"error": "not found"})

    def image(self, url):
        host = urlparse(url).hostname or ""
        if not url.startswith("https://") or not any(host == h or host.endswith("." + h) for h in IMG_HOSTS):
            return self.send(400, {"error": "image host not allowed"})
        f = IMG_CACHE / hashlib.md5(url.encode()).hexdigest()
        if not f.exists():
            try:
                data, _ = fetch_bytes(url)
            except Exception:
                return self.send(502, {"error": "image fetch failed"})
            IMG_CACHE.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        return self.send(200, f.read_bytes(), "image/jpeg", "max-age=604800")

    def handle_start_wrap(self, platform, username, year):
        return start_job(platform, username, year)

    def handle_get_job(self, job_id):
        return JOBS.get(job_id)

    def do_POST(self):
        if urlparse(self.path).path != "/api/wrap":
            return self.send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            platform = body.get("platform")
            username = (body.get("username") or "").strip().split("#")[0].split("?")[0].rstrip("/")
            now_year = datetime.now(timezone.utc).year
            year = int(body.get("year") or now_year)
        except (ValueError, TypeError):
            return self.send(400, {"error": "bad request"})
        if platform not in PLATFORMS or not username or not re.fullmatch(r"[\w@./:\-]{1,120}", username):
            return self.send(400, {"error": "Pick a platform and enter a valid username."})
        if year != now_year:
            return self.send(400, {"error": "Only %d wraps are available right now." % now_year})
        self.send(200, self.handle_start_wrap(platform, username, year))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    ap.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"))
    args = ap.parse_args()
    scraper.load_env()
    print("Social Wrapped running at http://%s:%d" % (args.host, args.port))
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
