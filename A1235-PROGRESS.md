# a12-35 прогресс
- 15.11 Worktree fix/a12-35 от 642a08ca (запись выпуска -34). Коммит 1 = ревизия пакета -35 (bump-version.py --package-revision ->
  2.1.0-alpha12-35). Роутер, серия a1234 и её файлы не трогались.
- P4 ALREADY (a1233 nt10-plugp43201, 19:43:37 = второй P4). РАЗБОР ПО ЖУРНАЛАМ (только файлы ПК, роутер не трогали):
  * Журнал цикла начинается с 65,6 с (кольцо logread): строки до 65 с потеряны. Часы стены прыгнули на ~31 с между 77,8 с и 79,1 с
    ядра (NTP), поэтому «at 91.0» в 19:45:39 и «136 s» в 19:46:24 — правильные секунды аптайма.
  * WG-SEED-KEPT-STOP-SKIP: ALREADY (VPN-SET-101, 005-005-101) по коду = «в ЭТОЙ загрузке состояние RAM /tmp/homensai-wg-seed.json уже
    содержит seed» (второй вызов own_boot_start: carry_watch на первом ifup WAN и auto.recover при старте службы — оба зовут stop_seed).
    Это НЕ счётчик uses: исчерпанный uses даёт `WG-SEED-NO-CACHE (<член> uses)`. После отключения питания RAM пуст, значит seed
    сделан в этой же загрузке — строкой до 65 с (потеряна). Подтверждение: dnsmasq[22724] в ~80 с `read /tmp/hosts/homensai-wg-seed - 1 names`.
  * Сравнение всех P4 с отложенным «Стоп» (PREP-AUTOSTART-RESTORED нашим проходом): a1233 43197 — seed 51 с (use 1), ALREADY 73 с,
    UP 75,6 с, uses reset; 43217 — seed 53 с (use 1), UP 72,7 с, uses reset, ALREADY 76 с; a1231 3091/3101/3117/3121 — seed 51–56 с.
    То есть ALREADY ~73 с — обычная безвредная вторая попытка, она была и в удачном первом P4 серии a1233.
  * Цепочка uses между P4: 43197 UP с handshake на seeded IP -> uses 0; Старт владельца 19:25 (refresh); «Стоп» хранит кэш (owner=True);
    43201 имел годную запись (иначе было бы NO-CACHE с причиной). Сброс uses работает — кэш не был причиной.
  * Что реально отличалось в 43201: WAN (wwan) поднялся в 69 с, как и в удачных (43197: wgclient1 UP через ~5 с после WAN, 43217 — 3 с),
    но wgclient1 не поднялся до ~78 с, и vpn-failover-watcher GL (startup-connecting-timeout, elapsed 57) начал перебор клиентов
    2008->2007->2006->2009->2008. Seed-строка была в hosts (прочитана в ~80 с), но к ~87 с исчезла (повторное чтение dnsmasq её не
    называет), хотя наш код её не убирал (нет строки released/seed removal); в 91 с wg_side -> stop(owner) не удержал (условие HELD
    требует файл строки) и убрал состояние. Кто убрал файл между 80 и 87 с — НЕ ПРОВЕРЕНО (возможно GL tunnel-switch/перезапуск dnsmasq).
    Почему не было handshake 69–78 с при seed-строке — НЕ ПРОВЕРЕНО (сервер / радио 5 ГГц mt798112 перезапускалось ~138–142 с).
  * На -34 ранний seed (homensai-wgseed START=18) этот случай НЕ меняет: при отложенном «Стоп» network.wgclient1.auto='0' при старте
    -> seed_early = WG-SEED-NOT-AUTOSTART, дальше как на -33 (seed_boot под Stop, второй вызов = ALREADY).
  * Вывод: ошибки uses / «второй use не проходит» нет. Плохо одно: строка ALREADY без подробностей ввела в заблуждение (строка seed
    в кольце потеряна), а `WG-SEED-NO-CACHE` в 136/148 с (и 43214 в 73 с) пишется БЕЗ причины, хотя запись есть и WG уже UP:
    _stop_seed отфильтровывает поднятых членов до seed_boot, поэтому причина UP не попадает в строку.
  * ОФЛАЙН-ВОСПРОИЗВЕДЕНИЕ на коде -34 (продукт = 642a08ca): py A1235AlreadyTests / lua 'a1235 ...' — P4 с отложенным «Стоп»
    (auto='0': seed_early = WG-SEED-NOT-AUTOSTART) -> Stop-seed 51 с (use 1) -> WAN 69 с -> второй own_boot_start 73 с = ALREADY (use
    остаётся 1) -> UP + handshake на seeded IP 75 с = released (UP), uses 0 -> wg_side «Стоп» хранит кэш -> Старт владельца (refresh
    FRESH/REFRESHED, uses 0) -> «Стоп» -> отключение питания -> второй P4 снова SEEDED (use 1), ALREADY, сброс. Вариант «Стоп завершён»
    (автозапуск GL вернулся): seed_early SEEDED, own_boot_start берёт его (EARLY) без строки SKIP. Эти тесты ЗЕЛЁНЫЕ на -34 —
    «второй use не проходит» НЕ воспроизводится; ALREADY воспроизводится и безвреден.
  * RED на 642a08ca (тот же код продукта): 3 из 6 py-тестов падают — строка `ALREADY at 73 s` без подробностей и
    `WG-SEED-NO-CACHE at 73 s` без причины при поднятом WG (ровно как в 43214); lua — падение на 'a1235 ALREADY names the seed'.
  * ИСПРАВЛЕНИЕ (наблюдаемость, поведение seed не менялось; близнецы wg_seed.py/lua + pair_own.py/lua):
    ALREADY называет seed этой загрузки: `WG-SEED-KEPT-STOP-SKIP: ALREADY (<член> seeded <N> s held|released|gone) at <N> s`
    (gone = строка hosts пропала, а штатного снятия не было — как в 43201 между 80 и 87 с); stop_seed передаёт в seed_boot всю пару,
    seed_boot сам пропускает поднятого члена и пишет причину UP. Код прежний: VPN-SET-101 (005-005-101), новых кодов не нужно.
    Помощь RU/EN (строка WG-SEED-KEPT-STOP-SKIP: ALREADY и held/released/gone), help247.js, ERROR_CODES.md (sync-documentation),
    release notes RU+EN.
  * GREEN: py311 и py39 — 12 модулей (wg_seed 96, own_carry, early_carry, flow_reset, integrity_faults, lane_free, maintenance_gates,
    cusum, status_server, pair_ownership_guards, errdb, lua_auto_service) по 555 тестов OK (skip 1 / 2); qa test_documentation_current +
    test_version_current 14 OK (оба); test_package + no_stale_files 12 OK (py311); lua test_wg_seed 89, test_early_carry 47,
    test_forward_resume 35, test_own_carry 144 OK; node test_error_coverage_ui PASS, test_errdb_ui OK. Pristine 2 793 776 Б (py311),
    предел 2 801 664 Б (запас 7 888 Б) — предел не поднимался.
- ИТОГИ СЕРИИ a1233 (пакет -33, 15.11 19:14–21:07, 14 циклов: P1 ×3, P3 ×3, P4 ×5, P7 ×3). Только файлы ПК
  (private/claude-a12-33-install: cycle-logs, p3-snapshots 18 файлов, lan-dns-bound-a1233.jsonl 6 742 строки, журнал plug-state);
  отчёт `py -3.14 -B private/claude-a12-34-install/lan_report_a1234.py --install claude-a12-33-install` (пишет только
  claude-a12-34-install/lan-cycles-a1233.json). Сводка: LAN-интернет медиана P1 89,2 с / P3 89,1 / P4 89,6 (max 144,9 = 43201) /
  P7 121,4; DNS за цикл медиана P1 5,2 % / P3 2,5 % / P4 4,7 % / P7 5,9 %; 43204 — ABNORMAL стенда (облако розетки), без метрик.
  1. Провал DNS в P3 (VPN-FLT-045, 005-011-045 «отключение при возврате на основной канал») — УБРАН. P3 a1233: DNS за первые 60 с
     5,0 / 6,7 / 10,0 %, за цикл 1,9 / 2,5 / 3,8 %, самая длинная серия провалов 2,0 / 2,0 / 4,0 с; было (a1231/a1232, 4 цикла):
     61,0–65,6 % за 60 с, 23,1–25,9 % за цикл, серии 35,4–37,3 с. LAN-время P3 84,4 / 89,1 / 91,1 с (было 83,1–87,1) — не хуже в
     пределах разброса; разрывы HTTPS по 1,5 с (33212 ×3, 33219 ×1).
  2. Сброс uses WG-seed в P4 — РАБОТАЕТ, где seed дошёл до UP: 43197 `released (UP) at 75.6 s, uses reset`, 43217 `released (UP) at
     72.7 s, uses reset`; в загрузках с Auto — `HANDSHAKE ... uses reset` (43204 72,8 с; все P1/P3/P7 — по строке reset). Строк
     `WG-SEED-NO-CACHE (<член> uses)` (исчерпание) за серию — 0. 43201: сброса нет (seed снят до UP, см. разбор ALREADY выше);
     43214: строка seed до 61,8 с потеряна, в 73 с `NO-CACHE` без причины (WG уже UP; закрыто строкой UP в -35), «Стоп» был
     завершён до отключения (нет PREP-AUTOSTART-RESTORED) — это случай раннего seed -34; какой use был — НЕ ПРОВЕРЕНО.
  3. OWN-CARRY-DNS-HANDED (VPN-PAIR-348, 005-001-348) — на роутере ЕСТЬ: ровно 1 раз в каждом цикле с Auto (10 циклов: P1 ×3, P3 ×3,
     P7 ×3, 43204), в 95–199 с, сразу после перезапуска dnsmasq GL (95/99/101/159/177/184/185/190/195 с), перевозка остаётся на
     wgclient1 (7) или ovpnclient1 (3). В P4 (при «Стоп» перевозки нет) — 0. OWN-CARRY-DNS-STALL (VPN-PAIR-349, 005-001-349) — 0 за
     серию.
  4. Правило `-o br-lan` в HOMENSAI_CARRY_OUT на GL 4.11 (capcheck/snapshot: firmware 4.11.0) — ЕСТЬ и срабатывает: снимки
     33212-100 и 33219-101 — `-A HOMENSAI_CARRY_OUT -o br-lan -p udp -m udp --sport 5354 -j RETURN` [87:8227] и [120:13114];
     цепь вызывается из OUTPUT ([2435:395046] / [2308:375640]). В 33199 снимок 102 с уже после HANDED (95 с) — цепей CARRY_DNS/OUT нет,
     для этого цикла НЕ ПРОВЕРЕНО.
  5. sport 5354 у ответов кэша — ДА: ответы кэша (sport 5354, -o br-lan) против запросов LAN в DNAT 53->192.168.12.1:5354:
     33212 — 87 ответов / 88 запросов (HOMENSAI_CARRY_IN dport 5354: 88), 33219 — 120 / 120. TCP 53 — 0 пакетов в обоих (не проверено
     для TCP). Снимков с цепью CARRY_DNS за серию только 2 (кэш живёт ~60–95 с, шаг снимков крупнее) — для P1/P7 НЕ ПРОВЕРЕНО.
- Набор установки: auto_final пустой (private/claude-a12-34-install/install.json: result INSTALLED, auto_restore AUTO-RESTORED,
  auto_final 8 x null). РАЗБОР (только чтение набора -34): auto_final = brief(call('status')) — ПОСЛЕДНЕЕ отдельное чтение статуса
  в install76-template.txt (драйвер install76_driver.py только подставляет шапку и сохраняет ответ). call() при rc != 0 / пустом
  ответе / исключении возвращает {'_err': rc|имя}, а brief() из словаря без ключей делает 8 x None — причина выбрасывается. Прямо
  перед ним 4 чтения rpc_after прошли (0,07–0,18 с, age 2,7–9,6 с), timeline закончился AUTO-RESTORED (OBSERVING, kernel True) в
  52,0 с; на установках -31/-32/-33 то же чтение дало строку. Значит, сбой одного чтения (временный); rc/stderr не сохранены —
  какой именно сбой (таймаут ubus -t 30, ошибка обработчика, пустой ответ) — НЕ ПРОВЕРЕНО. Шаблон -34 и -33 побайтно одинаковы.
  ИСПРАВЛЕНИЕ в новом наборе private/claude-a12-35-install (копия скриптов и tests набора -34 без данных серии, логов, установки и
  rollback/; набор -34 не менялся): call() сохраняет хвост stderr ubus ('_err' по-прежнему rc); final_status() — до 3 чтений
  (`-t 40`) через 3 с, в ответе 'auto_final' (первая удачная строка) + 'auto_final_read' (None, если первое чтение удачно, иначе
  {'tries','errors':[{'_err','stderr'}]}); в обоих местах печати (INSTALL-NOT-STARTED и итог). Только наблюдение: result/problems/Auto
  не меняются. kitconf: -35 (WT a1235, fix/a12-35, NEW -35, OLD -34, UI 247/ui213, откат = пакет -34 sha 96cb5471…4606b 2 829 767 Б —
  ipk отката в rollback/ ещё НЕ скопирован), предел final_status 3 x 34 -> 3 x (44 + 3) (INSTALL_REMOTE_TIMEOUT 3322 -> 3361 с).
  Тест test_auto_final_a1235.py (настоящий текст шаблона против World из test_kit_offline): RED на шаблоне -34 — 4 из 4 (один
  неудачный финальный read = 8 x null, нет auto_final_read); GREEN после правки 5/5 (+ ранний отказ STOP-TIMEOUT). test_kit_offline.py
  набора: 129 тестов, 48 FAIL/ERROR — ТОТ ЖЕ набор до и после правки (старые фикстуры alpha10/11, как в test_kit_offline-a1234.log, 49).
- P4 GL failover при «Стопе» на -34 (VPN-FLT-046, 005-011-046 «отключение питания во время/после записи Stop»; серия a1234, 6 P4).
  РАЗБОР ПО ФАЙЛАМ ПК (15.11 ~23:50, агент [Opus high]; роутер, серия a1234 и файлы claude-a12-34-install не трогались; отчёт LAN —
  копия lan_report_a1234.py в scratchpad, вывод только туда):
  * Числа (LAN = первый интернет на кабеле после включения; DNS = % сбоев за цикл; RTO = до полного восстановления):
    43220 (0,5 с) LAN 95,3 с, DNS 2,0 % (60 с 3,3 %), RTO 204,3 с, без failover; 43224 (0,5 с) 84,0 с / 2,7 % / 203,7 с, без;
    43227 (0,5 с) 80,4 с / 3,5 % / 201,1 с, без (триггер после скачка NTP, tunnel-switch «confirmed connected, aborting»);
    43236 (поздний 25,2 с) 80,0 с / 39,3 % (60 с 72,1 %, серия 25,0 с, HTTPS-разрывы 24,0 и 18,0 с) / 205,0 с, FAILOVER 2008->2007->2006;
    43243 (0,5 с, но «Стоп» успел завершиться) 104,7 с / 23,3 % (60 с 35,6 %, разрыв 18,0 с) / 204,8 с, FAILOVER 2006->2007->2008;
    43245 (поздний 6,8 с) 108,3 с / 10,7 % / 201,4 с, FAILOVER 2008->2007->2006->2009->2008 (разрывы 7,4/9,0/3,0 с).
    Все 6 — OK (outcome OK, counted). server_fault false во всех (OpenVPN-резерв в P4 не поднят — признак тут не различает).
  * МЕХАНИЗМ (исходники GL в private/gl-services-study/files: lib/netifd/proto/wgclient.sh стр. 290–306, usr/bin/vpn-failover-watcher.sh):
    wgclient.sh запускает vpn-failover-watcher (таймаут 30 с) ТОЛЬКО после успешного `wg setconf`; `wg setconf` сам разрешает имя
    конечной точки (цикл «Try again» до рабочего DNS). Watcher считает по `date +%s` (часы стены) и при elapsed >= 30 без состояния
    connected запускает tunnel-switch.sh (ждёт 8 с, затем следующий сервер по кругу).
  * РЕШАЮЩИЙ ПРИЗНАК — не сервер, не время суток, не dnsmasq, а состояние автозапуска GL в момент загрузки:
    - ранние P4 (Stop прерван: network.wgclient1.auto='0'): netifd не стартует wgclient1; наш проход загрузки (PREP-STOCK-NETWORK-
      APPLIED) поднимает его в 50–58 с -> watcher с ~51–58 с, WAN (повторитель Wi-Fi apclix0) в 65–69 с, WG UP 69–71 с: < 30 с.
    - поздние P4 и 43243 (Stop завершён, автозапуск GL уже вернулся; в журнале нет PREP-AUTOSTART-RESTORED, наш сервис в 141–143 с):
      netifd стартует wgclient1 сам (~30 с). На -34 ранний seed (homensai-wgseed START=18, строка hosts ДО dnsmasq/netifd) даёт
      `wg setconf` имя сразу -> watcher стартует в ~30–31 с (trigger elapsed=30 в 60–61 с аптайма — ДО WAN в 65–66 с) -> tunnel-switch
      в 69–70 с: «still down after 8s», хотя netifd сообщил UP в 68–69 с (состояние connected ещё не записано) -> перебор серверов.
    - на -30…-33 (без раннего seed) те же «Стоп завершён» P4 (8 циклов: 43083, 43095, 43124, 43131, 43135, 43138, 43142, 43214):
      `wg setconf` висел в «Try again» до DNS после WAN -> watcher стартовал ~68–73 с, WG UP 71–73 с; строки trigger elapsed=36–41
      появляются только из-за скачка NTP (~31 с, часы стены) и все 8 — «aborting tunnel-switch» (WG уже connected). Перебора 0 из 8.
    - Итог: -34 3 из 3 с перебором против 0 из 8 на -30…-33 (точный критерий Фишера — точная вероятность таблицы 2x2 без допущений
      о больших выборках; одностороннее p = 1/C(11,3) = 0,006). Сервер не причина: во всех 6 WG peer_2008/2006 Киев, первый UP через
      2–3 с после WAN; время суток 21:15–23:11 не разделяет; seed-строка ранних P4 прочитана dnsmasq (KEPT-STOP use 1).
  * ВЫВОД: НАШ ДЕФЕКТ (регрессия -34): WG-SEED-EARLY (VPN-SET-103, 005-005-103 «конечная точка WireGuard записана до запуска сети»)
    убирает естественную задержку, которая раньше не давала таймеру GL стартовать до появления WAN; на стенде с WAN через повторитель
    Wi-Fi (WAN в 65–69 с) таймер 30 с истекает до WAN. GL при этом ведёт себя по своему коду (на стоковом роутере без seed таймер
    начинается после рабочего DNS). Строка WG-SEED-EARLY в журнале цикла не видна (журнал с 60 с) — ранний seed подтверждается
    косвенно: строка `WG-SEED-KEPT-STOP: <член> released (UP) at 68 s` в 68–69 с, задолго до нашего сервиса (141–143 с) — её пишет
    только хотплаг по состоянию seed этой загрузки.
  * Наблюдение стенда (не продукт): новый plug_a1234 после перезапуска 21:01 UTC пишет t_reachable через 0,8 с после отключения (было
    57–64 с) — поле недостоверно в новой папке серии; uptime при VERIFY (181–185 с) подтверждает реальное отключение.
  * ИСПРАВЛЕНИЕ (в рамках правил: продукт под «Стопом» ничего не запускает и не переключает; наша строка hosts просто появляется
    позже — не раньше подключения роутера, как отсчёт GL на стоковом роутере). Близнецы wg_seed.py / lua/wg_seed.lua:
    seed_early (START=18) больше НЕ пишет строку hosts: use считается, состояние {seeded, stop, early, deferred}, RAM-метка
    /tmp/homensai-wg-seed.wan (WG_SEED_DEFERRED), строка `WG-SEED-EARLY: <член> <имя> -> <IP> (use N) held for the WAN at N s`.
    seed_wan_up (хотплаг 15-homensai-wgseed на первом ifup WAN; seed_tick — запасной путь) при deferred пишет строку + SIGHUP dnsmasq,
    снимает метку, строка `WG-SEED-EARLY: <члены> written at the WAN ifup at N s`; дальше прежние правила (Стоп: снятие при UP netifd
    или через 60 с после WAN, сброс uses при рукопожатии на seeded IP; Auto-усыновление: kick/restart once). Неудачная запись — ничего
    не остаётся (строка, метка, состояние; WG-SEED-HOSTS-WRITE). _seed_boot считает deferred «семенем этой загрузки» (EARLY, без SKIP);
    stop(owner) держит его (HELD); конец окна без WAN снимает метку; stop()/present() знают метку. Хотплаг запускается и по метке.
    Кодов новых нет: VPN-SET-103 (005-005-103) — текст уточнён (Помощь RU/EN, ERROR_CODES.md, база ошибок errdb-a1235 9752455
    ветка vpn/a12-35 от a6d98ac — RU/UK/EN/DE, UK/DE translation-draft, validate 0 ошибок, pytest 78 passed 1 skipped; vendor/errors
    + errdb.txt перестроены), release notes RU+EN.
  * RED на 1453c492 (тесты добавлены до кода): py39 (контейнер homensai-vpn-python39:night) — 7 из 12 (6 FAIL + 1 ERROR:
    A1235DeferredEarlyTests 6 + хотплаг по метке); lua — падение на 'a1235 deferred: the early seed writes no line before the WAN'.
    Тест-реплей 43236: строка не появляется в 30–65 с, появляется на WAN 65,6 с, окно GL (+30 с) кончается после UP netifd 68 с.
  * GREEN: py39 — 13 модулей (wg_seed 105, own_carry, early_carry, flow_reset, integrity_faults вкл. предел размера, lane_free,
    maintenance_gates, cusum, status_server, pair_ownership_guards, errdb, lua_auto_service, package) 572 OK (skip 2); py311 (WSL) —
    572, 1 FAIL test_integrity_faults.UpgradeRollbackTest.test_postinst_starts_the_rolled_back_version_and_reports_failure — падает и
    на чистом 1453c492 в WSL (/mnt/c, среда), к правке не относится; qa test_documentation_current + test_version_current 14 OK (py311
    и py39); lua test_wg_seed 97 (было 89), test_early_carry 47, test_forward_resume 35, test_own_carry 144 OK; node
    test_error_coverage_ui PASS, test_errdb_ui OK; sync-documentation --check OK; vendor_errors --check OK; ipk -35 2 831 709 Б (test_package).
  * НЕ ПРОВЕРЕНО на роутере: что GL `wg setconf` после SIGHUP dnsmasq на WAN берёт строку на следующей попытке «Try again» (по
    журналам -33: KEPT-STOP seed с SIGHUP в 50–57 с dnsmasq читал); проверит серия -35 (P4-поздний: нет «proceeding with failover»,
    строки held/written, LAN < 120 с, DNS < 10 %).
- 16.11 ~00:20 ДОБОР P4 серии a1234 (после коммита 6f8525dc): ещё два поздних P4 — 43253 (сдвиг 6,9 с) LAN 142,7 с, DNS 0,0 %,
  RTO 201,0 с, перебор 2007->2006->2009->2007 (наш сервис в 87 с, WG UP только в ~131 с); 43257 (12,2 с) LAN 109,3 с, DNS 9,6 %
  (HTTPS-разрывы 7,5/7,5/1,5/4,5 с), RTO 201,0 с, перебор 2006->2008->2009->2007, `released (UP) at 68 s` в 68 с, сервис в 143 с.
  Итого на -34: перебор GL в 5 из 5 P4 с завершённым «Стоп» (43236, 43243, 43245, 43253, 43257), в 0 из 3 с прерванным; на -30…-33
  0 из 8 с завершённым. Точный критерий Фишера (5/5 против 0/8): одностороннее p = 1/C(13,5) = 0,0008. LAN этих пяти 80,0–142,7 с
  (медиана 108,3 с) против 80,4–95,3 с у трёх ранних P4 -34. Вывод «наш дефект (ранний seed -34)» усилен; исправление — 6f8525dc.
- Стенд -35 (private/claude-a12-35-install, не активен; файлы серии a1234 не трогались):
  * cycle_log_watch_a1235.py (копия a1234 + РАННИЙ СЛЕДОВАТЕЛЬ): по строке журнала plugcut-sent нового цикла поток с 25 с после
    отключения каждые 8 с (до строки plugcut-cycle или 420 с) читает `sh -c 'cat /proc/uptime; logread -e "<homensai|WG-SEED|
    vpn-failover|tunnel_id|wgclient|netifd: Interface|Try again|...>"'` и дописывает только новые строки с аптаймом чтения в
    cycle-logs/<метка>.early.txt (первое удачное чтение ~45–55 с аптайма — до переполнения кольца). Конец цикла — как раньше (.txt,
    targets, status, counters). Только команды чтения (assert по префиксам). Опрос журнала 5 с (было 20 с). Офлайн-тест
    test_cycle_log_watch_a1235.py 5/5 OK (строки загрузки сохраняются один раз; первое чтение < 70 с аптайма; только чтение; без строки
    цикла поток сам кончается; цикл до старта наблюдателя — без следователя, но с конечным снимком). НЕ ПРОВЕРЕНО на роутере:
    `logread -e` на GL 4.11 (ubox logread его имеет; в коде продукта есть упоминание `logread -e homensai`) и нагрузка ssh при загрузке.
  * rollback/homensai-auto-vpn_2.1.0-alpha12-34_all.ipk скопирован из C:/homensai/wt/a1234/releases/ (ci-dist/a1234-3984fa59/out
    нет): sha256 96cb5471214d6b1bd6046fb085fb570c086e702c1d8d1bb12dea6722b0a4606b, 2 829 767 Б — совпадает с .sha256 и kitconf.
  * start_auto.py и rollback-template.txt: call() хранит хвост stderr ubus, final_status() — до 3 чтений (`-t 40`, 3 с) как в
    install76-template; в ответе auto_final + auto_final_read. kitconf ROLLBACK_TEMPLATE_BOUNDS service_list_and_final_status
    10 + 2x34 -> 10 + 34 + 3x(44 + 3). test_auto_final_a1235.py: 5 новых (RollbackFinal 3, StartAutoFinal 2) RED 5/5 (3 FAIL + 2 ERROR)
    до правки, GREEN 10/10 после; test_kit_offline.py 129 тестов, 39 FAIL + 9 ERROR — тот же набор до и после (старые фикстуры).
