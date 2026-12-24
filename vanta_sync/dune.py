"""Dune upload API client, change-detection state, shadow NDJSON writer, and full-replace uploader."""
import hashlib
import json
import logging
import os
import time
import requests

from vanta_sync.storage import write_json_atomic
from vanta_sync.units import retry_after_seconds

log = logging.getLogger("sn8sync")

DUNE = "https://api.dune.com/api/v1"
DUNE_GAP = 3.0          # seconds between Dune upload calls (free plan 429s on bursts)
MAX_429_RETRIES = 4


def dune_request(method, path, *, last_dune, base_url=DUNE, gap=DUNE_GAP, max_429_retries=MAX_429_RETRIES, **kw):
    h = dict(kw.pop("headers", None) or {})
    h["X-DUNE-API-KEY"] = os.environ["DUNE_API_KEY"]
    for attempt in range(max_429_retries + 1):
        wait = gap - (time.time() - last_dune[0])
        if wait > 0:
            time.sleep(wait)
        last_dune[0] = time.time()
        try:
            r = requests.request(method, base_url + path, headers=h, timeout=120, **kw)
        except requests.RequestException as e:
            if attempt < 2:
                log.warning("Dune %s %s error: %s, retrying in 30s (attempt %d)", method, path, e, attempt + 1)
                time.sleep(30)
                continue
            raise RuntimeError(f"Dune {method} {path}: {e}") from e
        if r.status_code == 429 and attempt < max_429_retries:
            backoff = retry_after_seconds(r)
            log.warning("429 from Dune on %s %s, backing off %ss (attempt %d)", method, path, backoff, attempt + 1)
            time.sleep(backoff)
            continue
        if r.status_code >= 500 and attempt < 2:
            log.warning("%s from Dune on %s %s, retrying in 30s (attempt %d)", r.status_code, method, path, attempt + 1)
            time.sleep(30)
            continue
        if r.status_code >= 300:
            raise RuntimeError(f"Dune {method} {path} -> HTTP {r.status_code}: {r.text[:400]}")
        return r.json() if r.text else {}


def load_state(state, path):
    if state["tables"] is None:
        try:
            with open(path) as f:
                state["tables"] = json.load(f)
        except (OSError, ValueError):
            state["tables"] = {}  # missing / unreadable: every table gets the full create -> clear -> insert
    return state["tables"]


def save_state(state, path):
    write_json_atomic(path, state["tables"], indent=1, sort_keys=True)


def write_shadow(shadow_out, name, body):
    """This run's rows for `name`, exactly as sent to Dune, for the dbt shadow comparison. Never raises."""
    try:
        os.makedirs(shadow_out, exist_ok=True)
        with open(os.path.join(shadow_out, name + ".ndjson"), "wb") as f:
            f.write(body)
    except OSError as e:
        log.warning("shadow copy of %s not saved: %s", name, e)


def replace_table(name, description, schema, rows, *, ns, private, state, dune_fn,
                  load_state_fn, save_state_fn, write_shadow_fn, force=False, shadow=True):
    """create (only if not known to exist) -> clear -> insert. Skipped (0 calls) if the rows and schema are
    byte-identical to the last successful upload of this table. force=True (or --full) always uploads."""
    full = f"dune.{ns}.{name}"
    body = "\n".join(json.dumps(r) for r in rows).encode()
    if shadow:
        write_shadow_fn(name, body)
    if state["dry"]:
        log.info("dune %s: --no-dune, %d rows not uploaded", name, len(rows))
        return full
    known = load_state_fn()
    digest = hashlib.sha256(json.dumps([ns, description, schema], sort_keys=True).encode() + b"\0" + body).hexdigest()
    if known.get(name) == digest and not (force or state["force"]):
        log.info("dune %s: unchanged since the last upload (%d rows), skipped", name, len(rows))
        return full

    def create():
        res = dune_fn("POST", "/uploads", json={"namespace": ns, "table_name": name, "description": description,
                                                "is_private": private, "schema": schema})
        log.info("dune table %s: %s", res.get("full_name"), "exists" if res.get("already_existed") else "created")

    if name not in known:
        create()
    try:
        dune_fn("POST", f"/uploads/{ns}/{name}/clear")
    except RuntimeError as e:
        if "HTTP 404" not in str(e):
            raise
        log.warning("dune %s: not found on clear, creating it", name)  # deleted on Dune since the last upload
        create()
        dune_fn("POST", f"/uploads/{ns}/{name}/clear")
    known.pop(name, None)  # cleared: until the insert succeeds, never skip this table
    save_state_fn()
    ins = dune_fn("POST", f"/uploads/{ns}/{name}/insert", data=body, headers={"Content-Type": "application/x-ndjson"})
    if ins.get("rows_written") is not None and int(ins["rows_written"]) != len(rows):
        raise RuntimeError(f"{name}: wrote {ins.get('rows_written')} rows, expected {len(rows)}")
    log.info("dune insert %s: %s", name, ins)
    known[name] = digest
    save_state_fn()
    return full
