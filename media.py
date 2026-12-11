"""Safe access to remote photos/videos: allow-list, headers, and a streaming proxy."""
from urllib.parse import urlparse

import requests
from flask import Response, abort, request

from config import MEDIA_HOSTS

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _host(url):
    return (urlparse(url or "").hostname or "").lower()


def allowed(url):
    parts = urlparse(url or "")
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and any(
        host == s.lstrip(".") or host.endswith(s) for s in MEDIA_HOSTS)


def headers_for(url):
    headers = {"User-Agent": UA, "Accept-Encoding": "identity"}
    if "tiktok" in _host(url):
        headers["Referer"] = "https://www.tiktok.com/"  # TikTok CDN rejects hotlinking
    return headers


def fetch(url, timeout=120):
    """Download a whole file (used by the HTML/ZIP exports)."""
    r = requests.get(url, headers=headers_for(url), timeout=timeout)
    r.raise_for_status()
    return r.content


def proxy(url):
    """Stream a file to the browser, passing Range requests through so video can seek.

    Playing through our server means no hotlink/referrer blocking, and the
    <video> element gets proper partial-content (206) responses.
    """
    if not allowed(url):
        abort(400)
    headers = headers_for(url)
    if request.headers.get("Range"):
        headers["Range"] = request.headers["Range"]
    up = requests.get(url, headers=headers, stream=True, timeout=30)
    if up.status_code >= 400 or not allowed(up.url):
        up.close()
        abort(up.status_code if up.status_code >= 400 else 400)

    def chunks():
        try:
            yield from up.iter_content(65536)
        finally:
            up.close()

    keep = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")
    out = {k: up.headers[k] for k in keep if k in up.headers}
    out.setdefault("Accept-Ranges", "bytes")
    out["Cache-Control"] = "private, max-age=3600"
    return Response(chunks(), status=up.status_code, headers=out)
