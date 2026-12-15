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


def media_files(post):
    meta = post.get("videoMeta") or {}
    cover = meta.get("originalCoverUrl") or meta.get("coverUrl")
    stored = [u for u in post.get("mediaUrls") or [] if isinstance(u, str)]
    files = []
    if post.get("isSlideshow"):
        urls = [_link(s) for s in post.get("slideshowImageLinks") or []] or stored
        files = [{"type": "photo", "url": u, "thumb": u} for u in urls if u]
    else:
        video = (stored[0] if stored else None) or meta.get("downloadAddr")
        if video:
            files.append({"type": "video", "url": video, "thumb": cover})
    return unique(files)


def parse(post, no):
    author = post.get("authorMeta") or {}
    return make_row(
        no, NAME,
        author=author.get("nickName") or author.get("name"),
        time=post.get("createTimeISO"), text=post.get("text"),
        media=media_files(post),
        likes=post.get("diggCount"), comments=post.get("commentCount"),
        shares=post.get("shareCount"), views=post.get("playCount") or post.get("play_count") or post.get("views") or post.get("viewCount"),
        url=post.get("webVideoUrl"),
    )
