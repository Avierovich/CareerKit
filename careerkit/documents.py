"""Build local, versioned application and interview folders from reviewed inputs."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from .render import render


_NAMES = {"cv_docx": "CV.docx", "cv_pdf": "CV.pdf", "evidence": "evidence.json",
          "answers": "answers.json", "cover_letter": "cover-letter.txt"}


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or re.search(
        r"[\x00-\x09\x0b-\x1f\ud800-\udfff\ufffe\uffff]", value
    ):
        raise ValueError(f"{field} must be non-empty text; use LF for line breaks.")
    return value


def _items(value, field):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list.")
    return value


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


@contextmanager
def _version(root, category):
    parent = root / category
    if parent.is_symlink() or parent.resolve().parent != root:
        raise ValueError("Unexpected output directory link.")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
    folder = Path(tempfile.mkdtemp(prefix=stamp, dir=parent))
    try:
        yield folder
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _paths(root, folder, names):
    return {key: (folder / name).relative_to(root).as_posix() for key, name in names.items()}


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(root: Path, payload: dict, facts: list[dict], job: dict | None) -> dict:
    """Facts are prefiltered for eligibility by the caller; include only selected facts."""
    root = root.resolve()
    job_id = None if job is None else _text(job.get("id"), "job id")
    if payload.get("job_id", job_id) != job_id:
        raise ValueError("Package job mismatch.")
    paragraphs = [(style, _text(payload.get(key), key))
                  for style, key in (("Title", "name"), ("Subtitle", "headline"), ("Contact", "contact"))]
    allowed = {f["id"]: f for f in facts}
    selected = {}

    def select(ref):
        fact = allowed.get(_text(ref, "fact ID"))
        if not fact or ref in selected:
            raise ValueError(f"Unknown, ineligible or repeated package fact: {ref}")
        claim = _text(fact.get("claim"), "claim")
        selected[ref] = {"id": ref, "claim": claim, "source": _text(fact.get("source"), "source")}
        return claim

    for section in _items(payload.get("sections"), "sections"):
        if not isinstance(section, dict):
            raise ValueError("Each section needs a title and fact IDs.")
        paragraphs.append(("Heading1", _text(section.get("title"), "section title")))
        for ref in _items(section.get("facts"), "section facts"):
            paragraphs.append(("Normal", select(ref)))
    supporting = payload.get("supporting_ids", [])
    if not isinstance(supporting, list):
        raise ValueError("supporting_ids must be a list.")
    for ref in supporting:
        select(ref)
    extras = {}
    if "answers" in payload:
        if not isinstance(payload["answers"], dict):
            raise ValueError("answers must be a JSON object.")
        extras["answers"] = _json(payload["answers"])
    if "cover_letter" in payload:
        extras["cover_letter"] = _text(payload["cover_letter"], "cover_letter")
    with _version(root, "packages") as folder:
        render(folder, paragraphs)
        names = {key: _NAMES[key] for key in ("cv_docx", "cv_pdf", *extras)}
        for key, content in extras.items():
            (folder / names[key]).write_text(content, encoding="utf-8", newline="")
        evidence = {"job_id": job_id, "facts": list(selected.values()), "supporting_ids": supporting,
                    "sha256": {key: _digest(folder / name) for key, name in names.items()}}
        names["evidence"] = _NAMES["evidence"]
        (folder / names["evidence"]).write_text(_json(evidence), encoding="utf-8")
        return _paths(root, folder, names)


def _originals(root, files, job_id):
    # Only the fixed files of one generated package, never arbitrary input paths.
    if not isinstance(files, dict) or not {"cv_docx", "cv_pdf", "evidence"} <= files.keys() <= _NAMES.keys():
        raise ValueError("A recorded application package is required.")
    match = re.fullmatch(r"packages/([0-9]{8}T[0-9]{6}Z-[a-z0-9_]+)/evidence\.json",
                         _text(files["evidence"], "evidence path"))
    if not match:
        raise ValueError("Invalid package path.")
    folder = root / "packages" / match[1]
    for key, relative in files.items():
        path = folder / _NAMES[key]
        if (relative != path.relative_to(root).as_posix() or path.resolve() != path
                or path.is_symlink() or not path.is_file()):
            raise ValueError("Missing or unexpected application file.")
    evidence = json.loads((root / files["evidence"]).read_text(encoding="utf-8"))
    hashes = {key: _digest(root / path) for key, path in files.items() if key != "evidence"}
    if evidence.get("job_id") != job_id or hashes != evidence.get("sha256"):
        raise ValueError("Application files have changed or belong to another job.")
    return evidence


def interview(root: Path, payload: dict, job: dict, files: dict) -> dict:
    """Write private interview notes, referencing the application without editing it."""
    root = root.resolve()
    job_id = _text(job.get("id"), "job id")
    if payload.get("job_id", job_id) != job_id:
        raise ValueError("Interview job mismatch.")
    evidence = _originals(root, files, job_id)
    allowed = {fact["id"] for fact in evidence["facts"]}
    bank = []
    for entry in _items(payload.get("qa"), "qa"):
        if not isinstance(entry, dict):
            raise ValueError("Each Q&A needs a question, answer and fact IDs.")
        question = _text(entry.get("question"), "question")
        answer = _text(entry.get("answer"), "answer")
        refs = _items(entry.get("facts"), "answer facts")
        if any(_text(ref, "fact ID") not in allowed for ref in refs):
            raise ValueError("Interview answers must cite facts from this application.")
        bank.append(f"## {question}\n\n{answer}\n\nApplication evidence: {', '.join(refs)}")
    notes = {
        "brief": f"# {job['title']} at {job['company']}\n\n" + _text(payload.get("brief"), "brief"),
        "qa": "# Practice questions and model answers\n\n" + "\n\n".join(bank),
        "cheat_sheet": "# Interview cheat sheet\n\n" + _text(payload.get("cheat_sheet"), "cheat_sheet"),
        "debrief": "# Interview debrief\n\n" + _text(payload.get("debrief",
            "## What did they ask?\n\n## What worked?\n\n## Gaps to address\n\n## Next steps and dates"), "debrief"),
    }
    priority = payload.get("priority", False)
    if not isinstance(priority, bool):
        raise ValueError("priority must be true or false.")
    if priority:
        notes["questions"] = "# Questions to ask\n\n" + "\n".join(
            "- " + _text(q, "question") for q in _items(payload.get("questions"), "questions"))
        notes["plan_90_days"] = "# First 90 days\n\n" + _text(payload.get("plan_90_days"), "plan_90_days")
    elif "questions" in payload or "plan_90_days" in payload:
        raise ValueError("Set priority to true to include questions and the 90-day plan.")
    with _version(root, "interviews") as folder:
        names = {key: key + ".md" for key in notes}
        for key, content in notes.items():
            (folder / names[key]).write_text(content + "\n", encoding="utf-8")
        names["evidence"] = "evidence.json"
        (folder / names["evidence"]).write_text(_json({**evidence, "originals": files}), encoding="utf-8")
        return _paths(root, folder, names)
