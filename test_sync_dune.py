"""Offline tests for sync_dune.py (no network, no real sleeps). Run: uv run python -m unittest -v test_sync_dune"""
import gzip
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import sync_dune as s


_TMP_RAW = tempfile.mkdtemp()


def setUpModule():
    # main() turns raw saving on; never let tests write into the real raw_out/ (2026-11-24: test CSVs landed in GCS)
    s.RAW_OUT = _TMP_RAW
    s.BASELINE = os.path.join(_TMP_RAW, "last_good.json")  # never read or write the real state/last_good.json
    s.DUNE_STATE = os.path.join(_TMP_RAW, "dune_tables.json")  # nor the real Dune upload state / shadow files
    s.SHADOW_OUT = os.path.join(_TMP_RAW, "shadow_out")
    s.SN8_TX_STATE = os.path.join(_TMP_RAW, "sn8_payout_txs.json")  # nor the real SN8 tx cache


def tearDownModule():
    s._raw.update(dir=None, n=0)
    shutil.rmtree(_TMP_RAW, ignore_errors=True)


class _Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(s._raw.update, {"dir": None, "n": 0, "run": None})  # raw saving off again after every test
        self.addCleanup(lambda: os.path.exists(s.BASELINE) and os.remove(s.BASELINE))  # no baseline leaks between tests
        self.addCleanup(lambda: os.path.exists(s.DUNE_STATE) and os.remove(s.DUNE_STATE))
        self.addCleanup(s._dune_state.update, {"tables": None, "force": False, "dry": False, "dbt": set()})

R = s.RESERVE
TRADER = "5TraderTraderTraderTraderTraderTraderTraderTrad"


def ev(action, to, alpha_rao, ext, hotkey="5Hot", usd="1.0"):
    return {"timestamp": "2026-11-20T10:00:00.000Z", "block_number": int(ext.split("-")[0]), "extrinsic_id": ext,
            "action": action, "is_transfer": True, "transfer_address": to, "hotkey": hotkey, "coldkey": R,
            "alpha": str(alpha_rao), "amount": str(alpha_rao // 25), "usd": usd, "alpha_price_in_tao": "0.04"}


class Resp:
    def __init__(self, code, body=None):
        self.status_code, self._b, self.text = code, body or {}, "x"

    def json(self):
        return self._b


class Units(_Base):
    def test_rao(self):
        self.assertEqual(s.rao("1000000000"), 1.0)
        self.assertEqual(s.rao("37151728220"), 37.15172822)
        self.assertIsNone(s.rao(None))
        self.assertIsNone(s.rao(""))

    def test_ts(self):
        self.assertEqual(s.ts("2026-11-02T16:04:00.000Z"), "2026-11-02T16:04:00Z")
        self.assertEqual(s.ts("2026-11-02T16:04:00Z"), "2026-11-02T16:04:00Z")
        self.assertIsNone(s.ts(None))


class Outflows(_Base):
    def run_fetch(self, events):
        with mock.patch.object(s, "paged", return_value=events) as p:
            out = s.fetch_outflows()
        return out, p

    def test_filters_internal_and_incoming(self):
        events = [
            ev("unstake", TRADER, 5_000_000_000_000, "100-0001"),                                   # payout 5000 α
            ev("unstake", "5CXSLbyK5SRB9ZoRJzEqhs2bP3DQTwVaXp7WWLCBTDyNmKfK", 9_000_000_000, "101-0001"),  # buyback
            ev("unstake", "5EjfvkK5NzwDegKAub73rXDrgwUxnEuo26Dsi4mGJ6FV7jc5", 9_000_000_000, "102-0001"),  # burn wallet
            ev("unstake", "5F6tnxzAAxbhaWRmeUmB63JEM3VXBNSmqb3AwYJVDStQjw8y", 9_000_000_000, "103-0001"),
            ev("stake", TRADER, 9_000_000_000, "104-0001"),                                         # incoming
            ev("unstake", None, 9_000_000_000, "105-0001"),                                         # no recipient
        ]
        out, _ = self.run_fetch(events)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["recipient"], TRADER)
        self.assertEqual(out[0]["alpha"], 5000.0)
        self.assertEqual(out[0]["ts"], "2026-11-20T10:00:00Z")

    def test_query_params(self):
        _, p = self.run_fetch([])
        path, params = p.call_args.args
        self.assertEqual(path, "/v1/subnets/stake-events")
        self.assertEqual(params["coldkey"], R)
        self.assertEqual(params["netuid"], 8)
        self.assertEqual(params["is_transfer"], "true")
        self.assertEqual(params["timestamp_start"], 1780272000)  # 2026-06-01T00:00:00Z

    def test_dedupe_and_sort(self):
        a, b = ev("unstake", TRADER, 1_000_000_000, "200-0002"), ev("unstake", TRADER, 2_000_000_000, "199-0001")
        out, _ = self.run_fetch([a, b, dict(a)])
        self.assertEqual([r["extrinsic_id"] for r in out], ["199-0001", "200-0002"])

    def test_same_extrinsic_two_hotkeys_kept(self):
        out, _ = self.run_fetch([ev("unstake", TRADER, 10**9, "300-0001", "5H1"), ev("unstake", TRADER, 10**9, "300-0001", "5H2")])
        self.assertEqual(len(out), 2)

    def test_none_extrinsic_id_does_not_crash(self):
        e1 = {**ev("unstake", TRADER, 10**9, "300-0001", "5H1"), "extrinsic_id": None}
        e2 = {**ev("unstake", TRADER, 10**9, "301-0001", "5H2"), "extrinsic_id": "301-0001"}
        out, _ = self.run_fetch([e2, e1, dict(e1)])
        self.assertEqual([(r["block_number"], r["extrinsic_id"]) for r in out], [(300, None), (301, "301-0001")])


HEADER = "date_paid,amount_usd,status,network,asset,tx_hash,explorer_url,subaccount_id,subaccount_url\n"


def csv_resp(*rows, code=200):
    r = Resp(code)
    r.text = HEADER + "".join(",".join(x) + "\n" for x in rows)
    return r


class VantaPayouts(_Base):
    def fetch(self, resp):
        with mock.patch.object(s.requests, "get", return_value=resp), mock.patch.object(s.time, "sleep"):
            return s.fetch_vanta_payouts()

    def test_retries_transient_errors(self):
        err = s.requests.ConnectionError("boom")
        with mock.patch.object(s.requests, "get", side_effect=[err, Resp(503), csv_resp()]) as g, \
                mock.patch.object(s.time, "sleep") as sl:
            self.assertEqual(s.fetch_vanta_payouts(), [])
        self.assertEqual(g.call_count, 3)
        self.assertEqual(g.call_args.args[0], s.PAYOUTS_CSV_URL)
        self.assertEqual([c.args[0] for c in sl.call_args_list], [15, 30])

    def test_no_retry_on_4xx_and_gives_up(self):
        with mock.patch.object(s.requests, "get", return_value=Resp(404)) as g, mock.patch.object(s.time, "sleep"):
            self.assertRaises(RuntimeError, s.fetch_vanta_payouts)
        self.assertEqual(g.call_count, 1)
        with mock.patch.object(s.requests, "get", side_effect=s.requests.Timeout("t")) as g, \
                mock.patch.object(s.time, "sleep"):
            self.assertRaises(RuntimeError, s.fetch_vanta_payouts)
        self.assertEqual(g.call_count, s.VERIFY_RETRIES + 1)

    def test_onchain_since_only(self):
        row = lambda d, st, tx, usd="10": (d, usd, st, "Base", "USDC", tx, "", "1", "")
        out = self.fetch(csv_resp(
            row("2026-11-19T23:13:30.410Z", "onchain", "0xb", "2.95"),
            row("2026-08-24T10:00:00.000Z", "onchain", "0xa", "100111.47"),
            row("2026-11-11T00:00:00.000Z", "reference", ""),      # no tx hash
            row("2026-06-23T00:00:00.000Z", "withheld", ""),
            row("2026-05-31T23:59:59.000Z", "onchain", "0xold"),   # before PAYOUTS_SINCE
            row("2026-11-19T23:13:30.410Z", "onchain", "0xb", "2.95"),  # duplicate tx
        ))
        self.assertEqual([r["tx_hash"] for r in out], ["0xa", "0xb"])
        self.assertEqual(out[1]["ts"], "2026-11-19T23:13:30Z")
        self.assertEqual(out[0]["amount_usd"], 100111.47)
        self.assertIsNone(out[0]["explorer_url"])  # empty CSV cell -> NULL

    def test_excluded_subaccount_is_dropped_after_fetch(self):
        # fetch keeps every on-chain row (SN8 verification still sees them); the exclusion list drops 2753.
        row = lambda sid, tx: ("2026-10-06T00:00:00.000Z", "100", "onchain", "Bittensor", "SN8", tx, "", sid, "")
        out = self.fetch(csv_resp(row("2753", "0xback"), row("1", "0xok"), row("2753", "0xback2")))
        self.assertEqual({r["tx_hash"] for r in out}, {"0xback", "0xback2", "0xok"})
        kept = s.without_excluded_payouts(out)
        self.assertEqual([r["subaccount_id"] for r in kept], ["1"])
        self.assertEqual(s.EXCLUDED_PAYOUT_SUBACCOUNTS, frozenset({"2753"}))

    def test_exclusion_list_is_applied_in_every_payout_query(self):
        root = os.path.dirname(os.path.abspath(s.__file__))
        for rel in ("dune/kpis.sql", "dune/payouts_weekly.sql", "dune/top_payouts.sql",
                    "dune/last_payouts.sql", "dune/verify_payouts.sql"):
            with open(os.path.join(root, rel), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("EXCLUDED_PAYOUT_SUBACCOUNTS", text, rel)
            for sid in s.EXCLUDED_PAYOUT_SUBACCOUNTS:
                self.assertIn(f"NOT IN ('{sid}')", text, rel)
        with open(os.path.join(root, "dbt/dbt_project.yml"), encoding="utf-8") as fh:
            yml = fh.read()
        with open(os.path.join(root, "dbt/models/marts/vanta_payouts.sql"), encoding="utf-8") as fh:
            mart = fh.read()
        self.assertIn("EXCLUDED_PAYOUT_SUBACCOUNTS", mart)
        self.assertIn("excluded_payout_subaccounts", mart)
        for sid in s.EXCLUDED_PAYOUT_SUBACCOUNTS:
            self.assertIn(f'"{sid}"', yml)

    def test_http_error_raises(self):
        with mock.patch.object(s.time, "sleep"), self.assertRaises(RuntimeError):
            self.fetch(Resp(503))


class PayoutTotals(_Base):
    def fetch(self, body, code=200):
        with mock.patch.object(s.requests, "get", return_value=Resp(code, body)) as g, mock.patch.object(s.time, "sleep"):
            out = s.fetch_payout_totals()
        self.assertEqual(g.call_args.args[0], s.VERIFY_URL)
        return out

    def test_counters_and_rails(self):
        out = self.fetch({"ok": True, "generated_at": "2026-11-24T10:08:53.840Z",
                          "counters": {"paid_to_date_usd": 1216168.24, "rewards": 492, "verifiable_rewards": 352,
                                       "traders_paid": 175, "paying_since": "2026-04-07T18:04:19.000Z"},
                          "rails": [{"rail": "crypto", "rewards": 361}, {"rail": "bank", "rewards": 136}]})
        self.assertEqual(out[0]["paid_to_date_usd"], 1216168.24)
        self.assertEqual((out[0]["crypto_rewards"], out[0]["bank_rewards"]), (361, 136))
        self.assertEqual(out[0]["paying_since"], "2026-04-07T18:04:19Z")

    def test_not_ok_raises(self):
        with self.assertRaises(RuntimeError):
            self.fetch({"ok": False})


class Reserve(_Base):
    def test_sums_sn8_only(self):
        acct = {"data": [{"timestamp": "2026-11-21T12:00:00.000Z", "block_number": 1, "balance_free": "3000000000",
                          "alpha_balances": [
                              {"netuid": 8, "balance": "1000000000000", "balance_as_tao": "40000000000"},
                              {"netuid": 8, "balance": "500000000000", "balance_as_tao": "20000000000"},
                              {"netuid": 3, "balance": "999000000000", "balance_as_tao": "999000000000"}]}]}
        price = {"data": [{"price": "200"}]}
        with mock.patch.object(s, "taostats", side_effect=[acct, price]):
            r = s.fetch_reserve()[0]
        self.assertEqual(r["alpha_balance"], 1500.0)
        self.assertEqual(r["alpha_value_tao"], 60.0)
        self.assertAlmostEqual(r["alpha_price_tao"], 0.04)
        self.assertEqual(r["free_tao"], 3.0)
        self.assertEqual(r["total_tao"], 63.0)
        self.assertEqual(r["total_usd"], 12600.0)


class Treasury(_Base):
    def test_totals_all_subnets(self):
        acct = {"data": [{"timestamp": "2026-11-23T12:00:00.000Z", "block_number": 1, "balance_free": "1000000000",
                          "alpha_balances": [
                              {"netuid": 8, "balance": "1", "balance_as_tao": "30000000000"},
                              {"netuid": 8, "balance": "1", "balance_as_tao": "10000000000"},
                              {"netuid": 2, "balance": "1", "balance_as_tao": "5000000000"}]}]}
        with mock.patch.object(s, "taostats", side_effect=[acct, {"data": [{"price": "200"}]}]):
            r = s.fetch_treasury()[0]
        self.assertEqual((r["free_tao"], r["sn8_alpha_tao"], r["other_alpha_tao"], r["total_tao"]), (1.0, 40.0, 5.0, 46.0))
        self.assertEqual(r["total_usd"], 9200.0)


class Conviction(_Base):
    LOCK = {"coldkey": s.TREASURY, "hotkey": s.TREASURY, "timestamp": "2026-12-06T16:01:12.000Z", "block_number": 10,
            "amount_locked": "990000000000000", "amount_tao": "2000000000", "conviction": "990000000000000",
            "perpetual": True, "is_owner_hotkey": True, "is_owner_coldkey": True}

    def test_keeps_the_owner_wallet_only(self):
        other = {**self.LOCK, "coldkey": "5HMtFEQ9xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxeS8CCx",
                 "amount_locked": "1000000000", "is_owner_coldkey": False}
        with mock.patch.object(s, "paged", return_value=[self.LOCK, other]):
            r = s.fetch_conviction(180.0)[0]
        self.assertEqual(r["coldkey"], s.TREASURY)
        self.assertEqual((r["alpha_locked"], r["tao_locked"], r["conviction"]), (990_000.0, 2.0, 990_000.0))
        self.assertEqual((r["perpetual"], r["is_owner_hotkey"], r["is_owner_coldkey"]), (1, 1, 1))
        self.assertEqual(r["locked_usd"], 360.0)
        self.assertEqual(r["ts"], "2026-12-06T16:01:12Z")

    def test_missing_owner_lock_is_empty(self):
        with mock.patch.object(s, "paged", return_value=[{**self.LOCK, "coldkey": "5Other"}]):
            self.assertEqual(s.fetch_conviction(180.0), [])


class HLVault(_Base):
    BODY = {"name": "Vanta Net Exposure Vault", "leader": "0xabc", "leaderCommission": 0.1, "leaderFraction": 0.99,
            "apr": -0.0005, "isClosed": False, "followers": [{}, {}, {}],
            "portfolio": [["day", {"accountValueHistory": [[0, "1"], [1795867195987, "85259.1"]], "pnlHistory": [[1795867195987, "-17.25"]], "vlm": "0"}],
                          ["week", {"accountValueHistory": [[1795867195987, "85259.1"]], "pnlHistory": [[1795867195987, "-43.3"]], "vlm": "16790.87"}],
                          ["month", {"accountValueHistory": [[1795867195987, "85259.1"]], "pnlHistory": [[1795867195987, "-43.3"]], "vlm": "16790.87"}],
                          ["allTime", {"accountValueHistory": [[1795867195987, "85259.1"]], "pnlHistory": [[1795867195987, "-43.3"]], "vlm": "16790.87"}]]}

    def test_row(self):
        r = mock.Mock(status_code=200, json=lambda: self.BODY)
        with mock.patch.object(s.requests, "post", return_value=r):
            row = s.fetch_hl_vault()[0]
        self.assertEqual((row["account_value_usd"], row["pnl_all_time_usd"], row["pnl_24h_usd"]), (85259.1, -43.3, -17.25))
        self.assertEqual((row["leader_commission"], row["is_closed"]), (0.1, 0))
        self.assertNotIn("followers", row)  # depositor count is not stored
        self.assertNotIn("followers", {c["name"] for c in s.HL_VAULT_SCHEMA})
        self.assertEqual(row["as_of"][:10], "2026-11-28")

    def test_failure_skips(self):
        with mock.patch.object(s.requests, "post", return_value=mock.Mock(status_code=400, text="bad")):
            self.assertIsNone(s.fetch_hl_vault())

    def test_empty_skips(self):
        with mock.patch.object(s.requests, "post", return_value=mock.Mock(status_code=200, json=lambda: {"portfolio": []})):
            self.assertIsNone(s.fetch_hl_vault())


class EvalSales(_Base):
    BODY = {"ok": True, "data": {"asOfIso": "2026-11-28T06:00:20Z", "sinceIso": "2026-02-25", "sales": {
        "netUsd": 596512.74, "cardNetUsd": 387728.89, "cryptoUsd": 208783.85, "count": 2462, "last30dUsd": 221527,
        "daily": [{"date": "2026-11-27", "usd": 6282, "cardUsd": 3761, "cryptoUsd": 2521, "count": 25},
                  {"date": "2026-02-25", "usd": 149, "cardUsd": 149, "cryptoUsd": 0, "count": 1}]},
        "evaluations": {"bySize": [{"sizeUsd": 1000, "count": 337, "usd": 2804.45}]}}}

    def get(self, body):
        return mock.patch.object(s, "verify_get", return_value=mock.Mock(json=lambda: body))

    def test_rows(self):
        with self.get(self.BODY):
            daily, by_size, totals = s.fetch_eval_sales()
        self.assertEqual([r["day"] for r in daily], ["2026-02-25T00:00:00Z", "2026-11-27T00:00:00Z"])
        self.assertEqual((daily[1]["usd"], daily[1]["card_usd"], daily[1]["crypto_usd"], daily[1]["sales"]), (6282, 3761, 2521, 25))
        self.assertEqual(by_size, [{"size_usd": 1000, "sales": 337, "usd": 2804.45}])
        t = totals[0]
        self.assertEqual((t["net_usd"], t["sales"], t["since"], t["as_of"]), (596512.74, 2462, "2026-02-25T00:00:00Z", "2026-11-28T06:00:20Z"))

    def test_zero_total_skips(self):
        body = json.loads(json.dumps(self.BODY)); body["data"]["sales"]["netUsd"] = 0
        with self.get(body):
            self.assertIsNone(s.fetch_eval_sales())

    def test_not_ok_skips(self):
        with self.get({"ok": False}):
            self.assertIsNone(s.fetch_eval_sales())

    def test_failure_skips(self):
        with mock.patch.object(s, "verify_get", side_effect=RuntimeError("HTTP 500")):
            self.assertIsNone(s.fetch_eval_sales())


class Buyback(_Base):
    def test_directions(self):
        ev = lambda a, t, x: {"timestamp": "2026-10-01T00:00:00.000Z", "block_number": 1, "extrinsic_id": x, "action": a,
                              "is_transfer": t, "transfer_address": "5X" if t else None, "hotkey": "h",
                              "alpha": "2000000000", "amount": "1000000000", "usd": "15.5", "alpha_price_in_tao": "0.5"}
        rows = [ev("stake", False, "1"), ev("stake", True, "2"), ev("unstake", True, "3"), ev("unstake", False, "4"),
                ev("stake", False, "1")]  # duplicate dropped
        with mock.patch.object(s, "paged", return_value=rows) as p:
            out = s.fetch_buyback()
        self.assertEqual(p.call_args.args[1]["coldkey"], s.BUYBACK)
        self.assertEqual([r["direction"] for r in out], ["buy", "transfer_in", "transfer_out", "sell"])
        self.assertEqual((out[0]["alpha"], out[0]["usd_value"]), (2.0, 15.5))


class RateLimit(_Base):
    def setUp(self):
        super().setUp()
        self.clock = [1000.0]
        self.sleeps = []
        s._last_call[0] = 0.0

        def sleep(x):
            self.sleeps.append(x)
            self.clock[0] += x
        self.p = [mock.patch.object(s.time, "time", lambda: self.clock[0]), mock.patch.object(s.time, "sleep", sleep),
                  mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k"})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_min_gap_between_calls(self):
        with mock.patch.object(s.requests, "get", return_value=Resp(200, {"data": []})):
            s.taostats("/a", {})
            s.taostats("/b", {})
        self.assertEqual(self.sleeps, [s.MIN_GAP])

    def test_429_backoff_then_ok(self):
        with mock.patch.object(s.requests, "get", side_effect=[Resp(429), Resp(200, {"data": [1]})]):
            self.assertEqual(s.taostats("/a", {}), {"data": [1]})
        self.assertIn(60, self.sleeps)

    def test_429_gives_up(self):
        with mock.patch.object(s.requests, "get", return_value=Resp(429)):
            with self.assertRaises(RuntimeError):
                s.taostats("/a", {})
        self.assertEqual(self.sleeps.count(60), s.MAX_429_RETRIES)  # no wasted sleep after final attempt

    def test_taostats_retries_network_error_and_5xx(self):
        err = s.requests.ConnectionError("reset")
        with mock.patch.object(s.requests, "get", side_effect=[err, Resp(503), Resp(200, {"data": [1]})]) as g:
            self.assertEqual(s.taostats("/a", {}), {"data": [1]})
        self.assertEqual(g.call_count, 3)
        self.assertEqual(self.sleeps.count(30), 2)
        with mock.patch.object(s.requests, "get", side_effect=s.requests.Timeout("slow")) as g:
            with self.assertRaises(RuntimeError):
                s.taostats("/a", {})
        self.assertEqual(g.call_count, 3)

    def test_4xx_raises(self):
        with mock.patch.object(s.requests, "get", return_value=Resp(403)):
            with self.assertRaises(RuntimeError):
                s.taostats("/a", {})

    def test_dune_429_backoff_then_ok(self):
        s._last_dune[0] = 0.0
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}), \
                mock.patch.object(s.requests, "request", side_effect=[Resp(429), Resp(200, {"ok": 1})]):
            self.assertEqual(s.dune("POST", "/uploads"), {"ok": 1})
        self.assertIn(60, self.sleeps)

    def test_429_respects_and_clamps_retry_after_header(self):
        r1 = Resp(429)
        r1.headers = {"Retry-After": "12"}
        r2 = Resp(429)
        r2.headers = {"Retry-After": "999"}
        with mock.patch.object(s.requests, "get", side_effect=[r1, r2, Resp(200, {"data": [1]})]):
            self.assertEqual(s.taostats("/a", {}), {"data": [1]})
        self.assertIn(12.0, self.sleeps)
        self.assertIn(120, self.sleeps)

    def test_dune_retries_network_error_and_5xx(self):
        s._last_dune[0] = 0.0
        err = s.requests.Timeout("timeout")
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}):
            with mock.patch.object(s.requests, "request", side_effect=[err, Resp(502), Resp(200, {"ok": 1})]) as req:
                self.assertEqual(s.dune("POST", "/uploads/ns/t/insert"), {"ok": 1})
            self.assertEqual(req.call_count, 3)
            self.assertEqual(self.sleeps.count(30), 2)
            with mock.patch.object(s.requests, "request", return_value=Resp(400)) as req:
                with self.assertRaises(RuntimeError):
                    s.dune("POST", "/uploads")
            self.assertEqual(req.call_count, 1)
            with mock.patch.object(s.requests, "request", side_effect=s.requests.ConnectionError("boom")) as req:
                with self.assertRaises(RuntimeError):
                    s.dune("POST", "/uploads")
            self.assertEqual(req.call_count, 3)

    def test_dune_gap_between_calls(self):
        s._last_dune[0] = 0.0
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}), \
                mock.patch.object(s.requests, "request", return_value=Resp(200, {})):
            s.dune("POST", "/a")
            s.dune("POST", "/b")
        self.assertEqual(self.sleeps, [s.DUNE_GAP])

    def test_dune_does_not_mutate_caller_headers(self):
        hdrs = {"Content-Type": "application/x-ndjson"}
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}), \
                mock.patch.object(s.requests, "request", return_value=Resp(200, {"ok": True})):
            s.dune("POST", "/a", headers=hdrs)
        self.assertEqual(hdrs, {"Content-Type": "application/x-ndjson"})

    def test_paged_follows_next_page(self):
        pages = [{"data": [1, 2], "pagination": {"next_page": 2}}, {"data": [3], "pagination": {"next_page": None}}]
        with mock.patch.object(s, "taostats", side_effect=pages) as t:
            self.assertEqual(s.paged("/x", {"a": 1}), [1, 2, 3])
        self.assertEqual(t.call_args_list[1].args[1], {"a": 1, "page": 2, "limit": 200})

    def test_paged_raises_on_max_pages_truncation(self):
        pages = [{"data": [1], "pagination": {"next_page": 2}}, {"data": [2], "pagination": {"next_page": 3}}]
        with mock.patch.object(s, "taostats", side_effect=pages):
            with self.assertRaisesRegex(RuntimeError, "pagination truncated at max_pages=2"):
                s.paged("/x", {"a": 1}, max_pages=2)


TOTALS = [{"paid_to_date_usd": 1.0}]


def sn8_tx(signer, to, alpha_rao, when="2026-12-09T00:16:24.000Z"):
    return {"id": "9680931-0013", "block_number": 9680931, "timestamp": when, "signer_address": signer,
            "name": "transfer_stake", "args": {"alpha_amount": alpha_rao, "destination_coldkey": to, "origin_netuid": 8}}


def ledger(h, network="Bittensor"):
    return {"ts": "2026-12-09T00:29:46Z", "amount_usd": 3563.03, "network": network, "tx_hash": h, "subaccount_id": "5154"}


def funding(to, alpha, when="2026-12-08T23:04:00Z", ext="9680600-0005"):
    return {"ts": when, "recipient": to, "alpha": alpha, "extrinsic_id": ext}


class SN8Verification(_Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: os.path.exists(s.SN8_TX_STATE) and os.remove(s.SN8_TX_STATE))

    def check(self, tx, outflows):
        return s.sn8_verification([ledger("0xa"), ledger("0xb", "Base")], {"0xa": tx} if tx else {}, outflows)

    def test_verified_when_reserve_funded_the_signer(self):
        [r] = self.check(sn8_tx("5Trader", "5Payee", 645_133_442_834), [funding("5Trader", 645.13)])
        self.assertEqual((r["status"], r["alpha"], r["reserve_funded_alpha"], r["funding_extrinsic_id"]),
                         ("verified", 645.133442834, 645.13, "9680600-0005"))

    def test_funding_outside_window_or_too_small(self):
        tx = sn8_tx("5Trader", "5Payee", 645_133_442_834)
        self.assertEqual(self.check(tx, [funding("5Trader", 645.2, when="2026-11-30T00:00:00Z")])[0]["status"], "funded_elsewhere")
        self.assertEqual(self.check(tx, [funding("5Trader", 645.2, when="2026-12-09T01:00:00Z")])[0]["status"], "funded_elsewhere")
        self.assertEqual(self.check(tx, [funding("5Trader", 300.0)])[0]["status"], "funded_elsewhere")
        self.assertEqual(self.check(tx, [funding("5Trader", 300.0), funding("5Trader", 346.0)])[0]["status"], "verified")

    def test_other_statuses(self):
        self.assertEqual(self.check(sn8_tx(s.RESERVE, "5Payee", 10**9), [])[0]["status"], "signed_by_reserve")
        self.assertEqual(self.check(sn8_tx("5Trader", s.BUYBACK, 10**9), [funding("5Trader", 1.0)])[0]["status"], "to_vanta_wallet")
        self.assertEqual(self.check(None, [])[0]["status"], "tx_not_found")

    def test_lookup_once_then_cached(self):
        resp = {"data": [sn8_tx("5Trader", "5Payee", 1)]}
        with mock.patch.object(s, "taostats", return_value=resp) as t:
            self.assertIn("0xa", s.fetch_sn8_txs([ledger("0xa"), ledger("0xb", "Base")]))
            s.fetch_sn8_txs([ledger("0xa")])
        t.assert_called_once_with("/v1/extrinsics", {"hash": "0xa", "include_args": "true"})

    def test_unindexed_hash_is_retried(self):
        with mock.patch.object(s, "taostats", return_value={"data": []}) as t:
            self.assertEqual(s.fetch_sn8_txs([ledger("0xa")]), {})
            s.fetch_sn8_txs([ledger("0xa")])
        self.assertEqual(t.call_count, 2)


class SafetyCheck(_Base):
    def test_empty_payouts_never_touch_dune(self):
        rows = [{"ts": "t", "block_number": 1}]
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=[]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=TOTALS), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=[{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=None), \
                mock.patch.object(s, "dune") as d:
            self.assertEqual(s.main(), 1)
        d.assert_not_called()

    def test_zero_treasury_never_touches_dune(self):
        rows = [{"ts": "t", "block_number": 1}]
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=[{"amount_usd": 1.0, "ts": "t"}]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=TOTALS), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 0.0, "total_usd": 0.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=[{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=None), \
                mock.patch.object(s, "dune") as d:
            self.assertEqual(s.main(), 1)
        d.assert_not_called()

    def test_zero_totals_never_touch_dune(self):
        rows = [{"ts": "t", "block_number": 1}]
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=[{"amount_usd": 1.0, "ts": "t"}]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=[{"paid_to_date_usd": None}]), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=[{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=None), \
                mock.patch.object(s, "dune") as d:
            self.assertEqual(s.main(), 1)
        d.assert_not_called()

    def test_conviction_miss_skips_only_that_table(self):
        rows = [{"ts": "t", "block_number": 1}]
        misses = (mock.Mock(return_value=[]), mock.Mock(return_value=[{"alpha_locked": 0.0}]),
                  mock.Mock(side_effect=RuntimeError("HTTP 500")))
        for fetch in misses:
            with self.subTest(fetch=fetch), \
                    mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                    mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                    mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                    mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                    mock.patch.object(s, "fetch_burns", return_value=rows), \
                    mock.patch.object(s, "fetch_vanta_payouts", return_value=[{"amount_usd": 1.0, "ts": "t"}]), \
                    mock.patch.object(s, "fetch_payout_totals", return_value=TOTALS), \
                    mock.patch.object(s, "fetch_outflows", return_value=rows), \
                    mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                    mock.patch.object(s, "fetch_buyback", return_value=rows), \
                    mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                    mock.patch.object(s, "fetch_conviction", fetch), \
                    mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                    mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                    mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                    mock.patch.object(s, "fetch_eval_sales", return_value=None), \
                    mock.patch.object(s, "replace_table", return_value="dune.ns.t") as rep:
                self.assertEqual(s.main(), 0)
            self.assertEqual(rep.call_count, 9)
            self.assertNotIn("vanta_conviction_snapshot", [c.args[0] for c in rep.call_args_list])

    def test_skipped_network_exits_0_and_skips_that_table(self):
        rows = [{"ts": "t", "block_number": 1}]
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=[{"amount_usd": 1.0, "ts": "t"}]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=TOTALS), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=[{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=None), \
                mock.patch.object(s, "replace_table", return_value="dune.ns.t") as rep:
            self.assertEqual(s.main(), 0)
        self.assertEqual(rep.call_count, 10)
        self.assertNotIn("vanta_network_snapshot", [c.args[0] for c in rep.call_args_list])


    def test_eval_sales_tables_written(self):
        rows = [{"ts": "t", "block_number": 1}]
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=rows), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=[{"amount_usd": 1.0, "ts": "t"}]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=TOTALS), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=[{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=([{"day": "d", "usd": 1.0}], [{"size_usd": 1}], [{"net_usd": 1.0}])), \
                mock.patch.object(s, "replace_table", return_value="dune.ns.t") as rep:
            self.assertEqual(s.main(), 0)
        self.assertEqual(rep.call_count, 13)
        self.assertEqual([c.args[0] for c in rep.call_args_list][-3:], ["vanta_eval_sales_daily", "vanta_eval_sales_by_size", "vanta_eval_sales_totals"])


class History(_Base):
    ARGS = ([{"alpha_price_tao": 0.03, "market_cap_tao": 1.0}], [{"amount_usd": 10.0}, {"amount_usd": 5.5}],
            [{"paid_to_date_usd": 100.0, "rewards": 3}], [{"alpha_balance": 2.0, "total_usd": 20.0, "tao_usd": 200.0}],
            [{"total_tao": 7.0, "total_usd": 1400.0}])

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.p = mock.patch.object(s, "HISTORY_OUT", self.dir)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.dir)

    def test_row_and_skipped_network(self):
        r = s.history_row(*self.ARGS, None)
        self.assertEqual((r["onchain_payouts"], r["onchain_paid_usd"], r["paid_all_rails_usd"]), (2, 15.5, 100.0))
        self.assertEqual((r["treasury_usd"], r["reserve_alpha"], r["tao_usd"]), (1400.0, 2.0, 200.0))
        self.assertIsNone(r["total_traders"])
        self.assertEqual(set(r), {c["name"] for c in s.HISTORY_SCHEMA})  # row matches the Dune schema exactly
        self.assertIsNone(r["funded_traders"])
        self.assertIsNone(r["conviction_alpha"])
        self.assertIsNone(r["locked_usd"])
        r = s.history_row(*self.ARGS, None, [{"alpha_locked": 990_000.0, "locked_usd": 360.0}])
        self.assertEqual((r["conviction_alpha"], r["locked_usd"]), (990_000.0, 360.0))
        r = s.history_row(*self.ARGS, [{"total_traders": 9, "funded_traders": 7, "volume_30d_usd": 1e9}])
        self.assertEqual((r["total_traders"], r["funded_traders"]), (9, 7))

    def test_off_by_default(self):
        with mock.patch.dict(s.os.environ, {}, clear=False), mock.patch.object(s, "dune") as d:
            s.os.environ.pop("HISTORY_APPEND", None)
            self.assertFalse(s.append_history({"synced_at": "2026-11-24T06:20:00Z"}))
        d.assert_not_called()
        self.assertEqual(os.listdir(self.dir), [])

    def test_appends_without_clear_and_writes_file(self):
        row = s.history_row(*self.ARGS, None)
        with mock.patch.dict(s.os.environ, {"HISTORY_APPEND": "1"}), \
                mock.patch.object(s, "dune", return_value={"rows_written": 1}) as d:
            self.assertTrue(s.append_history(row))
        paths = [c.args[1] for c in d.call_args_list]
        self.assertEqual(paths, ["/uploads", f"/uploads/{s.NS}/vanta_daily_history/insert"])  # never /clear
        files = os.listdir(self.dir)
        self.assertEqual(len(files), 1)
        self.assertNotIn(":", files[0])
        with open(os.path.join(self.dir, files[0])) as fh:
            self.assertEqual(json.load(fh), row)

    def test_failure_is_logged_not_raised(self):
        with mock.patch.dict(s.os.environ, {"HISTORY_APPEND": "1"}), \
                mock.patch.object(s, "dune", side_effect=RuntimeError("429")), \
                mock.patch.object(s, "write_step_summary") as w:
            self.assertFalse(s.append_history({"synced_at": "2026-11-24T06:20:00Z"}))
        self.assertEqual(w.call_args.kwargs["table"], "vanta_daily_history")

    def test_schema_conflict_hints_at_rebuild(self):
        with mock.patch.dict(s.os.environ, {"HISTORY_APPEND": "1"}), \
                mock.patch.object(s, "dune", side_effect=RuntimeError("Dune POST /uploads -> HTTP 409: exists")), \
                mock.patch.object(s, "write_step_summary") as w:
            self.assertFalse(s.append_history({"synced_at": "2026-11-24T06:20:00Z"}))
        self.assertIn("--rebuild-history", w.call_args.args[0])

    def test_rebuild_sorts_and_refuses_empty(self):
        self.assertRaises(RuntimeError, s.rebuild_history, self.dir)
        os.makedirs(os.path.join(self.dir, "2026", "11"))
        for t in ("2026-11-25T06:20:00Z", "2026-11-24T06:20:00Z"):
            with open(os.path.join(self.dir, "2026", "11", t.replace(":", "") + ".json"), "w") as f:
                json.dump({"synced_at": t}, f)
        with mock.patch.object(s, "replace_table", return_value="dune.ns.t") as rep, \
                mock.patch.object(s, "dune") as d, mock.patch.object(s, "save_dune_state"):
            self.assertEqual(s.rebuild_history(self.dir), ("dune.ns.t", 2))
        d.assert_called_once_with("DELETE", f"/uploads/{s.NS}/vanta_daily_history")  # after reading the files
        rows = rep.call_args.args[3]
        self.assertEqual([r["synced_at"] for r in rows], ["2026-11-24T06:20:00Z", "2026-11-25T06:20:00Z"])
        self.assertEqual(set(rows[0]), {c["name"] for c in s.HISTORY_SCHEMA})  # old files: missing columns -> NULL
        self.assertIsNone(rows[0]["funded_traders"])
        self.assertIsNone(rows[0]["conviction_alpha"])
        self.assertIsNone(rows[0]["locked_usd"])


class DuneTarget(_Base):
    def tearDown(self):
        s.read_dune_target()

    def test_dotenv_overrides_shell(self):
        body = 'DUNE_NAMESPACE="other_ns"\nDUNE_PRIVATE=1\n'
        with mock.patch.dict(s.os.environ, {"DUNE_NAMESPACE": "from_shell", "DUNE_PRIVATE": "0"}), \
                mock.patch.object(s.os.path, "exists", return_value=True), \
                mock.patch("builtins.open", mock.mock_open(read_data=body)):
            s.load_dotenv()
            self.assertEqual(s.NS, "other_ns")
            self.assertIs(s.PRIVATE, True)

    def test_no_file_rereads_shell(self):
        with mock.patch.dict(s.os.environ, {"DUNE_NAMESPACE": "shell_ns", "DUNE_PRIVATE": "0"}), \
                mock.patch.object(s.os.path, "exists", return_value=False):
            s.load_dotenv()
            self.assertEqual(s.NS, "shell_ns")
            self.assertIs(s.PRIVATE, False)


DAY = s.DAY_MS


def order(uuid, t, value):
    return {"order_uuid": uuid, "processed_ms": t, "value": value}


class Network(_Base):
    END = 100 * DAY
    ELIM = {"eliminations": [{"hotkey": "5A_1", "bucket_at_elimination": "SUBACCOUNT_FUNDED"}]}

    def summary(self, env, fetch):
        fd, path = tempfile.mkstemp()
        os.close(fd)
        try:
            env = dict(env, GITHUB_STEP_SUMMARY=path)
            with mock.patch.dict(s.os.environ, env, clear=True):
                fetch()
            with open(path, encoding="utf-8") as f:
                return f.read()
        finally:
            os.remove(path)

    def positions(self):
        return {"5A_1": {"positions": [{"orders": [order("a", self.END, 100.0), order("b", self.END - 29 * DAY, -50.0)]}]},
                "5B": {"positions": [{"orders": [order("c", self.END - 31 * DAY, 1000.0)]},     # outside window
                                     {"orders": [order("a", self.END, 100.0)]}]},              # duplicate uuid
                "5C_2": {"positions": []}}

    def test_traders_and_volume(self):
        coll = {"data": {"5A_1": [], "5A_2": [], "5B": [], "5C_7": []}}
        r = s.network_snapshot(coll, self.positions(), self.END + DAY)[0]
        self.assertEqual(r["total_traders"], 3)              # subaccounts only (hotkey contains '_')
        self.assertEqual(r["volume_30d_usd"], 150.0)         # |value|, deduped, 30 days ending at newest order
        self.assertEqual(r["data_lag_hours"], 24.0)
        self.assertEqual(r["volume_window_end"], "1970-04-11T00:00:00Z")

    def test_funded_traders(self):
        F, P = "SUBACCOUNT_FUNDED", "PRO_CHALLENGE_FROM_STANDARD"
        coll = {"data": {
            "5A_1": [{"account_size": 1}, {"miner_bucket": F}],          # funded now
            "5A_2": [{"miner_bucket": P}],                                # funded, moved on to the larger-account track
            "5A_3": [{"miner_bucket": "SUBACCOUNT_CHALLENGE"}],           # still in evaluation
            "5A_4": [{"miner_bucket": F}],                                # funded now AND in eliminations: counted once
            "5B": [{"miner_bucket": F}],                                  # not a subaccount
            "5A_5": None}}                                                # malformed record list
        elim = {"eliminations": [
            {"hotkey": "5A_4", "bucket_at_elimination": F},
            {"hotkey": "5C_1", "bucket_at_elimination": F},              # funded, then eliminated
            {"hotkey": "5C_2", "bucket_at_elimination": P},              # same, then eliminated
            {"hotkey": "5C_3", "bucket_at_elimination": "SUBACCOUNT_CHALLENGE"},  # failed the evaluation
            {"hotkey": "5C_4", "bucket_at_elimination": "PRO_CHALLENGE_TRANSITION"},  # funded, then eliminated
            {"hotkey": "5C_5", "bucket_at_elimination": "PRO_CHALLENGE_DIRECT"},  # never funded
            {"hotkey": "5D", "bucket_at_elimination": F},                # not a subaccount
            {"bucket_at_elimination": F}]}                               # no hotkey
        self.assertEqual(s.funded_traders(coll, elim), 6)                # 5A_1, 5A_2, 5A_4, 5C_1, 5C_2, 5C_4

    def test_empty_eliminations_skips(self):
        now = int(s.time.time() * 1000)
        coll = {"data": {"5A_1": [{"miner_bucket": "SUBACCOUNT_FUNDED"}]}}
        pos = {"5A_1": {"positions": [{"orders": [order("a", now, 10.0)]}]}}
        self.assertEqual(s.network_snapshot(coll, pos, now, {"eliminations": []})[0]["funded_traders"], 0)
        def fetch():
            with mock.patch.object(s, "validator", side_effect=[coll, {"eliminations": []}, pos]):
                self.assertIsNone(s.fetch_network_snapshot())  # would undercount (~140 instead of ~700): skip
        self.assertIn("validator API returned empty data", self.summary({"VALIDATOR_API_KEY": "k"}, fetch))

    def test_malformed_orders_ignored(self):
        pos = {"5A_1": {"positions": [{"orders": [order("a", self.END, 10.0), {"value": 99.0}, {"order_uuid": "x", "value": 5}]}]}}
        self.assertEqual(s.network_snapshot({"data": {"5A_1": []}}, pos, self.END)[0]["volume_30d_usd"], 10.0)

    def test_stale_data_skips(self):
        stale = {"5A_1": {"positions": [{"orders": [order("a", 1, 10.0)]}]}}
        def fetch():
            with mock.patch.object(s, "validator", side_effect=[{"data": {"5A_1": []}}, self.ELIM, stale]):
                self.assertIsNone(s.fetch_network_snapshot())
        text = self.summary({"VALIDATOR_API_KEY": "k"}, fetch)
        self.assertIn("validator data is stale", text)

    def test_no_key_skips(self):
        def fetch():
            with mock.patch.object(s, "validator") as v:
                self.assertIsNone(s.fetch_network_snapshot())
            v.assert_not_called()
        text = self.summary({}, fetch)
        self.assertIn("VALIDATOR_API_KEY is not set", text)
        self.assertIn("vanta_network_snapshot", text)

    def test_api_failure_skips(self):
        def fetch():
            with mock.patch.object(s, "validator", side_effect=RuntimeError("503")):
                self.assertIsNone(s.fetch_network_snapshot())
        text = self.summary({"VALIDATOR_API_KEY": "k"}, fetch)
        self.assertIn("validator API failed: 503", text)

    def test_empty_data_skips(self):
        def fetch():
            with mock.patch.object(s, "validator", side_effect=[{"data": {}}, {"eliminations": []}, {}]):
                self.assertIsNone(s.fetch_network_snapshot())
        text = self.summary({"VALIDATOR_API_KEY": "k"}, fetch)
        self.assertIn("validator API returned empty data", text)

    def test_summary_missing_or_unwritable_does_not_fail(self):
        with mock.patch.dict(s.os.environ, {}, clear=True), mock.patch.object(s, "validator") as v:
            self.assertIsNone(s.fetch_network_snapshot())
        v.assert_not_called()
        with mock.patch.dict(s.os.environ, {"GITHUB_STEP_SUMMARY": os.path.join(tempfile.gettempdir(), "no-such-dir", "summary.md")}, clear=True), \
                mock.patch.object(s, "validator") as v:
            self.assertIsNone(s.fetch_network_snapshot())
        v.assert_not_called()

    def test_skip_also_goes_to_alerts_file(self):
        d = tempfile.mkdtemp()
        alerts = os.path.join(d, "alerts.md")
        with mock.patch.dict(s.os.environ, {"ALERTS_FILE": alerts}, clear=True):
            s.write_step_summary("validator API failed: boom")
        with open(alerts) as f:
            self.assertIn("validator API failed: boom", f.read())
        shutil.rmtree(d)

    def test_warn_only_summary_omits_not_updated_line(self):
        d = tempfile.mkdtemp()
        alerts = os.path.join(d, "alerts.md")
        with mock.patch.dict(s.os.environ, {"ALERTS_FILE": alerts}, clear=True):
            s.write_step_summary("feed is 49h old", heading="Stale upstream feed(s)", table="freshness", not_updated=False)
        with open(alerts) as f:
            txt = f.read()
        self.assertIn("Stale upstream feed(s)", txt)
        self.assertIn("Reason: feed is 49h old", txt)
        self.assertNotIn("was not updated", txt)
        shutil.rmtree(d)

    def test_rebuild_history_cli_validation_and_env(self):
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}, clear=True), \
                mock.patch.object(s, "load_dotenv"), \
                mock.patch.object(s.sys, "argv", ["sync_dune.py", "--rebuild-history"]):
            self.assertEqual(s.main(), 2)
        with mock.patch.dict(s.os.environ, {"DUNE_API_KEY": "k"}, clear=True), \
                mock.patch.object(s, "load_dotenv"), \
                mock.patch.object(s, "rebuild_history", return_value=("dune.ns.vanta_daily_history", 3)) as rb, \
                mock.patch.object(s.sys, "argv", ["sync_dune.py", "--rebuild-history", "/tmp/hist"]):
            self.assertEqual(s.main(), 0)
            rb.assert_called_once_with("/tmp/hist")

    def test_good_fetch_writes_no_summary(self):
        now = int(s.time.time() * 1000)
        coll = {"data": {"5A_1": []}}
        pos = {"5A_1": {"positions": [{"orders": [order("a", now, 10.0)]}]}}
        def fetch():
            with mock.patch.object(s, "validator", side_effect=[coll, self.ELIM, pos]) as v:
                r = s.fetch_network_snapshot()[0]
                self.assertEqual((r["total_traders"], r["funded_traders"]), (1, 1))
            self.assertEqual(v.call_args_list[1].args, ("/eliminations",))
        self.assertEqual(self.summary({"VALIDATOR_API_KEY": "k"}, fetch), "")

    def test_validator_retries_5xx_not_4xx(self):
        with mock.patch.dict(s.os.environ, {"VALIDATOR_API_KEY": "k"}), mock.patch.object(s.time, "sleep"):
            with mock.patch.object(s.requests, "get", side_effect=[Resp(503), Resp(200, {"ok": 1})]) as g:
                self.assertEqual(s.validator("/x"), {"ok": 1})
            self.assertEqual(g.call_count, 2)
            with mock.patch.object(s.requests, "get", return_value=Resp(403)) as g:
                self.assertRaises(RuntimeError, s.validator, "/x")
            self.assertEqual(g.call_count, 1)


class OptionalUpload(_Base):
    def test_skips_empty_and_survives_upload_error(self):
        calls = []

        def fake(name, rows):
            calls.append(name)
            if name == "bad":
                raise RuntimeError("HTTP 429")
            return "dune.ns." + name

        with mock.patch.object(s, "publish", side_effect=fake), mock.patch.object(s, "write_step_summary") as w:
            out = s.optional_upload("X", [("empty", []), ("bad", [{"a": 1}]), ("ok", [{"a": 1}])])
        self.assertEqual(calls, ["bad", "ok"])  # empty table never cleared
        self.assertEqual(out, ["dune.ns.ok"])
        w.assert_called_once()


class RawLanding(_Base):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.addCleanup(s._raw.update, {"dir": None, "n": 0})

    def files(self):
        return sorted(os.listdir(self.d)) if os.path.isdir(self.d) else []

    def test_off_by_default(self):
        s._raw.update(dir=None, n=0)
        s.raw_save("taostats", "https://x/v1/a", {}, {"data": []})
        self.assertEqual(s._raw["n"], 0)

    def test_taostats_response_saved_untouched_without_key(self):
        s._raw.update(dir=self.d, n=0)
        body = {"data": [{"price": "0.03"}], "pagination": {}}
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "SECRET"}), mock.patch.object(s, "MIN_GAP", 0), \
                mock.patch.object(s.requests, "get", return_value=Resp(200, body)):
            s.taostats("/api/subnet/pools/v1", {"netuid": 8})
        [f] = self.files()
        self.assertTrue(f.startswith("001_taostats_api_subnet_pools_v1"))
        with gzip.open(os.path.join(self.d, f), "rt") as fh:
            raw = fh.read()
        env = json.loads(raw)
        self.assertEqual(env["body"], body)
        self.assertEqual(env["params"], {"netuid": 8})
        self.assertNotIn("SECRET", raw)

    def test_positions_skipped(self):
        s._raw.update(dir=self.d, n=0)
        s.raw_save("validator", "https://v/miner-positions", {"tier": 0}, {"big": 1})
        s.raw_save("validator", "https://v/collateral/", None, {"ok": 1})
        self.assertEqual(len(self.files()), 1)

    def test_write_error_never_raises(self):
        s._raw.update(dir="/dev/null/nope", n=0)
        s.raw_save("vanta", "https://x/verify.json", None, "{}")  # no exception

    def test_csv_body_gets_its_own_file(self):
        s._raw.update(dir=self.d, n=0)
        s.raw_save("vanta", "https://x/verify/payouts.csv", None, "a,b\r\n1,2\r\n")
        self.assertEqual(self.files(), ["001_vanta_verify_payouts_csv.csv.gz", "001_vanta_verify_payouts_csv.json.gz"])
        with gzip.open(os.path.join(self.d, "001_vanta_verify_payouts_csv.csv.gz"), "rt", newline="") as fh:
            self.assertEqual(fh.read(), "a,b\r\n1,2\r\n")  # byte-for-byte
        with gzip.open(os.path.join(self.d, "001_vanta_verify_payouts_csv.json.gz"), "rt") as fh:
            env = json.load(fh)
        self.assertEqual(env["body_file"], "001_vanta_verify_payouts_csv.csv.gz")
        self.assertIsNone(env["body"])

    def test_verify_json_stored_parsed(self):
        s._raw.update(dir=self.d, n=0)
        r = Resp(200); r.text = '{"ok": true}'
        with mock.patch.object(s.requests, "get", return_value=r):
            s.verify_get("https://x/verify.json")
        [f] = self.files()
        with gzip.open(os.path.join(self.d, f), "rt") as fh:
            self.assertEqual(json.load(fh)["body"], {"ok": True})

    def test_derived_network_row_saved(self):
        s._raw.update(dir=self.d, n=0)
        s.raw_save("derived", "derived://vanta_network_snapshot", None, [{"total_traders": 5}])
        self.assertEqual(self.files(), ["001_derived_vanta_network_snapshot.json.gz"])


class NoRawLeak(_Base):
    def test_main_does_not_leave_saving_on_or_write_repo_raw_out(self):
        self.assertEqual(s.RAW_OUT, _TMP_RAW)
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", side_effect=RuntimeError("stop")):
            s.main()
        self.assertTrue(s._raw["dir"].startswith(_TMP_RAW))


class RunName(_Base):
    def test_ci_tag_and_local_default(self):
        with mock.patch.dict(s.os.environ, {"RAW_RUN_ID": "gh123-2"}):
            self.assertRegex(s.raw_run_name(), r"^\d{8}T\d{6}Z_gh123-2$")
        with mock.patch.dict(s.os.environ, {}, clear=True):
            self.assertTrue(s.raw_run_name().endswith("_local"))
        with mock.patch.dict(s.os.environ, {"RAW_RUN_ID": "../x y"}):
            self.assertTrue(s.raw_run_name().endswith("_x-y"))  # path-safe

    def test_envelope_carries_run(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d)
        s._raw.update(dir=d, n=0, run="20261124T000000Z_gh1-1")
        s.raw_save("taostats", "https://x/v1/price", {}, {"data": []})
        with gzip.open(os.path.join(d, os.listdir(d)[0]), "rt") as fh:
            self.assertEqual(json.load(fh)["run"], "20261124T000000Z_gh1-1")


class Sanity(_Base):
    """Day-on-day and cross-source checks that run before any Dune clear."""
    GOOD = {"payout_rows": 353, "onchain_paid_usd": 1_002_961.0, "paid_to_date_usd": 1_220_582.0, "traders_paid": 175,
            "verifiable_rewards": 353, "burns_rows": 4612, "outflows_rows": 427, "buyback_rows": 177,
            "pool_history_rows": 651, "reserve_alpha": 29_337.9, "treasury_tao": 39_389.0, "alpha_price_tao": 0.037,
            "tao_usd": 184.0, "conviction_alpha": 990_000.0, "eval_net_usd": 596_512.74, "eval_sales": 2462}

    def cur(self, **kw):
        return {**self.GOOD, **kw}

    def test_same_or_growing_numbers_pass(self):
        self.assertEqual(s.sanity_check(self.cur(), self.GOOD), [])
        self.assertEqual(s.sanity_check(self.cur(payout_rows=354, verifiable_rewards=354, burns_rows=4700,
                                                 reserve_alpha=20_000.0, tao_usd=250.0), self.GOOD), [])

    def test_ledger_going_down_fails(self):
        for k, v in (("payout_rows", 352), ("traders_paid", 174), ("onchain_paid_usd", 1_002_950.0),
                     ("paid_to_date_usd", 1_000_000.0)):
            with self.subTest(k):
                kw = {k: v, "verifiable_rewards": 352} if k == "payout_rows" else {k: v}
                self.assertTrue(any(k in r and "went down" in r for r in s.sanity_check(self.cur(**kw), self.GOOD)))

    def test_usd_rounding_is_tolerated(self):
        self.assertEqual(s.sanity_check(self.cur(onchain_paid_usd=1_002_960.5), self.GOOD), [])

    def test_append_feed_drop(self):
        self.assertEqual(s.sanity_check(self.cur(burns_rows=4570), self.GOOD), [])  # -0.9%: re-indexing
        bad = s.sanity_check(self.cur(burns_rows=4500, outflows_rows=0), self.GOOD)
        self.assertEqual(len(bad), 2)
        self.assertIn("burns_rows dropped", bad[0])

    def test_big_moves_fail(self):
        for k, f in (("reserve_alpha", 0.3), ("treasury_tao", 1.7), ("alpha_price_tao", 1000), ("tao_usd", 0.001)):
            with self.subTest(k):
                bad = s.sanity_check(self.cur(**{k: self.GOOD[k] * f}), self.GOOD)
                self.assertTrue(bad and k in bad[0] and "moved" in bad[0], bad)

    def test_conviction_move_is_separate_from_the_abort(self):
        moved = self.cur(conviction_alpha=self.GOOD["conviction_alpha"] * 0.3)
        self.assertEqual(s.sanity_check(moved, self.GOOD), [])  # does not abort the sync
        self.assertIn("conviction_alpha moved", s.conviction_move(moved, self.GOOD))
        self.assertIsNone(s.conviction_move(self.cur(), self.GOOD))
        self.assertIsNone(s.conviction_move(self.cur(conviction_alpha=None), self.GOOD))

    def test_conviction_history_check_is_separate_from_the_abort(self):
        last = {**self.GOOD, "conviction_history_rows": 146}
        dropped = self.cur(conviction_history_rows=100)
        self.assertEqual(s.sanity_check(dropped, last), [])  # does not abort the sync
        self.assertIn("conviction_history_rows dropped", s.conviction_history_check(dropped, last))
        self.assertIsNone(s.conviction_history_check(self.cur(conviction_history_rows=146), last))
        self.assertIsNone(s.conviction_history_check(self.cur(conviction_history_rows=None), last))
        self.assertIsNone(s.conviction_history_check(dropped, None))

    def test_cross_source_checks_run_without_baseline(self):
        self.assertEqual(s.sanity_check(self.cur(), None), [])
        self.assertIn("verifiable", s.sanity_check(self.cur(payout_rows=200), None)[0])  # truncated CSV
        # Excluded subaccounts are still in verify.json's verifiable_rewards, so they count toward the match.
        self.assertEqual(s.sanity_check(self.cur(payout_rows=349, excluded_payout_rows=4), None), [])
        self.assertIn("verifiable", s.sanity_check(self.cur(payout_rows=300, excluded_payout_rows=4), None)[0])
        self.assertIn("exceed", s.sanity_check(self.cur(onchain_paid_usd=2_000_000.0), None)[0])

    def test_missing_values_are_not_checked(self):
        self.assertEqual(s.sanity_check(self.cur(traders_paid=None, tao_usd=None, verifiable_rewards=None),
                                        {**self.GOOD, "alpha_price_tao": None}), [])

    def test_eval_sales_check(self):
        ok = ([{"usd": 596_000.0}, {"usd": 512.74}], [], [{"net_usd": 596_512.74, "sales": 2462}])
        self.assertEqual(s.eval_sales_check(ok, self.GOOD), [])
        self.assertEqual(s.eval_sales_check(ok, None), [])
        off = ([{"usd": 1.0}], [], [{"net_usd": 596_512.74, "sales": 2462}])
        self.assertIn("sum to", s.eval_sales_check(off, None)[0])
        down = ([{"usd": 500_000.0}], [], [{"net_usd": 500_000.0, "sales": 2000}])
        self.assertEqual(len(s.eval_sales_check(down, self.GOOD)), 2)
        one_less = ([{"usd": 596_512.74}], [], [{"net_usd": 596_512.74, "sales": 2461}])
        bad = s.eval_sales_check(one_less, self.GOOD)
        self.assertEqual(len(bad), 1)
        self.assertIn("eval_sales went down", bad[0])
        rounding = ([{"usd": 596_512.24}], [], [{"net_usd": 596_512.24, "sales": 2462}])
        self.assertEqual(s.eval_sales_check(rounding, self.GOOD), [])

    def test_baseline_roundtrip_keeps_last_values_for_skipped_fields(self):
        self.assertIsNone(s.load_baseline())  # missing file: checks skipped, no error
        s.save_baseline(self.GOOD, self.cur(payout_rows=360, eval_net_usd=None, eval_sales=None))
        b = s.load_baseline()
        self.assertEqual((b["payout_rows"], b["eval_net_usd"]), (360, 596_512.74))
        self.assertIn("saved_at", b)
        with open(s.BASELINE, "w") as f:
            f.write("{not json")
        self.assertIsNone(s.load_baseline())

    def test_load_baseline_alerts_when_missing_or_corrupt(self):
        alerts = os.path.join(os.path.dirname(s.BASELINE), "alerts.md")
        with mock.patch.dict(s.os.environ, {"ALERTS_FILE": alerts}):
            self.assertIsNone(s.load_baseline(alert=True))
            with open(alerts) as f:
                self.assertIn("Sanity baseline missing", f.read())
            with open(s.BASELINE, "w") as f:
                f.write("{bad json")
            self.assertIsNone(s.load_baseline(alert=True))
            with open(alerts) as f:
                self.assertIn("Sanity baseline unreadable", f.read())

    def test_freshness_warnings(self):
        import calendar
        import time as _time
        now = calendar.timegm(_time.strptime("2026-12-16T06:45:00", "%Y-%m-%dT%H:%M:%S"))
        fresh_hist = [{"ts": "2026-12-15T00:00:00Z"}]
        fresh_conv = [{"ts": "2026-12-15T00:00:00Z"}]
        fresh_eval = ([], [], [{"as_of": "2026-12-16T06:00:00Z"}])
        self.assertEqual(s.freshness_warnings(fresh_hist, fresh_conv, fresh_eval, now=now), [])

        stale_hist = [{"ts": "2026-12-12T00:00:00Z"}]
        stale_conv = [{"ts": "2026-12-10T00:00:00Z"}]
        stale_eval = ([], [], [{"as_of": "2026-12-13T06:00:00Z"}])
        warns = s.freshness_warnings(stale_hist, stale_conv, stale_eval, now=now)
        self.assertEqual(len(warns), 3)
        self.assertTrue(any("vanta_eval_sales_totals" in w for w in warns))
        self.assertTrue(any("taostats_sn8_pool_history" in w for w in warns))
        self.assertTrue(any("vanta_conviction_history" in w for w in warns))


class SanityMain(_Base):
    """main(): a failed check never touches Dune; a good run writes the baseline; the override continues."""
    ROWS = [{"ts": "t", "block_number": 1}]

    def run_main(self, env=None, payouts=None, eval_sales=None, conviction=None):
        rows = self.ROWS
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k", **(env or {})}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot", return_value=[{"alpha_price_tao": 0.04}]), \
                mock.patch.object(s, "fetch_pool_history", return_value=rows), \
                mock.patch.object(s, "fetch_burns", return_value=rows), \
                mock.patch.object(s, "fetch_vanta_payouts", return_value=payouts or [{"amount_usd": 1.0, "ts": "t"}]), \
                mock.patch.object(s, "fetch_payout_totals", return_value=[{"paid_to_date_usd": 10.0}]), \
                mock.patch.object(s, "fetch_outflows", return_value=rows), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=rows), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "total_usd": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "fetch_conviction", return_value=conviction or [{"alpha_locked": 1.0}]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_network_snapshot", return_value=None), \
                mock.patch.object(s, "fetch_hl_vault", return_value=None), \
                mock.patch.object(s, "fetch_eval_sales", return_value=eval_sales), \
                mock.patch.object(s, "append_history"), \
                mock.patch.object(s, "replace_table", return_value="dune.ns.t") as rep:
            return s.main(), rep

    def test_good_run_writes_baseline_then_shrunk_ledger_aborts_before_dune(self):
        code, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(s.load_baseline()["payout_rows"], 1)
        two = [{"amount_usd": 1.0, "ts": "t"}, {"amount_usd": 2.0, "ts": "u"}]
        self.assertEqual(self.run_main(payouts=two)[0], 0)
        code, rep = self.run_main()  # 2 -> 1 payout rows
        self.assertEqual(code, 1)
        rep.assert_not_called()
        self.assertEqual(s.load_baseline()["payout_rows"], 2)  # an aborted run never moves the baseline

    def test_override_continues_and_resets_baseline(self):
        self.run_main(payouts=[{"amount_usd": 1.0, "ts": "t"}, {"amount_usd": 2.0, "ts": "u"}])
        code, rep = self.run_main(env={"SANITY_OVERRIDE": "1"})
        self.assertEqual(code, 0)
        self.assertEqual(rep.call_count, 10)
        self.assertEqual(s.load_baseline()["payout_rows"], 1)

    def test_big_conviction_move_skips_only_that_table(self):
        s.save_baseline({}, {"conviction_alpha": 100.0})
        code, rep = self.run_main(conviction=[{"alpha_locked": 10.0, "locked_usd": 1.0}])
        self.assertEqual(code, 0)
        self.assertNotIn("vanta_conviction_snapshot", [c.args[0] for c in rep.call_args_list])
        self.assertEqual(s.load_baseline()["conviction_alpha"], 100.0)  # rejected number is not the new baseline
        code, rep = self.run_main(env={"SANITY_OVERRIDE": "1"}, conviction=[{"alpha_locked": 10.0, "locked_usd": 1.0}])
        self.assertEqual(code, 0)
        self.assertIn("vanta_conviction_snapshot", [c.args[0] for c in rep.call_args_list])
        self.assertEqual(s.load_baseline()["conviction_alpha"], 10.0)

    def test_bad_eval_sales_skip_only_their_tables(self):
        bad = ([{"day": "d", "usd": 1.0}], [{"size_usd": 1}], [{"net_usd": 5.0, "sales": 1}])
        code, rep = self.run_main(eval_sales=bad)
        self.assertEqual(code, 0)
        self.assertEqual(rep.call_count, 10)
        self.assertNotIn("vanta_eval_sales_totals", [c.args[0] for c in rep.call_args_list])
        self.assertNotIn("eval_net_usd", s.load_baseline())


class ReplaceTable(_Base):
    """Change detection: unchanged tables cost 0 Dune calls; known tables skip the create call."""
    SCHEMA = [s.col("a", s.I)]

    def calls(self, rows, side_effect=None, **kw):
        ok = lambda m, path, **k: {"rows_written": len(rows)} if path.endswith("/insert") else {}  # noqa: E731
        with mock.patch.object(s, "dune", side_effect=side_effect or ok) as d:
            s.replace_table("t", "desc", self.SCHEMA, rows, **kw)
        return [c.args[1].rsplit("/", 1)[-1] for c in d.call_args_list]

    def test_first_upload_then_unchanged_then_changed(self):
        self.assertEqual(self.calls([{"a": 1}]), ["uploads", "clear", "insert"])
        self.assertEqual(self.calls([{"a": 1}]), [])                   # identical rows: skipped
        self.assertEqual(self.calls([{"a": 1}, {"a": 2}]), ["clear", "insert"])  # changed, known table: no create
        self.assertEqual(self.calls([{"a": 1}, {"a": 2}], force=True), ["clear", "insert"])
        with open(os.path.join(s.SHADOW_OUT, "t.ndjson")) as f:
            self.assertEqual(f.read(), '{"a": 1}\n{"a": 2}')

    def test_full_flag_forces_upload(self):
        self.calls([{"a": 1}])
        s._dune_state["force"] = True
        self.assertEqual(self.calls([{"a": 1}]), ["clear", "insert"])

    def test_table_deleted_on_dune_is_recreated(self):
        self.calls([{"a": 1}])
        seen = []

        def dune(m, path, **k):
            seen.append(path)
            if path.endswith("/clear") and seen.count(path) == 1:
                raise RuntimeError("Dune POST /clear -> HTTP 404: not found")
            return {"rows_written": 1} if path.endswith("/insert") else {}
        self.assertEqual(self.calls([{"a": 2}], side_effect=dune), ["clear", "uploads", "clear", "insert"])

    def test_failed_insert_never_marks_the_table_unchanged(self):
        self.calls([{"a": 1}])

        def dune(m, path, **k):
            if path.endswith("/insert"):
                raise RuntimeError("Dune POST insert -> HTTP 500")
            return {}
        with self.assertRaises(RuntimeError):
            self.calls([{"a": 2}], side_effect=dune)
        self.assertNotIn("t", s.load_dune_state())
        s._dune_state["tables"] = None  # next run reads the file again
        self.assertEqual(self.calls([{"a": 1}]), ["uploads", "clear", "insert"])  # even the old rows go up again

    def test_no_dune_makes_no_calls_but_writes_shadow(self):
        s._dune_state["dry"] = True
        self.assertEqual(self.calls([{"a": 5}]), [])
        self.assertTrue(os.path.exists(os.path.join(s.SHADOW_OUT, "t.ndjson")))
        self.assertFalse(os.path.exists(s.DUNE_STATE))

    def test_shadow_false_does_not_overwrite_shadow_file(self):
        os.makedirs(s.SHADOW_OUT, exist_ok=True)
        path = os.path.join(s.SHADOW_OUT, "t.ndjson")
        with open(path, "w") as f:
            f.write('{"a": 999}')
        self.assertEqual(self.calls([{"a": 1}], shadow=False), ["uploads", "clear", "insert"])
        with open(path) as f:
            self.assertEqual(f.read(), '{"a": 999}')


class ParallelRaw(_Base):
    def test_raw_numbers_unique_across_threads(self):
        import threading
        s._raw.update(dir=tempfile.mkdtemp(dir=_TMP_RAW), n=0, run="r")
        ts_ = [threading.Thread(target=lambda i=i: [s.raw_save("x", f"https://h/p{i}_{j}", {}, {}) for j in range(25)])
               for i in range(4)]
        [t.start() for t in ts_]
        [t.join() for t in ts_]
        nums = sorted(int(f[:3]) for f in os.listdir(s._raw["dir"]))
        self.assertEqual(nums, list(range(1, 101)))


class DbtTables(_Base):
    """DBT_TABLES: the sync writes the shadow file but leaves the upload to dbt/scripts/upload_marts.py."""
    def test_parse(self):
        with mock.patch.dict(s.os.environ, {"DBT_TABLES": " treasury_reserve, vanta_payouts ,"}):
            self.assertEqual(s.dbt_tables(), {"treasury_reserve", "vanta_payouts"})
        with mock.patch.dict(s.os.environ, {"DBT_TABLES": ""}):
            self.assertEqual(s.dbt_tables(), set())
        with mock.patch.dict(s.os.environ, {"DBT_TABLES": "treasury, vanta_payouts"}), self.assertRaises(ValueError):
            s.dbt_tables()

    def test_every_uploaded_table_has_a_spec(self):
        self.assertEqual(len(s.TABLES), 17)
        for name, (desc, schema) in s.TABLES.items():
            self.assertTrue(desc and schema, name)

    def test_dbt_table_writes_shadow_but_no_upload(self):
        s._dune_state["dbt"] = {"treasury_reserve"}
        with mock.patch.object(s, "replace_table", return_value="x") as rep:
            s.publish("treasury_reserve", [{"total_tao": 1.0}])
            s.publish("vanta_payouts", [{"amount_usd": 1.0}])
        self.assertEqual([c.args[0] for c in rep.call_args_list], ["vanta_payouts"])
        with open(os.path.join(s.SHADOW_OUT, "treasury_reserve.ndjson")) as f:
            self.assertEqual(json.loads(f.read()), {"total_tao": 1.0})

    def test_unknown_name_exits_2_before_any_fetch(self):
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k", "DUNE_API_KEY": "k", "DBT_TABLES": "nope"}), \
                mock.patch.object(s, "load_dotenv"), mock.patch.object(s, "setup_logging"), \
                mock.patch.object(s, "fetch_snapshot") as f:
            self.assertEqual(s.main(), 2)
        f.assert_not_called()


class ConvictionHistory(_Base):
    def test_filters_treasury_dedupes_and_sorts(self):
        raw = [
            {"timestamp": "2026-11-14T23:59:48.000Z", "block_number": 9500000, "coldkey": s.TREASURY,
             "hotkey": s.TREASURY, "amount_locked": "990000000000000", "amount_tao": "36000000000000",
             "conviction": "990000000000000", "perpetual": True, "is_owner_hotkey": True, "is_owner_coldkey": True},
            {"timestamp": "2026-07-21T23:59:48.000Z", "block_number": 8673529, "coldkey": s.TREASURY,
             "hotkey": s.TREASURY, "amount_locked": "600000000000000", "amount_tao": "17045500800000",
             "conviction": "600000000000000", "perpetual": True, "is_owner_hotkey": True, "is_owner_coldkey": True},
            {"timestamp": "2026-07-21T23:59:48.000Z", "block_number": 8673529, "coldkey": s.TREASURY,
             "hotkey": s.TREASURY, "amount_locked": "600000000000000", "amount_tao": "17045500800000",
             "conviction": "600000000000000", "perpetual": True, "is_owner_hotkey": True, "is_owner_coldkey": True},
            {"timestamp": "2026-07-22T23:59:48.000Z", "block_number": 8680729, "coldkey": "5OtherColdkey",
             "hotkey": s.TREASURY, "amount_locked": "10000000000000", "amount_tao": "300000000000",
             "conviction": "10000000000000", "perpetual": False, "is_owner_hotkey": True, "is_owner_coldkey": False},
        ]
        with mock.patch.object(s, "paged", return_value=raw) as p:
            out = s.fetch_conviction_history()
        self.assertEqual(p.call_args.args, ("/v1/subnets/conviction/history",
                                            {"netuid": 8, "coldkey": s.TREASURY, "order_dir": "asc"}))
        self.assertEqual([r["block_number"] for r in out], [8673529, 9500000])
        self.assertEqual([r["alpha_locked"] for r in out], [600000.0, 990000.0])
        self.assertEqual(out[0]["perpetual"], 1)

    def test_conviction_history_rows_skips_on_error_or_empty(self):
        with mock.patch.object(s, "fetch_conviction_history", side_effect=RuntimeError("503")), \
                mock.patch.object(s, "write_step_summary") as ws:
            self.assertEqual(s.conviction_history_rows(), [])
        ws.assert_called_once()
        with mock.patch.object(s, "fetch_conviction_history", return_value=[]), \
                mock.patch.object(s, "write_step_summary") as ws:
            self.assertEqual(s.conviction_history_rows(), [])
        ws.assert_called_once()


class ExtractOnly(_Base):
    def test_extract_only_fetches_without_dune_or_baseline(self):
        with mock.patch.dict(s.os.environ, {"TAOSTATS_API_KEY": "k"}, clear=True), \
                mock.patch.object(s, "load_dotenv"), \
                mock.patch.object(s.sys, "argv", ["sync_dune.py", "--extract-only"]), \
                mock.patch.object(s, "fetch_snapshot", return_value=[{"ts": "t", "alpha_price_tao": 1.0}]), \
                mock.patch.object(s, "fetch_pool_history", return_value=[{"ts": "t"}]), \
                mock.patch.object(s, "fetch_burns", return_value=[{"ts": "t"}]), \
                mock.patch.object(s, "fetch_outflows", return_value=[{"ts": "t"}]), \
                mock.patch.object(s, "fetch_reserve", return_value=[{"alpha_balance": 1.0, "total_usd": 1.0, "tao_usd": 1.0}]), \
                mock.patch.object(s, "fetch_buyback", return_value=[{"ts": "t"}]), \
                mock.patch.object(s, "fetch_treasury", return_value=[{"total_tao": 1.0, "tao_usd": 200.0}]), \
                mock.patch.object(s, "conviction_rows", return_value=[]), \
                mock.patch.object(s, "conviction_history_rows", return_value=[]), \
                mock.patch.object(s, "fetch_other_apis", return_value=([{"ts": "t", "amount_usd": 1.0}], [{"paid_to_date_usd": 1.0}], None, None, None)), \
                mock.patch.object(s, "fetch_sn8_txs", return_value={}) as ftx, \
                mock.patch.object(s, "publish") as pub, \
                mock.patch.object(s, "append_history") as hist, \
                mock.patch.object(s, "save_baseline") as base:
            self.assertEqual(s.main(), 0)
        ftx.assert_called_once()
        pub.assert_not_called()
        hist.assert_not_called()
        base.assert_not_called()


if __name__ == "__main__":
    unittest.main()
