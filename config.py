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
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env()

TOKEN = os.environ.get("APIFY_TOKEN")
API = "https://api.apify.com/v2"

# Normalized columns every platform produces (also the export columns).
COLUMNS = [
    "no", "platform", "author", "time", "type", "text", "media",
    "likes", "comments", "shares", "views", "url",
]
NUMERIC = ("likes", "comments", "shares", "views")

# Only these CDNs may be fetched through /api/media and the exports.
MEDIA_HOSTS = (
    ".fbcdn.net",
    ".tiktok.com", ".tiktokcdn.com", ".tiktokcdn-us.com", ".tiktokcdn-eu.com", ".tiktokv.com",
    ".apifyusercontent.com",
)
