"""Fictional examples, isolated local files. No online services."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from careerkit import documents, render


JOB = {"id": "role-1", "title": "Production planner", "company": "Example Factory"}
FACT = {"id": "f1", "claim": "Planned <20 shifts for A & B.", "source": "private-roster"}
CV = {"name": "Alex Reed", "contact": "alex@example.org", "headline": JOB["title"],
      "sections": [{"title": "Experience", "facts": ["f1"]}]}
PREP = {"brief": "Discuss shift planning.", "cheat_sheet": "Ask about shift handoffs.",
        "qa": [{"question": "What did you plan?", "answer": FACT["claim"], "facts": ["f1"]}]}


class DocumentsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def package(self, job=JOB, **changes):
        unused = {"id": "f2", "claim": "Unused fact", "source": "private-notebook"}
        return documents.build(self.root, {**CV, **changes}, [FACT, unused], job)

    def test_requires_eligible_facts(self):
        for refs in ([], ["not-eligible"], ["f1", "f1"], [None]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                self.package(sections=[{"title": "Experience", "facts": refs}])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_partial_output(self):
        with patch.object(render, "office", return_value=None), self.assertRaisesRegex(ValueError, "LibreOffice"):
            self.package()
        with patch.object(render, "office", return_value="test"), patch.object(
                subprocess, "run"), self.assertRaisesRegex(ValueError, "PDF"):
            self.package()
        self.assertEqual(list((self.root / "packages").iterdir()), [])

    def test_rejects_symlinked_output(self):
        outside = self.root / "other"
        outside.mkdir()
        try:
            (self.root / "packages").symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable on this platform.")
        with self.assertRaisesRegex(ValueError, "link"):
            self.package()
        self.assertEqual(list(outside.iterdir()), [])

    @unittest.skipUnless(render.office(), "Local LibreOffice required for conversion")
    def test_native_word_and_pdf(self):
        files = self.package(job=None, name="Renée Reed", answers={"Available?": "Yes"},
                             cover_letter="Dear hiring team,\nI am applying.", supporting_ids=["f2"],
                             path="../../unused")
        self.assertEqual(set(files), {"cv_docx", "cv_pdf", "evidence", "answers", "cover_letter"})
        for path in files.values():
            self.assertFalse(Path(path).is_absolute())
            self.assertTrue((self.root / path).resolve().is_relative_to(self.root))
        evidence = json.loads((self.root / files["evidence"]).read_text(encoding="utf-8"))
        self.assertIsNone(evidence["job_id"])
        self.assertEqual(evidence["facts"][0], FACT)
        self.assertEqual(evidence["supporting_ids"], ["f2"])
        self.assertEqual(evidence["facts"][1]["source"], "private-notebook")
        self.assertEqual(json.loads((self.root / files["answers"]).read_text(encoding="utf-8")),
                         {"Available?": "Yes"})
        self.assertEqual((self.root / files["cover_letter"]).read_text(encoding="utf-8"),
                         "Dear hiring team,\nI am applying.")
        with ZipFile(self.root / files["cv_docx"]) as doc:
            body = ET.fromstring(doc.read("word/document.xml"))
            words = [t.text for t in body.iter(f"{{{render.W}}}t")]
            self.assertEqual(words, ["Renée Reed", CV["headline"], CV["contact"], "Experience", FACT["claim"]])
            self.assertNotIn(b"private-", b"".join(doc.read(key) for key in doc.namelist()))
        pdf = self.root / files["cv_pdf"]
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF-"))
        if tool := shutil.which("pdftotext"):
            text = subprocess.check_output([tool, str(pdf), "-"], encoding="utf-8")
            self.assertIn(FACT["claim"], text)
            self.assertNotIn("private-", text)
            self.assertNotIn("Unused fact", text)

    @patch.object(documents, "render")
    def test_interview_versions_do_not_change_application(self, mocked):
        def stand_in(folder, paragraphs):
            for filename in ("CV.docx", "CV.pdf"):
                (folder / filename).write_bytes(b"fixture")

        mocked.side_effect = stand_in
        files = self.package()
        self.assertNotEqual(files, self.package())
        originals = {path: (self.root / path).read_bytes() for path in files.values()}
        basic = documents.interview(self.root, PREP, JOB, files)
        self.assertEqual(set(basic), {"brief", "qa", "cheat_sheet", "evidence", "debrief"})
        extra = {"priority": True, "questions": ["Who leads each shift?"], "plan_90_days": "Map handoffs."}
        full = documents.interview(self.root, {**PREP, **extra}, JOB, files)
        self.assertEqual(full.keys() - basic.keys(), {"questions", "plan_90_days"})
        self.assertNotEqual(full["brief"], basic["brief"])
        for path, data in originals.items():
            self.assertEqual((self.root / path).read_bytes(), data)
        for invalid in ({"priority": True}, {"job_id": "different"},
                        {"qa": [{**PREP["qa"][0], "facts": ["f2"]}]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                documents.interview(self.root, {**PREP, **invalid}, JOB, files)
        with self.assertRaises(ValueError):
            documents.interview(self.root, PREP, JOB, {**files, "cv_pdf": "../unrelated"})
        (self.root / files["cv_pdf"]).write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "changed"):
            documents.interview(self.root, PREP, JOB, files)
