"""Offline tests for dbt/scripts/upload_marts.py (no Dune, no duckdb). Run: uv run python -m unittest -v test_upload_marts"""
import datetime as dt
import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock

import sync_dune as s

_spec = importlib.util.spec_from_file_location("upload_marts", "dbt/scripts/upload_marts.py")
um = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(um)

_cs_spec = importlib.util.spec_from_file_location("check_schemas", "dbt/scripts/check_schemas.py")
cs = importlib.util.module_from_spec(_cs_spec)
_cs_spec.loader.exec_module(cs)


def run(table, shadow_rows=None, mart=None, mart_error=None, python_only=False, others=None):
    """upload() with an optional shadow file (+ other tables' shadow files); returns (source, rows sent or None)."""
    with tempfile.TemporaryDirectory() as d:
        for t, rows in {**(others or {}), **({table: shadow_rows} if shadow_rows is not None else {})}.items():
            with open(os.path.join(d, t + ".ndjson"), "w") as f:
                f.write("\n".join(json.dumps(r) for r in rows))
        with mock.patch.object(um, "read_mart", return_value=mart, side_effect=mart_error), \
                mock.patch.object(um, "summary"), mock.patch.object(s, "replace_table") as rep:
            src = um.upload(table, "db", d, python_only)
    return src, (rep.call_args.args[3] if rep.called else None)


class UploadMarts(unittest.TestCase):  # unittest needs one class; the tests themselves are plain checks
    def test_no_shadow_file_leaves_table_untouched(self):
        self.assertEqual(run("treasury_reserve", mart=[{"total_tao": 1.0}]), ("skipped", None))

    def test_mart_rows_are_uploaded(self):
        self.assertEqual(run("treasury_reserve", [{"total_tao": 1.0}], mart=[{"total_tao": 1.1}]),
                         ("mart", [{"total_tao": 1.1}]))

    def test_broken_or_empty_mart_falls_back_to_python_rows(self):
        py = [{"amount_usd": 5.0}]
        self.assertEqual(run("vanta_payouts", py, mart_error=RuntimeError("no table")), ("python", py))
        self.assertEqual(run("vanta_payouts", py, mart=[]), ("python", py))

    def test_mart_failing_sanity_falls_back_to_python_rows(self):
        py = [{"amount_usd": 5.0}, {"amount_usd": 7.0}]
        self.assertEqual(run("vanta_payouts", py, mart=[{"amount_usd": 5.0}]), ("python", py))  # a payout lost
        tr = [{"total_tao": 100.0}]
        self.assertEqual(run("treasury_reserve", tr, mart=[{"total_tao": 300.0}]), ("python", tr))  # +200%

    def test_conviction_mart_far_from_python_falls_back(self):
        py = [{"alpha_locked": 100.0}]
        self.assertEqual(run("vanta_conviction_snapshot", py, mart=[{"alpha_locked": 10.0}]), ("python", py))
        self.assertEqual(run("vanta_conviction_snapshot", py, mart=[{"alpha_locked": 120.0}]),
                         ("mart", [{"alpha_locked": 120.0}]))  # +20% is inside the ±60% band

    def test_mart_passing_sanity_is_uploaded(self):
        others = {"vanta_payouts": [{"amount_usd": 5.0}], "vanta_payout_totals": [{"paid_to_date_usd": 9.0}]}
        self.assertEqual(run("treasury_reserve", [{"total_tao": 100.0}], mart=[{"total_tao": 101.0}], others=others),
                         ("mart", [{"total_tao": 101.0}]))

    def test_failed_dbt_build_uploads_python_rows(self):
        py = [{"total_tao": 1.0}]
        self.assertEqual(run("treasury_reserve", py, mart=[{"total_tao": 1.0}], python_only=True), ("python", py))

    def test_multi_row_snapshot_mart_falls_back_to_python_rows(self):
        py = [{"total_tao": 100.0}]
        self.assertEqual(run("treasury_reserve", py, mart=[{"total_tao": 100.0}, {"total_tao": 100.0}]), ("python", py))

    def test_replace_table_called_with_shadow_false(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "treasury_reserve.ndjson"), "w") as f:
                f.write(json.dumps({"total_tao": 100.0}))
            with mock.patch.object(um, "read_mart", return_value=[{"total_tao": 100.0}]), \
                    mock.patch.object(um, "summary"), mock.patch.object(s, "replace_table") as rep:
                um.upload("treasury_reserve", "db", d)
            self.assertIs(rep.call_args.kwargs.get("shadow"), False)

    def test_unrelated_mart_failure_does_not_block_healthy_mart(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "manifest.json"), "w") as f:
                json.dump({"nodes": {
                    "model.vanta.treasury_reserve": {"name": "treasury_reserve"},
                    "model.vanta.vanta_conviction_snapshot": {"name": "vanta_conviction_snapshot"},
                    "test.vanta.positive_conviction": {
                        "name": "positive_vanta_conviction_snapshot_alpha_locked",
                        "depends_on": {"nodes": ["model.vanta.vanta_conviction_snapshot"]},
                    },
                }}, f)
            with open(os.path.join(td, "run_results.json"), "w") as f:
                json.dump({"results": [
                    {"unique_id": "model.vanta.treasury_reserve", "status": "success"},
                    {"unique_id": "model.vanta.vanta_conviction_snapshot", "status": "error"},
                    {"unique_id": "test.vanta.positive_conviction", "status": "fail"},
                ]}, f)
            py_only, failures = um.resolve_build_failures(td, build_failed=True)
            self.assertFalse(py_only)
            self.assertNotIn("treasury_reserve", failures)
            self.assertIn("vanta_conviction_snapshot", failures)
            with tempfile.TemporaryDirectory() as sd:
                py = [{"total_tao": 100.0}]
                mart = [{"total_tao": 101.0}]
                with open(os.path.join(sd, "treasury_reserve.ndjson"), "w") as f:
                    f.write(json.dumps(py[0]))
                with mock.patch.object(um, "read_mart", return_value=mart), \
                        mock.patch.object(um, "summary"), mock.patch.object(s, "replace_table") as rep:
                    src = um.upload("treasury_reserve", "db", sd, python_only=py_only,
                                    dbt_failed_reasons=failures.get("treasury_reserve"))
                self.assertEqual((src, rep.call_args.args[3]), ("mart", mart))

    def test_failing_test_on_mart_forces_only_that_mart_to_python(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "manifest.json"), "w") as f:
                json.dump({"nodes": {
                    "model.vanta.treasury_reserve": {"name": "treasury_reserve"},
                    "test.vanta.positive_treasury": {
                        "name": "positive_treasury_reserve_total_tao",
                        "depends_on": {"nodes": ["model.vanta.treasury_reserve"]},
                    },
                }}, f)
            with open(os.path.join(td, "run_results.json"), "w") as f:
                json.dump({"results": [
                    {"unique_id": "model.vanta.treasury_reserve", "status": "success"},
                    {"unique_id": "test.vanta.positive_treasury", "status": "fail"},
                ]}, f)
            py_only, failures = um.resolve_build_failures(td, build_failed=True)
            self.assertFalse(py_only)
            self.assertEqual(failures["treasury_reserve"], ["test fail: positive_treasury_reserve_total_tao"])
            with tempfile.TemporaryDirectory() as sd:
                py = [{"total_tao": 100.0}]
                with open(os.path.join(sd, "treasury_reserve.ndjson"), "w") as f:
                    f.write(json.dumps(py[0]))
                with mock.patch.object(um, "read_mart", return_value=[{"total_tao": 101.0}]), \
                        mock.patch.object(um, "summary"), mock.patch.object(s, "replace_table") as rep:
                    src = um.upload("treasury_reserve", "db", sd, python_only=py_only,
                                    dbt_failed_reasons=failures.get("treasury_reserve"))
                self.assertEqual((src, rep.call_args.args[3]), ("python", py))

    def test_missing_or_corrupt_run_results_with_build_failed_falls_back_all(self):
        with tempfile.TemporaryDirectory() as td:
            py_only, failures = um.resolve_build_failures(td, build_failed=True)
            self.assertTrue(py_only)
            self.assertEqual(failures, {})
            with open(os.path.join(td, "run_results.json"), "w") as f:
                f.write("{not valid json")
            with open(os.path.join(td, "manifest.json"), "w") as f:
                f.write("{}")
            py_only2, _ = um.resolve_build_failures(td, build_failed=True)
            self.assertTrue(py_only2)

    def test_read_mart_real_duckdb_integration(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("duckdb not installed")
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "test.duckdb")
            con = duckdb.connect(db)
            try:
                con.execute("create schema gold")
                con.execute("create table gold.sample (b decimal(18, 2), a timestamp, extra varchar)")
                con.execute("insert into gold.sample values (12.50, timestamp '2026-12-12 06:00:00', 'ignored')")
            finally:
                con.close()
            schema = [{"name": "a"}, {"name": "b"}]
            rows = um.read_mart(db, "sample", schema)
            self.assertEqual(rows, [{"a": "2026-12-12T06:00:00Z", "b": 12.5}])

    def test_timestamps_formatted_like_the_sync(self):
        self.assertEqual(um.to_json(dt.datetime(2026, 11, 28, 6, 17, 1)), "2026-11-28T06:17:01Z")
        tz_plus2 = dt.timezone(dt.timedelta(hours=2))
        self.assertEqual(um.to_json(dt.datetime(2026, 11, 28, 8, 17, 1, tzinfo=tz_plus2)), "2026-11-28T06:17:01Z")

    def test_conviction_history_gate_catches_truncated_mart(self):
        with tempfile.TemporaryDirectory() as d:
            py_rows = [{"block_number": i} for i in range(100)]
            with open(os.path.join(d, "vanta_conviction_history.ndjson"), "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(r) for r in py_rows))
            self.assertEqual(um.gate("vanta_conviction_history", py_rows, d), [])
            bad = um.gate("vanta_conviction_history", py_rows[:50], d)
            self.assertTrue(bad and "conviction_history_rows dropped" in bad[0], bad)

    def test_every_table_has_headline_gate(self):
        self.assertEqual(set(um.HEADLINES), set(s.TABLES))

    def test_extra_marts_gated(self):
        with tempfile.TemporaryDirectory() as d:
            fixtures = {
                "vanta_eval_sales_totals": [{"net_usd": 750_000.0, "sales": 2900}],
                "vanta_eval_sales_daily": [{"usd": 1000.0} for _ in range(10)],
                "vanta_eval_sales_by_size": [{"usd": 5000.0}, {"usd": 5000.0}],
                "vanta_sn8_payout_verification": [{"status": "verified"} for _ in range(20)],
                "hl_vault_snapshot": [{"account_value_usd": 85_000.0}],
                "vanta_network_snapshot": [{"total_traders": 6000, "funded_traders": 500, "volume_30d_usd": 2e9}],
            }
            for t, rows in fixtures.items():
                with open(os.path.join(d, f"{t}.ndjson"), "w", encoding="utf-8") as f:
                    f.write("\n".join(json.dumps(r) for r in rows))
                self.assertEqual(um.gate(t, rows, d), [])

            self.assertTrue(um.gate("vanta_eval_sales_totals", [{"net_usd": 700_000.0, "sales": 2900}], d))
            self.assertTrue(um.gate("vanta_eval_sales_totals", [{"net_usd": 750_000.0, "sales": 2800}], d))
            self.assertTrue(um.gate("vanta_eval_sales_daily", [{"usd": 1000.0} for _ in range(5)], d))
            self.assertTrue(um.gate("vanta_eval_sales_by_size", [{"usd": 5000.0}], d))
            self.assertTrue(um.gate("vanta_sn8_payout_verification", [{"status": "verified"} for _ in range(10)], d))
            self.assertTrue(um.gate("hl_vault_snapshot", [{"account_value_usd": 10_000.0}], d))
            self.assertTrue(um.gate("vanta_network_snapshot",
                                    [{"total_traders": 1000, "funded_traders": 500, "volume_30d_usd": 2e9}], d))
            self.assertTrue(um.gate("vanta_network_snapshot",
                                    [{"total_traders": 6000, "funded_traders": 50, "volume_30d_usd": 2e9}], d))

    def test_payouts_gate_accounts_for_excluded_subaccounts(self):
        with tempfile.TemporaryDirectory() as d:
            # 100 verifiable rewards = 90 trader payouts + 10 excluded (to_vanta_wallet) -> >5% excluded
            payouts = [{"amount_usd": 100.0} for _ in range(90)]
            totals = [{"paid_to_date_usd": 15_000.0, "traders_paid": 80, "verifiable_rewards": 100}]
            sn8_verify = [{"status": "to_vanta_wallet"} for _ in range(10)] + [{"status": "verified"} for _ in range(5)]
            for name, rows in (("vanta_payouts", payouts), ("vanta_payout_totals", totals),
                               ("vanta_sn8_payout_verification", sn8_verify)):
                with open(os.path.join(d, f"{name}.ndjson"), "w", encoding="utf-8") as f:
                    f.write("\n".join(json.dumps(r) for r in rows))
            self.assertEqual(um.gate("vanta_payouts", payouts, d), [])


class SchemaParity(unittest.TestCase):
    def test_check_db_passes_and_catches_drift(self):
        import duckdb
        tables = {
            "demo_mart": ("desc", [
                {"name": "ts", "type": "timestamp", "nullable": False},
                {"name": "val", "type": "double", "nullable": True},
            ]),
        }
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "t.duckdb")
            con = duckdb.connect(db)
            con.execute("create schema gold")
            con.execute("create table gold.demo_mart (ts timestamp, val double)")
            con.close()
            self.assertEqual(cs.check_db(db, tables=tables), [])

            # Wrong type
            con = duckdb.connect(db)
            con.execute("drop table gold.demo_mart")
            con.execute("create table gold.demo_mart (ts timestamp, val varchar)")
            con.close()
            errs = cs.check_db(db, tables=tables)
            self.assertEqual(len(errs), 1)
            self.assertIn("retyped=", errs[0])

            # Missing column
            con = duckdb.connect(db)
            con.execute("drop table gold.demo_mart")
            con.execute("create table gold.demo_mart (ts timestamp)")
            con.close()
            errs = cs.check_db(db, tables=tables)
            self.assertEqual(len(errs), 1)
            self.assertIn("missing=['val']", errs[0])

            # Missing table
            errs = cs.check_db(db, tables={"no_such_mart": ("desc", [])})
            self.assertEqual(len(errs), 1)
            self.assertIn("missing or unreadable mart", errs[0])

    def test_check_shadow_list_matches_tables(self):
        self.assertEqual(cs.check_shadow_list(), [])
        errs = cs.check_shadow_list(tables={"a": (), "b": ()}, shadow_tables=["a"])
        self.assertEqual(len(errs), 1)
        self.assertIn("missing=['b']", errs[0])

    def test_mart_hashes_is_deterministic_and_detects_change(self):
        import duckdb
        tables = {"demo_mart": ("desc", [])}
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "t.duckdb")
            con = duckdb.connect(db)
            con.execute("create schema gold")
            con.execute("create table gold.demo_mart (id int, val double)")
            con.execute("insert into gold.demo_mart values (1, 10.5), (2, 20.0)")
            con.close()
            h1 = cs.mart_hashes(db, tables=tables)
            # Re-insert in reverse order -> hash stays identical
            con = duckdb.connect(db)
            con.execute("delete from gold.demo_mart")
            con.execute("insert into gold.demo_mart values (2, 20.0), (1, 10.5)")
            con.close()
            self.assertEqual(cs.mart_hashes(db, tables=tables), h1)
            # Mutate a value -> hash changes
            con = duckdb.connect(db)
            con.execute("update gold.demo_mart set val = 99.0 where id = 1")
            con.close()
            self.assertNotEqual(cs.mart_hashes(db, tables=tables), h1)

    def test_dbt_project_vars_match_sync_dune_constants(self):
        import yaml
        proj_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dbt", "dbt_project.yml")
        with open(proj_path, encoding="utf-8") as f:
            dbt_vars = yaml.safe_load(f)["vars"]
        self.assertEqual(dbt_vars["netuid"], s.NETUID)
        self.assertEqual(dbt_vars["max_validator_lag_h"], s.MAX_VALIDATOR_LAG_H)
        self.assertEqual(dbt_vars["payouts_since"], s.PAYOUTS_SINCE)
        self.assertEqual(set(dbt_vars["excluded_payout_subaccounts"]), set(s.EXCLUDED_PAYOUT_SUBACCOUNTS))
        self.assertEqual(dbt_vars["reserve"], s.RESERVE)
        self.assertEqual(dbt_vars["buyback"], s.BUYBACK)
        self.assertEqual(dbt_vars["treasury"], s.TREASURY)
        self.assertEqual(set(dbt_vars["internal_wallets"]), set(s.INTERNAL))


class StandalonePipeline(unittest.TestCase):
    def test_aborts_before_dune_when_core_mart_failed_in_dbt(self):
        with tempfile.TemporaryDirectory() as d:
            manifest = {"nodes": {"model.vanta.vanta_payouts": {"name": "vanta_payouts"}}}
            run_results = {"results": [{"unique_id": "model.vanta.vanta_payouts", "status": "error"}]}
            with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest, f)
            with open(os.path.join(d, "run_results.json"), "w", encoding="utf-8") as f:
                json.dump(run_results, f)
            with mock.patch.object(s, "replace_table") as rep, \
                    mock.patch.object(s, "write_step_summary") as ws:
                rc = um.run_standalone(os.path.join(d, "missing.duckdb"), d, dry=True, build_failed=True)
            self.assertEqual(rc, 1)
            rep.assert_not_called()
            ws.assert_called_once()

    def test_aborts_before_dune_when_artifacts_missing_on_build_failure(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(s, "replace_table") as rep, \
                    mock.patch.object(s, "write_step_summary") as ws:
                rc = um.run_standalone(os.path.join(d, "missing.duckdb"), d, dry=True, build_failed=True)
            self.assertEqual(rc, 1)
            rep.assert_not_called()
            ws.assert_called_once()

    def test_real_duckdb_standalone_dry_run_and_sanity_abort(self):
        db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dbt", "dev.duckdb")
        if not os.path.exists(db):
            self.skipTest("dbt/dev.duckdb not built yet")
        with tempfile.TemporaryDirectory() as d:
            # Clean dry run against real fixture-built gold marts (no baseline yet)
            with mock.patch.object(s, "BASELINE", os.path.join(d, "last_good.json")), \
                    mock.patch.object(s, "replace_table") as rep, \
                    mock.patch.object(s, "append_history") as hist, \
                    mock.patch.object(s, "save_baseline") as base, \
                    mock.patch.object(s, "write_step_summary"):
                rc = um.run_standalone(db, d, dry=True, build_failed=False)
            self.assertEqual(rc, 0)
            self.assertGreaterEqual(rep.call_count, len(um.CORE_TABLES))
            hist.assert_not_called()
            base.assert_not_called()

            # Baseline with a much higher payout count -> sanity check aborts before touching Dune
            with open(os.path.join(d, "last_good.json"), "w", encoding="utf-8") as f:
                json.dump({"payout_rows": 999999, "onchain_paid_usd": 1e9}, f)
            with mock.patch.object(s, "BASELINE", os.path.join(d, "last_good.json")), \
                    mock.patch.object(s, "replace_table") as rep, \
                    mock.patch.object(s, "write_step_summary") as ws:
                rc = um.run_standalone(db, d, dry=False, build_failed=False)
            self.assertEqual(rc, 1)
            rep.assert_not_called()
            ws.assert_called()


if __name__ == "__main__":
    unittest.main()
