<!-- doc-role: current-technical -->
# Серверный CI в Gitea (ограниченный, офлайн)

Пуши и pull request в `main` и `integ/**` локального Gitea запускают те же офлайн-проверки, что и
`scripts/offline-ci.ps1`, матрицу Python 3.9.15 + Lua (`qa/run_offline_ci.py --runtime-only`), и дают статус
`CI / offline-ci (push)` / `CI / offline-ci (pull_request)`.
Матрица Python 3.11 (Node/UI, TLC) остаётся в локальном скрипте: нужен образ 1,85 ГБ.

## Состав

| Файл | Роль |
| --- | --- |
| `.gitea/workflows/ci.yml` | Одна задача `offline-ci`, метка `offline-py39`, `contents: read`, 30 мин, один шаг `python3 /opt/ci/ci-job.py`. Без `uses:` и секретов. |
| `scripts/gitea-ci/ci-job.py` | Доверенный вход, зашит в образ раннера: берёт архив точного коммита через API Gitea токеном задачи, отвергает симлинки и выходы за каталог, пишет манифест, запускает `qa/run_offline_ci.py --runtime-only` без токена, проверяет квитанцию (одна `CI-RECEIPT`, PASS, тот же SHA). |
| `scripts/gitea-ci/Dockerfile.runner`, `config.yaml` | `act_runner` 0.2.13 поверх закреплённого `homensai-vpn-python39:local`; пользователь 10001; режим host (без контейнеров заданий). |
| `scripts/gitea-ci/runner.sh` | `build`, `network`, `register`, `start`, `stop`, `status`, `remove`, `teardown`. |
| `tools/tests/test_gitea_ci.py` | Форма workflow, совпадение аргументов с Windows-скриптом, ограничения раннера, разбор архива и квитанции. |

Gitea 28.0.0 (проверено через `/api/v1/version`) поддерживает `.gitea/workflows` и `act_runner`.

## Изоляция (почему без privileged)

* Метка `offline-py39:host`: задача идёт внутри самого контейнера раннера, поэтому не нужны ни сокет Docker, ни
  `--privileged`/Docker-in-Docker. Контейнер: только чтение, `--cap-drop=ALL`, `no-new-privileges`, UID 10001,
  1 ГиБ ОЗУ, 2 CPU, 256 процессов, tmpfs 512 МиБ.
* Сеть `homensai-ci-net` с `--internal` (нет Интернета, хоста, LAN, маршрута к роутерам); подключён только `local-gitea`.
* Секретов нет: у раннера только свой файл регистрации в томе; токен задачи привязан к репозиторию и в тесты не передаётся;
  workflow не умеет публиковать, ставить теги, делать релизы и ходить на GitHub.
* Остаточный риск (честно): PR может изменить workflow, а задача идёт внутри контейнера раннера, значит враждебный PR может
  подделать зелёную проверку. Меры: в защите веток **шаблоны защищённых файлов** `.gitea/**;scripts/gitea-ci/**;qa/run_offline_ci.py`
  требуют одобрения владельца, плюс ручное одобрение запусков от чужих авторов. Сейчас пушит только владелец.
  Для релиза по-прежнему нужна локальная квитанция `scripts/offline-ci.ps1`; серверный CI это дополнительный барьер.

## Запуск / остановка

    scripts/gitea-ci/runner.sh build      # только локальные образы (python39 + act_runner скачан один раз)
    scripts/gitea-ci/runner.sh network    # внутренняя сеть, подключает local-gitea
    scripts/gitea-ci/runner.sh register   # токен из `gitea actions generate-runner-token`, область = этот репозиторий
    scripts/gitea-ci/runner.sh start
    scripts/gitea-ci/runner.sh status
    scripts/gitea-ci/runner.sh teardown   # убирает раннер, том, сеть (полностью обратимо)

## Шаги владельца в веб-интерфейсе Gitea (нужен ваш админ-вход; агент не делает)

1. Настройки репозитория > Дополнительно: убедитесь, что «Actions» включён. Раннер виден в Настройки > Actions > Раннеры как свободный.
2. Настройки > Ветки > правило для `main` и `integ/*`: включить «Проверка статуса», добавить `CI / offline-ci (pull_request)`
   (сначала один запуск, чтобы имя стало видно), требовать pull request, запретить force-push, добавить защищённые файлы
   `.gitea/**;scripts/gitea-ci/**;qa/run_offline_ci.py`.
3. Проверка: заведомо падающий тест в PR блокирует слияние; новый коммит сбрасывает старую зелёную.

Не покрыто: сборка на соответствующем SDK, устройство, LAN, IPv6, суточный прогон. Матрица Python 3.11 и TLC остаются локальными.

## Проверено 08.11.2026

Пуш в пробную ветку `integ/**` запустил задачу; раннер прогнал матрицу и сообщил о провале (21 падающий тест, они
одинаково воспроизводятся в каноническом офлайн-контейнере, то есть раннер - верный двойник). Успешный прогон не
показан. Полный прогон занимает около 15 минут на загруженной машине; раннер берёт одну задачу за раз.
Если контейнер раннера остановлен: `docker start homensai-gitea-ci-runner`.
