"""Offline installer tests: no real applicant files, assistant accounts or launches."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from careerkit import REPOSITORY, setup
from careerkit.store import PROJECT, connect, put, setting


MANUAL = {"1": ("Codex Desktop", None), "2": ("Claude Code", None)}


class SetupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "Fictional applicant"
        self.enterContext(patch.dict(os.environ, CAREERKIT_HOME=str(self.root)))
        self.clients = self.enterContext(patch.object(setup, "assistants", return_value=MANUAL))
        # Scope mocks to the wizard. Windows uses the real subprocess module
        # for platform.system() in the doctor's OS check.
        launch = self.enterContext(patch.object(setup, "subprocess", spec=subprocess))
        launch.SubprocessError = subprocess.SubprocessError
        self.run_client = launch.run
        self.start_client = launch.Popen
        self.browser = self.enterContext(patch.object(setup.webbrowser, "open_new_tab"))

    def start(self, *answers, expected=0, interactive=False):
        out = StringIO()
        out.isatty = lambda: interactive
        stdin = StringIO()
        stdin.isatty = lambda: interactive
        with patch("builtins.input", side_effect=answers), patch("sys.stdin", stdin), redirect_stdout(out):
            code = setup.main()
        self.assertEqual(code, expected, out.getvalue())
        return out.getvalue()

    def preference(self):
        db = connect(self.root)
        try:
            return setting(db, "star_prompt", "later")
        finally:
            db.close()

    def test_open_repository_only_on_explicit_choice_after_setup(self):
        self.assertNotIn("Open GitHub", self.start("n", interactive=True))
        self.browser.assert_not_called()
        self.assertIn("Open GitHub", self.start("y", "", "1", interactive=True))
        self.browser.assert_called_once_with("https://github.com/Avierovich/CareerKit")
        self.assertEqual(self.preference(), "never")
        self.assertNotIn("Open GitHub", self.start("", interactive=True))
        self.browser.assert_called_once()

    def test_redirected_setup_cannot_visit_github(self):
        self.assertNotIn("Open GitHub", self.start("y", "", "1"))
        self.browser.assert_not_called()

    def test_maybe_later_and_skipping_never_open_browser(self):
        for i, answer in enumerate(("2", "", "invalid", EOFError())):
            with self.subTest(answer=answer):
                self.root = self.root.parent / f"sample-{i}"
                with patch.dict(os.environ, CAREERKIT_HOME=str(self.root)):
                    self.assertIn("Maybe later", self.start("y", "", answer, interactive=True))
                    self.assertEqual(self.preference(), "later")
                    self.assertNotIn("Maybe later", self.start("", interactive=True))
        self.browser.assert_not_called()

    def test_opt_out_survives_backup_and_restore(self):
        out = self.start("y", "", "3", interactive=True)
        self.assertIn("Don't ask again", out)
        self.browser.assert_not_called()
        self.assertEqual(self.preference(), "never")
        snapshot = setup.run("backup", home=self.root)
        self.root = self.root.parent / "restored"
        setup.run("restore", {"archive": snapshot["backup"], "trusted_local_backup": True}, self.root)
        self.assertEqual(self.preference(), "never")
        self.assertTrue(setup.run("status", home=self.root)["policy"]["paused"])

    def test_unavailable_browser_keeps_assistant_choice(self):
        self.browser.side_effect = setup.webbrowser.Error("unavailable")
        out = self.start("y", "2", "1", interactive=True)
        self.browser.assert_called_once_with(REPOSITORY)
        self.assertIn("Optional link: " + REPOSITORY, out)
        self.assertIn("code.claude.com", out)
        self.assertEqual(self.preference(), "never")

    def test_opt_in_only(self):
        for answer in ("", "maybe", "n", EOFError()):
            self.assertIn("Demo only", self.start(answer))
            self.assertFalse(self.root.exists())
        self.start(KeyboardInterrupt(), expected=130)
        self.assertFalse(self.root.exists())
        self.run_client.assert_not_called()
        self.start_client.assert_not_called()

    def test_optional_exporter_and_no_clients(self):
        with patch("careerkit.__main__.office", return_value=None):
            out = self.start("yes", "1")
        self.assertIn("LibreOffice Writer", out)
        self.assertIn("Start Codex Desktop", out)
        self.assertIn("code.claude.com", self.start("2"))
        self.run_client.assert_not_called()
        self.start_client.assert_not_called()

    def test_private_goals_and_reopening(self):
        out = self.start("Y", "3", "Scenic artist", "Lyon", "fr", "y", "")
        self.assertNotIn("Scenic artist", out)
        self.assertEqual(setup.run("profile.get", home=self.root),
                         {"targets": ["Scenic artist"], "locations": ["Lyon"], "language": "fr"})
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        self.assertIn("Existing workspace", self.start(""))
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})
        self.run_client.assert_not_called()
        self.start_client.assert_not_called()

    def test_decline_to_save(self):
        self.start("y", "3", "Scenic artist", "", "", "n", "")
        self.assertEqual(setup.run("profile.get", home=self.root), {})
        self.assertNotIn("Scenic artist", (self.root / "career.md").read_text("utf-8"))

    def test_incompatible_release(self):
        db = connect(self.root, create=True)
        try:
            put(db, "release", "earlier")
            db.commit()
        finally:
            db.close()
        path = self.root / "career.sqlite3"
        before = path.read_bytes()
        self.assertIn("back up", self.start(expected=2))
        self.assertEqual(before, path.read_bytes())
        self.assertEqual([path], list(self.root.iterdir()))

    def test_foreign_directory_and_bad_database(self):
        self.root.mkdir()
        other = self.root / "other.txt"
        other.write_text("do not replace", encoding="utf-8")
        self.start(expected=2)
        self.assertEqual([other], list(self.root.iterdir()))
        db = self.root / "career.sqlite3"
        db.write_bytes(b"not sqlite")
        self.start(expected=2)
        self.assertEqual(b"not sqlite", db.read_bytes())

    def test_incomplete_setup_and_failed_demo(self):
        report = setup.run("doctor")
        demo = setup.run("demo")
        with patch.object(setup, "run", return_value={**report, "skill_counts": {}}):
            self.start(expected=2)
        with patch.object(setup, "run", side_effect=[report, {**demo, "external_actions": 1}]):
            self.start(expected=2)
        self.assertFalse(self.root.exists())

    def test_no_client_launch_unless_selected(self):
        self.clients.return_value = {"1": ("Codex Desktop", ["desktop"]),
                                     "2": ("Claude Code", ["claude"])}
        self.start("y", "")
        self.run_client.assert_not_called()
        self.start_client.assert_not_called()
        self.start("2")
        self.run_client.assert_called_once_with(["claude"], cwd=PROJECT, check=True)
        self.run_client.side_effect = OSError
        self.start_client.side_effect = OSError
        self.assertIn("Start Codex Desktop", self.start("1"))

    def test_excludes_project_and_relative_programs(self):
        self.assertIsNone(setup.executable([Path("fake"), PROJECT / "Start Here.command"]))

    def test_only_expected_windows_app_identifier(self):
        with patch.object(Path, "is_file", return_value=True):
            system = self.root / "System32"
            self.run_client.return_value.stdout = "OtherApp!Codex\nOpenAI.Codex_xyz!App&other"
            self.assertIsNone(setup.store_app(system))
            self.run_client.return_value.stdout = "OpenAI.Codex_xyz!App\n"
            self.assertEqual(setup.store_app(system)[1], "shell:AppsFolder\\OpenAI.Codex_xyz!App")
            self.run_client.side_effect = subprocess.TimeoutExpired("probe", 5)
            self.assertIsNone(setup.store_app(system))
