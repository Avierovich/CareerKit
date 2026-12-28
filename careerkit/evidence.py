"""Permission-based career facts. The caller owns the SQLite transaction."""

import json
import re
from datetime import date
from uuid import uuid4


def install(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS facts (
            id TEXT PRIMARY KEY NOT NULL,
            claim TEXT NOT NULL,
            source TEXT NOT NULL,
            tags TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL
                CHECK (status IN ('pending', 'confirmed', 'disputed', 'expired')),
            expires TEXT,
            scope TEXT NOT NULL DEFAULT 'profile',
            key TEXT,
            authorized INTEGER NOT NULL DEFAULT 0 CHECK (authorized IN (0, 1)),
            CHECK (status = 'confirmed' OR authorized = 0)
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS profile_settings (
            field TEXT PRIMARY KEY NOT NULL, value TEXT NOT NULL
        )
    """)


def _check_fields(data, allowed):
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    if set(data) - allowed:
        raise ValueError(f"Unexpected fields: {sorted(set(data) - allowed)}")


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text")
    return value.strip()


def _strings(value, field):
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array of strings")
    return list(dict.fromkeys(_text(s, field) for s in value))


def _authorization(data, confirmed):
    allowed = data.get("authorized", confirmed)
    if not isinstance(allowed, bool) or (allowed and not confirmed):
        raise ValueError("authorized must be boolean; only confirmed facts can be authorized")
    return allowed


def _read(row):
    if row is None:
        raise ValueError("Unknown fact id")
    fact = dict(row)
    fact["tags"] = json.loads(fact["tags"])
    if fact["expires"] and fact["expires"] < date.today().isoformat():
        fact["status"] = "expired"
    fact["authorized"] = bool(fact["authorized"]) and fact["status"] == "confirmed"
    return fact


def _get(db, fact_id):
    return _read(db.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone())


def _prepare(data, importing=False):
    _check_fields(data, {"id", "claim", "source", "tags", "status", "expires",
                         "scope", "key", "authorized"})
    status = data.get("status", "pending")
    if status not in ("pending", "confirmed", "disputed", "expired"):
        raise ValueError("Invalid fact status")
    if importing and status != "pending":
        raise ValueError("Batch imports must be pending; review each claim before use")
    expires = data.get("expires")
    if expires is not None:
        if not isinstance(expires, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", expires):
            raise ValueError("expires must be YYYY-MM-DD")
        if date.fromisoformat(expires) < date.today() and status == "confirmed":
            raise ValueError("Cannot confirm an expired fact")
    return {
        "id": _text(data.get("id", uuid4().hex), "id"),
        "claim": _text(data.get("claim"), "claim"),
        "source": _text(data.get("source"), "source"),
        "tags": json.dumps(_strings(data.get("tags", []), "tags"), ensure_ascii=False),
        "status": status,
        "expires": expires,
        "scope": _text(data.get("scope", "profile"), "scope"),
        "key": _text(data["key"], "key") if data.get("key") is not None else None,
        "authorized": _authorization(data, status == "confirmed"),
    }


def _insert(db, facts):
    ids = set()
    for fact in facts:
        fid = fact["id"]
        if fid in ids or db.execute("SELECT 1 FROM facts WHERE id = ?", (fid,)).fetchone():
            raise ValueError(f"Duplicate fact id: {fid}")
        ids.add(fid)
    for fact in facts:
        db.execute("""
            INSERT INTO facts(id, claim, source, tags, status, expires, scope, key, authorized)
            VALUES (:id, :claim, :source, :tags, :status, :expires, :scope, :key, :authorized)
        """, fact)
        # A second version of the same single-valued fact requires review.
        if (fact["key"] and fact["status"] in ("pending", "confirmed")
                and (not fact["expires"] or fact["expires"] >= date.today().isoformat())):
            params = {**fact, "today": date.today().isoformat()}
            active = """
                scope = :scope AND key = :key AND status <> 'expired'
                AND (expires IS NULL OR expires >= :today)
            """
            count = db.execute(f"SELECT COUNT(DISTINCT claim) FROM facts WHERE {active}",
                               params).fetchone()[0]
            if count > 1:
                db.execute(f"UPDATE facts SET status='disputed', authorized=0 WHERE {active}",
                           params)
    return [_get(db, fact["id"]) for fact in facts]


def _review(db, action, payload):
    confirming = action == "fact.confirm"
    _check_fields(payload, {"id", "authorized"} if confirming else {"id"})
    authorized = _authorization(payload, confirming)
    fact = _get(db, _text(payload.get("id"), "id"))
    if fact["status"] == "expired":
        raise ValueError("This fact has expired; add fresh evidence instead")
    if confirming and fact["key"]:
        # Selecting one answer does not discard the alternative source(s).
        db.execute("""
            UPDATE facts SET status='disputed', authorized=0
            WHERE scope=:scope AND key=:key AND claim<>:claim AND status<>'expired'
        """, fact)
    status = {"fact.confirm": "confirmed", "fact.dispute": "disputed",
              "fact.expire": "expired"}[action]
    db.execute("UPDATE facts SET status=?, authorized=? WHERE id=?",
               (status, authorized, fact["id"]))
    return _get(db, fact["id"])


def _relevant(db, job_id):
    if job_id is not None:
        job_id = _text(job_id, "job_id")
    facts = [_read(row) for row in db.execute(
        "SELECT * FROM facts WHERE scope='profile' OR scope=? ORDER BY rowid", (job_id,)
    )]
    # Never silently fall back to a profile answer after a job override expires
    # or is withheld. Replacing it requires an affirmative decision.
    overrides = {f["key"] for f in facts if f["scope"] != "profile" and f["key"]}
    return [f for f in facts if f["scope"] != "profile" or f["key"] not in overrides]


def usable(db, job_id=None):
    return [f for f in _relevant(db, job_id) if f["authorized"] and f["status"] == "confirmed"]


def _profile(db):
    return {row["field"]: json.loads(row["value"])
            for row in db.execute("SELECT * FROM profile_settings ORDER BY field")}


def _set_profile(db, data):
    _check_fields(data, {"targets", "locations", "constraints", "language"})
    settings = []
    for field, value in data.items():
        value = _text(value, field) if field == "language" else _strings(value, field)
        settings.append((field, json.dumps(value, ensure_ascii=False)))
    db.executemany("""
        INSERT INTO profile_settings(field, value) VALUES (?, ?)
        ON CONFLICT(field) DO UPDATE SET value=excluded.value
    """, settings)
    return _profile(db)


def _interview(db, job_id):
    profile = _profile(db)
    prompts = []
    for field, question in (
        ("targets", "Which roles or kinds of work do you want to pursue?"),
        ("locations", "Where would you work, including remote options?"),
        ("constraints", "Are there any non-negotiables to filter on? You can skip this."),
    ):
        if field not in profile:
            prompts.append({"field": field, "question": question})
    facts = _relevant(db, job_id)
    confirmed = {f["key"] for f in facts if f["key"] and f["status"] == "confirmed"}
    grouped = {}
    for fact in facts:
        if fact["status"] == "confirmed" or fact["key"] in confirmed:
            continue
        group = (fact["scope"], fact["key"], None if fact["key"] else fact["id"])
        grouped.setdefault(group, []).append(fact)
    for (scope, key, _), group in grouped.items():
        questions = {
            "expired": "Is there a current source to replace this expired information?",
            "pending": "Is this accurate, and may it be reused in this scope?",
            "disputed": "Which version, if any, is accurate and approved for this scope?",
        }
        status = next((f["status"] for f in group if f["status"] != "expired"), "expired")
        prompts.append({"scope": scope, "key": key, "fact_ids": [f["id"] for f in group],
                        "question": questions[status]})
    if not facts:
        prompts.append({"question": "What is one relevant project, responsibility or skill? "
                                    "What did you do, and what source can support it?"})
    return prompts


def dispatch(db, action, payload):
    """Validate all inputs; no file access, network requests or commits here."""
    if action == "fact.add":
        return _insert(db, [_prepare(payload)])[0]
    if action == "fact.import":
        _check_fields(payload, {"facts"})
        rows = payload.get("facts")
        if not isinstance(rows, list) or not rows:
            raise ValueError("facts must be a non-empty array")
        return _insert(db, [_prepare(row, importing=True) for row in rows])
    if action in ("fact.confirm", "fact.dispute", "fact.expire"):
        return _review(db, action, payload)
    if action == "fact.list":
        _check_fields(payload, {"scope"})
        if "scope" in payload:
            return [_read(row) for row in db.execute(
                "SELECT * FROM facts WHERE scope=? ORDER BY rowid",
                (_text(payload["scope"], "scope"),)
            )]
        return [_read(row) for row in db.execute("SELECT * FROM facts ORDER BY rowid")]
    if action in ("fact.usable", "profile.interview"):
        _check_fields(payload, {"job_id"})
        fn = usable if action == "fact.usable" else _interview
        return fn(db, payload.get("job_id"))
    if action == "profile.get":
        _check_fields(payload, set())
        return _profile(db)
    if action == "profile.set":
        return _set_profile(db, payload)
    raise ValueError(f"Unknown evidence action: {action}")


def render(db):
    """Markdown for a private local KB. Treat imported strings as literal text."""
    lines = ["# Career profile", "", "## Search preferences", ""]
    for field, value in _profile(db).items():
        if isinstance(value, list):
            value = ", ".join(value)
        lines.append(f"    {field}: {' '.join(value.split())}")
    lines.extend(["", "## Confirmed profile evidence", ""])
    for fact in usable(db):
        for field in ("id", "claim", "source", "tags", "key", "expires"):
            value = fact[field]
            if value:
                if isinstance(value, list):
                    value = ", ".join(value)
                lines.append(f"    {field}: {' '.join(value.split())}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
