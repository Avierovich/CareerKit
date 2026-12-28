"""Assemble a clean local preview from the reviewed, explicit text-only manifest."""
import argparse
import hashlib
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from mirror import ROOT, mirror

MAC = "Start Here.command"
WINDOWS = "Start Here.cmd"
SPECIAL = {MAC, WINDOWS, "LICENSE", ".gitattributes", ".gitignore", "release-files.txt"}
REQUIRED = SPECIAL | {"careerkit/__init__.py", "careerkit/setup.py"}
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
    if entries != sorted(set(entries)) or not REQUIRED.issubset(entries):
        raise ValueError("Check manifest order, duplicates and required release paths")
    selected = {}
    for relative in entries:
        path = ROOT / relative
        if (path.resolve() != path or not path.is_file() or not path.is_relative_to(ROOT)
                or "\\" in relative or ":" in relative or path.relative_to(ROOT).as_posix() != relative
                or relative.startswith(".github/")
                or (path.suffix not in {".md", ".py", ".json", ".yml", ".toml"}
                    and relative not in SPECIAL)):
            raise ValueError("Invalid release entry: " + relative)
        body = path.read_text(encoding="utf-8")
        for number, line in enumerate(body.splitlines(), 1):
            if any(rule.search(line) for rule in RULES):
                raise ValueError(f"Potential private content in {relative}:{number}. Review manually")
        if path.suffix == ".md":
            for link in re.findall(r"\]\(([^)]+)\)", body):
                if "://" not in link and not (path.parent / link).resolve().is_file():
                    raise ValueError("Missing local documentation: " + link)
        # read_text normalizes all checkout styles to LF. Build a native batch
        # file even when packaging on a Mac and keep the shell shebang LF-only.
        if relative == WINDOWS:
            body = body.replace("\n", "\r\n")
        selected[relative] = body.encode("utf-8")
    return selected


def release_name(data):
    source = data["careerkit/__init__.py"].decode("utf-8")
    versions = re.findall(r'^__version__ = "([0-9]+\.[0-9]+\.[0-9]+(?:-rc[0-9]+)?)"$', source, re.M)
    if len(versions) != 1:
        raise ValueError("Expected one release version")
    return "CareerKit-" + versions[0]


def mode(relative):
    return 0o100755 if relative == MAC else 0o100644


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, help="A new or existing folder outside the project")
    args = parser.parse_args()
    data = files()
    name = release_name(data)
    print(len(data), "reviewed paths checked; do a separate manual privacy review.")
    if not args.out:
        return
    dest = args.out.resolve()
    if dest.is_relative_to(ROOT):
        raise ValueError("Keep build products outside the source folder")
    dest.mkdir(exist_ok=True, parents=True)
    archive = dest / (name + ".zip")
    # Store the small text files directly to avoid platform zlib differences.
    with ZipFile(archive, "x") as z:
        for rel, raw in data.items():
            entry = ZipInfo(name + "/" + rel, (2026, 1, 1, 0, 0, 0))
            entry.external_attr = mode(rel) << 16
            entry.create_system = 3
            z.writestr(entry, raw)
    with ZipFile(archive) as z:
        if z.testzip() or z.namelist() != [name + "/" + k for k in data]:
            raise ValueError("Release contents differ from reviewed files")
        for item, (rel, expected) in zip(z.infolist(), data.items()):
            if (item.create_system != 3 or item.external_attr >> 16 != mode(rel)
                    or z.read(item) != expected):
                raise ValueError("Release content or permissions differ: " + rel)
    print("SHA-256:", hashlib.sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
