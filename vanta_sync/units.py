"""Pure unit conversions, timestamps, and stable row keys."""
from decimal import Decimal
import time


def rao(x):
    return None if x in (None, "") else float(Decimal(str(x)) / Decimal(10**9))


def num(x):
    return None if x in (None, "") else float(x)


def ts(x):  # '2026-11-02T16:04:00.000Z' -> '2026-11-02T16:04:00Z'
    if not x:
        return None
    return x.split(".")[0].rstrip("Z") + "Z"


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def burn_key(d):
    return f'{d["block_number"]}|{d.get("extrinsic_id")}|{d["hotkey"]}|{d["coldkey"]}|{d["amount"]}'


def retry_after_seconds(resp, default=60, min_s=5, max_s=120):
    """Parse numeric HTTP Retry-After header, clamped to [min_s, max_s], falling back to default."""
    headers = getattr(resp, "headers", None) or {}
    val = headers.get("Retry-After") or headers.get("retry-after")
    if val is None:
        return default
    try:
        secs = float(str(val).strip())
    except ValueError:
        return default
    if secs <= 0:
        return default
    return max(min_s, min(max_s, secs))
