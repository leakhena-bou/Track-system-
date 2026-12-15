"""HTTP API. Every run URL carries the platform: /api/runs/<platform>/<run_id>/..."""
import requests
from flask import Blueprint, jsonify, request

import apify_client as apify
import exports, media, platforms

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.errorhandler(requests.RequestException)
def upstream_error(e):
    return jsonify(error=str(e)), 502


@bp.errorhandler(ValueError)
def bad_request(e):
    return jsonify(error=str(e)), 400


def get_rows(platform, run_id):
    p = platforms.get(platform)
    items = [x for x in apify.dataset_items(run_id) if isinstance(x, dict) and not x.get("error")]
    return [p.parse(post, n) for n, post in enumerate(items, 1)]


@bp.post("/runs")
def start_run():
    data = request.get_json(silent=True) or {}
    p = platforms.get(data.get("platform") or "facebook")
    url = p.validate(str(data.get("url", "")).strip())
    try:
        limit = max(1, min(int(data.get("limit", 5)), 100))
    except (TypeError, ValueError):
        raise ValueError("Posts must be a number")
    run = apify.start_run(p.ACTOR, p.build_input(url, limit, data.get("newer")))
    return jsonify(id=run["id"], status=run["status"])


@bp.get("/runs/<platform>/<run_id>")
def run_status(platform, run_id):
    platforms.get(platform)
    return jsonify(status=apify.run_status(run_id))


@bp.get("/runs/<platform>/<run_id>/rows")
def rows_json(platform, run_id):
    return jsonify(get_rows(platform, run_id))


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
    return export(get_rows(platform, run_id))


@bp.get("/media")
def media_proxy():
    """?u=<file>  or  ?u=<video-only>&a=<audio-only> (merged with ffmpeg)."""
    if request.args.get("a"):
        return media.merged(request.args.get("u", ""), request.args["a"])
    return media.proxy(request.args.get("u", ""))
