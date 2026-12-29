"""Offline tests for dune/publish.py (the dune CLI is mocked; no API calls). Run: uv run python -m unittest -v test_publish"""
import json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "dune"))
import publish as p  # noqa: E402


class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False).name
        os.remove(self.tmp)
        self.calls, self.full = [], []
        self.live = None  # what `dashboard get` returns
        n = iter(range(100, 200))

        def dune(*args, dry=False):
            self.calls.append(args[:2])
            self.full.append(args)
            if args[:2] == ("dashboard", "get"):
                return self.live
            return {"query_id": next(n)} if args[:2] == ("query", "create") else {"id": next(n), "url": "u"}
        self.p = [mock.patch.object(p, "IDS", self.tmp),
                  mock.patch.object(p, "LAYOUT", self.tmp + ".layout"), mock.patch.object(p, "dune", dune),
                  mock.patch.object(p, "load_env"), mock.patch.dict(os.environ, {"DUNE_API_KEY": "k"})]
        for x in self.p:
            x.start()
        with open(self.tmp + ".layout", "w") as f:  # default: empty layout (all queries appended in order)
            json.dump({"text_widgets": [], "visualization_widgets": []}, f)

    def tearDown(self):
        for x in self.p:
            x.stop()
        for f in (self.tmp, self.tmp + ".layout"):
            if os.path.exists(f):
                os.remove(f)

    def run_main(self, *argv):
        with mock.patch.object(sys, "argv", ["publish.py", *argv]), mock.patch("builtins.print"):
            p.main()

    def test_first_run_creates_everything_once(self):
        self.run_main()
        self.assertEqual(len(self.calls), 53)  # +9 locks_burns (3 queries, 3 vizzes, 3 tiles); 2026-12-12: +3 sn8_payouts
        self.assertEqual(self.calls[-2:], [("dashboard", "create"), ("dashboard", "update")])
        ids = p.read_json(self.tmp)
        self.assertEqual(set(ids), {"kpis", "network", "top_payouts", "last_payouts", "dashboard_id", "dashboard_url",
                                    "tile_total_paid", "tile_total_paid_all", "tile_reserve", "tile_traders", "buyback",
                                    "tile_buyback_received", "tile_buyback_deployed_usd", "tile_volume", "tile_funded",
                                    "treasury", "tile_treasury", "conviction", "tile_conviction", "payouts_weekly",
                                    "hl_vault", "tile_hl_value", "tile_hl_pnl", "tile_hl_commission",
                                    "eval_sales", "eval_sales_weekly", "tile_eval_sales",
                                    "verify_payouts", "tile_verified", "sn8_payouts", "tile_sn8_verified",
                                    "locks_burns", "locks_burns_monthly", "burns_monthly",
                                    "tile_locked_burned", "tile_locked_burned_30d", "tile_pct_max_supply"})

    def test_tiles_are_counters_on_existing_queries(self):
        self.run_main()
        ids = p.read_json(self.tmp)
        tiles = [a for a in self.full if a[:2] == ("viz", "create") and "counter" in a]
        self.assertEqual(len(tiles), 19)
        got = {(a[a.index("--query-id") + 1], json.loads(a[a.index("--options") + 1])["counterColName"]) for a in tiles}
        self.assertEqual(got, {(str(ids["kpis"]["query_id"]), "total_usd"), (str(ids["kpis"]["query_id"]), "paid_all_rails_usd"), (str(ids["kpis"]["query_id"]), "reserve_usd"),
                               (str(ids["network"]["query_id"]), "total_traders"),
                               (str(ids["eval_sales"]["query_id"]), "net_usd"),
                               (str(ids["sn8_payouts"]["query_id"]), "verified_usd"),
                               (str(ids["network"]["query_id"]), "funded_traders"),
                               (str(ids["network"]["query_id"]), "volume_30d_usd_bn"),
                               (str(ids["buyback"]["query_id"]), "received_usd"),
                               (str(ids["buyback"]["query_id"]), "deployed_usd"),
                               (str(ids["treasury"]["query_id"]), "treasury_usd"),
                               (str(ids["conviction"]["query_id"]), "locked_usd"),
                               (str(ids["verify_payouts"]["query_id"]), "verified_usd"),
                               *((str(ids["hl_vault"]["query_id"]), c) for c in ("vault_value_usd", "pnl_all_time_usd", "leader_commission_pct")),
                               *((str(ids["locks_burns"]["query_id"]), c) for c in ("locked_and_burned_usd", "increase_30d_usd", "pct_of_max_supply"))})

    def test_labels_match_the_audit(self):
        kpis = next(q for q in p.QUERIES if q[0] == "kpis")
        titles = {c["name"]: c["title"] for c in kpis[3]["columns"]}
        self.assertEqual(titles["subaccounts_paid"], "Subaccounts paid")
        self.assertNotIn("Trader", titles["subaccounts_paid"])
        hl = next(q for q in p.QUERIES if q[0] == "hl_vault")
        self.assertNotIn("followers", [c["name"] for c in hl[3]["columns"]])
        self.assertFalse(any("Depositor" in c["title"] for c in hl[3]["columns"]))
        reserve = next(t for t in p.TILES if t[0] == "tile_reserve")
        self.assertIn("SN8", reserve[3]["counterLabel"])
        self.assertIn("USDC", reserve[3]["counterLabel"])
        paid = next(t for t in p.TILES if t[0] == "tile_total_paid")
        self.assertIn("2026-06-30", paid[3]["counterLabel"])

    def test_weekly_payouts_is_a_chart(self):
        self.run_main()
        created = {a[a.index("--name") + 1]: a[a.index("--type") + 1] for a in self.full if a[:2] == ("viz", "create")}
        self.assertEqual(created["Payouts per week (USD)"], "chart")
        self.assertEqual(created["Payouts"], "table")

    def test_new_tile_on_existing_query_rollout(self):
        """The funded-traders rollout on the live ids: `network --viz --dashboard` = 6 Dune calls."""
        self.run_main()
        ids = p.read_json(self.tmp)
        del ids["tile_funded"]
        p.write_json(self.tmp, ids)
        self.calls.clear()
        self.run_main("network", "--viz", "--dashboard")
        self.assertEqual(self.calls, [("query", "update"), ("viz", "update"), ("viz", "update"), ("viz", "create"),
                                      ("viz", "update"), ("dashboard", "update")])

    def test_tiles_only_run(self):
        self.run_main()
        self.calls.clear()
        self.run_main("tiles")
        self.assertEqual(self.calls, [])  # already created: nothing to do
        self.run_main("tiles", "--viz")
        self.assertEqual(self.calls, [("viz", "update")] * 19)

    def test_tiles_added_to_existing_ids(self):
        self.run_main()
        ids = p.read_json(self.tmp)
        for k in ("tile_total_paid", "tile_reserve", "tile_traders"):
            del ids[k]
        p.write_json(self.tmp, ids)
        self.calls.clear()
        self.run_main("tiles", "--dashboard")
        self.assertEqual(self.calls, [("viz", "create")] * 3 + [("dashboard", "update")])

    def test_real_layout_places_every_widget(self):
        layout = p.read_json(os.path.join(os.path.dirname(p.__file__), "dashboard.json"))
        ids = {k: {"query_id": 1, "viz_id": i} for i, k in enumerate([q[0] for q in p.QUERIES] + [t[0] for t in p.TILES])}
        _, viz = p.widgets(ids, layout)
        shown = set(ids) - p.DASHBOARD_TABLE_OMIT  # conviction's table viz is off the dashboard; its USD tile stays
        self.assertEqual(len(viz), len(shown))  # nothing appended: every shown query and tile has a position
        self.assertEqual({w["query"] for w in layout["visualization_widgets"]}, shown)

    def test_rerun_only_updates_sql(self):
        self.run_main()
        self.calls.clear()
        self.run_main()
        self.assertEqual(self.calls, [("query", "update")] * 16)

    def test_single_key_update(self):
        self.run_main()
        self.calls.clear()
        self.run_main("kpis")
        self.assertEqual(self.calls, [("query", "update")])

    def test_dashboard_update_sends_all_widgets(self):
        self.run_main()
        self.calls.clear()
        self.run_main("--dashboard", "none")  # no query key matches -> only the dashboard call
        self.assertEqual(self.calls, [("dashboard", "update")])

    def write_layout(self, layout):
        with open(self.tmp + ".layout", "w", encoding="utf-8") as f:
            json.dump(layout, f)

    def test_dashboard_update_keeps_text_widgets_and_positions(self):
        self.write_layout({"text_widgets": [{"text": "# Vanta Network", "position": {"row": 0, "col": 1, "size_x": 5, "size_y": 6}}],
                           "visualization_widgets": [{"query": "kpis", "position": {"row": 8, "col": 0, "size_x": 6, "size_y": 8}}]})
        self.run_main()
        self.full.clear()
        self.run_main("--dashboard", "none")
        args = self.full[0]
        text = json.loads(args[args.index("--text-widgets") + 1])
        viz = json.loads(args[args.index("--visualization-widgets") + 1])
        self.assertEqual(text[0]["text"], "# Vanta Network")
        self.assertEqual(viz[0]["position"]["row"], 8)
        self.assertEqual(len(viz), 34)  # queries missing from the layout are appended below; conviction's table viz is not
        self.assertTrue(all(w["position"]["row"] >= 16 for w in viz[1:]))

    def test_pull_dashboard_saves_live_layout(self):
        self.write_layout({"text_widgets": [], "visualization_widgets": []})
        self.run_main()
        ids = p.read_json(self.tmp)
        self.live = {"text_widgets": [{"widget_id": 1, "text": "# Edited on dune.com", "position": {"row": 0, "col": 0, "size_x": 6, "size_y": 2}}],
                     "visualization_widgets": [{"widget_id": 2, "visualization_id": ids["network"]["viz_id"],
                                                "position": {"row": 2, "col": 0, "size_x": 6, "size_y": 8}}]}
        self.calls.clear()
        self.run_main("--pull-dashboard", "none")
        self.assertEqual(self.calls, [("dashboard", "get")])
        saved = p.read_json(self.tmp + ".layout")
        self.assertEqual(saved["text_widgets"][0]["text"], "# Edited on dune.com")
        self.assertEqual(saved["visualization_widgets"], [{"query": "network", "position": self.live["visualization_widgets"][0]["position"]}])

    def test_get_id(self):
        self.assertEqual(p.get_id({"query_id": 5}, "query_id", "id"), 5)
        self.assertEqual(p.get_id({"raw": "Created query 9168090"}, "id"), 9168090)
        with self.assertRaises(RuntimeError):
            p.get_id({"raw": "nope"}, "id")

    def test_sql_columns_match_publish_viz_and_tiles(self):
        try:
            import sqlglot
        except ImportError:
            self.skipTest("sqlglot not installed")
        cols_by_key = {}
        for fname in sorted(f for f in os.listdir(p.HERE) if f.endswith(".sql")):
            key = fname[:-4]
            with open(os.path.join(p.HERE, fname), encoding="utf-8") as f:
                stmt = sqlglot.parse_one(f.read(), read="trino")
            cols_by_key[key] = {e.alias_or_name for e in stmt.expressions}
        for key, _, _, opts in p.QUERIES:
            sql_cols = cols_by_key[key]
            if "columns" in opts:
                self.assertEqual({c["name"] for c in opts["columns"]}, sql_cols, f"{key}: table viz columns drift")
            else:
                viz_cols = set(opts["columnMapping"]) | set(opts["seriesOptions"])
                self.assertTrue(viz_cols <= sql_cols, f"{key}: chart references missing SQL columns {viz_cols - sql_cols}")
        for tkey, qkey, _, opts in p.TILES:
            self.assertIn(opts["counterColName"], cols_by_key[qkey],
                          f"tile {tkey} references missing column {opts['counterColName']} in {qkey}.sql")

    def test_base_payout_wallets_present_in_sql(self):
        wallets = (
            "0xdfbe85153cefe647fd3dfcc1273d2c6c062c1ab3",
            "0x68f1e7e4f72fbb32b66e74a6f123a5acba2dbfa2",
        )
        for fname in ("kpis.sql", "verify_payouts.sql"):
            with open(os.path.join(p.HERE, fname), encoding="utf-8") as f:
                sql = f.read().lower()
            for w in wallets:
                self.assertIn(w, sql, f"{fname} missing Base payout wallet {w}")


if __name__ == "__main__":
    unittest.main()
