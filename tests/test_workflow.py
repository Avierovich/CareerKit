import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from careerkit.__main__ import run
from careerkit.store import PROJECT


def example(name):
    return json.loads((PROJECT / "examples" / (name + ".json")).read_text(encoding="utf-8"))


def fake_render(folder, paragraphs):
    for suffix in ("docx", "pdf"):
        (folder / ("CV." + suffix)).write_bytes(b"test file - not for an employer")


class Journey(unittest.TestCase):
    def call(self, a, p=None):
        return run(a, p, self.home)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "profile"
        self.call("init")
        self.call("fact.add", example("fact"))
        self.call("job.add", example("vacancy"))
        with patch("careerkit.documents.render", fake_render):
            self.pack = self.call("package.build", example("package"))
        self.job = {"job_id": "role-1"}
        self.review = {"package": self.pack["package"], "checks": [
            "evidence", "role", "layout", "readability"], "note": "Simulated review", "passed": True}
        self.scope = {**self.job, "owner": "host-1", "destination": "https://jobs.example.org/assistant/182",
                      "fields": ["name", "cv", "answers", "contact"], "verified": True, "unresolved": []}
        self.request = {**self.scope, "package": self.pack["package"], "route": "manual", "approved": True}
        self.grant = {"hosts": ["jobs.example.org"], "fields": self.scope["fields"],
                      "titles": ["Graduate Engineer"], "confirmed": True, "daily_limit": 2,
                      "expires": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                      "restrictions": "Only this fictional company", "mode": "high-fit", "threshold": 80}

    def reserve(self):
        self.call("package.review", self.review)
        result = self.call("apply.reserve", self.request)
        return {**self.scope, "ticket": result["ticket"], "review_matches": True,
                "upload_sha256": self.pack["checksums"]["cv_pdf"]}

    def test_manual_guards(self):
        self.assertRaises(ValueError, self.call, "apply.reserve", self.request)
        self.call("package.review", self.review)
        for values in [{"approved": False}, {"unresolved": ["terms"]}, {"verified": False},
                       {"destination": "https://jobs.example.org/assistant/999"},
                       {"destination": "http://jobs.example.org"}, {"route": "auto"}]:
            self.assertRaises(ValueError, self.call, "apply.reserve", {**self.request, **values})
        final = self.reserve()
        self.call("apply.check", final)
        for values in [{"owner": "other"}, {"ticket": "other"}, {"review_matches": False},
                       {"upload_sha256": "other"}, {"fields": ["cv"]},
                       {"destination": "https://other.example.org"}]:
            self.assertRaises(ValueError, self.call, "apply.commit", {**final, **values})
        self.call("policy.pause")
        self.assertRaises(ValueError, self.call, "apply.commit", final)
        self.assertEqual(self.call("apply.status", self.job)["state"], "held")

    def test_race_and_receipt(self):
        self.call("package.review", self.review)

        def compete(owner):
            try:
                return self.call("apply.reserve", {**self.request, "owner": owner})["ticket"]
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            tickets = list(pool.map(compete, ["host-1", "host-2"]))
        self.assertEqual(sum(bool(x) for x in tickets), 1)
        idx = 0 if tickets[0] else 1
        final = {**self.scope, "owner": "host-" + str(idx + 1), "ticket": tickets[idx],
                 "review_matches": True, "upload_sha256": self.pack["checksums"]["cv_pdf"]}
        attempted = self.call("apply.commit", final)
        self.assertEqual(attempted["state"], "unknown")
        self.assertNotIn("star_reminder", attempted)
        self.assertRaises(ValueError, self.call, "apply.commit", final)
        self.assertRaises(ValueError, self.call, "apply.reserve", self.request)
        receipt = {**self.job, "kind": "submitted", "ref": "receipt-1", "verified": True,
                   "detail": "Employer portal confirmed application received"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: self.call("outcome.record", receipt), range(2)))
        self.assertEqual(sum("star_reminder" in r for r in replies), 1)
        self.assertEqual(sum(r["duplicate"] for r in replies), 1)
        for reply in replies:
            self.assertEqual(reply["state"], "submitted")
            self.assertEqual("star_reminder" in reply, not reply["duplicate"])
        self.assertRaises(ValueError, self.call, "apply.reserve", self.request)
        qa = {**self.job, "cheat_sheet": "Bring design sketches.", "brief": "Fictional water team",
              "qa": [{"question": "Why water?", "answer": "I tested a rainwater model.", "facts": ["design"]}]}
        first = self.call("interview.build", qa)
        second = self.call("interview.build", qa)
        self.assertNotEqual(first["brief"], second["brief"])
        self.call("export")
        self.assertNotIn("Alex Example", (self.home / "activity.jsonl").read_text())
        self.assertIn("Graduate Engineer", (self.home / "applications.csv").read_text())

    def test_document_integrity(self):
        final = self.reserve()
        (self.home / self.pack["files"]["cv_pdf"]).write_bytes(b"changed")
        self.assertRaises(ValueError, self.call, "apply.commit", final)

    def test_startup_and_targeted_prompt(self):
        fresh = self.home.parent / "new-user"
        self.assertFalse(run("status", home=fresh)["initialized"])
        self.assertFalse(fresh.exists())
        self.call("job.add", {"id": "ship", "title": "Offshore surveyor",
                  "company": "Fictional Ships", "url": "https://example.org/ship",
                  "description": "Offshore certificate required",
                  "requirements": [{"label": "offshore certificate", "required": True,
                                    "any_of": ["offshore"]}]})
        prompts = self.call("profile.interview", {"job_id": "ship"})
        self.assertIn("offshore certificate", prompts[0]["question"])

    def test_stale_claim(self):
        final = self.reserve()
        self.call("fact.expire", {"id": "design"})
        self.assertRaises(ValueError, self.call, "apply.commit", final)

    def test_previous_application_after_prefill(self):
        t = self.reserve()
        self.call("apply.cancel", {**t, "not_sent": True})
        self.call("outcome.record", {**self.job, "kind": "submitted", "verified": True,
                  "ref": "portal-prior", "external": True, "source": "Former website",
                  "detail": "Portal shows application received"})
        self.assertIsNone(self.call("apply.status", self.job)["package"])
        self.assertRaises(ValueError, self.call, "apply.reserve", self.request)

    def test_failed_backup_stays_paused(self):
        ticket = self.reserve()
        (self.home / self.pack["files"]["cv_pdf"]).write_bytes(b"modified")
        self.assertRaises(ValueError, self.call, "backup")
        self.assertTrue(self.call("status")["policy"]["paused"])
        self.assertEqual(self.call("apply.status", self.job)["state"], "held")
        self.assertRaises(ValueError, self.call, "apply.check", ticket)

    def test_policy_and_revoke(self):
        self.call("package.review", self.review)
        rule = self.call("policy.set", self.grant)
        req = {**self.request, "route": "auto", "policy_revision": rule["revision"]}
        self.assertRaises(ValueError, self.call, "apply.reserve", req)
        rule = self.call("policy.set", {**self.grant, "threshold": 75})
        self.assertRaises(ValueError, self.call, "apply.reserve", req)
        req["policy_revision"] = rule["revision"]
        for override in ({"destination": "https://another.example.org"}, {"fields": ["cv", "terms"]}):
            self.assertRaises(ValueError, self.call, "apply.reserve", {**req, **override})
        ticket = self.call("apply.reserve", req)["ticket"]
        self.call("policy.set", {"mode": "manual"})
        self.assertRaises(ValueError, self.call, "apply.check", {**req, "ticket": ticket})

    def test_private_move(self):
        self.call("support.dismiss")
        self.call("apply.commit", self.reserve())
        self.call("policy.set", self.grant)
        snap = self.call("backup")
        self.assertTrue(self.call("status")["policy"]["paused"])
        data = {"archive": snap["backup"], "trusted_local_backup": True}
        self.assertRaises(ValueError, self.call, "restore", data)
        self.home = self.home.parent / "restored"
        self.call("restore", data)
        state = self.call("status")
        self.assertTrue(state["policy"]["paused"])
        self.assertEqual(state["policy"]["mode"], "manual")
        self.assertFalse(state["scheduled"])
        self.assertTrue((self.home / self.pack["files"]["cv_pdf"]).is_file())
        self.assertEqual(self.call("apply.status", self.job)["state"], "unknown")
        self.call("policy.resume", {"confirmed": True})
        self.assertRaises(ValueError, self.call, "apply.reserve", self.request)
        receipt = self.call("outcome.record", {
            **self.job, "ref": "restored", "kind": "submitted", "verified": True,
            "detail": "Application received"})
        self.assertEqual(receipt["state"], "submitted")
        self.assertNotIn("star_reminder", receipt)

    def test_untrusted_restore_and_wrong_root(self):
        self.assertRaises(ValueError, run, "init", {}, PROJECT / "test-private")
        bad = self.home / "bad.zip"
        with ZipFile(bad, "w") as z:
            z.writestr("packages/../../example.txt", "fiction")
        self.home = self.home.parent / "invalid"
        self.assertRaises(ValueError, self.call, "restore", {"archive": str(bad), "trusted_local_backup": True})
        self.assertFalse(self.home.exists())
        self.assertFalse((self.home.parent / "example.txt").exists())
