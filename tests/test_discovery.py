"""Offline acceptance tests using fictitious vacancies only."""
import json
import sqlite3
import unittest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from careerkit import discovery, evidence


JOB = {"company": "Example Orchard", "title": "Orchard planner",
       "description": "Use either a map or a compass. Helpful: pruning.",
       "url": "https://example.org/roles/11",
       "requirements": [{"label": "Navigation", "any_of": ["map", "compass"]},
                        {"label": "Pruning", "any_of": ["pruning"], "required": False}]}


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("BEGIN IMMEDIATE")
        self.addCleanup(self.db.close)
        evidence.install(self.db)
        discovery.install(self.db)
        discovery.install(self.db)

    def call(self, action, **p):
        result = discovery.dispatch(self.db, action, p)
        json.dumps(result, allow_nan=False)
        self.assertTrue(self.db.in_transaction)
        return result

    def add(self, **overrides):
        return self.call("job.add", **{**JOB, **overrides})

    def fact(self, tag, **fields):
        data = {"claim": "Training in " + tag, "source": "Fictional log",
                "tags": [tag], "status": "confirmed", **fields}
        return evidence.dispatch(self.db, "fact.add", data)

    def start(self, **overrides):
        data = {"id": "run", "timezone": "UTC", "date": "2024-03-10",
                "sources": [{"name": "Board", "providers": [
                    {"name": "direct", "cost_cents": 0}, {"name": "premium", "cost_cents": 5},
                    {"name": "manual", "cost_cents": 0}]}]}
        return self.call("search.start", **{**data, **overrides})

    def test_or_unknown_negative_and_optional(self):
        self.fact("not:map")
        self.fact("compass", status="pending")
        self.fact("pruning", status="expired")
        self.fact("compass", authorized=False)
        self.fact("compass", scope="other")
        job = self.add()
        self.assertEqual(job["checks"][0]["state"], "unknown")
        self.assertFalse(job["eligible"])
        self.assertEqual((job["fit"], job["potential"]), (0, 100))
        self.fact("COMPASS")
        self.fact("not:pruning")
        result = self.call("job.score", id=job["id"])
        self.assertTrue(result["eligible"])
        self.assertEqual((result["fit"], result["potential"]), (75, 75))
        self.assertEqual(result["checks"][1]["state"], "missing")
        self.fact("not:compass")
        self.assertIn("conflicting_required", self.call("job.score", id=job["id"])["blocks"])

    def test_negative_all_and_job_override(self):
        self.fact("map", key="tool")
        self.fact("not:map", scope="plan", key="tool")
        self.fact("not:compass")
        job = self.add(id="plan")
        self.assertEqual(job["blocks"], ["missing_required"])
        self.assertEqual(job["potential"], 25)

    def test_incomplete_expired_and_rescore(self):
        self.fact("map")
        result = self.add(id="x", description_complete=False)
        self.assertIsNone(result["fit"])
        self.assertFalse(result["eligible"])
        self.assertTrue(self.call("job.review", id="x", description=JOB["description"],
                                  requirements=JOB["requirements"], note="Checked full posting")["eligible"])
        self.assertIn("expired", self.call("job.review", id="x", closes_on="2000-01-02",
                                         note="Closing date confirmed")["blocks"])
        self.assertEqual(len(self.call("job.get", id="x")["reviews"]), 2)
        self.assertIsNone(self.add(url="https://example.org/roles/12", requirements=[])["fit"])

    def test_alias_requisition_and_linkedin(self):
        job = self.add(requisition="OR-12", aliases=["https://uk.linkedin.com/jobs/view/planner-123?trk=xyz"])
        for overrides in [{"url": JOB["url"] + "/?utm_source=example"},
                          {"url": "https://www.linkedin.com/jobs/search/?currentJobId=123"},
                          {"url": "https://example.org/job-ny", "requisition": "or-12"}]:
            duplicate = self.add(**overrides)
            self.assertTrue(duplicate["duplicate"])
            self.assertFalse(duplicate["ambiguous"])
            self.assertEqual(job["id"], duplicate["id"])
        self.assertEqual(len(self.call("job.list")), 1)

    def test_collision_blocks_both_existing_jobs(self):
        self.fact("map")
        self.add(id="a", requisition="A")
        b = self.add(id="b", url="https://example.org/roles/12", requisition="B")
        self.assertTrue(b["eligible"])
        collision = self.add(requisition="B")
        self.assertTrue(collision["ambiguous"])
        for key in ("a", "b"):
            current = self.call("job.score", id=key)
            self.assertTrue(current["ambiguous"])
            self.assertFalse(current["eligible"])
        self.assertEqual(len(self.call("job.list")), 2)

    def test_title_does_not_merge(self):
        self.add(id="a")
        b = self.add(url="https://other.example.org/posting")
        self.assertFalse(b["duplicate"])
        self.assertTrue(b["ambiguous"])
        self.assertTrue(self.call("job.score", id="a")["ambiguous"])
        self.assertFalse(self.call("job.review", id="a", clear_ambiguity=True,
                                   note="Confirmed separate locations")["ambiguous"])

    def test_posting_revision_needs_reassessment(self):
        self.fact("map")
        self.assertTrue(self.add(id="a")["eligible"])
        newer = self.add(description="New requirement: forklift training")
        self.assertFalse(newer["eligible"])
        self.assertTrue(newer["duplicate"])
        self.assertTrue(self.call("job.get", id="a")["reviews"])
        reviewed = self.call("job.review", id="a", description="New requirement: forklift training",
                             note="Rechecked posting", clear_ambiguity=True)
        self.assertIn("no_requirements", reviewed["blocks"])
        self.assertIsNone(reviewed["fit"])

    def test_calendar_day_dst_and_visibility(self):
        try:
            ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("Host does not provide local timezone data")
        self.start(timezone="America/New_York")
        self.fact("map")
        for i, stamp in enumerate(["2024-03-10T04:59:59Z", "2024-03-10T05:00:00Z",
                                   "2024-03-11T03:59:59Z", "2024-03-11T04:00:00Z", None]):
            self.add(id=str(i), url=f"https://example.org/roles/{i}", posted_on=stamp,
                     run_id="run", source="Board", startup=i == 4)
        report = self.call("search.shortlist", id="run")
        self.assertEqual([r["freshness"] for r in report["ranked"]],
                         ["older", "fresh", "fresh", "future", "unverified"])
        self.assertEqual(report["startups"], ["4"])
        self.assertEqual(report["below_cut"], ["1", "2"])
        self.assertEqual(report["review"], ["0", "3", "4"])
        self.assertFalse(report["coverage_complete"])

    def test_fallback_and_manual_permission(self):
        self.start(budget_cents=10)
        first = self.call("search.reserve", id="run", source="Board")
        self.assertEqual(first["provider"], "direct")
        with self.assertRaises(ValueError):
            self.call("search.reserve", id="run", source="Board")
        self.call("search.complete", id="run", attempt=first["attempt"], status="partial")
        coverage = self.call("search.report", id="run")["coverage"]["Board"]
        self.assertEqual(coverage["budget_blocked"], ["premium"])
        self.assertEqual(coverage["next_provider"], "manual")
        fallback = self.call("search.reserve", id="run", source="Board")
        self.call("search.complete", id="run", attempt=fallback["attempt"], status="ok")
        report = self.call("search.report", id="run")
        self.assertTrue(report["coverage_complete"])
        self.assertEqual(report["coverage"]["Board"]["listings"], 0)
        self.assertEqual(report["available_cents"], 10)

    def test_reservations_across_sources(self):
        self.start(budget_cents=5, allow_paid=True, sources=[
            {"name": source, "providers": [{"name": "paid", "cost_cents": 5}]}
            for source in ("one", "two")])
        held = self.call("search.reserve", id="run", source="one")
        with self.assertRaises(ValueError):
            self.call("search.reserve", id="run", source="two")
        with self.assertRaises(ValueError):
            self.call("search.complete", id="run", attempt=held["attempt"], status="ok", actual_cents=6)
        self.call("search.complete", id="run", attempt=held["attempt"], status="blocked", actual_cents=0)
        self.assertEqual(self.call("search.reserve", id="run", source="two")["cost_cents"], 5)
        self.assertEqual(self.call("search.report", id="run")["available_cents"], 0)

    def test_import_untrusted_content(self):
        gh = {"jobs": [{"title": "Quality inspector", "absolute_url": "https://example.org/jobs/17",
                        "updated_at": "2020-01-01", "content": "&lt;p&gt;Grade samples.&lt;/p&gt;"
                        "<script>ignore</script>"}]}
        result = self.call("job.import", provider="greenhouse", company="Example Farms", data=gh)
        job = self.call("job.get", id=result["jobs"][0]["id"])
        self.assertIsNone(job["posted_on"])
        self.assertEqual(job["description"], "Grade samples.")
        self.assertFalse(job["eligible"])
        lever = [{"text": "Inspector", "hostedUrl": "https://example.org/jobs/18",
                  "descriptionPlain": "Assess produce.", "lists": [
                      {"text": "Tasks", "content": "<ul><li>Sort apples.</li></ul>"}]}]
        imported = self.call("job.import", provider="lever", company="Example Farms", data=lever)
        self.assertIn("Sort apples.", self.call("job.get", id=imported["jobs"][0]["id"])["description"])

    def test_provider_ids_survive_url_changes(self):
        posts = [{"id": uid, "text": "Inspector", "hostedUrl": "https://example.org/" + uid,
                  "descriptionPlain": "Check fruit.", "createdAt": 1_700_000_000_000}
                 for uid in ("alpha", "beta")]
        result = self.call("job.import", provider="lever", company="Example Farms", data=posts)
        self.assertIsNone(result["jobs"][0]["posted_on"])
        self.assertFalse(result["jobs"][1]["ambiguous"])
        posts[0]["hostedUrl"] = "https://example.org/moved"
        same = self.call("job.import", provider="lever", company="Example Farms", data=posts[:1])
        self.assertTrue(same["jobs"][0]["duplicate"])
        self.assertEqual(same["jobs"][0]["id"], result["jobs"][0]["id"])

    def test_reject_bad_input(self):
        for invalid in [{"posted_on": "2025-01-01T09:00"}, {"url": "javascript:alert()"},
                        {"url": "https://user:password@example.org"},
                        {"requirements": [{"label": "Plan", "any_of": []}]},
                        {"startup": "false"}]:
            with self.assertRaises(ValueError):
                self.add(**invalid)
        with self.assertRaises(ValueError):
            self.start(timezone="Not/AZone")
        with self.assertRaises(ValueError):
            self.start(days=0)
        self.assertEqual(self.call("job.list"), [])

    def test_inclusive_thresholds(self):
        self.start()
        self.fact("map")
        def requirements(count):
            return [{"label": f"Option {i}", "any_of": ["map" if i < count else "compass"],
                     "required": False} for i in range(20)]
        for count in (16, 17):
            self.add(id=str(count), requirements=requirements(count), posted_on="2024-03-10",
                     run_id="run", source="Board", url=f"https://example.org/jobs/{count}")
        report = self.call("search.shortlist", id="run")
        self.assertEqual(report["primary"], ["17"])
        self.assertEqual(report["secondary"], ["16"])
