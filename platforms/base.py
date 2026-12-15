"""Shared helpers: every platform turns a raw Apify item into the same row shape."""
from urllib.parse import urlparse


def unique(media):
    """Drop duplicate files (same path on the CDN), keep order."""
    seen, out = set(), []
    for m in media:
        key = (m["type"], urlparse(m["url"]).path)
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def make_row(no, platform, *, author, time, text, media, likes, comments, shares, views, url):
    if any(m["type"] == "video" for m in media):
        kind = "Video"
    elif media:
        kind = "Photo"
    else:
        kind = "Text"
    return {
        "no": no, "platform": platform, "author": author, "time": time, "type": kind,
        # Filled in later by adlibrary.annotate() when the Meta Ad Library check runs;
        # "—" means "not checked", not "no ad".
        "has_ad": "—",
        "text": text, "media": media,
        "likes": likes or 0, "comments": comments or 0, "shares": shares or 0, "views": views or 0,
        "url": url,
    }
