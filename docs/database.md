# Схема базы данных

Этот файл собирается из моделей командой `make schema-docs` и проверяется тестом. Руками его не правят.

В базе 34 таблицы PostgreSQL, по шести модулям. Источник правды для структуры это модели в
`backend/src/tnavigator/modules/<модуль>/infrastructure/models.py` и миграции в `backend/migrations/`.
Состав таблиц и полей согласован в [спецификации](spec.md) и меняется только через согласование.

## Общие правила

- Первичный ключ `id` типа UUID, значение по умолчанию выдаёт и приложение, и база (`gen_random_uuid()`).
- У каждой таблицы есть `created_at`, у изменяемых ещё и `updated_at`. Время хранится с часовым поясом.
- Закрытые списки значений хранятся строкой с ограничением CHECK. В коде им соответствуют перечисления
  в `domain/values.py` модуля, из них же собирается CHECK.
- Значения списков записаны латиницей. Русские названия из спецификации соответствуют им так:
  участник `participant`, призёр `prize_winner`, победитель `winner`, балл `score`, участие `participation`,
  пробный `trial`, прогнозный `predicted`, итоговый `final`.
- Таблица принадлежит одному модулю. Чужой модуль читает и меняет её только через интерфейс владельца,
  даже если на таблицу есть внешний ключ.
- Деньги хранятся целым числом рублей, трудоёмкость целым числом часов.

## Что уточнено сверх спецификации

Спецификация называет ключевые поля. При переносе в миграции добавлены только детали, без которых таблицы
не работают как задумано:

- Уникальность там, где дубль был бы ошибкой: `telegram_link_codes.code`, `sources.url`,
  `program_admission_stats (program_id, year, funding)`, `program_exam_requirements (program_id, year, subject, exam_kind)`,
  `opportunity_versions (opportunity_id, version)`, `plan_versions (plan_id, number)`, `agent_run_steps (run_id, seq)`,
  `event_impacts (event_id, plan_id)`, `step_edges (plan_version_id, from_step_id, to_step_id)`.
- Уникальность `notifications (user_id, kind, step_id, scheduled_at)` считает пустой `step_id` обычным значением
  (`NULLS NOT DISTINCT`), иначе недельная сводка без шага могла бы задвоиться. Для этого нужен PostgreSQL 15 или новее.
- Проверки диапазонов: уровень навыка 0–3, балл экзамена 0–100, класс 1–11, неотрицательные деньги и часы,
  ребро графа не ведёт из шага в него же.
- Поля, для которых спецификация не задаёт закрытый список, оставлены строкой без CHECK:
  `sources.kind`, `sources.last_status`, `programs.level`, `opportunities.audience_track`, `opportunities.format`,
  `goal_variants.status`, `steps.kind`, `agent_runs.status`, `events.type`, `notifications.channel`,
  `notifications.status`. Значения определяет тред, который реализует модуль.

## Открытый вопрос по схеме

У `achievements.result` есть значение «балл», но поля для самого числа в согласованной схеме нет.
Каркас схему не меняет. Если число нужно хранить, это отдельное согласование.

## Аккаунты

### `users`

Учётная запись. `calendar_token` даёт личную ссылку на календарь, `is_staff` открывает служебный экран.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `email` | varchar(320) | нет | уникальное |
| `password_hash` | text | нет |  |
| `age_confirmed_at` | timestamp with time zone | нет |  |
| `consent_at` | timestamp with time zone | нет |  |
| `calendar_token` | varchar(64) | нет | уникальное |
| `is_staff` | boolean | нет | по умолчанию `false` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

### `telegram_links`

Привязка Telegram для напоминаний.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE; уникальное |
| `chat_id` | bigint | нет | уникальное |
| `linked_at` | timestamp with time zone | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

### `telegram_link_codes`

Одноразовый код для привязки бота.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `code` | varchar(32) | нет | уникальное |
| `expires_at` | timestamp with time zone | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

## Профиль

### `profiles`

Ответы онбординга. `grade` это класс школы или курс СПО.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE; уникальное |
| `track` | varchar(16) | нет |  |
| `grade` | smallint | нет |  |
| `region` | varchar(128) | нет |  |
| `hours_per_week` | smallint | нет |  |
| `paid_prep` | boolean | нет |  |
| `paid_tuition` | boolean | нет |  |
| `prep_budget_monthly` | integer | да |  |
| `format` | varchar(16) | нет | по умолчанию `any` |
| `ready_to_relocate` | boolean | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `format IN ('online', 'offline', 'any')`.
- Проверка: `grade BETWEEN 1 AND 11`.
- Проверка: `hours_per_week BETWEEN 0 AND 168`.
- Проверка: `prep_budget_monthly >= 0`.
- Проверка: `track IN ('school', 'spo')`.

### `skills`

Справочник навыков, общий для каталога и профиля.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `code` | varchar(64) | нет | уникальное |
| `name` | varchar(255) | нет |  |
| `domain` | varchar(64) | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

### `user_skills`

Текущий уровень навыка (0 нет, 1 начальный, 2 средний, 3 продвинутый) и откуда он известен.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `skill_id` | uuid | нет | ссылка на `skills.id`, при удалении CASCADE |
| `level` | smallint | нет |  |
| `source` | varchar(16) | нет |  |
| `source_ref` | varchar(255) | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `level BETWEEN 0 AND 3`.
- Проверка: `source IN ('achievement', 'answer', 'step', 'feedback', 'import')`.
- Уникальность по (`user_id`, `skill_id`).

### `achievements`

Достижения: выбранные из каталога, вписанные вручную и полученные из выполненных шагов.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `opportunity_id` | uuid | да | ссылка на `opportunities.id`, при удалении SET NULL |
| `title` | varchar(500) | нет |  |
| `result` | varchar(16) | нет |  |
| `obtained_on` | date | да |  |
| `link` | text | да |  |
| `step_id` | uuid | да | ссылка на `steps.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `result IN ('participant', 'prize_winner', 'winner', 'score')`.

### `exam_scores`

Баллы экзаменов. Пробный, прогнозный и итоговый хранятся отдельными строками.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `subject` | varchar(64) | нет |  |
| `score` | smallint | нет |  |
| `kind` | varchar(16) | нет |  |
| `taken_on` | date | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `kind IN ('trial', 'predicted', 'final')`.
- Проверка: `score BETWEEN 0 AND 100`.

### `feed_reactions`

Реакции в ленте для входа без цели.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `opportunity_id` | uuid | нет | ссылка на `opportunities.id`, при удалении CASCADE |
| `reaction` | varchar(16) | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `reaction IN ('like', 'dislike')`.
- Уникальность по (`user_id`, `opportunity_id`).

## Каталог

### `organizations`

Вузы, работодатели, площадки. `aliases` хранит разговорные названия для панели диалога.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `name` | varchar(255) | нет |  |
| `kind` | varchar(16) | нет |  |
| `site_url` | text | да |  |
| `aliases` | text[] | нет | по умолчанию `'{}'` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `kind IN ('university', 'employer', 'platform', 'olympiad_org')`.

### `sources`

Страницы, которые обходит сборщик.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `organization_id` | uuid | нет | ссылка на `organizations.id`, при удалении CASCADE |
| `url` | text | нет | уникальное |
| `kind` | varchar(32) | нет |  |
| `crawl_interval_hours` | integer | нет | по умолчанию `24` |
| `last_crawled_at` | timestamp with time zone | да |  |
| `last_status` | varchar(32) | да |  |
| `content_hash` | varchar(64) | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `crawl_interval_hours > 0`.

### `programs`

Образовательные программы вузов, то есть варианты цели «поступление». `max_total_score` это шкала программы (300, 400 или 500).

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `organization_id` | uuid | нет | ссылка на `organizations.id`, при удалении CASCADE |
| `name` | varchar(500) | нет |  |
| `code` | varchar(32) | да |  |
| `level` | varchar(32) | нет |  |
| `tuition_price` | integer | да |  |
| `max_total_score` | integer | да |  |
| `is_active` | boolean | нет | по умолчанию `true` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `max_total_score > 0`.
- Проверка: `tuition_price >= 0`.

### `program_admission_stats`

Проходные баллы прошлых лет, отдельно для бюджета и платного.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `program_id` | uuid | нет | ссылка на `programs.id`, при удалении CASCADE |
| `year` | smallint | нет |  |
| `funding` | varchar(16) | нет |  |
| `passing_score` | integer | да |  |
| `places` | integer | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `funding IN ('budget', 'paid')`.
- Уникальность по (`program_id`, `year`, `funding`).

### `program_exam_requirements`

Какие экзамены нужны и минимальные баллы. `internal` это испытание самого вуза. Строки с одним номером `choice_group` это предметы на выбор, из них берётся один.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `program_id` | uuid | нет | ссылка на `programs.id`, при удалении CASCADE |
| `year` | smallint | нет |  |
| `subject` | varchar(64) | нет |  |
| `exam_kind` | varchar(16) | нет | по умолчанию `ege` |
| `min_score` | smallint | да |  |
| `choice_group` | smallint | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `exam_kind IN ('ege', 'internal')`.
- Уникальность по (`program_id`, `year`, `subject`, `exam_kind`).

### `opportunities`

Всё, что может стать шагом плана.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `organization_id` | uuid | нет | ссылка на `organizations.id`, при удалении CASCADE |
| `source_id` | uuid | да | ссылка на `sources.id`, при удалении SET NULL |
| `kind` | varchar(16) | нет |  |
| `title` | varchar(500) | нет |  |
| `url` | text | да |  |
| `audience_track` | varchar(16) | да |  |
| `grade_min` | smallint | да |  |
| `grade_max` | smallint | да |  |
| `format` | varchar(16) | да |  |
| `price` | integer | да |  |
| `hours_total` | integer | да |  |
| `hours_per_week` | integer | да |  |
| `starts_on` | date | да |  |
| `deadline_on` | date | да |  |
| `ends_on` | date | да |  |
| `status` | varchar(16) | нет | по умолчанию `pending` |
| `is_stale` | boolean | нет | по умолчанию `false` |
| `verified_at` | timestamp with time zone | да |  |
| `current_version` | integer | нет | по умолчанию `0` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `kind IN ('olympiad', 'course', 'internship', 'exam', 'event')`.
- Проверка: `status IN ('published', 'pending', 'archived')`.

### `opportunity_requirements`

«Требует» в едином формате.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `opportunity_id` | uuid | нет | ссылка на `opportunities.id`, при удалении CASCADE |
| `type` | varchar(16) | нет |  |
| `skill_id` | uuid | да | ссылка на `skills.id`, при удалении RESTRICT |
| `min_level` | smallint | да |  |
| `value` | jsonb | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `type IN ('grade', 'region', 'skill', 'result', 'time', 'money')`.

### `opportunity_outcomes`

«Даёт» в едином формате. Связь с `program_id` делает общие узлы вычислимыми. `confirm_min_score` задаёт подтверждающий балл ЕГЭ для льготы.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `opportunity_id` | uuid | нет | ссылка на `opportunities.id`, при удалении CASCADE |
| `type` | varchar(32) | нет |  |
| `condition` | varchar(16) | да |  |
| `confirm_min_score` | smallint | да |  |
| `skill_id` | uuid | да | ссылка на `skills.id`, при удалении RESTRICT |
| `level` | smallint | да |  |
| `program_id` | uuid | да | ссылка на `programs.id`, при удалении CASCADE |
| `subject` | varchar(64) | да |  |
| `points` | integer | да |  |
| `next_opportunity_id` | uuid | да | ссылка на `opportunities.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `condition IN ('participation', 'prize_winner', 'winner')`.
- Проверка: `type IN ('admission_without_exams', 'exam_100', 'extra_points', 'skill', 'certificate', 'portfolio', 'next_stage')`.

### `opportunity_versions`

История извлечений и результат четырёх автоматических проверок. Записи со статусом `quarantined` образуют список для команды.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `opportunity_id` | uuid | нет | ссылка на `opportunities.id`, при удалении CASCADE |
| `version` | integer | нет |  |
| `snapshot` | jsonb | нет |  |
| `diff` | jsonb | да |  |
| `source_excerpt` | text | да |  |
| `checks` | jsonb | нет |  |
| `status` | varchar(16) | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `status IN ('auto_published', 'quarantined', 'rejected')`.
- Уникальность по (`opportunity_id`, `version`).

## Планирование

### `goals`

Цель. Активная цель у пользователя одна (частичный уникальный индекс).

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `type` | varchar(16) | нет |  |
| `title` | varchar(500) | нет |  |
| `status` | varchar(16) | нет | по умолчанию `active` |
| `target_date` | date | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `status IN ('active', 'achieved', 'archived')`.
- Проверка: `type IN ('university', 'internship', 'exploration')`.
- Уникальный индекс по (`user_id`) для строк, где `status = 'active'`.

### `goal_variants`

Варианты внутри цели: программа вуза или конкретная стажировка, ровно одно из двух.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `goal_id` | uuid | нет | ссылка на `goals.id`, при удалении CASCADE |
| `program_id` | uuid | да | ссылка на `programs.id`, при удалении RESTRICT |
| `opportunity_id` | uuid | да | ссылка на `opportunities.id`, при удалении RESTRICT |
| `funding` | varchar(16) | да |  |
| `priority` | smallint | нет |  |
| `status` | varchar(16) | нет | по умолчанию `active` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `num_nonnulls(program_id, opportunity_id) = 1`.
- Проверка: `funding IN ('budget', 'paid')`.

### `plans`

План цели и указатель на принятую версию.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `goal_id` | uuid | нет | ссылка на `goals.id`, при удалении CASCADE; уникальное |
| `accepted_version_id` | uuid | да | ссылка на `plan_versions.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

### `plan_versions`

Версия плана. Несколько версий со статусом `proposed` это стратегии на сравнение, новая версия после события это перестройка. `feasibility = conditional` означает, что версия опирается на неподтверждённый факт.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `plan_id` | uuid | нет | ссылка на `plans.id`, при удалении CASCADE |
| `number` | integer | нет |  |
| `strategy` | varchar(16) | нет |  |
| `status` | varchar(16) | нет | по умолчанию `proposed` |
| `feasibility` | varchar(16) | нет | по умолчанию `confirmed` |
| `trigger_event_id` | uuid | да | ссылка на `events.id`, при удалении SET NULL |
| `summary` | text | да |  |
| `diff` | jsonb | да |  |
| `metrics` | jsonb | да |  |
| `agent_run_id` | uuid | да | ссылка на `agent_runs.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `feasibility IN ('confirmed', 'conditional')`.
- Проверка: `status IN ('proposed', 'accepted', 'rejected', 'superseded')`.
- Проверка: `strategy IN ('exams', 'olympiads', 'combined', 'custom')`.
- Уникальность по (`plan_id`, `number`).

### `steps`

Шаг живёт на уровне плана, а не версии, поэтому выполненное переживает любую перестройку.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `plan_id` | uuid | нет | ссылка на `plans.id`, при удалении CASCADE |
| `opportunity_id` | uuid | да | ссылка на `opportunities.id`, при удалении SET NULL |
| `kind` | varchar(32) | нет |  |
| `title` | varchar(500) | нет |  |
| `status` | varchar(16) | нет | по умолчанию `planned` |
| `result` | jsonb | да |  |
| `completed_at` | timestamp with time zone | да |  |
| `actual_hours` | integer | да |  |
| `feedback` | varchar(16) | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `actual_hours >= 0`.
- Проверка: `feedback IN ('easy', 'ok', 'hard')`.
- Проверка: `status IN ('planned', 'in_progress', 'done', 'failed', 'skipped', 'not_needed')`.

### `plan_version_steps`

Расписание шага в конкретной версии.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `plan_version_id` | uuid | нет | ссылка на `plan_versions.id`, при удалении CASCADE |
| `step_id` | uuid | нет | ссылка на `steps.id`, при удалении CASCADE |
| `week_start` | date | нет |  |
| `week_end` | date | нет |  |
| `deadline_on` | date | да |  |
| `hours_planned` | integer | нет |  |
| `priority` | integer | нет | по умолчанию `0` |
| `serves_variants_count` | integer | нет | по умолчанию `0` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `hours_planned >= 0`.
- Проверка: `week_end >= week_start`.
- Уникальность по (`plan_version_id`, `step_id`).

### `step_edges`

Рёбра графа: что идёт перед чем.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `plan_version_id` | uuid | нет | ссылка на `plan_versions.id`, при удалении CASCADE |
| `from_step_id` | uuid | нет | ссылка на `steps.id`, при удалении CASCADE |
| `to_step_id` | uuid | нет | ссылка на `steps.id`, при удалении CASCADE |
| `reason` | varchar(16) | нет |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `from_step_id <> to_step_id`.
- Проверка: `reason IN ('requirement', 'next_stage')`.
- Уникальность по (`plan_version_id`, `from_step_id`, `to_step_id`).

### `step_variant_links`

Какому варианту служит шаг и через какой результат. Отсюда считаются общие узлы.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `plan_version_id` | uuid | нет | ссылка на `plan_versions.id`, при удалении CASCADE |
| `step_id` | uuid | нет | ссылка на `steps.id`, при удалении CASCADE |
| `goal_variant_id` | uuid | нет | ссылка на `goal_variants.id`, при удалении CASCADE |
| `outcome_id` | uuid | да | ссылка на `opportunity_outcomes.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

## Агент

### `agent_runs`

Один запуск агента.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `goal_id` | uuid | да | ссылка на `goals.id`, при удалении SET NULL |
| `trigger` | varchar(16) | нет |  |
| `status` | varchar(32) | нет |  |
| `model` | varchar(128) | да |  |
| `started_at` | timestamp with time zone | да |  |
| `finished_at` | timestamp with time zone | да |  |
| `tokens_in` | integer | да |  |
| `tokens_out` | integer | да |  |
| `error` | text | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `trigger IN ('build', 'replan', 'chat', 'suggest_goals')`.

### `agent_run_steps`

Этапы и вызовы инструментов для разбора ошибок и метрик.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `run_id` | uuid | нет | ссылка на `agent_runs.id`, при удалении CASCADE |
| `seq` | integer | нет |  |
| `stage` | varchar(64) | нет |  |
| `tool` | varchar(128) | да |  |
| `input` | jsonb | да |  |
| `output` | jsonb | да |  |
| `error` | text | да |  |
| `duration_ms` | integer | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Уникальность по (`run_id`, `seq`).

### `chat_messages`

Панель диалога.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `goal_id` | uuid | да | ссылка на `goals.id`, при удалении SET NULL |
| `role` | varchar(16) | нет |  |
| `content` | text | нет |  |
| `run_id` | uuid | да | ссылка на `agent_runs.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `role IN ('user', 'assistant')`.

## Сопровождение

### `events`

Всё, что может запустить перестройку. Список типов открытый, поэтому у `type` нет ограничения CHECK.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `type` | varchar(32) | нет |  |
| `origin` | varchar(16) | нет |  |
| `user_id` | uuid | да | ссылка на `users.id`, при удалении CASCADE |
| `opportunity_id` | uuid | да | ссылка на `opportunities.id`, при удалении SET NULL |
| `program_id` | uuid | да | ссылка на `programs.id`, при удалении SET NULL |
| `step_id` | uuid | да | ссылка на `steps.id`, при удалении SET NULL |
| `payload` | jsonb | нет | по умолчанию `'{}'::jsonb` |
| `processed_at` | timestamp with time zone | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `origin IN ('crawler', 'user', 'system', 'staff')`.
- Индекс по (`created_at`) для строк, где `processed_at IS NULL`.

### `event_impacts`

Какие планы затронуло событие и чем это кончилось.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `event_id` | uuid | нет | ссылка на `events.id`, при удалении CASCADE |
| `plan_id` | uuid | нет | ссылка на `plans.id`, при удалении CASCADE |
| `resolution` | varchar(16) | нет |  |
| `plan_version_id` | uuid | да | ссылка на `plan_versions.id`, при удалении SET NULL |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `resolution IN ('auto_applied', 'proposed', 'no_change')`.
- Уникальность по (`event_id`, `plan_id`).

### `notifications`

Очередь напоминаний без дублей.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE |
| `kind` | varchar(16) | нет |  |
| `step_id` | uuid | да | ссылка на `steps.id`, при удалении CASCADE |
| `event_id` | uuid | да | ссылка на `events.id`, при удалении SET NULL |
| `channel` | varchar(16) | нет | по умолчанию `telegram` |
| `scheduled_at` | timestamp with time zone | нет |  |
| `sent_at` | timestamp with time zone | да |  |
| `status` | varchar(16) | нет | по умолчанию `pending` |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Проверка: `kind IN ('deadline_7d', 'deadline_1d', 'weekly_digest', 'change', 'result_request')`.
- Уникальность по (`user_id`, `kind`, `step_id`, `scheduled_at`).
- Индекс по (`scheduled_at`) для строк, где `sent_at IS NULL`.

### `notification_settings`

Настройки частоты напоминаний.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `user_id` | uuid | нет | ссылка на `users.id`, при удалении CASCADE; уникальное |
| `deadline_reminders` | boolean | нет | по умолчанию `true` |
| `weekly_digest` | boolean | нет | по умолчанию `true` |
| `quiet_hours` | jsonb | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |
| `updated_at` | timestamp with time zone | нет | по умолчанию `now()` |

### `outbox`

События, которые нельзя потерять, перед отправкой в очередь задач.

| Поле | Тип | Пусто | Примечание |
| --- | --- | --- | --- |
| `id` | uuid | нет | первичный ключ; по умолчанию `gen_random_uuid()` |
| `topic` | varchar(64) | нет |  |
| `payload` | jsonb | нет |  |
| `dispatched_at` | timestamp with time zone | да |  |
| `created_at` | timestamp with time zone | нет | по умолчанию `now()` |

- Индекс по (`created_at`) для строк, где `dispatched_at IS NULL`.
