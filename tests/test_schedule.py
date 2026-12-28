from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from careerkit import schedule, store, workflow


OWNER = {"owner": "demo-desktop"}
CONFIG = {**OWNER, "timezone": "UTC", "times": ["08:30", "11:00", "17:30"],
          "window_minutes": 20, "daily_limit": 1}


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = store.connect(Path(temp.name), create=True)
        self.addCleanup(self.db.close)

    def call(self, action, at, payload=None):
        with patch.object(schedule, "now", return_value=at + ":00+00:00"):
            return schedule.dispatch(self.db, "schedule." + action,
                                     OWNER if payload is None else payload)

    def test_single_owner_and_opt_in(self):
        t = "2025-01-01T08:30"
        self.assertEqual(self.call("claim", t)["reason"], "disabled")
        self.assertFalse(self.call("configure", t, CONFIG)["claimed"])
        with self.assertRaises(ValueError):
            self.call("configure", t, CONFIG)
        for operation in ("disable", "claim"):
            with self.assertRaises(ValueError):
                self.call(operation, t, {"owner": "another"})
        self.assertEqual(self.call("status", t, {})["reason"], "due")
        self.assertTrue(self.call("claim", t)["claimed"])
        self.assertEqual(self.call("claim", t)["reason"], "duplicate")
        self.assertEqual(self.call("claim", "2025-01-01T11:10")["reason"], "daily_limit")
        self.call("disable", t)
        self.call("configure", t, CONFIG)
        self.assertEqual(self.call("claim", t)["reason"], "duplicate")
        self.assertTrue(self.call("claim", "2025-01-02T11:00")["claimed"])

    def test_pausing_clears_configuration_but_not_claims(self):
        t = "2025-02-10T11:10"
        self.call("configure", t, CONFIG)
        self.assertTrue(self.call("claim", t)["claimed"])
        workflow.policy(self.db, "policy.pause", {})
        self.assertEqual(self.call("claim", t)["reason"], "paused")
        with self.assertRaises(ValueError):
            self.call("configure", t, CONFIG)
        workflow.policy(self.db, "policy.resume", {"confirmed": True})
        self.assertEqual(self.call("claim", t)["reason"], "disabled")
        self.call("configure", t, CONFIG)
        self.assertEqual(self.call("claim", t)["reason"], "duplicate")

    def test_late_run_no_catch_up(self):
        self.call("configure", "2025-04-01T08:00", CONFIG)
        late = self.call("claim", "2025-04-01T08:50")
        self.assertFalse(late["claimed"])
        self.assertEqual(late["missed"], ["2025-04-01T08:30"])
        self.assertEqual(late["reason"], "outside_window")

    def test_invalid_windows(self):
        for invalid in ({"times": ["25:00"]}, {"times": ["09:00", "09:10"]},
                        {"times": ["23:59"]}, {"window_minutes": 0}, {"daily_limit": True},
                        {"timezone": "../bad"}, {"at": "2025-01-01T00:00"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.call("configure", "2025-04-01T08:00", {**CONFIG, **invalid})

    def test_dst_does_not_shift_or_replay(self):
        try:
            ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("No local timezone database")
        self.call("configure", "2025-03-08T00:00",
                  {**CONFIG, "timezone": "America/New_York", "times": ["01:30", "02:30"]})
        spring = self.call("claim", "2025-03-09T07:31")
        self.assertIn("2025-03-09T02:30", spring["missed"])
        self.assertFalse(spring["claimed"])
        self.assertTrue(self.call("claim", "2025-11-02T05:31")["claimed"])
        self.assertFalse(self.call("claim", "2025-11-02T06:31")["claimed"])
