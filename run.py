"""Full pipeline: scrape -> analyze -> build.

  python3 run.py                         # every platform in config.json that has accounts
  python3 run.py --only reddit,hashnode  # just some platforms (hub still includes the others' saved data)
  python3 run.py --skip-scrape           # rebuild from data/ without spending credits
"""
import argparse
import json
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import analyze
import build
from platforms import PLATFORMS

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def scrape(name, cfg):
    pcfg = cfg["platforms"][name]
    try:
        raw = PLATFORMS[name].fetch(pcfg["accounts"], pcfg, cfg["year"])
    except Exception:
        print("  ! %s scrape failed:\n%s" % (name, traceback.format_exc(limit=2)))
        return
    (DATA / name).mkdir(parents=True, exist_ok=True)
    (DATA / name / "raw.json").write_text(json.dumps(raw, indent=1, ensure_ascii=False))
    print("  saved data/%s/raw.json" % name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated platforms")
    ap.add_argument("--skip-scrape", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text())
    names = [n for n, p in cfg["platforms"].items() if n in PLATFORMS and p.get("enabled", True) and p.get("accounts")]
    if args.only:
        names = [n for n in names if n in args.only.split(",")]

    if not args.skip_scrape:
        print("[1/3] Scraping: %s" % ", ".join(names))
        with ThreadPoolExecutor(max(len(names), 1)) as ex:
            list(ex.map(lambda n: scrape(n, cfg), names))

    print("[2/3] Analyzing")
    for n in names:
        raw_file = DATA / n / "raw.json"
        if not raw_file.exists():
            print("  ! no data for %s yet, run without --skip-scrape" % n)
            continue
        mod = PLATFORMS[n]
        extracted = mod.extract(json.loads(raw_file.read_text()), cfg["platforms"][n]["accounts"])
        insights = analyze.analyze_platform(n, mod, extracted, cfg)
        (DATA / n / "insights.json").write_text(json.dumps(insights, indent=1, ensure_ascii=False))

    print("[3/3] Building")
    build.main()
    print("Done. Open wrapped/index.html (or: python3 -m http.server -d wrapped 8000)")


if __name__ == "__main__":
    main()
