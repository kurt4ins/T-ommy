# Т-Навигатор

Веб-сервис, который строит школьнику или студенту СПО несколько маршрутов к одной цели в ИТ,
сопровождает по дедлайнам и перестраивает план при изменениях, не обнуляя сделанное.

Сейчас в репозитории каркас: структура модулей, база из 34 таблиц, рабочие аккаунты
(регистрация, вход, текущий пользователь), очередь фоновых задач, автоматические проверки
и заготовка фронтенда. Остальные модули объявлены типизированными интерфейсами и наполняются
в следующих задачах.

## Быстрый старт

Нужен только Docker.

```bash
docker compose up --build
```

Команда поднимает PostgreSQL, Redis, применяет миграции и запускает API, обработчик фоновых задач
и планировщик. После запуска:

| Что | Адрес |
| --- | --- |
| API | http://localhost:8000 |
| Проверка состояния | http://localhost:8000/api/health |
| Документация API (Scalar) | http://localhost:8000/schema |
| Документация API (Swagger) | http://localhost:8000/schema/swagger |
| Описание API в OpenAPI | http://localhost:8000/schema/openapi.json |

Проверить, что всё работает:

```bash
curl -c cookies.txt -X POST http://localhost:8000/api/accounts/register \
  -H 'Content-Type: application/json' \
  -d '{"email": "me@example.com", "password": "long-enough-password", "age_confirmed": true, "consent": true}'
curl -b cookies.txt http://localhost:8000/api/accounts/me
```

Фронтенд запускается отдельно:

```bash
cd frontend && npm ci && npm run dev   # http://localhost:5173
```

## Состав репозитория

```
backend/            Модульный монолит на Python (Litestar, SQLAlchemy, Alembic, Taskiq)
  src/tnavigator/   Код приложения: шесть модулей и общая обвязка
  migrations/       Миграции Alembic
  tests/            Тесты pytest на настоящем PostgreSQL
frontend/           Фронтенд (React, TypeScript, Vite). Пока только заготовка
docs/               Документация
compose.yml         Запуск всего одной командой
.github/workflows/  Автоматические проверки при каждом изменении
```

## Документация

| Документ | О чём |
| --- | --- |
| [docs/spec.md](docs/spec.md) | Согласованная спецификация продукта: что строим, механики, схема, план работ |
| [docs/architecture.md](docs/architecture.md) | Модули, слои, правила зависимостей, как устроены запрос и фоновая задача |
| [docs/diagrams](docs/diagrams/README.md) | Схема контейнеров C4 и граф агента на LangGraph, картинки для слайдов |
| [docs/modules.md](docs/modules.md) | Публичные интерфейсы шести модулей: кто что предоставляет |
| [docs/catalog.md](docs/catalog.md) | Каталог и сборщик: единый формат, четыре проверки, карантин, источники, наполнение |
| [docs/database.md](docs/database.md) | Все 34 таблицы с типами и ограничениями |
| [docs/api.md](docs/api.md) | HTTP API: авторизация, формат ошибок, эндпоинты аккаунтов |
| [docs/quality.md](docs/quality.md) | Качество: что измерено на синтетическом наборе, что нет, и как повторить |
| [docs/development.md](docs/development.md) | Как разрабатывать: окружение, тесты, миграции, git flow, добавление кода в модуль |
| [docs/deployment.md](docs/deployment.md) | Настройки окружения и запуск на сервере |
| [docs/design/](docs/design/) | Визуальный стиль, компоненты и тон текстов |
| [frontend/README.md](frontend/README.md) | Заготовка фронтенда и работа с типами API |

## Команды

Частые действия собраны в `Makefile`, список выводит `make help`.

```bash
make up        # поднять всё в Docker
make infra     # поднять только PostgreSQL и Redis, чтобы запускать код и тесты с хоста
make check     # всё, что проверяет CI для бэкенда: линтер, границы модулей, типы, тесты
make openapi   # обновить описание API и типы для фронтенда
```
