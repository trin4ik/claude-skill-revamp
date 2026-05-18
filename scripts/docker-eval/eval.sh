#!/usr/bin/env bash
# Outside-host wrapper: bootstrap auth, build image (per local claude version),
# orchestrate 1-3 isolated containers (L1/L2/L3), summarize.
#
# Usage:
#   eval.sh --skill <path-to-skill-dir> [--levels L1,L2,L3] [--runs 2]
#           [--workers 4] [--model claude-sonnet-4-6] [--project-dir <path>]
#
# Levels:
#   L1 — only the target skill (clean /root/.claude, no project AGENTS.md/CLAUDE.md)
#   L2 — L1 + global ~/.claude/skills/ + ~/.claude/CLAUDE.md (resolves symlinks)
#   L3 — L2 + project .claude/skills/ (siblings) + project AGENTS.md + CLAUDE.md
#   L4 — project только (siblings + AGENTS.md + CLAUDE.md), БЕЗ global —
#        как у другого разработчика в команде без твоего personal setup
#
# Containers run in parallel (one per level). One OAuth token shared across all.

set -euo pipefail

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
SKILL_REVAMP_DIR="$( cd "$SCRIPT_DIR/../.." && pwd )"
CONFIG_FILE="$SKILL_REVAMP_DIR/config.json"

# --- defaults ---
SKILL_DIR=""
LEVELS="L1,L2,L3"
RUNS=2
WORKERS=4
MODEL="claude-sonnet-4-6"
PROJECT_DIR=""
TIMEOUT=180
DEBUG=0
DOCKER_CONTEXT_OVERRIDE=""
REBUILD=0

# --- arg parse ---
while [[ $# -gt 0 ]]; do
  case "$1" in
    --skill)        SKILL_DIR="$2"; shift 2 ;;
    --levels)       LEVELS="$2"; shift 2 ;;
    --runs)         RUNS="$2"; shift 2 ;;
    --workers)      WORKERS="$2"; shift 2 ;;
    --model)        MODEL="$2"; shift 2 ;;
    --project-dir)  PROJECT_DIR="$2"; shift 2 ;;
    --timeout)      TIMEOUT="$2"; shift 2 ;;
    --debug)        DEBUG=1; shift ;;
    --docker-context) DOCKER_CONTEXT_OVERRIDE="$2"; shift 2 ;;
    --rebuild)      REBUILD=1; shift ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \?//'
      exit 0
      ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "$SKILL_DIR" ]]; then
  echo "ERROR: --skill <path-to-skill-dir> required" >&2
  exit 1
fi
SKILL_DIR="$( cd "$SKILL_DIR" && pwd )"
SKILL_NAME="$(basename "$SKILL_DIR")"
EVALS_PATH="$SKILL_DIR/evals/trigger_eval.json"

if [[ ! -f "$EVALS_PATH" ]]; then
  echo "ERROR: $EVALS_PATH not found" >&2
  exit 1
fi

if [[ -z "$PROJECT_DIR" ]]; then
  # Walk up from skill dir to find .claude/skills/ parent
  PROJECT_DIR="$( cd "$SKILL_DIR/../../.." && pwd )"
fi

echo "Skill:       $SKILL_NAME ($SKILL_DIR)"
echo "Project:     $PROJECT_DIR"
echo "Levels:      $LEVELS"
echo "Runs/query:  $RUNS"
echo "Workers:     $WORKERS"
echo "Model:       $MODEL"

# --- config ---
if [[ ! -f "$CONFIG_FILE" ]]; then
  cat >&2 <<EOF
ERROR: $CONFIG_FILE not found.

Bootstrap (once / per year):
  1. claude setup-token              # OAuth flow в браузере, выдаст sk-ant-...
  2. cat > $CONFIG_FILE <<JSON
{
  "oauth_token": "sk-ant-...",
  "daemon_home": "$HOME"             // если docker daemon local — оставить как есть
                                     // если remote daemon (SSH) с разным home — сюда путь на daemon
}
JSON
  3. chmod 600 $CONFIG_FILE

daemon_home — путь, по которому docker daemon видит твой \$HOME. Default \$HOME
работает для local Docker Desktop / OrbStack. Для remote daemon (где mutagen
синкает ~/.claude в другое место, напр. /mnt/data/home/<you>) — укажи это место.
EOF
  exit 2
fi

# Parse config
TOKEN="$(python3 -c "import json;print(json.load(open('$CONFIG_FILE')).get('oauth_token',''))")"
DAEMON_HOME="$(python3 -c "import json,os;print(json.load(open('$CONFIG_FILE')).get('daemon_home') or os.environ['HOME'])")"

if [[ -z "$TOKEN" ]]; then
  echo "ERROR: oauth_token missing in $CONFIG_FILE" >&2
  exit 2
fi
echo "Daemon home: $DAEMON_HOME"

# Sanity: daemon_home consistency with active docker context
ACTIVE_CTX="$(docker context show 2>/dev/null || echo default)"
if [[ "$ACTIVE_CTX" == "default" || "$ACTIVE_CTX" == "orbstack" || "$ACTIVE_CTX" == "desktop-linux" ]]; then
  if [[ "$DAEMON_HOME" != "$HOME" ]]; then
    echo "WARN: docker context = '$ACTIVE_CTX' (local) но daemon_home='$DAEMON_HOME' ≠ \$HOME='$HOME'." >&2
    echo "  Для local docker daemon_home должен быть равен \$HOME. Поправь config.json." >&2
  fi
fi

# --- docker context override (env var honored by all subsequent docker calls) ---
if [[ -n "$DOCKER_CONTEXT_OVERRIDE" ]]; then
  export DOCKER_CONTEXT="$DOCKER_CONTEXT_OVERRIDE"
  echo "Docker ctx:  $DOCKER_CONTEXT (overridden, not changing global)"
fi

# --- docker context sanity check ---
# Bind-mounts resolve on the DAEMON side. With remote daemon all paths
# (SKILL_DIR, ~/.claude/skills/, ~/.claude/CLAUDE.md, RESULTS dir) must exist
# on the daemon host — otherwise mounts fail or look empty.
DOCKER_CTX="$(docker context show 2>/dev/null || echo default)"
if [[ "$DOCKER_CTX" != "default" && "$DOCKER_CTX" != "orbstack" && "$DOCKER_CTX" != "desktop-linux" ]]; then
  echo ""
  echo "WARN: docker context = '$DOCKER_CTX' (likely remote daemon)." >&2
  echo "  Bind-mounts resolve on daemon side. Paths below must exist on the daemon host:" >&2
  echo "    - $SKILL_DIR" >&2
  echo "    - $EVALS_PATH" >&2
  echo "    - $HOME/.claude/skills/  (L2/L3)" >&2
  echo "    - $HOME/.claude/CLAUDE.md  (L2/L3)" >&2
  echo "    - $PROJECT_DIR  (L3)" >&2
  echo "  If these are not sync'd to the daemon — eval will fail or test empty mounts." >&2
  echo "" >&2
  read -r -p "Continue? [y/N] " ans
  [[ "$ans" == "y" || "$ans" == "Y" ]] || { echo "Aborted."; exit 1; }
fi

# --- detect local claude version ---
CLAUDE_VERSION="$(claude --version 2>&1 | head -1 | awk '{print $1}')"
if [[ -z "$CLAUDE_VERSION" ]]; then
  echo "ERROR: could not detect local claude version" >&2
  exit 3
fi
IMAGE="skill-eval-runner:$CLAUDE_VERSION"
echo "CLI version: $CLAUDE_VERSION"
echo "Image:       $IMAGE"

# --- build image if not present (or if --rebuild) ---
if [[ $REBUILD -eq 1 ]] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  if [[ $REBUILD -eq 1 ]]; then
    echo "Rebuilding $IMAGE (--rebuild)..."
  else
    echo "Building $IMAGE ..."
  fi
  docker build \
    --build-arg "CLAUDE_VERSION=$CLAUDE_VERSION" \
    -t "$IMAGE" \
    "$SCRIPT_DIR"
else
  echo "Image $IMAGE already built (cached). Use --rebuild to force."
fi

# --- results dir ---
TS="$(date +%Y%m%d-%H%M%S)"
RESULTS_PARENT="$SKILL_DIR/evals/results"
RESULTS_ROOT="$RESULTS_PARENT/docker-$TS"
mkdir -p "$RESULTS_ROOT"
if [[ ! -f "$RESULTS_PARENT/.gitignore" ]]; then
  printf '*\n!.gitignore\n' > "$RESULTS_PARENT/.gitignore"
fi
echo "Results:     $RESULTS_ROOT"

# --- L2 global skill mounts: resolve symlinks, translate Mac → daemon paths ---
# Existence check is local (mutagen sync makes content equivalent).
# Source-side of -v uses DAEMON_HOME so docker daemon can find the path.
to_daemon() { echo "${1/#$HOME/$DAEMON_HOME}"; }

build_global_skill_mounts() {
  local -a mounts=()
  if [[ -d "$HOME/.claude/skills" ]]; then
    for s in "$HOME/.claude/skills"/*; do
      [[ -e "$s" ]] || continue
      local resolved
      resolved="$(cd "$s" && pwd -P)"  # resolves symlinks locally
      local name
      name="$(basename "$s")"
      # Skip skills whose resolved target is outside $HOME — they likely won't
      # exist on the daemon (e.g. /Users/<you>/.local/share/anthropic-skills/...
      # is rarely synced to remote daemon).
      if [[ "$resolved" != "$HOME"/* ]]; then
        echo "  L2: skip '$name' (resolves to $resolved, outside \$HOME — likely missing on daemon)" >&2
        continue
      fi
      mounts+=(-v "$(to_daemon "$resolved"):/root/.claude/skills/$name:ro")
    done
  fi
  if [[ -f "$HOME/.claude/CLAUDE.md" ]]; then
    mounts+=(-v "$(to_daemon "$HOME/.claude/CLAUDE.md"):/root/.claude/CLAUDE.md:ro")
  fi
  # @-prefixed files referenced from ~/.claude/CLAUDE.md (e.g. RTK.md)
  for ref in "$HOME"/.claude/*.md; do
    [[ -e "$ref" ]] || continue
    local base
    base="$(basename "$ref")"
    [[ "$base" == "CLAUDE.md" ]] && continue
    mounts+=(-v "$(to_daemon "$ref"):/root/.claude/$base:ro")
  done
  printf '%s\n' "${mounts[@]}"
}

# --- run one level ---
run_level() {
  local level="$1"
  local result_dir="$RESULTS_ROOT/$level"
  mkdir -p "$result_dir"

  local -a mounts=(
    -v "$EVALS_PATH:/evals/trigger_eval.json:ro"
    -v "$result_dir:/results"
  )

  case "$level" in
    L1)
      # only target skill, no project files, clean /root/.claude (from image)
      mounts+=(-v "$SKILL_DIR:/workspace/.claude/skills/$SKILL_NAME:ro")
      ;;
    L2)
      # target skill + global skills + global CLAUDE.md (no project files)
      mounts+=(-v "$SKILL_DIR:/workspace/.claude/skills/$SKILL_NAME:ro")
      extra=()
      while IFS= read -r line; do extra+=("$line"); done < <(build_global_skill_mounts)
      mounts+=("${extra[@]}")
      ;;
    L3)
      # target skill + global + entire project (siblings, AGENTS.md, CLAUDE.md)
      # Mount the whole project .claude/skills/ — includes target + siblings.
      mounts+=(-v "$PROJECT_DIR/.claude/skills:/workspace/.claude/skills:ro")
      extra=()
      while IFS= read -r line; do extra+=("$line"); done < <(build_global_skill_mounts)
      mounts+=("${extra[@]}")
      [[ -f "$PROJECT_DIR/AGENTS.md" ]] && mounts+=(-v "$PROJECT_DIR/AGENTS.md:/workspace/AGENTS.md:ro")
      [[ -f "$PROJECT_DIR/CLAUDE.md" ]] && mounts+=(-v "$PROJECT_DIR/CLAUDE.md:/workspace/CLAUDE.md:ro")
      ;;
    L4)
      # project only (siblings + AGENTS.md + CLAUDE.md) — БЕЗ global skills/CLAUDE.md.
      # Симулирует среду другого разработчика без твоего personal setup.
      mounts+=(-v "$PROJECT_DIR/.claude/skills:/workspace/.claude/skills:ro")
      [[ -f "$PROJECT_DIR/AGENTS.md" ]] && mounts+=(-v "$PROJECT_DIR/AGENTS.md:/workspace/AGENTS.md:ro")
      [[ -f "$PROJECT_DIR/CLAUDE.md" ]] && mounts+=(-v "$PROJECT_DIR/CLAUDE.md:/workspace/CLAUDE.md:ro")
      ;;
    *)
      echo "Unknown level: $level" >&2
      return 1
      ;;
  esac

  echo "▶ [$level] starting (logs: $result_dir/container.log)"
  docker run --rm \
    --name "skill-eval-$SKILL_NAME-$level-$$" \
    -e "CLAUDE_CODE_OAUTH_TOKEN=$TOKEN" \
    -e "SKILL_NAME=$SKILL_NAME" \
    -e "RUNS=$RUNS" \
    -e "WORKERS=$WORKERS" \
    -e "MODEL=$MODEL" \
    -e "TIMEOUT=$TIMEOUT" \
    -e "LEVEL=$level" \
    -e "DEBUG=$DEBUG" \
    "${mounts[@]}" \
    "$IMAGE" \
    > "$result_dir/summary.json" \
    2> "$result_dir/container.log"
  echo "✓ [$level] done"
}

# --- run all selected levels in parallel ---
declare -a pids=()
IFS=',' read -ra LEVEL_ARR <<< "$LEVELS"
for lvl in "${LEVEL_ARR[@]}"; do
  case "$lvl" in
    L1|L2|L3|L4)
      run_level "$lvl" &
      pids+=($!)
      ;;
    *)
      echo "Unknown level: $lvl (use L1/L2/L3/L4)" >&2
      exit 1
      ;;
  esac
done

# wait
FAIL=0
for pid in "${pids[@]}"; do
  if ! wait "$pid"; then
    FAIL=1
  fi
done

# --- summarize ---
echo ""
echo "=== Summary ==="
python3 - <<PY
import json, glob, os
levels = "$LEVELS".split(",")
results_root = "$RESULTS_ROOT"

def fmt_int(n): return f"{n:,}".replace(",", "_")  # 10_098

header = f'{"Lvl":<4} {"Pass":<7} {"Pos":<6} {"Neg":<6} {"Time":>6}  {"Tokens (in+out)":<24} {"Cost($)":>9}'
print(header)
print("-" * len(header))

total_cost = 0.0; total_in = 0; total_out = 0; total_time = 0
for lvl in levels:
    s = f"{results_root}/{lvl}/summary.json"
    if not os.path.exists(s) or os.path.getsize(s) == 0:
        print(f'{lvl:<4} FAILED (see {results_root}/{lvl}/container.log)')
        continue
    d = json.load(open(s))
    p = d["positives"]; n = d["negatives"]
    cost = d.get("cost_usd", 0) or 0
    tin  = d.get("tokens_in", 0) or 0
    tout = d.get("tokens_out", 0) or 0
    t    = d.get("elapsed_sec", 0)
    tot  = tin + tout
    total_cost += cost; total_in += tin; total_out += tout; total_time = max(total_time, t)
    tokens_str = f'{fmt_int(tin)}+{fmt_int(tout)} ({fmt_int(tot)})'
    print(f'{lvl:<4} {d["passed"]:>2}/{d["total"]:<4} '
          f'{p["passed"]:>2}/{p["total"]:<3} {n["passed"]:>2}/{n["total"]:<3} '
          f'{t:>5.0f}s  {tokens_str:<24} {cost:>9.4f}')

print("-" * len(header))
tot = total_in + total_out
print(f'{"TOT":<4} {"":<7} {"":<6} {"":<6} {total_time:>5.0f}s  '
      f'{fmt_int(total_in)+"+"+fmt_int(total_out)+" ("+fmt_int(tot)+")":<24} {total_cost:>9.4f}')
PY

# --- generate markdown report ---
REPORT="$RESULTS_ROOT/REPORT.md"
python3 "$SCRIPT_DIR/eval-report.py" "$RESULTS_ROOT" "$EVALS_PATH" > "$REPORT"
echo ""
echo "Results dir: $RESULTS_ROOT"
echo "Report:      $REPORT"
exit $FAIL
