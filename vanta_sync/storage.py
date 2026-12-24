"""Local filesystem helpers: atomic JSON writes, dotenv loading, raw API landing, and CI step summaries."""
import gzip
import json
import os
import re
import time


def write_json_atomic(path, data, **dump_kw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, **dump_kw)
    os.replace(tmp, path)


def load_dotenv_file(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")  # .env wins over stale shell vars


def raw_run_name():
    """<YYYYMMDDTHHMMSSZ>_<tag>: sortable by start time, unique per CI attempt. The tag is sanitised (path-safe)."""
    tag = re.sub(r"[^A-Za-z0-9-]+", "-", os.environ.get("RAW_RUN_ID") or "local").strip("-") or "local"
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "_" + tag


def save_raw_response(raw_state, raw_lock, raw_skip, log, source, url, params, body):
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


def append_step_summary(log, reason, heading="Validator table skipped", table="vanta_network_snapshot",
                        not_updated=True):
    """Append a note to the GitHub Actions step summary and to ALERTS_FILE (the workflow turns that file into a
    "Sync alert" issue). No-op locally, and a write error must not fail the run."""
    body = f"`{table}` was not updated. The last good rows on Dune were left in place.\n\n" if not_updated else ""
    text = f"### {heading}\n\n{body}Reason: {reason}\n"
    for path in (os.environ.get("GITHUB_STEP_SUMMARY"), os.environ.get("ALERTS_FILE")):
        if not path:
            continue
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            log.warning("could not write %s: %s", path, e)
