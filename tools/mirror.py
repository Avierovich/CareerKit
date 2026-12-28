"""Mechanically materialize the Claude Code edition of project-local skills."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def mirror(check):
    original = ROOT / ".agents/skills"
    target = ROOT / ".claude/skills"
    index = {p.relative_to(original): p.read_bytes() for p in original.glob("*/SKILL.md")}
    if len(index) != 12 or set(p.relative_to(target) for p in target.glob("*/SKILL.md")) - index.keys():
        raise SystemExit("Unexpected skill set")
    pairs = {target / rel: src for rel, src in index.items()}
    pairs[ROOT / "CLAUDE.md"] = (ROOT / "AGENTS.md").read_bytes().replace(
        b".agents/skills", b".claude/skills")
    for filename, data in pairs.items():
        if filename.is_file() and filename.read_bytes() == data:
            continue
        if check:
            raise SystemExit("Host instructions differ: " + filename.name)
        if filename.is_symlink() or not filename.resolve().is_relative_to(ROOT):
            raise SystemExit("Unexpected output path")
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(data)
    print(f"Aligned {len(index)} skills and two project entry points.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    mirror(parser.parse_args().check)
