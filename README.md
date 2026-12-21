# Resto Service

Асинхронный backend для Telegram Mini App. На этапе 10 доступны вход через Telegram, профиль, ресторан, каталог, корзина, оформление заказов, история, отмена, административный API и диагностика.

**Этап 10.** Перед запуском FastAPI дополнительно задать ADMIN_JWT_SECRET_KEY и ADMIN_RATE_LIMIT_KEY, список ADMIN_ALLOWED_ORIGINS и параметры cookie. [Готовый локальный запуск без изменения .env](docs/ADMIN_AUTH_CHECK.md#3-локальный-сервер). Значения по умолчанию приведены в .env.example с локальным исключением ADMIN_COOKIE_SECURE=false. При отсутствии параметра Secure включён. Секреты в репозиторий не добавлять.

## Окружение

Python 3.13, PostgreSQL 16, macOS или Linux. Выполняйте команды из корня проекта в активированном окружении. Для новой установки зависимостей используйте `python -m pip install -r requirements.txt`. В подготовленном окружении повторять установку не требуется.

Сохраните существующий .env. Для новой установки скопируйте .env.example через `cp -n .env.example .env` и заполните локальные значения. Создайте отдельные базы и используйте для тестов роль с доступом только к тестовой БД. Зарезервированные символы в логине и пароле кодируйте для URL.

| Переменные | Назначение |
|---|---|
| APP_NAME, APP_ENV | Заголовок OpenAPI и окружение. test и testing выбирают тестовую базу |
| DB_LOCK_TIMEOUT_MS | Ожидание одной блокировки PostgreSQL в API, 1–60000 мс, по умолчанию 5000 |
| DEBUG, LOG_LEVEL | DEBUG включает подробные логи приложения без HTTP-трассировок. Обычный уровень INFO |
| API_V1_PREFIX | /api/v1 для будущих бизнес-маршрутов |
| DATABASE_URL | Основная БД, схема postgresql+asyncpg или postgresql |
| TEST_DATABASE_URL | Отдельный URL базы resto_service_test_db без query-параметров |
| CORS_ORIGINS | JSON-массив разрешённых источников или список через запятую, без звёздочки |
| TELEGRAM_BOT_TOKEN, TELEGRAM_INIT_DATA_MAX_AGE_SECONDS | Токен бота и срок действия initData в секундах |
| JWT_SECRET_KEY, JWT_ALGORITHM, JWT_ACCESS_TOKEN_EXPIRE_MINUTES | Ключ, алгоритм и срок действия JWT в минутах |

Для обычного запуска приложения сначала задайте параметры панели из инструкции выше. Для приложения, Alembic и скриптов заполните TELEGRAM_BOT_TOKEN и JWT_SECRET_KEY (отдельный случайный секрет длиной от 32 символов). Поддерживается HS256. Сроки действия должны быть положительными. Не публикуйте секреты и initData.

## Этап 9 · Условия проверки

Целевая среда Linux — Debian 13, Python 3.13, PostgreSQL 16, venv и pip. Для пяти зависимостей macOS добавлены маркеры darwin. Версии не менялись. Установка на Debian пока не проверена. В отдельном чистом окружении после установки выполните `python -m pip check`.

Для Alembic и скриптов admin_account, init_restaurant, seed_catalog и first_admin задавайте APP_ENV в окружении процесса. Одного .env для этих команд недостаточно. Допустимы development, production, test и testing. В режиме pytest всегда выбирается тестовая БД. Проверьте у администратора PostgreSQL, что тестовая роль не имеет CONNECT к основной базе, в том числе через PUBLIC и членство в других ролях. Используйте отдельную БД с именем resto_service_test_db, без параметров в URL. Проверка имени не различает два кластера с одинаковыми именами баз.

Ревизия 0006 добавляет ограничения. Перед применением сохраните резервную копию, остановите параллельные записи и проверьте [пределы](docs/REQUIREMENTS.md#технические-пределы-этапа-9). Если обнаружены превышения, остановитесь и согласуйте обработку данных. Миграция не исправляет записи автоматически. Проверяйте сначала только тестовую БД. В случае 503 DATABASE_BUSY повтор оформления выполняйте с теми же телом и Idempotency-Key.

## Проверка

```bash
python -m ruff check app tests migrations scripts
python -m ruff format --check app tests migrations scripts
APP_ENV=test python -m pytest -q tests/unit
APP_ENV=test python -m alembic heads
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -q tests/integration
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m uvicorn app.main:create_app --factory --no-proxy-headers --no-access-log
```

Unit-тесты подменяют проверку подключения. Pytest принудительно выбирает тестовый URL. Интеграционные тесты используют PostgreSQL и проверяют имя подключённой базы. При отсутствии или неверном адресе тестовой БД подключение блокируется. Для полного прогона с покрытием используйте `APP_ENV=test python -m pytest --cov=app --cov-report=term-missing`.

Alembic current должен показать 0009 (head). При старте приложения схема не меняется.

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

## Проверка этапа 3

Основная база выбирается при APP_ENV=development. Тестовой роли нужны права на временные таблицы. Интеграционные тесты используют синтетические подписи. Тест конкуренции создаёт запись со случайным Telegram ID и удаляет её после проверки.

1. Запустите APP_ENV=test python -m scripts.init_restaurant повторно. GET /api/v1/restaurant должен вернуть ту же карточку Resto Service и settings с выключенным приёмом заказов. Контакты и адрес изначально не заполнены.
2. В локальном Swagger UI вызовите POST /api/v1/auth/telegram с телом {"initData":"..."} и свежей исходной строкой Telegram.WebApp.initData своего приложения. Неверная подпись даёт 401. Для автоматической проверки реальный бот не требуется.
3. В Authorize вставьте только access_token. GET /api/v1/users/me возвращает профиль. PATCH по тому же адресу с {"phone":"+1 202 555 0123"} сохраняет номер в E.164. Попытка передать role даёт 422. После Logout запрос профиля даёт 401.
4. После независимой проверки личности и Telegram ID выполните APP_ENV=test python -m scripts.first_admin. Дважды введите ID скрытым вводом. При наличии любого ADMIN операция заблокирована. Повторите GET профиля с действующим токеном и проверьте роль ADMIN.

## Этап 4 · Демокаталог

После миграции 0002 и инициализации одного ресторана можно заполнить демонстрационное меню. При первом запуске на пустом каталоге появятся 6 корней, 4 подкатегории, 21 товар и 5 групп. Повторный запуск сохраняет правки и добавляет отсутствующие демостроки. Физически удалённые демозаписи и привязки будут созданы снова. Настройки ресторана не меняются.

```bash
APP_ENV=test python -m scripts.seed_catalog
APP_ENV=test python -m uvicorn app.main:create_app --factory --no-proxy-headers --no-access-log
```

В другом терминале выполните запросы без авторизации. Подставьте UUID из ответов /categories и /products.

```bash
API=http://127.0.0.1:8000/api/v1
curl -sS "$API/menu"
curl -sS "$API/categories"
curl -sS "$API/categories/$CATEGORY_ID"
curl -sS "$API/products?page=1&page_size=20"
curl -sS "$API/products?category_id=$CATEGORY_ID&is_available=true&page=1&page_size=10"
curl -sS "$API/products/$PRODUCT_ID"
```

В /menu корневой массив categories, у каждой категории children и products. Список /categories плоский с parent_id. В /products поля items, total, page, page_size и total_pages. Для 21 товара при page_size=20 ожидается total_pages=2. Если фильтр не нашёл товаров, total_pages=0. Фильтр по корню «Пицца» на свежих данных возвращает четыре товара. В карточке товара есть modifier_groups с массивами modifiers. Цены передаются строками в рупиях. Проверка page_size=101 должна вернуть 422.

## Этап 5 · Проверка корзины без Telegram Mini App

Сначала примените миграции к тестовой БД и выполните тесты. Для ручной проверки используйте только локальную тестовую базу с одним рестораном.

```bash
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -v --cov=app --cov-report=term-missing
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m scripts.seed_catalog
python -m scripts.cart_swagger
```

Скрипт работает в интерактивном терминале, принудительно выбирает resto_service_test_db и слушает только 127.0.0.1:8001. Ключи бота и JWT случайны для каждого запуска. Не пересылайте выведенные данные и JWT. Не открывайте сервер наружу.

1. В [Swagger UI](http://127.0.0.1:8001/docs) передайте напечатанный JSON в POST /api/v1/auth/telegram в течение 5 минут. В Authorize вставьте только access_token. Он действует 15 минут. После остановки процесса ключи теряются, тестовые записи сохраняются. Новый запуск создаёт новую тестовую личность.
2. GET /api/v1/cart должен вернуть items=[], subtotal="0", version=0. В GET /api/v1/menu найдите «Маргариту», её размер «25 см» и добавку «Сыр».
3. В POST /api/v1/cart/items замените значения в примере на UUID соответствующих объектов.

```json
{"product_id":"PRODUCT_UUID","quantity":2,"modifier_ids":["SIZE_UUID","CHEESE_UUID"]}
```

На исходных демоданных unit_total="540", subtotal="1080". При выключенном приёме заказов can_checkout=false и в issues есть RESTAURANT_NOT_ACCEPTING_ORDERS. Повторите POST с обратным порядком UUID. Ожидается одна строка из четырёх единиц.
4. Возьмите id позиции из items. PATCH /api/v1/cart/items/{item_id} с {"quantity":1} сохраняет добавки. Затем {"modifier_ids":["SIZE_UUID"]} оставляет только размер и снижает subtotal до "450". Пустой выбор для этой пиццы даёт 422.
5. DELETE /api/v1/cart/items/{item_id} удаляет строку. Повторите POST и вызовите DELETE /api/v1/cart. Корзина останется пустой с тем же id. После Logout GET /api/v1/cart возвращает 401. Остановите процесс через Ctrl+C.

На основной БД применяйте миграцию только после проверки тестовой базы. Тестовые ключи для основного приложения недействительны.

## Этап 6 · Оформление заказа

Работайте с выделенной тестовой базой без других запущенных тестов. Перед миграцией основной базы проверьте тестовую.

```bash
python -m ruff check app tests migrations scripts
python -m ruff format --check app tests migrations scripts
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -v --cov=app --cov-report=term-missing
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m scripts.seed_catalog
python -m scripts.cart_swagger
```

1. Используйте [Swagger UI](http://127.0.0.1:8001/docs) и шаги входа этапа 5. Добавьте две «Маргариты» с размером «25 см» и сыром одной операцией. Сохраните тело запроса для второго добавления. На исходных данных subtotal равен 1080 ₹.
2. Выполните POST /api/v1/orders/preview с {"fulfillment_type":"DELIVERY"}. При выключенном приёме ожидаются HTTP 200, can_checkout=false и RESTAURANT_NOT_ACCEPTING_ORDERS. Попытка POST /api/v1/orders с телом ниже и ключом demo-1 должна вернуть 409 и сохранить корзину.
3. Во втором терминале из корня проекта в активированном окружении выполните python -m scripts.checkout_settings. Скрипт принудительно использует test и сверяет current_database() с resto_service_test_db. Он сохраняет исходные значения в памяти и включает приём. Оставьте его на первом приглашении.
4. Повторите preview. Проверьте can_checkout=true. В POST /api/v1/orders задайте заголовок Idempotency-Key со значением demo-1. Перенесите cart_version и все три суммы из свежего preview. Пример для исходного демокаталога:

```json
{
  "fulfillment_type": "DELIVERY",
  "customer_phone": "+12025550123",
  "delivery_address": "Тестовый адрес",
  "delivery_latitude": 55.7558,
  "delivery_longitude": 37.6176,
  "cart_version": 1,
  "expected_subtotal": "1080",
  "expected_delivery_fee": "200",
  "expected_total": "1280"
}
```

5. Ожидается 201 с NEW и сроком отмены. Повторите тот же запрос с тем же ключом без повторного заполнения. Ожидается 200 с теми же id и order_number. Смена комментария при старом ключе даёт 409 IDEMPOTENCY_CONFLICT. GET /api/v1/orders/{order_id} принимает UUID. GET /api/v1/cart должен показать пустую корзину с увеличенной версией.
6. Добавьте те же товары снова, выполните preview и подготовьте новое тело с текущей версией. Нажмите Enter во втором терминале для увеличения тарифа на 1 ₹. Отправьте подготовленное тело с ключом demo-2. Ожидается 409 CART_PRICE_CHANGED с новым расчётом в error.details.preview. Корзина сохранена.
7. Для проверки DINE_IN запросите preview с этим типом. Удалите все поля доставки из тела, укажите необязательный table_number строкой, перенесите новые суммы с нулевым тарифом и используйте новый ключ demo-3.
8. Нажмите Enter во втором терминале для восстановления исходных настроек. Убедитесь через GET /api/v1/restaurant, что они восстановились. При аварийном завершении процесса восстановление не гарантировано. При постороннем изменении настроек скрипт откажется их перезаписывать. Тестовые заказы сохраняются.

Для отдельного обновления основной базы после приёмки используйте тот же порядок Alembic с явно заданным APP_ENV=production. Скрипт изменения настроек в основном окружении не требуется.

## Этап 7 · Статусы, история и отмена

Проверьте изменения до запуска ручного сервера. Для теста ожидания блокировки нужны независимые подключения к тестовой PostgreSQL.

```bash
python -m ruff check app tests migrations scripts
python -m ruff format --check app tests migrations scripts
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -v tests/unit/test_transitions.py tests/integration/test_lifecycle.py
APP_ENV=test python -m pytest -v --cov=app --cov-report=term-missing
```

### Ручная проверка

1. Запустите init_restaurant и seed_catalog с APP_ENV=test, затем python -m scripts.cart_swagger. Авторизуйтесь в [Swagger UI](http://127.0.0.1:8001/docs) через POST /api/v1/auth/telegram с напечатанным JSON. В Authorize вставьте access_token. Оставьте сервер запущенным, поскольку перезапуск меняет тестового пользователя.
2. Во втором терминале запустите python -m scripts.checkout_settings и оставьте на первом приглашении. По инструкции этапа 6 создайте DELIVERY и DINE_IN. Для каждого заново наполните корзину, вызовите preview и используйте отдельный Idempotency-Key. Сохраните оба UUID и cancellation_deadline_at.
3. Проверьте GET /api/v1/orders с page_size=1 и page=1, затем page=2. Для двух заказов ожидается total_pages=2, новые первыми. Проверьте status=NEW, fulfillment_type=DELIVERY и сочетание фильтров. С page_size=101 ожидается 422.
4. GET /api/v1/orders/{order_id} до истечения срока возвращает can_cancel=true для NEW. GET /api/v1/orders/{order_id}/history содержит начальную запись NEW с источником SYSTEM.
5. До срока отмените первый заказ через POST /api/v1/orders/{order_id}/cancel с телом {"reason":"Передумал"}. Ожидаются CANCELLED, cancelled_at, cancellation_reason и can_cancel=false. В истории добавляется запись CUSTOMER. Повторный POST возвращает 409 ORDER_CANCELLATION_NOT_ALLOWED. Проверьте status=CANCELLED в списке.
6. Второй заказ оставьте в NEW. Сравните карточку и список до и после cancellation_deadline_at. После срока can_cancel=false, статус остаётся NEW. POST отмены с {} возвращает 409 ORDER_CANCELLATION_EXPIRED. История не меняется. Завершите проверку в пределах 15 минут действия JWT. Если JWT и initData истекли, для нового тестового пользователя понадобится повторить сценарий с новыми заказами.
7. Завершите оба приглашения checkout_settings, чтобы восстановить настройки тестовой БД. Остановите cart_swagger через Ctrl+C. Для административных переходов запустите APP_ENV=test python -m pytest -v tests/integration/test_lifecycle.py -k "progress or reject". Эти проверки вызывают сервис с тестовым ADMIN и удаляют созданные тестовые записи.

После подтверждения результатов примените ревизию к основной БД по общей инструкции. На этапе 8 для этих операций добавлены административные HTTP-маршруты.

## Этапы 8–10 · Административный API

[Приёмка этапа 9](docs/STAGE_9_ACCEPTANCE.md) · [Авторизация и CLI](docs/ADMIN_AUTH_CHECK.md) · [Проверка каталога и заказов](docs/ADMIN_SWAGGER.md) · [Архитектура входа](docs/ADMIN_AUTH_PLAN.md).

Текущая вершина 0009. Она добавляет часовой пояс ресторана и индексы аналитики. Сначала проверить на отдельной тестовой БД. Ревизия 0007 разрешает ADMIN без Telegram и создаёт четыре таблицы. Ревизия 0008 отзывает сессии при потере прав. Перед обновлением остановить прежний код и сохранить резервную копию. Не запускать старую версию после появления пользователей без Telegram.

~~~bash
APP_ENV=test python -m scripts.admin_account list
~~~

Если ADMIN отсутствует, выбрать create-first. Для существующего активного ADMIN без логина выбрать attach по проверенному UUID. Доступ через Telegram Bearer к /admin исключён. Публичной регистрации нет. Для CLI перечислены все операции и ограничения в инструкции по ссылке выше.

## Структура

Модульный монолит. app/main.py собирает приложение, app/core отвечает за настройки, ошибки и логи, app/db управляет подключениями, app/api объединяет маршруты. migrations содержит окружение Alembic, tests разделены на unit и integration. См. [архитектуру](docs/ARCHITECTURE.md), [требования](docs/REQUIREMENTS.md) и [ход разработки](docs/PROGRESS.md).

## Обзор ресторана · 11.6.2

[Миграция 0009, запуск, проверки и ручная приёмка](docs/ANALYTICS_CHECK.md). Для работы календаря требуется системная база IANA. Новых npm- и Python-зависимостей нет.
