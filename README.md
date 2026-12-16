# Track System

Facebook + TikTok post tracker. Paste a page/profile URL, get a dashboard with
the latest posts, engagement numbers, photos/videos, and exports
(Excel report / raw Excel / CSV / JSON / HTML report / ZIP of media).

Scraping is done by [Apify](https://apify.com) actors, so you need an Apify token.

## Run it

    pip install -r requirements.txt
    # put APIFY_TOKEN=... in a .env file (see .env.example)
    python app.py

Then open <http://127.0.0.1:5000>.

**Posts** is a free number box: type any count you need instead of picking from
a list. It is the number of latest posts fetched per run; the cap defaults to
500 and can be raised with `MAX_POSTS` in `.env`.

**Theme** — the sun/moon item in the sidebar (where Settings used to be)
switches between the bright and dark theme in one click. The choice is saved in
the browser (`localStorage`) and applied before the first paint, so reloads don't
flash white.

**Apify memory** — one link is tracked per run. Apify reserves 4,096 MB for every
running job against your account's total (16,384 MB on the free plan), so wait
for a previous run to finish before starting another. If the app says "out of
Actor memory", check <https://console.apify.com> → Runs for jobs still active.

**Download names** — every export is named after the tracked account, so files
from different pages no longer overwrite each other:

    nike_Posts.xlsx      Excel report (also used by the Reports sidebar item)
    nike_Postraw.xlsx    plain Excel rows, same order as the dashboard table
    nike_Posts.csv / .json / .html
    nike_Media.zip

The name comes from the Account name in the table and is cleaned for the file
system (slashes, emoji, etc. are removed; Khmer names are kept). If a run
returns no posts, the platform name is used instead (e.g. `Facebook_Postraw.xlsx`).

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

**TikTok is different:** the post itself carries an `isAd` flag, so no second
scrape is needed — competitor profiles get `Yes`/`No` for free from the same run.
Your own accounts still get the exact Business API match first, and it overrides
`isAd` when it succeeds. `isSponsored` (TikTok's "Paid partnership" label) is
about influencer brand deals, not ads, so the app ignores it.

### Free check for your own accounts

Fill the optional values in `.env` (see `.env.example`):

- `META_ACCESS_TOKEN` — a long-lived user or system-user token with `ads_read`
  and `pages_show_list`. Your own ad accounts work in development mode; no app
  review is needed for them. `META_AD_ACCOUNT_IDS` optionally limits the scan.
- `TIKTOK_ACCESS_TOKEN`, `TIKTOK_ADVERTISER_IDS`, `TIKTOK_OWNED_HANDLES` — the
  Business API token, the advertiser ids to scan, and the `@handles` you own.
- `TIKTOK_DOWNLOAD_VIDEOS=true` stores TikTok video files in Apify. It is **on by
  default** in `.env.example`, because the TikTok scraper returns no video link
  at all unless it downloads the file (see below); downloads are a charged Apify
  add-on.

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
- TikTok has no paid fallback. Its `isAd` flag is a snapshot of what TikTok
  labels at scrape time: ads built in Ads Manager that never use the organic post
  are invisible, so `No` is softer than the Meta column's `No`. Re-run to refresh.
- Text matching on the Ad Library is heuristic. An image-only post whose
  creative was re-uploaded to the ad (different CDN URL, no text) may show `No`.
- The Ad Library run is paid separately by Apify (roughly $3.40–5.80 per 1,000
  ads), which is why the checkbox can be turned off.

## Shared posts

When a tracked page shares another page's post, Facebook returns the share with
no text or media of its own — everything lives in a nested `sharedPost` object.
The parser follows that link (up to 5 levels), so the row shows the original
text and photos/videos, prefixed with `Shared from <page name>`. If the page also
wrote a comment above the share, that comment comes first.

The account, time, and likes/comments/shares stay those of the sharing page,
because that is its activity in the feed; the actor does not expose the original
post's engagement.

## TikTok video playback

The TikTok actor only returns a playable link for videos it downloads itself
(`shouldDownloadVideos`). With downloads off, its dataset has `mediaUrls: []`
and no `videoMeta.downloadAddr`, so there is nothing to play. Set
`TIKTOK_DOWNLOAD_VIDEOS=true` to get real video rows with a cover thumbnail and
a working player — same as Facebook.

Those files are served from Apify's key-value store
(`api.apify.com/v2/key-value-stores/.../records/*.mp4`), which is private to
your API token. The media proxy therefore sends `Authorization: Bearer
APIFY_TOKEN` for that host, and `api.apify.com` is in `MEDIA_HOSTS`. If the flag
is off, TikTok posts still show their cover and are marked as videos, and the
viewer says to re-run or open the post on TikTok.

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
