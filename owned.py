"""Free ad status for accounts you own (Meta Graph API / TikTok Business API).

Both APIs only see assets the token has access to, so they can never replace the
Meta Ad Library for competitor pages. They are used when the tracked page is one
of your own, and only when we can get a complete answer:

* Meta: the page must be in your token's /me/accounts, and every ad account must
  answer successfully.
* TikTok: the profile handle must be listed in TIKTOK_OWNED_HANDLES, and every
  advertiser must answer successfully.

Anything else returns ok=False and the caller keeps the old behaviour: Facebook
falls back to the paid Meta Ad Library, everything else stays "—".

The API returns the ids of posts/videos that are currently used by an active ad,
so matching is exact (no text heuristics).
"""
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import requests

from config import (ADS_CACHE_SECONDS, META_AD_ACCOUNTS, META_TOKEN, META_VERSION,
                    TIKTOK_ADVERTISERS, TIKTOK_HANDLES, TIKTOK_TOKEN)

PROVIDER = {"facebook": "meta", "tiktok": "tiktok"}
PLATFORM = {"meta": "facebook", "tiktok": "tiktok"}

GRAPH = "https://graph.facebook.com/" + META_VERSION
TIKTOK_API = "https://business-api.tiktok.com/open_api/v1.3"
TIMEOUT = 20
MAX_META_PAGES = 8      # 8 x 100 results, then we treat the answer as incomplete
MAX_TIKTOK_PAGES = 10
ACTIVE_META = '["ACTIVE"]'
TIKTOK_FIELDS = ["ad_id", "ad_name", "operation_status", "secondary_status", "item_id"]

_cache = {}  # (provider, url) -> (expires_at, ids, ok, detail)


def _http_get(url, **kwargs):
    """Isolated so tests can fake the network."""
    return requests.get(url, timeout=TIMEOUT, **kwargs)


def _json(r):
    try:
        data = r.json()
    except ValueError:
        data = {}
    return data


def _meta_get(path, **params):
    if not META_TOKEN:
        raise RuntimeError("META_ACCESS_TOKEN is not set")
    params["access_token"] = META_TOKEN
    r = _http_get(GRAPH + path, params=params)
    data = _json(r)
    if not r.ok or data.get("error"):
        err = data.get("error") or {}
        raise RuntimeError("Meta: " + (err.get("message") or f"HTTP {r.status_code}"))
    return data


def _meta_pages(path, params, max_pages=MAX_META_PAGES):
    """Yield the 'data' lists of a paged Graph response; complete=False if cut off."""
    data = _meta_get(path, **params)
    chunks = [data.get("data") or []]
    next_url = (data.get("paging") or {}).get("next")
    while next_url and len(chunks) < max_pages:
        r = _http_get(next_url)
        payload = _json(r)
        if not r.ok or payload.get("error"):
            err = payload.get("error") or {}
            raise RuntimeError("Meta: " + (err.get("message") or f"HTTP {r.status_code}"))
        chunks.append(payload.get("data") or [])
        next_url = (payload.get("paging") or {}).get("next")
    items = [item for chunk in chunks for item in chunk]
    return items, not next_url


def _slug(url):
    path = [p for p in urlparse(url or "").path.split("/") if p]
    if not path:
        return ""
    if path[0] == "profile.php":
        return (parse_qs(urlparse(url).query).get("id") or [""])[0].lower()
    if path[0] == "pages" and len(path) >= 3:
        return path[-1].lower()  # /pages/Name/123456789
    return path[0].lower()


def _owned_page(pages, url):
    slug = _slug(url)
    for page in pages:
        if not isinstance(page, dict):
            continue
        if slug and slug in (str(page.get("id") or "").lower(),
                             str(page.get("username") or "").lower()):
            return page
        if slug and slug == _slug(page.get("link") or ""):
            return page
    return None


def _story_post_id(value):
    """'1234567890_9876543210' (page_post) -> '9876543210'."""
    if not isinstance(value, str):
        return None
    value = value.strip().rsplit("_", 1)[-1]
    return value if value.isdigit() and len(value) >= 5 else None


def _story_ids(node):
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("effective_object_story_id", "object_story_id"):
                post = _story_post_id(value)
                if post:
                    found.add(post)
            else:
                found |= _story_ids(value)
    elif isinstance(node, list):
        for item in node:
            found |= _story_ids(item)
    return found


def _meta_post_ids(url):
    pages, _ = _meta_pages("/me/accounts", {"fields": "id,name,username,link", "limit": 100})
    page = _owned_page(pages, url)
    if not page:
        return set(), False, "page is not in your Meta account"

    if META_AD_ACCOUNTS:
        accounts, complete = META_AD_ACCOUNTS, True
    else:
        rows, complete = _meta_pages("/me/adaccounts", {"fields": "account_id,name", "limit": 100})
        accounts = [r.get("account_id") or r.get("id") for r in rows if isinstance(r, dict)]
    if not complete:
        return set(), False, "too many ad accounts to check (set META_AD_ACCOUNT_IDS)"
    accounts = [str(a).replace("act_", "") for a in accounts if a]
    if not accounts:
        return set(), False, "no Meta ad accounts available"

    ids = set()
    for account in accounts:
        ads, complete = _meta_pages(f"/act_{account}/ads", {
            "fields": "id,name,effective_status,effective_object_story_id",
            "effective_status": ACTIVE_META,
            "limit": 100,
        })
        if not complete:
            return set(), False, "too many active ads to check"
        for ad in ads:
            ids |= _story_ids(ad)
    return ids, True, f"{len(ids)} ad post(s) from {len(accounts)} account(s)"


def _tiktok_handle(url):
    m = re.search(r"/@([^/?#]+)", urlparse(url or "").path)
    return m.group(1).lower() if m else ""


def _tiktok_get(path, params):
    if not TIKTOK_TOKEN:
        raise RuntimeError("TIKTOK_ACCESS_TOKEN is not set")
    r = _http_get(TIKTOK_API + path, params=params, headers={"Access-Token": TIKTOK_TOKEN})
    data = _json(r)
    code = data.get("code")
    if not r.ok or (code is not None and str(code) != "0"):
        raise RuntimeError("TikTok: " + (data.get("message") or f"HTTP {r.status_code}"))
    return data


def _tiktok_ads_page(advertiser, page):
    params = {"advertiser_id": advertiser, "page": page, "page_size": 100}
    try:
        return _tiktok_get("/ad/get/", {**params, "fields": json.dumps(TIKTOK_FIELDS)})
    except RuntimeError as exc:
        if "field" not in str(exc).lower():
            raise
        return _tiktok_get("/ad/get/", params)  # older accounts may reject the field list


def _digits(value):
    if isinstance(value, bool):
        return set()
    if isinstance(value, (int, float)):
        return {str(int(value))}
    if isinstance(value, str):
        return set(re.findall(r"\d{5,}", value))
    if isinstance(value, list):
        out = set()
        for item in value:
            out |= _digits(item)
        return out
    if isinstance(value, dict):
        return _digits(value.get("item_id") or value.get("id"))
    return set()


def _item_ids(node):
    found = set()
    if isinstance(node, dict):
        for key, value in node.items():
            k = key.lower()
            if k in ("item_id", "tiktok_item_id", "item_ids", "tiktok_item_ids"):
                found |= _digits(value)
            else:
                found |= _item_ids(value)
    elif isinstance(node, list):
        for item in node:
            found |= _item_ids(item)
    return found


def _tiktok_active(ad):
    status = str(ad.get("operation_status") or "").upper()
    if status and status not in ("ENABLE", "ENABLED"):
        return False
    secondary = str(ad.get("secondary_status") or "").upper()
    return not secondary or secondary.startswith("AD_STATUS_DELIVERY_OK")


def _tiktok_post_ids(url):
    handle = _tiktok_handle(url)
    owned = {h.lower().lstrip("@") for h in TIKTOK_HANDLES}
    if not handle or handle not in owned:
        return set(), False, "profile is not listed in TIKTOK_OWNED_HANDLES"

    ids = set()
    for advertiser in TIKTOK_ADVERTISERS:
        page = 1
        while page <= MAX_TIKTOK_PAGES:
            data = _tiktok_ads_page(advertiser, page)
            block = data.get("data") or {}
            for ad in block.get("list") or []:
                if _tiktok_active(ad):
                    ids |= _item_ids(ad)
            info = block.get("page_info") or {}
            try:
                total = int(info.get("total_page") or 1)
            except (TypeError, ValueError):
                total = 1
            if page >= total:
                break
            page += 1
        else:
            return set(), False, "too many TikTok ads to check"
    return ids, True, f"{len(ids)} Spark Ad video(s)"


def post_ids(provider, url):
    """(ids, ok, detail) for the posts/videos currently used by an active ad."""
    provider = (provider or "").lower()
    key = (provider, (url or "").strip().lower())
    now = time.time()
    hit = _cache.get(key)
    if hit and hit[0] > now:
        return hit[1], hit[2], hit[3]

    try:
        if provider == "meta":
            ids, ok, detail = _meta_post_ids(url)
        elif provider == "tiktok":
            ids, ok, detail = _tiktok_post_ids(url)
        else:
            ids, ok, detail = set(), False, "unknown provider"
    except Exception as exc:  # any API/permission/network problem -> fall back
        ids, ok, detail = set(), False, str(exc)
    _cache[key] = (now + ADS_CACHE_SECONDS, ids, ok, detail)
    return ids, ok, detail


def prefetch(platform, url):
    """Provider to use for this run, or None to keep the old behaviour."""
    from config import ADS_MODE

    provider = PROVIDER.get(platform)
    if not provider or ADS_MODE == "library":
        return None, "free ads check disabled"
    if provider == "meta" and not META_TOKEN:
        return None, "META_ACCESS_TOKEN is not set"
    if provider == "tiktok" and not (TIKTOK_TOKEN and TIKTOK_ADVERTISERS and TIKTOK_HANDLES):
        return None, "TikTok token, advertiser ids or owned handles are not set"

    _, ok, detail = post_ids(provider, url)
    return (provider if ok else None), detail
