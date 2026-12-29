"""Offline failure injection for durable batch handling."""

import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import httpx2
from client import Client
from tests_step3 import batch_client, reqs


class BatchSafety(unittest.TestCase):
    def setUp(self):
        self.client, self.root = batch_client()
        self.addCleanup(self.client.close)
        self.api = self.client.api.messages.batches
        self.directory = self.client.cache_dir / "pending_batches"

    def submit(self):
        return self.client.call_batch("s", reqs([1, 2]), poll_s=0)

    def test_crash_before_or_after_acceptance_stops_rebuy(self):
        for accepted in (False, True):
            create = self.api.create

            def interrupted(requests):
                self.assertGreater(self.client.spent(), 0)
                if accepted:
                    create(requests)
                raise KeyboardInterrupt

            with patch.object(self.api, "create", interrupted), self.assertRaises(KeyboardInterrupt):
                self.submit()
            with self.assertRaisesRegex(RuntimeError, "Console"):
                self.submit()
            with self.assertRaisesRegex(RuntimeError, "batch mode"):
                self.client.call("s", 1, "claude-haiku-5-5", "p1")
            self.assertEqual(self.api.created, int(accepted))
            # Simulate a console reconciliation in the disposable fixture.
            (f,) = self.directory.glob("*.json")
            self.assertIsNone(json.loads(f.read_text())["batch_id"])
            f.unlink()

    def test_overload_stops_without_duplicate(self):
        overloaded = RuntimeError("overloaded")
        overloaded.status_code = 529
        overloaded.request_id = "req_test"
        with patch.object(self.api, "create", side_effect=overloaded) as create:
            with self.assertRaisesRegex(RuntimeError, "529.*req_test"):
                self.submit()
            self.assertEqual(create.call_count, 1)
        (pending,) = self.directory.glob("*.json")
        intent = json.loads(pending.read_text())
        self.assertEqual(intent["request_count"], 2)
        self.assertTrue(intent["started_utc"])
        self.assertIsNone(intent["batch_id"])

    def test_batch_id_survives_save_failure_in_diagnostic(self):
        from storage import write_json

        def fail_after_create(path, data):
            if data["batch_id"]:
                raise OSError("disk full")
            write_json(path, data)

        with patch("client.write_json", fail_after_create):
            with self.assertRaisesRegex(RuntimeError, "accepted as b1"):
                self.submit()
        with self.assertRaisesRegex(RuntimeError, "Console"):
            self.submit()
        self.assertEqual(self.api.created, 1)

    def test_read_timeout_stops_with_reservation(self):
        with patch.object(self.api, "create", side_effect=httpx2.ReadTimeout("lost")) as create:
            with self.assertRaisesRegex(RuntimeError, "Console"):
                self.submit()
            self.assertEqual(create.call_count, 1)
        self.assertGreater(self.client.spent(), 0)

    def test_only_known_rejections_are_safe(self):
        lost = RuntimeError()
        lost.__cause__ = httpx2.ConnectTimeout("before send")
        throttled = RuntimeError()
        throttled.status_code = 429
        refused = RuntimeError()
        refused.status_code = 400
        with patch.object(self.api, "create", side_effect=[lost, throttled, refused]) as create:
            with self.assertRaisesRegex(RuntimeError, "400"):
                self.submit()
            self.assertEqual(create.call_count, 3)
        self.assertEqual(self.client.spent(), 0)

    def test_missing_duplicate_foreign_ids_hold_reservation(self):
        results = self.api.results
        for problem in ("missing", "duplicate", "foreign"):

            def malformed(bid):
                a, b = results(bid)
                return {"missing": [a], "duplicate": [a, a], "foreign": [a, NS(custom_id="other")]}[problem]

            with patch.object(self.api, "results", malformed), self.assertRaisesRegex(RuntimeError, "IDs"):
                self.submit()
            self.assertEqual(len(list(self.directory.glob("*.json"))), 1)
        self.submit()
        self.assertEqual(self.api.created, 1)

    def test_resume_same_label_different_key(self):
        self.api.crash_once = True
        with self.assertRaises(KeyboardInterrupt):
            self.submit()
        self.client.close()
        with Client(cache_dir=self.root, api=self.client.api) as client:
            changed = reqs([1], prompt="changed")
            results = client.call_batch("s", changed, poll_s=0)
            self.assertEqual(self.api.created, 2)
            self.assertTrue(results["1"].key.startswith(self.api.batches["b2"][0][0]))
            self.assertEqual(len(client.ledger.read_text().splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
