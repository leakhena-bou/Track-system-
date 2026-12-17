"""Settings shared by the whole app."""
import os
from pathlib import Path

ROOT = Path(__file__).parent


def _load_env():
    """Read APIFY_TOKEN from a local .env file so you don't retype it in PowerShell."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip().strip("\"'")


_load_env()


def _csv(name):
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


TOKEN = os.environ.get("APIFY_TOKEN")
API = "https://api.apify.com/v2"

# Optional free ad check for accounts you own. Leave the tokens blank to keep
# using the paid Meta Ad Library only.
META_TOKEN = os.environ.get("META_ACCESS_TOKEN", "").strip()
META_VERSION = os.environ.get("META_API_VERSION", "v21.0").strip() or "v21.0"
META_AD_ACCOUNTS = _csv("META_AD_ACCOUNT_IDS")   # optional: skip /me/adaccounts discovery
TIKTOK_TOKEN = os.environ.get("TIKTOK_ACCESS_TOKEN", "").strip()
TIKTOK_ADVERTISERS = _csv("TIKTOK_ADVERTISER_IDS")
TIKTOK_HANDLES = _csv("TIKTOK_OWNED_HANDLES")    # e.g. @mybrand (the accounts you own)
TIKTOK_DOWNLOAD_VIDEOS = (os.environ.get("TIKTOK_DOWNLOAD_VIDEOS", "false").strip().lower()
                          in {"1", "true", "yes", "on"})

# auto   = free owned-account API first, Meta Ad Library fallback (default)
# library = always use the paid Meta Ad Library
# owned   = only use the free owned-account APIs (never start a paid ads run)
ADS_MODE = (os.environ.get("ADS_MODE", "auto").strip() or "auto").lower()
ADS_CACHE_SECONDS = int(os.environ.get("ADS_CACHE_SECONDS", "300"))

# Highest value the "Posts" box accepts (and the API's limit). The Apify actors
# have no meaningful cap of their own (TikTok allows up to 1,000,000, Facebook
# has no maximum), so this is purely a cost/runtime guard. Raise it in .env,
# e.g. MAX_POSTS="2000", if you really want that many posts per run.
try:
    MAX_POSTS = max(1, int(os.environ.get("MAX_POSTS", "500")))
except ValueError:
    MAX_POSTS = 500

# Normalized columns every platform produces (also the export columns).
COLUMNS = [
    "no", "platform", "author", "time", "type", "has_ad", "text", "media",
    "likes", "comments", "shares", "views", "url",
]
NUMERIC = ("likes", "comments", "shares", "views")

# Only these CDNs may be fetched through /api/media and the exports.
# api.apify.com is where Apify serves the TikTok video files it stored for us.
MEDIA_HOSTS = (
    ".fbcdn.net",
    ".tiktok.com", ".tiktokcdn.com", ".tiktokcdn-us.com", ".tiktokcdn-eu.com", ".tiktokv.com",
    ".apifyusercontent.com", "api.apify.com",
)
