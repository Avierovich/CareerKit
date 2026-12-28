"""Offline release exercise with two cooperating client labels and a fake employer."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZipFile

from careerkit.__main__ import run
from careerkit.render import office
from careerkit.store import PROJECT


def sample(name):
    return json.loads((PROJECT / "examples" / (name + ".json")).read_text("utf-8"))


class JourneySmoke(unittest.TestCase):
    @unittest.skipUnless(office(), "Requires LibreOffice")
    def test_one_profile_two_hosts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Applicant A"
            command = lambda a, p=None: run(a, p, root)
            other = Path(temp) / "Applicant B"
            self.assertFalse(run("status", home=other)["initialized"])
            self.assertEqual(command("init")["counts"]["jobs"], 0)
            command("fact.add", sample("fact"))
            self.assertEqual(command("job.add", sample("vacancy"))["fit"], 75)
            app = sample("package")
            pack = command("package.build", app)
            doc = root / pack["files"]["cv_pdf"]
            self.assertTrue(doc.read_bytes().startswith(b"%PDF"))
            command("package.review", {"package": pack["package"], "checks": [
                    "role", "layout", "evidence", "readability"], "passed": True, "note": "Simulated test"})
            rule = command("policy.set", {
                "mode": "hands-off", "confirmed": True, "hosts": ["jobs.example.org"],
                "titles": ["Graduate Engineer"], "fields": ["name", "contact", "cv", "answers"],
                "expires": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                "restrictions": "Fictional River Works only", "daily_limit": 1})
            params = {"job_id": "role-1", "owner": "client-a", "package": pack["package"],
                      "destination": "https://jobs.example.org/assistant/182", "fields": rule["fields"],
                      "route": "auto", "verified": True, "unresolved": [], "policy_revision": rule["revision"]}
            token = command("apply.reserve", params)
            lookup = {"job_id": "role-1"}
            self.assertEqual(command("apply.status", lookup)["state"], "reserved")
            self.assertRaises(ValueError, command, "apply.reserve", {**params, "owner": "client-b"})
            params["ticket"] = token["ticket"]
            checks = command("apply.check", params)
            params.update(upload_sha256=checks["checksums"]["cv_pdf"], review_matches=True)
            self.assertEqual(command("apply.commit", params)["state"], "unknown")
            # No actual connection or button press. Only the fixture produces a receipt.
            self.assertRaises(ValueError, command, "apply.commit", params)
            command("outcome.record", {**lookup, "ref": "local-portal", "kind": "submitted",
                                      "verified": True, "detail": "Application received"})
            command("outcome.record", {**lookup, "ref": "local-invite", "kind": "interview",
                                      "verified": True, "detail": "Interview invitation received"})
            self.assertEqual(command("outcome.report")["milestones"]["interview"], 1)
            notes = command("interview.build", {**lookup, "brief": "Fictional example",
                    "cheat_sheet": "Discuss the rainwater project.",
                    "qa": [{"question": "How did you help?", "answer": sample("fact")["claim"],
                            "facts": ["design"]}]})
            self.assertTrue((root / notes["qa"]).is_file())
            self.assertEqual(run("init", home=other)["counts"]["facts"], 0)
            self.assertEqual(run("status", home=other)["policy"]["mode"], "manual")
            command("export")
            backup = command("backup")
            with ZipFile(backup["backup"]) as z:
                self.assertTrue(z.testzip() is None)
                self.assertNotIn(token["ticket"].encode(), z.read("career.sqlite3"))
            root = Path(temp) / "Moved"
            command("restore", {"archive": backup["backup"], "trusted_local_backup": True})
            self.assertEqual(command("status")["counts"]["dossiers"], 1)
            self.assertEqual(command("apply.status", lookup)["state"], "interview")
            self.assertEqual(doc.read_bytes(), (root / pack["files"]["cv_pdf"]).read_bytes())
            self.assertTrue(command("status")["policy"]["paused"])
