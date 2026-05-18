#!/usr/bin/env python3
"""Inside-container eval runner.

Runs `claude -p` per query in parallel via ThreadPoolExecutor, parses
stream-json output, detects whether the target skill was invoked AND
extracts cost / token / duration metrics from the final result event.

Inputs:
  /evals/trigger_eval.json
  /workspace/.claude/skills/<skill-name>/SKILL.md
  env CLAUDE_CODE_OAUTH_TOKEN
  env SKILL_NAME, RUNS, WORKERS, MODEL, TIMEOUT, TRIGGER_THRESHOLD, LEVEL, DEBUG

Output:
  /results/report.json — full per-query results + per-run metrics
  /results/debug/q*.{jsonl,txt}  — only if DEBUG=1
  stdout: short JSON summary (single line — parsed by outside wrapper)
"""

import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DEBUG = os.environ.get("DEBUG") == "1"


SKILL_DIR_RE = re.compile(r"/skills/([^/]+)/")


def extract_usage(stream_text: str) -> dict:
    """Parse all tool calls from stream-json. Returns dict with:
    - skills_invoked: list of skill names from Skill tool calls (in order)
    - skill_reads: list of skill names from Read on /skills/<name>/SKILL.md
    - claude_md_reads: list of paths to CLAUDE.md / AGENTS.md files Read
    - tool_calls: {tool_name: count} for all tool_use events
    """
    skills_invoked: list[str] = []
    skill_reads: list[str] = []
    claude_md_reads: list[str] = []
    tool_calls: dict[str, int] = {}

    for line in stream_text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "assistant":
            continue
        for content in event.get("message", {}).get("content", []):
            if content.get("type") != "tool_use":
                continue
            tool_name = content.get("name", "")
            tool_input = content.get("input", {})
            tool_calls[tool_name] = tool_calls.get(tool_name, 0) + 1

            if tool_name == "Skill":
                s = tool_input.get("skill", "")
                if s:
                    skills_invoked.append(s)
            elif tool_name == "Read":
                fp = tool_input.get("file_path", "")
                m = SKILL_DIR_RE.search(fp)
                if m and fp.endswith("SKILL.md"):
                    skill_reads.append(m.group(1))
                elif fp.endswith(("CLAUDE.md", "AGENTS.md")):
                    claude_md_reads.append(fp)

    return {
        "skills_invoked": skills_invoked,
        "skill_reads": skill_reads,
        "claude_md_reads": claude_md_reads,
        "tool_calls": tool_calls,
    }


def detect_trigger_from_usage(usage: dict, skill_name: str) -> bool:
    """Trigger = target skill invoked via Skill tool OR read via Read on its SKILL.md."""
    return skill_name in usage["skills_invoked"] or skill_name in usage["skill_reads"]


def parse_metrics(stream_text: str) -> dict | None:
    """Extract metrics from the final 'result' event of stream-json output."""
    last_result = None
    for line in stream_text.splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "result":
            last_result = ev
    if not last_result:
        return None
    usage = last_result.get("usage") or {}
    return {
        "duration_ms": last_result.get("duration_ms"),
        "duration_api_ms": last_result.get("duration_api_ms"),
        "num_turns": last_result.get("num_turns"),
        "total_cost_usd": last_result.get("total_cost_usd"),
        "subtype": last_result.get("subtype"),
        "is_error": last_result.get("is_error", False),
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cache_read_input_tokens": usage.get("cache_read_input_tokens"),
        "cache_creation_input_tokens": usage.get("cache_creation_input_tokens"),
    }


def run_query(query: str, skill_name: str, model: str, timeout: int, idx: int = 0) -> dict:
    """Return {'triggered', 'returncode', 'wall_sec', 'metrics', 'usage'}."""
    cmd = [
        "claude", "-p", query,
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--model", model,
        "--disallowed-tools", "Bash,Edit,Write,NotebookEdit,Task,WebFetch,WebSearch",
    ]
    t0 = time.time()
    triggered = False
    returncode = -1
    metrics = None
    usage = {"skills_invoked": [], "skill_reads": [], "claude_md_reads": [], "tool_calls": {}}
    stdout = ""
    stderr = ""
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=timeout, text=True, cwd="/workspace",
        )
        stdout = proc.stdout
        stderr = proc.stderr
        returncode = proc.returncode
        if proc.returncode != 0:
            print(f"  ! [exit {proc.returncode}] q{idx}: {query[:60]}", file=sys.stderr)
            print(f"    stderr: {proc.stderr.strip()[:300]}", file=sys.stderr)
        usage = extract_usage(proc.stdout)
        triggered = detect_trigger_from_usage(usage, skill_name)
        metrics = parse_metrics(proc.stdout)
    except subprocess.TimeoutExpired:
        print(f"  ! [timeout {timeout}s] q{idx}: {query[:60]}", file=sys.stderr)
    except Exception as e:
        print(f"  ! [exception] q{idx}: {query[:60]}: {e}", file=sys.stderr)
    wall_sec = round(time.time() - t0, 2)

    if DEBUG:
        dump = Path("/results/debug")
        dump.mkdir(exist_ok=True, parents=True)
        (dump / f"q{idx:03d}_stdout.jsonl").write_text(stdout)
        (dump / f"q{idx:03d}_stderr.txt").write_text(stderr)
        (dump / f"q{idx:03d}_meta.txt").write_text(
            f"query: {query}\nreturncode: {returncode}\nwall_sec: {wall_sec}\n"
            f"triggered: {triggered}\nusage: {json.dumps(usage, indent=2, ensure_ascii=False)}\n"
            f"metrics: {json.dumps(metrics, indent=2)}\n"
        )

    return {
        "triggered": triggered,
        "returncode": returncode,
        "wall_sec": wall_sec,
        "metrics": metrics,
        "usage": usage,
    }


def show_tree(label: str, path: str, max_depth: int = 3) -> None:
    print(f"\n=== {label}: {path} ===", file=sys.stderr)
    p = Path(path)
    if not p.exists():
        print("  (does not exist)", file=sys.stderr)
        return
    for root, dirs, files in os.walk(path):
        depth = len(Path(root).relative_to(path).parts)
        if depth > max_depth:
            dirs.clear()
            continue
        indent = "  " * depth
        print(f"{indent}{Path(root).name}/", file=sys.stderr)
        for f in sorted(files):
            print(f"{indent}  {f}", file=sys.stderr)


def aggregate_metrics(per_run: list[dict]) -> dict:
    """Sum/avg metrics over all runs (skip None metrics — failed calls)."""
    valid = [r["metrics"] for r in per_run if r.get("metrics")]
    if not valid:
        return {"calls_with_metrics": 0}

    def s(key):
        return sum((m.get(key) or 0) for m in valid)

    return {
        "calls_with_metrics": len(valid),
        "calls_with_error_subtype": sum(1 for m in valid if m.get("is_error")),
        "total_cost_usd": round(s("total_cost_usd"), 6),
        "total_input_tokens": s("input_tokens"),
        "total_output_tokens": s("output_tokens"),
        "total_cache_read_tokens": s("cache_read_input_tokens"),
        "total_cache_creation_tokens": s("cache_creation_input_tokens"),
        "total_duration_api_ms": s("duration_api_ms"),
        "total_duration_ms": s("duration_ms"),
        "avg_num_turns": round(sum(m.get("num_turns") or 0 for m in valid) / len(valid), 2),
    }


def aggregate_usage(per_run: list[dict], target_skill: str) -> dict:
    """Aggregate tool/skill usage across runs.
    Returns:
    - tool_calls: {tool: total_count}
    - skills_used: {skill: count_of_runs_invoked_or_read}  (per-run unique)
    - claude_md_used: bool (any run Read CLAUDE.md/AGENTS.md)
    - competitors: {skill: count} — other skills invoked WHEN target not invoked
    """
    tool_totals: dict[str, int] = {}
    skill_counts: dict[str, int] = {}
    claude_md_used_count = 0
    competitor_counts: dict[str, int] = {}

    for r in per_run:
        u = r.get("usage") or {}
        for t, n in (u.get("tool_calls") or {}).items():
            tool_totals[t] = tool_totals.get(t, 0) + n
        skills_in_run = set(u.get("skills_invoked", [])) | set(u.get("skill_reads", []))
        for s in skills_in_run:
            skill_counts[s] = skill_counts.get(s, 0) + 1
        if u.get("claude_md_reads"):
            claude_md_used_count += 1
        # Competitors: skills invoked when target was NOT among them
        if target_skill not in skills_in_run and skills_in_run:
            for s in skills_in_run:
                competitor_counts[s] = competitor_counts.get(s, 0) + 1

    return {
        "tool_calls_total": tool_totals,
        "skills_used": skill_counts,
        "claude_md_reads_run_count": claude_md_used_count,
        "competitors_when_target_missed": competitor_counts,
    }


def main():
    skill_name = os.environ["SKILL_NAME"]
    runs = int(os.environ.get("RUNS", "2"))
    workers = int(os.environ.get("WORKERS", "4"))
    model = os.environ.get("MODEL", "claude-sonnet-4-6")
    timeout = int(os.environ.get("TIMEOUT", "180"))
    threshold = float(os.environ.get("TRIGGER_THRESHOLD", "0.5"))
    level = os.environ.get("LEVEL", "unknown")

    if not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        print("ERROR: CLAUDE_CODE_OAUTH_TOKEN env var not set", file=sys.stderr)
        sys.exit(2)

    skill_path = Path(f"/workspace/.claude/skills/{skill_name}/SKILL.md")
    if not skill_path.exists():
        print(f"ERROR: skill not mounted at {skill_path}", file=sys.stderr)
        sys.exit(3)

    if DEBUG:
        show_tree("WORKSPACE", "/workspace")
        show_tree("HOME (/root/.claude)", "/root/.claude")
        show_tree("EVALS", "/evals")
        print("\n=== claude --version ===", file=sys.stderr)
        v = subprocess.run(["claude", "--version"], capture_output=True, text=True)
        print(v.stdout.strip(), file=sys.stderr)
        print("", file=sys.stderr)

    eval_set = json.loads(Path("/evals/trigger_eval.json").read_text())

    print(f"[{level}] skill={skill_name} queries={len(eval_set)} runs={runs} workers={workers} model={model}",
          file=sys.stderr)

    per_query_runs: dict[str, list[dict]] = {}
    by_query: dict[str, dict] = {}

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {}
        idx = 0
        for item in eval_set:
            for _ in range(runs):
                fut = ex.submit(run_query, item["query"], skill_name, model, timeout, idx)
                futures[fut] = item
                idx += 1
        done = 0
        total = len(futures)
        for fut in as_completed(futures):
            item = futures[fut]
            q = item["query"]
            by_query[q] = item
            per_query_runs.setdefault(q, []).append(fut.result())
            done += 1
            if done % 5 == 0:
                print(f"  [{level}] progress: {done}/{total}", file=sys.stderr)
    elapsed = round(time.time() - t0, 1)

    results = []
    order = {item["query"]: i for i, item in enumerate(eval_set)}
    for q, run_list in per_query_runs.items():
        item = by_query[q]
        triggers = [r["triggered"] for r in run_list]
        rate = sum(triggers) / len(triggers)
        should = item["should_trigger"]
        passed = (should and rate >= threshold) or (not should and rate < threshold)
        results.append({
            "query": q,
            "should_trigger": should,
            "trigger_rate": rate,
            "triggers": sum(triggers),
            "runs": len(triggers),
            "pass": passed,
            "per_run": run_list,
            "agg": aggregate_metrics(run_list),
            "usage_agg": aggregate_usage(run_list, skill_name),
        })
    results.sort(key=lambda r: order.get(r["query"], 999))

    passed = sum(1 for r in results if r["pass"])
    total = len(results)
    pos = [r for r in results if r["should_trigger"]]
    neg = [r for r in results if not r["should_trigger"]]

    all_runs = [run for r in results for run in r["per_run"]]
    overall_metrics = aggregate_metrics(all_runs)
    overall_usage = aggregate_usage(all_runs, skill_name)

    output = {
        "skill_name": skill_name,
        "level": level,
        "model": model,
        "runs_per_query": runs,
        "workers": workers,
        "elapsed_sec": elapsed,
        "summary": {
            "total": total, "passed": passed, "failed": total - passed,
            "positives": {"total": len(pos), "passed": sum(1 for r in pos if r["pass"])},
            "negatives": {"total": len(neg), "passed": sum(1 for r in neg if r["pass"])},
            "metrics": overall_metrics,
            "usage": overall_usage,
        },
        "results": results,
    }

    Path("/results").mkdir(exist_ok=True)
    Path("/results/report.json").write_text(json.dumps(output, indent=2, ensure_ascii=False))
    print(f"[{level}] DONE: {passed}/{total} pass, "
          f"${overall_metrics.get('total_cost_usd', 0):.4f}, "
          f"{overall_metrics.get('total_input_tokens', 0)}+{overall_metrics.get('total_output_tokens', 0)} tok, "
          f"{elapsed:.0f}s",
          file=sys.stderr)

    # stdout: single-line summary for the outside wrapper
    print(json.dumps({
        "level": level,
        "passed": passed,
        "total": total,
        "positives": output["summary"]["positives"],
        "negatives": output["summary"]["negatives"],
        "elapsed_sec": elapsed,
        "cost_usd": overall_metrics.get("total_cost_usd", 0),
        "tokens_in": overall_metrics.get("total_input_tokens", 0),
        "tokens_out": overall_metrics.get("total_output_tokens", 0),
    }))


if __name__ == "__main__":
    main()
