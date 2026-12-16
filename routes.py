"""HTTP API. Every run URL carries the platform: /api/runs/<platform>/<run_id>/..."""
import re

import requests
from flask import Blueprint, jsonify, request, send_file

import adlibrary
import apify_client as apify
import config
import exports, media, owned, platforms
import yt_dlp

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.errorhandler(requests.RequestException)
def upstream_error(e):
    return jsonify(error=str(e)), 502


@bp.errorhandler(ValueError)
def bad_request(e):
    return jsonify(error=str(e)), 400


@bp.get("/config")
def config_json():
    """Limits the page needs so the UI always matches .env (no restart/rebuild)."""
    return jsonify(max_posts=config.MAX_POSTS)


def get_rows(platform, run_id, ads_run_id=None, ads_provider=None, page=None):
    p = platforms.get(platform)
    items = [x for x in apify.dataset_items(run_id) if isinstance(x, dict) and not x.get("error")]
    rows = [p.parse(post, n) for n, post in enumerate(items, 1)]

    # Optional ad cross-check: either a finished Meta Ad Library run, or the free
    # owned-account API. Anything unsuccessful leaves has_ad as "—" ("not checked")
    # instead of a misleading "No".
    if ads_run_id and platform == "facebook":
        try:
            if apify.run_status(ads_run_id) == "SUCCEEDED":
                ads = [x for x in apify.dataset_items(ads_run_id)
                       if isinstance(x, dict) and not x.get("error")]
                adlibrary.annotate(rows, ads)
        except requests.RequestException:
            pass
    elif ads_provider and page and owned.PLATFORM.get(ads_provider) == platform:
        ids, ok, _ = owned.post_ids(ads_provider, page)
        if ok:
            adlibrary.annotate_post_ids(rows, ids)

    return rows


_AT_CAPACITY = re.compile(r"\b402\b|memory limit", re.I)


def _friendly_upstream(e):
    """Turn Apify's account-wide 402 into something actionable."""
    if _AT_CAPACITY.search(str(e)):
        return ("Apify is out of Actor memory (account-wide limit). Another run of this app, "
                "or something else in your Apify account, is still using it — wait for those "
                "runs to finish (console.apify.com → Runs) and try again.")
    return str(e)


@bp.post("/runs")
def start_run():
    data = request.get_json(silent=True) or {}
    p = platforms.get(data.get("platform") or "facebook")
    url = str(data.get("url", "")).strip()
    if len(url.split()) > 1:
        raise ValueError("Track one link at a time")
    url = p.validate(url)
    try:
        limit = int(data.get("limit", 5))
    except (TypeError, ValueError):
        raise ValueError("Posts must be a whole number")
    if not 1 <= limit <= config.MAX_POSTS:
        raise ValueError(f"Posts must be between 1 and {config.MAX_POSTS}")
    try:
        run = apify.start_run(p.ACTOR, p.build_input(url, limit, data.get("newer")))
    except requests.RequestException as e:
        raise ValueError(_friendly_upstream(e)) from None
    # Free owned-account check first (no Apify cost). If it cannot give a complete
    # answer, Facebook falls back to the paid Meta Ad Library run; TikTok has no
    # paid fallback, so has_ad simply stays "—".
    ads = None
    if data.get("check_ads"):
        provider, _ = owned.prefetch(p.NAME, url)
        if provider:
            ads = {"provider": provider, "page": url, "status": "SUCCEEDED"}
        elif p.NAME == "facebook" and config.ADS_MODE != "owned":
            try:
                ads_run = apify.start_run(adlibrary.ACTOR, adlibrary.build_input(url, data.get("newer")))
                ads = {"id": ads_run["id"], "status": ads_run["status"]}
            except requests.RequestException as e:
                # The posts run is already going; keep it and leave has_ad as "—".
                ads = {"error": _friendly_upstream(e)}
    return jsonify(id=run["id"], status=run["status"], ads=ads)


@bp.get("/runs/<platform>/<run_id>")
def run_status(platform, run_id):
    platforms.get(platform)
    return jsonify(status=apify.run_status(run_id))


@bp.get("/runs/<platform>/<run_id>/rows")
def rows_json(platform, run_id):
    return jsonify(get_rows(platform, run_id, request.args.get("ads"),
                            request.args.get("ads_provider"), request.args.get("page")))


@bp.get("/runs/<platform>/<run_id>/raw")
def raw_json(platform, run_id):
    """Debug: the untouched Apify items. ?no=11 shows post #11, ?n=3 shows the first 3."""
    platforms.get(platform)
    items = [x for x in apify.dataset_items(run_id) if isinstance(x, dict) and not x.get("error")]
    no = request.args.get("no", type=int)
    if no:
        return jsonify(items[no - 1:no])
    return jsonify(items[:max(1, min(request.args.get("n", 3, type=int), 20))])


@bp.get("/runs/<platform>/<run_id>/audio-scan")
def audio_scan(platform, run_id):
    """Debug: does Apify give us a separate audio stream for post ?no=N?"""
    p = platforms.get(platform)
    items = [x for x in apify.dataset_items(run_id) if isinstance(x, dict) and not x.get("error")]
    no = request.args.get("no", 1, type=int)
    if not (1 <= no <= len(items)) or not hasattr(p, "audio_hints"):
        raise ValueError("Post number out of range, or this platform has no audio scan")
    row = p.parse(items[no - 1], no)
    return jsonify(post=no, videos=[{"video": f["url"][:120], "audio_found": f.get("audio", "")[:120] or None}
                                    for f in row["media"] if f["type"] == "video"],
                   audio_related_fields=p.audio_hints(items[no - 1]))


@bp.get("/runs/<platform>/<run_id>/download.<fmt>")
def download(platform, run_id, fmt):
    export = exports.EXPORTERS.get(fmt)
    if not export:
        return jsonify(error="Unknown format"), 404
    return export(get_rows(platform, run_id, request.args.get("ads"),
                           request.args.get("ads_provider"), request.args.get("page")))


@bp.get("/media")
def media_proxy():
    """?u=<file>  or  ?u=<video-only>&a=<audio-only> (merged with ffmpeg)."""
    if request.args.get("a"):
        return media.merged(request.args.get("u", ""), request.args["a"])
    return media.proxy(request.args.get("u", ""))


@bp.post("/download-video")
def download_video():
    """Download a video with sound using yt-dlp + ffmpeg merge.

    Expects JSON body: {"url": "https://..."}
    Returns the merged video file as a download, or an error if yt-dlp fails.
    """
    import os, tempfile, subprocess, shutil

    data = request.get_json(silent=True) or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify(error="No URL provided"), 400

    # Check if ffmpeg is available for audio+video merge
    ffmpeg_path = shutil.which("ffmpeg")

    tmpdir = tempfile.mkdtemp()
    outtmpl = os.path.join(tmpdir, "%(title)s.%(ext)s")

    ydl_opts = {
        "format": "bestvideo+bestaudio/best",
        "outtmpl": outtmpl,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if ffmpeg_path:
        ydl_opts["ffmpeg_location"] = ffmpeg_path

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            # yt-dlp may change extension after merge; find the actual file
            if not os.path.exists(filename):
                for f in os.listdir(tmpdir):
                    if f.endswith(".mp4") or f.endswith(".mkv") or f.endswith(".webm"):
                        filename = os.path.join(tmpdir, f)
                        break

        if not os.path.exists(filename):
            return jsonify(error="Download completed but file not found"), 500

        title = (info.get("title") or "video").replace(" ", "_")[:50]
        download_name = f"{title}.mp4"

        return send_file(
            filename,
            as_attachment=True,
            download_name=download_name,
            mimetype="video/mp4",
        )
    except Exception as e:
        return jsonify(error=f"yt-dlp failed: {str(e)}"), 500
    finally:
        # Clean up temp files after sending (Flask handles file cleanup via send_file)
        pass
