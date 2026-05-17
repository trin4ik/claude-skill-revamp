# Changelog convention

История изменений скилла. **Источник правды — `changelog.json`** (machine-readable). Этот файл — инструкция как вести.

## Когда добавлять запись

Запись в changelog **обязательна** когда:
- User корректирует подход / decides между альтернативами / жалуется
- Исправляем bug в скилле (что-то работало не так)
- Добавляем новый шаг / правило / section
- Меняем формат (схему changelog, structure references, и т.п.)
- Split / merge скилла

Запись **не нужна** при тривиальных правках (typo, форматирование).

## Формат записи в changelog.json

Append JSON object в array (массив):

```json
{
  "date": "2026-05-17T19:30:45+03:00",
  "author": "trin",
  "type": "refactor",
  "summary": "split prod-rollback procedures.md на 2 файла",
  "original": "<verbatim контекст когда агент понял что нужно изменение>",
  "context": "Длина procedures.md перевалила за 500 LOC. По бюджету (budgets.md) — split. Разделили на rollback.md и emergency-push.md.",
  "files_touched": ["references/procedures.md", "references/rollback.md", "references/emergency-push.md", "SKILL.md"]
}
```

## Заполнение полей

| Поле | Что |
|---|---|
| `date` | ISO datetime с TZ. Из `date -Iseconds` (Linux) или `gdate -Iseconds` (Mac с coreutils) |
| `author` | Из `git config user.name` |
| `type` | `refactor` / `fix` / `add` / `remove` / `split` / `merge` |
| `summary` | One-line описание (для grep / индекса) |
| `original` | **Verbatim** контекст когда агент понял что нужно изменение — дословный prompt user'а или внутренний trigger ("заметил что description 250 токенов"). Без перефразирования |
| `context` | Короткое summary решения и обоснования |
| `files_touched` | Relative paths внутри скилла, которые тронуты |

## Почему `original` verbatim

Чтобы через год понять не "что сделали" (это в diff), а **что мы тогда думали**. User'ская формулировка часто содержит контекст которого нет в diff.

## Rendering в human-readable

Опционально. Можно делать manual выжимку для README / changelog.md в стиле "что нового" — но `changelog.json` остаётся source-of-truth.
