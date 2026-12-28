"""Single SQLite writer. No AI clients or platform credentials."""
import hashlib
import json
import os
import secrets
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, discovery, evidence

SCHEMA = 1
PROJECT = Path(__file__).resolve().parent.parent
DEFAULTS = {"mode": "manual", "paused": False, "revision": 1}
TABLES = (
    "CREATE TABLE IF NOT EXISTS outcome_meta(job_id TEXT PRIMARY KEY, source TEXT, version TEXT)",
    "CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS packages(id TEXT PRIMARY KEY, job_id TEXT, files TEXT,"
    " checksums TEXT, selected TEXT, vacancy TEXT, created TEXT, reviewed TEXT)",
    "CREATE TABLE IF NOT EXISTS attempts(job_id TEXT PRIMARY KEY, package TEXT,"
    " owner TEXT, destination TEXT, state TEXT, ticket TEXT, revision INTEGER,"
    " started TEXT, sent_at TEXT, fields TEXT, route TEXT)",
    "CREATE TABLE IF NOT EXISTS timeline(seq INTEGER PRIMARY KEY, job_id TEXT NOT NULL,"
    " kind TEXT NOT NULL, stamp TEXT, evidence TEXT, ref TEXT UNIQUE)",
    "CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, stamp TEXT, action TEXT)",
    "CREATE TABLE IF NOT EXISTS dossiers(id TEXT PRIMARY KEY, job_id TEXT, files TEXT, created TEXT)",
)


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def uid():
    return secrets.token_hex(12)


def required(data, key):
    v = data.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"Missing or invalid {key}")
    return v.strip()


def folder(location=None):
    custom = location or os.environ.get("CAREERKIT_HOME")
    if custom:
        raw = Path(custom).expanduser()
        if not raw.is_absolute():
            raise ValueError("Use an absolute path to a dedicated private folder")
    elif sys.platform == "win32":
        raw = Path(os.environ["LOCALAPPDATA"]) / "CareerKit"
    elif sys.platform == "darwin":
        raw = Path.home() / "Library" / "Application Support" / "CareerKit"
    else:
        raw = Path.home() / ".local" / "share" / "CareerKit"
    root = raw.resolve()
    if root.is_relative_to(PROJECT) or PROJECT.is_relative_to(root) or any(
        (d / ".git").exists() for d in (root, *root.parents)
    ):
        raise ValueError("Private workspace must be outside Git and the software folder")
    return root


def setting(db, name, default=None):
    row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, name, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",
               (name, json.dumps(value, ensure_ascii=False, allow_nan=False)))


def connect(root, *, create=False):
    path = root / "career.sqlite3"
    if not path.is_file():
        if not create:
            raise ValueError("Run init first; no workspace found")
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if any(root.iterdir()):
            raise ValueError("Choose an empty private folder")
    if path.is_symlink():
        raise ValueError("Database links not supported")
    db = sqlite3.connect(path, timeout=20, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA and not (create and version == 0):
            raise ValueError("Incompatible workspace. Back up with the matching version first")
        if version == 0:
            for sql in TABLES:
                db.execute(sql)
            evidence.install(db)
            discovery.install(db)
            put(db, "policy", DEFAULTS)
            put(db, "release", __version__)
            db.execute(f"PRAGMA user_version = {SCHEMA}")
        if setting(db, "release") != __version__:
            raise ValueError("Release mismatch. Migrate via a paused backup and restore")
        return db
    except BaseException:
        db.close()
        raise


def local(root, rel):
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or Path(rel).is_absolute() or path == root:
        raise ValueError("Private file outside workspace")
    return path


def atomic(path, value):
    tmp = path.with_name("." + uid() + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8", newline="") as f:
            f.write(value)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     allow_nan=False).encode()).hexdigest()


def hash_files(root, files):
    return {key: hashlib.sha256(local(root, path).read_bytes()).hexdigest()
            for key, path in files.items()}


def one(db, table, key, column="id"):
    row = db.execute(f"SELECT * FROM {table} WHERE {column}=?", (key,)).fetchone()
    if row is None:
        raise ValueError("No such " + table + " record")
    return dict(row)
