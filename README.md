# Social Wrapped

A Spotify-Wrapped-style recap for public social media accounts. Type a username (or paste a profile link),
pick a year, and get an animated story with quizzes about your own stats, a shareable image card and a charts dashboard.

Platforms: Instagram, X, Snapchat, LinkedIn, Facebook, Reddit (users and subreddits), Hashnode.

## Setup

Python 3.8+ only, no pip installs.

```bash
cp .env.example .env        # then put your Apify API token in it: APIFY_TOKEN=...
python3 app.py              # http://127.0.0.1:8000  (use --port to change)
```

Never commit `.env`. It is git-ignored.

## How data is fetched

| Platform | Source | Notes |
| --- | --- | --- |
| Instagram | Apify `instagram-profile-scraper` + `instagram-post-scraper` | ~$0.0017/post. Instagram serves ~12 posts per page, so big accounts take a few minutes |
| X | Apify `kaitoeasyapi` tweet scraper, falls back to `apidojo/tweet-scraper` | On Apify's Free plan: max 50 tweets (main) or 10 (fallback) |
| LinkedIn | Apify `harvestapi` profile + posts | Use the full profile URL; `?utm_...` share links are fine |
| Facebook | Apify `facebook-pages-scraper` + `facebook-posts-scraper` | Pages only, ~$0.005/post |
| Reddit | Apify `automation-lab/reddit-scraper` | `u/name` or `r/name`; subreddits use the year's top posts |
| Snapchat | Public profile page (free) | Snapchat only exposes the ~12 most recent Spotlights |
| Hashnode | Public GraphQL API (free) | API currently errors after the first page of 20 posts |

Each wrap fetches all public posts from the chosen year, capped at 3,000 (`max_posts_per_wrap` in `config.json`).
Finished wraps are cached in `data/cache/`, so reopening one is free. "Refresh data" re-fetches.
Private or non-existent profiles return a clear error instead of an empty wrap.

## Files

- `app.py`: local web server, background jobs with live progress, cache, image proxy
- `platforms/`: one module per platform, each turning its source data into a shared post/profile schema
- `analyze.py`: insights (totals, golden hour, formats, reactions, streaks, personas, ...)
- `templates/app.html`: the web app (story player, quizzes, confetti, share card, dashboard)
- `run.py` / `build.py`: older batch mode that renders static pages for the accounts in `config.json`
