# Хранение и перенос данных

Рабочая база «Сверки» — PostgreSQL. С ней напрямую работает только сервис `web`. В типовой конфигурации Docker Compose база доступна в отдельной внутренней сети. Порт 5432 на хост не публикуется.

[Схема таблиц](journal.svg) · [Определение таблиц и индексов](../sverka/schema.sql) · [Порядок восстановления проверок](architecture.md#пауза-и-перезапуск)

## Данные экземпляра

| Том Compose | Содержимое |
|---|---|
| `pgdata` | Данные PostgreSQL 17 |
| `credentials` | Случайный пароль роли приложения, доступный серверу через файл только для чтения |

При первом запуске [подготовка базы](../deploy/postgres/bootstrap.sh) создаёт пароль. [Скрипт инициализации](../deploy/k8s/init-sverka.sh) выдаёт роли `sverka` права на схему приложения. Имена томов по умолчанию начинаются с `sverka-local_`. Команда `docker compose down` сохраняет оба тома. Флаг `--volumes` удалит их вместе с журналом.

Чтобы посмотреть число проверок по состояниям, выполните из корня проекта следующую команду.

```sh
docker compose exec -T db psql -U sverka -d sverka \
  -c 'SELECT state, count(*) FROM job GROUP BY state ORDER BY state'
```

## Резервная копия

Дамп создаётся с согласованного снимка работающей базы. Для сохранения позиции незавершённого задания поставьте его на паузу до снятия копии. Дождитесь состояния «На паузе».

```sh
umask 077
mkdir -p var/backups
backup="var/backups/journal-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T db pg_dump -U postgres -d sverka -Fc --no-acl > "$backup"
docker compose exec -T db pg_restore -l < "$backup"
```

Дамп содержит комментарии и отчёты. Каталог `var/` исключён из Git и контекста сборки образа. Для долгосрочного хранения сохраните копию вне рабочего каталога.

## Восстановление в отдельном экземпляре

Выберите свободное имя проекта Compose и порт. Сначала запустите только базу. При первом обращении `web` создаёт начальные записи, поэтому до окончания восстановления он должен оставаться выключенным. Укажите путь к дампу в `backup`, если перешли в другой терминал.

```sh
export SVERKA_HTTP_PORT=8870
docker compose -p sverka-restored up --wait db
docker compose -p sverka-restored exec -T db pg_restore \
  -U postgres --role=sverka --no-owner --no-privileges --single-transaction \
  -d sverka < "$backup"
docker compose -p sverka-restored up --build --wait
unset SVERKA_HTTP_PORT
```

Проверьте [журнал восстановленного экземпляра](http://127.0.0.1:8870/#events) и [статус подключения](http://127.0.0.1:8870/ready). Основной экземпляр остаётся на своём порту. Остановить восстановленный экземпляр можно командой `docker compose -p sverka-restored down`.

## Однократный импорт SQLite

[Импортёр](../tools/import_sqlite.py) поддерживает журналы 1.0 и 1.1. Перед переносом остановите старое приложение и создайте согласованный снимок SQLite. Для базы в режиме WAL нужен штатный механизм резервного копирования, чтобы учесть изменения из сопутствующего файла.

```sh
mkdir -p var/backups
sqlite3 -readonly var/journal.sqlite3 ".backup 'var/backups/source.sqlite3'"
```

Для журнала в томе Docker сначала скопируйте каталог старого контейнера командой `docker compose cp web:/app/var/. var/legacy/` из его проекта. В команде резервного копирования укажите `var/legacy/journal.sqlite3`. Сохраните старый том до сверки данных.

В следующем примере `sverka-import` — новый проект с пустой базой. Импортёр работает с копией, смонтированной только для чтения.

```sh
docker compose build web
docker compose -p sverka-import up --wait db
docker compose -p sverka-import run --rm -T --no-deps --entrypoint python \
  -v "$PWD/var/backups/source.sqlite3:/tmp/source.sqlite3:ro" \
  web -m tools.import_sqlite /tmp/source.sqlite3
SVERKA_HTTP_PORT=8871 docker compose -p sverka-import up --no-build --wait
```

Импорт выполняется одной транзакцией. Программа проверяет целостность снимка, сравнивает каждое записанное значение с исходным и восстанавливает порядок идентификаторов. При ошибке транзакция откатывается. Перенос в непустой или уже открытый сервером журнал завершается отказом.

В журналах 1.0 отсутствовали профили, поэтому импортёр создаёт начальный реестр и оставляет старые проверки без назначений. Для версии 1.1 сохраняются состояния агентов, назначения, события, замечания, решения и контрольные точки. Сравните число объектов и содержимое отчётов в [новом журнале](http://127.0.0.1:8871/#runs) с исходным экземпляром.
