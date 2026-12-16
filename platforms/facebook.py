"""Facebook page posts via the Apify facebook-posts-scraper actor."""
import xml.etree.ElementTree as ET
import html, re
from urllib.parse import urlparse

from .base import make_row, unique

NAME = "facebook"
ACTOR = "apify~facebook-posts-scraper"

# keys that only hold image/video details; never descend into them
_LEAF_KEYS = {"photo_image", "image", "thumbnail", "viewer_image", "videoDeliveryLegacyFields"}
# where Facebook may hide the extra photos of a multi-photo post
_MEDIA_KEYS = ("media", "attachments", "all_subattachments", "subattachments")


def validate(url):
    host = urlparse(url).hostname or ""
    if host != "facebook.com" and not host.endswith(".facebook.com"):
        raise ValueError("Enter a public Facebook page URL")
    return url


def build_input(url, limit, newer):
    body = {"startUrls": [{"url": url}], "resultsLimit": limit}
    if newer:
        body["onlyPostsNewerThan"] = newer  # costs extra per post
    return body


def _uri(value):
    return value.get("uri") if isinstance(value, dict) else value if isinstance(value, str) else None


def _is_media(node):
    return ("videoDeliveryLegacyFields" in node or "photo_image" in node
            or (isinstance(node.get("image"), dict) and "uri" in node["image"]))


def _walk(node):
    """Yield every media-looking dict, however deeply Facebook nested it."""
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        if _is_media(node):
            yield node
        for key, value in node.items():
            if key not in _LEAF_KEYS:
                yield from _walk(value)


_DASH = "{urn:mpeg:dash:schema:mpd:2011}"


def dash_audio(video):
    """Best audio URL from a Facebook DASH manifest, or None.

    Facebook delivers some videos as DASH with video and audio in separate
    AdaptationSets. The progressive MP4 we use for <video> can then be silent;
    this URL is the missing track.
    """
    xml = video.get("dash_manifest_xml_string")
    if not xml:
        return None
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None

    best = None
    for aset in root.iter(_DASH + "AdaptationSet"):
        kind = aset.get("contentType") or aset.get("mimeType") or ""
        if not kind.lower().startswith("audio"):
            continue
        for rep in aset.findall(_DASH + "Representation"):
            base = rep.find(_DASH + "BaseURL")
            url = (base.text or "").strip() if base is not None else ""
            if not url.startswith("http"):
                continue
            try:
                bandwidth = int(rep.get("bandwidth") or 0)
            except ValueError:
                bandwidth = 0
            if best is None or bandwidth > best[0]:
                best = (bandwidth, url)
    return best[1] if best else None
# ---------- separate audio (Facebook often ships sound as its own DASH stream) ----------
_SET = re.compile(r"<AdaptationSet\b[^>]*>.*?</AdaptationSet>", re.S)
_BASE = re.compile(r"<BaseURL[^>]*>\s*(.*?)\s*</BaseURL>", re.S)


def _is_audio(d):
    mime = str(d.get("mime_type") or d.get("mimeType") or d.get("mimetype") or d.get("contentType") or "")
    return mime.startswith("audio")


def find_audio(node):
    """Return the URL of a separate audio stream inside this node, or None."""
    if isinstance(node, str):
        if "<AdaptationSet" in node:  # a DASH manifest embedded as text
            for block in _SET.findall(node):
                if re.search(r'(mimeType|contentType)="audio', block):
                    m = _BASE.search(block)
                    if m:
                        return html.unescape(m.group(1))
        return None
    if isinstance(node, list):
        for item in node:
            found = find_audio(item)
            if found:
                return found
    elif isinstance(node, dict):
        if _is_audio(node):
            for key in ("base_url", "BaseURL", "baseUrl", "url", "uri"):
                if isinstance(node.get(key), str) and node[key].startswith("http"):
                    return node[key]
        for value in node.values():
            found = find_audio(value)
            if found:
                return found
    return None


def audio_hints(post, limit=40):
    """Diagnostic: everything in the raw post that looks audio/DASH related."""
    out = []

    def walk(node, path):
        if len(out) >= limit:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")
        elif isinstance(node, str):
            low = path.lower()
            if "audio" in low or "dash" in low or "<AdaptationSet" in node or node.startswith("audio/"):
                out.append({"path": path, "value": node[:200] + ("…" if len(node) > 200 else "")})

    walk(post, "")
    return out


def media_files(post):
    files = []
    for key in _MEDIA_KEYS:
        for m in _walk(post.get(key)):
            video = m.get("videoDeliveryLegacyFields") or {}
            video_url = (video.get("browser_native_hd_url") or video.get("browser_native_sd_url")
                         or m.get("playable_url_quality_hd") or m.get("playable_url"))
            photo_url = (_uri(m.get("photo_image")) or _uri(m.get("image")) or _uri(m.get("viewer_image")))
            thumb = _uri(m.get("thumbnail")) or photo_url
            if video_url:
                f = {"type": "video", "url": video_url, "thumb": thumb}
                # Reels often keep the sound in a separate DASH track; the browser
                # can't hear it unless we hand it over explicitly.
                audio = dash_audio(video)
                if audio:
                    f["audio"] = audio
                files.append(f)
            elif photo_url or thumb:
                files.append({"type": "photo", "url": photo_url or thumb, "thumb": thumb})
    # a post-level audio stream belongs to its only video
    videos = [f for f in files if f["type"] == "video"]
    if len(videos) == 1 and "audio" not in videos[0]:
        audio = find_audio(post)
        if audio:
            videos[0]["audio"] = audio
    return unique(files)


def _shared_source(post):
    """Follow sharedPost links (a page sharing another page's post) to the original."""
    depth = 0
    while depth < 5 and isinstance(post.get("sharedPost"), dict):
        post = post["sharedPost"]
        depth += 1
    return post


def parse(post, no):
    source = _shared_source(post)
    if source is not post:
        # The page shared someone else's post. The top level only has the share
        # itself (often no text/media), so take the original text and media and
        # say who wrote it instead of showing an empty "Text" row.
        own = (post.get("text") or "").strip()
        body = (source.get("text") or "").strip()
        name = ((source.get("pageName") or {}).get("name") or "").strip()
        label = f"Shared from {name}" if name else "Shared post"
        text = "\n\n".join(part for part in (own, f"{label}:\n{body}" if body else label) if part)
        media = unique(media_files(post) + media_files(source))
    else:
        text = post.get("text")
        media = media_files(post)

    return make_row(
        no, NAME,
        author=post.get("pageName"), time=post.get("time"), text=text,
        media=media,
        likes=post.get("likes"), comments=post.get("comments"), shares=post.get("shares"),
        # photo/text posts use viewsCount, videos sometimes only videoPostViewCount
        views=post.get("viewsCount") or post.get("videoPostViewCount") or post.get("views") or post.get("view_count"),
        url=post.get("url"),
    )
