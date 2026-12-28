"""Local, evidence-backed milestones and descriptive application reports."""

import csv
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone

from . import REPOSITORY
from .store import now, one, required, setting


# A verified host supplies a short affirmative summary, not raw inbox text.
# These checks catch common misclassifications; they cannot verify the source.
PROOF = {
    "submitted": r"application (?:was |has been |successfully )*(?:received|submitted)"
                 r"|received (?:the |your |my )?application|submission confirmed",
    "shortlisted": r"(?:candidate|application|applicant|you|i) (?:was |were |has been |have been |are )*shortlisted"
                   r"|shortlisted (?:you|me|the candidate)|shortlist confirmed",
    "interview": r"interview (?:invitation|invite|scheduled|confirmed|completed|held)"
                 r"|(?:scheduled|confirmed|completed|attended) (?:an? |the |my |your )?interview"
                 r"|invited (?:you |me |the candidate )?(?:to|for) (?:an? |the )?interview",
    "declined": r"application (?:was |has been )?(?:declined|rejected|unsuccessful)"
                r"|(?:employer|recruiter) (?:declined|rejected) (?:the |my |your )?application"
                r"|not (?:be )?(?:moving forward|proceeding) with (?:the |your |my )?application"
                r"|(?:you|candidate|applicant|i) (?:were |was )?not selected",
    "offer": r"(?:job |employment )?offer (?:received|extended|issued)|offered (?:me |you )?the (?:role|job)",
    "withdrawn": r"application (?:was |has been )?withdrawn|withdrew (?:the |my )?application",
    "hired": r"(?:candidate|applicant|i|you) (?:was |were |has been |have been )?hired"
             r"|employment started|started (?:the |my )?job",
}
TERMINAL = {"declined", "withdrawn", "hired"}
PROGRESSION = ("unknown", "submitted", "shortlisted", "interview", "offer")


def _check(p, kind):
    if p.get("verified") is not True or kind not in PROOF:
        raise ValueError("A recognized outcome and explicit verification are required")
    detail = required(p, "detail")
    text = " ".join(detail.lower().split())
    guard = re.sub(r"\bnot (?=(?:be )?(?:moving forward|proceeding|selected)\b)", "", text) \
        if kind == "declined" else text
    uncertain = re.search(
        r"\b(if|maybe|might|may|could|would|possible|pending|unconfirmed|no|never|"
        r"unless|example|hypothetical|tips|alert|cancelled|canceled|cannot|without|not)\b"
        r"|n['’]t\b|\?", guard
    )
    if uncertain or not re.search(r"\b(?:" + PROOF[kind] + r")\b", text):
        raise ValueError("Need a verified affirmative outcome summary, not generic or uncertain mail")
    return detail


def _stamp(p):
    value = required(p, "stamp") if "stamp" in p else now()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value).isoformat()
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Provide an ISO date or a timestamp including its UTC offset")
    return dt.astimezone(timezone.utc).isoformat()


def _earlier_than_attempt(stamp, attempted):
    start = datetime.fromisoformat(attempted).astimezone(timezone.utc)
    if len(stamp) == 10:
        return date.fromisoformat(stamp) < start.date()
    return datetime.fromisoformat(stamp) < start


def _state(previous, kind):
    if previous in TERMINAL:
        if kind in TERMINAL and kind != previous:
            raise ValueError("Conflicting final outcomes: review the source and job identity")
        return previous
    if kind in TERMINAL or PROGRESSION.index(kind) > PROGRESSION.index(previous):
        return kind
    return previous


def _metadata(db, job_id, p):
    row = db.execute("SELECT * FROM outcome_meta WHERE job_id=?", (job_id,)).fetchone()
    data = {}
    for name in ("source", "version"):
        old = row[name] if row else None
        value = required(p, name) if name in p else old
        if old and old != value:
            raise ValueError(f"Conflicting {name}; verify the application identity")
        data[name] = value
    return data


def _first_local_receipt(db, prior, kind):
    if (kind != "submitted" or not prior or prior["state"] != "unknown"
            or prior["route"] not in ("manual", "auto") or not prior["sent_at"]
            or setting(db, "star_prompt", "later") != "later"):
        return False
    # The timeline survives upgrades. Check it in the same writer transaction
    # as the receipt, before adding this event, including for concurrent hosts.
    return db.execute("""
        SELECT 1 FROM timeline t JOIN attempts a ON a.job_id=t.job_id
        WHERE t.kind='submitted' AND a.route IN ('manual','auto') LIMIT 1
    """).fetchone() is None


def _record(db, p):
    if set(p) - {"job_id", "kind", "ref", "detail", "verified", "stamp",
                 "external", "source", "version"}:
        raise ValueError("Unexpected outcome fields")
    job_id, kind, ref = (required(p, k) for k in ("job_id", "kind", "ref"))
    detail, stamp = _check(p, kind), _stamp(p)
    external = p.get("external", False)
    if type(external) is not bool:
        raise ValueError("external must be boolean")
    if one(db, "jobs", job_id)["ambiguous"]:
        raise ValueError("Resolve vacancy identity before attaching outcomes")
    meta = _metadata(db, job_id, p)
    row = db.execute("SELECT * FROM attempts WHERE job_id=?", (job_id,)).fetchone()
    event = db.execute("SELECT * FROM timeline WHERE ref=?", (ref,)).fetchone()
    if event:
        if (event["job_id"] != job_id or event["kind"] != kind or event["evidence"] != detail
                or ("stamp" in p and event["stamp"] != stamp)):
            raise ValueError("Evidence reference already belongs to another event")
        return {"state": row["state"], "job_id": job_id, "duplicate": True}
    if not row or (row["state"] == "held" and external):
        if not external or not meta["source"]:
            raise ValueError("A past application needs external:true and a confirmed source")
        # No invented package, transmission time, or submission event.
        state = kind
        db.execute("INSERT OR REPLACE INTO attempts(job_id,state,route) VALUES(?,?,'external')",
                   (job_id, state))
    else:
        if row["state"] in ("held", "reserved"):
            raise ValueError("Reconcile the unsubmitted reservation first")
        if external and row["route"] != "external":
            raise ValueError("A local attempt already exists; verify its identity")
        if row["sent_at"] and _earlier_than_attempt(stamp, row["sent_at"]):
            raise ValueError("Evidence predates this submission attempt")
        state = _state(row["state"], kind)
        db.execute("UPDATE attempts SET state=? WHERE job_id=?", (state, job_id))
    db.execute("""
        INSERT INTO outcome_meta(job_id, source, version) VALUES(?,?,?)
        ON CONFLICT(job_id) DO UPDATE SET source=excluded.source, version=excluded.version
    """, (job_id, meta["source"], meta["version"]))
    result = {"state": state, "job_id": job_id, "duplicate": False}
    if _first_local_receipt(db, row, kind):
        result["star_reminder"] = (
            "If CareerKit helped, you can star it on GitHub (optional): " + REPOSITORY
        )
    db.execute("INSERT INTO timeline(job_id,kind,stamp,evidence,ref) VALUES(?,?,?,?,?)",
               (job_id, kind, stamp, detail, ref))
    return result


def _applications(db):
    milestones = defaultdict(list)
    for row in db.execute("SELECT * FROM timeline ORDER BY stamp, seq"):
        if row["kind"] in PROOF:
            milestones[row["job_id"]].append(dict(row))
    for row in db.execute("""
        SELECT a.job_id, j.company, j.title, j.url, m.source, m.version,
               a.package, a.state, a.sent_at AS attempted_at
        FROM attempts a JOIN jobs j ON j.id=a.job_id
        LEFT JOIN outcome_meta m ON a.job_id=m.job_id
        WHERE a.state NOT IN ('reserved','held') ORDER BY a.job_id
    """):
        yield {**dict(row), "events": milestones[row["job_id"]]}


def _summary(rows):
    states = Counter(r["state"] for r in rows)
    counts = Counter()
    for row in rows:
        counts.update({e["kind"] for e in row["events"]})
    verified = len(rows) - states["unknown"]
    return {
        "applications": verified, "unknown": states["unknown"],
        "current_states": dict(states),
        "milestones": {k: counts[k] for k in PROOF},
        "interview_rate": round(counts["interview"] / verified, 4) if verified else None,
    }


def _report(db):
    rows = list(_applications(db))
    report = _summary(rows)
    for group, field in (("by_source", "source"), ("by_role", "title"), ("by_version", "version")):
        groups = defaultdict(list)
        for row in rows:
            # A package ID identifies an exact local artifact, not a CV strategy.
            groups[row[field] or "unknown"].append(row)
        report[group] = {key: _summary(items) for key, items in groups.items()}
    tips = []
    if report["unknown"]:
        tips.append("Check unresolved attempts against receipts or portal status before any retry.")
    if report["applications"] and not report["milestones"]["interview"]:
        tips.append("Check missing interview records and review role requirements against your evidence.")
    if report["milestones"]["interview"] and report["milestones"]["declined"]:
        tips.append("Review dated interview notes and explicit employer feedback, where available.")
    tips.append("Compare similar roles and follow-up windows. Counts do not establish a cause.")
    report["recommendations"] = tips
    return report


def dispatch(db, action, payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    if action == "outcome.record":
        return _record(db, payload)
    if action == "outcome.report" and not payload:
        return _report(db)
    if action == "outcome.history" and set(payload) == {"job_id"}:
        job_id = required(payload, "job_id")
        one(db, "jobs", job_id)
        return [dict(row) for row in db.execute(
            "SELECT * FROM timeline WHERE job_id=? ORDER BY stamp, seq", (job_id,)
        )]
    raise ValueError("Invalid outcome action or fields")


def _cell(value):
    if value is None:
        return ""
    # Quoting alone doesn't stop formula evaluation in spreadsheet software.
    probe = unicodedata.normalize("NFKC", value)
    for char in probe:
        if char in "\r\n\t=+-@":
            return "'" + value
        if not (char.isspace() or unicodedata.category(char) in ("Cc", "Cf")):
            break
    return value


def tracker(db):
    """One row per attempted or observed application, with the full milestone trail."""
    columns = ("job_id", "company", "title", "url", "source", "version",
               "package", "state", "attempted_at")
    output = io.StringIO(newline="")
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow([*columns, *PROOF, "events_json"])
    for row in _applications(db):
        dates = defaultdict(list)
        for event in row["events"]:
            dates[event["kind"]].append(event["stamp"])
        cells = [row[name] for name in columns]
        cells.extend("; ".join(dates[kind]) for kind in PROOF)
        cells.append(json.dumps(row["events"], ensure_ascii=False))
        writer.writerow([_cell(value) for value in cells])
    return output.getvalue()
