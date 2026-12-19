# Resto Service — проект backend

Этап 7. Реализованы инфраструктура, auth, users, restaurants, catalog, cart, оформление заказов и управление статусами. Административные переходы доступны на уровне сервиса. Бизнес-правила и переходы приведены в [требованиях](REQUIREMENTS.md).

## Границы приложения

Модульный монолит на Python 3.13 и FastAPI под Uvicorn. Единая PostgreSQL 16 позволяет атомарно оформить заказ без распределённых транзакций. SQLAlchemy 2.0 Async через asyncpg, схема только через Alembic. Локальная среда macOS, целевая Linux.

| Планируемый путь | Ответственность |
|---|---|
| app/main.py | Сборка приложения, CORS, жизненный цикл движка, технические маршруты |
| app/core/ | Pydantic Settings, безопасность, исключения, логирование |
| app/db/ | Общая ORM-база, движок, фабрика AsyncSession |
| app/api/ | Версионирование, зависимости FastAPI, текущий пользователь и контекст ресторана |
| app/modules/auth/ | Telegram initData и выпуск JWT через PyJWT |
| app/modules/users/ | Профиль, активность, роли, телефоны через phonenumbers |
| app/modules/restaurants/ | Карточка ресторана и настройки |
| app/modules/catalog/ | Дерево меню, состав товара, проверка выбора и расчёт цены единицы |
| app/modules/cart/ | Состав, объединение, актуальный расчёт и ограничения |
| app/modules/orders/ | Оформление, снимки, переходы, история и отмена |
| migrations/, alembic.ini | Версии схемы и конфигурация Alembic |
| scripts/ | Идемпотентные демоданные и назначение первого ADMIN по Telegram ID существующего пользователя с проверкой личности владельцем |
| tests/ | Pytest, pytest-asyncio, HTTPX, pytest-cov |
| docs/, README.md, .env.example | Проектные решения, инструкции запуска и безопасные примеры переменных |

Единственный список зависимостей — requirements.txt. Настройки Ruff, Pytest и покрытия — pyproject.toml.

Внутри модуля router принимает схемы Pydantic v2 и вызывает типизированный service. Repository выполняет запросы к ORM, без commit. Модели и перечисления локальны модулю. Файлы добавляются по необходимости. Административные маршруты используют те же сервисы. Зависимости направлены от orders к cart и restaurants, от cart к catalog, от auth к users. Общие правила выбора и цен используются и при оформлении.

## Реализация инфраструктуры

Uvicorn вызывает app.main:create_app в режиме factory. Lifespan создаёт AsyncEngine и async_sessionmaker, при остановке освобождает пул. Подключение ленивое. get_session закрывает сессию после запроса без автоматического commit. Для записи будущие сервисы явно открывают session.begin(). Проверка готовности ограничивает SELECT 1 пятью секундами.

Alembic использует тот же выбор URL и Base.metadata через run_sync. Ревизия 0001 создаёт users, restaurants и restaurant_settings. Модели зарегистрированы импортами в migrations/env.py. PK и UNIQUE создают индексы для поиска по UUID, Telegram ID и restaurant_id. Технические маршруты расположены вне версионного роутера.

## Вход и публичная карточка

POST /auth/telegram принимает initData. До разбора пользователя проверяются уникальность параметров, HMAC-SHA256 по [схеме Telegram](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app), подпись через compare_digest и возраст от нуля до TELEGRAM_INIT_DATA_MAX_AGE_SECONDS включительно. JWT подписан HS256, содержит sub (UUID), iat и exp. Роль и активность читаются из users. PATCH профиля использует транзакцию, начатую при загрузке пользователя, с явным commit после изменения телефона.

GET /restaurant загружает единственную карточку с settings одним запросом. При отсутствии настроек или количестве ресторанов, отличном от одного, возвращается 503. Скрипты первичной настройки сериализуют проверку и запись блокировкой соответствующей таблицы внутри транзакции.

## Каталог · ревизия 0002

Рекурсивный CTE идёт от активных корней только по активным потомкам. Список товаров и карточки используют то же условие видимости. Фильтр поддерева строится поверх видимых категорий. Схема ProductPage вычисляет total_pages из total и page_size без дополнительных запросов к БД. Полное непустое меню требует трёх запросов после определения ресторана. Категории и товары загружаются отдельно, привязки и активные группы с вариантами — одним запросом с LEFT JOIN для сохранения пустых групп. Сервис собирает дерево по UUID без ленивой загрузки ORM.

Составные внешние ключи удерживают ссылки в рамках ресторана. PostgreSQL проверяет предков триггером при вставке и переносе категории под блокировкой строки ресторана. Удаление родителя с зависимыми категориями, товарами или модификаторами запрещено. Каскад удаляет только привязки товара и группы.

Для расчёта цены единицы вызывающий сервис должен получить свежую карточку через catalog.service.product в своей транзакции и передать её в unit_price с выбранными UUID. Клиентские цены не используются. Публичные схемы переиспользуют Rubles. Изменение каталога по HTTP пока отсутствует.

Демоданные создаются в одной транзакции под блокировкой ресторана. UUIDv5 зависят от ресторана и ключа демозаписи. INSERT ON CONFLICT DO NOTHING сохраняет изменения существующих строк.

## Корзина · ревизия 0003

Владелец определяется через CurrentUser. Проверка пользователя открывает транзакцию AsyncSession. HTTP-обработчик записи фиксирует её один раз после формирования CartView. При ошибке закрытие сессии откатывает изменения. Модуль cart не делает commit в сервисе и репозитории. Для будущего оформления можно повторно использовать lock_restaurant, lock_cart, view и clear в одной транзакции с заказом. Очистка дочерних строк требует также увеличить версию корзины.

GET берёт разделяемые блокировки ресторана и существующей корзины. Запись соблюдает порядок из раздела транзакций. После ожидания блокировки корзина перечитывается. Для сохранения недоступных позиций читаются исходные товары и выбранные варианты, затем пакетно загружаются видимые карточки каталога. catalog.unit_price проверяет актуальную конфигурацию. Ошибка конкретной строки передаётся в issues. Изменения каталога не увеличивают версию корзины.

Внешние ключи включают restaurant_id. Для ссылки на modifiers добавлено UNIQUE (restaurant_id, id). Удаление корзины каскадно удаляет её позиции, удаление позиции — её выбранные варианты. Физическое удаление используемых товаров и модификаторов запрещено.

## Оформление · ревизия 0004

POST /orders/preview читает корзину под разделяемыми блокировками без записи. POST /orders берёт Restaurant FOR SHARE, затем Cart FOR UPDATE и после повторной проверки ключа User FOR NO KEY UPDATE для проверки активности, чтения актуального профиля и сохранения телефона. Будущие изменения настроек и каталога обязаны сначала брать Restaurant FOR UPDATE в той же транзакции. Прямые записи в обход этого протокола не защищены разделяемой блокировкой ресторана.

Номер выдаёт общая PostgreSQL IDENTITY на BIGINT. UNIQUE (restaurant_id, order_number) и UNIQUE (restaurant_id, user_id, idempotency_key) обеспечивают уникальность. Ключ — 1–128 видимых ASCII-символов без пробелов. SHA-256 вычисляется по нормализованному телу запроса. Для созданного заказа ответ 201, для повтора 200. Конфликты версии и цен возвращают 409 с details.cart и details.preview. Неуспешная попытка не записывает ключ.

Исторические значения читаются из orders, order_items и order_item_modifiers с пакетной загрузкой. Порядок строк и добавок сохраняется через position. Составные FK защищают принадлежность ресторану, каскадного удаления истории нет. Статус NEW записывается вместе с первой записью SYSTEM. Срок отмены рассчитывается от одного момента UTC. Внешний HTTP-обработчик выполняет единственный commit после формирования ответа.

## Жизненный цикл заказа · ревизия 0005

orders.transitions задаёт правила переходов и общую проверку срока отмены. can_cancel — вычисляемое поле Pydantic в карточке и краткой записи. При каждом чтении оно учитывает текущий момент UTC и сохранённый срок. Исторический состав загружается только для полной карточки.

orders.lifecycle.change_status получает заказ текущего ресторана через SELECT FOR UPDATE с populate_existing. Для клиентской операции запрос также ограничен владельцем. Затем сервис перечитывает инициатора под FOR SHARE, проверяет активность и при административном вызове роль ADMIN. Время определяется после получения блокировок. Проверка перехода, обновление заказа и добавление истории используют одну AsyncSession. Сервис делает flush, транзакцию фиксирует внешний обработчик. При ошибке изменения откатываются.

Список использует запрос количества и запрос страницы с агрегацией order_items только по выбранным заказам. Сортировка по created_at DESC, id DESC. Ревизия 0005 дополняет индекс владельца индексами для фильтров status и fulfillment_type. История использует существующий индекс (order_id, created_at), при одинаковом времени сортируется по id. UNIQUE (order_id, new_status) защищает от дублирования, поскольку возврат в пройденные состояния запрещён.

## Связи

```mermaid
erDiagram
    Restaurant ||--|| RestaurantSettings : configures
    Restaurant ||--o{ Category : contains
    Category o|--o{ Category : parents
    Category ||--o{ Product : lists
    Restaurant ||--o{ ModifierGroup : owns
    ModifierGroup ||--o{ Modifier : contains
    Product ||--o{ ProductModifierGroup : allows
    ModifierGroup ||--o{ ProductModifierGroup : assigned
    User ||--o{ Cart : owns
    Restaurant ||--o{ Cart : scopes
    Cart ||--o{ CartItem : holds
    Product ||--o{ CartItem : selected
    CartItem ||--o{ CartItemModifier : includes
    Modifier ||--o{ CartItemModifier : selected
    User ||--o{ Order : places
    Restaurant ||--o{ Order : receives
    Order ||--|{ OrderItem : contains
    Product ||--o{ OrderItem : origin
    OrderItem ||--o{ OrderItemModifier : includes
    Modifier ||--o{ OrderItemModifier : origin
    Order ||--|{ OrderStatusHistory : records
    User o|--o{ OrderStatusHistory : changes
```

## Данные и ограничения

Основные PK — UUID, у связок достаточно составного PK. Время — TIMESTAMPTZ в UTC, у изменяемых записей created_at и updated_at. Денежные поля — Decimal и PostgreSQL NUMERIC без заданного масштаба, в JSON строки целых рублей. На входе API проверять конечность и целочисленность Decimal до любых преобразований с потерей точности, при нарушении возвращать 422. Для каждого денежного столбца обязателен CHECK (amount = trunc(amount) AND amount >= 0 AND amount < 'Infinity'::numeric), где amount заменяется именем столбца. Не использовать NUMERIC(p, 0), поскольку округление до проверки скрывает дробную часть. Валюта фиксируется в заказе. Для обязательных полей NOT NULL, для ссылок FK. Исторические ссылки защищены от каскадного удаления.

| Модель | Поля и инварианты |
|---|---|
| User | Уникальный telegram_id BIGINT, username, first_name, last_name, phone, role, is_active |
| Restaurant | Название, описание, адрес, координаты, телефон, currency, is_active |
| RestaurantSettings | Уникальный restaurant_id, max_cart_items и max_cart_units (> 0), accepting_orders, delivery_enabled, dine_in_enabled, неотрицательные cancellation_timeout_seconds, delivery_fee и minimum_delivery_order_amount. Создаётся вместе с рестораном |
| Category | restaurant_id, nullable parent_id, название, описание, image_url, sort_order, is_active. Запрет ссылки на себя |
| Product | category_id, название, описание, image_url, weight, sort_order, price ≥ 0, is_active, is_available |
| ModifierGroup | restaurant_id, название, описание, sort_order, is_active, 0 ≤ min_selections ≤ max_selections |
| Modifier | modifier_group_id, название, price_delta, sort_order, is_active, is_available |
| ProductModifierGroup | PK (product_id, modifier_group_id), sort_order для конкретного товара |
| Cart | version BIGINT, UNIQUE (user_id, restaurant_id). При очистке сохраняется сама строка |
| CartItem | cart_id, product_id, quantity ≥ 1, unit_price_at_selection с учётом добавок для сравнения с текущей ценой. UNIQUE (cart_id, product_id, selection_key), где selection_key — SHA-256 отсортированных 16-байтных UUID выбранных вариантов |
| CartItemModifier | PK id, UNIQUE (cart_item_id, modifier_id) |
| Order | user_id, restaurant_id, order_number, status, fulfillment_type, customer_name, customer_phone, customer_comment, courier_comment, delivery_address, delivery_latitude, delivery_longitude, table_number, subtotal, delivery_fee, total, currency, cancellation_deadline_at, cancelled_at, cancellation_reason, rejection_reason, idempotency_key, request_hash |
| OrderItem | order_id, product_id, product_name, product_price до добавок, quantity ≥ 1, modifiers_total и unit_total на единицу, item_total за строку |
| OrderItemModifier | order_item_id, modifier_id, modifier_name, modifier_group_name, price_delta. Уникальная пара позиции и модификатора |
| OrderStatusHistory | order_id, previous_status (NULL только при создании), new_status, actor_user_id (NULL для SYSTEM), source, comment, created_at |

Контекст ресторана задаёт сервер по единственной записи MVP. При неоднозначности конфигурации операции блокируются. Все выборки ограничены этим контекстом. Для связей между ветвями дерева данных дублируем restaurant_id в зависимых таблицах и применяем составные FK на (restaurant_id, id) с соответствующими UNIQUE у родителей. Это защищает родительство категорий, привязки групп и состав корзины и заказа от смешивания ресторанов.

CHECK для допустимых статусов, ролей и типов, парности координат, диапазонов и полей по типу получения. Суммы строк, subtotal, delivery_fee и total неотрицательны, total = subtotal + delivery_fee. Сервис сверяет агрегаты по дочерним строкам. Номер из последовательности PostgreSQL с UNIQUE (restaurant_id, order_number) допускает пропуски и исключает гонку MAX + 1.

Индексы для списка заказов по (restaurant_id, user_id, created_at, id) и очереди по (restaurant_id, status, created_at, id), истории по (order_id, created_at), дерева и товаров по родителю и sort_order. Индексировать FK без подходящего индекса. Для коллекций использовать пакетную загрузку selectinload, для предков — рекурсивный CTE, чтобы исключить N+1.

## Транзакции и конкуренция

Одна AsyncSession на запрос. Внешний сценарий открывает транзакцию до первого запроса к БД, включая проверку прав. Вложенные операции используют ту же сессию. При исключении откат всей операции. Ответ об успехе после commit.

1. Вход обновляет Telegram-поля через upsert по telegram_id, сохраняя роль, телефон и активность. Токен выдаётся после успешной фиксации.
2. Запись настроек и каталога блокирует Restaurant FOR UPDATE. Перед перемещением категории проверяется цепочка предков. Сериализация изменений дерева исключает взаимный цикл при параллельных переносах.
3. Изменения корзины и оформление берут Restaurant FOR SHARE до чтения каталога и настроек, затем Cart FOR UPDATE. Создание корзины использует INSERT ON CONFLICT DO NOTHING с последующим чтением под блокировкой. Все операции соблюдают этот порядок. Наборы ID сравниваются после проверки повторов и сортировки. При объединении проверяется итоговое количество. Каждая правка состава и очистка увеличивает version. Базу сравнения цен сохраняем при выборе конфигурации, чтение её не меняет.
4. POST /orders требует Idempotency-Key. UNIQUE (restaurant_id, user_id, idempotency_key) на Order. Хеш канонического тела включает cart_version, ожидаемую сумму и поля оформления, без текущего содержимого корзины. Сначала ищем заказ владельца по ключу. Совпадение возвращает сохранённый заказ, несовпадение даёт 409 IDEMPOTENCY_CONFLICT. При промахе после ожидания блокировки корзины повторяем поиск до проверки пустоты при READ COMMITTED. Разные ключи также сериализуются на корзине.
5. После проверки повтора сравниваем cart_version с заблокированной корзиной. При расхождении возвращаем 409 CART_CHANGED с актуальной корзиной. В той же транзакции повторно проверяем условия оформления, рассчитываем суммы и срок отмены, обновляем телефон профиля, записываем Order, снимки строк и добавок, историю NULL → NEW и удаляем строки корзины. При конфликте цены возвращаем 409 CART_PRICE_CHANGED с новым расчётом. Ошибка сохраняет корзину и не расходует ключ.
6. Отмена и административный переход блокируют одну строку Order FOR UPDATE. После ожидания заново проверяем статус, права и фактическое время сервера. Изменение заказа и вставка истории атомарны. История только дополняется.

## HTTP API

Технические GET /health проверяет процесс, GET /ready проверяет также БД и возвращает 503 при неготовности. Остальные пути имеют префикс /api/v1. Контракт публикуется в OpenAPI. В фигурных скобках указан UUID.

| Область | Методы и пути |
|---|---|
| Вход | POST /auth/telegram |
| Профиль | GET, PATCH /users/me |
| Витрина | GET /restaurant, /menu, /categories, /categories/{category_id}, /products, /products/{product_id} |
| Корзина | GET, DELETE /cart · POST /cart/items · PATCH, DELETE /cart/items/{item_id} |
| Заказы | POST /orders/preview, POST /orders, GET /orders/{order_id} |
| История и отмена | GET /orders, GET /orders/{order_id}/history, POST /orders/{order_id}/cancel |
| Управление | GET, PATCH /admin/restaurant и /admin/settings |
| Очередь | GET /admin/orders, /admin/orders/{order_id} · PATCH /admin/orders/{order_id}/status |
| Каталог | Для каждого ресурса categories, products, modifier-groups под /admin — GET и POST коллекции, PATCH и DELETE по /{id} |
| Добавки | POST /admin/modifier-groups/{group_id}/modifiers · PATCH, DELETE /admin/modifiers/{modifier_id} |
| Состав товара | PUT /admin/products/{product_id}/modifier-groups заменяет список привязок целиком |

Защищённые маршруты проверяют Bearer JWT, срок, разрешённый алгоритм и активность пользователя в БД. Для /admin дополнительно требуется ADMIN. У чужих ресурсов ответ 404. Ошибки имеют объект error с code, message и details (по умолчанию null). 401 для неверной авторизации, 403 для запрета, 409 для конфликта состояния, 422 для ошибок полей. Не передавать клиенту исключения БД. Исключить из логов тела запросов, initData, токены, телефоны, адреса, секреты и параметры SQL. CORS по списку разрешённых источников.
