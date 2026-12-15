# FootBY

Основа backend FootBY Core по BE-01: аккаунты, сессионная авторизация, роли и OpenAPI.

## Backend (Python 3.13)

```sh
python3.13 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.lock
```

Для production-образа используется `backend/requirements.lock`. Файлы `requirements.in` и `requirements-dev.in` задают прямые зависимости; lock-файлы фиксируют весь разрешённый набор.

## Frontend (Node.js 24)

```sh
cd frontend
npm ci
./node_modules/.bin/playwright install chromium
```

Команды сборки и проверок из `frontend/package.json` начнут работать после добавления исходников, конфигураций и тестов.

## Локальная база

```sh
cp -n .env.example .env
# Замените FOOTBY_DB_PASSWORD в .env на локальный секрет.
docker compose up -d db
docker compose ps
```

Файл `.env` не добавляется в Git. База доступна только на `127.0.0.1:55432` и хранит данные в отдельном Docker volume.

## Backend BE-01

Для запуска задайте `FOOTBY_SECRET_KEY` как случайный секрет, а также `FOOTBY_DB_PASSWORD` для PostgreSQL. Без пароля БД используется локальный SQLite; в CI он создаётся в памяти. Для отправки писем настройте `FOOTBY_EMAIL_HOST`, `FOOTBY_EMAIL_PORT`, `FOOTBY_EMAIL_USER`, `FOOTBY_EMAIL_PASSWORD`, `FOOTBY_EMAIL_TLS` и `FOOTBY_FROM_EMAIL`. По умолчанию используется SMTP, токены не выводятся в консоль.

```sh
export FOOTBY_SECRET_KEY='replace-with-a-random-local-secret'
backend/.venv/bin/python backend/manage.py migrate
backend/.venv/bin/python backend/manage.py runserver
```

API находится под `/api/v1/`: `auth/csrf`, `auth/register`, `auth/verify-email`, `auth/login`, `auth/logout`, `auth/password-reset`, `auth/password-reset/confirm`, `me`, `me/roles`, `me/role-context`, `me/email-change`, `me/email-change/confirm`, `users/{id}`. Схема OpenAPI: `/api/v1/schema/`. Для изменяющих запросов браузер должен отправлять CSRF-токен из `auth/csrf` в заголовке `X-CSRFToken`.

Google/OAuth-вход в BE-01 не включён: доступность провайдера и безопасный сценарий доказательства владения ещё не подтверждены. Таблица `AuthIdentity` подготовлена, но публичных маршрутов создания или привязки нет. Совпадение имени или email не привязывает провайдера автоматически.

## Backend BE-02

Команды и членство доступны через `/api/v1/teams`: создание, список и редактирование команды, состав тренеров и игроков, история, приглашения тренеров, передача управления и выход из команды. Входящие приглашения и передачи доступны по `/api/v1/me/coach-invitations` и `/api/v1/me/ownership-transfers`. Изменяющие запросы требуют действующей сессии и CSRF.

В команде может быть один главный и один второй тренер. Приглашение не выдаёт доступ до принятия; принятие и передача управления блокируют запись команды в транзакции. Завершённые связи и события истории сохраняются. Выход последнего главного переводит команду в `restricted` и ставит отметку обязательной проверки основания хранения. Произвольная перепривязка членства игрока блокируется и на модельном пути записи. Для добавления и перевода игроков публичного маршрута пока нет: законное основание и процедура перевода должны быть реализованы вместе с BE-03. Родительские разрешения и их отзыв относятся к BE-05.

## BE-07

[REST-контракт, согласованные маршруты и интеграционные проверки](docs/BE-07.md).
Снимок схемы: [OpenAPI](docs/openapi.yaml).
