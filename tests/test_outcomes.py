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
        first = self.record()
        self.assertEqual(first["state"], "submitted")
        self.assertIn("star_reminder", first)
        repeat = self.record()
        self.assertTrue(repeat["duplicate"])
        self.assertNotIn("star_reminder", repeat)
        with self.assertRaises(ValueError):
            self.record(detail="Application submitted")
        self.assertEqual(self.report()["unknown"], 0)

    def test_only_first_local_receipt_gets_an_optional_link(self):
        store.put(self.db, "star_prompt", "later")
        self.db.execute("""
            INSERT INTO attempts(job_id,package,state,route,sent_at)
            VALUES('two','package-2','unknown','auto','2024-01-01T04:00:00+00:00')
        """)
        first = self.record(source="Private source")
        link = "https://github.com/Avierovich/CareerKit"
        reminder = first.get("star_reminder")
        self.assertIsInstance(reminder, str)
        self.assertIn(link, reminder)
        self.assertNotIn(link + "?", reminder)
        for private in ("Stage Workshop", "Scenic artist", "portal:1", "Private source"):
            self.assertNotIn(private, reminder)
        self.assertNotIn("star_reminder", self.record(ref="copy"))
        self.assertNotIn("star_reminder", self.record(job_id="two", ref="portal:2"))
        self.assertNotIn(link, outcomes.tracker(self.db))
        self.assertEqual(self.report()["applications"], 2)

    def test_star_prompt_preference_suppresses_receipt_reminder(self):
        self.db.commit()
        for preference in ("never", "opened"):
            with self.subTest(preference=preference):
                store.put(self.db, "star_prompt", preference)
                receipt = self.record()
                self.db.rollback()
                self.assertFalse(receipt["duplicate"])
                self.assertEqual(receipt["state"], "submitted")
                self.assertNotIn("star_reminder", receipt)

    def test_imported_history_does_not_prompt_or_consume_first_local_reminder(self):
        imported = self.record(job_id="two", ref="past", external=True, source="Referral")
        self.assertNotIn("star_reminder", imported)
        self.assertNotIn("star_reminder", self.record(job_id="two", ref="another-copy"))
        self.assertIn("star_reminder", self.record())

    def test_no_star_reminder_on_backfilled_receipt(self):
        interview = self.record(kind="interview", ref="round:1", detail="Interview scheduled",
                                stamp="2024-01-07")
        self.assertNotIn("star_reminder", interview)
        backfill = self.record()
        self.assertEqual(backfill["state"], "interview")
        self.assertNotIn("star_reminder", backfill)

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
