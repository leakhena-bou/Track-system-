"""Thin wrapper around the Apify REST API."""
import requests

from config import API, TOKEN


def call(method, path, **kwargs):
    r = requests.request(method, API + path, timeout=60,
                         headers={"Authorization": f"Bearer {TOKEN}"}, **kwargs)
    if not r.ok:
        try:
            msg = r.json()["error"]["message"]  # Apify explains bad actor input here
        except Exception:
            msg = r.text[:200]
        raise requests.RequestException(f"Apify {r.status_code}: {msg}")
    return r


def start_run(actor, body):
    return call("POST", f"/acts/{actor}/runs", json=body).json()["data"]


def run_status(run_id):
    return call("GET", f"/actor-runs/{run_id}").json()["data"]["status"]


def dataset_items(run_id):
    return call("GET", f"/actor-runs/{run_id}/dataset/items", params={"clean": "true"}).json()
