---
name: skill-revamp
description: |
  Оптимизация существующих скиллов: split, сжатие, структура
  references, токен-бюджет. Триггер: "оптимизируй / почисти /
  разбей скилл", overlap analysis, или сам видишь раздутый.
  НЕ для создания новых скиллов.
---

## Workflow

1. **Cross-refs аудит.** `grep -r <skill-name>` по затронутым репо. Найти кто ссылается — при split / rename / удалении секции обновить refs.
2. **Overlap analysis.** Соседние скиллы — что дублируется, где канон. Per-project legitimно дублирует global (global может быть не установлен у другого dev).
3. **Метрики ДО.** `scripts/measure.py <skill-dir> --save --context=before-refactor --summary="..."`
4. **Split decision.** Связность тем + размер vs бюджеты ([references/budgets.md](references/budgets.md)).
5. **Оптимизация SKILL.md body.** Убрать очевидное для модели, оставить нашу специфику и cross-refs.
6. **Оптимизация frontmatter description.** Прозой не bullets, anti-triggers с cross-refs, ≤100 токенов. **Измерять inline после каждого edit** (`measure.py | grep frontmatter_description`) — иначе на финальном чекпойнте (шаг 9) можно обнаружить превышение cap'а и придётся переписывать заново.
7. **Стандартные references** (если нет): `gotchas.md`, `changelog.md`, `changelog.json`. Шаблоны — `templates/skill-meta/`. **Troubleshooting / known issues = gotchas** (один формат симптом→fix). Не делать отдельный `troubleshooting.md` — мерджить в gotchas.md.
8. **Запись в changelog.json** ([references/changelog.md](references/changelog.md) для формата).
9. **Метрики ПОСЛЕ.** `scripts/measure.py <skill-dir> --save --context=after-refactor --summary="..."`
10. **Eval (опционально, но рекомендуется).** Только если скилл стабилизировался — **используй `scripts/docker-eval/eval.sh`** (3-уровневая изоляция через Docker: L1 один скилл, L2 +global, L3 +project siblings). **Запускай сам**, не давай user'у команды — он для того и сделан. Eval.sh умеет build image если нет, передавать `--docker-context orbstack/colima/default` чтобы не менять глобально. Per-query метрики (cost, tokens, duration, turns) сохраняются в `report.json`. Cap описания должен быть ≤100 токенов (см. правило 4). **Sonnet 4.6 ≈ Opus 4.7 в trigger detection** (validated на prod-rollback — 100% agreement); используй sonnet для экономии. Details — [references/docker-eval.md](references/docker-eval.md).
11. **Summary.**
    - `scripts/summary.py <skill-dir>` — refactor summary: до/после метрики + последняя запись changelog + затронутые файлы. Для тела commit'а.
    - Если был eval (шаг 10) — eval.sh уже сгенерировал `<skill>/evals/results/docker-<TS>/REPORT.md` (per-level таблица + per-query breakdown + failures highlight). Дай его user'у, добавляй интерпретацию в секцию `## Notes`.
    - **При отчёте user'у про eval — всегда показывать ОБА: tokens (input+output, с группировкой `_` или `,`) и cost.** Cost без tokens неинформативен — токены показывают объём работы модели, cost — деньги. Формат как в eval.sh summary / REPORT.md: `9_219+40_048 (49_267)  $2.1987`. **Не сокращать до одного cost.**

## Главные правила

1. **Скилл = инструкция для агента, не для человека.** Очевидное для модели — убрать. Оставить нашу специфику, edge cases, cross-refs.
2. **Прогрессивное раскрытие.** SKILL.md = decision flow + top-level правила. Детали в `references/`, подгружаются только когда нужны.
3. **Per-project vs global независимость.** Global скиллы не знают друг про друга (могут быть не установлены). Per-project — могут (один team).
4. **Бюджеты как hard cap, не nice-to-have.** Description ≤100 токенов всегда. Бюджет body уточняется опытом (см. [references/budgets.md](references/budgets.md)).
5. **Эволюция = recursive.** Каждое использование скилла = потенциальный update. User корректирует / decides / жалуется → запись в changelog.json + при необходимости update.

6. **Scripts / templates вместо prose.** Если в reference повторяющаяся последовательность команд (≥3-4 команды / парсинг output / multi-step с conditional) → обернуть в `scripts/<name>.sh|.py`. Если есть structured boilerplate (примеры, шаблоны) → `templates/<name>`. **Но не делать script ради script**: если usage doc (как вызвать) длиннее самих команд — оставь inline. Test: `cost(usage doc) < cost(inline command listing)` → script. Иначе → prose.

## Decision flow

### "оптимизируй скилл X" / "почисти X" / "разбей X"
→ Полный workflow выше (шаги 1-11).

### "посмотри overlap X с Y"
→ Шаги 1-2. Без изменений если overlap legitimный, с консолидацией если дублирование.

### "почему скилл такой большой / много токенов"
→ Шаг 3 (метрики), потом 4-6.

### Model thinking: "этот скилл раздут / описание плохо триггерится / нашёл дубликат"
→ Поднять с user'ом. Не делать молча.

## Tools

| Script | Что |
|---|---|
| `scripts/measure.py <skill-dir> [--save] [--context=<slug>] [--summary="..."]` | Токен-бюджет через tiktoken. Сохраняет в `<skill-dir>/revamp-metrics/<dt>-<context>.json`. Запускается через uv (auto-install зависимостей). |
| `scripts/summary.py <skill-dir>` | Markdown summary: до/после метрики + последняя changelog запись + затронутые файлы. |
| `scripts/docker-eval/eval.sh --skill <path> --levels L1,L2,L3 [--runs N] [--workers W] [--docker-context <ctx>] [--rebuild] [--debug]` | Изолированный docker eval (L1 один скилл / L2 +global / L3 +project siblings). Авто-build image при первом запуске. Per-query метрики (cost, tokens, duration). Конфиг в `config.json` (oauth_token + daemon_home). Cм. [references/docker-eval.md](references/docker-eval.md). |

## Что НЕ делает skill-revamp

- НЕ создаёт новые скиллы с нуля → `skill-creator`.
- НЕ пишет eval-наборы → `skill-creator/references/schemas.md` или собственный runner.
- НЕ auto-tuning описаний через iterations → `skill-creator/scripts/run_loop.py`.

## Поддержание актуальности

- Решение user'а при работе со скиллом → запись в [references/changelog.md](references/changelog.md).
- Новый паттерн / грабли → [references/gotchas.md](references/gotchas.md).
- Изменение бюджетов после калибровки → [references/budgets.md](references/budgets.md).
- Изменение в docker-eval workflow (новые опции, изменение mount-стратегии, новые findings про L1/L2/L3) → [references/docker-eval.md](references/docker-eval.md).
