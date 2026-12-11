# Интерфейсы модулей

Модуль пользуется другим модулем только через файл `interface.py`. Здесь описано, что каждый модуль
предоставляет остальным. Точные сигнатуры и типы смотри в самих файлах: они короткие и с пояснениями.

## Общие договорённости

- Каждая функция интерфейса асинхронная и первым аргументом принимает сессию базы вызывающего
  (`AsyncSession`). Она работает в его транзакции и сама не вызывает `commit`.
- Наружу отдаются неизменяемые объекты (`dataclass(frozen=True, slots=True)`), а не модели таблиц.
- Перечисления значений модуль реэкспортирует из своего `domain/values.py`.
- Идентификаторы имеют тип `uuid.UUID`.
- «Не найдено» для одиночного чтения это `None`, для списка пустой список. Исключение бросается,
  когда отсутствие объекта означает ошибку вызывающего.

Интерфейсы четырёх модулей сейчас заглушки: сигнатуры и типы настоящие, а тело бросает `NotImplementedError`.
Сигнатуры это договорённость между задачами, которые идут параллельно. Если владельцу модуля нужно
изменить сигнатуру, он меняет её вместе со всеми вызовами и пишет об этом в описании запроса на слияние.
Добавлять новые функции в свой интерфейс можно свободно.

## accounts (готов)

Файл: `backend/src/tnavigator/modules/accounts/interface.py`

| Имя | Что делает |
| --- | --- |
| `User` | Пользователь: `id`, `email`, `is_staff`, даты подтверждения возраста и согласия |
| `AuthRequest` | Тип запроса для эндпоинтов, которым нужен текущий пользователь: `request.user` это `User` |
| `require_staff` | Ограничение доступа для служебных эндпоинтов: `guards=[require_staff]` |
| `get_user(session, user_id)` | Пользователь по идентификатору, иначе `UserNotFoundError` |
| `get_calendar_token(session, user_id)` | Секрет для личной ссылки на календарь |
| `find_user_id_by_calendar_token(session, token)` | Чей это календарь, или `None` |
| `get_telegram_chat_id(session, user_id)` | Чат для напоминаний, или `None`, если Telegram не привязан |
| `find_user_id_by_telegram_chat(session, chat_id)` | Кто пишет боту, или `None` |
| `link_telegram(session, code=..., chat_id=...)` | Привязать чат по одноразовому коду. Бросает `TelegramLinkCodeInvalidError` или `TelegramChatTakenError` |

Эндпоинт любого модуля получает текущего пользователя так:

```python
from litestar import Controller, get
from tnavigator.modules.accounts.interface import AuthRequest
from tnavigator.web import DbSession

class ProfileController(Controller):
    path = "/api/profile"
    tags = ("profile",)

    @get("/")
    async def read(self, request: AuthRequest, db_session: DbSession) -> ProfileResponse:
        profile = await get_profile(db_session, request.user.id)
        ...
```

Привязка Telegram устроена так: человек нажимает кнопку в профиле, фронтенд вызывает
`POST /api/accounts/telegram/link-code` и показывает ссылку на бота с кодом, бот получает код
в команде `/start <код>` и вызывает `link_telegram`.

## profile (заглушка)

Файл: `backend/src/tnavigator/modules/profile/interface.py`

| Имя | Что делает |
| --- | --- |
| `Profile`, `ExamScore`, `Achievement` | Ответы онбординга, балл экзамена, достижение |
| `get_profile(session, user_id)` | Анкета, или `None`, пока онбординг не пройден |
| `get_skill_levels(session, user_id)` | Словарь «код навыка: уровень 0–3». Навык, которого нет в словаре, неизвестен и считается нулевым |
| `get_exam_scores(session, user_id)` | Все баллы. Пробный, прогнозный и итоговый приходят отдельными записями |
| `get_achievements(session, user_id)` | Достижения человека |
| `get_feed_reactions(session, user_id)` | Реакции в ленте: «идентификатор возможности: like или dislike» |
| `ensure_skill(session, code=..., name=..., domain=...)` | Идентификатор навыка по коду, с добавлением в справочник при необходимости. Нужен каталогу |
| `record_step_result(session, user_id, step_id=..., ...)` | Выполненный шаг добавляет в профиль достижение и навыки. Повторный вызов с тем же шагом ничего не меняет |

## catalog (готов)

Файл: `backend/src/tnavigator/modules/catalog/interface.py`. Подробности о сборщике, проверках и данных
в [catalog.md](catalog.md).

| Имя | Что делает |
| --- | --- |
| `Opportunity`, `Requirement`, `Outcome` | Возможность вместе с тем, что она требует и что даёт |
| `Program`, `AdmissionStat`, `ExamRequirement` | Программа вуза, проходные баллы по годам, требования к экзаменам |
| `Organization` | Организация с разговорными названиями |
| `OpportunityFilter` | Условия поиска. По умолчанию ищутся только опубликованные записи. Запись с неизвестным значением поля условие по этому полю проходит |
| `Subject`, `AudienceTrack`, `OpportunityFormat`, `ProgramLevel`, `SKILL_VOCABULARY` | Закрытые списки: предметы экзаменов, для кого возможность, формат, уровень программы, навыки каталога |
| `get_opportunities(session, ids)` | Возможности по идентификаторам, в порядке `ids`. Неизвестные пропускаются |
| `search_opportunities(session, filter_, limit=50)` | Поиск по условиям. Сначала ближайший дедлайн, записи без дедлайна в конце |
| `get_feed(session, track=..., grade=..., free_only=..., format=..., exclude_ids=..., today=..., limit=20)` | Лента для человека без цели: опубликованное, подходящее анкете и ещё открытое, вперемешку по видам. Каталог профиль не читает: ответы анкеты и уже отмеченные возможности передаёт вызывающий |
| `get_programs(session, ids)`, `search_programs(session, ...)` | Программы по идентификаторам и поиском (название, код, вуз). Поиск отдаёт только действующие |
| `get_admission_stats(session, program_id)` | Проходные баллы, новые годы первыми, отдельно бюджет и платное. `passing_score` пуст, если вуз его не публиковал |
| `get_exam_requirements(session, program_id)` | Экзамены программы. Строки с одним `choice_group` это предметы на выбор. `subject` это код из `Subject` |
| `find_organizations(session, name)` | Поиск по названию и разговорным названиям. Точное совпадение побеждает; несколько результатов значит, что нужно переспросить |
| `load_fixture_catalog(session)` | Наполнить каталог списком источников и сверенным вручную набором данных. Для тестов других модулей и локального запуска без ключа модели. То же делает `make seed` |

У `Opportunity` есть поле `is_stale`: последняя проверка источника не прошла, данные взяты из последней
опубликованной версии и в интерфейсе помечаются «уточняется». Рядом всегда есть `url` и `verified_at`.

`Outcome.condition` это минимальный результат, при котором возможность даёт своё: `prize_winner` значит
«призёр или победитель». `Outcome.id` не меняется, пока не меняется суть результата (вид, условие, программа,
предмет, навык), поэтому на него можно ссылаться из плана.

Когда опубликованная запись меняется, каталог вызывает `accompaniment.interface.record_event`:
`type` это `deadline_moved` (изменились только даты) или `rule_changed` (всё остальное), `origin` это `crawler`
или `staff`, заполнен `opportunity_id`, а в `payload` лежат `title`, `url`, `version`, `changes`
(`{поле: {"old": ..., "new": ...}}`) и `program_ids` (программы, которых касаются льготы записи).

## planning (заглушка)

Файл: `backend/src/tnavigator/modules/planning/interface.py`

| Имя | Что делает |
| --- | --- |
| `Goal`, `GoalVariant` | Цель и её варианты |
| `PlanVersion`, `PlanStep`, `StepEdge` | Версия плана с шагами, их расписанием и рёбрами графа |
| `get_active_goal(session, user_id)` | Активная цель человека. Она одна |
| `get_accepted_version(session, user_id)` | Принятая версия плана активной цели |
| `get_version(session, plan_version_id)` | Любая версия по идентификатору |
| `get_step(session, step_id)` | Шаг с расписанием из принятой версии |
| `get_plan_owner(session, plan_id)` | Чей это план |
| `find_plan_ids_affected_by(session, opportunity_ids=..., program_ids=...)` | Какие планы затрагивает изменение в каталоге |
| `set_step_status(session, step_id, status, ...)` | Отметить прогресс. Возвращает `False`, если ничего не изменилось: повторная отметка не должна порождать второе событие |

`PlanStep.serves_variant_ids` перечисляет варианты цели, которым служит шаг. Больше одного значит общий узел.

Создание целей, сборку и принятие версий задача по планированию добавит в интерфейс сама: их форма
зависит от того, как будет устроена проверка плана.

## agent (заглушка)

Файл: `backend/src/tnavigator/modules/agent/interface.py`

| Имя | Что делает |
| --- | --- |
| `AgentRun` | Запуск агента и его состояние |
| `start_run(session, user_id=..., trigger=..., goal_id=..., trigger_event_id=...)` | Записать запуск и поставить его в очередь. Возвращает идентификатор, результат приходит позже |
| `get_run(session, run_id)` | Состояние запуска |

## accompaniment (заглушка)

Файл: `backend/src/tnavigator/modules/accompaniment/interface.py`

| Имя | Что делает |
| --- | --- |
| `EventType`, `EventOrigin` | Известные типы событий и их источники. Список типов открытый |
| `record_event(session, type=..., origin=..., ...)` | Записать событие, которое может запустить перестройку. Пишется вместе со строкой `outbox` в транзакции вызывающего, поэтому обрабатывается тогда и только тогда, когда вызывающий зафиксировал изменения |
