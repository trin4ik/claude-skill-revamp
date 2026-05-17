#!/usr/bin/env python3
"""Generate refactor summary for a skill: before/after revamp-metrics + changelog entry.

Reads:
- <skill-dir>/revamp-metrics/*-before-refactor.json (latest one)
- <skill-dir>/revamp-metrics/*-after-refactor.json (latest one)
- <skill-dir>/references/changelog.json (latest entry)
- git log for files touched

Outputs markdown summary to stdout. Useful as final step of skill-revamp workflow
(step 11) — для отчёта user'у и git commit message.

Usage:
  summary.py <skill-dir>
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def latest_metric(metrics_dir: Path, context: str) -> dict | None:
    """Find most recent revamp-metrics file matching context slug."""
    if not metrics_dir.exists():
        return None
    candidates = sorted(
        metrics_dir.glob(f"*-{context}.json"),
        key=lambda p: p.stem,
        reverse=True,
    )
    if not candidates:
        return None
    return json.loads(candidates[0].read_text())


def latest_changelog_entry(changelog_path: Path) -> dict | None:
    if not changelog_path.exists():
        return None
    data = json.loads(changelog_path.read_text())
    return data[-1] if data else None


def fmt_tokens_diff(before: dict, after: dict) -> str:
    """Render token comparison table."""
    b = before["tokens"]
    a = after["tokens"]
    lines = ["| Section | Before | After | Δ |", "|---|---:|---:|---:|"]

    def row(label: str, bv: int, av: int):
        delta = av - bv
        sign = "+" if delta > 0 else ""
        lines.append(f"| {label} | {bv} | {av} | {sign}{delta} |")

    row("frontmatter description", b["frontmatter_description"], a["frontmatter_description"])
    row("SKILL.md body", b["skill_md_body"], a["skill_md_body"])

    # References: union of keys
    all_refs = sorted(set(b["references"].keys()) | set(a["references"].keys()))
    for ref in all_refs:
        row(f"references/{ref}", b["references"].get(ref, 0), a["references"].get(ref, 0))

    row("**TOTAL**", b["total"], a["total"])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("skill_dir", help="Path to skill directory")
    args = p.parse_args()

    skill_dir = Path(args.skill_dir).resolve()
    skill_name = skill_dir.name

    metrics_dir = skill_dir / "revamp-metrics"
    before = latest_metric(metrics_dir, "before-refactor")
    after = latest_metric(metrics_dir, "after-refactor")

    changelog_path = skill_dir / "references" / "changelog.json"
    last_change = latest_changelog_entry(changelog_path)

    print(f"# Refactor summary: {skill_name}\n")

    if last_change:
        print(f"**Когда:** {last_change.get('date', '?')}  ")
        print(f"**Автор:** {last_change.get('author', '?')}  ")
        print(f"**Тип:** {last_change.get('type', '?')}\n")
        print(f"**Что сделали:** {last_change.get('summary', '?')}\n")
        if last_change.get("context"):
            print(f"**Контекст:** {last_change['context']}\n")
        if last_change.get("original"):
            print(f"**Изначальный trigger:** > {last_change['original']}\n")
        if last_change.get("files_touched"):
            print("**Затронуто файлов:**\n")
            for f in last_change["files_touched"]:
                print(f"- `{f}`")
            print()
    else:
        print("_(нет записей в changelog.json)_\n")

    if before and after:
        print("## Метрики токенов\n")
        print(fmt_tokens_diff(before, after))
        delta_total = after["tokens"]["total"] - before["tokens"]["total"]
        pct = (delta_total / before["tokens"]["total"] * 100) if before["tokens"]["total"] else 0
        verdict = "сжатие" if delta_total < 0 else "разрастание"
        print(f"\n**Итог:** {verdict} на {abs(delta_total)} токенов ({abs(pct):.1f}%).\n")
    elif before:
        print("## Метрики токенов\n_(после-refactor замер отсутствует — запустить `measure.py --save --context=after-refactor`)_\n")
    elif after:
        print("## Метрики токенов\n_(до-refactor замер отсутствует — сравнения нет)_\n")
    else:
        print("## Метрики токенов\n_(замеров нет в `revamp-metrics/`)_\n")

    # Git changes (last 10 commits touching this skill)
    try:
        rel_path = str(skill_dir).replace(str(Path.cwd()) + "/", "")
        log = subprocess.check_output(
            ["git", "log", "--oneline", "-10", "--", str(skill_dir)],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if log:
            print("## Последние коммиты\n")
            print("```")
            print(log)
            print("```")
    except Exception:
        pass


if __name__ == "__main__":
    main()
