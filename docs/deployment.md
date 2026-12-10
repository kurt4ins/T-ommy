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

`docker compose` дополнительно понимает переменные из файла `.env` в корне репозитория
(образец в `.env.example`): `POSTGRES_PASSWORD`, `POSTGRES_PORT`, `REDIS_PORT`, `API_PORT`.

Тесты берут базу из `TNAV_TEST_DATABASE_URL`, по умолчанию
`postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator_test`.

## Запуск на сервере

Целевая схема из спецификации: один сервер, Docker Compose, домен с HTTPS. В каркасе готова только
первая часть: `compose.yml` поднимает все процессы бэкенда. HTTPS, домен, раздача собранного фронтенда
и автоматическая выкладка пока не настроены, это отдельная задача.

Минимум, без которого сервис нельзя открывать наружу:

```bash
# .env в корне репозитория на сервере
TNAV_ENVIRONMENT=prod
TNAV_JWT_SECRET=<openssl rand -hex 32>
TNAV_COOKIE_SECURE=true
TNAV_CORS_ORIGINS=["https://<домен>"]
POSTGRES_PASSWORD=<надёжный пароль>
```

```bash
docker compose up --build -d --wait
```

Что стоит знать:

- PostgreSQL и Redis слушают только `127.0.0.1` сервера. API слушает порт `API_PORT` на всех адресах:
  перед ним должен стоять обратный прокси с HTTPS, а сам порт стоит закрыть снаружи.
- Миграции применяет сервис `migrate` при каждом запуске, остальные сервисы ждут его успешного завершения.
- Данные лежат в томах `postgres-data` и `redis-data`. `docker compose down` их сохраняет,
  `docker compose down -v` удаляет.
- Сервис `scheduler` должен работать в одном экземпляре, иначе периодические задачи задвоятся.
  `worker` можно запускать в нескольких.
- Резервные копии базы не настроены.
