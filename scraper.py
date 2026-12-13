"""Minimal REST client for the hosted scraper API (stdlib only)."""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://api.apify.com/v2"
_local = threading.local()


def set_reporter(fn):
    """Per-thread progress callback (used by the web app to stream status)."""
    _local.reporter = fn


def report(msg):
    print(msg)
    fn = getattr(_local, "reporter", None)
    if fn:
        fn(msg.strip())


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def tokens():
    """Return ordered, deduplicated Apify tokens from env (.env locally or Vercel env vars)."""
    load_env()
    found = []
    for name in ("APIFY_TOKEN", "SCRAPER_TOKEN"):
        v = os.environ.get(name, "").strip()
        if v:
            found.append(v)
    multi = os.environ.get("APIFY_TOKENS", "")
    for part in multi.replace("\n", ",").replace(";", ",").split(","):
        p = part.strip()
        if p:
            found.append(p)
    for i in range(1, 21):
        for prefix in ("APIFY_TOKEN_", "SCRAPER_TOKEN_"):
            v = os.environ.get("%s%d" % (prefix, i), "").strip()
            if v:
                found.append(v)
    unique = list(dict.fromkeys(found))
    if not unique:
        raise RuntimeError("APIFY_TOKEN missing. Put APIFY_TOKEN or APIFY_TOKENS in .env locally or in Vercel Environment Variables.")
    return unique


def token(index=0):
    toks = tokens()
    return toks[index] if 0 <= index < len(toks) else toks[0]


class ScraperError(RuntimeError):
    def __init__(self, code, path, body):
        self.code = code
        self.path = path
        self.body = body
        super().__init__("Scraper API error %s on %s: %s" % (code, path, body[:500]))


def is_token_exhausted(err):
    if not isinstance(err, ScraperError):
        return False
    if err.code in (401, 402, 403, 429):
        return True
    low = err.body.lower()
    return any(w in low for w in ("usage", "quota", "limit", "exceeded", "insufficient", "credit", "balance", "payment", "invalid token"))


def api(method, path, body=None, tok=None):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + (tok or token()), "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise ScraperError(e.code, path, e.read().decode("utf-8", "ignore"))


def start_with_fallback(actor, payload, start_index=0):
    toks = tokens()
    last_err = None
    for idx in range(start_index, len(toks)):
        try:
            run = api("POST", "/acts/%s/runs" % actor, payload, tok=toks[idx])["data"]
            print("  started %s (run %s, token #%d)" % (actor, run["id"], idx + 1))
            report("Fetching posts...")
            return run, idx
        except ScraperError as e:
            last_err = e
            if is_token_exhausted(e) and idx + 1 < len(toks):
                print("  token #%d exhausted/rejected (%s), switching to backup token #%d..." % (idx + 1, e.code, idx + 2))
                report("Switching to backup scraper token...")
                continue
            raise
    raise last_err


def start(actor, payload):
    return start_with_fallback(actor, payload)[0]


def run_status(run_id, tok=None):
    return api("GET", "/actor-runs/" + run_id, tok=tok)["data"]


def dataset_count(dataset_id, tok=None):
    return api("GET", "/datasets/" + dataset_id, tok=tok)["data"].get("itemCount", 0)


def fetch_dataset(dataset_id, tok=None):
    items, offset = [], 0
    while True:
        page = api("GET", "/datasets/%s/items?clean=true&offset=%d&limit=1000" % (dataset_id, offset), tok=tok)
        items += page
        if len(page) < 1000:
            return [i for i in items if not i.get("error")]
        offset += 1000


def run_log(run_id, tok=None):
    req = urllib.request.Request(API + "/actor-runs/%s/log" % run_id, headers={"Authorization": "Bearer " + (tok or token())})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "ignore")


def wait_and_fetch(run, tok=None):
    last = None
    while run["status"] in ("READY", "RUNNING"):
        time.sleep(4)
        run = run_status(run["id"], tok=tok)
        count = dataset_count(run["defaultDatasetId"], tok=tok)
        if count != last:
            report("Collected %d items so far..." % count)
            last = count
    if run["status"] != "SUCCEEDED":
        raise RuntimeError("Run %s finished with status %s" % (run["id"], run["status"]))
    _local.last_run = (run, tok)
    return fetch_dataset(run["defaultDatasetId"], tok=tok)


def last_run_log():
    """Plain-text log of the most recent run finished in this thread ('' if none)."""
    entry = getattr(_local, "last_run", None)
    if not entry:
        return ""
    run, tok = entry if isinstance(entry, tuple) else (entry, None)
    return run_log(run["id"], tok=tok)


def run_many(jobs):
    """Start all (actor, payload) jobs at once (rotating tokens if one is exhausted), then collect their items."""
    started = []
    cur_idx = 0
    for actor, payload in jobs:
        run, cur_idx = start_with_fallback(actor, payload, start_index=cur_idx)
        started.append((run, token(cur_idx)))
    return [wait_and_fetch(r, tok=tok) for r, tok in started]
