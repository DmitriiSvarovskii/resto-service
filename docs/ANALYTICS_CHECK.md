# 11.6.2 · Проверка обзора ресторана

Все действия выполняет владелец. Используйте изолированный тестовый кластер, TEST_DATABASE_URL для resto_service_test_db и роль без доступа к основной БД. Сверьте хост, порт и имя базы, не публикуйте DSN. Остановите старый тестовый сервер. Перед миграцией сохраните резервную копию. При несовпадении БД остановитесь.

## 1. Зоны и миграция

Из корня в активном окружении проекта. Первую команду выполните также с Python приложения на Debian 13.

~~~bash
python -c 'from zoneinfo import ZoneInfo, available_timezones, TZPATH; print(TZPATH, len(available_timezones())); print([ZoneInfo(k).key for k in ("Europe/Moscow","Asia/Tomsk","Asia/Kolkata","Europe/Berlin","Asia/Kathmandu")])'
APP_ENV=test python -m alembic heads
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic check
~~~

Ожидается одна вершина 0009, после upgrade текущая ревизия 0009 и отсутствие расхождений. Для существующего ресторана до редактирования проверьте Europe/Moscow через GET /api/v1/admin/restaurant. На macOS обнаружен файл /usr/share/zoneinfo/Europe/Moscow. В [Debian 13 доступен tzdata](https://packages.debian.org/trixie/tzdata). Наличие базы на целевой машине и загрузку через Python нужно подтвердить. При отсутствии данных не продолжайте запуск до восстановления системной базы. После обновления tzdata перезапустите процессы.

Только на расходной копии тестовой базы с текущей ревизией 0009, до выбора другой зоны, можно проверить откат. Он уничтожает выбранную зону. Обычные интеграционные тесты используют временные таблицы для проверки DDL.

~~~bash
APP_ENV=test python -m alembic downgrade 0008
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic upgrade 0009
APP_ENV=test python -m alembic check
~~~

## 2. Автоматические проверки

~~~bash
python -m ruff check .
python -m ruff format --check .
APP_ENV=test python -m pytest -q tests/unit/test_analytics.py tests/integration/test_analytics.py
APP_ENV=test python -m pytest -q tests/unit
APP_ENV=test python -m pytest -q tests/integration
APP_ENV=test python -m pytest --cov=app --cov-report=term-missing
cd frontend/admin
npm run typecheck
npm run lint
npm test
npm run build
cd ../..
~~~

Сохраните результаты и размеры бандлов. Vitest проверяет расчёты, статическую разметку и поведение кеша. Реальные таймеры вкладки, клавиатура и адаптивность требуют браузера.

## 3. Локальный запуск

Из корня. Если база пустая, подготовьте её первыми двумя командами. При наличии своих данных пропустите заполнение.

~~~bash
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m scripts.seed_catalog
APP_ENV=test python -m scripts.admin_account list
~~~

Только если нет ADMIN, выполните APP_ENV=test python -m scripts.admin_account create-first. Для существующего администратора без пароля используйте attach по [инструкции](ADMIN_AUTH_CHECK.md). Запустите тестовый API и во втором терминале из корня Vite.

~~~bash
APP_ENV=test python -m scripts.cart_swagger --admin
~~~

~~~bash
cd frontend/admin
ADMIN_API_TARGET=http://127.0.0.1:8001 npm run dev
~~~

[Панель](http://localhost:5173) использует пароль ADMIN и cookie. [Swagger](http://127.0.0.1:8001/docs) используйте отдельно для клиента с синтетической initData CUSTOMER через POST /api/v1/auth/telegram. Временный Telegram ADMIN не даёт прав панели. Административные GET проверяйте после входа через localhost:5173/api/v1/admin/... в том же браузере. В Network не копируйте cookie и токены.

## 4. Приёмка

1. Откройте обзор, затем пустую дату в прошлом. Ожидаются нули, средний чек «—», пустой топ, интервалы без пропусков. Оперативные данные от дат не зависят.
2. Проверьте сегодня, вчера, семь и тридцать дней, текущий месяц и custom. С 01.01.2025 по 02.04.2025 включительно — 92 дня. До 03.04 — 93, форма не отправляет, прямой GET analytics/period?period=custom&date_from=2025-01-01&date_to=2025-04-03 даёт 422. Проверьте будущую дату и обратный порядок. Быстро меняйте диапазоны при замедленной сети.
3. В настройках найдите Москву, Томск, Дели и Europe/Berlin. Сохраните Берлин, перезагрузите страницу. Для 30.03.2025 ожидаются 23 интервала, для 26.10.2025 — 25 с различимыми смещениями. Смените зону обратно. Сверьте UTC-моменты и сроки отмены в карточке до и после. Заказы у полуночи могут перейти на другой день.
4. Создайте через Swagger заказы DELIVERY и DINE_IN с несколькими блюдами и добавками по инструкции оформления в корневом README. Оставьте один активным, один отклоните, один отмените, остальные завершите в «Заказах». Сравните с GET analytics/period и историей. Все создания входят в статусы, только события COMPLETED в суммы. Суммы точек равны KPI, блюда плюс доставка равны итогу, обе доли дают 100% при наличии созданий. Для 1001 ₹ на два завершения API возвращает «500.50», панель показывает 501 ₹.
5. Переименуйте блюдо, измените цену и деактивируйте его. В топе сохраняются проданное количество и сумма с добавками без доставки, историческое имя, подпись нового имени и метка. Сравните разные UUID с одним названием.
6. Сверьте GET analytics/live. Карточка активных открывает видимый фильтр, сочетание с типом и номером работает, сброс возвращает все заказы. GET orders?active_only=true&status=NEW даёт 422. Из шести заказов видны последние пять. Откройте карточку, дождитесь опроса, проверьте историю и отсутствие действий смены статуса.
7. Добавьте в стоп-лист четыре активных блюда и четыре модификатора. Сверьте счётчики и по три примера, деактивируйте одну запись каждого типа и проверьте исключение. Откройте обе ссылки и сбросьте фильтр блюд.
8. В Network проверьте 15 с для live, 5 мин для текущего периода, отсутствие периодического запроса закрытых дат. Скройте вкладку, вернитесь, нажмите «Обновить». Проверьте смену относительных дат через местную полночь. При блокировке одного URL второй блок остаётся доступен, после разблокировки ошибка снимается обновлением. Выйдите и проверьте отсутствие старой статистики при новом входе.
9. На 1440, 1024, 768 и 375 px проверьте карточки, длинные суммы, выбор дат, отсутствие прокрутки страницы по горизонтали. На графиках проверьте наведение, касание, Tab, стрелки, Home и End, таблицу и нули.

## 5. Планы PostgreSQL

Из корня после заполнения тестовой базы с одним рестораном. Запросы читают данные, EXPLAIN ANALYZE фактически выполняет SELECT. Используются исходные операторы репозитория.

~~~bash
APP_ENV=test python - <<'PY'
import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import text
from app.core.config import Settings
from app.db.session import build_engine
from app.modules.analytics.repository import PERIOD, LIVE
from app.modules.analytics.schemas import QueryParams
from app.modules.analytics.service import calendar
from app.modules.orders.models import ACTIVE_STATUSES

async def main():
    engine = build_engine(Settings.for_write())
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            if await conn.scalar(text("SELECT current_database()")) != "resto_service_test_db":
                raise RuntimeError("Unexpected database")
            rid, name = (await conn.execute(text("SELECT id, timezone FROM restaurants"))).one()
            zone = ZoneInfo(name)
            now = datetime.now(UTC)
            today = now.astimezone(zone).date()
            query = QueryParams(period="custom", date_from=today-timedelta(days=91), date_to=today)
            bounds, starts, _ = calendar(query, zone, now)
            params = dict(rid=rid, zone=name, starts=starts, start=bounds.start_at,
                          stop=bounds.end_exclusive, active=list(ACTIVE_STATUSES))
            active = "SELECT id FROM orders WHERE restaurant_id=:rid AND status=ANY(CAST(:active AS text[])) ORDER BY created_at DESC, id DESC LIMIT 20"
            for sql in (PERIOD.text, LIVE.text, active):
                rows = await conn.scalars(text("EXPLAIN (ANALYZE, BUFFERS) " + sql), params)
                print(*rows, sep="\n")
    finally:
        await engine.dispose()

asyncio.run(main())
PY
~~~

Сравните планы для 1 и 92 дней, заменив 91 на 0. Проверьте фактические строки, чтения буферов, временные файлы, время сортировки и выполнения. Возможны обратный проход ix_orders_restaurant_created, частичный ix_history_completed_period и ix_orders_status. На маленьких таблицах или широком интервале Seq Scan допустим. Создание индексов может задержать запись. Измерьте время на копии с реалистичным объёмом.

## 6. Состав изменений

- [README.md](../README.md)
- [app/api/router.py](../app/api/router.py)
- [app/modules/admin/repository.py](../app/modules/admin/repository.py)
- [app/modules/admin/router.py](../app/modules/admin/router.py)
- [app/modules/admin/schemas.py](../app/modules/admin/schemas.py)
- [app/modules/analytics/__init__.py](../app/modules/analytics/__init__.py)
- [app/modules/analytics/repository.py](../app/modules/analytics/repository.py)
- [app/modules/analytics/router.py](../app/modules/analytics/router.py)
- [app/modules/analytics/schemas.py](../app/modules/analytics/schemas.py)
- [app/modules/analytics/service.py](../app/modules/analytics/service.py)
- [app/modules/orders/models.py](../app/modules/orders/models.py)
- [app/modules/restaurants/models.py](../app/modules/restaurants/models.py)
- [app/modules/restaurants/zones.py](../app/modules/restaurants/zones.py)
- [docs/ANALYTICS_CHECK.md](../docs/ANALYTICS_CHECK.md)
- [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)
- [docs/PROGRESS.md](../docs/PROGRESS.md)
- [docs/REQUIREMENTS.md](../docs/REQUIREMENTS.md)
- [docs/frontend/ANALYTICS_PLAN.md](../docs/frontend/ANALYTICS_PLAN.md)
- [docs/frontend/ARCHITECTURE.md](../docs/frontend/ARCHITECTURE.md)
- [docs/frontend/DESIGN_SYSTEM.md](../docs/frontend/DESIGN_SYSTEM.md)
- [docs/frontend/PROGRESS.md](../docs/frontend/PROGRESS.md)
- [docs/frontend/REQUIREMENTS.md](../docs/frontend/REQUIREMENTS.md)
- [frontend/admin/README.md](../frontend/admin/README.md)
- [frontend/admin/src/api/http.ts](../frontend/admin/src/api/http.ts)
- [frontend/admin/src/features/analytics/Chart.tsx](../frontend/admin/src/features/analytics/Chart.tsx)
- [frontend/admin/src/features/analytics/analytics.test.tsx](../frontend/admin/src/features/analytics/analytics.test.tsx)
- [frontend/admin/src/features/analytics/model.ts](../frontend/admin/src/features/analytics/model.ts)
- [frontend/admin/src/features/analytics/overview.css](../frontend/admin/src/features/analytics/overview.css)
- [frontend/admin/src/features/catalog/Catalog.tsx](../frontend/admin/src/features/catalog/Catalog.tsx)
- [frontend/admin/src/features/catalog/model.ts](../frontend/admin/src/features/catalog/model.ts)
- [frontend/admin/src/features/modifiers/model.ts](../frontend/admin/src/features/modifiers/model.ts)
- [frontend/admin/src/features/orders/Details.tsx](../frontend/admin/src/features/orders/Details.tsx)
- [frontend/admin/src/features/orders/Orders.tsx](../frontend/admin/src/features/orders/Orders.tsx)
- [frontend/admin/src/features/orders/management.ts](../frontend/admin/src/features/orders/management.ts)
- [frontend/admin/src/features/settings/Settings.tsx](../frontend/admin/src/features/settings/Settings.tsx)
- [frontend/admin/src/features/settings/Timezone.tsx](../frontend/admin/src/features/settings/Timezone.tsx)
- [frontend/admin/src/features/settings/model.ts](../frontend/admin/src/features/settings/model.ts)
- [frontend/admin/src/features/settings/settings.css](../frontend/admin/src/features/settings/settings.css)
- [frontend/admin/src/features/settings/settings.test.ts](../frontend/admin/src/features/settings/settings.test.ts)
- [frontend/admin/src/pages/Overview.tsx](../frontend/admin/src/pages/Overview.tsx)
- [migrations/versions/0009_analytics.py](../migrations/versions/0009_analytics.py)
- [tests/integration/test_analytics.py](../tests/integration/test_analytics.py)
- [tests/unit/test_analytics.py](../tests/unit/test_analytics.py)
