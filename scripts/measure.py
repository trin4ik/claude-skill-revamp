#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "tiktoken>=0.5.0",
# ]
# ///
"""Token budget measurement for a skill via tiktoken (cl100k_base).

Counts tokens for:
- frontmatter description (extracted from SKILL.md YAML frontmatter)
- SKILL.md body (after frontmatter)
- each references/*.md and references/*.json
- total

Usage:
  measure.py <skill-dir>                                   # preview to stdout
  measure.py <skill-dir> --save --context=<slug>           # save to revamp-metrics/
  measure.py <skill-dir> --save --context=<slug> --summary="<short note>"

Output format (single measurement):
{
  "skill_name": "prod-rollback",
  "measured_at": "2026-05-17T19:50:00+03:00",
  "context": "before-refactor",
  "summary": "baseline before оптимизации",
  "tokens": {
    "frontmatter_description": 312,
    "skill_md_body": 850,
    "references": {"procedures.md": 1450},
    "total": 2612
  },
  "tokenizer": "tiktoken-cl100k_base"
}

Run via uv (https://docs.astral.sh/uv/) — script auto-installs tiktoken on first run.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import tiktoken


def parse_skill_md(content: str) -> tuple[str, str]:
    """Split SKILL.md into (description, body)."""
    m = re.match(r"^---\n(.*?)\n---\n(.*)", content, re.DOTALL)
    if not m:
        return "", content
    frontmatter = m.group(1)
    body = m.group(2)

    # Multiline block scalar: "description: |\n  line\n  line\n\n  more\n"
    # Block ends at first line with indent < base (or EOF/next top-level key).
    # Empty lines INSIDE the block are part of it (don't break the match).
    desc_match = re.search(
        r"^description:\s*\|?\s*\n((?:[ \t]+.*\n|[ \t]*\n)+)",
        frontmatter,
        re.MULTILINE,
    )
    if desc_match:
        raw = desc_match.group(1)
        # Strip up to 4 leading spaces/tabs (YAML standard indent)
        lines = [re.sub(r"^[ \t]{1,4}", "", ln) for ln in raw.splitlines()]
        description = "\n".join(lines).strip()
    else:
        inline = re.search(r"^description:\s*(.+)$", frontmatter, re.MULTILINE)
        description = inline.group(1).strip() if inline else ""

    return description, body.strip()


ENC = tiktoken.get_encoding("cl100k_base")


def count(text: str) -> int:
    if not text.strip():
        return 0
    return len(ENC.encode(text))


def measure_skill(skill_dir: Path) -> dict:
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        print(f"ERROR: no SKILL.md at {skill_dir}", file=sys.stderr)
        sys.exit(1)

    description, body = parse_skill_md(skill_md.read_text())

    result = {
        "skill_name": skill_dir.name,
        "tokens": {
            "frontmatter_description": count(description),
            "skill_md_body": count(body),
            "references": {},
        },
        "tokenizer": "tiktoken-cl100k_base",
    }

    refs_dir = skill_dir / "references"
    if refs_dir.exists():
        # Recursive glob — subdirs (например references/pipelines/) тоже считаем.
        # Key — относительный путь от references/ (например 'pipelines/go-gate.md').
        for ref_file in sorted(refs_dir.rglob("*")):
            if ref_file.is_file() and ref_file.suffix in (".md", ".json"):
                rel = str(ref_file.relative_to(refs_dir))
                result["tokens"]["references"][rel] = count(ref_file.read_text())

    total = (
        result["tokens"]["frontmatter_description"]
        + result["tokens"]["skill_md_body"]
        + sum(result["tokens"]["references"].values())
    )
    result["tokens"]["total"] = total

    return result


def main():
    p = argparse.ArgumentParser(description="Measure token budget of a skill")
    p.add_argument("skill_dir", help="Path to skill directory (contains SKILL.md)")
    p.add_argument("--save", action="store_true", help="Save to <skill-dir>/revamp-metrics/")
    p.add_argument("--context", default="manual", help="Slug for measurement context")
    p.add_argument("--summary", default="", help="Short human-readable note")
    args = p.parse_args()

    skill_dir = Path(args.skill_dir).resolve()
    result = measure_skill(skill_dir)

    try:
        ts_iso = subprocess.check_output(["date", "-Iseconds"], text=True).strip()
    except Exception:
        ts_iso = time.strftime("%Y-%m-%dT%H:%M:%S")

    result["measured_at"] = ts_iso
    result["context"] = args.context
    if args.summary:
        result["summary"] = args.summary

    out = json.dumps(result, indent=2, ensure_ascii=False)
    print(out)

    if args.save:
        metrics_dir = skill_dir / "revamp-metrics"
        metrics_dir.mkdir(exist_ok=True)
        gi = metrics_dir / ".gitignore"
        if not gi.exists():
            gi.write_text("*\n!.gitignore\n")
        ts_filename = time.strftime("%Y-%m-%d-%H%M")
        filename = f"{ts_filename}-{args.context}.json"
        (metrics_dir / filename).write_text(out)
        print(f"\nSaved: {metrics_dir / filename}", file=sys.stderr)


if __name__ == "__main__":
    main()
