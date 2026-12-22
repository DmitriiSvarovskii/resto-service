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
