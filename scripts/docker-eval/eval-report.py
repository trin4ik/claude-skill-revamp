#!/usr/bin/env python3
"""Generate a markdown eval report from docker-eval results dir.

Reads <results_root>/{L1,L2,L3}/report.json and trigger_eval.json,
outputs a markdown summary suitable for commit messages, PR descriptions,
or skill-revamp changelog context.

Usage:
  eval-report.py <results_root> <eval_set_path>
"""

import json
import sys
from pathlib import Path


def fmt_int(n):
    if n is None:
        return "-"
    return f"{n:,}".replace(",", "_")


def fmt_cost(c):
    if c is None:
        return "-"
    return f"${c:.4f}"


def cell(level_report, query):
    """Return '✓ 2/2' or '✗ 0/2' etc. for one query in one level."""
    for r in level_report["results"]:
        if r["query"] == query:
            mark = "✓" if r["pass"] else "✗"
            return f'{mark} {r["triggers"]}/{r["runs"]}'
    return "-"


def main():
    if len(sys.argv) < 3:
        print("Usage: eval-report.py <results_root> <eval_set_path>", file=sys.stderr)
        sys.exit(1)

    results_root = Path(sys.argv[1])
    eval_set_path = Path(sys.argv[2])
    eval_set = json.loads(eval_set_path.read_text())

    # Load reports for each level present
    levels = []
    reports = {}
    for lvl_dir in sorted(results_root.iterdir()):
        if not lvl_dir.is_dir():
            continue
        rep = lvl_dir / "report.json"
        if not rep.exists():
            continue
        levels.append(lvl_dir.name)
        reports[lvl_dir.name] = json.loads(rep.read_text())

    if not levels:
        print("No report.json found under", results_root, file=sys.stderr)
        sys.exit(2)

    first = reports[levels[0]]
    skill_name = first["skill_name"]
    model = first["model"]
    runs = first["runs_per_query"]
    workers = first.get("workers", "?")
    ts = results_root.name.replace("docker-", "")

    out = []
    out.append(f"# Eval report: {skill_name}")
    out.append("")
    out.append(f"**Timestamp:** `{ts}`  ")
    out.append(f"**Model:** `{model}`  ")
    out.append(f"**Runs/query:** {runs}  ")
    out.append(f"**Workers:** {workers}  ")
    out.append(f"**Levels:** {', '.join(levels)}")
    out.append("")

    # --- Summary table ---
    out.append("## Summary")
    out.append("")
    out.append("| Lvl | Pass | Pos | Neg | Time | Tokens (in+out)         | Cost |")
    out.append("|---|---:|---:|---:|---:|---:|---:|")
    tot_cost = 0.0; tot_in = 0; tot_out = 0; max_time = 0
    for lvl in levels:
        d = reports[lvl]
        s = d["summary"]
        m = s.get("metrics", {})
        tin = m.get("total_input_tokens", 0) or 0
        tout = m.get("total_output_tokens", 0) or 0
        cost = m.get("total_cost_usd", 0) or 0
        t = d.get("elapsed_sec", 0)
        tot_cost += cost; tot_in += tin; tot_out += tout
        max_time = max(max_time, t)
        out.append(
            f'| **{lvl}** | {s["passed"]}/{s["total"]} '
            f'| {s["positives"]["passed"]}/{s["positives"]["total"]} '
            f'| {s["negatives"]["passed"]}/{s["negatives"]["total"]} '
            f'| {t:.0f}s | {fmt_int(tin)}+{fmt_int(tout)} ({fmt_int(tin+tout)}) '
            f'| {fmt_cost(cost)} |'
        )
    out.append(
        f'| **TOTAL** | | | | {max_time:.0f}s | '
        f'{fmt_int(tot_in)}+{fmt_int(tot_out)} ({fmt_int(tot_in+tot_out)}) | '
        f'{fmt_cost(tot_cost)} |'
    )
    out.append("")

    # --- Per-query table ---
    out.append("## Per-query (positives)")
    out.append("")
    headers = ["#", "Query"] + levels
    out.append("| " + " | ".join(headers) + " |")
    out.append("|---|---|" + "|".join(["---"] * len(levels)) + "|")
    pos_items = [(i, x) for i, x in enumerate(eval_set, 1) if x["should_trigger"]]
    for idx, item in pos_items:
        q = item["query"]
        cells = [cell(reports[lvl], q) for lvl in levels]
        out.append(f"| {idx} | {q} | " + " | ".join(cells) + " |")
    out.append("")

    out.append("## Per-query (negatives — should NOT trigger)")
    out.append("")
    out.append("| " + " | ".join(headers) + " |")
    out.append("|---|---|" + "|".join(["---"] * len(levels)) + "|")
    neg_items = [(i, x) for i, x in enumerate(eval_set, 1) if not x["should_trigger"]]
    for idx, item in neg_items:
        q = item["query"]
        cells = [cell(reports[lvl], q) for lvl in levels]
        out.append(f"| {idx} | {q} | " + " | ".join(cells) + " |")
    out.append("")

    # --- Highlights: queries that ✗ in any level ---
    failed_any = set()
    for lvl in levels:
        for r in reports[lvl]["results"]:
            if not r["pass"]:
                failed_any.add(r["query"])
    if failed_any:
        out.append("## Failures (query is ✗ in at least one level)")
        out.append("")
        for q in failed_any:
            statuses = []
            for lvl in levels:
                statuses.append(f"{lvl}: {cell(reports[lvl], q)}")
            expected = next((it["should_trigger"] for it in eval_set if it["query"] == q), None)
            should = "trigger" if expected else "NOT trigger"
            out.append(f"- **{q}** (should {should}) — " + ", ".join(statuses))
        out.append("")

    # --- Notes slot ---
    out.append("## Notes")
    out.append("")
    out.append("<!-- Заполняется вручную: интерпретация regression'ов, что планируется чинить, etc. -->")
    out.append("")

    print("\n".join(out))


if __name__ == "__main__":
    main()
