"""TikTok profile/video posts via the Apify clockworks~tiktok-scraper actor."""
import re
from urllib.parse import urlparse

from config import TIKTOK_DOWNLOAD_VIDEOS
from .base import make_row, unique

NAME = "tiktok"
ACTOR = "clockworks~tiktok-scraper"

# Downloading video files uses additional Apify storage and bandwidth. Keep it
# off by default; set TIKTOK_DOWNLOAD_VIDEOS=true in .env to store them.
DOWNLOAD_VIDEOS = TIKTOK_DOWNLOAD_VIDEOS


def validate(url):
    host = urlparse(url).hostname or ""
    if host != "tiktok.com" and not host.endswith(".tiktok.com"):
        raise ValueError("Enter a public TikTok profile URL, e.g. https://www.tiktok.com/@username")
    return url


def build_input(url, limit, newer):
    path = urlparse(url).path
    body = {
        "resultsPerPage": limit,
        "shouldDownloadVideos": DOWNLOAD_VIDEOS,
        "shouldDownloadSlideshowImages": DOWNLOAD_VIDEOS,
        "shouldDownloadCovers": False,
    }
    if "/video/" in path or "/photo/" in path:
        body["postURLs"] = [url]  # a single post
    else:
        handle = re.search(r"/@([^/?#]+)", path)
        if not handle:
            raise ValueError("Use a profile link like https://www.tiktok.com/@username")
        body["profiles"] = [handle.group(1)]
        body["profileScrapeSections"] = ["videos"]
        body["profileSorting"] = "latest"
    if newer:
        body["oldestPostDateUnified"] = newer
    return body


def _link(item):
    return item.get("downloadLink") or item.get("tiktokLink") if isinstance(item, dict) else item


def _http(value):
    return value if isinstance(value, str) and value.startswith("http") else None


def _video_url(post, meta, stored):
    """First playable link: Apify's stored copy first, then any direct address."""
    for candidate in (stored[0] if stored else None,
                      meta.get("downloadAddr"), meta.get("originalDownloadAddr"),
                      post.get("videoUrl"), post.get("videoUrlNoWaterMark"),
                      post.get("playAddr")):
        if _http(candidate):
            return candidate
    return None


def media_files(post):
    meta = post.get("videoMeta") or {}
    cover = meta.get("originalCoverUrl") or meta.get("coverUrl")
    stored = [u for u in (_http(u) for u in post.get("mediaUrls") or []) if u]
    if post.get("isSlideshow"):
        # Prefer Apify's stored copies: TikTok's own links are signed and expire.
        urls = stored or [_link(s) for s in post.get("slideshowImageLinks") or []]
        return unique([{"type": "photo", "url": u, "thumb": u} for u in urls if u])

    video = _video_url(post, meta, stored)
    if not (video or cover or meta.get("duration")):
        return []
    # A video post stays a video row even when Apify stored no file (the actor
    # only returns a link for the video it downloaded). The cover keeps it
    # visible like a Facebook video poster, and the viewer offers "Open on TikTok".
    return [{"type": "video", "url": video or "", "thumb": cover or ""}]


def parse(post, no):
    author = post.get("authorMeta") or {}
    # TikTok labels a post itself when it is running as an ad (isAd). When the
    # actor does not return the flag at all, stay "—" instead of guessing "No".
    advertised = post.get("isAd")
    has_ad = "—" if advertised is None else ("Yes" if advertised else "No")
    return make_row(
        no, NAME,
        author=author.get("nickName") or author.get("name"),
        time=post.get("createTimeISO"), text=post.get("text"),
        media=media_files(post),
        likes=post.get("diggCount"), comments=post.get("commentCount"),
        shares=post.get("shareCount"), views=post.get("playCount") or post.get("play_count") or post.get("views") or post.get("viewCount"),
        url=post.get("webVideoUrl"),
        has_ad=has_ad,
    )
