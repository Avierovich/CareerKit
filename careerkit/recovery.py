"""Local backups of paused workspaces; intentionally exclude access grants and runtime tickets."""
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from . import __version__
from .store import SCHEMA, folder, hash_files, local, now, put, required, setting, uid
from .workflow import policy


def inventory(db):
    files = set()
    for table in ("packages", "dossiers"):
        for row in db.execute(f"SELECT files FROM {table}"):
            files.update(json.loads(row[0]).values())
    return files


def pause(db):
    policy(db, "policy.pause", {})
    # Revocation must survive a disk error or an interrupted snapshot.
    db.commit()
    db.execute("BEGIN IMMEDIATE")
    if not setting(db, "policy")["paused"]:
        raise ValueError("Workspace resumed concurrently. Stop other sessions first")
    return {"paused": True, "schedule": "off"}


def reset_access(db):
    # Keep the local opt-out, not any permissions or arbitrary settings.
    dismissed = setting(db, "star_prompt", "later") != "later"
    db.execute("DELETE FROM settings")
    if dismissed:
        put(db, "star_prompt", "never")
    put(db, "policy", {"mode": "manual", "paused": True, "revision": 1})
    put(db, "release", __version__)
    db.execute("UPDATE attempts SET ticket=NULL, state='held' WHERE state='reserved'")
    db.execute("UPDATE attempts SET ticket=NULL")
    db.execute("UPDATE packages SET reviewed=NULL")


def verify(db, root):
    for files, sums in db.execute("SELECT files, checksums FROM packages"):
        if hash_files(root, json.loads(files)) != json.loads(sums):
            raise ValueError("Modified package. Recover the original before migrating")


def backup(db, root):
    pause(db)
    # Keep a writer lock through snapshot and file verification. No live tickets copied.
    dest = root / ("private-" + uid() + ".zip")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        snap = Path(tmp) / "career.sqlite3"
        verify(db, root)
        copy = sqlite3.connect(snap)
        try:
            reader = sqlite3.connect(root / "career.sqlite3")
            try:
                reader.backup(copy)
            finally:
                reader.close()
            reset_access(copy)
            copy.commit()
            copy.execute("VACUUM")
        finally:
            copy.close()
        staging = Path(tmp) / "snapshot.zip"
        with ZipFile(staging, "x", compression=ZIP_DEFLATED) as z:
            z.write(snap, snap.name)
            for name in sorted(inventory(db)):
                z.write(local(root, name), Path(name).as_posix())
        staging.rename(dest)
    return {"backup": str(dest), "paused": True, "created": now(),
            "warning": "Private unencrypted archive. Protect it. Reconnect and reconcile before resuming."}


def restore(root, payload):
    if payload.get("trusted_local_backup") is not True:
        raise ValueError("Restore only a trusted private CareerKit backup")
    if root.exists():
        raise ValueError("Restore only to a new, nonexistent private directory")
    source = Path(required(payload, "archive")).expanduser().resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        staging = folder(Path(tmp) / "data")
        staging.mkdir(mode=0o700)
        with ZipFile(source) as z:
            if sum(i.file_size for i in z.infolist()) > 2_000_000_000:
                raise ValueError("Oversized backup")
            for item in z.infolist():
                name = item.filename
                if (any(x in name for x in ("\\", ":", "\0"))
                    or any(x in ("", ".", "..") for x in name.split("/"))
                    or not (name == "career.sqlite3" or name.startswith(("packages/", "interviews/")))):
                    raise ValueError("Unsafe file in archive")
                target = local(staging, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            database = staging / "career.sqlite3"
            if not database.is_file():
                raise ValueError("Missing database")
            db = sqlite3.connect(database)
            try:
                db.execute("PRAGMA trusted_schema=OFF")
                if (db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA or
                        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"):
                    raise ValueError("Incompatible or damaged database")
                if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('view','trigger')").fetchone():
                    raise ValueError("Unexpected database objects")
                expected = {s.replace("\\", "/") for s in inventory(db)}
                if set(z.namelist()) != expected | {"career.sqlite3"}:
                    raise ValueError("Archive inventory mismatch")
                verify(db, staging)
                reset_access(db)
                db.commit()
            finally:
                db.close()
        if root.exists():
            raise ValueError("Restore destination already exists")
        os.rename(staging, root)
    return {"restored": True, "paused": True, "mode": "manual", "schedule": "off",
            "next": "Keep the old machine stopped. Reconnect, check pending attempts and review files."}
