"""Offline tests for dune/publish.py (the dune CLI is mocked; no API calls). Run: python3 -m unittest -v test_publish"""
import json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "dune"))
import publish as p  # noqa: E402


class Publish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False).name
        os.remove(self.tmp)
        self.calls = []
        n = iter(range(100, 200))

        def dune(*args, dry=False):
            self.calls.append(args[:2])
            return {"query_id": next(n)} if args[:2] == ("query", "create") else {"id": next(n), "url": "u"}
        self.p = [mock.patch.object(p, "IDS", self.tmp), mock.patch.object(p, "dune", dune),
                  mock.patch.object(p, "load_env"), mock.patch.dict(os.environ, {"DUNE_API_KEY": "k"})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        if os.path.exists(self.tmp):
            os.remove(self.tmp)

    def run_main(self, *argv):
        with mock.patch.object(sys, "argv", ["publish.py", *argv]), mock.patch("builtins.print"):
            p.main()

    def test_first_run_creates_everything_once(self):
        self.run_main()
        self.assertEqual(len(self.calls), 9)
        self.assertEqual(self.calls[-1], ("dashboard", "create"))
        ids = json.load(open(self.tmp))
        self.assertEqual(set(ids), {"kpis", "network", "top_payouts", "last_payouts", "dashboard_id", "dashboard_url"})

    def test_rerun_only_updates_sql(self):
        self.run_main()
        self.calls.clear()
        self.run_main()
        self.assertEqual(self.calls, [("query", "update")] * 4)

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

    def test_get_id(self):
        self.assertEqual(p.get_id({"query_id": 5}, "query_id", "id"), 5)
        self.assertEqual(p.get_id({"raw": "Created query 9168090"}, "id"), 9168090)
        with self.assertRaises(RuntimeError):
            p.get_id({"raw": "nope"}, "id")


if __name__ == "__main__":
    unittest.main()
