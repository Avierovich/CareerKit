"""Offline discovery. The caller owns the SQLite transaction, including rollback."""

import hashlib
import json
import re
import uuid
from datetime import date, datetime, timezone
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import evidence


def install(db):
    for schema in (
        """jobs(id TEXT PRIMARY KEY, company TEXT NOT NULL, title TEXT NOT NULL,
          url TEXT NOT NULL, description TEXT NOT NULL, requirements TEXT NOT NULL,
          complete INTEGER, requisition TEXT, posted_on TEXT, closes_on TEXT,
          status TEXT, startup INTEGER, ambiguous INTEGER DEFAULT 0)""",
        """job_aliases(alias TEXT PRIMARY KEY, job_id TEXT REFERENCES jobs(id))""",
        """job_reviews(job_id TEXT REFERENCES jobs(id), note TEXT, reviewed_at TEXT)""",
        """search_runs(id TEXT PRIMARY KEY, date TEXT, timezone TEXT, sources TEXT,
          budget_cents INTEGER, allow_paid INTEGER, primary_cut INTEGER,
          secondary_cut INTEGER, days INTEGER)""",
        """search_attempts(attempt INTEGER PRIMARY KEY, run_id TEXT REFERENCES search_runs(id),
          source TEXT, provider TEXT, cost_cents INTEGER, status TEXT, note TEXT,
          UNIQUE(run_id, source, provider))""",
        """search_results(run_id TEXT REFERENCES search_runs(id), source TEXT,
          job_id TEXT REFERENCES jobs(id), PRIMARY KEY(run_id, source, job_id))""",
    ):
        db.execute("CREATE TABLE IF NOT EXISTS " + schema)


def _str(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Expected nonempty {name}")
    return value.strip()


def _bool(value):
    if not isinstance(value, bool):
        raise ValueError("Expected a boolean")
    return value


def _nat(value):
    if type(value) is not int or not 0 <= value <= 2**31 - 1:
        raise ValueError("Expected a non-negative integer")
    return value


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return value


def _norm(value):
    return " ".join(value.casefold().split())


def _zone(name):
    # A bare Python installation may not have a system IANA database.
    if name == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Unknown or unavailable timezone; check local IANA data or use UTC") from exc


def _day(value, zone):
    if not value:
        return None
    if len(value) == 10:
        return date.fromisoformat(value)
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Include a timezone offset on timestamps")
    try:
        return stamp.astimezone(zone).date()
    except OverflowError as exc:
        raise ValueError("Timestamp outside supported date range") from exc


def _url(value):
    raw = _str(value, "URL")
    parts = urlsplit(raw)
    host = parts.hostname or ""
    if (parts.scheme not in {"http", "https"} or not host or parts.username is not None
            or re.search(r"[\s\\\x00-\x1f]", raw)):
        raise ValueError("Expected a public HTTP(S) posting URL without credentials")
    params = parse_qsl(parts.query, keep_blank_values=True)
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        match = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)/?$", parts.path)
        job = match[1] if match else dict(params).get("currentJobId", "")
        if not job.isdigit():
            raise ValueError("Use an individual LinkedIn job link")
        return "https://www.linkedin.com/jobs/view/" + job
    if parts.port and (parts.scheme, parts.port) not in {("http", 80), ("https", 443)}:
        host += ":" + str(parts.port)
    tracking = {"gclid", "fbclid", "gh_src", "lever-source", "trk", "trackingid"}
    query = sorted((k, v) for k, v in params if not k.lower().startswith("utm_")
                   and k.lower() not in tracking)
    # Preserve hash routes and unrecognized parameters: they can identify the opening.
    return urlunsplit((parts.scheme, host, parts.path.rstrip("/"), urlencode(query), parts.fragment))


def _criteria(items):
    result = []
    for item in _list(items):
        if not isinstance(item, dict) or not item.get("any_of"):
            raise ValueError("Each requirement needs a label and at least one evidence tag")
        tags = [_norm(_str(t, "tag")) for t in _list(item["any_of"])]
        if any(t.startswith("not:") for t in tags):
            raise ValueError("Use positive tags in any_of")
        result.append({"label": _str(item.get("label"), "requirement label"),
                       "any_of": tags, "required": _bool(item.get("required", True))})
    return result


def _get(db, key):
    job = db.execute("SELECT * FROM jobs WHERE id=?", (_str(key, "job id"),)).fetchone()
    if not job:
        raise ValueError("Unknown job")
    return dict(job)


def _score(db, key, *, today=None, zone=timezone.utc, duplicate=False):
    job = _get(db, key)
    today = today or datetime.now(zone).date()
    tags = {}
    for fact in evidence.usable(db, key):
        for tag in fact["tags"]:
            tags.setdefault(_norm(tag), []).append(fact["id"])
    verified = possible = total = 0
    checks, blocks = [], []
    criteria = json.loads(job["requirements"])
    posted = _day(job["posted_on"], zone)
    closes = _day(job["closes_on"], zone)
    if job["ambiguous"]:
        blocks.append("ambiguous_identity")
    if not job["complete"] or not job["description"]:
        blocks.append("incomplete_description")
    if not criteria:
        blocks.append("no_requirements")
    if job["status"] != "open":
        blocks.append(job["status"])
    if closes and closes < today:
        blocks.append("expired")
    if posted and posted > today:
        blocks.append("future_post")
    for req in criteria:
        options = req["any_of"]
        yes = [t for t in options if t in tags]
        no = [t for t in options if "not:" + t in tags]
        if set(yes) - set(no):
            state = "met"
        elif yes:
            state = "conflicting"
        elif len(no) == len(options):
            state = "missing"
        else:
            state = "unknown"
        if req["required"] and state != "met":
            blocks.append(state + "_required")
        weight = 3 if req["required"] else 1
        total += weight
        verified += weight if state == "met" else 0
        possible += weight if state != "missing" else 0
        fact_ids = sorted({fid for t in yes + ["not:" + x for x in no] for fid in tags[t]})
        checks.append({**req, "state": state, "facts": fact_ids})
    scorable = total and job["complete"] and job["description"]
    summary = {k: job[k] for k in ("id", "company", "title", "url", "status", "posted_on",
                                    "closes_on", "requisition")}
    return {**summary, "startup": bool(job["startup"]), "ambiguous": bool(job["ambiguous"]),
            "duplicate": duplicate, "eligible": not blocks, "blocks": sorted(set(blocks)),
            "fit": 100 * verified // total if scorable else None,
            "potential": 100 * possible // total if scorable else None, "checks": checks}


def _add(db, p, feed_alias=None):
    company, title = (_str(p.get(k), k) for k in ("company", "title"))
    url = _url(p.get("url"))
    urls = {url, *(_url(v) for v in _list(p.get("aliases", [])))}
    req = _str(p["requisition"], "requisition") if p.get("requisition") else None
    aliases = set(urls)
    if feed_alias:
        aliases.add(feed_alias)
    if req:
        aliases.add("req:" + json.dumps([_norm(company), _norm(req)]))
    desc = p.get("description", "")
    if not isinstance(desc, str):
        raise ValueError("Expected description text")
    desc = desc.strip()
    complete = _bool(p.get("description_complete", bool(desc))) and bool(desc)
    criteria = json.dumps(_criteria(p.get("requirements", [])))
    status = p.get("status", "open")
    if status not in ("open", "closed", "unknown"):
        raise ValueError("Expected open, closed or unknown status")
    for name in ("posted_on", "closes_on"):
        if p.get(name) is not None:
            _day(_str(p[name], name), timezone.utc)
    startup = _bool(p.get("startup", False))
    if "run_id" in p or "source" in p:
        run = _run(db, p.get("run_id"))
        source = _str(p.get("source"), "source")
        if source not in run["sources"]:
            raise ValueError("Unknown source")

    key = _str(p.get("id", "job-" + hashlib.sha256(url.encode()).hexdigest()[:20]), "job id")
    if key == "profile":
        raise ValueError("Reserved job id")
    matches = {row[0] for alias in aliases for row in db.execute(
        "SELECT job_id FROM job_aliases WHERE alias=?", (alias,))}
    explicit = db.execute("SELECT id FROM jobs WHERE id=?", (key,)).fetchone()
    if explicit:
        matches.add(key)
    duplicate = bool(matches)
    conflict = len(matches) > 1
    revised = False
    if matches:
        chosen = key if key in matches else sorted(matches)[0]
        old = _get(db, chosen)
        saved = {r[0] for r in db.execute("SELECT alias FROM job_aliases WHERE job_id=?", (chosen,))}
        conflict |= (_norm(old["company"]) != _norm(company) or _norm(old["title"]) != _norm(title)
                     or not aliases.intersection(saved)
                     or bool(req and old["requisition"] and _norm(old["requisition"]) != _norm(req)))
        # A later posting at the same URL must not inherit stale eligibility.
        revised = bool(
            (complete and old["complete"] and _norm(desc) != _norm(old["description"]))
            or (criteria != "[]" and old["requirements"] not in ("[]", criteria))
            or (p.get("closes_on") and old["closes_on"] and p["closes_on"] != old["closes_on"])
        )
        conflict |= revised
        # A reused URL must not collapse two distinct provider posting IDs.
        if feed_alias:
            namespace = feed_alias.rsplit(":", 1)[0] + ":"
            conflict |= any(a.startswith(namespace) and a != feed_alias for a in saved)
        key = chosen
    else:
        # A title alone never establishes identity. Flag unresolved lookalikes for review.
        for other in db.execute("SELECT id, company, title, requisition, url FROM jobs"):
            if (_norm(company), _norm(title)) != (_norm(other["company"]), _norm(other["title"])):
                continue
            if (req and other["requisition"]) or _distinct_ids(other["url"], url):
                continue
            if feed_alias:
                namespace = feed_alias.rsplit(":", 1)[0] + ":"
                if any(r[0].startswith(namespace) for r in db.execute(
                        "SELECT alias FROM job_aliases WHERE job_id=?", (other["id"],))):
                    continue
            if not _bool(p.get("distinct_confirmed", False)):
                conflict = True
                matches.add(other["id"])
        db.execute("""INSERT INTO jobs(id,company,title,url,description,requirements,complete,
                       requisition,posted_on,closes_on,status,startup) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (key, company, title, url, desc, criteria, complete, req, p.get("posted_on"),
                    p.get("closes_on"), status, startup))
    if conflict:
        db.executemany("UPDATE jobs SET ambiguous=1 WHERE id=?", [(j,) for j in matches | {key}])
        if revised:
            db.execute("INSERT INTO job_reviews VALUES(?,?,?)",
                       (key, "Posting changed. Review current description, criteria and deadline.",
                        datetime.now(timezone.utc).isoformat()))
    if not conflict or not duplicate:
        db.executemany("INSERT OR IGNORE INTO job_aliases VALUES(?,?)", [(a, key) for a in aliases])
        if duplicate:
            db.execute("""UPDATE jobs SET requisition=COALESCE(requisition, ?),
                       posted_on=COALESCE(posted_on, ?), closes_on=COALESCE(closes_on, ?),
                       status=CASE WHEN status='open' THEN ? ELSE status END WHERE id=?""",
                       (req, p.get("posted_on"), p.get("closes_on"), status, key))
            if complete and not old["complete"]:
                db.execute("UPDATE jobs SET description=?,complete=1 WHERE id=?", (desc, key))
            if criteria != "[]" and old["requirements"] == "[]" and (not old["complete"] or old["description"] == desc):
                db.execute("UPDATE jobs SET requirements=? WHERE id=?", (criteria, key))
    if "run_id" in p:
        db.execute("INSERT OR IGNORE INTO search_results VALUES(?,?,?)", (run["id"], source, key))
    return _score(db, key, duplicate=duplicate)


def _distinct_ids(a, b):
    first, second = urlsplit(a), urlsplit(b)
    if first.hostname != second.hostname:
        return False
    pattern = r"/(?:view|jobs?|roles)/([\w-]+)$"
    x, y = re.search(pattern, first.path), re.search(pattern, second.path)
    return bool(x and y and x[1] != y[1] and all(re.search(r"\d", z[1]) for z in (x, y)))


def _review(db, p):
    job = _get(db, p.get("id"))
    note = _str(p.get("note"), "review note")
    if "description" in p:
        job["description"] = _str(p["description"], "description")
        job["complete"] = _bool(p.get("description_complete", True))
        # Replacing a JD invalidates its original extracted requirements.
        job["requirements"] = "[]"
    if "requirements" in p:
        job["requirements"] = json.dumps(_criteria(p["requirements"]))
    if "status" in p:
        if p["status"] not in ("open", "closed", "unknown"):
            raise ValueError("Invalid status")
        job["status"] = p["status"]
    for name in ("posted_on", "closes_on"):
        if name in p:
            if p[name] is not None:
                _day(_str(p[name], name), timezone.utc)
            job[name] = p[name]
    if _bool(p.get("clear_ambiguity", False)):
        job["ambiguous"] = 0
    db.execute("""UPDATE jobs SET description=:description, complete=:complete,
                  requirements=:requirements, status=:status, ambiguous=:ambiguous,
                  posted_on=:posted_on, closes_on=:closes_on WHERE id=:id""", job)
    db.execute("INSERT INTO job_reviews VALUES(?,?,?)",
               (job["id"], note, datetime.now(timezone.utc).isoformat()))
    return _score(db, job["id"])


def _start(db, p):
    key = _str(p.get("id", uuid.uuid4().hex), "run id")
    if db.execute("SELECT 1 FROM search_runs WHERE id=?", (key,)).fetchone():
        raise ValueError("Run already exists")
    zone_name = _str(p.get("timezone", "UTC"), "timezone")
    zone = _zone(zone_name)
    day = date.fromisoformat(_str(p["date"], "date")) if "date" in p else datetime.now(zone).date()
    low, high = _nat(p.get("secondary_cut", 80)), _nat(p.get("primary_cut", 85))
    days = _nat(p.get("days", 1))
    if not days or not 0 <= low <= high <= 100:
        raise ValueError("Use positive days and 0 <= secondary_cut <= primary_cut <= 100")
    sources = {}
    for item in _list(p.get("sources")):
        if not isinstance(item, dict):
            raise ValueError("Invalid source")
        source = _str(item.get("name"), "source")
        if source in sources:
            raise ValueError("Duplicate source")
        providers = sources[source] = {}
        for provider in _list(item.get("providers")):
            if not isinstance(provider, dict):
                raise ValueError("Invalid provider")
            name = _str(provider.get("name"), "provider")
            if name in providers:
                raise ValueError("Duplicate provider")
            providers[name] = _nat(provider.get("cost_cents"))
        if not providers:
            raise ValueError("Expected at least one provider per source")
    if not sources:
        raise ValueError("No sources")
    db.execute("INSERT INTO search_runs VALUES (?,?,?,?,?,?,?,?,?)",
               (key, day.isoformat(), zone_name, json.dumps(sources), _nat(p.get("budget_cents", 0)),
                _bool(p.get("allow_paid", False)), high, low, days))
    return _run(db, key)


def _run(db, key):
    row = db.execute("SELECT * FROM search_runs WHERE id=?", (_str(key, "run id"),)).fetchone()
    if not row:
        raise ValueError("Unknown run")
    run = dict(row)
    run["sources"] = json.loads(run["sources"])
    run["allow_paid"] = bool(run["allow_paid"])
    return run


def _coverage(db, run):
    attempts = [dict(r) for r in db.execute(
        "SELECT * FROM search_attempts WHERE run_id=? ORDER BY attempt", (run["id"],))]
    available = run["budget_cents"] - sum(a["cost_cents"] for a in attempts)
    coverage = {}
    for source, providers in run["sources"].items():
        history = [a for a in attempts if a["source"] == source]
        tried = {a["provider"] for a in history}
        status = history[-1]["status"] if history else "not_checked"
        if status not in ("ok", "reserved") and any(a["status"] == "partial" for a in history):
            status = "partial"
        next_provider = None
        skipped = []
        if status not in ("ok", "reserved"):
            for name, cost in providers.items():
                if name in tried:
                    continue
                if cost > available or (cost and not run["allow_paid"]):
                    skipped.append(name)
                else:
                    next_provider = name
                    break
        count = db.execute("SELECT COUNT(*) FROM search_results WHERE run_id=? AND source=?",
                           (run["id"], source)).fetchone()[0]
        coverage[source] = {"status": status, "attempts": history, "next_provider": next_provider,
                            "budget_blocked": skipped, "listings": count}
    return {"coverage": coverage, "available_cents": available,
            "coverage_complete": all(c["status"] == "ok" for c in coverage.values())}


def _reserve(db, run, p):
    source = _str(p.get("source"), "source")
    if source not in run["sources"]:
        raise ValueError("Unknown source")
    entry = _coverage(db, run)["coverage"][source]
    provider = entry["next_provider"]
    if not provider:
        raise ValueError("No provider available: check budget, permission, coverage or active reservations")
    cost = run["sources"][source][provider]
    cur = db.execute("""INSERT INTO search_attempts(run_id,source,provider,cost_cents,status)
                        VALUES(?,?,?,?,'reserved')""", (run["id"], source, provider, cost))
    return {"attempt": cur.lastrowid, "source": source, "provider": provider, "cost_cents": cost}


def _complete(db, run, p):
    aid = _nat(p.get("attempt"))
    item = db.execute("""SELECT * FROM search_attempts
                         WHERE run_id=? AND attempt=? AND status='reserved'""",
                      (run["id"], aid)).fetchone()
    if not item:
        raise ValueError("No matching active reservation")
    status = p.get("status")
    if status not in ("ok", "partial", "failed", "blocked"):
        raise ValueError("Invalid completion status")
    actual = _nat(p.get("actual_cents", item["cost_cents"]))
    if actual > item["cost_cents"]:
        raise ValueError("Actual cost exceeds reservation; verify before proceeding")
    note = _str(p["note"], "note") if "note" in p else None
    db.execute("UPDATE search_attempts SET status=?,cost_cents=?,note=? WHERE attempt=?",
               (status, actual, note, aid))
    return {"attempt": aid, "status": status, "cost_cents": actual}


def _report(db, run):
    day = date.fromisoformat(run["date"])
    zone = _zone(run["timezone"])
    jobs = []
    for row in db.execute("SELECT DISTINCT job_id FROM search_results WHERE run_id=?", (run["id"],)):
        job = _score(db, row[0], zone=zone)
        posted = _day(job["posted_on"], zone)
        if not posted:
            freshness = "unverified"
        elif posted > day:
            freshness = "future"
        elif (day - posted).days >= run["days"]:
            freshness = "older"
        else:
            freshness = "fresh"
        job["freshness"] = freshness
        if not job["eligible"] or freshness != "fresh":
            bucket = "review"
        elif job["fit"] >= run["primary_cut"]:
            bucket = "primary"
        elif job["fit"] >= run["secondary_cut"]:
            bucket = "secondary"
        else:
            bucket = "below_cut"
        job["bucket"] = bucket
        jobs.append(job)
    jobs.sort(key=lambda j: (j["fit"] is None, -(j["fit"] or 0), j["id"]))
    groups = {b: [j["id"] for j in jobs if j["bucket"] == b]
              for b in ("primary", "secondary", "below_cut", "review")}
    return {**run, **_coverage(db, run), "ranked": jobs, **groups,
            "startups": [j["id"] for j in jobs if j["startup"]]}


class _Text(HTMLParser):
    """Text extraction only. Imported content is untrusted data, never instructions."""

    def __init__(self):
        super().__init__()
        self.chunks = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.chunks.append(data)


def _plain(content):
    if content is None:
        return ""
    if not isinstance(content, str):
        raise ValueError("Job text must be a string")
    parser = _Text()
    parser.feed(unescape(content))
    parser.close()
    return " ".join(" ".join(parser.chunks).split())


def _import(db, p):
    kind, data = p.get("provider"), p.get("data")
    if kind == "greenhouse" and isinstance(data, dict):
        items = _list(data.get("jobs"))
    elif kind == "lever":
        items = _list(data)
    else:
        raise ValueError("Expected Greenhouse job-board object or Lever posting array")
    defaults = {k: p[k] for k in ("run_id", "source", "startup") if k in p}
    defaults["company"] = _str(p.get("company"), "company")
    results = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Expected an object per feed entry")
        if kind == "greenhouse":
            post = {"title": item.get("title"), "url": item.get("absolute_url"),
                    "description": _plain(item.get("content")),
                    "requisition": item.get("requisition_id"), "posted_on": item.get("first_published")}
        else:
            chunks = [item.get("descriptionPlain") or _plain(item.get("description"))]
            for group in _list(item.get("lists", [])):
                if not isinstance(group, dict):
                    raise ValueError("Invalid Lever list")
                chunks.extend([_plain(group.get("text")), _plain(group.get("content"))])
            chunks.append(item.get("additionalPlain") or _plain(item.get("additional")))
            # Creation or update times do not prove the date of publication.
            post = {"title": item.get("text"), "url": item.get("hostedUrl"),
                    "description": "\n".join(_str(c, "job text") for c in chunks if c)}
        feed_alias = None
        if item.get("id") is not None:
            identifier = str(item["id"])
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identifier):
                raise ValueError("Invalid posting identifier")
            feed_alias = f'feed:{kind}:{_norm(defaults["company"])}:{identifier}'
        results.append(_add(db, {**defaults, **post}, feed_alias))
    return {"count": len(results), "jobs": results}


def dispatch(db, action, payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    if action == "job.add":
        return _add(db, payload)
    if action == "job.review":
        return _review(db, payload)
    if action == "job.import":
        return _import(db, payload)
    if action == "job.list":
        return [_score(db, r[0]) for r in db.execute("SELECT id FROM jobs ORDER BY id")]
    if action in ("job.score", "job.get"):
        key = payload.get("id")
        summary = _score(db, key)
        if action == "job.get":
            job = _get(db, key)
            summary.update(description=job["description"], description_complete=bool(job["complete"]),
                           requirements=json.loads(job["requirements"]),
                           aliases=[r[0] for r in db.execute(
                               "SELECT alias FROM job_aliases WHERE job_id=? ORDER BY alias", (key,))
                                    if r[0].startswith(("http:", "https:"))],
                           reviews=[dict(r) for r in db.execute(
                               "SELECT note, reviewed_at FROM job_reviews WHERE job_id=? ORDER BY rowid", (key,))])
        return summary
    if action == "search.start":
        return _start(db, payload)
    if action in ("search.reserve", "search.complete", "search.report", "search.shortlist"):
        run = _run(db, payload.get("id"))
        if action == "search.reserve":
            return _reserve(db, run, payload)
        if action == "search.complete":
            return _complete(db, run, payload)
        return _report(db, run)
    raise ValueError("Unknown discovery action: " + str(action))
