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
