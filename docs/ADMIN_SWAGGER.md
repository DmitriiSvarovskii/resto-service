# Бизнес-сценарии этапа 8 с авторизацией этапа 10 · Ручная проверка административного API в Swagger

**Только для выделенной базы resto_service_test_db.** Сценарий создаёт собственные тестовые записи. Основная БД, реальные пользователи и Telegram-бот не нужны. Расчёты ниже ожидаемые. Фактические результаты проверяет владелец.

[Два профиля](#login) · [Каталог](#catalog) · [Настройки](#settings) · [Доставка](#delivery) · [В ресторане](#dine) · [Отклонение](#reject) · [Стоп-лист и цены](#stop) · [Завершение](#end)

## 1. Подготовить тестовую БД

Выполняй команды из корня проекта в активированном окружении. Не запускай параллельно тесты, обычный Uvicorn или checkout_settings. Для этой проверки не нужны first_admin, seed_catalog и изменение .env.

```bash
APP_ENV=test python -m alembic current
```

Ожидается `0008 (head)`. Если тестовая БД отстаёт, примени только существующие миграции командой `APP_ENV=test python -m alembic upgrade head` и повтори проверку. Перед 0006 проверь ограничения из README.

```bash
APP_ENV=test python -m alembic check
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m scripts.admin_account list
```

Настроить отдельного администратора и запустить cart_swagger по [инструкции этапа 10](ADMIN_AUTH_CHECK.md#2-cli). В тестовой БД должен быть один ресторан.

<a id="login"></a>
## 2. Войти под двумя отдельными пользователями

Использовать два независимых профиля браузера, например обычное и приватное окно, на http://127.0.0.1:8001/docs. Пути ниже относительно /api/v1.

1. **К** · POST /auth/telegram с синтетическим JSON Local, действительным 5 минут после запуска. Вставить access_token в Authorize → HTTPBearer без префикса Bearer. GET /users/me → CUSTOMER. GET /admin/settings → 401. В режиме --admin клиентский JWT действует 30 минут. При необходимости начать новый тестовый сценарий, не пересылая секреты.
2. **А** · Не использовать HTTPBearer. Выполнить GET /admin/auth/csrf и POST /admin/auth/login по [инструкции Swagger](ADMIN_AUTH_CHECK.md#4-сценарий-в-swagger). В каждом изменяющем запросе передавать актуальный X-CSRF-Token. GET /admin/auth/me → ADMIN. GET /admin/settings → 200. При истечении access выполнить POST /admin/auth/refresh и обновить маркер.
3. Telegram-профиль LocalAdmin сам по себе не имеет доступа к административному API.

## 3. Сохранить исходные настройки

**А** · `GET /admin/restaurant` и `GET /admin/settings`. Сохрани локально **только объект настроек** из второго ответа для шага 16. Убедись, что ресторан активен. Если `is_active=false`, оформить заказ не получится. Управление глобальной активностью в этот API не входит.

Далее в примерах запросов замени обозначения в кавычках на полученные UUID. Swagger не подставляет их автоматически. В параметрах пути UUID вводятся без кавычек. Фрагменты ответов показывают поля для сверки, остальные поля допустимы.

| Обозначение | Откуда взять |
|---|---|
| ROOT_ID, CATEGORY_ID | id родительской и дочерней категорий |
| PRODUCT_ID, GROUP_ID | id товара и группы |
| FREE_ID, CHEESE_ID | id бесплатного и платного соусов |
| DELIVERY_ID, DINE_ID, REJECT_ID | id трёх заказов, не order_number |

<a id="catalog"></a>
## 4. Создать дерево категорий

**А** · `POST /admin/categories`. Ожидается **201**. Сохрани `id` как ROOT_ID.

```json
{"name":"Проверка этапа 8","sort_order":80,"is_active":true}
```

Второй `POST /admin/categories`. Сохрани новый `id` как CATEGORY_ID.

```json
{"name":"Обеды","parent_id":"ROOT_ID","description":"Тестовая подкатегория","sort_order":1,"is_active":true}
```

Ожидается **201**, `parent_id` равен ROOT_ID. В `GET /admin/categories` укажи `parent_id=ROOT_ID`, `is_active=true`. Ответ — массив с созданной подкатегорией. Для проверки защиты от цикла вызови `PATCH /admin/categories/{category_id}` с **ROOT_ID** в пути.

```json
{"parent_id":"CATEGORY_ID"}
```

Ожидается **409 CATEGORY_CYCLE**. В `GET /admin/categories/{category_id}` для ROOT_ID по-прежнему `parent_id=null`.

## 5. Создать товар

**А** · `POST /admin/products`.

```json
{
  "category_id":"CATEGORY_ID",
  "name":"Обед QA8",
  "description":"Основное блюдо с соусом",
  "price":"600",
  "weight":350,
  "sort_order":1,
  "is_active":true,
  "is_available":true
}
```

Ожидается **201**, сохрани PRODUCT_ID. В `GET /admin/products` передай `category_id=ROOT_ID`, `search=qa8`, `page=1`, `page_size=10`. Ожидается **200**, товар из дочерней категории и цена строкой.

```json
{"items":[{"id":"PRODUCT_ID","name":"Обед QA8","price":"600","is_available":true}],"total":1,"page":1,"page_size":10,"total_pages":1}
```

Проверь `PATCH /admin/products/{product_id}` с телом `{"price":"600.50"}`. Ожидается **422 VALIDATION_ERROR**. После отказа `GET /admin/products/{product_id}` возвращает прежнюю цену `"600"`.

## 6. Создать группу и два модификатора

**А** · `POST /admin/modifier-groups`. Сохрани GROUP_ID.

```json
{"name":"Соус QA8","description":"Выберите один соус","min_selections":1,"max_selections":1,"sort_order":1,"is_active":true}
```

Ожидается **201**, минимум и максимум равны 1. Дважды вызови `POST /admin/modifiers`. Для первого ответа **201** сохрани FREE_ID, для второго — CHEESE_ID.

```json
{"modifier_group_id":"GROUP_ID","name":"Томатный","price_delta":"0","sort_order":1,"is_active":true,"is_available":true}
```

```json
{"modifier_group_id":"GROUP_ID","name":"Сырный","price_delta":"50","sort_order":2,"is_active":true,"is_available":true}
```

В `GET /admin/modifiers` передай `modifier_group_id=GROUP_ID`. Ожидается массив из двух вариантов с доплатами `"0"` и `"50"`. Попытка изменить `modifier_group_id` через PATCH существующего варианта должна вернуть **422**.

## 7. Назначить группу и проверить клиентское меню

**А** · `PUT /admin/products/{product_id}/modifier-groups`, в пути PRODUCT_ID.

```json
{"modifier_group_ids":["GROUP_ID"]}
```

Ожидается **200**, массив групп. Сверь с GET по тому же пути.

```json
[{"id":"GROUP_ID","name":"Соус QA8","min_selections":1,"max_selections":1,"is_active":true}]
```

Повтори PUT с `{"modifier_group_ids":["GROUP_ID","GROUP_ID"]}`. Ожидается **422**. GET должен показать прежнее назначение. PUT заменяет список целиком.

**К** · `GET /menu` → categories → «Проверка этапа 8» → children → «Обеды» → products. В `GET /products/{product_id}` проверь фрагмент:

```json
{"name":"Обед QA8","price":"600","modifier_groups":[{"name":"Соус QA8","min_selections":1,"max_selections":1,"modifiers":[{"name":"Томатный","price_delta":"0"},{"name":"Сырный","price_delta":"50"}]}]}
```

**А** · `PATCH /admin/categories/{category_id}` для ROOT_ID с `{"is_active":false}`. **К** · Карточка товара должна вернуть **404 PRODUCT_NOT_FOUND**. **А** · Товар остаётся в административном поиске по ROOT_ID, собственный флаг активности подкатегории остаётся true. Верни родителю `{"is_active":true}` и убедись, что клиентская карточка снова возвращает 200.

<a id="settings"></a>
## 8. Установить воспроизводимые условия

**А** · `PATCH /admin/settings`. Исходные значения из шага 3 понадобятся в конце.

```json
{
  "accepting_orders":true,
  "delivery_enabled":true,
  "dine_in_enabled":true,
  "delivery_fee":"200",
  "minimum_delivery_order_amount":"1000",
  "cancellation_timeout_seconds":300,
  "max_cart_items":50,
  "max_cart_units":100
}
```

Ожидается **200** с теми же восемью значениями. **К** · `GET /restaurant` возвращает их внутри `settings`. В `PATCH /admin/settings` передаются сами поля, без обёртки settings. Сервер перезапускать не нужно.

<a id="delivery"></a>
## 9. К · Оформить доставку

Все операции с корзиной и оформлением выполняй в окне **К**. В `GET /cart` проверь, что корзина пуста. Не очищай чужие или ранее созданные данные. Если профиль не новый, сверяй состав и фактическую версию после каждой операции.

**9.1.** В `POST /cart/items` сначала передай `{"product_id":"PRODUCT_ID","quantity":2,"modifier_ids":[]}`. Ожидается **422 INVALID_MODIFIERS**. Теперь добавь две порции с платным соусом:

```json
{"product_id":"PRODUCT_ID","quantity":2,"modifier_ids":["CHEESE_ID"]}
```

Ожидается **200**. Два товара по 600 ₽ с доплатой 50 ₽ за каждый дают 1300 ₽.

```json
{"version":1,"total_items":1,"total_units":2,"subtotal":"1300","can_checkout":true,"items":[{"product_price":"600","modifiers_total":"50","unit_total":"650","item_total":"1300"}]}
```

**9.2.** `POST /orders/preview`.

```json
{"fulfillment_type":"DELIVERY"}
```

Ожидается **200**:

```json
{
  "cart_version":1,
  "fulfillment_type":"DELIVERY",
  "currency":"RUB",
  "subtotal":"1300",
  "delivery_fee":"200",
  "total":"1500",
  "minimum_delivery_order_amount":"1000",
  "can_checkout":true,
  "issues":[]
}
```

**9.3.** `POST /orders`. В **Parameters** укажи заголовок `Idempotency-Key` со значением `qa8-delivery-01`. Он не входит в JSON. Во всех трёх заказах используй реальные `cart_version`, `subtotal`, `delivery_fee`, `total` из последнего preview. Версии 1, 3 и 5 получаются при точном выполнении сценария с новой корзиной. Если суммы отличаются, сначала выясни причину.

```json
{
  "fulfillment_type":"DELIVERY",
  "customer_phone":"+12025550123",
  "customer_comment":"Без лука",
  "courier_comment":"Позвонить перед доставкой",
  "delivery_address":"Тестовый адрес, дом 8",
  "delivery_latitude":55.7558,
  "delivery_longitude":37.6176,
  "cart_version":1,
  "expected_subtotal":"1300",
  "expected_delivery_fee":"200",
  "expected_total":"1500"
}
```

Ожидается **201**. Сохрани DELIVERY_ID, фактический order_number и cancellation_deadline_at. Пример фрагмента с условным номером:

```json
{
  "id":"DELIVERY_ID",
  "order_number":101,
  "status":"NEW",
  "fulfillment_type":"DELIVERY",
  "customer_name":"Local",
  "subtotal":"1300",
  "delivery_fee":"200",
  "total":"1500",
  "items":[{
    "product_name":"Обед QA8",
    "quantity":2,
    "product_price":"600",
    "modifiers_total":"50",
    "unit_total":"650",
    "item_total":"1300",
    "modifiers":[{"modifier_name":"Сырный","modifier_group_name":"Соус QA8","price_delta":"50"}]
  }]
}
```

`GET /cart` теперь возвращает `items=[]`. Повтор идентичного POST с тем же ключом возвращает **200** с прежним UUID. Для нового заказа нужен другой ключ.

## 10. А · Найти и обработать доставку

В `GET /admin/orders` укажи `order_number` из шага 9, `status=NEW`, `fulfillment_type=DELIVERY`, `page=1`, `page_size=10`. Ожидается `total=1`, в строке `total_items=1`, `total_units=2`. Другие заказы тестовой БД могут присутствовать в списке без фильтров. Для проверки дат возьми фактический `created_at` и поставь обе границы `date_from` и `date_to` равными ему. Границы включительные. Переставленный диапазон или дата без часового пояса должны вернуть 422.

В `GET /admin/orders/{order_id}` подставь DELIVERY_ID. Ожидаются `status=NEW` и `allowed_transitions=["CONFIRMED","REJECTED"]`. Попробуй `PATCH /admin/orders/{order_id}/status` с `{"status":"CANCELLED"}`. Ожидается **409 INVALID_ORDER_STATUS_TRANSITION**. История содержит только NEW.

Затем выполняй отдельный PATCH того же маршрута для каждой строки сверху вниз. После каждого запроса ожидается **200**, поле `status` совпадает с отправленным.

| JSON запроса | Ожидаемое allowed_transitions |
|---|---|
| `{"status":"CONFIRMED"}` | `["PREPARING","REJECTED"]` |
| `{"status":"PREPARING"}` | `["READY"]` |
| `{"status":"READY"}` | `["OUT_FOR_DELIVERY"]` |
| `{"status":"OUT_FOR_DELIVERY"}` | `["COMPLETED"]` |
| `{"status":"COMPLETED"}` | `[]` |

**К** · Сверяй `GET /orders/{order_id}` после каждого перехода. После PREPARING ожидается `can_cancel=false`. В `GET /orders/{order_id}/history` должно быть шесть записей от NEW до COMPLETED. Первая имеет source=SYSTEM, следующие пять — ADMIN. В клиентской истории нет actor_user_id. **А** · В `GET /admin/orders/{order_id}/history` у административных переходов actor_user_id соответствует UUID LocalAdmin. Повтор последнего PATCH даёт 409, число записей не меняется.

<a id="dine"></a>
## 11. К · Оформить заказ в ресторане

Добавь одну порцию с бесплатным соусом. `POST /cart/items`:

```json
{"product_id":"PRODUCT_ID","quantity":1,"modifier_ids":["FREE_ID"]}
```

`POST /orders/preview`:

```json
{"fulfillment_type":"DINE_IN"}
```

Ожидается **200**. Минимум доставки в ответе остаётся 1000 ₽, но к заказу в зале не применяется.

```json
{"cart_version":3,"fulfillment_type":"DINE_IN","currency":"RUB","subtotal":"600","delivery_fee":"0","total":"600","minimum_delivery_order_amount":"1000","can_checkout":true,"issues":[]}
```

`POST /orders` с заголовком `Idempotency-Key: qa8-dine-01`. В Swagger замени тело целиком. Не передавай поля доставки даже со значением null.

```json
{
  "fulfillment_type":"DINE_IN",
  "customer_phone":"+12025550123",
  "customer_comment":"Подать вместе с напитками",
  "table_number":"7",
  "cart_version":3,
  "expected_subtotal":"600",
  "expected_delivery_fee":"0",
  "expected_total":"600"
}
```

Ожидается **201**, `status=NEW`, `table_number="7"`, `delivery_fee="0"`, `total="600"`. Сохрани DINE_ID.

## 12. А · Обработать заказ в зале

`PATCH /admin/orders/{order_id}/status` с DINE_ID. Для каждого шага отдельный запрос.

| JSON запроса | HTTP | Статус после запроса | Ожидаемое allowed_transitions |
|---|---:|---|---|
| `{"status":"CONFIRMED"}` | 200 | CONFIRMED | `["PREPARING","REJECTED"]` |
| `{"status":"PREPARING"}` | 200 | PREPARING | `["READY"]` |
| `{"status":"READY"}` | 200 | READY | `["COMPLETED"]` |
| `{"status":"OUT_FOR_DELIVERY"}` | 409 | READY | При повторном GET `["COMPLETED"]` |
| `{"status":"COMPLETED"}` | 200 | COMPLETED | `[]` |

**К** · `GET /orders/{order_id}/history` содержит пять записей. Запрещённый переход отсутствует. Проверь `GET /orders` с фильтрами `status=COMPLETED` и `fulfillment_type=DINE_IN`.

<a id="reject"></a>
## 13. Создать и отклонить третий заказ

**К** · Снова выполни `POST /cart/items` и `POST /orders/preview` по очереди:

```json
{"product_id":"PRODUCT_ID","quantity":1,"modifier_ids":["CHEESE_ID"]}
```

```json
{"fulfillment_type":"DINE_IN"}
```

Ожидается итог 650 ₽. `POST /orders` с ключом `qa8-reject-01`:

```json
{
  "fulfillment_type":"DINE_IN",
  "customer_phone":"+12025550123",
  "table_number":"8",
  "cart_version":5,
  "expected_subtotal":"650",
  "expected_delivery_fee":"0",
  "expected_total":"650"
}
```

Сохрани REJECT_ID из ответа **201**.

**А** · `PATCH /admin/settings` с `{"accepting_orders":false}`. В ответе **200** остальные настройки сохранены. Уже созданный заказ можно обрабатывать. В `PATCH /admin/orders/{order_id}/status` с REJECT_ID сначала отправь `{"status":"REJECTED"}`. Ожидается **422 REJECTION_REASON_REQUIRED**, статус остаётся NEW. Затем отправь:

```json
{"status":"REJECTED","reason":"Закончились ингредиенты"}
```

Ожидается **200**:

```json
{"status":"REJECTED","rejection_reason":"Закончились ингредиенты","can_cancel":false,"allowed_transitions":[]}
```

**К** · В `GET /orders/{order_id}` проверь причину и сумму `"650"`. В истории ровно две записи. Фрагмент второй записи:

```json
{"previous_status":"NEW","new_status":"REJECTED","source":"ADMIN","comment":"Закончились ингредиенты"}
```

**А** · Верни `{"accepting_orders":true}` через `PATCH /admin/settings` до проверки стоп-листа.

<a id="stop"></a>
## 14. Проверить стоп-лист товара и отдельного модификатора

**К** · В пустую корзину через `POST /cart/items` добавь две порции с платным соусом. Больше не меняй количество и состав до шага 16.

```json
{"product_id":"PRODUCT_ID","quantity":2,"modifier_ids":["CHEESE_ID"]}
```

Ожидается **200**, `subtotal="1300"`. Вызови `POST /orders/preview` с `{"fulfillment_type":"DELIVERY"}`. Сохрани этот старый расчёт для шага 15.

**А** · `PATCH /admin/products/{product_id}` с PRODUCT_ID:

```json
{"is_available":false}
```

Ожидается **200**, `is_active=true`, `is_available=false`. **К** · `GET /products/{product_id}` по-прежнему возвращает **200**. Повтор добавления того же товара возвращает **409 PRODUCT_NOT_AVAILABLE**. В `GET /cart` проверь фрагмент:

```json
{
  "total_items":1,
  "total_units":2,
  "subtotal":"0",
  "can_checkout":false,
  "issues":["CART_INVALID_ITEMS"],
  "items":[{"quantity":2,"item_total":"1300","is_available":false,"issues":["PRODUCT_NOT_AVAILABLE"]}]
}
```

**А** · Верни товару `{"is_available":true}`. Затем через `PATCH /admin/modifiers/{modifier_id}` для CHEESE_ID передай `{"is_available":false}`.

**К** · Соус виден в карточке, но недоступен. Повторный POST добавления с этим соусом возвращает **422 INVALID_MODIFIERS**. Существующая строка остаётся, в её `issues` есть `MODIFIER_NOT_AVAILABLE`, в корзине `subtotal="0"`. Вызови `POST /orders/preview` для DELIVERY. Ожидается `can_checkout=false`, а среди причин — `CART_INVALID_ITEMS`.

**А** · Верни соусу `{"is_available":true}`. **К** · Стоимость восстанавливается до 1300 ₽ без повторного добавления.

<a id="prices"></a>
## 15. Сравнить новую стоимость с историческими снимками

**А** · Выполни четыре изменения. Каждый PATCH возвращает **200** с обновлённым объектом.

| Маршрут и UUID | JSON |
|---|---|
| PATCH /admin/products/{product_id} · PRODUCT_ID | `{"name":"Обед QA8 новая цена","price":"800"}` |
| PATCH /admin/modifiers/{modifier_id} · CHEESE_ID | `{"name":"Сырный плюс","price_delta":"100"}` |
| PATCH /admin/modifier-groups/{group_id} · GROUP_ID | `{"name":"Новый соус QA8"}` |
| PATCH /admin/settings | `{"delivery_fee":"250","cancellation_timeout_seconds":600}` |

**К** · `GET /cart` должен вернуть пересчитанную строку:

```json
{"subtotal":"1800","items":[{"product_price":"800","modifiers_total":"100","previous_unit_total":"650","unit_total":"900","quantity":2,"item_total":"1800"}]}
```

Проверь защиту от оформления по старой цене. В `POST /orders` укажи **новый** ключ `qa8-price-conflict` и фактическую версию из шага 14. Не используй ключ успешного заказа, иначе сработает идемпотентность.

```json
{
  "fulfillment_type":"DELIVERY",
  "customer_phone":"+12025550123",
  "delivery_address":"Тестовый адрес, дом 8",
  "delivery_latitude":55.7558,
  "delivery_longitude":37.6176,
  "cart_version":7,
  "expected_subtotal":"1300",
  "expected_delivery_fee":"200",
  "expected_total":"1500"
}
```

Ожидается **409**, корзина остаётся заполненной. Если получен CART_CHANGED, проверь версию. При правильной версии фрагмент ошибки выглядит так:

```json
{"error":{"code":"CART_PRICE_CHANGED","details":{"preview":{"subtotal":"1800","delivery_fee":"250","total":"2050"}}}}
```

Открой каждый сохранённый UUID через `GET /orders/{order_id}` в К и `GET /admin/orders/{order_id}` в А. Сравни обе карточки с ответами при создании.

| Заказ | Статус | Цена товара | Соус | Количество | subtotal | delivery_fee | total |
|---|---|---:|---:|---:|---:|---:|---:|
| DELIVERY_ID | COMPLETED | 600 | 50 | 2 | 1300 | 200 | 1500 |
| DINE_ID | COMPLETED | 600 | 0 | 1 | 600 | 0 | 600 |
| REJECT_ID | REJECTED | 600 | 50 | 1 | 650 | 0 | 650 |

В первом заказе проверь прежние `product_name="Обед QA8"`, `modifier_name="Сырный"`, `modifier_group_name="Соус QA8"` и первоначальный `cancellation_deadline_at`. Срок остаётся на 300 секунд позже created_at. В списках обеих ролей суммы также должны совпадать с таблицей.

<a id="end"></a>
## 16. Восстановить тестовое окружение

1. **А** · `PATCH /admin/settings` с **исходным JSON из шага 3**. Не подставляй значения по умолчанию, если начальные настройки отличались. Сверь `GET /admin/settings` и `GET /restaurant`. Если хочешь прервать проверку, сначала выполни этот пункт.
2. **К** · `DELETE /cart` для синтетического клиента. Ожидаются 200, пустой items и subtotal="0".
3. **А** · Чтобы проверить снятие назначений, вызови PUT групп для созданного товара с `{"modifier_group_ids":[]}`. Ожидается 200 и `[]`. Затем деактивируй созданные группу, товар и корневую категорию через соответствующие PATCH с `{"is_active":false}`. В клиентском меню ветка скрыта, старые заказы читаются.
4. В А выполнить POST /admin/auth/logout с текущим CSRF, в К выйти через Authorize. Остановить cart_swagger через Ctrl+C. Сохранённые в БД аккаунты, каталог и заказы остаются.

### Что зафиксировать по итогам

- [ ] Без парольной сессии даже Telegram ADMIN получает 401, с парольной сессией ADMIN получает 200.
- [ ] Создание каталога, назначение групп и правила видимости проверены в обоих окнах.
- [ ] DELIVERY и DINE_IN прошли допустимые переходы, недопустимые вернули 409 без новой истории.
- [ ] Отклонение без причины вернуло 422, с причиной — 200. Причина видна клиенту.
- [ ] Стоп-лист, пересчёт, конфликт цены и исторические снимки проверены.
- [ ] Настройки восстановлены, процесс штатно остановлен.

При расхождении запиши роль, метод, путь, HTTP-статус, error.code и отличие от ожидаемого результата. Перед передачей отчёта убери токены, initData, телефон, адрес и координаты. Не копируй сгенерированный Swagger curl с заголовком Authorization.
