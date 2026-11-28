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


def run(table, shadow_rows=None, mart=None, mart_error=None):
    """upload() with an optional shadow file; returns (source, rows sent to Dune or None)."""
    d = tempfile.mkdtemp()
    if shadow_rows is not None:
        with open(os.path.join(d, table + ".ndjson"), "w") as f:
            f.write("\n".join(json.dumps(r) for r in shadow_rows))
    with mock.patch.object(um, "read_mart", return_value=mart, side_effect=mart_error), \
            mock.patch.object(um, "summary"), mock.patch.object(s, "replace_table") as rep:
        src = um.upload(table, "db", d)
    return src, (rep.call_args.args[3] if rep.called else None)


class UploadMarts(unittest.TestCase):  # unittest needs one class; the tests themselves are plain checks
    def test_no_shadow_file_leaves_table_untouched(self):
        self.assertEqual(run("treasury_reserve", mart=[{"total_tao": 1.0}]), ("skipped", None))

    def test_mart_rows_are_uploaded(self):
        self.assertEqual(run("treasury_reserve", [{"total_tao": 1.0}], mart=[{"total_tao": 2.0}]),
                         ("mart", [{"total_tao": 2.0}]))

    def test_broken_or_empty_mart_falls_back_to_python_rows(self):
        py = [{"amount_usd": 5.0}]
        self.assertEqual(run("vanta_payouts", py, mart_error=RuntimeError("no table")), ("python", py))
        self.assertEqual(run("vanta_payouts", py, mart=[]), ("python", py))

    def test_timestamps_formatted_like_the_sync(self):
        self.assertEqual(um.to_json(dt.datetime(2026, 11, 28, 6, 17, 1)), "2026-11-28T06:17:01Z")


if __name__ == "__main__":
    unittest.main()
