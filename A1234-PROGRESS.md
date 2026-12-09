# a12-34 прогресс
- Worktree fix/a12-34 от f28453d8 (запись выпуска -33 + docs). Коммит 1 = ревизия пакета -34 (bump-version.py --package-revision).
- Ранний seed до netifd (P4 #2 серии a1231 = цикл 3095, 10:47; VPN-FLT-046 / 005-011-046). РАЗБОР ПО ЖУРНАЛАМ
  (private/claude-a12-31-install/cycle-logs/nt10-plugp43095.txt, роутер не трогали): журнал начинается с 49 с (кольцо logread);
  netifd уже крутит `wgclient1 (4987): Try again: kyiv.ua.wg.nordhold.net:51820` (низкий pid = старт netifd, START=20), наш сервис
  (START=99) появился лишь в 101 с (RESTART-INTERRUPTED-AUTO-OFF, ROLLED-BACK, Auto off) — ни одной строки WG-SEED. В P4 3091/3101/3117/
  3121 автозапуск GL восстанавливался НАШИМ проходом загрузки (PREP-STOCK-NETWORK-APPLIED ~52 с) ПОСЛЕ WG-SEED-KEPT-STOP — seed успевал.
  В 3095 «Стоп» выполнился полностью до отключения: network.wgclient1.auto уже не '0', netifd поднял wgclient1 сам задолго до нас.
  РЕШЕНИЕ: /etc/init.d/homensai-wgseed (START=18 — до dnsmasq 19 и netifd 20; только boot, start/stop пустые). Оболочка без Lua/Python
  проверяет: кэш /etc/homensai-vpn/wg-endpoint.json есть и в нём wgclientN, у которого `uci -q show network.<if>` = interface без
  auto='0' / disabled='1'; только тогда `lua auto.lua wg-seed-early` (python3 native_switch.py wg-seed-early, если Lua нет). Загрузка
  с Auto (auto='0') или без кэша платит только эту проверку. wg_seed.seed_early (близнецы): член пары WireGuard, netifd_auto (новое в
  backend Lua/Python: uci show + общий разборщик autostart_on), не поднят, валидная запись кэша -> uses+1 (сначала, как seed_boot),
  состояние {seeded, stop, early}, mkdir /tmp/hosts при необходимости, строка hosts; SIGHUP не нужен (dnsmasq ещё не стартовал,
  читает /tmp/hosts при своём старте); строка `WG-SEED-EARLY: <член> <имя> -> <IP> (use N) before netifd at N s`. Контракт
  (resolv.conf/addn-hosts) до dnsmasq проверить нельзя — не проверяется (НЕ ПРОВЕРЕНО на роутере, что GL dnsmasq читает файл при старте).
  Освобождение — как у Stop-seed (UP netifd или WG_SEED_UP_HOLD=60 с после WAN, без kick/restart, сброс uses при handshake на seeded IP).
  НОВОЕ: процесс хотплага 15-homensai-wgseed под Stop ждёт сам (шаг 1 с) до UP или конца удержания — освобождение не зависит от тика
  супервизора (наш сервис в 3095 стартовал на 101 с). own_boot_start под Stop: seed_boot -> 'EARLY' (без строки SKIP, второй use не
  считается); под Auto -> 'EARLY' + флаг stop снят (обычные правила a12-27: kick, restart once), строка `WG-SEED-EARLY: adopted by the
  Auto boot start`. Пакет: build_ipk EXECUTABLE, Makefile chmod, postinst enable (после homensai-vpn enable), prerm disable,
  package-hooks.mk перегенерирован, restore_point PROTECTED (оба). Тесты: py A1234EarlySeedTests 14 + EarlyBootScriptTests 4 (sh со
  стабами uci/lua), lua 14. py311 test_wg_seed 90 OK + 13 связанных модулей 258 OK (skip 1); py39 test_wg_seed+test_package 67 OK,
  test_native_switch 32 OK; lua test_wg_seed 83 OK. Pristine 2 789 576 Б (предел 2 793 472, запас 3 896 Б).
- trace_ring.lua fsync: M.fsync(path) — nixio File:sync на дескрипторе чтения, иначе busybox `sync <файл>` (fsync одного файла;
  busybox >= 1.26, на GL 4.x 1.33.2 по журналу udhcpc); общесистемный `sync` НЕ используется (износ только этим файлом). Порядок как в
  Python: запись .tmp, close, fsync .tmp, rename. Неудачный fsync не отменяет сброс (наблюдательный уровень). Тест lua (порядок, файл
  записан до fsync, сброс без fsync, настоящий fsync на хосте, нет `os.execute('sync')`); test_trace_ring.lua 8 OK, test_shell_quote 5 OK,
  py311 test_trace_ring+test_lua_fast_policy 29 OK. НЕ ПРОВЕРЕНО на роутере: есть ли nixio у GL 4.x MT3000 и отвечает ли `sync FILE`.
- control_lock: единый шаг опроса CONTROL_LOCK_STEP=1 с в обоих близнецах (Python был 0,2 с, Lua 1 с). Выбор 1 с: busybox sleep
  гарантирован только для целых секунд (дробный — опция сборки, на GL не проверена), значит Lua не может надёжно 0,2 с. Lua: число
  итераций = ceil(SECONDS/STEP), `sleep STEP`. Тесты очерёдности на настоящем держателе (отдельный процесс, реальное время, ничего не
  подменяется на весь процесс): ожидающий Python и ожидающий Lua входят не позже одного шага после освобождения; шаг одинаков в
  обоих. py311 и py39 test_control_lock_timeout 8/8 OK (lua-набор внутри).
- Данные координатора с роутера (-33, серия a1233, не мой замер): P4 WG-SEED-KEPT-STOP сработал, uses сброшен при UP 75,6 с; P3 DNS
  60 с 5,0 % (было 61–66 %), OWN-CARRY-DNS-HANDED на 95 с, STALL не было. Поступил раздел плана «Из установки -33» (3 пункта) — после
  текущих.
- Коды (база ошибок): по указанию координатора ветка vpn/a12-34 от origin/main 54dc1aa (слияние vpn/a12-33 + Rent 1.4.0), worktree
  C:/homensai/wt/errdb-a1234, коммит a6d98ac (НЕ опубликован): VPN-SET-102 WG-SEED-KEPT-STOP (005-005-102, info) и VPN-SET-103
  WG-SEED-EARLY (005-005-103, info), RU/UK/EN/DE (UK/DE translation-draft), since 1.4.0, related VPN-SET-097; CHANGELOG 1.4.0,
  gen_constants; validate 0 ошибок (1433 кода, VPN 1122), pytest 78 passed 1 skipped. Пересечений с Rent нет (только SET.json VPN).
  Продукт: vendor/errors перезакреплён (build_dist -> scripts/vendor_errors.py --commit a6d98ac, версия 1.4.0), errdb.txt 26 709 Б,
  строки Помощи RU/EN (error_rows_extra.inc.js), help246.js, ERROR_CODES.md (sync-documentation), release notes RU+EN. Статус
  seed_early 'NOT-AUTOSTART' переименован в 'WG-SEED-NOT-AUTOSTART' (покрытие кодов UI: семейство WG-SEED-*). UI node 157/157
  (запуск из корня репозитория), test_errdb OK.
- Из установки -33, TRACE-DUMPED «failure» ×2 (19:24:47, 19:25:53 по Берлину = 18:24:47/18:25:53 UTC). РАЗБОР: в
  private/claude-a12-33-install/trace-files-20261115T1940.txt только головы файлов (~10 строк каждого), строки, давшей «failure»,
  там нет — какой канал и код, по имеющимся данным установить нельзя (НЕ ПРОВЕРЕНО). По коду: (1) «дубль» содержимого — свойство
  формата: сброс = новейшие <=64 КиБ ВСЕГО кольца (2 x 300 строк с загрузки, проходы ~10 с), поэтому два сброса начинаются одними
  строками (18:19:42…); (2) событий было два: интервал 66 с > DUMP_GAP 60 с, т.е. два разных перехода «нет кода -> код» у какого-то
  канала; (3) это было при «Стоп» (P4, до Старта владельца): каналами управлял GL (OpenVPN весь кусок VPN-001, WireGuard поднялся в
  18:20:47). Под «Стоп» мигающий канал GL давал бы сброс до 64 КиБ на флеш каждые 60 с (износ). ИСПРАВЛЕНИЕ (близнецы): «failure»
  засчитывается только при включённом Auto (запрос этого прохода, иначе последний известный); Watch.detail — упавшие каналы (до 3,
  сортировка), строка `TRACE-DUMPED: failure <файл> <байт> B (<строк> lines) after <канал> <код>, ...` (DETAIL_MAX 160); прочие
  события — прежняя строка. Помощь RU/EN (строка TRACE-DUMPED дополнена), release notes. Тесты py+lua; py311/py39 test_trace_ring 8 OK,
  lua 9 OK, py311 test_agent_ping/speed_integration OK, UI test_error_coverage OK.
- Из установки -33, первый Старт отказал. РАЗБОР по private/claude-a12-33-install/install-run.log (timeline): установка 21,4 с;
  Старт стенда 22,3 с -> 25,4 с STARTING с блокерами VENDOR-WORKER-BUSY+VENDOR-SETTLING -> 28,5 с ARMED/PAIR-WAITING-VENDOR [BUSY] (это
  уже штатное ожидание TRANSIENT_START 90 с) -> 31,6 с повтор begin() получил VENDOR-WORKER-QUIET-UNVERIFIED, которого НЕТ в
  TRANSIENT_START -> fail_request, FAILED/BLOCKED, запрос off -> 56,2 с START-RETRY стенда принят -> RUNNING 65,6 с. ИСПРАВЛЕНИЕ
  (близнецы pair_auto.py / lua/pair.lua): VENDOR-WORKER-QUIET-UNVERIFIED добавлен в TRANSIENT_START (он уже был в ABORT_REFUND_CODES):
  внутри TRANSIENT_START_SECONDS=90 от запроса Старт остаётся в очереди (ARMED, PAIR-WAITING-VENDOR, блокер с кодом), потом отказ
  как раньше. Новых кодов не нужно (PAIR-WAITING-VENDOR и код блокера уже в базе). Ожидание затихания перед первым Стартом НЕ
  удлинялось. Тесты: py test_failure_matrix (новый a1234 + обновлён набор кодов) и lua test_auto_pair (очередь внутри 90 с, отказ
  после); py311/py39 test_failure_matrix+test_boot_held 116 OK; lua test_auto_pair 9 OK. НЕ ПРОВЕРЕНО на роутере.
- Стенд (вложенный агент [Sonnet] worker, только файлы ПК, роутер не трогался, ничего не запускалось): private/claude-a12-34-install:
  lan_report_a1234.py (прежние поля 588/588 совпали на a1231/a1232/a1233; новые wg_class/wg_class_why/wg_first_ok_s/... ; порог по 52
  циклам a12-28..33: первый OK WG p50 101 с, max 195 с; после первого OK серия провалов WG при OK OpenVPN max 1 -> SRV_NEVER_UP_S 205,
  SRV_DROP_ROWS 2; старое правило «>=3» отмечало обычный поздний подъём: a1233 2 цикла, a1232 12; по новому server-fault 0, wg-late-up
  a1233 2 / a1232 12; цикл без t_plug больше не роняет отчёт); p3_snapshot_a1234.py (плотные снимки только счётчиков CARRY каждые ~3 с
  в окне аптайма 50–100 с, JSONL; WANT 40); plug_a1234.py + start_a1234_plug.ps1 + cycle_log_watch_a1234.py (owner_start ждёт до 300 с,
  пока boot-resume.json WAITING/RUNNING trigger boot и свежий; формат файла на роутере агент не видел — НЕ ПРОВЕРЕНО; серия a1234
  зарегистрирована внутри plug_a1234.py, plugcut/night_runner не менялись); README-A1234-STAND.md; офлайн-тест ожидания 9/9.
  «Розетка не простаивает» — уже сделано в plug_a1233 (deep_phase -> хвостовой цикл), перенесено в plug_a1234.
- Итог целевых тестов на 1e9c1e07: py311 и py39 — по 434 теста из 22 модулей (wg_seed, trace_ring, control_lock_timeout,
  failure_matrix, boot_held, package*, integrity_faults, config_mode, uninstall_leftovers, restore_*, sdk_staging, native_switch,
  errdb, lua_auto_service, agent_*_integration) OK (skip 1 / 2); qa test_version_current 11 OK (py311); lua 132/132 (без
  arg-driven test_experiment_plan); UI node 157/157. Pristine 2 792 171 Б, предел 2 801 664 Б (запас 9 493 Б). Общий CI не запускал.
- МЕСТО ДЛЯ ИТОГОВ СЕРИИ -33 (пункт плана «По итогам серии розетки на -33») — заполнить после серии: провал DNS в P3, сброс uses
  WG-seed в P4, OWN-CARRY-DNS-HANDED/STALL, правило -o br-lan в HOMENSAI_CARRY_OUT на GL 4.11, sport 5354 в filter OUTPUT.
