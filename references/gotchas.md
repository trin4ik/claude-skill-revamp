# Gotchas: skill-revamp

Известные грабли при работе со скиллом. Растёт с опытом.

---

## Refactor не улучшает trigger rate, только не ломает его

**Контекст:** прогнал skill-revamp на 3 скиллах (prod-rollback, contributing, monorepo-ci). Eval pass rate **до** и **после** refactor сравнимы:
- prod-rollback: 19/20 после (нет before, новые scripts/refs)
- contributing: 13/20 → 16/20 (+15%, частично из-за prod-rollback split — emergency правильно НЕ triggers)
- monorepo-ci: 13/19 → 13/19 (нулевой Δ)

**Что делать:** не ставить trigger-improvement как цель refactor'а. Refactor целит в **structure** (split, dedup, modular access, scripts/templates), **size** (description под cap, total tokens), **clarity**. Trigger optimization — это отдельная задача (`skill-creator/scripts/run_loop.py` с iteration loop).

**Почему:** trigger detection — функция description text + общего смысла, не структуры references. Refactor сжимает description (positive impact но небольшой), но не меняет фундаментально что и как описано. Compound queries / casual phrasing / direct file edits часто не triggers даже на хорошей description — это пределы model heuristics.

---

## Description раздувается при первой попытке сжатия

**Контекст:** оптимизация frontmatter description (step 6). Кажется что переписанная версия короче — но после measure.py видно, что выросла. Происходит когда добавляешь "уточнения" для триггеров или anti-triggers prose-style.

**Что делать:** измерять inline после каждого edit (`measure.py <skill-dir> | grep frontmatter_description`). Не дожидаться step 9 (метрики ПОСЛЕ) — там уже изменения проросли через cross-refs, и переписывать description дороже. Если первая компрессия не дотянула до cap'а — продолжай сжимать в ту же итерацию.

**Почему:** для prose сложно интуитивно оценить длину в токенах. tiktoken считает не слова, а sub-word units (особенно для русского). Эмпирически: одна строка кириллицы ≈ 30-40 токенов, не 10-15 как кажется.

---

## L2/L3 positives drop vs L1 — обычно **не** регрессия скилла

**Контекст:** docker-eval 3 уровней. L1 даёт высокий positives pass rate (intrinsic). На L2 (+global `~/.claude/CLAUDE.md` + global skills) или L3 (+project siblings) positives **падают**. Кажется что скилл сломался.

**Что делать:** не чинить description пытаясь "восстановить" L1 уровень в L2/L3. Это естественное поведение: глобальные user instructions / siblings часто содержат достаточно контекста, и модель отвечает напрямую без skill-trigger'а (что и правильно). Реальная проблема — обычно в **eval queries**, которые формулируют contestable scenarios (где валидно и triggered, и not-triggered).

**Почему:** trigger detection — это **selection** среди кандидатов. В L1 наш скилл — единственный кандидат, выбор всегда он (если попадает в scope). В L2/L3 модель может: (а) отвечать напрямую если global CLAUDE.md покрывает тему, (b) выбрать sibling skill. Что в production является **желаемым** поведением.

**Пример из monorepo-local-dev:** L1 = 7/8 positives, L2 = 3/8. Mutagen, network compose, profiles — в L2 модель видит global CLAUDE.md с разделом про mutagen / SSH / Docker и отвечает напрямую без trigger'а. Это OK.

---

## Anti-scope строка в description критична для L1

**Контекст:** после scope cleanup (удаление out-of-scope разделов) eval показывал стабильные false-positives на L1 для query про удалённые темы (например `.env`, codestyle, тесты — если их убрали из скилла).

**Что делать:** в description **обязательно** добавлять явный анти-scope: `НЕ про: <list> — это другие скиллы.`. Без него L1 false-pos устойчиво держится на 2-4 query (модель видит ключевые слова из scope, нет других кандидатов, хватает скилл).

**Почему:** в L1 mode наш скилл — единственный. Модель не имеет other-skill candidate чтобы "не triggered" → если query touches scope keywords, она хватает. Анти-scope явно говорит "вот эти близкие темы — НЕ моё".

**Пример:** monorepo-local-dev без анти-scope L1 = 17/22 (3 false-pos). С `НЕ про: .env, .werf_secret_key, codestyle, тесты, git/CI/deploy` → L1 = 20/22 (1 false-pos остался).

---

## Geo-block: claude API недоступен из RU IP (Yandex Cloud)

**Контекст:** запустил docker-eval на remote daemon в YC RU regions, все query упали с `Unable to connect to Anthropic services / ERR_BAD_REQUEST / might not be available in your country`.

**Что делать:** для eval'ов использовать local docker context (Mac с OrbStack/Colima). Remote daemon в RU regions не подходит — Anthropic явно блокирует.

**Почему:** Anthropic geo-blocking. Не наша инфра.

---

## bash 3.2 на macOS — никаких `mapfile`/`readarray`

**Контекст:** `mapfile -t arr < <(cmd)` на macOS default bash (3.2.57) = "command not found".

**Что делать:** портабельный read-loop:
```bash
arr=()
while IFS= read -r line; do arr+=("$line"); done < <(cmd)
```

**Почему:** Apple держит bash 3.2 (2007 года) из-за GPLv3. Brew bash 5 есть, но shebang `#!/usr/bin/env bash` цепляет system'ный.

---

## CLAUDE.md auto-loaded harness'ом, не через Read tool — наш счётчик undercount'ит

**Контекст:** в `runner.py` поле `claude_md_reads_run_count` считает только explicit `Read` tool-calls по путям `CLAUDE.md` / `AGENTS.md`. В первых прогонах docker-eval (contributing, backlog) видели `claude_md_reads_run_count = 0` во всех уровнях и сделали ложный вывод: «CLAUDE.md не влияет на eval».

**Что делать:** трактовать `claude_md_reads_run_count` как «эксплицитные read'ы», не как «загружен ли CLAUDE.md». Для proxy реального влияния — смотреть на дельту `total_input_tokens` между L1 (без mount'ов) и L2/L3/L4 (с mount'ом). Если L2 input выше L1 на N токенов — это и есть CLAUDE.md + skill registry overhead.

**Почему:** эмпирически проверено docker'ом с минимальным fixture: `CLAUDE.md` с инструкцией → `claude -p "ping"` вернул ожидаемый маркер. Значит CLAUDE.md грузится **harness'ом автоматически** в system prompt, **не через Read tool**.

Ключевые находки того теста:
- Только `CLAUDE.md` (без AGENTS.md): **auto-loaded** ✅
- Только `AGENTS.md` (без CLAUDE.md): **НЕ auto-loaded** ❌ — Claude Code (v2.1.143) не знает про AGENTS.md сам по себе.
- `CLAUDE.md` с `@AGENTS.md` import: **auto-loaded** ✅ через import.

Implication для конвенции **AGENTS.md primary**: stub `CLAUDE.md` с `@AGENTS.md` — **обязателен**. Без него AGENTS.md игнорируется CLI. (В шаблоне skill `monorepo-new-project` это уже учтено.)

---

## Шаблон новой записи

```markdown
## <Симптом или короткий вопрос>

**Контекст:** когда случается / при каких условиях.
**Что делать:** конкретный fix или workaround.
**Почему:** опционально — root cause. Можно опустить если очевидно.
```
