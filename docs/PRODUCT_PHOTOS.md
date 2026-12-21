# Фотографии блюд

## API и хранение

Администратор передаёт один файл в теле POST /api/v1/admin/product-photos с Content-Type application/octet-stream, сессией панели и X-CSRF-Token. Ответ 201 содержит photo_token. Сервер ограничивает поток 20 МиБ и 90 секундами. Остальные маршруты сохраняют лимит 128 КиБ. На процесс допускается одна операция приёма и сжатия. Проверяется декодированное содержимое, имя файла не используется.

Статические JPEG, PNG и WebP до 50 млн пикселей проходят коррекцию EXIF, преобразование ICC в sRGB при поддерживаемом профиле и уменьшение с сохранением пропорций до 1920 × 1920. Результат — WebP без исходных метаданных, качество 82, метод 6. HEIC/HEIF в текущих зависимостях не поддерживается.

Подготовленный файл находится в MEDIA_ROOT/.pending/<restaurant>/<admin>/. POST /api/v1/admin/products и PATCH /api/v1/admin/products/{id} принимают photo_token вместо image_url. После валидации полей и переводов под блокировкой ресторана сервер перемещает файл в products/<restaurant>/<product>/<uuid>.webp и записывает относительный путь /media/products/… в image_url. Повторно использовать токен нельзя. Удаление — PATCH с {"image_url":null}. Прежний локальный файл удаляется после commit и проверки ссылок. Удаление ограничено каталогом конкретного блюда. Внешние URL не скачиваются и не удаляются.

При неудаче commit сервер проверяет ссылку на новый файл после rollback. Если проверка невозможна, файл остаётся на диске. Разрыв между загрузкой и сохранением может оставить подготовленный файл. Не удаляйте опубликованные изображения по возрасту. Архивируйте БД и products совместно.

## Production

Пример для сервиса с пользователем resto и группы Nginx www-data. Замените их фактическими значениями. Каталог не должен быть внутри проекта или dist. Все процессы API должны использовать один постоянный диск, включая .pending и products. В окружении backend задайте MEDIA_ROOT=/var/lib/resto-service/media. Для systemd при ограничениях записи разрешите этот путь через ReadWritePaths. Подкаталоги products должны быть доступны Nginx для обхода. Подойдёт UMask=0027 при наследовании группы www-data от setgid-каталога.

~~~sh
sudo install -d -o resto -g www-data -m 2750 /var/lib/resto-service/media
sudo install -d -o resto -g www-data -m 2750 /var/lib/resto-service/media/products
sudo install -d -o resto -g www-data -m 0700 /var/lib/resto-service/media/.pending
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

Настройте ежедневную очистку только неподтверждённых загрузок. Например, строка в /etc/cron.d/resto-photos при запуске от пользователя resto:

~~~cron
17 3 * * * resto find /var/lib/resto-service/media/.pending -type f -mmin +1440 -delete
~~~

## Проверка

В development API раздаёт /media/products напрямую, оба Vite проксируют этот путь на тот же адрес, что /api. Для общего локального backend на порту 8001 запустите панель с ADMIN_API_TARGET=http://127.0.0.1:8001. По умолчанию хранилище в ~/.local/share/resto-service/media.

Проверьте создание, отмену несохранённой замены, замену после сохранения, удаление, старый внешний URL и сохранение блюда без затрагивания фото. Смена URL должна сбрасывать кеш изображения. Проверьте отклонение ошибочного формата, файла больше лимита, загрузки без сессии и без CSRF. После обновления frontend прежние файлы должны открываться.
