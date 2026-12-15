# Track System

Facebook + TikTok post tracker. Paste a page/profile URL, get a dashboard with
the latest posts, engagement numbers, photos/videos, and exports
(Excel / CSV / JSON / HTML report / ZIP of media).

Scraping is done by [Apify](https://apify.com) actors, so you need an Apify token.

## Run it

    pip install -r requirements.txt
    # put APIFY_TOKEN=... in a .env file (see .env.example)
    python app.py

Then open <http://127.0.0.1:5000>.

## Ads column (`has_ad`)

Facebook does not expose "is this post an ad" in the posts dataset, so the app
checks whether the post is currently used by an active ad:

- **Accounts you own** get the free path. If the tracked page/profile is yours,
  the app uses the Meta Graph API or TikTok Business API to read your own active
  ads and matches them to posts by exact post/video id.
- **Everything else** (and any owned-account check that cannot give a complete
  answer) falls back to the **Meta Ad Library**: a second Apify actor
  (`apify/facebook-ads-scraper`) fetches the page's currently active ads and
  matches them by identical/similar ad text, a link to the same post, or the
  same photo/video file on the CDN.
- `has_ad` is `Yes`, `No`, or `—`. `—` means the ads check was off, unavailable,
  or failed — not that the post has no ad.

### Free check for your own accounts

Fill the optional values in `.env` (see `.env.example`):

- `META_ACCESS_TOKEN` — a long-lived user or system-user token with `ads_read`
  and `pages_show_list`. Your own ad accounts work in development mode; no app
  review is needed for them. `META_AD_ACCOUNT_IDS` optionally limits the scan.
- `TIKTOK_ACCESS_TOKEN`, `TIKTOK_ADVERTISER_IDS`, `TIKTOK_OWNED_HANDLES` — the
  Business API token, the advertiser ids to scan, and the `@handles` you own.
- `TIKTOK_DOWNLOAD_VIDEOS=true` stores TikTok video files in Apify. It is off by
  default to reduce transfer and storage usage; TikTok's direct media links may
  expire sooner.

`ADS_MODE` controls the policy: `auto` (default) uses the free check first and
falls back to the paid Ad Library; `library` always uses the paid check;
`owned` uses only the free APIs. Results are cached for `ADS_CACHE_SECONDS`.

Caveats:

- These APIs only see assets your token can access. They cannot detect ads run
  by pages you do not own — that is why the Ad Library fallback exists.
- If the free check is incomplete (missing scope, an unreachable ad account, too
  many pages, etc.), the app deliberately says `—` or falls back instead of
  guessing `No`.
- Only active ads are fetched (up to 100 per page for the Ad Library).
- TikTok has no paid fallback: competitor profiles stay `—`.
- Text matching on the Ad Library is heuristic. An image-only post whose
  creative was re-uploaded to the ad (different CDN URL, no text) may show `No`.
- The Ad Library run is paid separately by Apify (roughly $3.40–5.80 per 1,000
  ads), which is why the checkbox can be turned off.

## Video sound

Facebook sometimes stores a video as a video-only MP4 and keeps the audio in a
separate DASH track. The parser now captures that track (`media[].audio`), and:

- the post viewer plays it in sync automatically when the video file has no sound;
- the HTML report embeds it too and does the same.

The ZIP download contains the files as Facebook serves them, so a video file in
the ZIP can still be silent — use the report/dashboard (or “Open on Facebook”)
when you need the sound.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Flask app entry point, serves the dashboard |
| `config.py` | `.env` loading, shared columns, media allow-list |
| `apify_client.py` | Thin Apify REST wrapper (start run, status, dataset) |
| `routes.py` | `/api` endpoints |
| `platforms/` | Per-platform validation, Apify input and post parsing |
| `adlibrary.py` | Meta Ad Library cross-check for the `has_ad` column |
| `owned.py` | Free Meta Graph / TikTok Business ad check for your own accounts |
| `media.py` | Safe media proxy (host allow-list, Range support) |
| `exports.py` | XLSX / CSV / JSON / HTML / ZIP exporters |
| `static/` | Dashboard (HTML, CSS, JS) |

Add a platform by creating `platforms/<name>.py` with `NAME`, `ACTOR`,
`validate()`, `build_input()` and `parse()`, then register it in
`platforms/__init__.py`.
