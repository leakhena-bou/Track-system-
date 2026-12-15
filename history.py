"""Persistent ad history: once a post is detected as an ad, it stays 'Yes' forever.

Stored in ad_history.json next to this file. Keyed by post URL.
"""
import json, time
from pathlib import Path

FILE = Path(__file__).parent / "ad_history.json"


def _load():
    if not FILE.exists():
        return {}
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(data):
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def apply_history(rows):
    """Override has_ad to 'Yes' if it was ever 'Yes' in a previous run.

    Mutates rows in place and also returns them.
    """
    history = _load()
    dirty = False
    now = time.time()
    for row in rows:
        url = row.get("url")
        if not url:
            continue
        fresh = row.get("has_ad", "—")
        prev = history.get(url, {}).get("has_ad", "—")

        if prev == "Yes" or fresh == "Yes":
            row["has_ad"] = "Yes"
            if history.get(url, {}).get("has_ad") != "Yes":
                history[url] = {"has_ad": "Yes", "updated_at": now}
                dirty = True
        else:
            row["has_ad"] = fresh
            if history.get(url, {}).get("has_ad") != fresh:
                history[url] = {"has_ad": fresh, "updated_at": now}
                dirty = True

    if dirty:
        _save(history)
    return rows