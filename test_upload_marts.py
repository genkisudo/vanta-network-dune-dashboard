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

    def test_timestamps_formatted_like_the_sync(self):
        self.assertEqual(um.to_json(dt.datetime(2026, 11, 28, 6, 17, 1)), "2026-11-28T06:17:01Z")


if __name__ == "__main__":
    unittest.main()
