"""Taostats /v1 rate-limited HTTP client and pagination."""
import logging
import os
import time
import requests

from vanta_sync.units import retry_after_seconds

log = logging.getLogger("sn8sync")

BASE = "https://api.taostats.io"
MIN_GAP = 13.0          # seconds between Taostats calls (~4.6/min, under the ~5/min limit)
MAX_429_RETRIES = 4


def taostats_get(path, params, *, last_call, stats, raw_save_fn,
                 base_url=BASE, min_gap=MIN_GAP, max_429_retries=MAX_429_RETRIES):
    key = os.environ["TAOSTATS_API_KEY"]
    for attempt in range(max_429_retries + 1):
        wait = min_gap - (time.time() - last_call[0])
        if wait > 0:
            time.sleep(wait)
        last_call[0] = time.time()
        stats["taostats_calls"] += 1
        t = time.time()
        try:
            r = requests.get(base_url + path, params=params,
                             headers={"Authorization": key, "accept": "application/json"}, timeout=60)
        except requests.RequestException as e:
            if attempt < 2:
                log.warning("Taostats %s error: %s, retrying in 30s (attempt %d)", path, e, attempt + 1)
                time.sleep(30)
                continue
            raise RuntimeError(f"Taostats {path}: {e}") from e
        if time.time() - t > 20:
            log.warning("slow Taostats call %s: %.0fs", path, time.time() - t)
        if r.status_code == 429:
            if attempt < max_429_retries:
                backoff = retry_after_seconds(r)
                log.warning("429 from Taostats on %s, backing off %ss (attempt %d)", path, backoff, attempt + 1)
                time.sleep(backoff)
                continue
            break
        if r.status_code >= 500 and attempt < 2:
            log.warning("%s from Taostats on %s, retrying in 30s", r.status_code, path)
            time.sleep(30)
            continue
        if r.status_code != 200:
            raise RuntimeError(f"Taostats {path} -> HTTP {r.status_code}: {r.text[:300]}")
        j = r.json()
        raw_save_fn("taostats", base_url + path, params, j)
        return j
    raise RuntimeError(f"Taostats {path}: still rate limited after {max_429_retries} retries")


def paged(path, params, *, fetch_fn, max_pages=100):
    rows, page = [], 1
    while True:
        j = fetch_fn(path, dict(params, page=page, limit=200))
        rows += j.get("data", [])
        nxt = (j.get("pagination") or {}).get("next_page")
        if not nxt:
            return rows
        if page >= max_pages:
            raise RuntimeError(f"Taostats {path}: pagination truncated at max_pages={max_pages} (next_page={nxt})")
        page = nxt
