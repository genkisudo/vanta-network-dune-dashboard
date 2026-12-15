"""Taostats /v1 rate-limited HTTP client, pagination, unit conversions, and raw response landing."""
from decimal import Decimal
import gzip
import json
import logging
import os
import re
import time
import requests

log = logging.getLogger("sn8sync")

BASE = "https://api.taostats.io"
MIN_GAP = 13.0          # seconds between Taostats calls (~4.6/min, under the ~5/min limit)
MAX_429_RETRIES = 4


def rao(x):
    return None if x in (None, "") else float(Decimal(str(x)) / Decimal(10**9))


def num(x):
    return None if x in (None, "") else float(x)


def ts(x):  # '2026-11-02T16:04:00.000Z' -> '2026-11-02T16:04:00Z'
    if not x:
        return None
    return x.split(".")[0].rstrip("Z") + "Z"


def raw_save(source, url, params, body, *, raw_state, raw_lock, raw_skip):
    """Save one untouched API response as raw_out/<run>/<NNN>_<source>_<path>.json.gz (envelope + body).
    A text body (payouts.csv) is written byte-for-byte to its own <NNN>_<source>_<path>.<ext>.gz, so DuckDB can
    read_csv it directly, and the envelope names it in `body_file`.
    Never raises: losing a raw copy must not fail the sync. Keys are in headers, never in url/params."""
    if not raw_state["dir"] or any(url.endswith(x) or x + "?" in url for x in raw_skip):
        return
    try:
        with raw_lock:  # unique, increasing NNN across both fetch threads
            raw_state["n"] += 1
            n = raw_state["n"]
        slug = re.sub(r"[^A-Za-z0-9]+", "_", url.split("://")[-1].split("/", 1)[-1]).strip("_")[:80]
        os.makedirs(raw_state["dir"], exist_ok=True)
        stem = f"{n:03d}_{source}_{slug}"
        env = {"source": source, "url": url, "params": params or {},
               "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "run": raw_state.get("run"), "body": body}
        if isinstance(body, str):
            ext = url.rsplit(".", 1)[-1].lower() if "." in url.rsplit("/", 1)[-1] else "txt"
            env["body"], env["body_file"] = None, f"{stem}.{ext}.gz"
            with gzip.open(os.path.join(raw_state["dir"], env["body_file"]), "wt", encoding="utf-8", newline="") as f:
                f.write(body)
        with gzip.open(os.path.join(raw_state["dir"], stem + ".json.gz"), "wt", encoding="utf-8") as f:
            json.dump(env, f, default=str)
    except Exception as e:
        log.warning("raw copy of %s not saved: %s", url, e)


def raw_run_name():
    """<YYYYMMDDTHHMMSSZ>_<tag>: sortable by start time, unique per CI attempt. The tag is sanitised (path-safe)."""
    tag = re.sub(r"[^A-Za-z0-9-]+", "-", os.environ.get("RAW_RUN_ID") or "local").strip("-") or "local"
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "_" + tag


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
                log.warning("429 from Taostats on %s, backing off 60s (attempt %d)", path, attempt + 1)
                time.sleep(60)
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
        if not nxt or page >= max_pages:
            return rows
        page = nxt
