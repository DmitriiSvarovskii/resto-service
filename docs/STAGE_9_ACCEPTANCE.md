# Этап 9 · Остаток ручной приёмки

Владелец подтвердил 200/200 тестов на коде этапа 9. Эта памятка не является отчётом об их повторном запуске. Установка на Debian 13 перенесена на этап 14. Работать только с выделенной resto_service_test_db, отдельной ролью и синтетическими данными. Не откатывать рабочую схему ради проверки.

1. В клиенте PostgreSQL подключиться **к тестовой БД**. Выполнить SELECT current_database(), current_user; и SELECT datname, has_database_privilege(current_user, datname, 'CONNECT') FROM pg_database WHERE datname IN ('resto_service_db','resto_service_test_db');. Подставить фактическое имя основной БД. Для неё ожидается false, для тестовой true. Если кластеры разные или строки нет, права подтверждает оператор отдельно. При сомнениях остановиться.
2. Если сохранилась отдельная копия исходников и БД этапа 9, проверить на ней current и check для 0006. На текущей ветке сначала зафиксировать исходный current, после [обновления до 0008](ADMIN_AUTH_CHECK.md) проверить текущую схему. Результат 0008 не доказывает проверку старой 0006. На отдельной одноразовой копии 0005 с превышением лимитов проверить отказ upgrade 0006 без исправления данных.

~~~bash
python -m ruff check app tests scripts migrations
python -m ruff format --check app tests scripts migrations
APP_ENV=test python -m alembic current
# Далее только на схеме, соответствующей текущему коду
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -q tests/integration/test_admin.py tests/integration/test_audit.py
APP_ENV=test python -m pytest -q tests/integration/test_audit.py tests/integration/test_admin.py
~~~

3. После тестов запустить локальный [сервер проверки](ADMIN_AUTH_CHECK.md). В другом терминале отправить тело выше 128 КиБ двумя способами. Обе отправки должны дать 413 REQUEST_TOO_LARGE.

~~~bash
python -c 'print("x"*131073)' | curl -i --data-binary @- http://127.0.0.1:8001/api/v1/auth/telegram
python -c 'print("x"*131073)' | curl -i -H 'Transfer-Encoding: chunked' --data-binary @- http://127.0.0.1:8001/api/v1/auth/telegram
~~~

4. В [Swagger](ADMIN_SWAGGER.md) сверить 409 с cart/preview при изменении суммы и 422 при комментарии с JSON-последовательностью `\u0000`. Корзина сохраняется. Проверить stderr и конечные журналы Uvicorn на отсутствие синтетических маркеров из тела, cookie и заголовков. Не сохранять и не публиковать секреты.
5. В SQL-клиенте тестовой БД выполнить BEGIN; SELECT id FROM restaurants FOR UPDATE; и, не закрывая транзакцию, запросить клиентский GET /api/v1/cart с валидным Telegram JWT. Через заданный DB_LOCK_TIMEOUT_MS ожидается 503 DATABASE_BUSY. Сразу выполнить ROLLBACK; даже при сбое проверки. Повтор GET должен дать 200. Поздний rollback оформления и повтор ключа отдельно покрывает test_late_timeout_rolls_back_checkout.

Зафиксировать результаты и версию проверенного кода. Оставшиеся риски — в [аудите](BACKEND_AUDIT.md#статус-исправлений).
