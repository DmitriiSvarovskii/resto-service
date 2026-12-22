# Фотографии блюд

## API и хранение

Администратор передаёт один файл в теле POST /api/v1/admin/product-photos с Content-Type application/octet-stream, сессией панели и X-CSRF-Token. Ответ 201 содержит photo_token. Сервер ограничивает поток 20 МиБ и 90 секундами. Остальные маршруты сохраняют лимит 128 КиБ. На процесс допускается одна операция приёма и сжатия. Проверяется декодированное содержимое, имя файла не используется.

Статические JPEG, PNG и WebP до 50 млн пикселей проходят коррекцию EXIF, преобразование ICC в sRGB при поддерживаемом профиле и уменьшение с сохранением пропорций до 1920 × 1920. Результат — WebP без исходных метаданных, качество 82, метод 6. HEIC/HEIF в текущих зависимостях не поддерживается.

Подготовленный файл находится в MEDIA_ROOT/.pending/<restaurant>/<admin>/. POST /api/v1/admin/products и PATCH /api/v1/admin/products/{id} принимают photo_token вместо image_url. После валидации полей и переводов под блокировкой ресторана сервер перемещает файл в products/<restaurant>/<product>/<uuid>.webp и записывает относительный путь /media/products/… в image_url. Повторно использовать токен нельзя. Удаление — PATCH с {"image_url":null}. Прежний локальный файл удаляется после commit и проверки ссылок. Удаление ограничено каталогом конкретного блюда. Внешние URL не скачиваются и не удаляются.

При неудаче commit сервер проверяет ссылку на новый файл после rollback. Если проверка невозможна, файл остаётся на диске. Разрыв между загрузкой и сохранением может оставить подготовленный файл. Не удаляйте опубликованные изображения по возрасту. Архивируйте БД и products совместно.

## Production

Backend работает от resto-service с UMask=0077, Nginx — от www-data. Маску не меняйте. Процесс backend должен входить в группу www-data для установки setgid и смены группы файла. Если нужно, добавьте SupplementaryGroups=www-data в секцию [Service] и перезапустите сервис после daemon-reload. Каталог не должен быть внутри проекта или dist. Все процессы API должны использовать один постоянный диск, включая .pending и products. В окружении backend задайте MEDIA_ROOT=/var/lib/resto-service/media. Для systemd при ограничениях записи разрешите этот путь через ReadWritePaths. При публикации backend явно задаёт 2750 для products, каталога ресторана и каталога блюда по порядку. Дочерние каталоги наследуют группу www-data. Перенос файла не меняет группу автоматически, поэтому перед атомарным переименованием backend берёт группу конечного каталога и выставляет 0640. Каталог .pending остаётся приватным (0700).

~~~sh
sudo install -d -o resto-service -g www-data -m 2750 /var/lib/resto-service/media
sudo install -d -o resto-service -g www-data -m 2750 /var/lib/resto-service/media/products
sudo install -d -o resto-service -g www-data -m 0700 /var/lib/resto-service/media/.pending
sudo chmod 00700 /var/lib/resto-service/media/.pending
~~~

Для уже загруженных фото один раз восстановите группу и права в выделенном дереве products. Сначала проверьте путь к MEDIA_ROOT. Корень media и products должны принадлежать resto-service:www-data. Нужен доступ на проход через все родительские каталоги.

~~~sh
photos=/var/lib/resto-service/media/products
sudo find "$photos" -type d -exec chgrp www-data {} + -exec chmod 2750 {} +
sudo find "$photos" -type f -name '*.webp' -exec chgrp www-data {} + -exec chmod 0640 {} +
~~~

После загрузки нового блюда проверьте права и чтение от имени Nginx, подставив путь к файлу.

~~~sh
file=/var/lib/resto-service/media/products/RESTAURANT_ID/PRODUCT_ID/PHOTO.webp
namei -l "$file"
sudo -u www-data test -r "$file" && echo OK
~~~

В server панели и Mini App добавьте раздачу опубликованных файлов. Не публикуйте MEDIA_ROOT целиком. При разных доменах оба должны обслуживать один путь. Если настроена CSP, для предпросмотра в панели добавьте blob: в img-src, сохраните 'self' и разрешённые внешние источники.

~~~nginx
location ^~ /media/products/ {
    alias /var/lib/resto-service/media/products/;
    autoindex off;
    types { image/webp webp; }
    expires 30d;
    limit_except GET { deny all; }
}
~~~

На домене панели задайте точный location. Скопируйте proxy_pass без изменения URI, заголовки, ограничения доступа и параметры доверенного прокси из действующего /api/. Ниже пример для локального upstream.

~~~nginx
location = /api/v1/admin/product-photos {
    client_max_body_size 20m;
    client_body_timeout 90s;
    proxy_read_timeout 120s;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_pass http://127.0.0.1:8000;
}
~~~

Настройте ежедневную очистку только неподтверждённых загрузок. Например, строка в /etc/cron.d/resto-photos при запуске от пользователя resto-service:

~~~cron
17 3 * * * resto-service find /var/lib/resto-service/media/.pending -type f -mmin +1440 -delete
~~~

## Проверка

В development API раздаёт /media/products напрямую, оба Vite проксируют этот путь на тот же адрес, что /api. Для общего локального backend на порту 8001 запустите панель с ADMIN_API_TARGET=http://127.0.0.1:8001. По умолчанию хранилище в ~/.local/share/resto-service/media.

Проверьте создание, отмену несохранённой замены, замену после сохранения, удаление, старый внешний URL и сохранение блюда без затрагивания фото. Смена URL должна сбрасывать кеш изображения. Проверьте отклонение ошибочного формата, файла больше лимита, загрузки без сессии и без CSRF. После обновления frontend прежние файлы должны открываться.

## Рассылки

Временная загрузка использует тот же POST /product-photos и закрытый .pending. После сохранения WebP помещается в MEDIA_ROOT/broadcasts/<restaurant>/<broadcast>/<uuid>.webp. Публичный alias для broadcasts не нужен. Предпросмотр обслуживает административный API с проверкой cookie. Для родительского каталога используйте sudo install -d -o resto-service -g www-data -m 2750 /var/lib/resto-service/media/broadcasts при стандартном MEDIA_ROOT. Дочерние каталоги 2750, файлы 0640, UMask=0077. При замене и удалении прежнее фото удаляется после фиксации транзакции. Воркер читает WebP с диска, формирует JPEG в памяти и загружает через sendPhoto. Резервируйте broadcasts совместно с БД.

## 15.6 · Публикация миниатюр и обновление архива

Файл из image_url остаётся основной фотографией до 1920 px по длинной стороне. При загрузке в том же потоке обработки Pillow создаёт две версии из нормализованных пикселей до повторного декодирования. Для списка панели и корзины используется суффикс -256.webp, для двухколоночного каталога Mini App — -672.webp (224 CSS px при DPR 3). Уменьшение пропорциональное, LANCZOS, WebP quality 88, method 4. Для маленького исходника или более тяжёлого результата под дополнительным именем сохраняются исходные байты. В редакторе и подробной карточке используется основной файл.

Общий маршрут загрузки готовит варианты в .pending до блокировки ресторана. При сохранении блюда выполняется переименование на том же диске с наследованием группы и правами 0640. Для рассылки временные варианты удаляются. После проверки ссылок очистка заменённого фото включает оба суффикса. Незавершённые загрузки покрывает прежняя очистка .pending. Старые токены без вариантов допустимы. При ошибке миниатюры интерфейс один раз обращается к основному URL. Внешние URL не модифицируются. Не направляйте отсутствующие WebP на index.html.

### Архив продуктов

Из корня проекта укажите абсолютный путь к Python окружения backend и реальный MEDIA_ROOT. Нужен доступ сервисного пользователя к каталогу проекта, окружению, группе www-data и записи в products. Не запускайте обработку от root. Используйте файловую систему с поддержкой жёстких ссылок. До записи сделайте резервную копию и проверьте место. Начните с небольшой выборки, в часы низкой нагрузки, одним процессом.

~~~sh
PYTHON="$PWD/.venv/bin/python"
MEDIA=/var/lib/resto-service/media
df -h "$MEDIA"
sudo -u resto-service "$PYTHON" -m scripts.product_thumbnails --media-root "$MEDIA"
sudo -u resto-service nice -n 15 "$PYTHON" -m scripts.product_thumbnails --media-root "$MEDIA" --apply --limit 10
du -sh "$MEDIA/products"
~~~

Первый проход без --apply читает и декодирует оригиналы и варианты WebP, считает отсутствующие (missing) и повреждённые (invalid). Выполнять вне пика. Верхняя оценка добавочного места — два таких объёма плюс служебные блоки ФС. Сравните written_bytes и original_bytes пробной партии, проверьте права, цвет, резкость и прозрачность. Затем продолжите партиями --limit 100 или без лимита при достаточном запасе.

~~~sh
sudo -u resto-service nice -n 15 "$PYTHON" -m scripts.product_thumbnails --media-root "$MEDIA" --apply
sudo -u resto-service "$PYTHON" -m scripts.product_thumbnails --media-root "$MEDIA"
~~~

Скрипт обрабатывает только products/<UUID>/<UUID>/<32 hex>.webp последовательно, без БД и сети. Он не следует по символьным ссылкам в дереве, по умолчанию сохраняет существующие варианты, публикует закрытый временный файл атомарно и проверяет сохранность исходного inode. Удаление исходников отсутствует. Ошибки видны по errors и ненулевому коду завершения. Повторный проход должен показать candidates=0 при отсутствии новых загрузок и ошибок. После резервного копирования и остановки редактирования фото добавить к --apply параметр --repair для атомарной замены повреждённых вариантов. Здоровые файлы сохраняются, включая побайтовые копии оригинала. Нечитаемые, связанные и чрезмерно большие файлы требуют ручной проверки. Проверить повторным проходом без записи и запросом через Nginx. До завершения обработки старые изображения могут давать дополнительный 404 перед загрузкой оригинала.

### Nginx

В репозитории есть пример alias выше. Фактическую конфигурацию обоих доменов сверить вручную. Ниже фрагменты для объединения с действующими директивами. Проверить наследование заголовков безопасности, реальные root и пути Vite. Не создавать второй location с тем же путём. Для media/products можно оставить expires 30d. Не кешировать ошибки, приватные фотографии и авторизованные API в общем кеше.

~~~nginx
# http или server, если сжатие ещё не задано
gzip on;
gzip_vary on;
gzip_min_length 1024;
gzip_comp_level 3;
gzip_types text/css text/javascript application/javascript application/json image/svg+xml;

# server с root соответствующего dist, только для хешированных сборочных файлов
location ^~ /assets/ {
    try_files $uri =404;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
location = /index.html {
    add_header Cache-Control "no-cache";
}
~~~

При add_header в location повторить действующие защитные заголовки из родительского блока, если они перестают наследоваться. Для чувствительных ответов с отражением пользовательского ввода отдельно оценить допустимость сжатия, при необходимости оставить gzip только для статики. WebP и WOFF2 не включать в gzip_types. Сохранять предыдущие хешированные файлы на время обновления открытых сессий. Сначала публиковать новые чанки, затем HTML. Проверить отдачу HTML и при прямом открытии маршрутов SPA.

~~~sh
sudo nginx -t
# Только после проверки конфигурации и согласованного обновления
sudo systemctl reload nginx
curl -fsS -D - -o /dev/null -H 'Accept-Encoding: gzip' "$ASSET"
curl -fsS -D - -o /dev/null -H 'Accept-Encoding: gzip' -H 'Accept-Language: ru' "$BASE/api/v1/menu"
curl -fsSI "$BASE/index.html"
curl -fsSI "$PHOTO"
~~~

BASE — адрес приложения без завершающего слеша, ASSET — фактический URL JS или CSS из Network, PHOTO — публичный URL варианта. Проверить Content-Encoding, Cache-Control, Vary по кодированию и сохранение Vary по языку API. Сравнить CPU при обычной нагрузке до и после изменения.
