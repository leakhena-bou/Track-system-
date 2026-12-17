"""Safe access to remote photos/videos: allow-list, headers, and a streaming proxy."""
from concurrent.futures import ThreadPoolExecutor
import glob, hashlib, os, shutil, subprocess, tempfile
from urllib.parse import urlparse

import requests
from flask import Response, abort, request, send_file

from config import MEDIA_HOSTS, ROOT, TOKEN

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
    host = _host(url)
    if host.endswith("fbcdn.net"):
        # The local proxy fetches Facebook CDN media server-side, so it must
        # identify the Facebook page as the media referrer.
        headers["Referer"] = "https://www.facebook.com/"
    elif "tiktok" in host:
        headers["Referer"] = "https://www.tiktok.com/"  # TikTok CDN rejects hotlinking
    elif host == "api.apify.com" and TOKEN:
        # TikTok video files live in Apify's (private) key-value store for the run.
        headers["Authorization"] = f"Bearer {TOKEN}"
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


CACHE = ROOT / ".cache"


def find_ffmpeg():
    """FFMPEG_PATH in .env, else PATH, else the places winget installs it on Windows."""
    custom = os.environ.get("FFMPEG_PATH", "").strip().strip("\"'")
    if custom and os.path.isfile(custom):
        return custom
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        base = os.path.join(local, "Microsoft", "WinGet")
        for pattern in (os.path.join(base, "Links", "ffmpeg.exe"),
                        os.path.join(base, "Packages", "*FFmpeg*", "**", "bin", "ffmpeg.exe")):
            hits = glob.glob(pattern, recursive=True)
            if hits:
                return hits[0]
    return None


def merged(video_url, audio_url):
    """Fetch Facebook's video and separate audio together, then mux them with ffmpeg.

    The result is cached on disk, so only the first play is slow. send_file
    handles Range requests, so seeking works.
    """
    if not (allowed(video_url) and allowed(audio_url)):
        abort(400)
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        abort(501, "ffmpeg was not found, so video and sound cannot be merged")
    CACHE.mkdir(exist_ok=True)
    out = CACHE / (hashlib.sha1((video_url + "|" + audio_url).encode()).hexdigest() + ".mp4")
    if not out.exists():
        with tempfile.TemporaryDirectory() as tmp:
            v, a, o = (os.path.join(tmp, n) for n in ("v.mp4", "a.mp4", "o.mp4"))
            try:
                # Facebook exposes some posts as two DASH URLs. Start both
                # downloads together so their signed CDN links are used in the
                # same playback request and the wait time is not cumulative.
                with ThreadPoolExecutor(max_workers=2) as pool:
                    video_job = pool.submit(fetch, video_url)
                    audio_job = pool.submit(fetch, audio_url)
                    video_data = video_job.result()
                    audio_data = audio_job.result()
                for path, data in ((v, video_data), (a, audio_data)):
                    with open(path, "wb") as f:
                        f.write(data)
            except requests.RequestException:
                abort(502, "Facebook rejected or expired the video/audio media link")
            done = subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", v, "-i", a,
                 "-map", "0:v:0", "-map", "1:a:0",
                 "-c", "copy", "-movflags", "+faststart", o],
                capture_output=True)
            if done.returncode != 0:
                abort(502)
            os.replace(o, out)
    return send_file(out, mimetype="video/mp4", conditional=True)
