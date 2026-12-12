# Настройки и запуск на сервере

## Настройки

Бэкенд читает настройки из переменных окружения с префиксом `TNAV_` (или из файла `backend/.env`
при запуске с хоста). Источник правды: `backend/src/tnavigator/config.py`.

| Переменная | По умолчанию | Что задаёт |
| --- | --- | --- |
| `TNAV_ENVIRONMENT` | `dev` | `dev`, `test` или `prod`. В `dev` ответы об ошибках содержат отладочные подробности. В `test` очередь задач работает в том же процессе |
| `TNAV_DATABASE_URL` | `postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator` | Подключение к PostgreSQL |
| `TNAV_REDIS_URL` | `redis://localhost:6379/0` | Подключение к Redis |
| `TNAV_JWT_SECRET` | значение для разработки | Секрет подписи токенов. В `prod` приложение не запустится со значением по умолчанию |
| `TNAV_ACCESS_TOKEN_TTL_HOURS` | `336` (14 дней) | Срок жизни входа |
| `TNAV_COOKIE_SECURE` | `false` | `true`, когда сайт работает по HTTPS: cookie перестанет уходить по незащищённому соединению |
| `TNAV_CORS_ORIGINS` | `["http://localhost:5173"]` | Адреса фронтенда, которым разрешены запросы к API, списком JSON |
| `TNAV_TELEGRAM_LINK_CODE_TTL_MINUTES` | `15` | Сколько действует код привязки Telegram |
| `TNAV_TELEGRAM_BOT_TOKEN` | не задан | Токен бота от @BotFather. Без него бот простаивает, напоминания не отправляются, всё остальное работает |
| `TNAV_TELEGRAM_BOT_USERNAME` | не задан | Имя бота без `@`. Из него строится ссылка для привязки |
| `TNAV_PUBLIC_BASE_URL` | `http://localhost:8000` | Адрес сервиса снаружи. Из него строится ссылка на календарь |
| `TNAV_NOTIFICATIONS_TIMEZONE` | `Europe/Moscow` | Часовой пояс напоминаний и тихих часов, один для всех |
| `TNAV_REMINDER_HOUR` | `10` | Час по этому поясу, в который уходят напоминания и недельная сводка |
| `TNAV_DEADLINE_MISSED_GRACE_DAYS` | `1` | Сколько полных дней после дедлайна ждать отметки, прежде чем записать событие «дедлайн пропущен» |
| `TNAV_LLM_BASE_URL` | пусто | Адрес API языковой модели с интерфейсом OpenAI. Пусто значит адрес по умолчанию из библиотеки `openai` |
| `TNAV_LLM_API_KEY` | пусто | Ключ API модели. Без ключа и имени модели сборщик ничего не извлекает, а агент отвечает, что результат сейчас недоступен. Остальное работает |
| `TNAV_LLM_MODEL` | пусто | Имя модели |
| `TNAV_LLM_TIMEOUT_SECONDS` | `120` | Сколько ждать ответа модели |
| `TNAV_AGENT_MAX_MODEL_CALLS` | `40` | Потолок обращений к модели за один запуск агента |
| `TNAV_AGENT_MAX_TOKENS` | `200000` | Потолок токенов за один запуск, запрос и ответ вместе |
| `TNAV_AGENT_MAX_SECONDS` | `180` | Потолок времени одного запуска. Запуск, который никто не завершил за этот срок с запасом, закрывается как потерянный |
| `TNAV_AGENT_STAGE_MAX_STEPS` | `6` | Сколько обращений к модели даётся на один этап, прежде чем он закрывается |
| `TNAV_AGENT_REPAIR_ATTEMPTS` | `1` | Сколько раз агент чинит маршрут, не прошедший проверку, прежде чем отказать |
| `TNAV_AGENT_RUNS_PER_DAY` | `40` | Сколько запусков агента человек может начать за сутки: построения, сообщения в диалоге и подбор целей вместе |
| `TNAV_AGENT_SUGGEST_MIN_REACTIONS` | `5` | Сколько отметок в ленте нужно, чтобы агент предложил цели. Если человеку доступно меньше карточек (отмеченные плюс оставшиеся в ленте), хватает их всех, но не меньше одной |
| `TNAV_CRAWLER_USER_AGENT` | `TNavigatorBot/0.1 (...)` | Как сборщик представляется сайтам. По этому имени он ищет свои правила в `robots.txt` |
| `TNAV_CRAWLER_DELAY_SECONDS` | `3` | Пауза между запросами к одному сайту. Если сайт просит больше (`Crawl-delay`), берётся его значение |
| `TNAV_CRAWLER_TIMEOUT_SECONDS` | `30` | Сколько ждать ответа сайта |

`docker compose` дополнительно понимает переменные из файла `.env` в корне репозитория
(образец в `.env.example`): `POSTGRES_PASSWORD`, `POSTGRES_PORT`, `WEB_PORT` (только для локального
`compose.yml`), `REDIS_PORT`, `API_PORT`, а на сервере `TNAV_DATABASE_URL` для `compose.prod.yml`.

Тесты берут базу из `TNAV_TEST_DATABASE_URL`, по умолчанию
`postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator_test`.

## Запуск на сервере

На сервере используется отдельный файл `compose.prod.yml`. Обычный `compose.yml` предназначен для
локального запуска: он поднимает свой PostgreSQL и открывает порты на `127.0.0.1`.

Нужны внешняя Docker-сеть `proxy_net`, PostgreSQL с заранее созданными базой и пользователем,
а также основной Caddy, подключённый к `proxy_net`. PostgreSQL должен быть доступен из этой сети
по имени контейнера или другому доступному адресу. `localhost` внутри контейнера — не адрес хоста.

В корневом `.env` задайте:

```dotenv
TNAV_ENVIRONMENT=prod
TNAV_DATABASE_URL=postgresql://tnav:password@postgres:5432/tnavigator
TNAV_JWT_SECRET=<результат openssl rand -hex 32>
TNAV_COOKIE_SECURE=true
TNAV_CORS_ORIGINS=["https://example.com"]
TNAV_PUBLIC_BASE_URL=https://example.com
```

Замените адрес, учётные данные и домен. Специальные символы в логине и пароле необходимо закодировать для URL (например, `@` как `%40`).
Если PostgreSQL работает на хосте, предоставьте контейнерам
доступ к его адресу и настройте PostgreSQL и firewall соответствующим образом.
При необходимости задайте переменные модели и Telegram из `.env.example`.

```bash
docker compose -f compose.prod.yml up --build -d --wait   # или make prod
docker compose -f compose.prod.yml run --rm api python -m tnavigator.modules.catalog.infrastructure.seed_cli
```

В основной Caddyfile сервера добавьте, заменив домен:

```caddy
example.com {
    reverse_proxy tnavigator-web:80
}
```

Основной Caddy должен быть подключён к `proxy_net`. Внутренний Caddy `web` слушает порт 80
только в Docker-сети, раздаёт собранный фронтенд и отправляет `/api` и `/schema` на API.
После изменения основного Caddyfile проверьте и перезагрузите конфигурацию вашего Caddy.
Откройте `https://example.com`, состояние API — `https://example.com/api/health`.

Миграции выполняются автоматически. Redis хранит данные в Docker-томе; база PostgreSQL и её
резервное копирование управляются отдельно. `scheduler` и `bot` запускайте в одном экземпляре.
Не записывайте полные URL `/api/accompaniment/calendar/...` в общедоступные журналы прокси:
ссылка календаря содержит секрет.
