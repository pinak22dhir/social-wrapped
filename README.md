# Social Wrapped

A Spotify-Wrapped-style recap for public social media accounts. Type a username (or paste a profile link),
and get an animated story of this year, a shareable image card and a charts dashboard.

Platforms: Instagram, X, Snapchat, LinkedIn, Facebook, Reddit (users and subreddits), Hashnode, GitHub.

## Setup

Python 3.8+ only, no pip installs.

```bash
cp .env.example .env        # then put your Apify API token(s) in it: APIFY_TOKEN=... or APIFY_TOKENS=tok1,tok2,tok3
                            # and, for GitHub, a token with no scopes: GITHUB_TOKEN=...
python3 app.py              # http://127.0.0.1:8000  (use --port to change)
```

If an Apify token runs out of credits or hits its usage limit, the scraper automatically fails over to the next token in `APIFY_TOKENS` (or `APIFY_TOKEN_2`, `APIFY_TOKEN_3`, ...).

Never commit `.env`. It is git-ignored.

## Deploy (Railway or Render)

The server reads `PORT` (and binds `0.0.0.0` when it is set), and `DATA_DIR` for saved wraps and the image cache.
Point `DATA_DIR` at a persistent volume, otherwise saved wraps are lost on every redeploy.

- **Railway**: create a project from this repo (`railway.json` sets the start command), add a volume mounted at
  `/data`, and set the variables `DATA_DIR=/data`, `APIFY_TOKEN`, `GITHUB_TOKEN`.
- **Render**: create a Blueprint from this repo (`render.yaml`, Starter plan with a 1 GB disk at `/var/data`),
  then fill in `APIFY_TOKEN` and `GITHUB_TOKEN` in the dashboard.

A public deploy lets anyone start paid scraper runs on your token, so watch your scraper usage.

## SEO & Google AdSense

Social Wrapped serves `/robots.txt`, `/sitemap.xml`, `/ads.txt`, `/og.svg`, `/about`, and `/privacy` out of the box, plus Open Graph, Twitter Card, and `WebApplication` / `FAQPage` JSON-LD metadata.

To enable Google AdSense (Auto Ads, `/ads.txt`, and responsive display slots):
- Set `ADSENSE_CLIENT=ca-pub-XXXXXXXXXXXXXXXX` in `.env` or Vercel Environment Variables.
- Optionally set `ADSENSE_SLOT=1234567890` to activate the responsive ad units on the home and results views.
- Optionally set `SITE_URL=https://your-domain.vercel.app` for explicit canonical/sitemap URLs.

## How data is fetched

| Platform | Source | Notes |
| --- | --- | --- |
| Instagram | `instagram-profile-scraper` + `instagram-post-scraper` (paid) | ~$0.0017/post. Instagram serves ~12 posts per page, so big accounts take a few minutes |
| X | `kaitoeasyapi` tweet scraper, falls back to `apidojo/tweet-scraper` (paid) | On the free plan: max 50 tweets (main) or 10 (fallback) |
| LinkedIn | `harvestapi` profile + posts (paid) | Use the full profile URL; `?utm_...` share links are fine |
| Facebook | `facebook-pages-scraper` + `facebook-posts-scraper` (paid) | Pages only, ~$0.005/post |
| Reddit | `automation-lab/reddit-scraper` (paid) | `u/name` or `r/name`; subreddits use the year's top posts |
| Snapchat | Public profile page (free) | Snapchat only exposes the ~12 most recent Spotlights |
| Hashnode | Public GraphQL API (free) | API currently errors after the first page of 20 posts |
| GitHub | Official GraphQL API (free, needs `GITHUB_TOKEN`) | "Posts" are the year's PRs, issues and new repos; commits, reviews and streaks come from the contribution calendar |

Each wrap fetches all public posts from the chosen year, capped at 3,000 (`max_posts_per_wrap` in `config.json`).
Finished wraps are cached in `data/cache/`, so reopening one is free. Saved wraps are always reused; delete the cache file to re-fetch.
Private or non-existent profiles return a clear error instead of an empty wrap.

## Files

- `app.py`: local web server, background jobs with live progress, cache, image proxy
- `platforms/`: one module per platform, each turning its source data into a shared post/profile schema
- `analyze.py`: insights (totals, golden hour, formats, reactions, streaks, personas, ...)
- `templates/app.html`: the web app (story player, confetti, share card, dashboard)
- `run.py` / `build.py`: older batch mode that renders static pages for the accounts in `config.json`
