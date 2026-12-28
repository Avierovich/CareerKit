"""Local review, permission and one-attempt protocol for a cooperating browser host."""
import json
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from . import discovery, documents, evidence
from .store import (digest, hash_files, now, one, put, required, setting, uid)

REVIEWS = {"role", "evidence", "layout", "readability"}
FIELDS = {"name", "contact", "cv", "profile", "answers", "letter", "location",
          "work_history", "education", "salary", "sensitive", "terms"}


def moment(value):
    date = datetime.fromisoformat(value)
    if date.tzinfo is None:
        raise ValueError("Include UTC offset")
    return date


def strings(p, key):
    items = p.get(key)
    if not isinstance(items, list) or not items or not all(
        isinstance(i, str) and i.strip() for i in items
    ):
        raise ValueError(f"Provide a list of {key}")
    return sorted({s.strip() for s in items})


def policy(db, action, p):
    old = setting(db, "policy")
    if action == "policy.get":
        return old
    new = dict(old)
    if action == "policy.pause":
        new["paused"] = True
        put(db, "schedule", {"history": setting(db, "schedule", {}).get("history", [])})
    elif action == "policy.resume":
        if p.get("confirmed") is not True:
            raise ValueError("Explicit resume required")
        new["paused"] = False
    elif action == "policy.set":
        mode = required(p, "mode")
        new = {"mode": mode, "paused": old["paused"]}
        if mode not in ("manual", "high-fit", "hands-off"):
            raise ValueError("Invalid application mode")
        if mode != "manual":
            if p.get("confirmed") is not True:
                raise ValueError("Explicit user authorization needed")
            for key in ("hosts", "fields", "titles"):
                new[key] = strings(p, key)
            if not set(new["fields"]) <= FIELDS - {"sensitive", "terms"}:
                raise ValueError("Unexpected or individually approved data fields")
            limit = p.get("daily_limit")
            cut = p.get("threshold", 0 if mode == "hands-off" else None)
            if type(limit) is not int or limit < 1 or type(cut) is not int or not 0 <= cut <= 100:
                raise ValueError("Specify a positive daily_limit and a 0–100 threshold")
            expires = required(p, "expires")
            if moment(expires) <= moment(now()):
                raise ValueError("Expired authorization")
            new.update(expires=expires, threshold=cut, daily_limit=limit,
                       restrictions=required(p, "restrictions"))
    else:
        raise ValueError("Invalid policy action")
    new["revision"] = old["revision"] + 1
    put(db, "policy", new)
    db.execute("UPDATE attempts SET state='held',ticket=NULL WHERE state='reserved'")
    return new


def context(db, job_id):
    job = one(db, "jobs", job_id)
    score = discovery.dispatch(db, "job.score", {"id": job_id})
    return job, score


def proof(db, job_id, ids):
    available = {row["id"]: row for row in evidence.usable(db, job_id)}
    if not ids or not set(ids) <= set(available):
        raise ValueError("A referenced claim is missing, expired or no longer authorized")
    return {key: digest(available[key]) for key in ids}


def package(db, root, a, p):
    if a == "package.build":
        job_id = p.get("job_id")
        job = one(db, "jobs", job_id) if job_id is not None else None
        selected = [fid for s in p["sections"] for fid in s["facts"]]
        selected.extend(p.get("supporting_ids", []))
        refs = proof(db, job_id, selected)
        files = documents.build(root, p, evidence.usable(db, job_id), job)
        sums = hash_files(root, files)
        key = uid()
        db.execute("INSERT INTO packages VALUES(?,?,?,?,?,?,?,NULL)",
                   (key, job_id, json.dumps(files), json.dumps(sums), json.dumps(refs),
                    digest(job), now()))
        return {"package": key, "files": files, "checksums": sums}
    key = required(p, "package")
    pkg = one(db, "packages", key)
    if a == "package.get":
        for field in ("files", "checksums", "selected", "reviewed"):
            if pkg[field]:
                pkg[field] = json.loads(pkg[field])
        return pkg
    if a != "package.review":
        raise ValueError("Unknown package action")
    if set(strings(p, "checks")) != REVIEWS or p.get("passed") is not True:
        raise ValueError("Review role, evidence, layout and readability first")
    fresh(db, root, pkg)
    review = {"note": required(p, "note"), "at": now(),
              "independent": p.get("independent") is True}
    db.execute("UPDATE packages SET reviewed=? WHERE id=?", (json.dumps(review), key))
    return review


def fresh(db, root, pkg):
    job_id = pkg["job_id"]
    job = one(db, "jobs", job_id) if job_id is not None else None
    refs = json.loads(pkg["selected"])
    if proof(db, job_id, refs) != refs or digest(job) != pkg["vacancy"]:
        raise ValueError("Evidence or vacancy changed. Rebuild and review")
    if hash_files(root, json.loads(pkg["files"])) != json.loads(pkg["checksums"]):
        raise ValueError("Document changed. Rebuild and review")


def check(db, root, key, destination, fields, route, p):
    rules = setting(db, "policy")
    if rules["paused"]:
        raise ValueError("Paused")
    url = urlsplit(destination)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.port not in (None, 443) or "\\" in destination
            or any(c.isspace() for c in destination) or url.query or url.fragment):
        raise ValueError("Provide the verified HTTPS destination without query, token or fragment")
    if not set(fields) <= FIELDS or "cv" not in fields:
        raise ValueError("Invalid disclosure list")
    pkg = one(db, "packages", key)
    if not pkg["reviewed"] or pkg["job_id"] is None:
        raise ValueError("A reviewed vacancy package is required")
    if destination != discovery._url(destination) or not db.execute(
            "SELECT 1 FROM job_aliases WHERE job_id=? AND alias=?",
            (pkg["job_id"], destination)).fetchone():
        raise ValueError("Use an exact verified canonical vacancy link from job.get")
    fresh(db, root, pkg)
    job, score = context(db, pkg["job_id"])
    if not score["eligible"] or any(
        x["required"] and x["state"] != "met" for x in score["checks"]
    ):
        raise ValueError("Resolve outstanding eligibility or identity checks first")
    if p.get("verified") is not True or p.get("unresolved") != []:
        raise ValueError("Verify the site, vacancy, facts, terms and all constraints first")
    if route == "auto":
        if rules["mode"] == "manual" or moment(rules["expires"]) <= moment(now()):
            raise ValueError("Automatic authority missing or expired")
        if (url.hostname not in rules["hosts"] or job["title"] not in rules["titles"]
                or not set(fields) <= set(rules["fields"])
                or p.get("policy_revision") != rules["revision"]
                or score["fit"] is None or score["fit"] < rules["threshold"]):
            raise ValueError("Outside approved scope")
        count = db.execute("""SELECT COUNT(*) FROM attempts WHERE route='auto'
            AND (state='reserved' OR substr(sent_at,1,10)=?) AND job_id<>?""",
                           (now()[:10], job["id"])).fetchone()[0]
        if count >= rules["daily_limit"]:
            raise ValueError("Daily UTC limit reached")
    elif route != "manual" or p.get("approved") is not True:
        raise ValueError("Explicit approval needed for this package, disclosure and destination")
    return pkg, rules


def event(db, job_id, kind, ref, detail, stamp=None):
    db.execute("INSERT INTO timeline(job_id,kind,stamp,evidence,ref) VALUES(?,?,?,?,?)",
               (job_id, kind, stamp or now(), detail, ref))


def apply(db, root, action, p):
    job_id = required(p, "job_id")
    row = db.execute("SELECT * FROM attempts WHERE job_id=?", (job_id,)).fetchone()
    if action == "apply.status":
        return {"state": row["state"] if row else "none",
                "package": row["package"] if row else None,
                "events": [dict(x) for x in db.execute(
                    "SELECT kind, stamp FROM timeline WHERE job_id=? ORDER BY seq", (job_id,))]}
    if action == "apply.reserve":
        if row and row["state"] != "held":
            raise ValueError("Prior or concurrent attempt: inspect apply.status, never retry blindly")
        key = required(p, "package")
        target = required(p, "destination")
        fields = strings(p, "fields")
        route = required(p, "route")
        pkg, rules = check(db, root, key, target, fields, route, p)
        if pkg["job_id"] != job_id:
            raise ValueError("Wrong vacancy")
        ticket = uid()
        db.execute("INSERT OR REPLACE INTO attempts VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (job_id, key, required(p, "owner"), target, "reserved", ticket,
                    rules["revision"], now(), None, json.dumps(fields), route))
        event(db, job_id, "reserved", uid(), key)
        return {"ticket": ticket, "package": key, "destination": target,
                "fields": fields, "state": "reserved", "files": json.loads(pkg["files"])}
    if not row or row["state"] != "reserved" or (
        row["ticket"] != required(p, "ticket") or row["owner"] != required(p, "owner")
    ):
        raise ValueError("No matching live reservation")
    if action == "apply.cancel":
        if p.get("not_sent") is not True:
            raise ValueError("A cancellation requires certainty that no submission was attempted")
        db.execute("UPDATE attempts SET state='held',ticket=NULL WHERE job_id=?", (job_id,))
        event(db, job_id, "held", uid(), "Cancelled before submission")
        return {"state": "held"}
    if action not in ("apply.check", "apply.commit"):
        raise ValueError("Unknown attempt operation")
    if (moment(now()) - moment(row["started"]) >= timedelta(minutes=30) or
            row["revision"] != setting(db, "policy")["revision"] or
            required(p, "destination") != row["destination"] or
            strings(p, "fields") != json.loads(row["fields"])):
        raise ValueError("Expired or changed scope. Recheck before acting")
    pkg, _ = check(db, root, row["package"], row["destination"], json.loads(row["fields"]),
                   row["route"], {**p, "approved": True})
    if action == "apply.check":
        return {"state": "reserved", "checksums": json.loads(pkg["checksums"])}
    if (p.get("review_matches") is not True or
            p.get("upload_sha256") != json.loads(pkg["checksums"])["cv_pdf"]):
        raise ValueError("Exact PDF upload and final answers must match")
    # Consume the ticket before returning the single-click instruction to the host.
    # A lost process/response can strand an attempt, never cause an automatic retry.
    db.execute("UPDATE attempts SET state='unknown',ticket=NULL,sent_at=? WHERE job_id=?",
               (now(), job_id))
    event(db, job_id, "unknown", uid(), "One click permitted; result not yet observed")
    return {"state": "unknown", "next": "Submit once now. No retry; record a verified receipt."}
