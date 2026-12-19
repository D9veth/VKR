# Локальный кластер Kubernetes

В пространстве имён `sverka-lab` работают пять сервисов и PostgreSQL 17. При остановке или замене `web` журнал остаётся на томе базы. Внешний адрес не выделяется. Интерфейс открывается через локальный проброс порта.

[Схема компонентов](../../docs/architecture.svg) · [Структура журнала](../../docs/journal.svg) · [Запуск через Docker Compose](../../README.md#запуск)

## Подготовка

Проверено с Docker Desktop, [kind 0.31.0](https://github.com/kubernetes-sigs/kind/releases/tag/v0.31.0), Kubernetes 1.32.11 и kubectl 1.32.2. Команды выполняются из корня репозитория в одном терминале. Для работы с уже развёрнутым кластером нужны только переменные `LAB`, `CFG` и функция `labctl`.

```sh
mkdir -p var
LAB=sverka-study
CFG="$PWD/var/$LAB.conf"
labctl() { kubectl --kubeconfig "$CFG" --context "kind-$LAB" -n sverka-lab "$@"; }

docker compose build web
docker pull postgres:17-alpine
kind create cluster --name "$LAB" --config deploy/k8s/kind.yaml --kubeconfig "$CFG" \
  --image kindest/node:v1.32.11@sha256:5fc52d52a7b9574015299724bd68f183702956aa4a2116ae75a63cb574b35af8 \
  --wait 120s
docker image save -o "var/$LAB.tar" sverka-lab:1.2 postgres:17-alpine
kind load image-archive "var/$LAB.tar" --name "$LAB"
```

## Первый запуск

Пароль роли `sverka` создаётся один раз и передаётся через Secret. [Скрипт инициализации](init-sverka.sh) использует его при создании базы на пустом томе. После первого запуска сохраните Secret вместе с томом. Замена одного только Secret не изменит пароль уже существующей роли.

```sh
labctl apply -f deploy/k8s/namespace.yaml
openssl rand -hex 32 | tr -d '\n' | labctl create secret generic journal-login --from-file=password=/dev/stdin
```

## Развёртывание

```sh
labctl apply -k deploy/k8s
labctl rollout status statefulset/db --timeout=150s
labctl wait --for=condition=available deployment --all --timeout=150s
labctl get pods,svc,pvc
labctl port-forward --address 127.0.0.1 service/web 18890:8765
```

Пока работает последняя команда, доступны [реестр агентов](http://127.0.0.1:18890/#agents), [готовность PostgreSQL](http://127.0.0.1:18890/ready) и [состояние сервисов](http://127.0.0.1:18890/api/health). Ctrl+C останавливает проброс. После замены пода `web` проброс нужно запустить заново.

## Проверка сохранности журнала

1. Выполните серию из 5 000 эпизодов. Затем [приостановите проверку F02](../../docs/platform.md) после восьмого действия. Запишите её идентификатор и остановите проброс порта.
2. Перезапустите базу и сервер приложения, затем увеличьте число реплик сервиса агентов.

```sh
labctl rollout restart statefulset/db
labctl rollout status statefulset/db --timeout=150s
labctl rollout restart deployment/web
labctl rollout status deployment/web --timeout=150s
labctl scale deployment/agents --replicas=2
labctl rollout status deployment/agents --timeout=150s
labctl port-forward --address 127.0.0.1 service/web 18890:8765
```

3. В журнале откройте запись с тем же идентификатором. После возобновления два чтения завершают эпизод. В отчёте должно быть десять действий и 33 потраченные единицы.
4. Сравните поле `result.report.hash` из JSON первой и повторной серий с [контрольной суммой](../../benchmark/README.md#как-получить-те-же-числа). В испытании с одной и двумя репликами значения совпали. Этот опыт проверяет воспроизводимость, для оценки производительности нужны отдельные измерения.

## Границы развёртывания

- `db` — StatefulSet с томом `pgdata-db-0` размером 1 ГиБ в режиме ReadWriteOnce. Требуется стандартный класс хранилища. Для приложения используется роль без прав суперпользователя.
- Один экземпляр `web` управляет очередью. Один `stand` хранит сеансы в памяти. Для этих двух Deployment выбрана стратегия Recreate. Число реплик `agents` не меняет число профилей в реестре.
- Контейнеры работают без привилегий и без токена сервисной учётной записи. [NetworkPolicy](local-network.yaml) оставляет доступ к PostgreSQL только у `web`. Исполнение этих правил зависит от сетевого плагина кластера.
- Образ включает запись пилота. Для эксперимента с файлом весов есть [локальный запуск](../../docs/running.md#локальная-модель).

## Завершение

Кластер остаётся на компьютере после остановки проброса. Удаление одноразового кластера уничтожит его том. Перед удалением сохраните нужные отчёты и резервную копию базы.

```sh
kind delete cluster --name "$LAB" --kubeconfig "$CFG"
```
