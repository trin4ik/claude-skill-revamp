# skill-revamp

Claude Code скилл для оптимизации **других** Claude Code скиллов: разбивает монолитный SKILL.md, сжимает description под token cap, структурирует references, запускает изолированные trigger-evals в Docker.

Сделан рекурсивно — оптимизирует сам себя через свой же workflow.

## Что делает

Мета-скилл с 11-шаговым workflow и tooling'ом:

- **Измерение токен-бюджета** (`tiktoken`) по секциям (`frontmatter`, `body`, каждый reference файл).
- **Стандартные references** — `gotchas.md`, `changelog.md` / `changelog.json` (шаблоны включены).
- **Docker-изолированные evals** — гоняет `claude -p` против твоего скилла в 3 уровнях изоляции:
  - **L1** — только сам скилл (intrinsic качество description)
  - **L2** — L1 + твои global `~/.claude/skills/` и `~/.claude/CLAUDE.md` (конкуренция глобальных скиллов)
  - **L3** — L2 + project siblings `.claude/skills/` + `AGENTS.md` / `CLAUDE.md` (реальная среда)
- **Per-query метрики** — cost, input/output tokens, cache tokens, duration, turns — сохраняются в `report.json`.
- **Авто-генерация markdown отчёта** с per-query таблицей по всем уровням.

## Установка

```bash
git clone https://github.com/trin4ik/claude-skill-revamp ~/.claude/skills/skill-revamp
```

(Claude Code сам подхватывает скиллы из `~/.claude/skills/`.)

### Bootstrap docker-eval (один раз)

Eval'ы запускаются в Docker контейнерах с pinned версией CLI и изолированным окружением.

1. **OAuth токен** (валиден год):
   ```bash
   claude setup-token   # откроет браузер, вернёт sk-ant-...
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

   `daemon_home` — путь, по которому docker daemon видит `$HOME`. Для local Docker (OrbStack / Colima / Docker Desktop) — `$HOME`. Для remote daemon (SSH) с другим layout файловой системы — путь mutagen-target'а (например `/mnt/data/home/<you>`).

3. **Local Docker** на macOS (нативного нет, нужна VM-обёртка):
   ```bash
   brew install --cask orbstack   # самый простой вариант
   open -a OrbStack
   docker context use orbstack
   ```

## Использование

### Workflow рефакторинга (запускается моделью)

User говорит "оптимизируй скилл <X>" → модель проходит 11 шагов из `SKILL.md`:
cross-refs аудит → overlap analysis → метрики ДО → split decision → SKILL.md body → description compress → standard refs → запись в changelog → метрики ПОСЛЕ → eval → summary.

### CLI инструменты

```bash
# Snapshot токен-бюджета
~/.claude/skills/skill-revamp/scripts/measure.py <skill-dir> [--save --context=<slug>]

# Markdown refactor summary (до/после + последняя запись changelog)
~/.claude/skills/skill-revamp/scripts/summary.py <skill-dir>

# Изолированный eval (L1 / L2 / L3)
~/.claude/skills/skill-revamp/scripts/docker-eval/eval.sh \
  --skill <path-to-skill-dir> \
  --levels L1,L2,L3 \
  --runs 2 --workers 4 \
  --docker-context orbstack
```

Output eval'а:
- `<skill>/evals/results/docker-<TS>/{L1,L2,L3}/report.json` — полный per-query результат с метриками
- `<skill>/evals/results/docker-<TS>/REPORT.md` — auto-generated markdown summary с per-query таблицей

## Структура

```
SKILL.md                            # 11-шаговый workflow + правила
references/
├── budgets.md                      # конвенции по token cap'ам
├── gotchas.md                      # известные грабли
├── changelog.md / changelog.json   # история изменений скилла
└── docker-eval.md                  # детали про 3 уровня изоляции
scripts/
├── measure.py                      # tiktoken token counter (uv-script)
├── summary.py                      # markdown refactor summary
└── docker-eval/
    ├── Dockerfile                  # node:20-slim + pinned claude CLI
    ├── runner.py                   # внутри контейнера: trigger detection + метрики
    ├── eval.sh                     # снаружи: оркестрация 3 параллельных контейнеров
    └── eval-report.py              # markdown report generator
templates/
└── skill-meta/                     # boilerplate для standard refs нового скилла
    ├── changelog.json.tmpl
    ├── changelog.md.tmpl
    └── gotchas.md.tmpl
config.json                         # gitignored: oauth_token + daemon_home
```

## Подводные камни

- **На macOS нативного Docker нет** — нужна VM-обёртка (OrbStack / Colima).
- **Anthropic geo-blocking**: claude CLI не достучится до API из RU IP (включая Yandex Cloud RU). Использовать local docker context, не remote daemon в blocked регионе.
- **L2/L3 positives drop** vs L1 — обычно **не** регрессия скилла, а перехват global instructions / siblings. См. `references/gotchas.md`.
- **Token budget**: description ≤100 токенов — hard cap для совместимости с Claude Code skill registry.

## Лицензия

MIT. См. [LICENSE](LICENSE).

## Status

Pre-1.0, использую лично. Validated на 5 скиллах в реальном монорепо (ats24/mono) во время agentic-revamp wave. Feedback / issues / PR — велкам.
