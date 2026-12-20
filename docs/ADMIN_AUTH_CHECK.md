# Проверка входа и CLI

Для 11.7.2.2 использовать последний раздел. Инструкции этапа 10 ниже относятся к прежним ревизиям.

## 1. Предварительные условия

Из корня в активном окружении Python 3.13, PostgreSQL 16. Остановить другие процессы записи. Использовать только отдельную resto_service_test_db. [Проверить роль](STAGE_9_ACCEPTANCE.md), сохранить резервную копию. Существующий .env не заменять. До применения 0007 сверить ревизию и наличие единственной ветки. При неизвестной версии остановиться.

~~~bash
python -m ruff check app tests migrations scripts
python -m ruff format --check app tests migrations scripts
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic heads
APP_ENV=test python -m pytest -q tests/unit
~~~

Ожидаемая исходная версия 0006, новая вершина 0008. На копии сравнить число пользователей, заказов и событий до и после. Старые ADMIN не получают паролей автоматически.

~~~bash
APP_ENV=test python -m alembic upgrade head
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic check
APP_ENV=test python -m pytest -vv tests/integration/test_admin_auth.py tests/integration/test_admin.py
APP_ENV=test python -m pytest -q tests/integration
APP_ENV=test python -m pytest -q --cov=app --cov-branch --cov-report=term-missing
~~~

Ожидаются 0008 (head) и отсутствие расхождений. Проверить наличие триггера отдельно в SQL-клиенте тестовой БД через SELECT tgname, tgenabled FROM pg_trigger WHERE tgrelid = 'users'::regclass AND tgname = 'admin_access_revoked';. Должна присутствовать включённая строка. Эти результаты пока не подтверждены.

## 2. CLI

~~~bash
APP_ENV=test python -m scripts.init_restaurant
APP_ENV=test python -m scripts.admin_account list
~~~

Форма каждой команды — `APP_ENV=test python -m scripts.admin_account ОПЕРАЦИЯ`. Команды выбирают по ситуации, не выполнять все подряд. Проверить окружение и имя базы в приглашении. Завершение записи требует YES. Пароль вводится скрыто дважды. Не передавать его в аргументах. Логин — 3–64 символа ASCII, буквы, цифры, точка, дефис и подчёркивание, регистр не учитывается. Пароль — 15–128 символов.

| Операция | Когда применять |
|---|---|
| list | UUID, логин или отметка об отсутствии привязки, активность. Не выводит телефон, Telegram ID или парольные данные |
| create-first | Только когда вообще нет ADMIN. Ввести имя, при необходимости фамилию, логин, пароль. Telegram не нужен |
| create | Дополнительный отдельный ADMIN при уже существующем ADMIN |
| attach | Вручную сверить UUID существующего активного ADMIN без логина, подключить пароль. Не привязывать к временному LocalAdmin скрипта cart_swagger |
| reset-password | Указать UUID, сменить пароль и отозвать все сессии, без восстановления активности |
| revoke-sessions | Отозвать все текущие административные входы UUID без смены пароля |
| deactivate / activate | Выключить или включить пользователя. CLI блокирует отключение последнего активного ADMIN с паролем. Включение не восстанавливает старые сессии |
| cleanup | Обслуживание без TTY. До 500 истёкших сессий с токенами и 500 окон лимитов старше суток. При большом числе записей повторить. Периодический запуск организует оператор |

Для проверки создать два управляемых аккаунта. После ручной проверки оставить доступным хотя бы один. Старый scripts.first_admin меняет только роль и не открывает вход в панель.

## 3. Локальный сервер

~~~bash
APP_ENV=test python -m scripts.cart_swagger --admin
~~~

Открыть http://127.0.0.1:8001/docs именно на этом хосте. Скрипт слушает loopback, сам создаёт случайные ключи на время процесса и разрешает локальный origin Swagger. Не направлять вывод в файл. LocalAdmin предназначен для проверки отказа Telegram ADMIN, а не для входа с паролем. При остановке его временная роль снимается при штатной работе finally. Не пересылать вывод Swagger, cookies, initData или сгенерированный curl. Использовать только одноразовые тестовые пароли.

Для обычного Uvicorn вместо проверочного сервера задать в окружении процесса независимые ADMIN_JWT_SECRET_KEY и ADMIN_RATE_LIMIT_KEY, не менее 32 случайных байт каждый, не совпадающие с JWT_SECRET_KEY. Для одноразового локального запуска без изменения .env и вывода секретов:

~~~bash
(
  export APP_ENV=test
  export ADMIN_JWT_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export ADMIN_RATE_LIMIT_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
  export ADMIN_COOKIE_SECURE=false
  export ADMIN_ALLOWED_ORIGINS='["http://localhost:5173","http://localhost:8000"]'
  python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
)
~~~

Здесь Swagger открывать через http://localhost:8000/docs. localhost и 127.0.0.1 не смешивать. Генерация новых ключей при каждом запуске предназначена только для тестов. Для production нужны постоянные независимые секреты, ADMIN_COOKIE_SECURE=true и конкретный HTTPS origin. Отключить обработку proxy-заголовков либо доверять только проверенному прокси, перезаписывающему X-Forwarded-For. При работе через прокси без передачи проверенного источника лимит может быть общим для всех клиентов.

## 4. Сценарий в Swagger

Пути ниже относительно /api/v1/admin/auth. Открыть отдельное приватное окно, не нажимать Authorize для панели. Swagger может показывать cookie-схему как незаполненную. Cookie отправляет сам браузер.

1. Без входа GET /me → 401. GET /csrf → 204. В DevTools → Application → Cookies взять **только** значение resto_admin_csrf_dev. Вставлять его в поле X-CSRF-Token каждого POST, PATCH, PUT и DELETE. Origin браузер ставит сам. После входа, refresh, смены пароля и logout читать новый маркер. Если потерян, снова GET /csrf.
2. POST /login с телом ниже, заменив заполнители. До входа сравнить неверный пароль и несуществующий синтаксически допустимый логин. Оба дают 401 INVALID_CREDENTIALS. Успех → 200, user и два срока. В JSON нет паролей или токенов. У access и refresh есть HttpOnly, SameSite=Strict, разные Path. В тестовом HTTP отсутствует Secure.

~~~json
{"login":"operator","password":"<тестовый пароль>"}
~~~

3. GET /me и GET /api/v1/admin/settings → 200. GET /api/v1/users/me без Telegram Bearer → 401. В другом профиле браузера авторизоваться через POST /api/v1/auth/telegram с LocalAdmin и Authorize в HTTPBearer. GET /api/v1/users/me → ADMIN, GET /api/v1/admin/settings → 401.
4. POST /refresh без тела с неправильным X-CSRF-Token → 403. С актуальным → 200. Проверить замену обеих HttpOnly cookie и неизменный session_expires_at. Через 15 минут истёкший или отсутствующий access даёт 401, refresh продолжает работать до исходной границы. Не копировать старый refresh. Повтор и гонку проверяют тесты test_reuse.
5. Войти тем же логином в двух независимых браузерных профилях. POST /logout → 204, повтор с новым CSRF → 204. Первый профиль больше не имеет доступа, второй работает. Войти в первом заново.
6. POST /change-password с телом ниже → 204. В обоих профилях /me и refresh с прежними данными доступа больше не дают 200. Старый пароль отвергается, новый позволяет войти.

~~~json
{"current_password":"<текущий пароль>","new_password":"<новый тестовый пароль>"}
~~~

7. В другом терминале выполнить revoke-sessions, затем после нового входа reset-password. Проверять отказ /me сразу после каждой операции. При двух активных аккаунтах отключить один и включить снова. Старая сессия недействительна. Убедиться, что деактивация последнего доступного администратора отклоняется.
8. Лимиты проверить в конце на отдельном тестовом логине. Шестая попытка одной пары за 900 секунд → 429 с Retry-After. Успешные попытки тоже учитываются. Не публиковать содержимое журналов. Проверить отсутствие в них маркеров, паролей, заголовков авторизации и cookie. Завершить logout и остановить сервер.

Проверки безопасности с реальным браузером и окружением обязательны отдельно от ASGITransport. При подозрении на утечку тестовых данных отозвать сессии и заменить пароль.

## 5. Файлы этапа 10

- Изменён [.env.example](../.env.example)
- Изменён [README.md](../README.md)
- Изменён [app/api/dependencies.py](../app/api/dependencies.py)
- Изменён [app/api/router.py](../app/api/router.py)
- Изменён [app/core/config.py](../app/core/config.py)
- Изменён [app/core/errors.py](../app/core/errors.py)
- Изменён [app/main.py](../app/main.py)
- Изменён [app/modules/admin/service.py](../app/modules/admin/service.py)
- Создан [app/modules/admin_auth/accounts.py](../app/modules/admin_auth/accounts.py)
- Создан [app/modules/admin_auth/cookies.py](../app/modules/admin_auth/cookies.py)
- Создан [app/modules/admin_auth/models.py](../app/modules/admin_auth/models.py)
- Создан [app/modules/admin_auth/openapi.py](../app/modules/admin_auth/openapi.py)
- Создан [app/modules/admin_auth/repository.py](../app/modules/admin_auth/repository.py)
- Создан [app/modules/admin_auth/router.py](../app/modules/admin_auth/router.py)
- Создан [app/modules/admin_auth/schemas.py](../app/modules/admin_auth/schemas.py)
- Создан [app/modules/admin_auth/security.py](../app/modules/admin_auth/security.py)
- Создан [app/modules/admin_auth/service.py](../app/modules/admin_auth/service.py)
- Изменён [app/modules/auth/service.py](../app/modules/auth/service.py)
- Изменён [app/modules/orders/lifecycle.py](../app/modules/orders/lifecycle.py)
- Изменён [app/modules/users/models.py](../app/modules/users/models.py)
- Создан [docs/ADMIN_AUTH_CHECK.md](../docs/ADMIN_AUTH_CHECK.md)
- Изменён [docs/ADMIN_AUTH_PLAN.md](../docs/ADMIN_AUTH_PLAN.md)
- Изменён [docs/ADMIN_SWAGGER.md](../docs/ADMIN_SWAGGER.md)
- Изменён [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)
- Изменён [docs/BACKEND_AUDIT.md](../docs/BACKEND_AUDIT.md)
- Изменён [docs/PROGRESS.md](../docs/PROGRESS.md)
- Изменён [docs/REQUIREMENTS.md](../docs/REQUIREMENTS.md)
- Создан [docs/STAGE_9_ACCEPTANCE.md](../docs/STAGE_9_ACCEPTANCE.md)
- Изменён [docs/frontend/ARCHITECTURE.md](../docs/frontend/ARCHITECTURE.md)
- Изменён [docs/frontend/PROGRESS.md](../docs/frontend/PROGRESS.md)
- Изменён [docs/frontend/REQUIREMENTS.md](../docs/frontend/REQUIREMENTS.md)
- Изменён [migrations/env.py](../migrations/env.py)
- Создан [migrations/versions/0007_admin_auth.py](../migrations/versions/0007_admin_auth.py)
- Создан [migrations/versions/0008_admin_revocation.py](../migrations/versions/0008_admin_revocation.py)
- Создан [scripts/admin_account.py](../scripts/admin_account.py)
- Изменён [scripts/cart_swagger.py](../scripts/cart_swagger.py)
- Изменён [tests/conftest.py](../tests/conftest.py)
- Изменён [tests/integration/conftest.py](../tests/integration/conftest.py)
- Изменён [tests/integration/test_accounts.py](../tests/integration/test_accounts.py)
- Изменён [tests/integration/test_admin.py](../tests/integration/test_admin.py)
- Создан [tests/integration/test_admin_auth.py](../tests/integration/test_admin_auth.py)
- Создан [tests/unit/test_admin_auth.py](../tests/unit/test_admin_auth.py)

## 11.7.2.2 · Сессии административной панели

Только изолированная resto_service_test_db, актуальная ревизия 0009. Не применять исторические миграционные сценарии этапа 10. Из корня в активном окружении проверить, что current соответствует heads. Не запускать одновременно тесты и проверочный сервер.

~~~bash
python -m ruff check app tests migrations scripts
python -m ruff format --check app tests migrations scripts
APP_ENV=test python -m alembic current
APP_ENV=test python -m alembic heads
APP_ENV=test python -m pytest -q tests/unit/test_admin_auth.py tests/integration/test_admin_auth.py tests/integration/test_admin.py
APP_ENV=test python -m pytest -q --cov=app --cov-branch --cov-report=term-missing
~~~

Отдельно выполнить прежний набор A07 без нового файла, затем авторизацию и весь набор.

~~~bash
cd frontend/admin
npm run typecheck
npm run typecheck -- --noUnusedLocals --noUnusedParameters
npm run lint
npm test -- --exclude src/features/auth/session.test.ts
npm test -- src/features/auth/rotation.test.ts src/features/auth/session.test.ts
npm test
npm test -- --no-file-parallelism
npm run build
~~~

Для двух разных активных тестовых ADMIN с паролем проверить список из корня. Если нужно, использовать интерактивный create-first при полном отсутствии ADMIN или create для дополнительного администратора согласно разделу CLI. Не изменять временного LocalAdmin. В первом терминале из корня выполнить

~~~bash
APP_ENV=test python -m scripts.admin_account list
APP_ENV=test python -m scripts.cart_swagger --admin
~~~

Во втором из frontend/admin выполнить

~~~bash
ADMIN_API_TARGET=http://127.0.0.1:8001 npm run dev
~~~

Открыть две вкладки http://localhost:5173 в одном профиле. Для независимой сессии использовать отдельный профиль. Не копировать cookies, значения заголовков, HAR или секреты в отчёт.

1. Войти как A, перезагрузить обе вкладки. Сверить пользователя. Проверить HttpOnly у access и refresh, наличие CSRF и Origin при записи. В хранилищах приложения нет паролей и токенов.
2. Удалить только access в тестовом профиле. Обновить данные в обеих вкладках одновременно. При Web Locks ожидать одну ротацию, затем /me во второй вкладке. Для чтения допускается один повтор, для записи автоматического повтора нет.
3. При замедленной сети закрыть вкладку во время refresh. Повторить с обрывом ответа. На другой вкладке проверить /me. При неопределённом исходе не отправлять прежний refresh повторно. При отсутствии действующего access потребуется вход.
4. Открыть форму настроек и отдельно модальное окно каталога. Изменить поле без сохранения. Включить offline и вернуть фокус. Данные и диалог скрыты, действия недоступны. После online и повтора с тем же A ввод возвращается. На странице аккаунта пароль должен быть очищен.
5. Выйти при активном и при удалённом access, во время refresh и одновременно в двух вкладках. После 204 обе вкладки закрывают доступ. Проверить назад, перезагрузку и поздний ответ списка заказов. Старые данные не возвращаются.
6. Заблокировать logout через DevTools. Данные скрываются немедленно. При ошибке виден неподтверждённый выход, после перезагрузки нет автоматического восстановления. Снять блокировку и явно повторить. Только 204 завершает выход.
7. В одной вкладке оставить черновик A. В другой выйти и войти как B. Вернуть фокус первой, проверить отсутствие данных и черновика A, отсутствие отправки его PATCH. Повторить без BroadcastChannel и в браузере без Web Locks. Во втором случае при истечении access требуется явный вход.
8. Поменять пароль A. Проверить выход обеих вкладок и отказ независимой сессии A при следующем запросе. Проверить отзыв через CLI, смену роли и отключение только дополнительного тестового ADMIN. Убедиться, что Telegram-авторизация не открывает административный API. Проверить отсутствие секретов в логах.
