"""Sanity checks and baseline helpers shared by sync_dune.py and dbt/scripts/upload_marts.py."""
import calendar
import time

SANITY_TOL_USD = 1.0         # $1 slack for rounding on USD totals
SANITY_MAX_ROW_DROP = 0.01   # append-only feeds: abort on a drop larger than 1%
SANITY_MAX_MOVE = 0.60       # balances and prices: abort on a day-on-day move larger than ±60%
SANITY_LEDGER_TOL = 0.05     # on-chain CSV rows vs verify.json verifiable_rewards (equal on 2026-11-28: 353 / 353)
FRESHNESS_EVAL_MAX_H = 48    # /api/transparency refreshes daily ~06:00 UTC; >48h = missed a full cycle
FRESHNESS_HISTORY_MAX_H = 72  # Taostats daily pool/conviction history; >72h = 3+ days behind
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


def _age_hours(iso_ts, now):
    if not iso_ts or not isinstance(iso_ts, str):
        return None
    try:
        epoch = calendar.timegm(time.strptime(iso_ts[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None
    return (now - epoch) / 3600.0


def freshness_warnings(hist, conviction_history, eval_sales, now=None):
    """Warn (never abort) if an upstream feed stops advancing: eval sales >48h old or daily histories >72h behind."""
    now = time.time() if now is None else now
    warns = []
    if eval_sales and eval_sales[2]:
        as_of = eval_sales[2][0].get("as_of")
        age = _age_hours(as_of, now)
        if age is not None and age > FRESHNESS_EVAL_MAX_H:
            warns.append(f"vanta_eval_sales_totals as_of is {age:.0f}h old ({as_of} > {FRESHNESS_EVAL_MAX_H}h)")
    for name, rows in (("taostats_sn8_pool_history", hist), ("vanta_conviction_history", conviction_history)):
        if rows:
            latest = max((r.get("ts") or "" for r in rows), default="")
            age = _age_hours(latest, now)
            if age is not None and age > FRESHNESS_HISTORY_MAX_H:
                warns.append(f"{name} latest row is {age:.0f}h old ({latest} > {FRESHNESS_HISTORY_MAX_H}h)")
    return warns
