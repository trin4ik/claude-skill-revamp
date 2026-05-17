# Бюджеты skill-revamp

Численные ориентиры для оптимизации скиллов. Не догма — здравый смысл важнее. Если выходишь за бюджет — должно быть явное обоснование (документировать в changelog).

## Frontmatter description

**≤100 токенов** (hard cap). Считаем через `scripts/measure.py`.

Почему hard cap: description всегда в контексте каждой сессии, влияет на каждый запрос. Раздутая description = постоянный налог на токены.

Что должно быть:
- Короткое определение что делает скилл (1 предложение)
- **Когда триггерить** (прозой, не bullets)
- **Когда НЕ триггерить** + cross-refs на соседние скиллы (anti-triggers)

Что НЕ должно быть:
- Списки конкретных триггерных фраз ("user: 'коммитни', 'запиши'") — модель сообразит из смысла
- Объяснения "почему" / контекст — это в SKILL.md body
- Примеры использования — это в references

## SKILL.md body

**TBD** — определим после 2-3 рефакторов. Текущая гипотеза: 500-800 токенов (≈100-200 LOC) для среднего скилла.

Что должно быть:
- Главный workflow / decision flow
- Top-level правила (не очевидные для модели — нашу специфику)
- Cross-refs на references для деталей

Что НЕ должно быть:
- Очевидные напоминания ("это destructive — подтверди" — модель понимает)
- Дублирование с references — только ссылки
- Code samples длиннее 5-7 строк — в references

## References

**≤500 LOC** per file. Больше — split на несколько тематических.

Стандартные имена (рекомендация):
- `references/gotchas.md` — known failure modes (см. шаблон)
- `references/changelog.md` — инструкция как вести changelog
- `references/changelog.json` — history (machine-readable)
- `references/<topic>.md` — topic-based детали (`commit-flow.md`, `ci-cd.md`, и т.п.)

References подгружаются прогрессивно (агент читает когда нужно), поэтому могут быть подробнее SKILL.md. Но не помойка.

## Метрики хранения

Файлы: `<skill-dir>/metrics/<YYYY-MM-DD-HHMM>-<context-slug>.json`.

Per-measurement file (не append-only). Имя содержит datetime + context. История = `ls metrics/`.

Формат содержимого см. `scripts/measure.py` output.
