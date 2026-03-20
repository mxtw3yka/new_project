# ContentDetector v2 final

## Назначение
`ContentDetector` — это детерминированный rule-based классификатор контента для выбора сценария анализа.

Он маршрутизирует основные типы технического контента:
- `code`
- `diff`
- `log`
- `config`
- `json_data`
- `plain_text`
- `unknown`

## Supported contract
- `empty`
- `code`
- `config`
- `json_data`
- `log`
- `diff`
- `plain_text`
- `unknown`

## Источники сигналов
Detector использует:
- `filename`
- `content`
- `mime_type`

## Decision model
1. Каждый тип набирает score.
2. Применяются приоритеты (`diff > log > json_data > config > code`).
3. Для JSON есть отдельный resolver `json_data` vs `config`.
4. Для шумного/бинарного контента есть safe fallback в `unknown`.
5. Для человекочитаемого нетехнического текста — fallback в `plain_text`.

## Design principles
- detector отвечает только за routing;
- detector не занимается semantic analysis;
- detector должен быть explainable: `reasons`, `scores`;
- в неоднозначных случаях лучше безопасная деградация, чем агрессивная misclassification.

## Maintenance policy
После `v2 final` любые изменения detector делаются только так:
1. находится реальный misclassification case;
2. добавляется regression test;
3. вносится локальный фикс.

Новые эвристики “на всякий случай” не добавляются.
