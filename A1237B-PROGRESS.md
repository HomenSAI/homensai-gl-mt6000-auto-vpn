# A12-37b — убран быстрый возврат после загрузки (решение владельца 16.11.2026 ~09:27)

Агент [Opus high], ветка fix/a12-37b от c1ecfe01 (без bump; bump делает координатор). Кандидат d47a4616 (fix/a12-37-p23) в выпуск не идёт — история.

## Почему
«Интернет выдали — держим рабочий канал; переход на основной только после стабилизации и только если это выбрано в настройках».
Повод: P23 VPN-FLT-053 (005-011-053), -35, nt10-plugp233329 — единственный недемпфированный возврат загрузки (219,3 с) отказал
KERNEL-POLICY-UNVERIFIED (VPN-INST-028, 005-003-028), засчитан потраченным → демпфированный hold 600 с (VPN-PAIR-153, 005-001-153) → rto 735,2 с.

## Что убрано (оба близнеца)
- pair_auto.py: `boot_return_hold` всегда возвращает hold; `boot_return_now` → (hold, False) без чтения uptime и pair-boot-return.json; блок-комментарий a12-21 заменён на a12-37.
- lua/pair.lua: `M.boot_return_hold` / `M.boot_return_now` — то же.
- Следствия a12-22 (без отдельной правки, через те же функции): `cleanup_hold_fast` → всегда демпфированный hold (fast=False); `boot_hold` (PRIMARY-PROVEN в handover_check) → демпфированный hold; `boot_primary_wait` (BOOT-CARRY-PRIMARY-WAIT, BOOT_PRIMARY_SLACK 60) — только когда реестр без демпфирования (hold ≤ primary_stable). Ветки `if fast:` в tick/cleanup не выполняются никогда; `boot_return_used`/`boot_return_mark` остались без вызывающих (старый RAM-маркер не читается).
- rescue (спасение упавшего резерва) и hold_reserve не трогались.
- tools/formal/README.md, model.py (комментарий): исключения a12-21/a12-22 отозваны, код совпадает с моделью К2.
- releases/v2.1.0-alpha12.md: пункт -37 RU+EN.
- База ошибок: у быстрого возврата своих кодов нет (поиск по errors.VPN.json и ERROR-DATABASE fc1b935: 0) — ветка vpn/a12-37 не нужна. Помощь быстрый возврат не упоминает.

## Где сессия может дольше висеть на резерве (проверено по коду)
- Плановый возврат со здорового резерва теперь ждёт max(primary_stable, демпфирование) — это и есть новое правило (на стенде при накопленном реестре до 600 с).
- ВОПРОС ВЛАДЕЛЬЦУ/КООРДИНАТОРУ (не менял): при демпфированном реестре загрузка с журналом COMMITTED на резерве по-прежнему уводит LAN с РАБОТАЮЩЕЙ перевозки на основном на резерв (в 233329: FLOW-RESET-MOVED 45 потоков на 124 с) — это не возврат, а «объезд», и он идёт против «держим рабочий канал». Без исключения a12-21 BOOT-CARRY-PRIMARY-WAIT при демпфировании не ждёт. Если нужно «держать то, что работает» и здесь — отдельное решение (например, принять основной как рабочий без возврата).

## Тесты
- RED на c1ecfe01 (новые тесты, старый код): Python test_boot_fast_return 11 падений из 12 (возврат 212,6 с вместо ≥345,6; hold 60 вместо 240; маркер читается); Lua 3 из 7 (returns 212.6; shared cases 60≠240; маркер читается). hold_reserve и rescue проходят и на старом коде (как и должно быть).
- GREEN: python39:night и python311:local — 12 модулей 287 OK (test_boot_fast_return 12 тестов: после загрузки возврат ≥ HEALTHY+DAMPED ≈345,6 с, все решения с hold 240; старый маркер ничего не меняет; hold_reserve — нет возврата до 700 с; rescue — RESERVE-FAILED-PRIMARY-VERIFIED раньше демпфирования); ещё 5 модулей (wave3_product, reserve_rebuild, integrity_faults, flap_damping, own_carry) 287 OK, 1 skip.
- Lua 5.1: boot_fast_return 7, boot_held 74, boot_resume 23, formal_fixes 33, rescue_no_journal 3, boot_carry_notice 13, boot_notice 21, fast_boot_status 5, auto_recovery 17, stop_keeps_vpn 18, reserve_rebuild 10, flap_damping 8, own_carry 144 — OK.
- Обновлены под новое правило: test_boot_held NoReserveDetour (+ сценарий «демпфированный реестр = путь сегодня»; прежние сценарии — без демпфирования), test_formal_fixes K2BootFastReturn (окно загрузки = К2), их Lua-близнецы, boot_fast_return_cases.json (expect = hold).
- node: 157 UI-тестов, 156 OK; test_lazy_help_ui.js падает и на c1ecfe01 (не связано).
- НЕ ПРОВЕРЕНО: полный CI, роутер.
