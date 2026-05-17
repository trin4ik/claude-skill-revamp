# skill-revamp

Claude Code skill that optimizes **other** Claude Code skills: splits monolithic SKILL.md, compresses descriptions under token caps, structures references, runs isolated trigger evaluations via Docker.

Designed to be recursive — used to optimize itself.

## What it does

A meta-skill that brings 11-step workflow + tooling to skill refactoring:

- **Token budget measurement** (`tiktoken`-based) per section (`frontmatter`, `body`, each reference file).
- **Standardized references** — `gotchas.md`, `changelog.md` / `changelog.json` (templates included).
- **Docker-isolated evals** — runs `claude -p` against your skill in 3 levels of environment isolation:
  - **L1** — only the target skill (intrinsic description quality)
  - **L2** — L1 + your global `~/.claude/skills/` and `~/.claude/CLAUDE.md` (global competition)
  - **L3** — L2 + your project's `.claude/skills/` siblings + `AGENTS.md` / `CLAUDE.md` (real-world environment)
- **Per-query metrics** — cost, input/output tokens, cache tokens, duration, turns — saved to `report.json`.
- **Auto-generated markdown report** with per-query table across all levels.

## Install

```bash
git clone https://github.com/trin4ik/claude-skill-revamp ~/.claude/skills/skill-revamp
```

(Claude Code auto-discovers skills under `~/.claude/skills/`.)

### Bootstrap docker-eval (one-time)

Eval'ы запускаются в Docker контейнерах с pinned версией CLI и изолированным окружением.

1. **OAuth token** (valid 1 year):
   ```bash
   claude setup-token   # opens browser, returns sk-ant-...
   ```

2. **`config.json`** в корне скилла:
   ```json
   {
     "oauth_token": "sk-ant-...",
     "daemon_home": "/Users/<you>"
   }
   ```
   ```bash
   chmod 600 ~/.claude/skills/skill-revamp/config.json
   ```

   `daemon_home` — путь, по которому docker daemon видит `$HOME`. Для local Docker (OrbStack / Colima / Docker Desktop) — `$HOME`. Для remote daemon (SSH) с другим filesystem layout — путь mutagen-target'а.

3. **Local Docker** на macOS:
   ```bash
   brew install --cask orbstack   # easiest
   open -a OrbStack
   docker context use orbstack
   ```

## Usage

### Refactor workflow (model-driven)

User говорит "оптимизируй <skill>" → модель проходит 11-шаговый workflow из `SKILL.md`:
cross-refs audit → overlap → метрики ДО → split decision → SKILL.md body → description compress → standard refs → changelog → метрики ПОСЛЕ → eval → summary.

### Tools (CLI)

```bash
# Token budget snapshot
~/.claude/skills/skill-revamp/scripts/measure.py <skill-dir> [--save --context=<slug>]

# Refactor summary (before/after + last changelog entry)
~/.claude/skills/skill-revamp/scripts/summary.py <skill-dir>

# Isolated eval (L1 / L2 / L3)
~/.claude/skills/skill-revamp/scripts/docker-eval/eval.sh \
  --skill <path-to-skill-dir> \
  --levels L1,L2,L3 \
  --runs 2 --workers 4 \
  --docker-context orbstack
```

Eval output:
- `<skill>/evals/results/docker-<TS>/{L1,L2,L3}/report.json` — полный per-query результат с metrics
- `<skill>/evals/results/docker-<TS>/REPORT.md` — auto-generated markdown summary

## Files

```
SKILL.md                            # 11-step workflow + rules
references/
├── budgets.md                      # token cap conventions
├── gotchas.md                      # lessons learned
├── changelog.md / changelog.json   # история изменений скилла
└── docker-eval.md                  # 3-level isolation deep-dive
scripts/
├── measure.py                      # tiktoken token counter (uv-script)
├── summary.py                      # markdown refactor summary
└── docker-eval/
    ├── Dockerfile                  # node:20-slim + pinned claude CLI
    ├── runner.py                   # inside-container trigger detector + metrics
    ├── eval.sh                     # outside orchestrator (3 parallel containers)
    └── eval-report.py              # markdown report generator
templates/
└── skill-meta/                     # boilerplate for new skill standard refs
    ├── changelog.json.tmpl
    ├── changelog.md.tmpl
    └── gotchas.md.tmpl
config.json                         # gitignored: oauth_token + daemon_home
```

## Caveats

- **macOS native Docker** не существует — нужна VM-обёртка (OrbStack / Colima).
- **Anthropic geo-blocking**: claude CLI не запускается из RU IPs (включая Yandex Cloud RU). Использовать local docker context, не remote daemon в blocked region.
- **L2/L3 positives drop** vs L1 — обычно **не** регрессия скилла, а перехват global instructions / siblings. См. `references/gotchas.md`.
- **Token budget**: description ≤100 токенов — hard cap для совместимости с Claude Code skill registry.

## License

MIT. See [LICENSE](LICENSE).

## Status

Pre-1.0, used personally. Feedback / issues / PRs welcome.
