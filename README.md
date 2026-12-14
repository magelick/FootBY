# FootBY

Подготовка зависимостей для FootBY Core. Код приложения и тесты ещё не добавлены.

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
