# a12-33 прогресс
- Worktree fix/a12-33 от 3d593dba (запись выпуска -32). Коммит 1 = ревизия пакета -33 (bump-version.py --package-revision).
- 2a79d290 N1/N2 (патч разбора, `git apply --check` чисто): ::ffff:a.b.c.d проверяется как IPv4 (Python+Lua, тесты py+lua);
  emergency close-journal видит hv_core daemon|standby. py311/py39 test_server_endpoint, test_lua_server_endpoint OK.
- 4c70697d R2: rpc_throttle.RUNTIME из HOMENSAI_RUNTIME (тест reload во временном каталоге). py311/py39 OK.
- a04008fe R4: часовой пояс: UCI system.zoneinfo (правило из LuCI tzdata.lua) -> system.timezone -> /etc/TZ -> Берлин.
  init.d (homensai_router_tz, тот же порядок; проверено вручную в контейнере с поддельным uci), Python timezone_compat, Lua
  monitor_io; общая таблица случаев test_router_tz.py / lua (19 случаев Lua).
- 0179e1d3 R12: auto-control.lock ждётся не дольше CONTROL_LOCK_SECONDS=120 (= OWNER_WAITING_SECONDS; самый долгий
  кооперативный держатель — проверка полосы 60 с): Lua flock -xn раз в секунду, Python LOCK_NB; иначе CONTROL-LOCK-TIMEOUT
  (новый код). Тест Lua против настоящего держателя Python. test_hv_core/monitor_io/auto_pair.lua OK.
- c71f9d11 N6: проверено — старые dashboardNNN.js, uiNNN.css, ленивые модули прошлых ревизий и NOT_SHIPPED (candidate_runtime,
  configuration_migrations, cascade_*) в пакет НЕ попадают; модулей-сирот нет. Закреплено тестом test_package_no_stale_files.py.
- e1d27584 N5: README RU/EN, START-HERE, CHANGELOG — текущая 2.1.0-alpha12 (пакет -33). Рекомендация stable в START-HERE п.1
  (2.0.0-beta1) не менялась — это решение владельца.
- af12bef4 N3: INTEGRITY-UNVERIFIED (нет манифеста и эталона) -> серая лампа «Файлы не проверены — Переустановите пакет…» с
  кодом; Auto не блокируется (mode normal; тесты Python/Lua integrity_blocker, UI test_install_reason_ui.js).
- ОТКРЫТО: регистрация новых кодов в базе (CONTROL-LOCK-TIMEOUT и дальнейшие) — пакетом в конце; до этого
  test_error_coverage_ui.js красный.
- Реальное отключение питания 15.11 (12:19–12:29 Берлин = 11:19–11:29 UTC; серия a1231, не a1232: журнал
  private/claude-a12-31-install/plug-state-a1231-20261115T101527Z/journal.jsonl, evidence nt10-ownstart3114/3115.json).
  РАЗБОР (по данным, роутер не трогали): цикл 3113 cut-primary -> резерв удерживается (COMMITTED), затем роутер недоступен
  11:19–11:31 (реальная потеря питания), доступен 11:31:54. boot_resume: попытка 3 в 11:30:00 — TRANSACTION-IN-PROGRESS
  (восстановление супервизора), попытка 5 в 11:30:10 — WAITING/AGENT-START (Старт передан agent.py: HELD + код внешнего
  изменения -> release_session в Python). Стенд в 11:32:16 нажал Старт -> отказ TRANSACTION-IN-PROGRESS; второй Старт стенда
  (отправлен ~11:33:26 после ожидания «settled») получил ответ accepted=true, **already_requested=true** — намерение Auto уже было
  включено тем же ревизионным номером, т.е. его поставил сам boot_resume (через agent.py). Итог в статусе: boot_resume RESUMED,
  trigger=boot, 11:34:01, attempts 18; COMMITTED/BOOT-RESERVE-ADOPTED -> возврат на основной -> OBSERVING 11:35:51.
  ВЫВОД: Auto вернулся сам (правило 31.10 выполнено); «Auto выкл» — вывод стенда по статусу, где requested off / pair STOPPING /
  SERVICE-STOPPED и строка boot_resume (attempts 5, время 11:30:10) не обновлялась >= 128 с при попытках каждые 15 с — статус
  (проход монитора) был устаревшим в первые минуты после загрузки. Причину задержки прохода по имеющимся данным установить
  нельзя (журнал роутера той загрузки не сохранён) — НЕ ПРОВЕРЕНО. Исправлений boot_resume не потребовалось; добавлен
  регрессионный тест (Lua+Python): резерв удерживается при отключении -> отказ, затем agent.py несколько минут -> RESUMED без
  Старта владельца, строка boot-resume.json обновляется на каждой попытке. Совет стенду (вне пакета): не нажимать Старт, пока
  /var/run/homensai-vpn/boot-resume.json = WAITING (trigger boot), читать файл напрямую, а не status.json.
- WG-seed под «Стоп» (wg_seed.py / lua/wg_seed.lua, близнецы): (1) handshake пира на seeded IP с тем же ключом и портом сбрасывает
  uses=0 у совпадающей записи кэша (ветка HANDSHAKE в _decide и UP в _stop_pass; RELEASED, UP без handshake, другой адрес/ключ — не
  сбрасывают; запись, переписанная refresh на другой адрес, не трогается); строка журнала получает хвост «, uses reset».
  (2) seed_boot под «Стоп»: любой исход кроме SEEDED (и OFF — опция выключена, молчит) пишет ОДНУ строку
  `WG-SEED-KEPT-STOP-SKIP: <статус> (<участник> <причина>, ...) at N s`, причины: missing, uses, expired, profile, invalid, UP.
  Тесты (py 8 новых, lua 8 новых): P4→P1→P4→P1→P4 — SEEDED в каждой загрузке, uses после каждой 0; uses=3 -> SKIP uses;
  все участники подняты -> SKIP UP; RELEASED -> без сброса. py311/py39 test_wg_seed 72 OK, lua 69 OK.
- H2 (почему refresh при включённом Auto не обновил кэш) — ВЫВОД ПО КОДУ И ЖУРНАЛАМ a1231/a1232 (cycle-logs): refresh пишет кэш
  только если «живой адрес пира есть в свежем DNS-ответе» и handshake свежий. Строки WG-SEED-CACHE (успешный refresh) есть
  только в загрузках БЕЗ seed (10:22, 11:17, 11:36, 12:38, 13:47 Берлин) и каждый раз с НОВЫМ адресом пула NordVPN
  (187.40.16.1 -> .235 -> .146 -> .129 -> .19); в загрузках с seed (HANDSHAKE 10:40, 10:54, 11:38, 11:49, 13:00, 13:16) — ни
  одной: пир весь сеанс остаётся на кэшированном адресе, а DNS отвечает другими адресами пула -> условие не выполняется во
  всех 5 попытках -> uses не сбрасывается и после 3 загрузок с seed запись исчерпана. Гипотезы «прыжок часов NTP» и
  «tunnel_up ложен» этим не нужны; «сессия GL» не подтверждается. Оговорка: сами DNS-ответы в журнал не пишутся — прямого
  доказательства нет (НЕ ПРОВЕРЕНО на роутере). Исправление (1) закрывает это: handshake на seeded IP — проверка адреса.
- DNS собственного carry (own_carry / pair_own / backend, близнецы Python+Lua):
  * Разбор p3-snapshots a1231 (P3 3119, снимки 101/110/121/136 с): счётчики DNAT udp->:5354 и accept HOMENSAI_CARRY_IN растут
    одинаково (91/93 -> 109/111) — вопросы ДОХОДЯТ до нашего кэша, H1a («теряются между DNAT и :5354») опровергнута. Счётчика
    ответов не было, поэтому H1b (ответ уходит не через br-lan / кэш не отвечает) по снимкам проверить нельзя. Провал на стенде
    11:56:59–11:57:34 UTC совпадает с carry на wgclient1 после перезапуска dnsmasq GL (12:57:08 по роутеру) и кончается переездом
    carry на OpenVPN / снятием.
  * Новое: счётчик ответов кэша HOMENSAI_CARRY_OUT (filter OUTPUT, -o br-lan udp sport 5354, ставится вместе с кэшем; снимается
    remove/dns_release). own_carry.dns_counters (iptables-save -c), dns_stalled (>=3 вопроса за 5 с и 0 ответов),
    gl_dns_started (новейший старт экземпляров dnsmasq GL по pid-файлам /var/run/dnsmasq и /proc/<pid>/stat), gl_dns_proof
    (резолвер роутера отвечает one.one.one.one), dns_release (снимает перенаправление, IN, OUT и кэш; сам carry остаётся),
    dns_server (перенаправление на 1.1.1.1:53 через несущий туннель, кэш стоп). install/payload/intact получили режим dns=False.
  * pair_own: каждый проход активного carry — если dnsmasq GL перезапущен ПОСЛЕ установки carry и резолвер роутера отвечает ->
    dns_release и строка `OWN-CARRY-DNS-HANDED: LAN DNS handed to the router resolver (GL dnsmasq restarted at X s) while the carry
    stays on <dev> at N s`; при застое — строка `OWN-CARRY-DNS-STALL: Q LAN questions and 0 answers of the cache in 5 s on <dev>;
    <действие> at N s` и сразу передача (если резолвер отвечает) либо 1.1.1.1:53 через туннель. Режим сохраняется в маркере
    (dns_handed / dns_server), ремонт own_install его соблюдает (backend.own_dns_mode).
  * Тесты: py A1233DnsHandTests (6) + A1233DnsStepTests (5 своих + все прежние OwnStepTests с DNS-бэкендом), lua 10 новых.
    py311/py39 own_carry+early/fast carry+wg_seed 360 OK; lua own_carry 144, early 47, fast 15 OK.
  * НЕ ПРОВЕРЕНО на роутере: правило -o br-lan в цепочке, прыгаемой из OUTPUT (iptables-restore на GL 4.11), и то, что ответы
    кэша до обратного NAT имеют sport 5354 в filter OUTPUT (по устройству netfilter — да).
- c9bd458a quad9: проверено с ноутбука (curl --http1.1, только чтение): https://dns.quad9.net/dns-query отвечает 505 на HTTP/1.1
  (порт 5053 с ноутбука не ответил за 8 с — замена цели не годится). Решение: для цели quad9 (dns-wire) ответ 426/505 —
  достижимость (TLS закончился на закреплённых корнях узла, ответил сам узел через туннель) и засчитывается: result 'ok',
  http_status сохраняется. Для других целей 426/505 по-прежнему сбой. Python agent, Lua probe/live_probe; тесты.
- Срок HTTPS-пробы (аномалия P2: три пробы ~31 с с кодом ok при перезагрузке firewall): probe_target_log (оба близнеца) —
  флаг bit 1 строки, если проверка засчитана ok с задержкой > LATE_MS=7000 мс (HTTP_SECONDS 6 с + 1 с): ответ пришёл позже
  своего срока, его задержка подозрительна; вердикт НЕ меняется (вероятная причина — задержка цикла событий, не канал; на
  роутере не проверено). Общие случаи перегенерированы; тесты py+lua.
- Регистрация кодов (bef2e59a): база ошибок — локальная ветка vpn/a12-33 в worktree C:/homensai/wt/errdb-a1233 (от 1ae1320,
  коммит 476aa539, НЕ опубликован): VPN-PAIR-347 CONTROL-LOCK-TIMEOUT (005-001-347, error), VPN-PAIR-348 OWN-CARRY-DNS-HANDED
  (005-001-348, info), VPN-PAIR-349 OWN-CARRY-DNS-STALL (005-001-349, warn), VPN-SET-101 WG-SEED-KEPT-STOP-SKIP (005-005-101,
  info); RU/UK/EN/DE (UK/DE translation-draft), validate 0 ошибок, gen_constants, CHANGELOG. vendor/errors перезакреплён
  (scripts/vendor_errors.py --dist ... --commit 476aa539), errdb.txt 26 664 Б, ERROR_CODES.md (sync-documentation), строки
  Помощи RU/EN в error_rows_extra.inc.js, текст семейства WG-SEED- дополнен; release notes RU+EN (раздел «Исправления»).
- Стенд: private/claude-a12-33-install/lan_report_a1233.py (вложенный агент [Sonnet], только чтение файлов ПК): прежние поля
  1:1 с a1232 (10/10 и 5/5 строк), DNS за весь цикл (dns_cycle_fail_pct, отрезки dns_fail_runs, dns_max_run_s), пометка
  server_fault по targets.json (>=3 подряд провала WG при успешном OpenVPN после включения) — признак НЕ отличает сбой сервера
  от позднего подъёма WG продуктом (порог 3 выбран произвольно). a1232: 10 циклов, server_fault 3, сбои продукта без них 2 (оба
  P3, DNS-отрезки 37,3 и 36,3 с); a1231 (113611Z): 5 циклов, server_fault 0, сбой продукта 1 (P3, 35,4 с).
- НЕ СДЕЛАНО: посекундный след rtt_watch/probe_target_log на флеш (запись раз в секунду изнашивает флеш — нужно решение
  владельца о формате: RAM-кольцо со сбросом на флеш по событиям или иное). Частично закрыто -32 (CHANNEL-CONGESTED-ON/OFF в
  durable.log) и флагом «поздний ответ» в probe_target_log.
- Полные наборы ДО следа (на коммитах до 9e0eefca/bef2e59a): py311 router/tests 3951 — 1 сбой (test_real_payload_round_trip: прогон
  начался до коммита предела); py39 router/tests 3951 OK (skipped 30, уже с новым пределом); py311 qa 597 OK (skipped 6); py39 qa
  597 — 3 сбоя (test_version_current x2, test_mt3000_monitor_preflight): во время прогона появились файлы trace_ring без отпечатка;
  после --fingerprint-only все три зелёные (15 тестов OK); lua 131/131 (без arg-driven test_experiment_plan); UI node 149/149.
  qa/privacy_audit.py в контейнере не выполняется (git ls-files: .git worktree-файл указывает на путь Windows) — ограничение среды.
- След rtt_watch/probe_target_log (решение владельца 15.11 ~15:50, поручение координатора): trace_ring.py / lua/trace_ring.lua —
  RAM-кольцо /tmp/homensai-vpn-trace (2 сегмента x 300 строк ≈ 10 мин посекундно, строка <= 512 Б), сброс на флеш
  /etc/homensai-vpn/trace ТОЛЬКО по событию: switch (сменился активный канал), failure (проверка канала получила код),
  congested (CHANNEL-CONGESTED-ON из пульса), restart (кольцо прошлого запуска уцелело — перезапуск без перезагрузки), stop
  (Auto on -> off). Сброс <= 64 КиБ (новейшие строки, по границе строки), <= 5 файлов (ротация), события ближе 60 с делят один
  сброс (restart — всегда), строка `TRACE-DUMPED: <событие> <файл> <байт> B (<строк> lines)`; код VPN-MON-072 (005-002-072),
  база 707f16df (локальная ветка vpn/a12-33), Помощь RU/EN, ERROR_CODES.md, release notes RU+EN. Подключение: Lua — монитор
  (только в демоне M.start: пульс раз в секунду, проход, события, fast.on_event), Python — agent.monitor_loop (проход и события;
  посекундного пульса у Python нет). Тесты py 7 + lua 7 (кольцо, лимиты, ротация, интервал, уцелевшее кольцо, Watch, проводка
  монитора и хук пульса). НЕ ПРОВЕРЕНО на роутере (износ флеш: только события; fsync — Python да, Lua нет).
- Pristine после следа: 2 784 547 Б (предел 2 785 280, запас 733 Б) -> предел поднят до +168 КиБ отдельным коммитом.
