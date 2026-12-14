#!/usr/bin/env python3
"""Sync Bittensor SN8 (Vanta) data from Taostats (new /v1 API) into Dune uploaded tables.

Usage: uv run python sync_dune.py [--full] [--no-dune]
Env:   TAOSTATS_API_KEY, DUNE_API_KEY (required); VALIDATOR_API_KEY (optional: without it the validator table is skipped)
       DUNE_NAMESPACE (default blockchain_explorators), DUNE_PRIVATE (default 0; private uploads return 402 on this Dune plan)
Tables (full-replace each run, so reruns never duplicate):
  <ns>.taostats_sn8_pool_history  daily pool snapshots
  <ns>.taostats_sn8_snapshot      1 row: latest pool + 24h market aggregates
  <ns>.taostats_sn8_alpha_burns   every SN8 burn_alpha call (cached locally, fetched incrementally)
  <ns>.vanta_payouts              Vanta's on-chain trader payouts (USD) on or after PAYOUTS_SINCE, from PAYOUTS_CSV_URL,
                                  minus EXCLUDED_PAYOUT_SUBACCOUNTS (not trader payouts)
  <ns>.vanta_payout_totals        1 row: Vanta's lifetime payout total over all rails incl. bank (Stripe), from VERIFY_URL
  <ns>.vanta_reserve_outflows     SN8 alpha transfers out of the reserve wallet since PAYOUTS_SINCE, internal wallets
                                  excluded. Treasury movements, NOT trader payouts (those are mostly USDC on Base).
  <ns>.vanta_reserve_snapshot     1 row: current reserve balance (alpha, TAO, USD)
  <ns>.vanta_buyback_events       every SN8 stake event of the buyback wallet (buy, transfer_in/out, sell)
  <ns>.treasury_reserve           1 row: total balance of the TREASURY wallet (free TAO + alpha on all subnets, TAO, USD)
  <ns>.vanta_conviction_snapshot  1 row: SN8 alpha the TREASURY (subnet owner) wallet has locked in conviction
                                  (already inside the treasury balance). Skipped, last good row kept, if the fetch fails or the lock is missing or zero
  <ns>.vanta_network_snapshot     1 row: total traders, funded traders + 30-day trading volume (Vanta validator API; skipped if it fails,
                                  last good data kept, exit 0; a GitHub Actions job summary notes the skip)
Daily history (append-only, only with HISTORY_APPEND=1, i.e. the daily job on main):
  <ns>.vanta_daily_history        1 row per run: SN8 price, reserve, treasury, conviction lock, payouts, traders, volume. Never cleared;
                                  the row is also saved to history_out/ and copied to Cloud Storage by the workflow.
                                  Rebuild from a bucket copy: uv run python sync_dune.py --rebuild-history <folder>
Raw landing: every API response of a run is saved untouched to raw_out/<run>/ (gzipped JSON envelopes; validator
  positions excluded). The workflow copies them to Cloud Storage; the future DuckDB/dbt models read them. No extra calls.
Keys may also be put in a .env file next to this script (KEY=value lines; .env overrides the shell env,
including DUNE_NAMESPACE and DUNE_PRIVATE).
"""
import calendar, csv, gzip, hashlib, io, json, logging, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import requests

BASE = "https://api.taostats.io"
DUNE = "https://api.dune.com/api/v1"
NETUID = 8
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state", "sn8_burns.json")
LOG = os.path.join(HERE, "sync.log")
HISTORY_OUT = os.path.join(HERE, "history_out")  # this run's history row; the workflow copies it to Cloud Storage
HISTORY_TABLE = "vanta_daily_history"
RAW_OUT = os.path.join(HERE, "raw_out")  # untouched API responses of this run; the workflow copies them to Cloud Storage
RAW_SKIP = ("/miner-positions",)         # per-trader positions (~1 GB parsed): never stored, aggregates only
# Run folder = <UTC start>_<RAW_RUN_ID>. CI sets RAW_RUN_ID=gh<run_id>-<attempt>: each attempt gets its own name, so
# re-copying a folder is a no-op and no two runs share one. Local runs are tagged "local" (they never upload).
MIN_GAP = 13.0          # seconds between Taostats calls (~4.6/min, under the ~5/min limit)
MAX_429_RETRIES = 4
OVERLAP_BLOCKS = 600    # re-fetch the last ~2h of burns each run to catch late indexing

BUYBACK = "5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK"   # Vanta buyback wallet
RESERVE = "5EBzTWPQxHR1f4fYMTvz1ohtworfFJvYgd5YXZofiQrEmuYn"   # Vanta Trading miner wallet ("reserve" on the dashboard)
TREASURY = "5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y"  # Vanta wallet: dashboard "Treasury reserve" tile
INTERNAL = {                                                    # transfers to these are not payouts
    RESERVE,
    BUYBACK,
    "5EjfvkK5NzwDegKAub73rXDrgwUxnEuo26Dsi4mGJ6FV7jc5",  # coldkey that does the SN8 alpha burns
    TREASURY,  # Vanta wallet (large round transfers both ways)
}
# Labelled, still counted as payouts (pending confirmation from the Vanta team, 2026-11-21):
DISTRIBUTION = "5FX6TJDEeJ2yYfC7uhaVDE6tBo6aAGNhfpHkeCJHFH5oEhk2"  # primary Vanta Trading alpha distribution wallet
PAYOUTS_SINCE = "2026-06-01"  # lower bound only: the ledger's first row is 2026-06-23, the first on-chain row 2026-06-30
# On-chain ledger rows that are not trader payouts. Dropped from vanta_payouts and from every payout query
# (dune/kpis.sql, payouts_weekly.sql, top_payouts.sql, last_payouts.sql, verify_payouts.sql) and from the dbt
# mart (var excluded_payout_subaccounts). The SN8 verification table still keeps them (status to_vanta_wallet).
# 2753: 4 SN8 payouts, about $3,861 (2026-09-28, 2026-10-06, 2026-10-19, 2026-11-09), forwarded to the buyback
# wallet. docs/sn8_payouts_trace.md and docs/metrics.md.
EXCLUDED_PAYOUT_SUBACCOUNTS = frozenset({"2753"})
VERIFY_URL = "https://www.vantatrading.io/verify.json"  # Vanta's public totals (all rails incl. bank/Stripe), no key needed
PAYOUTS_CSV_URL = "https://www.vantatrading.io/verify/payouts.csv"  # per-payout ledger; verify.json's `payouts` list briefly went missing on 2026-11-24
TRANSPARENCY_URL = "https://www.vantatrading.io/api/transparency"  # evaluation sales etc. (self-reported, no key); not /data/transparency.json, a stale fallback
VERIFY_RETRIES = 3      # retries on network errors / 429 / 5xx, backoff 15s, 30s, 45s
HL_INFO_URL = "https://api.hyperliquid.xyz/info"  # Hyperliquid public info API, no key
HL_VAULT = "0x5580ac4fc2d0b5e1792edf0b3ede4f97edca57b1"  # Vanta Net Exposure Vault on Hyperliquid
VALIDATOR_URL = "https://validator.mainnet.vantatrading.io"  # override with env VALIDATOR_URL; see docs/validator_api.md
DAY_MS = 86_400_000
# Validator buckets that mean "funded" (Vanta's vali_objects/enums/miner_bucket_enum.py): reached by passing the
# evaluation (SUBACCOUNT_CHALLENGE) or by buying Instant Funded (created straight into SUBACCOUNT_FUNDED or
# PRO_CHALLENGE_FROM_STANDARD). The PRO_* ones are internal names for the larger-account track a funded account can
# move to. PRO_CHALLENGE_DIRECT is left out: it comes from SUBACCOUNT_CHALLENGE, i.e. not funded yet.
FUNDED_BUCKETS = ("SUBACCOUNT_FUNDED", "PRO_CHALLENGE_TRANSITION", "PRO_CHALLENGE_FROM_STANDARD", "PRO_FUNDED")
MAX_VALIDATOR_LAG_H = 72  # tier-0 positions lag ~24 h; older than this means the validator data is stale: skip


def read_dune_target():
    """DUNE_NAMESPACE and DUNE_PRIVATE. Call after load_dotenv() so .env overrides the shell."""
    global NS, PRIVATE
    NS = os.environ.get("DUNE_NAMESPACE", "blockchain_explorators")
    PRIVATE = os.environ.get("DUNE_PRIVATE", "0") == "1"  # private uploads need a paid Dune plan (402 on this account)


def load_dotenv():
    f = os.path.join(HERE, ".env")
    if os.path.exists(f):
        with open(f) as fh:
            lines = fh.readlines()
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")  # .env wins over stale shell vars
    read_dune_target()


read_dune_target()

log = logging.getLogger("sn8sync")
_last_call = [0.0]
stats = {"taostats_calls": 0}


def rao(x):
    return None if x in (None, "") else float(Decimal(str(x)) / Decimal(10**9))


def num(x):
    return None if x in (None, "") else float(x)


def ts(x):  # '2026-11-02T16:04:00.000Z' -> '2026-11-02T16:04:00Z'
    if not x:
        return None
    return x.split(".")[0].rstrip("Z") + "Z"


_raw = {"dir": None, "n": 0}  # set by main(); None (tests, imports) = don't save
_raw_lock = threading.Lock()   # two fetch threads (Taostats + other APIs) save raw files at the same time


def raw_save(source, url, params, body):
    """Save one untouched API response as raw_out/<run>/<NNN>_<source>_<path>.json.gz (envelope + body).
    A text body (payouts.csv) is written byte-for-byte to its own <NNN>_<source>_<path>.<ext>.gz, so DuckDB can
    read_csv it directly, and the envelope names it in `body_file`.
    Never raises: losing a raw copy must not fail the sync. Keys are in headers, never in url/params."""
    if not _raw["dir"] or any(url.endswith(x) or x + "?" in url for x in RAW_SKIP):
        return
    try:
        with _raw_lock:  # unique, increasing NNN across both fetch threads
            _raw["n"] += 1
            n = _raw["n"]
        slug = re.sub(r"[^A-Za-z0-9]+", "_", url.split("://")[-1].split("/", 1)[-1]).strip("_")[:80]
        os.makedirs(_raw["dir"], exist_ok=True)
        stem = f"{n:03d}_{source}_{slug}"
        env = {"source": source, "url": url, "params": params or {}, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "run": _raw.get("run"), "body": body}
        if isinstance(body, str):
            ext = url.rsplit(".", 1)[-1].lower() if "." in url.rsplit("/", 1)[-1] else "txt"
            env["body"], env["body_file"] = None, f"{stem}.{ext}.gz"
            with gzip.open(os.path.join(_raw["dir"], env["body_file"]), "wt", encoding="utf-8", newline="") as f:
                f.write(body)
        with gzip.open(os.path.join(_raw["dir"], stem + ".json.gz"), "wt", encoding="utf-8") as f:
            json.dump(env, f, default=str)
    except Exception as e:
        log.warning("raw copy of %s not saved: %s", url, e)


def raw_run_name():
    """<YYYYMMDDTHHMMSSZ>_<tag>: sortable by start time, unique per CI attempt. The tag is sanitised (path-safe)."""
    tag = re.sub(r"[^A-Za-z0-9-]+", "-", os.environ.get("RAW_RUN_ID") or "local").strip("-") or "local"
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "_" + tag


def taostats(path, params):
    key = os.environ["TAOSTATS_API_KEY"]
    for attempt in range(MAX_429_RETRIES + 1):
        wait = MIN_GAP - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        stats["taostats_calls"] += 1
        t = time.time()
        try:
            r = requests.get(BASE + path, params=params, headers={"Authorization": key, "accept": "application/json"}, timeout=60)
        except requests.RequestException as e:
            if attempt < 2:
                log.warning("Taostats %s error: %s, retrying in 30s (attempt %d)", path, e, attempt + 1)
                time.sleep(30)
                continue
            raise RuntimeError(f"Taostats {path}: {e}") from e
        if time.time() - t > 20:
            log.warning("slow Taostats call %s: %.0fs", path, time.time() - t)
        if r.status_code == 429:
            if attempt < MAX_429_RETRIES:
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
        raw_save("taostats", BASE + path, params, j)
        return j
    raise RuntimeError(f"Taostats {path}: still rate limited after {MAX_429_RETRIES} retries")


def paged(path, params, max_pages=100):
    rows, page = [], 1
    while True:
        j = taostats(path, dict(params, page=page, limit=200))
        rows += j.get("data", [])
        nxt = (j.get("pagination") or {}).get("next_page")
        if not nxt or page >= max_pages:
            return rows
        page = nxt


# ---------------- Dune ----------------
DUNE_GAP = 3.0          # seconds between Dune upload calls (free plan 429s on bursts)
_last_dune = [0.0]


def dune(method, path, **kw):
    h = kw.pop("headers", {})
    h["X-DUNE-API-KEY"] = os.environ["DUNE_API_KEY"]
    for attempt in range(MAX_429_RETRIES + 1):
        wait = DUNE_GAP - (time.time() - _last_dune[0])
        if wait > 0:
            time.sleep(wait)
        _last_dune[0] = time.time()
        try:
            r = requests.request(method, DUNE + path, headers=h, timeout=120, **kw)
        except requests.RequestException as e:
            if attempt < 2:
                log.warning("Dune %s %s error: %s, retrying in 30s (attempt %d)", method, path, e, attempt + 1)
                time.sleep(30)
                continue
            raise RuntimeError(f"Dune {method} {path}: {e}") from e
        if r.status_code == 429 and attempt < MAX_429_RETRIES:
            log.warning("429 from Dune on %s %s, backing off 60s (attempt %d)", method, path, attempt + 1)
            time.sleep(60)
            continue
        if r.status_code >= 500 and attempt < 2:
            log.warning("%s from Dune on %s %s, retrying in 30s (attempt %d)", r.status_code, method, path, attempt + 1)
            time.sleep(30)
            continue
        if r.status_code >= 300:
            raise RuntimeError(f"Dune {method} {path} -> HTTP {r.status_code}: {r.text[:400]}")
        return r.json() if r.text else {}


DUNE_STATE = os.path.join(HERE, "state", "dune_tables.json")  # {table: sha256 of the last upload}; restored with state/
SHADOW_OUT = os.path.join(HERE, "shadow_out")  # NDJSON of every table this run would upload (dbt shadow comparison)
_dune_state = {"tables": None, "force": False, "dry": False, "dbt": set()}  # main(): --full, --no-dune, DBT_TABLES


def load_dune_state():
    if _dune_state["tables"] is None:
        try:
            with open(DUNE_STATE) as f:
                _dune_state["tables"] = json.load(f)
        except (OSError, ValueError):
            _dune_state["tables"] = {}  # missing / unreadable: every table gets the full create -> clear -> insert
    return _dune_state["tables"]


def save_dune_state():
    os.makedirs(os.path.dirname(DUNE_STATE), exist_ok=True)
    tmp = DUNE_STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_dune_state["tables"], f, indent=1, sort_keys=True)
    os.replace(tmp, DUNE_STATE)


def write_shadow(name, body):
    """This run's rows for `name`, exactly as sent to Dune, for the dbt shadow comparison. Never raises."""
    try:
        os.makedirs(SHADOW_OUT, exist_ok=True)
        with open(os.path.join(SHADOW_OUT, name + ".ndjson"), "wb") as f:
            f.write(body)
    except OSError as e:
        log.warning("shadow copy of %s not saved: %s", name, e)


def replace_table(name, description, schema, rows, force=False, shadow=True):
    """create (only if not known to exist) -> clear -> insert. Skipped (0 calls) if the rows and schema are
    byte-identical to the last successful upload of this table. force=True (or --full) always uploads."""
    full = f"dune.{NS}.{name}"
    body = "\n".join(json.dumps(r) for r in rows).encode()
    if shadow:
        write_shadow(name, body)
    if _dune_state["dry"]:
        log.info("dune %s: --no-dune, %d rows not uploaded", name, len(rows))
        return full
    known = load_dune_state()
    digest = hashlib.sha256(json.dumps([NS, description, schema], sort_keys=True).encode() + b"\0" + body).hexdigest()
    if known.get(name) == digest and not (force or _dune_state["force"]):
        log.info("dune %s: unchanged since the last upload (%d rows), skipped", name, len(rows))
        return full

    def create():
        res = dune("POST", "/uploads", json={"namespace": NS, "table_name": name, "description": description,
                                             "is_private": PRIVATE, "schema": schema})
        log.info("dune table %s: %s", res.get("full_name"), "exists" if res.get("already_existed") else "created")

    if name not in known:
        create()
    try:
        dune("POST", f"/uploads/{NS}/{name}/clear")
    except RuntimeError as e:
        if "HTTP 404" not in str(e):
            raise
        log.warning("dune %s: not found on clear, creating it", name)  # deleted on Dune since the last upload
        create()
        dune("POST", f"/uploads/{NS}/{name}/clear")
    known.pop(name, None)  # cleared: until the insert succeeds, never skip this table
    save_dune_state()
    ins = dune("POST", f"/uploads/{NS}/{name}/insert", data=body, headers={"Content-Type": "application/x-ndjson"})
    if ins.get("rows_written") is not None and int(ins["rows_written"]) != len(rows):
        raise RuntimeError(f"{name}: wrote {ins.get('rows_written')} rows, expected {len(rows)}")
    log.info("dune insert %s: %s", name, ins)
    known[name] = digest
    save_dune_state()
    return full


# ---------------- fetchers ----------------
def fetch_pool_history():
    rows = paged("/v1/subnets/pools/history", {"netuid": NETUID, "frequency": "by_day", "order_dir": "asc"})
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"],
        "alpha_price_tao": num(d.get("price")), "market_cap_tao": rao(d.get("market_cap")),
        "liquidity_tao": rao(d.get("liquidity")), "tao_in_pool": rao(d.get("tao_in_pool")),
        "alpha_in_pool": rao(d.get("alpha_in_pool")), "alpha_staked": rao(d.get("alpha_staked")),
        "total_alpha": rao(d.get("total_alpha")), "root_prop": num(d.get("root_prop")),
    } for d in rows]
    return sorted({r["block_number"]: r for r in out}.values(), key=lambda r: r["block_number"])


def fetch_snapshot():
    p = taostats("/v1/subnets/pools", {"netuid": NETUID})["data"][0]
    a = (taostats("/v1/subnets/pools/aggregate", {"netuid": NETUID}).get("data") or [{}])[0]
    return [{
        "ts": ts(p["timestamp"]), "block_number": p["block_number"], "netuid": NETUID, "name": "Vanta",
        "alpha_price_tao": num(p.get("price")), "market_cap_tao": rao(p.get("market_cap")),
        "liquidity_tao": rao(p.get("liquidity")), "tao_in_pool": rao(p.get("tao_in_pool")),
        "alpha_in_pool": rao(p.get("alpha_in_pool")), "alpha_staked": rao(p.get("alpha_staked")),
        "total_alpha": rao(p.get("total_alpha")), "root_prop": num(p.get("root_prop")),
        "tao_volume_24h": rao(a.get("tao_volume_24_hr")), "tao_buy_volume_24h": rao(a.get("tao_buy_volume_24_hr")),
        "tao_sell_volume_24h": rao(a.get("tao_sell_volume_24_hr")), "alpha_volume_24h": rao(a.get("alpha_volume_24_hr")),
        "buys_24h": a.get("buys_24_hr"), "sells_24h": a.get("sells_24_hr"),
        "buyers_24h": a.get("buyers_24_hr"), "sellers_24h": a.get("sellers_24_hr"),
        "high_24h_tao": num(a.get("highest_price_24_hr")), "low_24h_tao": num(a.get("lowest_price_24_hr")),
        "price_chg_1h_pct": num(a.get("price_change_1_hour")), "price_chg_1d_pct": num(a.get("price_change_1_day")),
        "price_chg_1w_pct": num(a.get("price_change_1_week")), "price_chg_1m_pct": num(a.get("price_change_1_month")),
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }]


def fetch_outflows():
    since = calendar.timegm(time.strptime(PAYOUTS_SINCE, "%Y-%m-%d"))
    rows = paged("/v1/subnets/stake-events", {"coldkey": RESERVE, "netuid": NETUID, "is_transfer": "true",
                                              "timestamp_start": since, "order_dir": "asc"})
    # action=unstake + is_transfer = alpha moved from the reserve to transfer_address
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "recipient": d["transfer_address"], "hotkey": d["hotkey"], "alpha": rao(d["alpha"]),
        "tao_value": rao(d.get("amount")), "usd_value": num(d.get("usd")), "alpha_price_tao": num(d.get("alpha_price_in_tao")),
    } for d in rows if d["action"] == "unstake" and d.get("transfer_address") and d["transfer_address"] not in INTERNAL]
    return sorted({(r["extrinsic_id"] or "", r["hotkey"]): r for r in out}.values(), key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


SN8_TX_STATE = os.path.join(HERE, "state", "sn8_payout_txs.json")  # {tx_hash: extrinsic}; a tx never changes, so look up once
SN8_FUND_WINDOW_S = 7 * 86400  # RESERVE funds the per-trader coldkey this long before its payout tx, at most (usually ~1 h)
SN8_FUND_TOL = 0.99            # the funding must cover the paid alpha (1% slack for rounding)


def fetch_sn8_txs(payouts):
    """Look up each SN8 ledger tx_hash on Taostats once (/v1/extrinsics?hash=), cached in state/: who signed it, to whom,
    how much alpha. New SN8 payouts are ~weekly, so a normal run makes 0-5 calls; the first run makes one per tx."""
    cache = {}
    if os.path.exists(SN8_TX_STATE):
        with open(SN8_TX_STATE) as fh:
            cache = json.load(fh)
    for h in sorted({p["tx_hash"] for p in payouts if p.get("network") == "Bittensor"} - set(cache)):
        data = taostats("/v1/extrinsics", {"hash": h, "include_args": "true"}).get("data") or []
        if data:  # not indexed yet: try again next run
            cache[h] = data[0]
    os.makedirs(os.path.dirname(SN8_TX_STATE), exist_ok=True)
    tmp = SN8_TX_STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cache, fh)
    os.replace(tmp, SN8_TX_STATE)
    return cache


def sn8_verification(payouts, txs, outflows):
    """One row per SN8 ledger payout. A trader payout on SN8 is two hops: RESERVE -> per-trader coldkey -> trader address,
    and the ledger links the second hop (docs/sn8_payouts_trace.md). status:
    verified          - the signer got >= the paid alpha from RESERVE in the 7 days before (vanta_reserve_outflows)
    funded_elsewhere  - the signer wasn't funded by RESERVE in that window (e.g. by another trader coldkey)
    signed_by_reserve - RESERVE sent it directly (one hop)
    to_vanta_wallet   - the alpha went to a Vanta wallet (INTERNAL, e.g. the buyback wallet), not to an outside address
    tx_not_found      - Taostats doesn't know the hash (yet)"""
    rows = []
    for p in payouts:
        if p.get("network") != "Bittensor":
            continue
        e = txs.get(p["tx_hash"])
        args = (e or {}).get("args") or {}
        signer, recipient = (e or {}).get("signer_address"), args.get("destination_coldkey")
        alpha = rao(args.get("alpha_amount")) if args.get("alpha_amount") is not None else None
        tx_ts = ts(e["timestamp"]) if e else None
        funding = []
        if e and signer != RESERVE:
            t1 = calendar.timegm(time.strptime(tx_ts, "%Y-%m-%dT%H:%M:%SZ"))
            funding = [o for o in outflows if o["recipient"] == signer
                       and 0 <= t1 - calendar.timegm(time.strptime(o["ts"], "%Y-%m-%dT%H:%M:%SZ")) <= SN8_FUND_WINDOW_S]
        funded = sum(o["alpha"] for o in funding)
        if not e:
            status = "tx_not_found"
        elif recipient in INTERNAL:
            status = "to_vanta_wallet"
        elif signer == RESERVE:
            status = "signed_by_reserve"
        elif alpha is not None and funded >= alpha * SN8_FUND_TOL:
            status = "verified"
        else:
            status = "funded_elsewhere"
        last = funding[-1] if funding else None
        rows.append({
            "ts": p["ts"], "amount_usd": p["amount_usd"], "subaccount_id": p["subaccount_id"], "tx_hash": p["tx_hash"],
            "tx_ts": tx_ts, "block_number": (e or {}).get("block_number"), "extrinsic_id": (e or {}).get("id"),
            "signer": signer, "recipient": recipient, "alpha": alpha,
            "reserve_funded_alpha": round(funded, 9) if funding else None,
            "funding_extrinsic_id": last["extrinsic_id"] if last else None, "funding_ts": last["ts"] if last else None,
            "status": status,
        })
    return sorted(rows, key=lambda r: (r["ts"], r["tx_hash"], r["subaccount_id"] or ""))


def fetch_buyback():
    """Every SN8 stake event of the buyback wallet. direction: buy (alpha bought with TAO),
    transfer_in (alpha received), transfer_out (alpha sent away = 'deployed'). usd = value when it settled."""
    rows = paged("/v1/subnets/stake-events", {"coldkey": BUYBACK, "netuid": NETUID, "order_dir": "asc"})
    out = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "direction": ("transfer_in" if d["action"] == "stake" else "transfer_out") if d.get("is_transfer")
        else ("buy" if d["action"] == "stake" else "sell"),
        "counterparty": d.get("transfer_address"), "hotkey": d["hotkey"], "alpha": rao(d["alpha"]),
        "tao_value": rao(d.get("amount")), "usd_value": num(d.get("usd")), "alpha_price_tao": num(d.get("alpha_price_in_tao")),
    } for d in rows]
    return sorted({(r["extrinsic_id"], r["hotkey"], r["direction"]): r for r in out}.values(), key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


def verify_get(url):
    """GET a Vanta public ledger URL, retrying network errors, 429 and 5xx (the dashboard's only payout source)."""
    for attempt in range(VERIFY_RETRIES + 1):
        try:
            r = requests.get(url, timeout=60)
        except requests.RequestException as e:
            if attempt == VERIFY_RETRIES:
                raise RuntimeError(f"{url}: {e}") from e
            log.warning("%s: %s, retrying in %ds", url, e, 15 * (attempt + 1))
        else:
            if r.status_code != 429 and r.status_code < 500 or attempt == VERIFY_RETRIES:
                break
            log.warning("%s -> HTTP %s, retrying in %ds", url, r.status_code, 15 * (attempt + 1))
        time.sleep(15 * (attempt + 1))
    if r.status_code != 200:
        raise RuntimeError(f"{url} -> HTTP {r.status_code}: {r.text[:300]}")
    try:
        body = json.loads(r.text) if url.endswith(".json") or "/api/" in url else r.text  # verify.json as JSON, payouts.csv as its own file
    except ValueError:
        body = r.text
    raw_save("vanta", url, None, body)
    return r


def fetch_vanta_payouts():
    rows = csv.DictReader(io.StringIO(verify_get(PAYOUTS_CSV_URL).text))
    out = [{
        "ts": ts(d["date_paid"]), "amount_usd": num(d["amount_usd"]), "network": d.get("network") or None,
        "asset": d.get("asset") or None, "tx_hash": d["tx_hash"], "explorer_url": d.get("explorer_url") or None,
        "subaccount_id": d.get("subaccount_id") or None, "subaccount_url": d.get("subaccount_url") or None,
    } for d in rows
        # on-chain only: 'reference'/'withheld' rows have no tx hash and can't be verified
        if d.get("status") == "onchain" and d.get("tx_hash") and d["date_paid"][:10] >= PAYOUTS_SINCE]
    return sorted({(r["tx_hash"], r["subaccount_id"], r["amount_usd"], r["ts"]): r for r in out}.values(), key=lambda r: r["ts"])  # one tx can pay several subaccounts


def payout_excluded(row):
    """True when this ledger row is in EXCLUDED_PAYOUT_SUBACCOUNTS and must not count as a trader payout."""
    return (row.get("subaccount_id") or "") in EXCLUDED_PAYOUT_SUBACCOUNTS


def without_excluded_payouts(rows):
    """Ledger rows that count as trader payouts. The excluded subaccounts stay in the SN8 verification table."""
    kept = [r for r in rows if not payout_excluded(r)]
    if dropped := len(rows) - len(kept):
        log.info("payouts: excluded %d on-chain ledger rows for subaccounts %s (not trader payouts)",
                 dropped, ", ".join(sorted(EXCLUDED_PAYOUT_SUBACCOUNTS)))
    return kept


def fetch_payout_totals():
    """Vanta's official lifetime totals over all rails: on-chain crypto + bank (Stripe, not chain-verifiable)."""
    j = verify_get(VERIFY_URL).json()
    if not j.get("ok"):
        raise RuntimeError(f"{VERIFY_URL}: ok=false")
    c, rails = j.get("counters") or {}, {r.get("rail"): r.get("rewards") for r in j.get("rails") or []}
    return [{
        "paid_to_date_usd": num(c.get("paid_to_date_usd")), "rewards": c.get("rewards"),
        "verifiable_rewards": c.get("verifiable_rewards"), "crypto_rewards": rails.get("crypto"),
        "bank_rewards": rails.get("bank"), "traders_paid": c.get("traders_paid"),
        "paying_since": ts(c["paying_since"]) if c.get("paying_since") else None,
        "generated_at": ts(j["generated_at"]) if j.get("generated_at") else None,
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }]


def fetch_eval_sales():
    """Vanta's self-reported evaluation sales from /api/transparency: (daily rows, by-size rows, 1 totals row).
    Returns None on any failure or a zero total: like the HL vault step, it skips only its own tables."""
    try:
        j = verify_get(TRANSPARENCY_URL).json()
        d = j.get("data") if j.get("ok") else None
        sales = (d or {}).get("sales") or {}
        if not num(sales.get("netUsd")) or not sales.get("daily"):
            raise RuntimeError("transparency: no sales total or daily rows")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        daily = [{"day": r["date"][:10] + "T00:00:00Z", "usd": num(r.get("usd")), "card_usd": num(r.get("cardUsd")),
                  "crypto_usd": num(r.get("cryptoUsd")), "sales": r.get("count")} for r in sales["daily"] if r.get("date")]
        by_size = [{"size_usd": num(r.get("sizeUsd")), "sales": r.get("count"), "usd": num(r.get("usd"))}
                   for r in ((d.get("evaluations") or {}).get("bySize") or [])]
        totals = [{"net_usd": num(sales["netUsd"]), "card_net_usd": num(sales.get("cardNetUsd")),
                   "crypto_usd": num(sales.get("cryptoUsd")), "sales": sales.get("count"),
                   "last_30d_usd": num(sales.get("last30dUsd")), "since": d["sinceIso"][:10] + "T00:00:00Z" if d.get("sinceIso") else None,
                   "as_of": ts(d["asOfIso"]) if d.get("asOfIso") else None, "synced_at": now}]
        return sorted(daily, key=lambda r: r["day"]), by_size, totals
    except Exception as e:
        log.warning("evaluation sales skipped: %s", e)
        write_step_summary(str(e), heading="Evaluation sales tables skipped", table="vanta_eval_sales_*")
        return None


def fetch_reserve():
    a = taostats(f"/v1/accounts/{RESERVE}", {})["data"][0]
    tao_usd = num(taostats("/v1/price", {"asset": "tao"})["data"][0]["price"])
    sn8 = [b for b in a.get("alpha_balances") or [] if b["netuid"] == NETUID]
    alpha = sum(rao(b["balance"]) for b in sn8)
    alpha_tao = sum(rao(b["balance_as_tao"]) for b in sn8)
    free = rao(a.get("balance_free")) or 0.0
    return [{
        "ts": ts(a["timestamp"]), "block_number": a["block_number"], "wallet": RESERVE,
        "alpha_balance": alpha, "alpha_value_tao": alpha_tao, "alpha_price_tao": alpha_tao / alpha if alpha else None,
        "free_tao": free, "total_tao": alpha_tao + free, "tao_usd": tao_usd, "total_usd": (alpha_tao + free) * tao_usd,
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }]


def fetch_conviction(tao_usd):
    """1 row: the SN8 conviction lock of the subnet owner wallet (TREASURY).

    One lock per coldkey. Other coldkeys (including alpha locked *to* the owner hotkey) are not Vanta's.
    `amount_locked` / `amount_tao` / `conviction` are rao strings. On an owner-hotkey lock the score equals
    the locked alpha. tao_usd is the same price fetch_treasury() just used, so this costs no extra price call.
    """
    locks = paged("/v1/subnets/conviction", {"netuid": NETUID, "order_by": "amount_locked", "order_dir": "desc"})
    own = [d for d in locks if d.get("coldkey") == TREASURY]
    if len(own) != 1:
        log.warning("conviction: expected 1 SN8 lock for the treasury wallet, got %d of %d", len(own), len(locks))
        return []
    d = own[0]
    alpha, tao, conv = rao(d.get("amount_locked")), rao(d.get("amount_tao")), rao(d.get("conviction"))
    # The locked alpha stays in the treasury wallet's stake. This row is that slice, not a second balance.
    return [{
        "ts": ts(d.get("timestamp")), "block_number": d.get("block_number"),
        "coldkey": d["coldkey"], "hotkey": d.get("hotkey"),
        "alpha_locked": alpha, "tao_locked": tao, "conviction": conv,
        "perpetual": int(bool(d.get("perpetual"))),
        "is_owner_hotkey": int(bool(d.get("is_owner_hotkey"))),
        "is_owner_coldkey": int(bool(d.get("is_owner_coldkey"))),
        "tao_usd": tao_usd,
        "locked_usd": None if tao is None or tao_usd is None else tao * tao_usd,
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }]


def conviction_rows(tao_usd):
    """The owner lock, or [] so the caller leaves vanta_conviction_snapshot untouched.

    A Taostats error, a missing owner lock, or zero locked alpha skips only this table. The rest of the sync continues.
    """
    try:
        rows = fetch_conviction(tao_usd)
    except Exception as e:
        log.warning("conviction fetch failed, leaving vanta_conviction_snapshot untouched: %s", e)
        write_step_summary(str(e), heading="Conviction table skipped", table="vanta_conviction_snapshot")
        return []
    if rows and rows[0].get("alpha_locked"):
        return rows
    log.warning("conviction: no usable owner lock, leaving vanta_conviction_snapshot untouched")
    write_step_summary("no SN8 lock for the treasury wallet, or the locked alpha is zero",
                       heading="Conviction table skipped", table="vanta_conviction_snapshot")
    return []


def fetch_conviction_history():
    """Daily SN8 conviction lock history of the subnet owner wallet (TREASURY), deduplicated by block_number."""
    rows = paged("/v1/subnets/conviction/history", {"netuid": NETUID, "coldkey": TREASURY, "order_dir": "asc"})
    out = [{
        "ts": ts(d.get("timestamp")), "block_number": d["block_number"],
        "coldkey": d["coldkey"], "hotkey": d.get("hotkey"),
        "alpha_locked": rao(d.get("amount_locked")), "tao_locked": rao(d.get("amount_tao")),
        "conviction": rao(d.get("conviction")),
        "perpetual": int(bool(d.get("perpetual"))),
        "is_owner_hotkey": int(bool(d.get("is_owner_hotkey"))),
        "is_owner_coldkey": int(bool(d.get("is_owner_coldkey"))),
    } for d in rows if d.get("coldkey") == TREASURY and d.get("amount_locked") not in (None, "")]
    return sorted({r["block_number"]: r for r in out}.values(), key=lambda r: r["block_number"])


def conviction_history_rows():
    """Owner conviction history, or [] so the caller leaves vanta_conviction_history untouched on error/empty."""
    try:
        rows = fetch_conviction_history()
    except Exception as e:
        log.warning("conviction history fetch failed, leaving vanta_conviction_history untouched: %s", e)
        write_step_summary(str(e), heading="Conviction history skipped", table="vanta_conviction_history")
        return []
    if rows:
        return rows
    log.warning("conviction history: empty, leaving vanta_conviction_history untouched")
    write_step_summary("no SN8 conviction history rows for the treasury wallet",
                       heading="Conviction history skipped", table="vanta_conviction_history")
    return []


def fetch_treasury():
    """1 row: total balance of the TREASURY wallet in TAO and USD (free TAO + alpha on every subnet)."""
    a = taostats(f"/v1/accounts/{TREASURY}", {})["data"][0]
    tao_usd = num(taostats("/v1/price", {"asset": "tao"})["data"][0]["price"])
    alphas = a.get("alpha_balances") or []
    sn8_tao = sum(rao(b["balance_as_tao"]) for b in alphas if b["netuid"] == NETUID)
    free = rao(a.get("balance_free")) or 0.0
    alpha_tao = sum(rao(b["balance_as_tao"]) for b in alphas)  # all subnets
    total = free + alpha_tao
    return [{
        "ts": ts(a["timestamp"]), "block_number": a["block_number"], "wallet": TREASURY,
        "free_tao": free, "sn8_alpha_tao": sn8_tao, "other_alpha_tao": alpha_tao - sn8_tao, "total_tao": total,
        "tao_usd": tao_usd, "total_usd": total * tao_usd,
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }]


def validator(path, params=None):
    base = os.environ.get("VALIDATOR_URL") or VALIDATOR_URL
    for attempt in range(3):  # 2 retries on network errors / 429 / 5xx, 30s apart
        try:
            r = requests.get(base + path, params=params, timeout=(15, 300),
                             headers={"Authorization": "Bearer " + os.environ["VALIDATOR_API_KEY"]})
        except requests.RequestException as e:
            if attempt == 2:
                raise RuntimeError(f"validator {path}: {e}") from e
        else:
            if r.status_code == 200:
                j = r.json()
                raw_save("validator", base + path, params, j)
                return j
            if (r.status_code != 429 and r.status_code < 500) or attempt == 2:
                raise RuntimeError(f"validator {path} -> HTTP {r.status_code}: {r.text[:200]}")
        log.warning("validator %s failed, retrying in 30s", path)
        time.sleep(30)


def funded_traders(collateral, eliminations):
    """Subaccounts that ever held a funded account (docs/metrics.md): now in a FUNDED_BUCKETS bucket (/collateral/
    current-state record), or eliminated while in one (/eliminations bucket_at_elimination). A set of hotkeys, so an
    account found in both is counted once."""
    now = {hk for hk, recs in collateral["data"].items() if "_" in hk
           and any(isinstance(r, dict) and r.get("miner_bucket") in FUNDED_BUCKETS for r in recs or [])}
    gone = {e.get("hotkey") for e in eliminations.get("eliminations") or []
            if "_" in (e.get("hotkey") or "") and e.get("bucket_at_elimination") in FUNDED_BUCKETS}
    return len(now | gone)


def network_snapshot(collateral, positions, now_ms, eliminations=None):
    """Aggregates only. total_traders = entity subaccounts (hotkeys '<entity>_<n>') with a collateral record,
    eliminated included (Vanta's "Traders Over Time"). volume_30d_usd = sum of |order value| (USD notional) over the
    30 days ending at the newest order in the tier-0 positions file (which withholds the last 24 h).
    funded_traders: see funded_traders(); 0 when /eliminations is missing or empty (the caller then skips)."""
    traders = sum("_" in hk for hk in collateral["data"])
    funded = funded_traders(collateral, eliminations) if (eliminations or {}).get("eliminations") else 0
    orders = {o["order_uuid"]: o for m in positions.values() for p in m.get("positions") or [] for o in p.get("orders") or []
              if o.get("order_uuid") and o.get("processed_ms")}  # malformed orders are ignored, not fatal
    end = max((o["processed_ms"] for o in orders.values()), default=0)
    start = end - 30 * DAY_MS
    vol = sum(abs(o.get("value") or 0) for o in orders.values() if start < o["processed_ms"] <= end)
    iso = lambda ms: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))
    return [{"total_traders": traders, "funded_traders": funded, "volume_30d_usd": vol, "volume_window_start": iso(start),
             "volume_window_end": iso(end), "data_lag_hours": round((now_ms - end) / 3.6e6, 1), "synced_at": iso(now_ms)}]


def write_step_summary(reason, heading="Validator table skipped", table="vanta_network_snapshot"):
    """Append a note to the GitHub Actions step summary and to ALERTS_FILE (the workflow turns that file into a
    "Sync alert" issue). No-op locally, and a write error must not fail the run."""
    text = (f"### {heading}\n\n"
            f"`{table}` was not updated. The last good rows on Dune were left in place.\n\n"
            f"Reason: {reason}\n")
    for path in (os.environ.get("GITHUB_STEP_SUMMARY"), os.environ.get("ALERTS_FILE")):
        if not path:
            continue
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            log.warning("could not write %s: %s", path, e)


def fetch_network_snapshot():
    """None if the validator API is unavailable or returns nothing usable, so the caller skips only this table."""
    if not os.environ.get("VALIDATOR_API_KEY"):
        log.warning("VALIDATOR_API_KEY not set: skipping vanta_network_snapshot")
        write_step_summary("VALIDATOR_API_KEY is not set")
        return None
    try:
        coll, elim = validator("/collateral/"), validator("/eliminations")  # small calls first: fail before the 23 MB one
        rows = network_snapshot(coll, validator("/miner-positions", {"tier": 0}), time.time() * 1000, elim)
        # positions are never stored, so dbt can't rebuild this table: land the aggregate row (before the checks below)
        raw_save("derived", "derived://vanta_network_snapshot", None, rows)
    except Exception as e:
        log.warning("validator API failed, skipping vanta_network_snapshot (last good data kept): %s", e)
        write_step_summary(f"validator API failed: {e}")
        return None
    if not rows[0]["total_traders"] or not rows[0]["volume_30d_usd"] or not rows[0]["funded_traders"]:
        log.warning("validator API returned empty data, skipping vanta_network_snapshot: %s", rows[0])
        write_step_summary("validator API returned empty data")
        return None
    if rows[0]["data_lag_hours"] > MAX_VALIDATOR_LAG_H:
        log.warning("validator data is stale (%.0f h old), skipping vanta_network_snapshot", rows[0]["data_lag_hours"])
        write_step_summary(f"validator data is stale ({rows[0]['data_lag_hours']:.0f} h old)")
        return None
    return rows


def fetch_hl_vault():
    """1 row: Hyperliquid vault value, PnL (all time / 30 d / 7 d / 24 h) and leader commission, from `vaultDetails`.
    Returns None on any failure or empty data: like the validator step, it skips only its own table."""
    try:
        r = None
        for attempt in range(3):  # 2 retries on network errors / 429 / 5xx, 15s apart
            try:
                r = requests.post(HL_INFO_URL, json={"type": "vaultDetails", "vaultAddress": HL_VAULT}, timeout=30)
                if r.status_code != 429 and r.status_code < 500:
                    break
            except requests.RequestException as e:
                if attempt == 2:
                    raise
                log.warning("hyperliquid: %s", e)
            if attempt < 2:
                time.sleep(15)
        if r.status_code != 200:
            raise RuntimeError(f"hyperliquid vaultDetails -> HTTP {r.status_code}: {r.text[:200]}")
        j = r.json()
        raw_save("hyperliquid", HL_INFO_URL, {"type": "vaultDetails", "vaultAddress": HL_VAULT}, j)
        port = dict(j.get("portfolio") or [])

        def last(period, key):
            h = (port.get(period) or {}).get(key) or []
            return (h[-1][0], num(h[-1][1])) if h else (None, None)

        as_of_ms, value = last("allTime", "accountValueHistory")
        if not value:
            raise RuntimeError("hyperliquid vault: no account value")
        return [{
            "vault_address": HL_VAULT, "name": j.get("name"), "leader": j.get("leader"),
            "account_value_usd": value, "pnl_all_time_usd": last("allTime", "pnlHistory")[1],
            "pnl_30d_usd": last("month", "pnlHistory")[1], "pnl_7d_usd": last("week", "pnlHistory")[1],
            "pnl_24h_usd": last("day", "pnlHistory")[1], "volume_all_time_usd": num((port.get("allTime") or {}).get("vlm")),
            "leader_commission": num(j.get("leaderCommission")), "leader_fraction": num(j.get("leaderFraction")),
            "apr": num(j.get("apr")), "is_closed": int(bool(j.get("isClosed"))),
            "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(as_of_ms / 1000)),
            "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }]
    except Exception as e:
        log.warning("hyperliquid vault skipped: %s", e)
        write_step_summary(str(e), heading="Hyperliquid vault table skipped", table="hl_vault_snapshot")
        return None


def burn_key(d):
    return f'{d["block_number"]}|{d.get("extrinsic_id")}|{d["hotkey"]}|{d["coldkey"]}|{d["amount"]}'


def fetch_burns(full):
    cache = {}
    if os.path.exists(STATE) and not full:
        with open(STATE) as fh:
            cache = json.load(fh)
    params = {"netuid": NETUID, "order_dir": "desc"}
    if cache:
        params["block_start"] = max(v["block_number"] for v in cache.values()) - OVERLAP_BLOCKS
        log.info("burns: incremental from block %s (%d cached)", params["block_start"], len(cache))
    else:
        log.info("burns: full backfill")
    new = paged("/v1/subnets/burns", params)
    for d in new:
        cache[burn_key(d)] = d
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cache, fh)
    os.replace(tmp, STATE)
    rows = [{
        "ts": ts(d["timestamp"]), "block_number": d["block_number"], "extrinsic_id": d.get("extrinsic_id"),
        "hotkey": d["hotkey"], "coldkey": d["coldkey"], "alpha_burned": rao(d["amount"]),
        "tao_value": rao(d.get("tao_value")),
    } for d in cache.values()]
    return sorted(rows, key=lambda r: (r["block_number"], r["extrinsic_id"] or ""))


# ---------------- daily history (append-only) ----------------
def history_row(snap, payouts, totals, reserve, treasury, network, conviction=None):
    """1 row of today's headline numbers. Snapshot tables are overwritten daily; this row keeps them over time.

    conviction is the row this run accepted. A miss or a rejected move passes [] and the lock columns stay NULL.
    """
    s, r, t, n = snap[0], reserve[0], treasury[0], (network or [{}])[0]
    c0 = (conviction or [{}])[0]
    return {
        "synced_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "alpha_price_tao": s.get("alpha_price_tao"), "market_cap_tao": s.get("market_cap_tao"), "tao_usd": r.get("tao_usd"),
        "reserve_alpha": r.get("alpha_balance"), "reserve_sn8_usd": r.get("total_usd"),
        "treasury_tao": t.get("total_tao"), "treasury_usd": t.get("total_usd"),
        "onchain_payouts": len(payouts), "onchain_paid_usd": sum(p["amount_usd"] or 0 for p in payouts),
        "paid_all_rails_usd": totals[0].get("paid_to_date_usd"), "payouts_all_rails": totals[0].get("rewards"),
        "total_traders": n.get("total_traders"), "funded_traders": n.get("funded_traders"),  # NULL if the validator
        "volume_30d_usd": n.get("volume_30d_usd"),                                            # step was skipped
        "conviction_alpha": c0.get("alpha_locked"), "locked_usd": c0.get("locked_usd"),       # NULL if the lock was skipped
    }


def append_history(row):
    """Write the row to HISTORY_OUT (copied to Cloud Storage by the workflow), then append it to Dune (no clear).
    Runs only with HISTORY_APPEND=1 (the daily job on main), so local runs never add duplicate days.
    A failure here is logged, not raised: the main tables are already updated."""
    if os.environ.get("HISTORY_APPEND") != "1":
        log.info("history: HISTORY_APPEND!=1, not appending")
        return False
    try:
        os.makedirs(HISTORY_OUT, exist_ok=True)
        with open(os.path.join(HISTORY_OUT, row["synced_at"].replace(":", "") + ".json"), "w") as f:
            json.dump(row, f)
        dune("POST", "/uploads", json={"namespace": NS, "table_name": HISTORY_TABLE, "description": HISTORY_DESC,
                                       "is_private": PRIVATE, "schema": HISTORY_SCHEMA})
        ins = dune("POST", f"/uploads/{NS}/{HISTORY_TABLE}/insert", data=json.dumps(row).encode(),
                   headers={"Content-Type": "application/x-ndjson"})
        if ins.get("rows_written") is not None and int(ins["rows_written"]) != 1:
            raise RuntimeError(f"{HISTORY_TABLE}: wrote {ins.get('rows_written')} rows, expected 1")
        log.info("history: appended %s to %s", row["synced_at"], HISTORY_TABLE)
        return True
    except Exception as e:
        msg = str(e)
        if "HTTP 409" in msg:  # Dune can't alter a table: HISTORY_SCHEMA no longer matches the table on Dune
            msg += ("\n\nHint: HISTORY_SCHEMA probably changed. Rebuild the table from the bucket (AGENTS.md, "
                    "\"Daily history\"): `sync_dune.py --rebuild-history <folder>`. Today's row is in the bucket.")
        log.warning("history append failed: %s", msg)
        write_step_summary(msg, heading="Daily history not appended", table=HISTORY_TABLE)
        return False


def rebuild_history(folder):
    """Replace the Dune history table with every row file in `folder` (a local copy of the bucket's history)."""
    rows = []
    for root, _, files in os.walk(folder):
        for f in files:
            if f.endswith(".json"):
                with open(os.path.join(root, f)) as fh:
                    rows.append(json.load(fh))
    if not rows:
        raise RuntimeError(f"no history rows in {folder}; refusing to clear {HISTORY_TABLE}")
    rows.sort(key=lambda r: r["synced_at"])
    # exactly the schema's columns: files written before a column existed get NULL (e.g. funded_traders before 2026-11-25)
    rows = [{c["name"]: r.get(c["name"]) for c in HISTORY_SCHEMA} for r in rows]
    # Dune can't change an existing table's columns (create -> 409), so drop it first; the rows above are the backup
    try:
        dune("DELETE", f"/uploads/{NS}/{HISTORY_TABLE}")
        log.info("history: deleted %s before rebuilding", HISTORY_TABLE)
    except RuntimeError as e:
        if "HTTP 404" not in str(e):
            raise
    known = load_dune_state()
    known.pop(HISTORY_TABLE, None)  # gone on Dune: replace_table must create it again
    save_dune_state()
    return replace_table(HISTORY_TABLE, HISTORY_DESC, HISTORY_SCHEMA, rows, force=True), len(rows)


# ---------------- sanity checks vs the last good run (before any Dune clear) ----------------
# The emptiness check only catches empty/zero data. These catch plausible-looking but wrong data. The baseline is the
# last fully successful run's headline numbers, kept in state/ (restored with the burns cache in CI).
BASELINE = os.path.join(HERE, "state", "last_good.json")
SANITY_TOL_USD = 1.0         # rounding slack for USD totals that must never go down
SANITY_MAX_ROW_DROP = 0.01   # append-only feeds may lose at most 1% of rows (re-indexing), never more
SANITY_MAX_MOVE = 0.60       # balances and prices: abort on a day-on-day move larger than ±60%
SANITY_LEDGER_TOL = 0.05     # on-chain CSV rows vs verify.json verifiable_rewards (equal on 2026-11-28: 353 / 353)
GROW_COUNTS = ("payout_rows", "traders_paid")                 # ledgers: never go down
GROW_USD = ("onchain_paid_usd", "paid_to_date_usd")
APPEND_ROWS = ("burns_rows", "outflows_rows", "buyback_rows", "pool_history_rows")
MOVES = ("reserve_alpha", "treasury_tao", "alpha_price_tao", "tao_usd")  # conviction_alpha is checked on its own


def baseline_row(snap, hist, burns, payouts, totals, outflows, reserve, buyback, treasury, eval_sales, conviction,
                 excluded_payout_rows=0, conviction_history=None):
    """Headline counts and totals of this run (no rows). None = not available this run (not checked, not saved)."""
    t, r, e = totals[0], reserve[0], (eval_sales[2][0] if eval_sales else {})
    return {
        "payout_rows": len(payouts), "excluded_payout_rows": excluded_payout_rows,
        "onchain_paid_usd": sum(p.get("amount_usd") or 0 for p in payouts),
        "paid_to_date_usd": t.get("paid_to_date_usd"), "traders_paid": t.get("traders_paid"),
        "verifiable_rewards": t.get("verifiable_rewards"),
        "burns_rows": len(burns), "outflows_rows": len(outflows), "buyback_rows": len(buyback), "pool_history_rows": len(hist),
        "reserve_alpha": r.get("alpha_balance"), "treasury_tao": treasury[0].get("total_tao"),
        "alpha_price_tao": snap[0].get("alpha_price_tao") if snap else None, "tao_usd": r.get("tao_usd"),
        "conviction_alpha": conviction[0].get("alpha_locked") if conviction else None,
        "conviction_history_rows": len(conviction_history) if conviction_history else None,
        "eval_net_usd": e.get("net_usd"), "eval_sales": e.get("sales"),
    }


def sanity_check(cur, last):
    """Reasons to refuse this run (empty = fine). Cross-source checks always run; day-on-day ones need a baseline."""
    bad = []
    v, n = cur.get("verifiable_rewards"), cur["payout_rows"]
    # verifiable_rewards counts every on-chain ledger row, including EXCLUDED_PAYOUT_SUBACCOUNTS.
    excluded = cur.get("excluded_payout_rows") or 0
    if v and abs(n + excluded - v) > SANITY_LEDGER_TOL * v:
        bad.append(f"payouts.csv has {n} on-chain trader payouts ({excluded} excluded subaccount rows) "
                   f"but verify.json says {v} verifiable payouts")
    if cur.get("paid_to_date_usd") and cur["onchain_paid_usd"] > cur["paid_to_date_usd"] + SANITY_TOL_USD:
        bad.append(f"on-chain payouts ${cur['onchain_paid_usd']:,.0f} exceed the all-rails total ${cur['paid_to_date_usd']:,.0f}")
    if not last:
        return bad
    both = [k for k in (*GROW_COUNTS, *GROW_USD, *APPEND_ROWS, *MOVES) if cur.get(k) is not None and last.get(k) is not None]
    for k in both:
        c, p = cur[k], last[k]
        if (k in GROW_COUNTS and c < p) or (k in GROW_USD and c < p - SANITY_TOL_USD):
            bad.append(f"{k} went down: {p:,} -> {c:,} (a ledger only grows)")
        elif k in APPEND_ROWS and c < p * (1 - SANITY_MAX_ROW_DROP):
            bad.append(f"{k} dropped more than {SANITY_MAX_ROW_DROP:.0%}: {p:,} -> {c:,}")
        elif k in MOVES and p and abs(c / p - 1) > SANITY_MAX_MOVE:
            bad.append(f"{k} moved {c / p - 1:+.0%} since the last good run ({p:,.6g} -> {c:,.6g})")
    return bad


def conviction_move(cur, last):
    """Reason to refuse this run's conviction lock, or None. Same ±60% rule as the other balances.

    A hit skips only vanta_conviction_snapshot. It does not abort the sync. The mart gate uses the same rule
    against this run's Python rows, so a wild mart still falls back to those rows.
    """
    if not last:
        return None
    c, p = cur.get("conviction_alpha"), last.get("conviction_alpha")
    if c is None or p is None or not p:
        return None
    if abs(c / p - 1) > SANITY_MAX_MOVE:
        return f"conviction_alpha moved {c / p - 1:+.0%} since the last good run ({p:,.6g} -> {c:,.6g})"
    return None


def conviction_history_check(cur, last):
    """Reason to refuse this run's conviction history, or None. Same >1% row-drop rule as APPEND_ROWS.

    A hit skips only vanta_conviction_history. It does not abort the sync. The mart gate uses the same rule
    against this run's Python rows, so a truncated mart still falls back to those rows.
    """
    if not last:
        return None
    c, p = cur.get("conviction_history_rows"), last.get("conviction_history_rows")
    if c is None or p is None or not p:
        return None
    if c < p * (1 - SANITY_MAX_ROW_DROP):
        return f"conviction_history_rows dropped more than {SANITY_MAX_ROW_DROP:.0%}: {p:,} -> {c:,}"
    return None


def eval_sales_check(eval_sales, last):
    """Reasons to skip only the eval-sales tables (optional, self-reported): daily rows must add up to the total,
    and the lifetime total and sale count must not go down."""
    daily, _, totals = eval_sales
    t, bad = totals[0], []
    s = sum(r.get("usd") or 0 for r in daily)
    if abs(s - (t.get("net_usd") or 0)) > SANITY_TOL_USD:
        bad.append(f"daily eval sales sum to ${s:,.2f}, not the total ${t.get('net_usd') or 0:,.2f}")
    for k, c, tol in (("eval_net_usd", t.get("net_usd"), SANITY_TOL_USD), ("eval_sales", t.get("sales"), 0)):
        p = (last or {}).get(k)
        if c is not None and p is not None and c < p - tol:
            bad.append(f"{k} went down: {p:,} -> {c:,}")
    return bad


def load_baseline():
    try:
        with open(BASELINE) as f:
            return json.load(f)
    except FileNotFoundError:
        log.warning("sanity: no baseline at %s (first run or cache miss); day-on-day checks skipped", BASELINE)
    except (OSError, ValueError) as e:
        log.warning("sanity: unreadable baseline (%s); day-on-day checks skipped", e)
    return None


def save_baseline(last, cur):
    """After a fully successful run. Fields missing this run (None, e.g. eval sales skipped) keep the last value."""
    row = {**(last or {}), **{k: v for k, v in cur.items() if v is not None},
           "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    os.makedirs(os.path.dirname(BASELINE), exist_ok=True)
    tmp = BASELINE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(row, f)
    os.replace(tmp, BASELINE)


T, D, V, I, B = "timestamp", "double", "varchar", "bigint", "integer"


def col(n, t, nullable=True):
    return {"name": n, "type": t, "nullable": nullable}


POOL_SCHEMA = [col("ts", T, False), col("block_number", I, False)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "liquidity_tao", "tao_in_pool", "alpha_in_pool", "alpha_staked",
    "total_alpha", "root_prop")]
SNAP_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("netuid", B), col("name", V)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "liquidity_tao", "tao_in_pool", "alpha_in_pool", "alpha_staked", "total_alpha",
    "root_prop", "tao_volume_24h", "tao_buy_volume_24h", "tao_sell_volume_24h", "alpha_volume_24h")] + [
    col(c, I) for c in ("buys_24h", "sells_24h", "buyers_24h", "sellers_24h")] + [col(c, D) for c in (
    "high_24h_tao", "low_24h_tao", "price_chg_1h_pct", "price_chg_1d_pct", "price_chg_1w_pct", "price_chg_1m_pct")] + [
    col("synced_at", T)]
BURN_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("hotkey", V, False),
               col("coldkey", V, False), col("alpha_burned", D, False), col("tao_value", D)]
PAYOUT_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("recipient", V, False),
                 col("hotkey", V), col("alpha", D, False), col("tao_value", D), col("usd_value", D), col("alpha_price_tao", D)]
VPAYOUT_SCHEMA = [col("ts", T, False), col("amount_usd", D, False), col("network", V), col("asset", V),
                  col("tx_hash", V, False), col("explorer_url", V), col("subaccount_id", V), col("subaccount_url", V)]
TOTALS_SCHEMA = [col("paid_to_date_usd", D, False), col("rewards", I), col("verifiable_rewards", I), col("crypto_rewards", I),
                 col("bank_rewards", I), col("traders_paid", I), col("paying_since", T), col("generated_at", T),
                 col("synced_at", T, False)]
HISTORY_SCHEMA = [col("synced_at", T, False)] + [col(c, D) for c in (
    "alpha_price_tao", "market_cap_tao", "tao_usd", "reserve_alpha", "reserve_sn8_usd", "treasury_tao", "treasury_usd")] + [
    col("onchain_payouts", I), col("onchain_paid_usd", D), col("paid_all_rails_usd", D), col("payouts_all_rails", I),
    col("total_traders", I), col("volume_30d_usd", D), col("funded_traders", I),
    col("conviction_alpha", D), col("locked_usd", D)]
HISTORY_DESC = ("Vanta daily history, append-only: one row per daily sync (SN8 price, reserve, treasury, conviction lock, "
                "payouts, traders, funded traders, volume). conviction_alpha and locked_usd are NULL when the lock was skipped "
                "and on rows from before 2026-12-07. Several rows on one day are possible: read the latest per day. "
                "Rebuild: sync_dune.py --rebuild-history DIR.")
NETWORK_SCHEMA = [col("total_traders", I, False), col("funded_traders", I, False), col("volume_30d_usd", D, False), col("volume_window_start", T),
                  col("volume_window_end", T), col("data_lag_hours", D), col("synced_at", T, False)]
BUYBACK_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("extrinsic_id", V), col("direction", V, False),
                  col("counterparty", V), col("hotkey", V), col("alpha", D, False), col("tao_value", D), col("usd_value", D),
                  col("alpha_price_tao", D)]
RESERVE_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("wallet", V)] + [col(c, D) for c in (
    "alpha_balance", "alpha_value_tao", "alpha_price_tao", "free_tao", "total_tao", "tao_usd", "total_usd")] + [col("synced_at", T)]
TREASURY_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("wallet", V)] + [col(c, D) for c in (
    "free_tao", "sn8_alpha_tao", "other_alpha_tao", "total_tao", "tao_usd", "total_usd")] + [col("synced_at", T)]
CONVICTION_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("coldkey", V, False), col("hotkey", V),
                     col("alpha_locked", D, False), col("tao_locked", D), col("conviction", D),
                     col("perpetual", B), col("is_owner_hotkey", B), col("is_owner_coldkey", B),
                     col("tao_usd", D), col("locked_usd", D), col("synced_at", T)]
CONVICTION_HISTORY_SCHEMA = [col("ts", T, False), col("block_number", I, False), col("coldkey", V, False), col("hotkey", V),
                             col("alpha_locked", D, False), col("tao_locked", D), col("conviction", D),
                             col("perpetual", B), col("is_owner_hotkey", B), col("is_owner_coldkey", B)]
HL_VAULT_SCHEMA = [col("vault_address", V, False), col("name", V), col("leader", V)] + [col(c, D) for c in (
    "account_value_usd", "pnl_all_time_usd", "pnl_30d_usd", "pnl_7d_usd", "pnl_24h_usd", "volume_all_time_usd",
    "leader_commission", "leader_fraction", "apr")] + [col("is_closed", B), col("as_of", T), col("synced_at", T)]

EVAL_DAILY_SCHEMA = [col("day", T, False), col("usd", D, False), col("card_usd", D), col("crypto_usd", D), col("sales", I)]
EVAL_SIZE_SCHEMA = [col("size_usd", D), col("sales", I), col("usd", D)]
EVAL_TOTALS_SCHEMA = [col("net_usd", D, False), col("card_net_usd", D), col("crypto_usd", D), col("sales", I),
                      col("last_30d_usd", D), col("since", T), col("as_of", T), col("synced_at", T, False)]


SN8_VERIFY_SCHEMA = [col("ts", T, False), col("amount_usd", D, False), col("subaccount_id", V), col("tx_hash", V, False),
                     col("tx_ts", T), col("block_number", I), col("extrinsic_id", V), col("signer", V), col("recipient", V),
                     col("alpha", D), col("reserve_funded_alpha", D), col("funding_extrinsic_id", V), col("funding_ts", T),
                     col("status", V, False)]
_EVAL_SRC = f"Self-reported by Vanta, from {TRANSPARENCY_URL}"
# Every fully-replaced Dune table: name -> (description, schema). Shared with dbt/scripts/upload_marts.py.
TABLES = {
    "taostats_sn8_snapshot": ("SN8 Vanta latest pool + 24h market (Taostats). TAO units.", SNAP_SCHEMA),
    "taostats_sn8_pool_history": ("SN8 Vanta daily alpha pool snapshots (Taostats). TAO/alpha units.", POOL_SCHEMA),
    "taostats_sn8_alpha_burns": ("SN8 Vanta burn_alpha calls (Taostats /v1/subnets/burns). alpha units.", BURN_SCHEMA),
    "vanta_payouts": (f"Vanta Trading on-chain trader payouts in USD (USDC on Base + SN8 on Bittensor) from {PAYOUTS_CSV_URL}, rows on or after {PAYOUTS_SINCE} (first on-chain row 2026-06-30). Subaccounts in EXCLUDED_PAYOUT_SUBACCOUNTS are omitted.", VPAYOUT_SCHEMA),
    "vanta_payout_totals": (f"Vanta Trading official lifetime payout totals, all rails: on-chain crypto + bank (Stripe, not chain-verifiable), from {VERIFY_URL}.", TOTALS_SCHEMA),
    "vanta_reserve_outflows": (f"SN8 alpha transfers out of Vanta Trading reserve {RESERVE} since {PAYOUTS_SINCE}, internal wallets excluded (Taostats stake-events). Treasury movements, not trader payouts.", PAYOUT_SCHEMA),
    "vanta_buyback_events": (f"SN8 stake events of the Vanta buyback wallet {BUYBACK} (Taostats stake-events): buys, transfers in/out. usd_value at settlement.", BUYBACK_SCHEMA),
    "vanta_reserve_snapshot": ("Current Vanta Trading reserve balance: SN8 alpha, free TAO, USD (Taostats).", RESERVE_SCHEMA),
    "treasury_reserve": (f"Total balance of Vanta wallet {TREASURY} in TAO and USD (Taostats): free TAO + alpha on all subnets.", TREASURY_SCHEMA),
    "vanta_conviction_snapshot": (f"SN8 conviction lock of the subnet owner wallet {TREASURY} (Taostats /v1/subnets/conviction): alpha that cannot be unstaked, its TAO and USD value, and the conviction score. The lock is already inside the treasury balance. One lock per coldkey; this row is Vanta's.", CONVICTION_SCHEMA),
    "vanta_conviction_history": (f"Daily SN8 conviction lock history of the subnet owner wallet {TREASURY} (Taostats /v1/subnets/conviction/history): alpha locked, TAO value, conviction score and perpetual flag over time.", CONVICTION_HISTORY_SCHEMA),
    "vanta_network_snapshot": ("Vanta network totals from the validator API: total trader accounts (entity subaccounts incl. eliminated), funded traders (ever funded, incl. eliminated) and 30-day trading volume in USD (tier-0 data, 24h lag).", NETWORK_SCHEMA),
    "hl_vault_snapshot": (f"Vanta Net Exposure Vault {HL_VAULT} on Hyperliquid (vaultDetails): account value, PnL (all time/30d/7d/24h, USD), leader commission (share of depositor profits). Depositor count is not stored.", HL_VAULT_SCHEMA),
    "vanta_sn8_payout_verification": (f"Vanta SN8 (Bittensor) ledger payouts checked on-chain (Taostats): each ledger tx (2nd hop: per-trader coldkey -> trader) matched to the transfer from the miner wallet {RESERVE} that funded it (1st hop). status: verified, funded_elsewhere, signed_by_reserve, to_vanta_wallet, tx_not_found. See docs/sn8_payouts_trace.md.", SN8_VERIFY_SCHEMA),
    "vanta_eval_sales_daily": (f"Vanta evaluation sales per day (USD, card + crypto, count). {_EVAL_SRC}.", EVAL_DAILY_SCHEMA),
    "vanta_eval_sales_by_size": (f"Vanta evaluation sales by account size, lifetime (size_usd NULL = no size given by Vanta). {_EVAL_SRC}.", EVAL_SIZE_SCHEMA),
    "vanta_eval_sales_totals": (f"Vanta evaluation sales lifetime totals (net USD). {_EVAL_SRC}.", EVAL_TOTALS_SCHEMA),
}


def dbt_tables():
    """Tables uploaded from their dbt mart by dbt/scripts/upload_marts.py instead of by this script (env DBT_TABLES,
    comma-separated; repo variable in CI). Empty = every table from Python, as before. Unknown names raise."""
    names = {t.strip() for t in os.environ.get("DBT_TABLES", "").split(",") if t.strip()}
    if bad := names - set(TABLES):
        raise ValueError(f"DBT_TABLES: unknown table(s) {sorted(bad)}; valid: {sorted(TABLES)}")
    return names


def publish(name, rows):
    """Upload `name` from Python rows, or, if it's in DBT_TABLES, only write its shadow file: upload_marts.py then
    uploads the dbt mart. The shadow file is also the signal that this run's checks passed for the table."""
    if name in _dune_state.get("dbt", ()):
        write_shadow(name, "\n".join(json.dumps(r) for r in rows).encode())
        log.info("dune %s: in DBT_TABLES, left to upload_marts.py (%d Python rows in shadow_out/)", name, len(rows))
        return f"dune.{NS}.{name}"
    return replace_table(name, *TABLES[name], rows)


def optional_upload(label, tables):
    """Upload optional tables (HL vault, eval sales). An empty table is skipped (kept as is), and a Dune error is
    logged and noted in the job summary instead of failing the run, so the core tables and history are unaffected."""
    names = []
    for name, rows in tables:
        if not rows:
            log.warning("%s: %s has no rows, left untouched", label, name)
            continue
        try:
            names.append(publish(name, rows))
        except Exception as e:
            log.warning("%s: upload of %s failed: %s", label, name, e)
            write_step_summary(str(e), heading=f"{label} upload failed", table=name)
    return names


def fetch_other_apis():
    """Every non-Taostats fetch, run in the second thread: (payouts, totals, network, hl_vault, eval_sales).
    Payouts and totals raise (they're required); the other three return None to skip only their tables."""
    payouts = fetch_vanta_payouts()
    totals = fetch_payout_totals()
    eval_sales = fetch_eval_sales()  # Vanta /api/transparency: None = skip only these tables
    hl_vault = fetch_hl_vault()  # Hyperliquid API: None = skip only this table
    network = fetch_network_snapshot()  # validator API (23 MB, slowest): None = skip only this table
    return payouts, totals, network, hl_vault, eval_sales


def setup_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(LOG), logging.StreamHandler(sys.stdout)])


def main():
    setup_logging()
    load_dotenv()
    dry = "--no-dune" in sys.argv  # fetch + checks + shadow_out/ only: no Dune call, no history row, no baseline update
    for k in ("TAOSTATS_API_KEY",) + (() if dry else ("DUNE_API_KEY",)):
        if not os.environ.get(k):
            log.error("missing env var %s", k)
            return 2
    if "--rebuild-history" in sys.argv:  # uv run python sync_dune.py --rebuild-history <folder with the bucket's .json rows>
        name, n = rebuild_history(sys.argv[sys.argv.index("--rebuild-history") + 1])
        log.info("history rebuilt: %s, %d rows", name, n)
        return 0
    t0 = time.time()
    full = "--full" in sys.argv
    try:
        _dune_state.update(force=full, dry=dry, dbt=dbt_tables())  # --full also re-uploads tables that look unchanged
    except ValueError as e:
        log.error("%s", e)
        return 2
    _raw["run"] = raw_run_name()
    _raw["dir"] = os.path.join(RAW_OUT, _raw["run"])
    log.info("=== SN8 sync start (namespace=%s private=%s full=%s dry=%s)", NS, PRIVATE, full, dry)
    try:
        # Two threads: Taostats calls stay strictly serial (MIN_GAP rate limit) in this thread, while the other
        # APIs (Vanta, validator, Hyperliquid), which don't share that limit, run in the second one meanwhile.
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="web") as pool:
            web = pool.submit(fetch_other_apis)
            snap = fetch_snapshot()
            hist = fetch_pool_history()
            burns = fetch_burns(full)
            outflows = fetch_outflows()
            reserve = fetch_reserve()
            buyback = fetch_buyback()
            treasury = fetch_treasury()
            conviction = conviction_rows(treasury[0]["tao_usd"])  # [] = leave the Dune table untouched
            conviction_history = conviction_history_rows()  # [] = leave the Dune table untouched
            payouts, totals, network, hl_vault, eval_sales = web.result()
        try:  # optional: a Taostats problem here skips only the verification table
            # Verification sees every ledger row, including EXCLUDED_PAYOUT_SUBACCOUNTS (status to_vanta_wallet).
            sn8_verify = sn8_verification(payouts, fetch_sn8_txs(payouts), outflows)
        except Exception as e:
            log.warning("sn8 payout verification skipped: %s", e)
            write_step_summary(str(e), heading="SN8 payout verification skipped", table="vanta_sn8_payout_verification")
            sn8_verify = None
        excluded_payout_rows = sum(1 for p in payouts if payout_excluded(p))
        payouts = without_excluded_payouts(payouts)  # KPIs, history and vanta_payouts omit these rows
        log.info("fetched: vanta payouts=%d $%.0f (%s..%s) reserve outflows=%d reserve alpha=%.1f usd=%.0f",
                 len(payouts), sum(p["amount_usd"] or 0 for p in payouts), payouts[0]["ts"] if payouts else None,
                 payouts[-1]["ts"] if payouts else None, len(outflows), reserve[0]["alpha_balance"], reserve[0]["total_usd"])
        if conviction:
            c0 = conviction[0]
            log.info("fetched: conviction alpha=%s tao=%s usd=%s perpetual=%s",
                     c0.get("alpha_locked"), c0.get("tao_locked"), c0.get("locked_usd"), c0.get("perpetual"))
        log.info("fetched: snapshot=%d pool_history=%d (%s..%s) burns=%d (%s..%s)", len(snap), len(hist),
                 hist[0]["ts"] if hist else None, hist[-1]["ts"] if hist else None, len(burns),
                 burns[0]["ts"] if burns else None, burns[-1]["ts"] if burns else None)
        if not hist or not burns or not payouts or not outflows or not reserve[0]["alpha_balance"] or not buyback or not treasury[0]["total_tao"] \
                or not totals[0]["paid_to_date_usd"]:
            raise RuntimeError("empty dataset from Taostats; refusing to clear Dune tables")
        override = os.environ.get("SANITY_OVERRIDE") == "1"  # deliberate manual run after a real, large change
        last = load_baseline()
        cur = baseline_row(snap, hist, burns, payouts, totals, outflows, reserve, buyback, treasury, eval_sales, conviction,
                           excluded_payout_rows=excluded_payout_rows, conviction_history=conviction_history)
        if eval_sales and (bad := eval_sales_check(eval_sales, last)):
            log.warning("sanity: %s", "; ".join(bad))
            if not override:
                write_step_summary("; ".join(bad), heading="Evaluation sales tables skipped (sanity check)", table="vanta_eval_sales_*")
                eval_sales, cur["eval_net_usd"], cur["eval_sales"] = None, None, None  # baseline keeps the last good values
        if msg := conviction_move(cur, last):
            log.warning("sanity: %s", msg)
            if not override:
                write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                   heading="Conviction table skipped (sanity check)", table="vanta_conviction_snapshot")
                conviction, cur["conviction_alpha"] = [], None  # baseline keeps the last good lock
        if msg := conviction_history_check(cur, last):
            log.warning("sanity: %s", msg)
            if not override:
                write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                   heading="Conviction history table skipped (sanity check)", table="vanta_conviction_history")
                conviction_history, cur["conviction_history_rows"] = [], None  # baseline keeps the last good row count
        if bad := sanity_check(cur, last):
            msg = "; ".join(bad)
            if not override:
                write_step_summary(msg + ". Set SANITY_OVERRIDE=1 for one manual run if the change is real.",
                                   heading="Sync aborted: sanity check failed", table="all tables")
                raise RuntimeError(f"sanity check failed, refusing to clear Dune tables: {msg}")
            log.warning("sanity: SANITY_OVERRIDE=1, continuing despite: %s", msg)
        tables = [
            ("taostats_sn8_snapshot", snap), ("taostats_sn8_pool_history", hist), ("taostats_sn8_alpha_burns", burns),
            ("vanta_payouts", payouts), ("vanta_payout_totals", totals), ("vanta_reserve_outflows", outflows),
            ("vanta_buyback_events", buyback), ("vanta_reserve_snapshot", reserve), ("treasury_reserve", treasury)]
        if conviction:  # a miss leaves the last good row; never clear the table
            tables.append(("vanta_conviction_snapshot", conviction))
        if conviction_history:  # optional: a miss leaves the last good history; never clear the table
            tables.append(("vanta_conviction_history", conviction_history))
        names = [publish(n, rows) for n, rows in tables]
        if network:
            log.info("fetched: network %s", network[0])
            names.append(publish("vanta_network_snapshot", network))
        if not dry:
            append_history(history_row(snap, payouts, totals, reserve, treasury, network, conviction))  # before the optional uploads
        if hl_vault:
            log.info("fetched: hl vault %s", hl_vault[0])
            names += optional_upload("Hyperliquid vault", [("hl_vault_snapshot", hl_vault)])
        if sn8_verify:
            log.info("sn8 payout verification: %s", {k: sum(r["status"] == k for r in sn8_verify) for k in {r["status"] for r in sn8_verify}})
            names += optional_upload("SN8 payout verification", [("vanta_sn8_payout_verification", sn8_verify)])
        if eval_sales:
            daily, by_size, etotals = eval_sales
            log.info("fetched: eval sales %d days, %s", len(daily), etotals[0])
            names += optional_upload("Evaluation sales", [("vanta_eval_sales_daily", daily),
                                                          ("vanta_eval_sales_by_size", by_size),
                                                          ("vanta_eval_sales_totals", etotals)])
        if not dry:
            save_baseline(last, cur)  # only after a successful run, so an aborted run never moves the baseline
    except Exception as e:
        log.exception("sync FAILED: %s", e)
        return 1
    log.info("=== SN8 sync OK in %.0fs, %d Taostats calls, %d raw responses saved, tables: %s",
             time.time() - t0, stats["taostats_calls"], _raw["n"], ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
