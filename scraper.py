"""Minimal REST client for the hosted scraper API (stdlib only)."""
import json
import os
import sys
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


def token():
    load_env()
    tok = os.environ.get("SCRAPER_TOKEN")
    if not tok:
        sys.exit("SCRAPER_TOKEN missing. Put it in .env (see .env.example).")
    return tok


def api(method, path, body=None):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError("Scraper API error %s on %s: %s" % (e.code, path, e.read().decode()[:500]))


def start(actor, payload):
    run = api("POST", "/acts/%s/runs" % actor, payload)["data"]
    print("  started %s (run %s)" % (actor, run["id"]))
    report("Fetching posts...")
    return run


def wait_and_fetch(run):
    last = None
    while run["status"] in ("READY", "RUNNING"):
        time.sleep(4)
        run = api("GET", "/actor-runs/" + run["id"])["data"]
        count = api("GET", "/datasets/" + run["defaultDatasetId"])["data"].get("itemCount", 0)
        if count != last:
            report("Collected %d items so far..." % count)
            last = count
    if run["status"] != "SUCCEEDED":
        raise RuntimeError("Run %s finished with status %s" % (run["id"], run["status"]))
    _local.last_run = run
    items, offset = [], 0
    while True:
        page = api("GET", "/datasets/%s/items?clean=true&offset=%d&limit=1000" % (run["defaultDatasetId"], offset))
        items += page
        if len(page) < 1000:
            return [i for i in items if not i.get("error")]
        offset += 1000


def last_run_log():
    """Plain-text log of the most recent run finished in this thread ('' if none)."""
    run = getattr(_local, "last_run", None)
    if not run:
        return ""
    req = urllib.request.Request(API + "/actor-runs/%s/log" % run["id"], headers={"Authorization": "Bearer " + token()})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "ignore")


def run_many(jobs):
    """Start all (actor, payload) jobs at once, then collect their dataset items in order."""
    runs = [start(actor, payload) for actor, payload in jobs]
    return [wait_and_fetch(r) for r in runs]
