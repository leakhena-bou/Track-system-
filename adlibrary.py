"""Does a Facebook post have an ad? Cross-check it against the Meta Ad Library.

The posts scraper never says whether a post is promoted, so we start a second
Apify run (facebook-ads-scraper) for the same page in parallel and try to match
every post to an ad by:

  * the same (or almost the same) ad body text,
  * a link to the same Facebook post (boosted-post ads),
  * the same photo/video file on the CDN.

Only *active* ads are fetched, so "Yes" means "this post is being used by an ad
that is running right now". Matching is a heuristic: an image-only post whose
creative was re-uploaded to the ad can stay unmatched, and dark ads that never
used the post itself are ignored.
"""
import difflib
import re
from datetime import datetime
from urllib.parse import urlparse

ACTOR = "apify~facebook-ads-scraper"
AD_LIMIT = 100      # max ads per page: more coverage, but higher Apify cost
MIN_TEXT = 40       # shorter texts are too ambiguous for "contains" matching
MIN_EXACT = 8
FUZZY_RATIO = 0.92
DATE_SLACK = 3 * 86400  # an ad can start a few days after the post (timezone / re-launch)

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_URL = re.compile(r"https?://\S+")
_FB_POST_ID = re.compile(
    r"(?:story_fbid=|fbid=|/posts/|/permalink/|/videos/|/reels?/|[?&]v=)([A-Za-z0-9]+)")
_MEDIA_KEYS = {
    "videoHdUrl", "videoSdUrl", "watermarkedVideoHdUrl", "watermarkedVideoSdUrl",
    "originalImageUrl", "resizedImageUrl", "imageUrl", "videoPreviewImageUrl",
}
_TEXT_KEYS = {"body", "text", "extraTexts"}


def build_input(url, newer=None):
    """Apify input for the page's currently running ads."""
    body = {
        "startUrls": [{"url": url}],
        "resultsLimit": AD_LIMIT,
        "activeStatus": "active",
    }
    if newer:
        body["onlyAdsNewerThan"] = newer
    return body


def annotate(rows, items):
    """Set row["has_ad"] to "Yes"/"No" for every post. items = raw Apify ads."""
    index = Index(items)
    for row in rows:
        row["has_ad"] = "Yes" if index.matches(row) else "No"


def annotate_post_ids(rows, ids):
    """Exact check for owned accounts: ids of posts currently used by an active ad."""
    wanted = {str(i) for i in ids}
    for row in rows:
        post_id = _post_id(row.get("url"))
        row["has_ad"] = "Yes" if post_id and post_id in wanted else "No"


def _ts(value):
    """Parse ISO strings / epoch seconds into a Unix timestamp (None if unknown)."""
    if isinstance(value, (int, float)) and value:
        return float(value)
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return float(text)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _normalize(text):
    """Lowercase, drop links/emoji/punctuation and collapse spaces."""
    text = _URL.sub(" ", (text or "").lower())
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)


def _texts(node):
    """Ad copy lives under body/text/extraTexts, at any depth (cards included)."""
    if isinstance(node, list):
        for item in node:
            yield from _texts(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key in _TEXT_KEYS:
                yield from _strings(value)
            else:
                yield from _texts(value)


def _media_paths(node, out):
    if isinstance(node, list):
        for item in node:
            _media_paths(item, out)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key in _MEDIA_KEYS and isinstance(value, str) and value.startswith("http"):
                path = urlparse(value).path
                if len(path) > 10:
                    out.add(path)
            elif key in ("cards", "images", "videos"):
                _media_paths(value, out)


def _post_id(url):
    """Extract a Facebook post id (only from Facebook URLs)."""
    host = (urlparse(url or "").hostname or "").lower()
    if host not in ("facebook.com", "fb.com", "fb.watch") and not host.endswith(
            (".facebook.com", ".fb.com", ".fb.watch")):
        return None
    m = _FB_POST_ID.search(url or "")
    return m.group(1) if m else None


def _similar(post_text, ad_text):
    """Equal-ish ad copy? Ads often append a CTA or truncate with 'See more'."""
    if post_text == ad_text and len(post_text) >= MIN_EXACT:
        return True
    short, long = (post_text, ad_text) if len(post_text) <= len(ad_text) else (ad_text, post_text)
    if len(short) >= MIN_TEXT and short in long:
        return True
    if len(post_text) < 60 or len(ad_text) < 60:
        return False
    a, b = post_text[:600], ad_text[:600]
    matcher = difflib.SequenceMatcher(None, a, b)
    return matcher.quick_ratio() >= FUZZY_RATIO and matcher.ratio() >= FUZZY_RATIO


class Index:
    """Pre-digest the ads dataset once, then test every post against it."""

    def __init__(self, items):
        self.ads = []
        for item in items:
            if not isinstance(item, dict) or item.get("error"):
                continue
            snap = item.get("snapshot")
            if not isinstance(snap, dict):
                snap = {}
            texts = {_normalize(t) for t in _texts(snap)}
            media = set()
            _media_paths(snap, media)
            links = {snap.get("linkUrl")}
            for key, value in snap.items():
                if key == "cards" and isinstance(value, list):
                    links.update(c.get("linkUrl") for c in value if isinstance(c, dict))
            self.ads.append({
                "texts": {t for t in texts if len(t) >= MIN_EXACT},
                "media": media,
                "ids": {_post_id(u) for u in links if u} - {None},
                "start": _ts(item.get("startDateFormatted") or item.get("startDate")),
            })

    def matches(self, row):
        post_ids = {_post_id(row.get("url"))} - {None}
        post_media = {urlparse(m["url"]).path for m in row.get("media") or []
                      if isinstance(m, dict) and m.get("url")}
        post_text = _normalize(row.get("text"))
        post_time = _ts(row.get("time"))
        for ad in self.ads:
            # Exact link / same file: the strongest signals, date doesn't matter.
            if post_ids & ad["ids"] or post_media & ad["media"]:
                return True
            if not post_text:
                continue
            for ad_text in ad["texts"]:
                if not _similar(post_text, ad_text):
                    continue
                # An ad that existed before the post cannot be this post (text-only match).
                if post_time and ad["start"] and ad["start"] < post_time - DATE_SLACK:
                    continue
                return True
        return False
