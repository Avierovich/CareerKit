"""JSON interface. Use files outside the project or standard input, never command-line PII."""
import argparse
import json
import os
import platform
import sqlite3
import sys
import tempfile
from pathlib import Path

from . import __version__, discovery, documents, evidence, recovery, workflow
from .render import office
from .store import (atomic, connect, folder, hash_files, now, one, put, required,
                    setting, uid, PROJECT)


def doctor():
    return {"release": __version__, "system": platform.system(), "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version, "snapshot": hasattr(sqlite3.Connection, "backup"),
            "office": bool(office()),
            "skill_counts": {name: len(list((PROJECT / name / "skills").glob("*/SKILL.md")))
                             for name in (".agents", ".claude")},
            "browser": "Ask this assistant to check available signed-in tools before external work",
            "model": "Your assistant session; this program does not call any AI API"}


def execute(db, root, action, p):
    if action == "support.dismiss" and not p:
        # Remember suppression only, never whether someone opened GitHub or starred.
        put(db, "star_prompt", "never")
        return {"dismissed": True}
    if action in ("init", "status"):
        return {"release": __version__, "initialized": True, "workspace": str(root), "policy": setting(db, "policy"),
                "scheduled": bool(setting(db, "schedule", {}).get("config")),
                "counts": {k: db.execute("SELECT count(*) FROM " + k).fetchone()[0]
                           for k in ("facts", "jobs", "packages", "attempts", "dossiers")},
                "holds": [dict(r) for r in db.execute(
                    "SELECT job_id,state FROM attempts WHERE state IN ('reserved','unknown','held')")]}
    if action.startswith(("fact.", "profile.")):
        result = evidence.dispatch(db, action, p)
        if action == "profile.interview" and p.get("job_id"):
            score = discovery.dispatch(db, "job.score", {"id": p["job_id"]})
            needs = [{"field": "requirement", "scope": p["job_id"], "alternatives": x["any_of"],
                      "question": f"Can you confirm {x['label']}? What current evidence may we use?"}
                     for x in score["checks"] if x["required"] and x["state"] in ("unknown", "conflicting")]
            return needs + result
        return result
    if action.startswith(("search.", "job.")):
        return discovery.dispatch(db, action, p)
    if action.startswith("package."):
        return workflow.package(db, root, action, p)
    if action.startswith("policy."):
        return workflow.policy(db, action, p)
    if action.startswith("apply."):
        return workflow.apply(db, root, action, p)
    if action.startswith("outcome."):
        from . import outcomes
        return outcomes.dispatch(db, action, p)
    if action.startswith("schedule."):
        from . import schedule
        return schedule.dispatch(db, action, p)
    if action == "interview.build":
        job_id = required(p, "job_id")
        job = one(db, "jobs", job_id)
        attempt = one(db, "attempts", job_id, "job_id")
        if not attempt["package"] or attempt["state"] in ("unknown", "reserved", "held"):
            raise ValueError("No confirmed submitted package. Use a separately labelled manual brief")
        pkg = one(db, "packages", attempt["package"])
        files = json.loads(pkg["files"])
        if pkg["job_id"] != job_id or hash_files(root, files) != json.loads(pkg["checksums"]):
            raise ValueError("Originals missing or changed")
        result = documents.interview(root, p, job, files)
        db.execute("INSERT INTO dossiers VALUES(?,?,?,?)", (uid(), job_id, json.dumps(result), now()))
        return result
    if action == "backup":
        return recovery.backup(db, root)
    if action == "export":
        from . import outcomes
        atomic(root / "career.md", evidence.render(db))
        atomic(root / "applications.csv", outcomes.tracker(db))
        atomic(root / "activity.jsonl", "".join(
            json.dumps(dict(row)) + "\n" for row in db.execute("SELECT * FROM audit ORDER BY seq")))
        return {"exports": ["career.md", "applications.csv", "activity.jsonl"]}
    raise ValueError("Unknown action. See docs/commands.md")


def run(action, data=None, home=None):
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("Input must be one JSON object")
    if action == "doctor":
        return doctor()
    if action == "demo":
        return demo()
    root = folder(home)
    if action == "status" and not (root / "career.sqlite3").exists():
        return {"initialized": False, "next": "Try demo, or run init to create a private workspace."}
    if action == "restore":
        return recovery.restore(root, data)
    if action == "job.fetch":
        from . import feeds
        if not (root / "career.sqlite3").is_file():
            raise ValueError("Initialize before fetching")
        data = feeds.fetch(data)
        action = "job.import"
    db = connect(root, create=(action == "init"))
    try:
        result = execute(db, root, action, data)
        db.execute("INSERT INTO audit(stamp,action) VALUES(?,?)", (now(), action))
        if action.startswith(("profile.set", "fact.")) or action == "init":
            atomic(root / "career.md", evidence.render(db))
        if action == "init" or action.startswith(("outcome.record", "apply.commit")):
            from . import outcomes
            atomic(root / "applications.csv", outcomes.tracker(db))
        db.commit()
        return result
    finally:
        db.close()


def demo():
    with tempfile.TemporaryDirectory(prefix="careerkit-example-") as temp:
        home = Path(temp) / "fiction"
        run("init", home=home)
        for action, name in (("fact.add", "fact"), ("job.add", "vacancy")):
            run(action, json.loads((PROJECT / "examples" / (name + ".json")).read_text("utf-8")), home)
        job = run("job.score", {"id": "role-1"}, home)
        same = run("job.add", {"title": job["title"], "company": job["company"],
                               "url": "https://jobs.example.org/assistant/182"}, home)
        return {"fictional_example": job, "second_link_recognized": same["duplicate"],
                "counts": run("status", home=home)["counts"], "external_actions": 0,
                "data": "Temporary test. No real profile created or changed."}


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Start with doctor, demo or init. See docs/commands.md.")
    parser.add_argument("action")
    parser.add_argument("--input", help="UTF-8 JSON file; use - for stdin")
    parser.add_argument("--home", help="Dedicated absolute private workspace outside any repository")
    args = parser.parse_args()
    if os.name == "posix":
        os.umask(0o077)
    try:
        if args.input == "-":
            data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
        elif args.input:
            data = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
        else:
            data = {}
        print(json.dumps(run(args.action, data, args.home), indent=2, allow_nan=False))
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error,
            RuntimeError, AttributeError, IndexError) as exc:
        print(json.dumps({"error": str(exc), "action": args.action,
                          "next": "Check current state before retrying. Never repeat an uncertain submission."}),
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
