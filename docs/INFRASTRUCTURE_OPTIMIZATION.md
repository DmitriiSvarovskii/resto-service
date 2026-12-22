# Resto Service · рекомендации по production после 15.7

## Решение

Оставить один процесс Uvicorn, отдельный Telegram-воркер и действующие настройки PostgreSQL. Оснований менять тариф, пул, индексы или лимиты памяти пока нет. Сначала снять базовые показатели, проверить перезапуск, запас диска и заголовки. Затем согласовывать по одному изменению. Этот документ подготовлен по локальным файлам. Все команды ниже предназначены для ручного выполнения владельцем.

**По данным владельца** сервер работает на Debian 12, 1 vCPU, 2 ГБ RAM, 2 ГБ swap, диск 20 ГБ, PostgreSQL 15, Nginx. Упоминание PostgreSQL 16 в ARCHITECTURE.md относится к проектному описанию. Версию рабочего кластера проверять отдельно. Старый бот и Redis учитываются в общем потреблении. Их процессы, данные, логи, настройки и службы не трогать. Исключить глобальную очистку журнала, swap, кешей и перезапуск общих служб ради диагностики.

**Границы проверки.** В deploy есть только resto-service-telegram.service. Шаблон и документация не подтверждают фактические настройки на сервере. Неизвестны активные drop-in, лимиты cgroup, загрузка, размеры таблиц, реальный корень media, ротация и HTTP-заголовки. Не публиковать .env, аргументы процессов, полный вывод nginx -T, Environment, тела запросов, SQL с параметрами и журналы с персональными данными.

## 1. Снять базовые показатели

Сравнить тихий период, обеденный пик и штатную рассылку в течение 3–7 дней. Отмечать время UTC, версию релиза, число запросов, p50/p95, долю 5xx и 503, размер передачи, задержку заказов и очередь. Для p95 брать сопоставимые группы от 100 наблюдений на маршрут, при малом трафике сохранять также количество и максимум. Выделить отдельно публикацию фотографий и резервное копирование. Не генерировать заказы или массовые запросы на production.

В примерах Bash сначала уточнить имя API и каталоги. Подставить подтверждённые значения, включая адреса двух сайтов и локальный порт. Команды с sudo требуют соответствующих прав.

~~~bash
systemctl list-units --all --type=service 'resto-service*'
API='resto-service.service'  # заменить фактическим именем API
TG='resto-service-telegram.service'
MEDIA='/var/lib/resto-service/media'
date -u
uptime
free -h
swapon --show
vmstat 2 31
cat /proc/pressure/cpu /proc/pressure/memory /proc/pressure/io
df -hT / "$MEDIA"
df -i / "$MEDIA"
ps -eo pid,comm,pcpu,rss,nlwp --sort=-rss | head -20
for unit in "$API" "$TG"; do
  systemctl show "$unit" -p ActiveState -p SubState -p MainPID -p Result \
    -p ExecMainStatus -p NRestarts -p Restart -p RestartUSec -p TimeoutStopUSec \
    -p MemoryCurrent -p MemoryMax -p CPUUsageNSec -p TasksCurrent -p UMask \
    -p User -p WorkingDirectory -p FragmentPath -p DropInPaths
  pid=$(systemctl show "$unit" -p MainPID --value)
  if [ "$pid" -gt 0 ]; then
    ps -p "$pid" -o pid,etime,rss,nlwp,pcpu
    sudo ls -1 "/proc/$pid/fd" | wc -l
  fi
done
sudo journalctl -k --since '7 days ago' --grep='Out of memory|Killed process|oom-kill' --no-pager -q | wc -l
~~~

Для vmstat исключить первую строку средних с загрузки системы. Сопоставить очередь r, CPU us+sy, простой id, ожидание wa, отнятое гипервизором время st и обмен si/so. Высокие wa или st требуют отдельной диагностики. Для CPU службы взять дельту CPUUsageNSec за интервал и разделить на его длительность в наносекундах. Следить за MemAvailable, давлением PSI и активным обменом со swap. Занятый swap сам по себе недостаточен для вывода. RSS процессов PostgreSQL включает общие страницы, суммирование завышает оценку. Проверять рост RSS, потоков и FD после нескольких одинаковых циклов нагрузки и возврата к простою. Фильтр журнала считает совпавшие строки по всему хосту, принадлежность события нужно уточнить локально.

## 2. Uvicorn, пул и systemd

**Подтверждено кодом.** app/main.py создаёт engine в lifespan и вызывает dispose при остановке. /health проверяет процесс, /ready выполняет SELECT 1 с общим таймаутом 5 с. /ready не проверяет миграции или доставку Telegram. app/db/session.py задаёт asyncpg, UTC, проверку current_database при физическом подключении, pool_pre_ping, hide_parameters, connect timeout 5 с. В обоих процессах api=True. В app/core/config.py значение db_lock_timeout_ms по умолчанию 5000. Ожидание подключения к серверу, выдача соединения пулом, ожидание блокировки и выполнение запроса — разные интервалы.

- API. Сверить в локальном редакторе unit и drop-in с app.main:create_app --factory, одним worker, без reload и с доступом только через доверенный прокси. Проверить реальный bind, обработку forwarded-заголовков только от доверенного адреса, APP_ENV=production, UMask=0077 и права записи MEDIA_ROOT. Не перезаписывать существующий ExecStart по примеру. Второй процесс удвоит число пулов API и лимит одновременных обработок фото. При одном ядре выгода требует отдельного сравнения.
- Память. Semaphore(1) ограничивает обработку загрузок на процесс. До уменьшения 50 млн пикселей могут потребовать около 191 МиБ на один RGBA-буфер плюс копии. Argon2 в app/modules/admin_auth/security.py использует 65536 КиБ на операцию, стандартный предел параллелизма приложения 2. Возможен одновременный пик около 128 МиБ только на хеширование. Не снижать параметры защиты. Измерить совместный пик с JPEG воркера, PostgreSQL и соседними процессами. Не вводить MemoryMax вслепую.
- Пулы. У API и воркера отдельные engine. pool_size, max_overflow и pool_timeout явно не заданы. Для оценки при стандартных 5 + 10 и 30 с у каждого получается до 30 соединений суммарно на пике и до 10 постоянных после прогрева. Это сценарий для проверки, соединения создаются лениво. Выделенное соединение advisory lock входит в пул воркера. Добавить к бюджету остальные приложения, обслуживание и резерв администратора. Не отключать pre_ping. При подозрении на исчерпание пула измерять время получения соединения отдельно от SQL на стенде. pg_stat_activity не видит ожидающих внутри приложения. Сначала исключить длинные транзакции, блокировки и удержание соединений при внешнем I/O. Не повышать max_connections по одной ошибке /ready.
- Telegram. В шаблоне Type=simple, User=resto-service, Restart=always, RestartPreventExitStatus=78, StartLimitIntervalSec=300, StartLimitBurst=5, RestartSec=8, TimeoutStopSec=45, UMask=0077, PrivateTmp=true и ProtectSystem=strict. Проверить чтение broadcasts сервисным пользователем. After=postgresql.service задаёт порядок, готовность БД проверяется отдельно. При SIGTERM app/telegram/worker.py сигнализирует остановку, пробуждает гостевую очередь, ждёт обе задачи и освобождает engine. Таймауты отправки 15 и 25 с, аренда 45 с. При задержках БД или сети 45 с остановки не гарантированы. Проверить Result, ExecMainStatus и отсутствие принудительного завершения. Аренда и остановка имеют разное назначение.
- Особый случай. При занятом advisory lock или конфликте getUpdates воркер выходит с кодом 78. Обновлённый шаблон исключает повторный запуск в обоих случаях. При чужом webhook или защищённом боте процесс может оставаться active без доставки. Исключить дублирование потребителя и проверить настройки выделенного бота. Применять Restart=always только вместе с исключением для 78 и ограничением частоты. Не сбрасывать webhook или курсор. После устранения причины запускать только свой unit. Не запускать вторую копию вручную.

### Проверка восстановления в согласованное окно

Сначала на стенде проверить корректный stop/start каждого процесса. На production отдельный рестарт ради измерения не нужен. При плановом обновлении дождаться завершения загрузок и отправок, зафиксировать глубину очередей и исходные значения NRestarts. Один процесс API предполагает короткий перерыв. Не перезапускать два процесса одновременно. NRestarts не заменяет проверку успешной доставки.

~~~bash
ORIGIN='http://127.0.0.1:8000'  # сверить порт
curl -fsS --max-time 8 "$ORIGIN/health"
curl -fsS --max-time 8 "$ORIGIN/ready"
systemctl is-active "$API" "$TG"
systemctl is-enabled "$API" "$TG"
~~~

Только при согласованном обслуживании конкретного сервиса выполнить соответствующую строку. После API дождаться обеих успешных проб. После воркера проверить единственный экземпляр, отсутствие роста просроченных записей и доставку следующего штатного заказа. При сбое остановить дальнейшие шаги, вернуть предыдущую версию только затронутого unit или приложения. daemon-reload нужен лишь после правки unit. Не сбрасывать задания вручную.

~~~bash
sudo systemctl restart "$API"
# Отдельно, только если требуется обновление воркера
sudo systemctl restart "$TG"
~~~

## 3. PostgreSQL 15

Войти через действующий профиль psql с правами чтения именно БД Resto Service. Не передавать пароль в командной строке. Уточнить имя БД заранее. В psql команды выполнять в autocommit отдельными снимками. Не удерживать транзакцию между замерами.

~~~bash
psql -X -d ИМЯ_БД_RESTO
~~~

~~~sql
SELECT current_database(), current_setting('server_version'), now();
SELECT name, setting, unit FROM pg_settings
WHERE name IN ('max_connections','superuser_reserved_connections','shared_buffers',
               'work_mem','effective_cache_size','autovacuum','log_rotation_age',
               'log_rotation_size','logging_collector');
SELECT count(*) FILTER (WHERE backend_type='client backend') AS cluster_clients,
       count(*) FILTER (WHERE backend_type='client backend' AND datname=current_database()) AS resto_clients
FROM pg_stat_activity;
SELECT state, wait_event_type, wait_event, count(*) FROM pg_stat_activity
WHERE datname=current_database() AND pid<>pg_backend_pid()
GROUP BY 1,2,3 ORDER BY 4 DESC;
SELECT pid, state, now()-xact_start AS tx_age, now()-query_start AS query_age,
       wait_event_type, wait_event, pg_blocking_pids(pid) AS blockers
FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()
AND (wait_event_type='Lock' OR state LIKE 'idle in transaction%'
     OR xact_start < now()-interval '10 seconds') ORDER BY xact_start;
SELECT now(), stats_reset, xact_commit, xact_rollback, deadlocks, temp_files, temp_bytes,
       blks_read, blks_hit, pg_size_pretty(pg_database_size(datname))
FROM pg_stat_database WHERE datname=current_database();
SELECT relname, n_live_tup, n_dead_tup, last_autovacuum, last_autoanalyze,
       pg_size_pretty(pg_total_relation_size(relid)) AS total
FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 15;
SELECT to_regclass('pg_stat_statements');
~~~

Снимать дельты через 5–15 минут и в пик. Не смешивать интервалы со сбросом статистики или перезапуском. Долгая idle-сессия с advisory lock ожидаема, idle in transaction требует проверки. Не завершать блокирующие процессы. Доступность полей статистики зависит от роли. При наличии pg_stat_statements использовать только агрегаты, без текста запросов. Если представления нет, не менять настройки PostgreSQL ради этого шага.

~~~sql
SELECT now(), userid, queryid, toplevel, calls, round(total_exec_time::numeric,1) AS total_ms,
       round(mean_exec_time::numeric,2) AS mean_ms, rows, shared_blks_read,
       temp_blks_read, temp_blks_written
FROM pg_stat_statements
WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
ORDER BY total_exec_time DESC LIMIT 25;
~~~

Ранжирование накопительное. Для интервала сравнить одинаковые userid/queryid/toplevel в двух снимках, при необходимости убрать LIMIT. SQL/мин = Δcalls / минуты, среднее время = Δtotal_exec_time / Δcalls при положительной дельте. Число транзакций не даёт числа SQL. Проверку фоновых 98–104 SQL/мин в изоляции см. в [TELEGRAM_WORKER.md](TELEGRAM_WORKER.md). Это расчёт для 15.7 без pre_ping и транзакционных команд.

### Индексы

Проверить наличие и валидность на рабочей схеме. Нулевой idx_scan после рестарта или на маленькой таблице не основание удалять индекс.

~~~sql
SELECT s.relname, s.indexrelname, i.indisvalid, i.indisunique, s.idx_scan,
       pg_size_pretty(pg_relation_size(s.indexrelid)) AS size,
       pg_get_indexdef(s.indexrelid) AS definition
FROM pg_stat_user_indexes s JOIN pg_index i ON i.indexrelid=s.indexrelid
WHERE s.relname IN ('products','categories','cart_items','orders','order_items',
  'order_status_history','telegram_deliveries','broadcast_deliveries')
ORDER BY 1,2;
SELECT id AS rid FROM restaurants ORDER BY id LIMIT 1 \gset
EXPLAIN SELECT id FROM products WHERE restaurant_id=:'rid' ORDER BY sort_order,id LIMIT 20;
EXPLAIN SELECT id FROM telegram_deliveries WHERE restaurant_id=:'rid' AND due<=now()
ORDER BY due LIMIT 1;
EXPLAIN SELECT id FROM broadcast_deliveries WHERE restaurant_id=:'rid' AND due<=now()
ORDER BY due LIMIT 1;
EXPLAIN SELECT id FROM broadcast_deliveries WHERE restaurant_id=:'rid'
ORDER BY created_at DESC,id ASC LIMIT 25;
~~~

Примеры для одного ресторана изолируют сортировки и фильтры. Они не воспроизводят полную ORM-выборку и блокировки. На production только EXPLAIN без ANALYZE. На репрезентативной копии сравнить реальные SQL через EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) для безопасных SELECT. Сверить число строк, loops, отбрасывание строк, сортировку, временные блоки, время чтения и цену записи.

| Путь | Что уже есть в коде | Когда возвращаться к вопросу |
|---|---|---|
| DB-02, список блюд | ix_product_category начинается с restaurant_id, category_id, sort_order | При дорогой глобальной сортировке без категории сравнить на копии products(restaurant_id, sort_order, id). Поиск подстроки icontains этим не ускорить |
| Корзина и категории | UNIQUE корзины, позиции и модификатора, ix_category_tree | Сначала проверить планы из М4 аудита. Малую сортировку не индексировать автоматически |
| ANA-01, заказы | ix_orders_restaurant_created, ix_orders_owner, ix_orders_status и частичный ix_history_completed_period для COMPLETED | Проверить PERIOD/LIVE на реальных диапазонах и долю агрегации. Дублирующий индекс по дате не обоснован |
| Outbox | ix_telegram_due и ix_broadcast_due по due IS NOT NULL, UNIQUE получателей | При одном ресторане ведущий restaurant_id может не улучшить отбор. Сначала проверить просрочку и число ожидающих |
| TG-04, история | ix_broadcast_history(restaurant_id, created_at, id), UNIQUE(broadcast_id, run, chat_id) | Смешанное DESC/ASC и dense_rank по кампании отличаются от общего порядка. При дорогом плане сравнить выборку последних запусков и лишь затем индекс (restaurant_id, broadcast_id, created_at DESC) |

Порог для эксперимента на копии — повторяемый вклад запроса от 10% времени SQL в пик либо нарушение целевой задержки маршрута с подтверждёнными лишними чтениями. Требовать воспроизводимого улучшения на реальных данных и приемлемой цены INSERT/UPDATE, WAL и места. Миграция сейчас не нужна.

## 4. Nginx и время ответа

В приложении нет middleware сжатия. Эффективные настройки Nginx не видны. На сервере сверить локально только соответствующие virtual hosts, наследование gzip, root, alias, try_files и защитных заголовков. Проверить публичные URL обоих приложений. Не проверять /ready через SPA, где вместо API можно получить HTML с кодом 200.

~~~bash
BASE='https://ЗАМЕНИТЕ-ДОМЕН'
ASSET='https://ЗАМЕНИТЕ-ДОМЕН/assets/ФАКТИЧЕСКИЙ-ХЕШ.js'
PHOTO='https://ЗАМЕНИТЕ-ДОМЕН/media/products/ПУТЬ-К-ФОТО-672.webp'
for url in "$BASE/index.html" "$ASSET" "$PHOTO" "$BASE/api/v1/menu"; do
  for enc in identity gzip; do
    curl -sS --max-time 15 -H "Accept-Encoding: $enc" -H 'Accept-Language: ru' \
      -D - -o /dev/null -w 'bytes=%{size_download} ttfb=%{time_starttransfer} total=%{time_total}\n' "$url" |
      grep -Ei '^(HTTP/|content-type:|content-encoding:|cache-control:|vary:|etag:|expires:|bytes=)'
  done
done
for base in "$ORIGIN" "$BASE"; do
  for route in restaurant menu; do
    curl -sS --max-time 15 -H 'Accept-Language: en' -H 'Accept-Encoding: identity' \
      -o /dev/null -w "$route code=%{http_code} dns=%{time_namelookup} connect=%{time_connect} tls=%{time_appconnect} ttfb=%{time_starttransfer} total=%{time_total}\n" \
      "$base/api/v1/$route"
  done
done
~~~

Повторить для CSS и RU/EN. TTFB curl включает установление соединения. Сопоставить с request_time и upstream_response_time, если они уже записываются. Разницу внешнего и локального времени нельзя целиком приписывать Nginx. Для закрытых маршрутов использовать Network действующей сессии, не копировать заголовки авторизации. При отсутствии таймингов после согласования допустим отдельный журнал только Resto с полями $time_iso8601, $status, $request_time, $upstream_response_time и $body_bytes_sent, без URI, IP, тела, cookies и аргументов. Заранее включить его в ротацию.

### Фрагменты для ручного объединения

При отсутствии сжатия начать с уровня 3 только для статики двух сайтов. В действующих location публичных /api/v1/menu и /api/v1/restaurant при необходимости отдельно включить gzip on, gzip_vary on, gzip_min_length 1024, gzip_comp_level 3 и gzip_types application/json. Сохранить proxy_pass, CORS и Vary по языку. Не включать общее кеширование API или сжатие чувствительных персонализированных ответов. Не добавлять повторяющиеся location. В примере root уже указывает на dist конкретного приложения.

~~~nginx
location ^~ /assets/ {
    try_files $uri =404;
    gzip on;
    gzip_vary on;
    gzip_min_length 1024;
    gzip_comp_level 3;
    gzip_types text/css application/javascript text/javascript image/svg+xml;
    add_header Cache-Control "public, max-age=31536000, immutable";
}

location = /index.html {
    add_header Cache-Control "no-cache";
}

location ^~ /media/products/ {
    alias /var/lib/resto-service/media/products/;
    autoindex off;
    types { image/webp webp; }
    expires 30d;
    limit_except GET { deny all; }
}
~~~

- Годовой immutable только для хешированных файлов. HTML и SPA-маршруты должны ревалидироваться. При собственном add_header сохранить защитные заголовки родительского блока, проверить отсутствие двойных Cache-Control и кеширования 404. Публиковать чанки перед HTML, сохранять предыдущие до окончания окна отката.
- Для WebP и WOFF2 повторное сжатие не нужно. Не открывать .pending или broadcasts. Ограничения 128 КиБ и специальный маршрут фото 20 МиБ с таймаутами сохранить по [PRODUCT_PHOTOS.md](PRODUCT_PHOTOS.md). Измерить дисковую буферизацию загрузок перед изменениями.
- Только после согласования сохранить копии изменяемых файлов вне каталогов include. Проверить sudo nginx -t. Если Nginx общий, убедиться в отсутствии посторонних ожидающих правок и согласовать reload. При невозможности гарантировать изоляцию от старого бота отложить применение. После sudo systemctl reload nginx повторить проверки, включая 404 отсутствующей картинки, прямое открытие SPA и загрузку фото. При регрессии вернуть свои фрагменты, снова проверить синтаксис и выполнить согласованный reload.

## 5. Диск и накопление данных

Проверить раз в день до определения темпа роста, затем еженедельно. Обходы du и подсчёт файлов выполнять вне пика. Уточнить, на каких файловых системах находятся PGDATA, WAL, media, временные каталоги Nginx и резервные копии. При отдельном разделе сверять свободное место для каждого. Не считать общий размер journal или PostgreSQL расходом одного Resto.

~~~bash
sudo journalctl --disk-usage
systemctl list-timers --all 'logrotate*' 'systemd-tmpfiles*'
sudo du -sh /var/log/nginx /var/log/postgresql
sudo du -sh "$MEDIA/products" "$MEDIA/broadcasts" "$MEDIA/.pending"
sudo find "$MEDIA/.pending" -xdev -type f -mmin +1440 -printf '%s\n' |
  awk '{n++; bytes+=$1} END {print n+0, bytes+0}'
sudo find "$MEDIA/products" -xdev -type f -name '*.webp' -printf '%s\n' |
  awk '{n++; bytes+=$1} END {print n+0, bytes+0}'
~~~

~~~sql
SELECT now(), pg_database_size(current_database()) AS database_bytes;
SELECT relname, pg_relation_size(relid) AS heap_bytes,
       pg_indexes_size(relid) AS index_bytes, pg_total_relation_size(relid) AS total_bytes
FROM pg_stat_user_tables WHERE relname IN
('telegram_deliveries','broadcast_deliveries','order_status_history','orders');
SELECT count(*) AS ready, now()-min(due) AS oldest_overdue
FROM telegram_deliveries WHERE due<=now();
SELECT count(*) AS ready, now()-min(due) AS oldest_overdue
FROM broadcast_deliveries WHERE due<=now();
~~~

| Риск | Решение после проверки |
|---|---|
| Журналы | app/core/logging.py отключает uvicorn.access, но остаются stderr, Nginx, PostgreSQL и journald. Сверить фактическую ротацию и рост по дням. Для отдельных файлов Resto при необходимости согласовать ежедневную ротацию, сжатие и срок 7–14 дней с учётом требований хранения. Не менять глобальные лимиты journald, не дублировать правила logrotate |
| Временные данные | Для .pending уже описано удаление файлов старше суток. Проверить наличие, владельца и результат существующего задания до его включения. Сначала только подсчёт. PrivateTmp воркера не очищает MEDIA_ROOT. Проверить рост временных тел Nginx и temp_bytes PostgreSQL. Не удалять системные временные файлы вручную |
| Фотографии | У одного блюда до трёх WebP, маленькие файлы могут дублироваться. Вне пика сравнить размер партии из 10 фото и свободное место до обработки архива. Для потерянных ссылок отдельно подготовить отчёт по БД и файлам с учётом суффиксов, одновременной публикации и незавершённых транзакций. Не удалять опубликованные файлы по возрасту |
| TG-05 | История сохраняется без автоматического TTL. message_id и поколения нужны для редактирования сообщений, ключи запусков защищают от дублей. Не очищать по одному признаку due IS NULL. До архивации согласовать срок аудита, сохранение дедупликации, исключение активных заказов, восстановление из копии БД и media |
| Общий диск | Учитывать текущую и предыдущую сборки, резервные копии и WAL. Измерять свободные блоки и inode. Не удалять файлы из PGDATA, pg_wal, Redis и каталогов старого бота. При росте WAL передать диагностику владельцу PostgreSQL |

## 6. Измеримые условия для пересмотра ресурсов

Пороги для принятия решения ниже требуют согласования с владельцем. Это не измеренные показатели и не автоматический повод менять тариф. Сравнивать минимум три сопоставимых пика в разные дни, кроме аварий с OOM или диском. Для публичных чтений ориентир p95 upstream до 500 мс, для обычных операций корзины до 800 мс. Фото, вход с Argon2 и внешние API измерять отдельно. Доля 5xx выше 1% за 15 минут при достаточной выборке или удвоение p95 относительно базы требуют расследования.

| Ресурс | Сигнал | Основание рассматривать расширение |
|---|---|---|
| CPU | us+sy выше 85% и r стабильно больше 1 не менее 15 минут | Одновременно нарушается p95 или растёт возраст готовых уведомлений. После исключения st, I/O, блокировок, Telegram rate limit и переноса пакетных задач сохраняется вычислительное насыщение |
| RAM | MemAvailable ниже 200 МиБ более 15 минут и устойчивый si/so либо memory PSI, рост задержек. Любой OOM требует немедленной диагностики | Подтверждённый рабочий набор штатных процессов не помещается при обычных пиках после исключения утечки и наложения архивных задач. Один заполненный swap не основание |
| Диск | Предупреждение при свободных менее 20% или запасе менее 30 дней. Срочно при менее 10%, менее 2 ГБ либо запасе менее 7 дней. Проверять также inode | После безопасной ротации и согласованного хранения данных места недостаточно на 30 дней плюс временная копия релиза и обслуживание БД. При аварийном пороге отложить пакетные операции и обновления |
| БД и очередь | Занято более 80% доступных нерезервных слотов кластера 10 минут, повторные DATABASE_BUSY или готовые заказы просрочены более 5 с в нескольких снимках | Отдельно проверить очередь пула, долгие транзакции, Telegram, retry и планы. Дефицит соединений сам по себе не обосновывает рост CPU/RAM или max_connections |

Дни запаса = (свободно − обязательный резерв) / средний положительный суточный прирост занятого места за 7–14 дней. Резерв должен покрывать как минимум аварийный минимум и временные объёмы операций. Если устойчивого роста нет, прогноз по линейной формуле не применять. Для принятия решения учитывать фактический максимум при обновлении.

## 7. Порядок применения

1. Зафиксировать версию, конфигурации Resto, работоспособность резервной копии и границы общих ресурсов. При аварийном пороге диска или OOM приоритет у устранения непосредственного риска.
2. Собрать базу и проверить по отдельности живость API, доступность БД и обработку очередей. Зафиксировать состояние соседних сервисов без вмешательства в их работу.
3. Если подтверждены пропуски ротации или очистки .pending, согласовать точечное исправление и проверить следующий цикл. Не совмещать с созданием миниатюр.
4. Если заголовки требуют исправления, отдельно проверить кеширование, затем gzip. Сравнить байты, CPU, p95 и ошибки до и после каждого изменения. При ошибках доступа, утечке приватных данных в кеш или устойчивом ухудшении p95 более чем на 20% вернуть последнюю правку.
5. По накопленным данным решить, нужны ли эксперименты с SQL, пулом или Uvicorn на стенде. Любые изменения PostgreSQL, миграции, сроки удаления и расширение сервера требуют отдельного согласования. До него рабочие параметры оставить без изменений.
