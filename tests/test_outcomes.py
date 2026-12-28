import csv
import io
import json
import sqlite3
import unittest

from careerkit import discovery, evidence, outcomes, store


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        for sql in store.TABLES:
            self.db.execute(sql)
        evidence.install(self.db)
        discovery.install(self.db)
        for key, company in (("one", "Stage Workshop"), ("two", "@untrusted, \ntext")):
            discovery.dispatch(self.db, "job.add", {
                "id": key, "title": "Scenic artist", "company": company,
                "url": f"https://example.invalid/job/{key}",
            })
        self.db.execute("""
            INSERT INTO attempts(job_id,package,state,route,sent_at)
            VALUES('one','package-1','unknown','manual','2024-01-01T03:00:00+00:00')
        """)

    def record(self, **fields):
        payload = {"job_id": "one", "kind": "submitted", "ref": "portal:1",
                   "detail": "Employer portal confirmed application received",
                   "verified": True, "stamp": "2024-01-02"}
        return outcomes.dispatch(self.db, "outcome.record", {**payload, **fields})

    def report(self):
        return outcomes.dispatch(self.db, "outcome.report", {})

    def test_unknown_requires_positive_receipt(self):
        for invalid in ({"verified": 1}, {"detail": "Thank you for your interest"},
                        {"stamp": "2024-01-01T04:00:00+02:00"},
                        {"stamp": "2024-01-01T09:00:00"},
                        {"detail": "No application received"}, {"detail": "Click submit"},
                        {"kind": "interview", "detail": "Your application is under review"},
                        {"kind": "interview", "detail": "Interview invitation pending"},
                        {"kind": "interview", "detail": "If shortlisted, interview scheduled"},
                        {"kind": "declined", "detail": "Application received"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.record(**invalid)
        self.assertEqual(self.report()["unknown"], 1)
        self.assertIsNone(self.report()["interview_rate"])
        self.assertEqual(self.record()["state"], "submitted")
        self.assertTrue(self.record()["duplicate"])
        with self.assertRaises(ValueError):
            self.record(detail="Application submitted")
        self.assertEqual(self.report()["unknown"], 0)

    def test_no_regression_milestones_preserved_and_distinct(self):
        self.record(source="Guild", version="portfolio-a")
        self.record(kind="interview", ref="round:2", detail="Interview scheduled",
                    stamp="2024-01-07")
        self.record(kind="declined", ref="no", detail="Application declined",
                    stamp="2024-01-09")
        for kind, ref, detail, stamp in (
            ("shortlisted", "list", "Candidate shortlisted", "2024-01-03"),
            ("interview", "round:1", "Invited to an interview", "2024-01-04"),
            ("submitted", "copy", "Application received", "2024-01-02"),
        ):
            self.assertEqual(self.record(kind=kind, ref=ref, detail=detail, stamp=stamp)["state"],
                             "declined")
        with self.assertRaises(ValueError):
            self.record(kind="hired", ref="hire", detail="Candidate hired", stamp="2024-01-10")
        history = outcomes.dispatch(self.db, "outcome.history", {"job_id": "one"})
        self.assertEqual([v["stamp"] for v in history if v["kind"] == "interview"],
                         ["2024-01-04", "2024-01-07"])
        before = self.db.total_changes
        report = self.report()
        self.assertEqual(report["current_states"], {"declined": 1})
        self.assertEqual(report["milestones"]["interview"], 1)
        self.assertEqual(report["by_source"]["Guild"]["interview_rate"], 1.0)
        self.assertEqual(report["by_version"]["portfolio-a"]["applications"], 1)
        self.assertEqual(report["by_role"]["Scenic artist"]["milestones"]["declined"], 1)
        self.assertEqual(self.db.total_changes, before)

    def test_external_no_synthetic_cv_or_submission(self):
        for fields in ({}, {"external": True}, {"source": "Referral"}):
            with self.assertRaises(ValueError):
                self.record(job_id="two", **fields)
        self.record(job_id="two", external=True, source="Referral", kind="interview",
                    ref="past", detail="Interview invitation received")
        row = self.db.execute("SELECT * FROM attempts WHERE job_id='two'").fetchone()
        self.assertIsNone(row["package"])
        self.assertIsNone(row["sent_at"])
        self.assertEqual(self.report()["milestones"]["submitted"], 0)
        self.assertEqual(self.report()["by_version"]["unknown"]["applications"], 1)
        self.assertEqual(self.report()["interview_rate"], 1.0)

    def test_tracker_round_trip_and_formula_guard(self):
        self.record(job_id="two", external=True, source="\ufeff  =1+1", version="＋total",
                    detail="Application received\nReference: \"one, two\"")
        table = list(csv.DictReader(io.StringIO(outcomes.tracker(self.db), newline="")))
        row = table[1]
        self.assertEqual(row["company"], "'@untrusted, \ntext")
        self.assertEqual(row["version"], "'＋total")
        self.assertTrue(row["source"].startswith("'"))
        self.assertEqual(row["package"], "")
        events = json.loads(row["events_json"])
        self.assertEqual(events[0]["evidence"], 'Application received\nReference: "one, two"')
        self.assertEqual(table[0]["state"], "unknown")

    def test_locked_identity_source_and_reserved_attempt(self):
        self.db.execute("UPDATE attempts SET state='reserved' WHERE job_id='one'")
        with self.assertRaises(ValueError):
            self.record()
        self.db.execute("UPDATE attempts SET state='unknown' WHERE job_id='one'")
        self.db.execute("UPDATE jobs SET ambiguous=1 WHERE id='one'")
        with self.assertRaises(ValueError):
            self.record()
        self.db.execute("UPDATE jobs SET ambiguous=0 WHERE id='one'")
        self.record(source="Guild")
        with self.assertRaises(ValueError):
            self.record(source="Other", ref="x")
