# Диаграммы архитектуры

Картинки для слайдов (1920×1080, двойная плотность) и исходники Mermaid, которые GitHub рисует прямо в этом файле.
Сверено с кодом ветки `develop`: `compose.yml`, `backend/src/tnavigator/modules/agent/application/graph.py`,
`loop.py`, `tools.py`, `domain/grounding.py`.

| Файл | Что это |
| --- | --- |
| `c4-containers.png` | C4, уровень контейнеров, для слайда |
| `c4-containers.svg` | Та же схема без заголовка, векторная. Пересобрать: `node slides/to-svg.js slides/c4.html c4-containers.svg 40 145 1870 925` |
| `agent-build-graph.png` | Граф агента при построении маршрута, для слайда |
| `agent-chat-graph.png` | Граф агента в диалоге, запасной слайд |
| `*.mmd` | Исходники Mermaid тех же схем |
| `slides/` | HTML-исходники картинок для слайдов. Пересобрать: `node slides/shot.js $PWD/slides/c4.html c4-containers.png 2` (нужен Playwright) |

## C4: контейнеры

![C4, контейнеры](c4-containers.png)

Что сказать:

- Т-Навигатор это модульный монолит: один репозиторий, один образ бэкенда, одна база PostgreSQL. Процессы api, worker,
  scheduler и bot отличаются только командой запуска. Для хакатона это быстро в разработке и просто в развёртывании.
- Человек работает в веб-приложении на React. Тяжёлая работа не держит HTTP-запрос: API кладёт запуск агента
  в очередь на Redis, worker его выполняет, а страница опрашивает статус и показывает этапы по мере готовности.
- В worker живут четыре части: агент на LangGraph, планировщик маршрутов, сопровождение и сборщик каталога.
  Планировщик это чистый Python без модели: агент и перестройка плана вызывают его напрямую.
- Каталог наполняет сборщик: обходит сайты вузов и олимпиад с уважением к robots.txt, дважды извлекает записи
  моделью и пропускает их через четыре проверки. У каждого источника свой интервал обхода: раз в сутки или раз
  в неделю. Если текст страницы не изменился (сверяется хеш), модель не вызывается. Что не прошло, уходит в карантин, а не к пользователю.
- Сопровождение ведёт человека после построения: напоминания и уведомления в Telegram, календарь по подписке ICS,
  перестройка плана, когда в каталоге сдвинулся срок.

```mermaid
%% C4, уровень контейнеров. Сверено с compose.yml и backend/src/tnavigator на ветке develop.
flowchart TB
    user["<b>Школьник или студент колледжа</b><br/><span class='t'>[Человек]</span><br/>Строит маршрут к цели в ИТ<br/>и идёт по нему"]

    subgraph sys["Т-Навигатор · модульный монолит: один репозиторий, один образ бэкенда, одна база"]
        direction TB
        spa["<b>Веб-приложение</b><br/><span class='t'>[React 19, Vite, TanStack Query, React Flow]</span><br/>Анкета, лента, граф маршрута,<br/>диалог с агентом"]
        api["<b>API</b><br/><span class='t'>[Python 3.13, Litestar, JWT в cookie]</span><br/>REST и OpenAPI. Ставит запуски агента<br/>в очередь, отдаёт календарь plan.ics"]
        bot["<b>Telegram-бот</b><br/><span class='t'>[aiogram, long polling]</span><br/>Привязка аккаунта,<br/>ответы на кнопки"]
        scheduler["<b>Планировщик задач</b><br/><span class='t'>[Taskiq scheduler, cron]</span><br/>Обход источников, напоминания"]

        subgraph worker["Worker · Taskiq: фоновые задачи"]
            direction LR
            agent["<b>Агент</b><br/><span class='t'>[LangGraph, 19 инструментов]</span><br/>Выбирает возможности<br/>и объясняет маршрут"]
            planner["<b>Планировщик маршрутов</b><br/><span class='t'>[чистый Python, без LLM]</span><br/>Собирает граф шагов<br/>и проверяет план кодом"]
            crawler["<b>Сборщик каталога</b><br/><span class='t'>[httpx, 4 проверки]</span><br/>Извлекает записи,<br/>публикует или в карантин"]
            accomp["<b>Сопровождение</b><br/><span class='t'>[события, outbox]</span><br/>Перестройка плана,<br/>напоминания"]
        end

        redis[("<b>Redis 7</b><br/><span class='t'>[Redis Streams]</span><br/>Очередь задач с подтверждением")]
        pg[("<b>PostgreSQL 17</b><br/><span class='t'>[SQLAlchemy, Alembic]</span><br/>Профили, каталог с версиями,<br/>планы, запуски агента, события")]
    end

    llm["<b>Языковая модель</b><br/><span class='t'>[OpenAI-совместимый API]</span>"]
    sites["<b>Сайты источников</b><br/><span class='t'>[вузы, олимпиады, курсы]</span>"]
    tg["<b>Telegram Bot API</b>"]
    cal["<b>Календарь человека</b><br/><span class='t'>[подписка ICS, любое приложение]</span>"]

    user -- "HTTPS" --> spa
    user -- "чат" --> tg
    spa -- "JSON, опрос статуса запуска" --> api
    cal -- "GET /calendar/{token}/plan.ics" --> api
    api -- "SQL" --> pg
    api -- "agent.execute_run" --> redis
    scheduler -- "периодические задачи" --> redis
    redis -- "задачи" --> worker
    agent -- "вызывает напрямую" --> planner
    accomp -- "replan" --> planner
    worker -- "SQL" --> pg
    agent -- "выбор и объяснение" --> llm
    crawler -- "извлечение записей, 2 прогона" --> llm
    crawler -- "HTTP, robots.txt, пауза 3 с" --> sites
    accomp -- "уведомления" --> tg
    tg -- "сообщения и кнопки" --> bot
    bot -- "SQL" --> pg

    classDef person fill:#FFDD2D,stroke:#C9A800,color:#333333
    classDef container fill:#FFFFFF,stroke:#336FEE,stroke-width:2px,color:#333333
    classDef code fill:#E8F6EE,stroke:#2A9D62,stroke-width:2px,color:#333333
    classDef model fill:#FFF6C2,stroke:#C9A800,stroke-width:2px,color:#333333
    classDef store fill:#EEF3FE,stroke:#336FEE,stroke-width:2px,color:#333333
    classDef external fill:#F0F1F3,stroke:#858B94,stroke-dasharray:5 4,color:#333333
    class user person
    class spa,api,bot,scheduler,crawler,accomp container
    class agent model
    class planner code
    class redis,pg store
    class llm,sites,tg,cal external
    style sys fill:#FAFAFB,stroke:#696F78,stroke-width:1px,stroke-dasharray:8 4,color:#333333
    style worker fill:#F6F7F8,stroke:#336FEE,stroke-width:2px,color:#333333
```

## Агент: построение маршрута

![Граф агента](agent-build-graph.png)

Что сказать:

- Граф фиксирован: шесть этапов всегда идут в одном порядке. Внутри этапа модель сама выбирает, какие инструменты
  вызвать, но видит только инструменты этого этапа.
- Маршрут собирает не модель. На этапе «Собрать» модель вызывает `propose_strategies`, а детерминированный
  планировщик строит маршрут под каждую стратегию (экзамены, олимпиады, комбинированный) и проверяет его кодом.
  Модель только выбирает или исключает возможности.
- Если ни один маршрут не прошёл проверку, у модели одна попытка починки по машинным ошибкам проверки. Не вышло,
  и человек получает честный отказ, а прежний план остаётся в силе.
- Перед тем как слова модели попадут к человеку, FactLedger сверяет каждое число, дату и льготу «без вступительных»
  с ответами инструментов. Есть лишнее значение: одна попытка переписать, потом текст собирает код из чисел
  планировщика. Придуманная цифра до человека не доходит.
- У каждого запуска есть потолок: 40 вызовов модели, 200 000 токенов, 180 секунд. Каждый шаг записан в историю
  запуска, его видно в панели диалога.

```mermaid
%% Граф агента для построения маршрута: build_graph в backend/src/tnavigator/modules/agent/application/graph.py
%% Жёлтое: модель выбирает инструменты этапа и пишет слова. Зелёное: решает код. Красное: честный отказ.
flowchart LR
    start([START]) --> understand
    understand["<b>1. Понять цель и профиль</b><br/>get_profile, get_goal, get_plan"]
    search["<b>2. Найти возможности</b><br/>search_opportunities, search_programs,<br/>get_program_details, find_organizations"]
    check["<b>3. Проверить условия</b><br/>get_admission, build_draft"]
    assemble["<b>4. Собрать маршруты</b><br/>propose_strategies: планировщик строит<br/>и проверяет маршрут кодом"]
    ok1{"Есть маршрут,<br/>прошедший проверку?"}
    repair["<b>Починка, 1 попытка</b><br/>модель читает ошибки проверки"]
    ok2{"Теперь прошёл?"}
    compare["<b>5. Сравнить стратегии</b><br/>compare_strategies"]
    explain["<b>6. Объяснить</b><br/>ответ JSON без инструментов"]
    ledger{"FactLedger: все числа,<br/>даты и льготы из инструментов?"}
    rewrite["<b>Переписать</b>, 1 попытка"]
    fallback["<b>Запасной текст</b><br/>из чисел планировщика"]
    result(["Версии плана «предложена»,<br/>одна транзакция"])
    noData(["Отказ: нужна анкета или цель"])
    invalid(["Отказ plan_invalid,<br/>прежний план в силе"])

    understand -- "нет анкеты или цели" --> noData
    understand --> search --> check --> assemble --> ok1
    ok1 -- да --> compare
    ok1 -- нет --> repair --> ok2
    ok2 -- да --> compare
    ok2 -- нет --> invalid
    compare --> explain --> ledger
    ledger -- да --> result
    ledger -- нет --> rewrite --> ledger
    ledger -- "снова нет" --> fallback --> result

    classDef model fill:#FFF6C2,stroke:#C9A800,stroke-width:2px,color:#333333
    classDef code fill:#E8F6EE,stroke:#2A9D62,stroke-width:2px,color:#333333
    classDef fail fill:#FDECEE,stroke:#D93643,stroke-width:2px,color:#333333
    classDef term fill:#333333,stroke:#333333,color:#FFFFFF
    class understand,search,check,assemble,repair,compare,explain,rewrite model
    class ok1,ok2,ledger,fallback,result code
    class noData,invalid fail
    class start term
```

## Агент: диалог

![Граф диалога](agent-chat-graph.png)

Здесь у графа есть развилка: этап «Понять» определяет намерение, и дальше сообщение идёт по своей ветке. Вопрос
получает ответ с проверкой фактов, новость о себе записывается событием и может перестроить план, просьба изменить
план проходит ту же сборку и проверку кодом, а на сообщение не по теме отвечает заготовленный текст: модель
ничего не пишет на постороннюю тему.

```mermaid
%% Граф агента для диалога: chat_graph в backend/src/tnavigator/modules/agent/application/graph.py
flowchart LR
    start([START]) --> understand["<b>Понять</b><br/>модель определяет намерение"]
    understand -- why --> why["<b>Ответить на вопрос</b><br/>проверить факты инструментами,<br/>объяснить, FactLedger"]
    understand -- news --> news["<b>Записать новость</b><br/>record_news: событие<br/>может перестроить план"]
    understand -- change --> assemble["<b>Собрать маршрут</b><br/>propose_version, проверка кодом"]
    understand -- "clarify:<br/>один точный вопрос" --> finish([END])
    understand -- "off_topic:<br/>фиксированный отказ" --> finish
    assemble --> ok{"Прошёл проверку?"}
    ok -- нет, 1 раз --> repair["<b>Починка</b>"] --> ok
    ok -- да --> explainChange["<b>Объяснить изменение</b><br/>новая версия ждёт<br/>подтверждения человека"]
    ok -- "снова нет" --> invalid(["Отказ plan_invalid"])
    why --> finish
    news --> finish
    explainChange --> finish

    classDef model fill:#FFF6C2,stroke:#C9A800,stroke-width:2px,color:#333333
    classDef code fill:#E8F6EE,stroke:#2A9D62,stroke-width:2px,color:#333333
    classDef fail fill:#FDECEE,stroke:#D93643,stroke-width:2px,color:#333333
    classDef term fill:#333333,stroke:#333333,color:#FFFFFF
    class understand,why,news,assemble,repair,explainChange model
    class ok code
    class invalid fail
    class start,finish term
```
