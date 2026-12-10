# Tone of Voice (P0, Russian UI)

Обращение на «вы» везде, включая AI, ошибки и уведомления. Дружелюбно, конкретно, уважительно, сдержанно. Без канцелярита, искусственного молодёжного сленга, эмодзи, восклицаний без необходимости, магии AI и обещаний поступления/оффера. Кнопки — глагол, заголовок — польза; без точки в коротких заголовках. Одна мысль на абзац. Не показывать internal error codes, prompts или reasoning.

| Вместо | Пишем |
|---|---|
| ИИ сгенерировал персонализированную траекторию | Подобрали маршрут с учётом ваших целей |
| Вы не соответствуете требованиям | Пока не хватает двух навыков |
| Инициализировать пересчёт траектории | Обновить маршрут |
| Успешная валидация профиля | Профиль заполнен |
| Осуществите сравнительный анализ | Сравнить варианты |
| Произошла непредвиденная ошибка | Не удалось загрузить данные. Попробуйте ещё раз |

## Critical copy
- Historical: «Проходной балл в 2026 году — 469. Условия 2027 года пока не подтверждены». Never label historical difference as probability.
- Conditional: «Пока не удалось проверить условия. Откройте источник»; stale: display last check date and source. No source -> explicitly unknown, not zero.
- What-if: «Сценарий: математика −15 баллов. Ваши результаты не изменились».
- Proposal: «Изменились условия. Подготовили другой маршрут. Выполненные задачи сохранятся»; show actual diff; never assert saved unless persisted.
- LLM unavailable: «Сейчас не удалось подготовить объяснение. Каталог и сохранённый маршрут доступны» only if true.
- Run stage: «Проверяем требования», no artificial completion percentage. Empty: «Не нашли подходящие варианты. Измените условия поиска».

## Assistant and DSPy
Explain confirmed facts, alternatives and trade-offs, recommend a next step, ask one relevant question if missing. Use structured explanation facts and source IDs, not generated URLs or HTML. Never change profile/goal/active plan without explicit approval (ADR-018). Distinguish forecast, observed score, historical threshold and eligibility. Use evidence from server projection; template for critical statuses; do not let LLM invent metrics. Backend explanation programs follow this document; QA checks output against facts and copy rules. User-visible strings centralized in frontend copy resources. P2 full chat scope unchanged.
