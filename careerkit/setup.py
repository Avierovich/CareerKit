"""Interactive first run for the two portable Start Here launchers."""
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import webbrowser

from . import REPOSITORY, __version__
from .__main__ import run
from .store import PROJECT, SCHEMA, folder, setting

PROMPT = ("Use career-start in this project. My workspace already exists; don't run init. "
          "Ask about my goals before reading personal files. Don't search, apply or schedule anything.")
MIGRATE = ("This workspace needs a different release. Use the matching version to back up, "
           "then restore to a new folder. See docs/privacy.md. No upgrade was attempted.")


def ask(question):
    try:
        return input(question).strip()
    except EOFError:
        return ""


def checks():
    report = run("doctor")
    print(f"Python {report['python']}  |  SQLite {report['sqlite']}")
    if not report["snapshot"]:
        raise ValueError("Install Python 3.11+ with SQLite backup support from python.org.")
    if (report["skill_counts"] != {".agents": 12, ".claude": 12}
            or not all((PROJECT / name).is_file() for name in ("AGENTS.md", "CLAUDE.md"))
            or not all((PROJECT / name / "skills/career-start/SKILL.md").is_file()
                       for name in report["skill_counts"])):
        raise ValueError("Project files missing. Extract the full ZIP including hidden folders.")
    print("Found 12 skills for each assistant.")
    if report["office"]:
        print("LibreOffice found. Open Writer once before exporting CVs.")
    else:
        print("Optional for setup: install LibreOffice Writer for Word/PDF export.")
        print("https://www.libreoffice.org/download/download-libreoffice/")
    demo = run("demo")
    if not demo["second_link_recognized"] or demo["external_actions"] or demo["counts"]["jobs"] != 1:
        raise ValueError("The offline demo failed. Re-extract a complete release.")
    print("Offline demo passed: two listings matched one fictional job. Demo data removed.")


def existing(root):
    """Check compatibility without calling init/status or changing an existing audit log."""
    db = root / "career.sqlite3"
    if db.is_symlink():
        raise ValueError("The database must not be a link.")
    if not db.exists():
        if root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise ValueError("This location isn't empty. Choose an unused private folder per docs/setup.md.")
        return False
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        if (conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA
                or setting(conn, "release") != __version__):
            raise ValueError(MIGRATE)
    return True


def prepare(root):
    print(f"\nPrivate workspace: {root}")
    if existing(root):
        print("Existing workspace found. No files, permissions or schedules were reset.")
        return "existing"
    print("Create an empty profile, database, tracker and activity log here.")
    print("These files are local, not encrypted. Applications stay manual and scheduling stays off.")
    if ask("Create this workspace? [y/N] ").lower() not in ("y", "yes"):
        print("Demo only. No private workspace created. Reopen Start Here when ready.")
        return None
    # The directory may have changed while the prompt was waiting.
    if existing(root):
        return "existing"
    run("init", home=root)
    run("export", home=root)
    print("Workspace ready. No personal documents imported.")
    return "new"


def local_profile(root):
    print("Optional local setup. Leave any answer blank to skip it.")
    goals = {}
    for field, label in (("targets", "One target role"), ("locations", "One location or remote"),
                         ("language", "Preferred language")):
        answer = ask(label + ": ")
        if answer:
            goals[field] = answer if field == "language" else [answer]
    if goals and ask("Save these preferences locally? [y/N] ").lower() in ("y", "yes"):
        run("profile.set", goals, home=root)
        run("export", home=root)
        print("Saved your search preferences. No search was started.")


def executable(paths):
    """Ignore relative paths and anything shipped inside the project."""
    for path in paths:
        if (path.is_absolute() and path.is_file() and os.access(path, os.X_OK)
                and not path.resolve().is_relative_to(PROJECT)):
            return path
    return None


def store_app(system):
    """Look for a registered Windows Store Codex app, without starting it."""
    shell = system / "WindowsPowerShell/v1.0/powershell.exe"
    if not shell.is_file():
        return None
    try:
        result = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps -Name Codex | Select-Object -ExpandProperty AppID"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=True)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None
    for app in result.stdout.splitlines():
        if re.fullmatch(r"OpenAI\.Codex_[a-zA-Z0-9]+![a-zA-Z0-9.]+", app):
            return [str(system.parent / "explorer.exe"), "shell:AppsFolder\\" + app]
    return None


def assistants():
    """Detect common local installs only. Do not run the clients or inspect their accounts."""
    dirs = [Path(p) for p in os.get_exec_path() if p]
    dirs.append(Path.home() / ".local/bin")
    if sys.platform == "darwin":
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    name = "claude.exe" if sys.platform == "win32" else "claude"
    cli = executable(d / name for d in dirs)
    codex = None
    if sys.platform == "darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            app = base / "Codex.app"
            if app.is_dir() and not app.resolve().is_relative_to(PROJECT):
                codex = ["/usr/bin/open", "-a", str(app), str(PROJECT)]
                break
    elif sys.platform == "win32":
        installed = executable(Path(os.environ[key]) / rel for key, rel in (
            ("LOCALAPPDATA", "Programs/Codex/Codex.exe"), ("ProgramFiles", "Codex/Codex.exe"))
            if key in os.environ)
        if installed:
            codex = [str(installed)]
        elif os.environ.get("SystemRoot"):
            codex = store_app(Path(os.environ["SystemRoot"]) / "System32")
    return {"1": ("Codex Desktop", codex), "2": ("Claude Code", [str(cli)] if cli else None)}


def offer_star(root):
    # Never interpret redirected installer answers as a request to visit GitHub.
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    print("\nCareerKit is ready! Want to support the project? (Optional)")
    print("  1. Open GitHub to star CareerKit yourself: " + REPOSITORY)
    print("  2. Maybe later (one link after your first confirmed application)")
    print("  3. Don't ask again")
    choice = ask("Choose 1, 2 or 3 [2]: ")
    if choice not in ("1", "3"):
        return
    try:
        run("support.dismiss", home=root)
    except (OSError, sqlite3.Error, ValueError):
        print("Couldn't save your preference. Run 'python -m careerkit support.dismiss' to retry.")
    if choice == "1":
        try:
            if webbrowser.open_new_tab(REPOSITORY):
                return
        except (OSError, webbrowser.Error):
            pass
        print("Couldn't open the browser. Optional link: " + REPOSITORY)


def guide(root, state, clients):
    print(f"\nOpen this project folder in your assistant (not the private folder):\n{PROJECT}")
    print("Use your own signed-in account. Your provider may process what you share.")
    print("Opening a client is optional. No prompt or personal answers will be sent by setup.")
    for key, (name, command) in clients.items():
        print(f"  {key}. {name}: " + ("open" if command else "show manual steps"))
    if state == "new":
        print("  3. Set my goals here without AI")
    choice = ask("Choose a number or press Enter to skip: ")
    if choice == "3" and state == "new":
        local_profile(root)
        choice = ask("Open 1 (Codex), 2 (Claude) or press Enter to skip: ")
    if state == "new":
        offer_star(root)
    print("\nWhen ready, paste this into your assistant:\n" + PROMPT)
    if os.environ.get("CAREERKIT_HOME"):
        print("Custom location: use the same CAREERKIT_HOME in both assistants. Check it before use.")
    if choice not in clients:
        return
    name, command = clients[choice]
    if command:
        try:
            # No user text, personal file, credential or model request is passed.
            if choice == "2":
                subprocess.run(command, cwd=PROJECT, check=True)
            elif sys.platform == "darwin":
                subprocess.run(command, cwd=PROJECT, check=True, timeout=15)
            else:
                subprocess.Popen(command, cwd=PROJECT)
            if choice == "1":
                print("In Codex, open the project folder shown above if it isn't already open.")
            return
        except (OSError, subprocess.SubprocessError):
            print(f"Could not start {name} automatically. Your workspace is still available.")
    if choice == "1":
        print("Start Codex Desktop and open the project folder shown above.")
        print("https://learn.chatgpt.com/docs/app")
    else:
        print("Open a terminal in the project folder shown above and run claude.")
        print("https://code.claude.com/docs/en/setup")


def main():
    print(f"CareerKit {__version__} | First steps\n")
    try:
        checks()
        clients = assistants()
        for name, command in clients.values():
            print(name + (": detected" if command else ": not detected; manual setup available"))
        root = folder()
        state = prepare(root)
        if state:
            guide(root, state, clients)
        return 0
    except KeyboardInterrupt:
        print("\nStopped. Reopen Start Here to check your workspace.")
        return 130
    except (OSError, sqlite3.Error, KeyError, ValueError, RuntimeError) as exc:
        print(f"\nSetup stopped: {exc}\nSee docs/setup.md before retrying. Do not share personal paths.")
        return 2


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    raise SystemExit(main())
