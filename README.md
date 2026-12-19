# Resto Service

Асинхронный backend для Telegram Mini App. На этапе 2 доступны технические маршруты и OpenAPI. Бизнес-модули и ревизии схемы появятся позднее.

## Окружение

Python 3.13, PostgreSQL 16, macOS или Linux. Выполняйте команды из корня проекта в активированном окружении. Для новой установки зависимостей используйте `python -m pip install -r requirements.txt`. В подготовленном окружении повторять установку не требуется.

Сохраните существующий .env. Для новой установки скопируйте .env.example через `cp -n .env.example .env` и заполните локальные значения. Создайте отдельные базы и используйте для тестов роль с доступом только к тестовой БД. Зарезервированные символы в логине и пароле кодируйте для URL.

| Переменные | Назначение |
|---|---|
| APP_NAME, APP_ENV | Заголовок OpenAPI и окружение. test и testing выбирают тестовую базу |
| DEBUG, LOG_LEVEL | DEBUG включает подробные логи приложения без HTTP-трассировок. Обычный уровень INFO |
| API_V1_PREFIX | /api/v1 для будущих бизнес-маршрутов |
| DATABASE_URL | Основная БД, схема postgresql+asyncpg или postgresql |
| TEST_DATABASE_URL | Отдельный URL базы resto_service_test_db без query-параметров |
| CORS_ORIGINS | JSON-массив разрешённых источников или список через запятую, без звёздочки |
| TELEGRAM_BOT_TOKEN, TELEGRAM_INIT_DATA_MAX_AGE_SECONDS | Токен бота и срок действия initData в секундах, резерв этапа 3 |
| JWT_SECRET_KEY, JWT_ALGORITHM, JWT_ACCESS_TOKEN_EXPIRE_MINUTES | Ключ, алгоритм и срок действия JWT в минутах, резерв этапа 3 |

## Проверка

```bash
python -m ruff check app tests migrations
python -m ruff format --check app tests migrations
python -m pytest -q tests/unit
APP_ENV=test python -m alembic current
APP_ENV=test python -m pytest -q tests/integration
python -m alembic current
python -m uvicorn app.main:create_app --factory --reload
```

Unit-тесты подменяют проверку подключения. Pytest принудительно выбирает тестовый URL. Интеграционные тесты используют PostgreSQL и проверяют имя подключённой базы. При отсутствии или неверном адресе тестовой БД подключение блокируется. Для полного прогона с покрытием используйте `APP_ENV=test python -m pytest --cov=app --cov-report=term-missing`.

Alembic current должен завершиться без ошибки. Пока ревизий нет, вывод может быть пустым. Когда появятся ревизии, применяйте их сначала к тестовой базе командой `APP_ENV=test python -m alembic upgrade head`, затем к основной через `python -m alembic upgrade head` при APP_ENV=development. При старте приложения схема не меняется.

Во втором терминале проверьте ответы.

```bash
curl -i http://127.0.0.1:8000/health
curl -i http://127.0.0.1:8000/ready
curl -i http://127.0.0.1:8000/docs
```

Ожидаются 200 и статусы ok, ready, затем HTML [Swagger UI](http://127.0.0.1:8000/docs). Схема доступна по /openapi.json.

Для проверки отказа запустите отдельный экземпляр с заведомо закрытым локальным портом PostgreSQL. Переменные действуют только для этого процесса.

```bash
APP_ENV=development DATABASE_URL=postgresql+asyncpg://127.0.0.1:1/unreachable python -m uvicorn app.main:create_app --factory --port 8001
```

В другом терминале запросите /health и /ready на порту 8001. Ожидаются соответственно 200 и 503 с кодом DATABASE_UNAVAILABLE. Остановите процессы через Ctrl+C.

## Структура

Модульный монолит. app/main.py собирает приложение, app/core отвечает за настройки, ошибки и логи, app/db управляет подключениями, app/api объединяет маршруты. migrations содержит окружение Alembic, tests разделены на unit и integration. См. [архитектуру](docs/ARCHITECTURE.md), [требования](docs/REQUIREMENTS.md) и [ход разработки](docs/PROGRESS.md).
