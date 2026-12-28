"""Exercise the actual release ZIP, never the caller's private workspace."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from careerkit import __version__


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = "CareerKit-" + __version__
MAC = "Start Here.command"
WINDOWS = "Start Here.cmd"


class PackagedLaunchers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="kit-")
        cls.addClassCleanup(temporary.cleanup)
        cls.base = Path(temporary.name).resolve()
        cls.archive = cls.base / (BUNDLE + ".zip")
        subprocess.run(
            [sys.executable, "-B", "tools/release.py", "--out", str(cls.base)],
            cwd=ROOT, check=True, timeout=45, stdout=subprocess.PIPE,
            env=dict(os.environ, CAREERKIT_HOME=str(cls.base / "unused")),
        )

    def test_launcher_bytes_and_permissions(self):
        with ZipFile(self.archive) as package:
            for name, newline, mode in ((MAC, b"\n", 0o755), (WINDOWS, b"\r\n", 0o644)):
                with self.subTest(script=name):
                    entry = package.getinfo(BUNDLE + "/" + name)
                    self.assertEqual(entry.external_attr >> 16 & 0o777, mode)
                    source = (ROOT / name).read_text("utf-8").encode("utf-8")
                    self.assertEqual(package.read(entry), source.replace(b"\n", newline))

    def test_native_first_run_and_reopen(self):
        destination = self.base / "Install & try !"
        project = destination / BUNDLE
        home = self.base / "Private & local !"
        environment = dict(os.environ, CAREERKIT_HOME=str(home))
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/ditto", "-x", "-k", self.archive, destination],
                           check=True, timeout=30)
        else:
            with ZipFile(self.archive) as package:
                package.extractall(destination)
                if os.name != "nt":  # zipfile does not restore Unix mode bits.
                    (project / MAC).chmod(package.getinfo(BUNDLE + "/" + MAC).external_attr >> 16)
        if os.name == "nt":
            # Keep paths out of shell code, disable AutoRun and delayed expansion.
            environment["CK_TEST_ENTRY"] = str(project / WINDOWS)
            command = 'cmd.exe /d /v:off /s /c ""%CK_TEST_ENTRY%""'
            executable = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
        else:
            self.assertTrue(os.access(project / MAC, os.X_OK))
            command = [str(project / MAC)]
            executable = None

        def start(answers, expected=0):
            # Enter at the assistant prompt skips launching a real client.
            result = subprocess.run(command, executable=executable, cwd=self.base, env=environment,
                                    input=answers, text=True, errors="replace",
                                    capture_output=True, timeout=45)
            self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

        start("n\n\n\n")
        self.assertFalse(home.exists())
        start("y\n\n\n")
        db = home / "career.sqlite3"
        kb = home / "career.md"
        tracker = home / "applications.csv"
        log = home / "activity.jsonl"
        self.assertTrue(db.is_file())
        self.assertIn("# Career profile", kb.read_text("utf-8"))
        self.assertEqual(len(tracker.read_text("utf-8").splitlines()), 1)
        actions = [json.loads(line)["action"] for line in log.read_text("utf-8").splitlines()]
        self.assertIn("init", actions)
        with closing(sqlite3.connect(db)) as connection:
            for table in ("facts", "jobs", "attempts"):
                self.assertEqual(connection.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
            policy = connection.execute("SELECT value FROM settings WHERE name='policy'").fetchone()
            self.assertEqual(json.loads(policy[0])["mode"], "manual")

        # Give the workspace a fictional fact; reopening must neither reset nor re-import it.
        subprocess.run([sys.executable, "-B", "-E", "-s", "-m", "careerkit", "fact.add",
                        "--input", "examples/fact.json"], cwd=project, env=environment,
                       check=True, timeout=30, stdout=subprocess.PIPE)
        self.assertIn("rainwater", kb.read_text("utf-8"))
        before = {file: file.read_bytes() for file in (db, kb, tracker, log)}
        start("\n\n\n")
        for file, contents in before.items():
            self.assertEqual(file.read_bytes(), contents, file.name)
        with closing(sqlite3.connect(db)) as connection:
            self.assertEqual(connection.execute("SELECT id FROM facts").fetchall(), [("design",)])
            self.assertEqual(connection.execute(
                "SELECT count(*) FROM audit WHERE action='init'").fetchone()[0], 1)

        # A partial extraction must fail before it can create a workspace.
        (project / "careerkit").rename(project / "incomplete")
        environment["CAREERKIT_HOME"] = str(self.base / "not created")
        start("y\n\n\n", expected=2)
        self.assertFalse(Path(environment["CAREERKIT_HOME"]).exists())
