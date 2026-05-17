# Docker-isolated eval

Trigger-detection eval'ы в изолированных контейнерах с **3 уровнями** окружения.

## Уровни

| Lvl | Что доступно claude'у | Для чего |
|---|---|---|
| **L1** | только target skill (clean `/root/.claude`) | intrinsic description quality — триггерит ли скилл сам по себе без конкурентов |
| **L2** | L1 + `~/.claude/skills/` (global) + `~/.claude/CLAUDE.md` | проверка против глобальных скиллов (codex-rescue, backlog, ...) |
| **L3** | L2 + project's `.claude/skills/` (siblings) + `AGENTS.md` + `CLAUDE.md` | реальная среда — siblings перехватывают часть queries |

Понимание attribution:
- L1→L2 регрессия = global skills конкурируют (mostly не страшно).
- L2→L3 регрессия = sibling skills перехватывают (может быть желаемым: out-of-scope query уходит к нужному скиллу).
- L1 false-positive negative = description слаб на анти-scope.

## Bootstrap (один раз)

1. **OAuth токен** (валиден год):
   ```bash
   claude setup-token   # OAuth flow в браузере, выдаст sk-ant-...
   ```
2. **`config.json`** в `~/.claude/skills/skill-revamp/`:
   ```json
   {
     "oauth_token": "sk-ant-...",
     "daemon_home": "/Users/<you>"
   }
   ```
   `daemon_home` — путь, по которому docker daemon видит `$HOME`. Default `$HOME` для local Docker / OrbStack / Colima. Для remote SSH daemon — путь mutagen-target'а (напр. `/mnt/data/home/<you>`).
   ```bash
   chmod 600 ~/.claude/skills/skill-revamp/config.json
   ```

## Запуск

```bash
~/.claude/skills/skill-revamp/scripts/docker-eval/eval.sh \
  --skill <path-to-skill-dir> \
  --levels L1,L2,L3 \
  --runs 2 --workers 4 \
  --docker-context orbstack
```

Опции:
- `--levels` — подмножество `L1`, `L2`, `L3` через запятую. Default — все три.
- `--runs N` — runs per query. Default 2. Для variance уменьшения — 3-5.
- `--workers W` — параллельность внутри контейнера. Default 4.
- `--model` — `claude-sonnet-4-6` (default) или `claude-opus-4-7`.
- `--docker-context <ctx>` — переключить docker context на одну команду (env var, не глобально). Удобно когда default = remote daemon, но eval надо local.
- `--rebuild` — force rebuild image (после правки `runner.py` / `Dockerfile`).
- `--debug` — tree mount'ов + per-query stdout/stderr/meta dump в `evals/results/docker-<TS>/<level>/debug/`.

Eval'ы 3 уровней запускаются **параллельно** в 3 контейнерах. Один OAuth token.

## Что в output

`<skill>/evals/results/docker-<TS>/<L1|L2|L3>/`:
- `report.json` — полный per-query результат с `per_run[].metrics` (cost, tokens, duration, turns) и aggregate.
- `summary.json` — single-line JSON для bash-парсинга (passed, total, cost, tokens).
- `container.log` — stderr контейнера (progress + errors).
- `debug/q*.{jsonl,txt}` — если `--debug`.

В терминале — таблица с per-level passed/positives/negatives/time/cost/tokens + grand total cost.

## Gotchas

- **Geo-block**: Anthropic API не отдаёт RU IPs (Yandex Cloud RU, etc). Eval **не запустится** на remote daemon в blocked region. Использовать local Docker (OrbStack / Colima / Docker Desktop).
- **macOS не имеет native Docker**: нужна VM-обёртка (OrbStack — лёгкая GUI, Colima — headless, Docker Desktop — тяжёлая).
- **Bind-mount paths резолвятся на daemon side**: для remote daemon все mount paths (`$SKILL_DIR`, `~/.claude/...`) должны существовать на daemon. Mutagen sync для `~/.claude` + `daemon_home` в config — решение.
- **Symlinked global skills**: `~/.claude/skills/*` симлинки на `~/.local/share/anthropic-skills/...` skip'аются в L2 (пути outside `$HOME` редко sync'аются на daemon). Сообщит в stderr `L2: skip 'X' (resolves to ...)`.
- **L1 baseline vs intrinsic interpretation**: false-positives на L1 для out-of-scope queries — нормально, если description без анти-scope. Single skill = the only candidate = модель его и хватает.
- **Variance**: 1-2 runs — много шума. Для стабильных чисел — 3-5 runs. Стоит больше денег ($).
- **CLI version pinning**: image тегается локальной версией claude (`skill-eval-runner:2.1.143`). После update claude CLI — `--rebuild` или сменится тег → новый image.

## Cost ориентир

monorepo-local-dev (8 pos + 14 neg = 22 query, runs=2, sonnet): ~$0.05-0.10 на один уровень. L1+L2+L3 = ~$0.15-0.30.
