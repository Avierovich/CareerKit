"""Assemble a clean local preview from the reviewed, explicit text-only manifest."""
import argparse
import hashlib
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from mirror import ROOT, mirror

NAME = "CareerKit-0.1.0-rc1"
RULES = [
    re.compile(r"(?i)[/\\](?:Users|home|private/var|var/folders|tmp)[/\\][^/\s\\]+"),
    re.compile(r"(?i)(?:sk-[\w-]{18,}|gh[pousr]_[\w-]{20,}|BEGIN [A-Z ]*PRIVATE KEY)"),
    re.compile(r"(?i)\b(?:token|api_key|password|authorization)\s*[:=]\s*[\"'](?!true|false)[\w./+=-]{12,}"),
    re.compile(r"(?i)[\w.+-]+@(?!example\.(?:org|invalid|com|net)\b)[\w.-]+\.[a-z]{2,}"),
    re.compile(r"(?i)\b(?:\+?\d[\d -]{9,}\d)\b")
]


def files():
    mirror(True)
    entries = (ROOT / "release-files.txt").read_text(encoding="utf-8").splitlines()
    if entries != sorted(set(entries)) or "release-files.txt" not in entries:
        raise ValueError("Check manifest order and duplicate paths")
    selected = {}
    for relative in entries:
        path = ROOT / relative
        if (path.resolve() != path or not path.is_file() or not path.is_relative_to(ROOT)
                or "\\" in relative or ":" in relative or path.relative_to(ROOT).as_posix() != relative
                or (path.suffix not in {".md", ".py", ".json", ".yml", ".toml"}
                    and relative not in {"LICENSE", ".gitignore", "release-files.txt"})):
            raise ValueError("Invalid release entry: " + relative)
        body = path.read_text(encoding="utf-8")
        for number, line in enumerate(body.splitlines(), 1):
            if any(rule.search(line) for rule in RULES):
                raise ValueError(f"Potential private content in {relative}:{number}. Review manually")
        if path.suffix == ".md":
            for link in re.findall(r"\]\(([^)]+)\)", body):
                if "://" not in link and not (path.parent / link).resolve().is_file():
                    raise ValueError("Missing local documentation: " + link)
        selected[relative] = body.encode("utf-8")
    return selected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, help="A new or existing folder outside the project")
    args = parser.parse_args()
    data = files()
    print(len(data), "reviewed paths checked; do a separate manual privacy review.")
    if not args.out:
        return
    dest = args.out.resolve()
    if dest.is_relative_to(ROOT):
        raise ValueError("Keep build products outside the source folder")
    dest.mkdir(exist_ok=True, parents=True)
    archive = dest / (NAME + ".zip")
    with ZipFile(archive, "x") as z:
        for rel, raw in data.items():
            entry = ZipInfo(NAME + "/" + rel, (2026, 1, 1, 0, 0, 0))
            entry.external_attr = 0o100644 << 16
            entry.create_system = 3
            z.writestr(entry, raw, compress_type=ZIP_DEFLATED)
    with ZipFile(archive) as z:
        if z.testzip() or len(z.namelist()) != len(data) or any(
                z.read(NAME + "/" + k) != v for k, v in data.items()):
            raise ValueError("Release contents differ from reviewed files")
    print("SHA-256:", hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
