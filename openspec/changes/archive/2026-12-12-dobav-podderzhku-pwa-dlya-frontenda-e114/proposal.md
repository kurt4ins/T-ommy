# Установка Т-Навигатора на главный экран

## Why

Сейчас у Т-Навигатора нет манифеста веб-приложения и иконок для установки. Пользователю нужен способ открывать сайт с главного экрана телефона в отдельном окне приложения.

## What Changes

- Добавить веб-манифест с названием «Т-Навигатор», стартовым адресом, областью действия, режимом `standalone` и иконками для Android и iOS.
- Подключить service worker в рабочей сборке. Приложение продолжит работать через сеть, без офлайн-хранилища и очереди запросов.
- Описать установку через меню Chrome на Android и меню «Поделиться» в Safari на iOS.

## Impact

- Новая спецификация `frontend-pwa`.
- Метаданные и иконки в `frontend/index.html`, `frontend/public/manifest.webmanifest`, `frontend/public/favicon.svg` (источник оформления), `frontend/public/icons/icon-192.png`, `frontend/public/icons/icon-512.png` и `frontend/public/icons/apple-touch-icon.png`.
- Service worker и его подключение в `frontend/public/sw.js`, `frontend/src/pwa/register.ts` и `frontend/src/main.tsx`.
- Проверки в `frontend/src/pwa/pwa.test.ts` и существующий набор `frontend/src/api/real.test.ts`. Инструкция в `frontend/README.md`.

## Invariants

- В обычной вкладке и при запуске с главного экрана действуют существующие правила входа, выхода и доступа к служебному экрану.
- Service worker не перехватывает, не сохраняет и не повторяет запросы к `/api` и `/schema`; закрытые данные и ответы API не попадают в Cache Storage.
- Прямые ссылки на маршруты SPA открываются и перезагружаются по существующим правилам маршрутизации.
- Отсутствие поддержки service worker, отказ его регистрации или недоступность установки не мешают загрузке сайта в браузере.

## Checks

- `(cd frontend && npm test -- src/api/real.test.ts src/pwa)`
