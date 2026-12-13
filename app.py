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
from html import escape as html_escape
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


def adsense_config(cfg=None):
    scraper.load_env()
    cfg = cfg if cfg is not None else config()
    raw_client = (os.environ.get("ADSENSE_CLIENT") or cfg.get("adsense_client") or "").strip()
    if re.fullmatch(r"pub-\d{10,20}", raw_client):
        raw_client = "ca-" + raw_client
    client = raw_client if re.fullmatch(r"ca-pub-\d{10,20}", raw_client) else ""
    raw_slot = (os.environ.get("ADSENSE_SLOT") or cfg.get("adsense_slot") or "").strip()
    slot = raw_slot if re.fullmatch(r"\d{6,20}", raw_slot) else ""
    return client, slot


def site_base_url(headers):
    env_url = (os.environ.get("SITE_URL") or "").strip().rstrip("/")
    if env_url and re.fullmatch(r"https?://[A-Za-z0-9.\-:]+", env_url):
        return env_url
    proto = (headers.get("X-Forwarded-Proto") or "http").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "http"
    host = (headers.get("X-Forwarded-Host") or headers.get("Host") or "127.0.0.1:8000").split(",")[0].strip()
    if not re.fullmatch(r"[A-Za-z0-9.\-:]+", host):
        host = "127.0.0.1:8000"
    return "%s://%s" % (proto, host)


def render_app_html(headers):
    base = site_base_url(headers)
    client, slot = adsense_config()
    seo_tags = [
        '<link rel="canonical" href="%s/">' % html_escape(base),
        '<meta property="og:url" content="%s/">' % html_escape(base),
        '<meta property="og:image" content="%s/og.svg">' % html_escape(base),
        '<meta name="twitter:image" content="%s/og.svg">' % html_escape(base),
    ]
    if client:
        c_esc = html_escape(client)
        seo_tags.append('<meta name="google-adsense-account" content="%s">' % c_esc)
        seo_tags.append('<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=%s" crossorigin="anonymous"></script>' % c_esc)
    page = (ROOT / "templates" / "app.html").read_text(encoding="utf-8")
    page = page.replace("<!--__SEO_HEAD__-->", "\n".join(seo_tags))
    page = page.replace("/*__ADSENSE__*/null", json.dumps({"client": client, "slot": slot}))
    return page


def static_doc_html(headers, kind):
    base = site_base_url(headers)
    client, _ = adsense_config()
    ads_tag = ('<meta name="google-adsense-account" content="%s">' % html_escape(client)) if client else ""
    if kind == "privacy":
        title = "Privacy Policy - Social Wrapped"
        desc = "How Social Wrapped handles public social profile lookups, local browser Vibe Check answers, cookies, and Google AdSense."
        body = (
            "<h1>Privacy Policy</h1>"
            "<p class='lead'>Last updated: %s</p>"
            "<h2>1. Public Profile Data</h2>"
            "<p>Social Wrapped only reads publicly visible profile and post data for the username or public link you enter. We never ask for your social media passwords or private logins.</p>"
            "<h2>2. Vibe Check Answers &amp; Local Storage</h2>"
            "<p>Your optional Vibe Check quiz answers (such as daily scrolling time and platform habits) are saved locally in your browser via <code>localStorage</code> to build your Story slides and badges.</p>"
            "<h2>3. Caching &amp; Logs</h2>"
            "<p>Generated public wraps may be cached temporarily so reopening the same wrap is instant. Standard server logs may record technical request metadata for reliability and abuse prevention.</p>"
            "<h2>4. Advertising &amp; Cookies (Google AdSense)</h2>"
            "<p>When Google AdSense is enabled on this site, third-party vendors including Google may use cookies or web beacons to serve ads based on your prior visits to this or other websites. "
            "You can opt out of personalized advertising by visiting <a href='https://adssettings.google.com' target='_blank' rel='noopener'>Google Ads Settings</a>.</p>"
            "<h2>5. Contact</h2>"
            "<p>Questions about Social Wrapped? Open an issue on <a href='https://github.com/pinak22dhir/social-wrapped' target='_blank' rel='noopener'>GitHub</a>.</p>"
        ) % datetime.now(timezone.utc).strftime("%B %d, %Y")
    else:
        title = "About - Social Wrapped"
        desc = "Learn how Social Wrapped turns public posts and optional Vibe Check habits across 8 social platforms into an animated year-in-review story."
        body = (
            "<h1>About Social Wrapped</h1>"
            "<p class='lead'>A Spotify-Wrapped-style recap for your public social media year across Instagram, X, Snapchat, LinkedIn, Facebook, Reddit, Hashnode, and GitHub.</p>"
            "<h2>How It Works</h2>"
            "<p>Enter any public username or profile link to generate an animated 9:16 Story recap, a downloadable share card, and an analytics dashboard showing your top posts, golden hour, posting heatmap, formats, and creator persona.</p>"
            "<h2>Interactive Vibe Check</h2>"
            "<p>Because public feeds do not show private habits like daily scrolling time, DMs, or saved drafts, our optional Vibe Check lets you answer 4–5 quick questions per platform to unlock extra Story slides and badges.</p>"
            "<h2>Supported Platforms</h2>"
            "<p>Instagram, X (Twitter), Snapchat, LinkedIn, Facebook Pages, Reddit (users &amp; subreddits), Hashnode, and GitHub.</p>"
        )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>%s</title><meta name='description' content='%s'>"
        "<link rel='canonical' href='%s/%s'>%s"
        "<style>body{margin:0;background:#07070c;color:#f6f6fa;font-family:Inter,-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.65}"
        "main{max-width:760px;margin:0 auto;padding:48px 22px 72px}a{color:#fa7e1e}"
        "h1{font-size:clamp(34px,6vw,52px);letter-spacing:-1.5px;margin:0 0 10px}"
        "h2{font-size:20px;margin:28px 0 8px;color:#fff}p{color:#c9c9da}.lead{font-size:17px;color:#9a9ab0}"
        ".back{display:inline-block;margin-bottom:24px;padding:8px 16px;border-radius:999px;border:1px solid #24243a;color:#fff;text-decoration:none;font-weight:700;font-size:14px}"
        "footer{margin-top:44px;padding-top:20px;border-top:1px solid #24243a;font-size:13px;color:#9a9ab0;display:flex;gap:16px;flex-wrap:wrap}</style>"
        "</head><body><main><a class='back' href='/'>&larr; Back to Social Wrapped</a>%s"
        "<footer><a href='/'>Home</a><a href='/about'>About</a><a href='/privacy'>Privacy Policy</a><a href='/sitemap.xml'>Sitemap</a></footer>"
        "</main></body></html>"
    ) % (html_escape(title), html_escape(desc), html_escape(base), html_escape(kind), ads_tag, body)


OG_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#962fbf"/><stop offset="50%" stop-color="#d62976"/><stop offset="100%" stop-color="#fa7e1e"/>'
    '</linearGradient></defs>'
    '<rect width="1200" height="630" fill="#07070c"/>'
    '<circle cx="180" cy="120" r="260" fill="#962fbf" opacity="0.28"/>'
    '<circle cx="1040" cy="540" r="280" fill="#fa7e1e" opacity="0.24"/>'
    '<rect x="70" y="70" width="1060" height="490" rx="36" fill="#13131d" stroke="#2a2a42" stroke-width="2"/>'
    '<text x="130" y="165" fill="#fa7e1e" font-family="Inter,Segoe UI,sans-serif" font-size="24" font-weight="800" letter-spacing="4">YOUR YEAR, WRAPPED</text>'
    '<text x="130" y="295" fill="url(#g)" font-family="Inter,Segoe UI,sans-serif" font-size="96" font-weight="900">Social Wrapped</text>'
    '<text x="130" y="370" fill="#d0d0e4" font-family="Inter,Segoe UI,sans-serif" font-size="32" font-weight="600">Animated Stories, Vibe Check &amp; Analytics for 8 Social Platforms</text>'
    '<text x="130" y="475" fill="#9a9ab0" font-family="Inter,Segoe UI,sans-serif" font-size="24" font-weight="700">Instagram  ·  Snapchat  ·  X  ·  LinkedIn  ·  Reddit  ·  Facebook  ·  GitHub  ·  Hashnode</text>'
    '</svg>'
)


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
            return self.send(200, render_app_html(self.headers), "text/html; charset=utf-8")
        if u.path == "/robots.txt":
            base = site_base_url(self.headers)
            txt = "User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /img\nSitemap: %s/sitemap.xml\n" % base
            return self.send(200, txt, "text/plain; charset=utf-8", "max-age=3600")
        if u.path == "/sitemap.xml":
            base = html_escape(site_base_url(self.headers))
            urls = "".join("<url><loc>%s%s</loc><changefreq>weekly</changefreq></url>" % (base, p) for p in ("/", "/about", "/privacy"))
            xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">%s</urlset>' % urls
            return self.send(200, xml, "application/xml; charset=utf-8", "max-age=3600")
        if u.path == "/ads.txt":
            client, _ = adsense_config()
            if client:
                pub = client.replace("ca-", "", 1)
                txt = "google.com, %s, DIRECT, f08c47fec0942fa0\n" % pub
            else:
                txt = "# Configure ADSENSE_CLIENT=ca-pub-XXXXXXXXXXXXXXXX to activate ads.txt\n"
            return self.send(200, txt, "text/plain; charset=utf-8", "max-age=3600")
        if u.path == "/og.svg":
            return self.send(200, OG_SVG, "image/svg+xml; charset=utf-8", "max-age=86400")
        if u.path in ("/privacy", "/about"):
            return self.send(200, static_doc_html(self.headers, u.path.lstrip("/")), "text/html; charset=utf-8")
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
