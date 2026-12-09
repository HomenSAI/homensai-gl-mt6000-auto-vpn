# A1239-PROGRESS — кандидат 2.1.0-alpha12-39 (агент [Opus high], 16.11.2026)

Поручение координатора ~13:55 (решение владельца 16.11 ~13:50, «собирай»: три пункта, находки аналитика по P4.1/P8/P23 — в -40).
Роутер, MT6000, сеть Windows, main, CI, публикация — НЕ трогались.

## Основа
- fix/a12-39 от записи выпуска -38 `8d13c779` (release: record unsigned alpha12-38, поверх 2864b300) — запись уже была, перебазировать не нужно.
- worktree C:/homensai/wt/a1239.

## Коммиты
1. `25c44dbb` слияние fix/a12-38-scen (3c178f40, 488a7f7a): qa/plug-scenarios/registry.json, +675 строк, поведение продукта не меняется.
2. `6b82f12c` bump-version --package-revision: 2.1.0-alpha12-39 (dashboard251, ui217.css, ленивые *251; старые *250 остаются по истории).
3. `71957256` база ошибок: ERROR-DATABASE bb53d03 (Gitea main = gitea/vpn/plug-versions, 1.7.0), dist собран в отдельном
   detached-worktree C:/homensai/wt/errdb-a1239 (tools/build_dist.py, 5794 файла); scripts/vendor_errors.py --dist … --commit bb53d03d…;
   errdb.txt (router/errdb_build.py), qa/documentation-generated.json. VPN-FLT-054 (005-011-054, PLUG-P4L, P4.2), VPN-FLT-050 (005-011-050,
   PLUG-P8, P8.1) новый текст, VPN-PAIR-350…352 на месте. ERROR_CODES.md/Помощь не меняются (коды теста розетки не коды продукта;
   350…352 внесены в -38). vendor_errors --check 0, sync-documentation --check OK (54+54 тем, 1046 кодов).
4. `a8e7d8fe` OWN_WG_GRACE 8 -> 5 с: pair_own.py:178, lua/pair_own.lua:95; тесты test_a1239_the_wireguard_grace_is_five_seconds (Python)
   и 'a1239: the WireGuard grace is five seconds' (Lua); release notes RU+EN (пункт -39). Разбор p5-analysis/grace.out.txt (77 загрузок
   -28…-36): WG в пределах 4 с после OpenVPN — 48, 5,6–8,8 с — 4, 55–62 с — 25 (там ожидание всё равно кончалось OpenVPN, теперь ~3 с раньше).

## Тесты
- Целевые: test_own_carry + test_errdb — py311 191 OK, py39 191 OK (1 skip); Lua test_own_carry.lua 148 OK.
- Полные (docker, дерево только для чтения, без сети):
  - python311:local — router/tests 3998 OK (27 skip), qa 597 OK (6 skip).
  - python39:night — qa 597 OK (159 skip); router/tests 3998: 1 FAIL test_status_server.Freshness.
    test_monitor_status_is_parsed_once_per_version_and_handed_out_as_a_copy (30 skip). Код status_server в -39 не менялся; отдельно
    5/5 OK на -39 и 5/5 OK на -38 — нестабильность под нагрузкой (прогон 4279 с, параллельно два других контейнера). Первый прогон qa py39
    дал 1 FAIL — совпал с ~1 мин, когда в дереве лежала ошибочная папка сборки «--help» (build_ipk принял --help за путь вывода; удалена);
    повтор qa py39 597 OK.
  - Lua: 133/133 OK (test_experiment_plan.lua — драйвер с аргументами для Python-теста, не самостоятельный набор, как и в -38).
  - node UI (router/tests/test_*ui*.js): 150/150 OK; test_lazy_help_ui.js в этот раз прошёл.

## Пакет
- Сборка в docker (тесты пакета, Linux): homensai-auto-vpn_2.1.0-alpha12-39_all.ipk 2 840 349 Б, sha256 afe3f459…919c8e,
  data_tar 63d28ce6…, control_tar 51dbcedd… (-38: 2 840 084 Б, +265 Б). Сборка на Windows дала 2 840 215 Б (другие концы строк рабочей
  копии) — не в счёт. Запись выпуска — CI/record_release координатора.

## Готовность
- Готово к CI. Роутер, MT6000, сеть Windows, main не трогались; не опубликовано; CI не запускался.
