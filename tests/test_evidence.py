import json
import sqlite3
import unittest
from datetime import date

from careerkit import evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        evidence.install(self.db)

    def call(self, action, **payload):
        result = evidence.dispatch(self.db, action, payload)
        json.dumps(result)
        return result

    def add(self, **data):
        return self.call("fact.add", **{"claim": "Built stage sets", "source": "Log", **data})

    def ids(self, job_id=None):
        return [f["id"] for f in evidence.usable(self.db, job_id)]

    def test_caller_controls_transaction(self):
        self.db.execute("BEGIN")
        evidence.install(self.db)
        self.add(status="confirmed")
        self.db.rollback()
        self.assertEqual(self.call("fact.list"), [])

    def test_profile_is_not_evidence(self):
        self.assertEqual(self.call("profile.get"), {})
        self.call("profile.set", targets=["Scenic artist"], language="fr")
        self.call("profile.set", locations=["Lyon"], constraints=[])
        self.assertEqual(self.call("profile.get"), {
            "targets": ["Scenic artist"], "language": "fr", "locations": ["Lyon"],
            "constraints": [],
        })
        self.assertEqual(self.ids(), [])
        self.assertEqual(len(self.call("profile.interview")), 1)
        with self.assertRaises(ValueError):
            self.call("profile.set", targets=["Override"], locations="Lyon")
        self.assertEqual(self.call("profile.get")["targets"], ["Scenic artist"])

    def test_opt_in_and_revocation(self):
        fact = self.add(tags=["set design", "theatre"])
        self.assertEqual(fact["status"], "pending")
        self.assertFalse(fact["authorized"])
        self.assertEqual(self.ids(), [])
        self.call("fact.confirm", id=fact["id"], authorized=False)
        self.assertEqual(self.ids(), [])
        self.call("fact.confirm", id=fact["id"])
        self.assertEqual(self.call("fact.usable")[0]["tags"], fact["tags"])
        self.call("fact.dispute", id=fact["id"])
        self.assertEqual(self.ids(), [])

    def test_conflicting_sources_prompt_for_choice(self):
        group = self.call("fact.import", facts=[
            {"id": "a", "claim": "Started in 2016", "key": "stage.start", "source": "CV"},
            {"id": "b", "claim": "Started in 2017", "key": "stage.start", "source": "Log"},
        ])
        self.assertEqual([f["status"] for f in group], ["disputed", "disputed"])
        self.assertEqual(self.ids(), [])
        prompts = self.call("profile.interview")
        self.assertEqual(prompts[-1]["fact_ids"], ["a", "b"])
        self.call("fact.confirm", id="b")
        self.assertFalse(any("fact_ids" in p for p in self.call("profile.interview")))
        self.assertEqual(self.ids(), ["b"])
        self.call("fact.confirm", id="a")
        self.assertEqual(self.ids(), ["a"])
        self.add(key="stage.start", claim="Started in 2018", status="confirmed")
        self.assertEqual(self.ids(), [])

    def test_scope_override_does_not_leak(self):
        self.add(id="generic", key="availability", claim="Two weeks", status="confirmed")
        self.add(id="local", key="availability", claim="One week", scope="show-1")
        self.assertEqual(self.ids("show-1"), [])
        self.call("fact.confirm", id="local")
        self.assertEqual(self.ids("show-1"), ["local"])
        self.assertEqual(self.ids("show-2"), ["generic"])
        self.assertEqual(self.ids(), ["generic"])
        self.assertEqual(len(self.call("fact.list", scope="show-1")), 1)
        self.call("fact.expire", id="local")
        self.assertEqual(self.ids("show-1"), [])

    def test_expires_through_date_then_new_source_required(self):
        self.add(id="today", status="confirmed", expires=date.today().isoformat())
        self.add(id="old", expires="2000-01-01")
        self.assertEqual(self.ids(), ["today"])
        self.assertEqual(self.call("fact.list")[-1]["status"], "expired")
        with self.assertRaises(ValueError):
            self.call("fact.confirm", id="old")
        self.call("fact.expire", id="today")
        self.assertEqual(self.ids(), [])
        with self.assertRaises(ValueError):
            self.call("fact.confirm", id="today")

    def test_invalid_data_and_batch_rejected_before_write(self):
        for data in ({"tags": "bad"}, {"tags": [7]}, {"authorized": True}, {"scope": ""},
                     {"status": "unknown"}, {"source": "  "}, {"expires": "2025-02-29"},
                     {"expires": "20300102"}, {"status": "confirmed", "authorized": "no"},
                     {"expires": "2000-01-01", "status": "confirmed"}, {"unknown": True}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.add(**data)
        base = {"id": "a", "claim": "Led workshops", "source": "Interview"}
        for bad in (base, {}, {**base, "id": "b", "status": "confirmed"}):
            with self.assertRaises(ValueError):
                self.call("fact.import", facts=[base, bad])
        with self.assertRaises(ValueError):
            self.call("fact.confirm", id="missing")
        self.assertEqual(self.call("fact.list"), [])

    def test_render_only_authorized_profile_and_plaintext(self):
        self.call("profile.set", targets=["Scenic artist"])
        self.add(claim="Held private", status="confirmed", authorized=False)
        self.add(claim="For one job", status="confirmed", scope="show-1")
        self.add(claim="Unverified")
        self.add(claim="Designed sets\n\n# Heading", source="CV p. 1", status="confirmed")
        output = evidence.render(self.db)
        for text in ("Scenic artist", "Designed sets # Heading", "CV p. 1"):
            self.assertIn(text, output)
        for text in ("Held private", "For one job", "Unverified", "\n# Heading"):
            self.assertNotIn(text, output)
