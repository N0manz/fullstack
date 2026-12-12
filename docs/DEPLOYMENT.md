# Развёртывание HH Radar

Выбран Linux-сервер с Docker Engine и Docker Compose v2.24.4+.
Приложение остаётся одним Python-приложением: web — Gunicorn и Django,
db — PostgreSQL 17, proxy — Caddy с HTTPS и раздачей файлов.
Это инфраструктурные контейнеры, а не разделение бизнес-логики на сервисы.
Для небольшого учебного стенда достаточно начать с 2 CPU, 2 ГБ RAM и диска 15 ГБ,
далее измерить нагрузку, размер БД и время сбора.

## Подготовка сервера

Установите поддерживаемый Linux и Docker по инструкции поставщика ОС.
Создайте отдельного пользователя для развёртывания, настройте вход по SSH-ключу,
обновления безопасности и резервное копирование. Пользователь приложения внутри
web-контейнера уже имеет UID/GID 10001, не root. Членство в группе docker даёт
широкие права на хосте: выдавайте его только администратору развёртывания.

DNS домена должен указывать на сервер. Откройте SSH и TCP 80/443, при необходимости
UDP 443. Пример для Ubuntu с UFW и стандартным SSH-портом:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 443/udp
sudo ufw enable
```

Прежде чем включать правила, убедитесь, что разрешён фактический порт SSH.
PostgreSQL и Gunicorn не публикуют порты на хост; наружу доступны только порты proxy.
Docker самостоятельно управляет сетевыми правилами, поэтому изоляция БД обеспечена
также отсутствием публикации её порта, а не только UFW.

## Конфигурация и первый запуск

Загрузите исходники в каталог проекта на сервере. Из него:

```bash
cp .env.production.example .env.production
chmod 600 .env.production
python3 -c 'import secrets; print(secrets.token_urlsafe(64))'
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

В `.env.production` укажите собственный `APP_DOMAIN` без схемы и порта,
`DJANGO_SECRET_KEY` из первого запуска и независимый `POSTGRES_PASSWORD` из второго.
Секреты не помещаются в образ и исключены из Git; не меняйте ключ без причины,
иначе существующие сессии перестанут действовать. Права 600 защищают файл на хосте.

```bash
docker compose --env-file .env.production config --quiet
docker compose --env-file .env.production up -d --build --wait --wait-timeout 180
docker compose --env-file .env.production exec web python manage.py createsuperuser
```

Entrypoint выполняет миграции, идемпотентный справочник направлений и collectstatic,
проверяет production-настройки, затем запускает Gunicorn. web ждёт готовности БД,
proxy ждёт готовности web. Парсер при запуске контейнеров не запускается.
Локальная SQLite и её вакансии не удаляются: Docker использует отдельную PostgreSQL.
Чтобы наполнить новый стенд, выполните явный сбор либо перенесите свои вакансии:

```bash
docker compose --env-file .env.production exec web python manage.py sync_hh --max-pages 1
```

Для переноса именно сохранённых публикаций вместо повторного сбора:

```bash
# В локальном проекте с исходной SQLite и активированным .venv:
mkdir -p backups
python manage.py dumpdata vacancies.Direction vacancies.Vacancy --indent 2 > backups/vacancies.json
# Скопируйте этот файл на сервер в backups/vacancies.json, затем:
docker compose --env-file .env.production cp backups/vacancies.json web:/tmp/vacancies.json
docker compose --env-file .env.production exec web python manage.py loaddata /tmp/vacancies.json
```

Этот перенос включает вакансии и их направления, без пользователей, личных планов
и истории запуска. Импорт обновляет совпадающие PK: сначала используйте копию БД.
Пользователь приложения создаётся через createsuperuser или регистрацию на стенде.

## HTTPS и production-настройки

Caddy получает и обновляет сертификат для заданного домена автоматически при
доступных DNS и портах. Для localhost он использует локальный сертификат, не публичный.
TLS завершается на proxy; тот заменяет X-Forwarded-Proto. web доступен только во
внутренней Docker-сети, поэтому разрешено доверие этому заголовку в Django.
При прямом запуске приложения `DJANGO_TRUST_PROXY` по умолчанию выключен.

В Compose жёстко выключен DEBUG, заданы ALLOWED_HOSTS, доверенный origin,
secure cookies, HTTPS redirect и HSTS на час. Поддомены и preload не включены
автоматически: это требует отдельного решения для вашего домена. Поэтому
`check --deploy` может напомнить о HSTS_INCLUDE_SUBDOMAINS и HSTS_PRELOAD.
Эти два предупреждения не мешают запуску; не включайте их для доменов,
чьи поддомены не переведены на HTTPS. Админка использует собственные учётные записи.

У web — файловая система только для чтения, временная запись в /tmp, отдельные
тома статики и изображений, сброшенные capabilities. Статика и медиа раздаются
Caddy, не runserver. Медиа не исполняются сервером и получают CSP sandbox/nosniff;
разрешённые форматы изображений по-прежнему проверяет форма загрузки.
Фото профиля доступны по публичному URL, как и в локальной версии приложения.

Gunicorn имеет два процесса и по четыре потока. Таймаут 240 секунд учитывает
ограниченный по времени ручной сбор. Журнал и блокировка сбора остаются в БД.
Число workers/threads можно менять переменными WEB_WORKERS/WEB_THREADS при прямом
запуске Gunicorn; в Compose для этого добавьте соответствующие environment.

## Мониторинг и управление

```bash
docker compose --env-file .env.production ps
docker compose --env-file .env.production logs --tail=100 web proxy db
docker compose --env-file .env.production exec web python manage.py check --deploy
curl --fail https://ВАШ-ДОМЕН/health/
python3 scripts/check_health.py https://ВАШ-ДОМЕН/health/
```

`/health/` выполняет SELECT 1: HTTP 200 и `{"status":"ok"}` означают готовность,
HTTP 503 — недоступность БД. Подробности подключения не выдаются. Endpoint публичный
и не кешируется. Внутренний probe HTTP освобождён от HTTPS redirect; остальные
страницы требуют HTTPS. healthcheck web выполняется каждые 30 секунд, а БД — 10.
Логи Gunicorn/Django/Caddy идут в stdout/stderr, Docker ограничивает каждый журнал
тремя файлами по 10 МБ. Для внешнего мониторинга укажите `/health/` в системе
проверок вашего сервера; уведомления и внешняя система автоматически не создаются.

`restart: unless-stopped` восстанавливает завершившийся процесс. Статус unhealthy
сам по себе не перезапускает контейнер: проверьте логи и восстановите БД/приложение.
Команды управления:

```bash
docker compose --env-file .env.production restart web
docker compose --env-file .env.production stop
docker compose --env-file .env.production start
```

## Обновление, резервные копии и восстановление

Перед обновлением сохраните БД и изображения вне диска приложения:

```bash
mkdir -p backups
docker compose --env-file .env.production exec -T db pg_dump -U radar -d radar -Fc > backups/radar.dump
docker compose --env-file .env.production exec -T web tar czf - -C /app media > backups/media.tgz
docker compose --env-file .env.production build web
docker compose --env-file .env.production up -d --wait --wait-timeout 180
```

Проверка содержимого резервной копии и команда восстановления в заранее
подготовленную **новую пустую** БД:

```bash
docker compose --env-file .env.production exec -T db pg_restore --list < backups/radar.dump
# Выполнять только для новой целевой БД после настройки её подключения:
docker compose --env-file .env.production exec -T db pg_restore -U radar -d radar --no-owner < backups/radar.dump
docker compose --env-file .env.production exec -T web tar xzf - -C /app < backups/media.tgz
```

Не запускайте восстановление поверх работающей заполненной БД. При откате версии
кода учитывайте совместимость миграций: часто нужен также снимок БД.
Остановка/пересоздание контейнеров сохраняет именованные тома. `down -v` удаляет их;
для обычной остановки эта команда не нужна. Расписание резервного копирования
настраивается администратором сервера, автоматически здесь не устанавливается.

Один сервер и одна БД остаются едиными точками отказа. Это воспроизводимый учебный
деплой с восстановлением процессов и резервными копиями, без обещания высокой
доступности. Для дальнейшего развития: внешняя PostgreSQL с репликой, независимые
резервные копии, несколько web-экземпляров за балансировщиком и внешние оповещения.

## Основные файлы

`Dockerfile`, `.dockerignore`, `compose.yaml`, `.env.production.example`,
`deploy/entrypoint.sh`, `deploy/gunicorn.conf.py`, `deploy/Caddyfile`,
`requirements-production.txt`, `core/views.py`, `scripts/check_health.py`.

Официальные инструкции:

- https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
- https://docs.docker.com/compose/how-tos/startup-order/
- https://caddyserver.com/docs/automatic-https
- https://gunicorn.org/reference/settings/
