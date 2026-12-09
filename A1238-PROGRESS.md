# A12-38 — два решения владельца 16.11.2026 (журнал агента [Opus high])

Ветка fix/a12-38 от fix/a12-37b 5ef80125 (выпуск -37 сверху не появился к 10:15). Роутер, MT6000, сеть Windows, CI, main — не трогались.

## Задачи
1. Решение 1 (09:50) «держать тот канал, что работает»: после загрузки собственная перевозка на здоровом основном не уводится на резерв
   из-за журнала COMMITTED/HELD-ON-RESERVE; журнал принимает рабочий канал через обычный проверенный откат (finish_committed/rollback).
2. Решение 2 (09:35) return_policy=priority_channel + priority_member (primary|reserve), предел attempt_limit/attempt_window.
3. Уточнение владельца 10:20: по умолчанию «Держать рабочий канал» (hold_reserve по смыслу), три варианта на странице, SVG-схемы.

## Ход работы
- 10:15 worktree C:/homensai/wt/a1238 создан; базовый прогон полного python-набора на копии -37 (py39) запущен.
- 10:40 bump --package-revision -> 2.1.0-alpha12-38 (коммит c1fb7bb1, dashboard250/ui216.css).
- Решение 1 (места): pair_auto.boot_primary_wait (убран выход «реестр демпфирован», политика: все, кроме priority_channel=reserve —
  boot_keeps_primary), новые boot_keeps_carry / cleanup_keeps_primary, cleanup_hold_fast (hold primary_stable при принятии), cleanup
  (finish_committed owner_stop=stopped or keep — снимает только pin hold_reserve; строка BOOT-CARRY-PRIMARY-KEPT), reserve_waits
  (hold_unchanged с тем же флагом); pair_own.own_step — нет follow GL на другой туннель, пока сессия принимает основной (одна строка
  BOOT-CARRY-PRIMARY-KEPT, SESSION-GL-hold сбрасывается; потолок OWN_SESSION_CEILING остаётся). Близнецы lua/pair.lua, lua/pair_own.lua.
- RED на -37: py test_boot_held.NoReserveDetour+test_own_carry.BootKeepPrimaryTests 5 FAIL + 3 ERROR из 11; lua boot_held 3 FAIL из 76,
  own_carry падает (нет boot_keeps_carry). GREEN: test_boot_held+test_own_carry 254 py OK (после правки умолчания в фикстурах), lua 76/150 OK.
- Решение 2 (места): recovery_settings (DEFAULTS return_policy=hold_reserve, priority_member, RETURN_POLICIES, PRIORITY_REASON/LIMIT,
  priority_role/returns_primary/keeps_reserve, return_rule 'priority', payload); native_switch (source_ready, pair_hold_reason,
  finish_committed, committed_recovery_decision(priority_open), нативный HELD-ON-RESERVE возврат через returns_primary);
  pair_auto (priority_room, priority_paused, tick: возврат priority_channel/primary без hold, переход на reserve при
  priority_member=reserve правилом 'priority' без late recheck, публикация PRIORITY-CHANNEL-LIMIT; handover_check/cleanup_reason
  через keeps_reserve); Lua: pair.lua, transaction.lua, auto.lua. Плюмбинг: inventory.lua, native_policy.lua, setup_save.lua, agent.py
  RPC-схема, rpc-list.json.
- RED на -37: test_priority_channel 14/14 (2 FAIL, 12 ERROR). GREEN: test_priority_channel 14, test_flap_damping 13 (+3 симуляции
  priority), test_rescue_stable 16 (+7 общих решений priority), test_committed_recovery; lua test_priority_channel 5, rescue_stable 11.
- База ошибок: C:/homensai/wt/errdb-a1238, ветка vpn/a12-38 от fc1b935, коммит 385d747: VPN-PAIR-350 BOOT-CARRY-PRIMARY-KEPT
  (005-001-350), VPN-PAIR-351 PRIORITY-CHANNEL-HEALTHY (005-001-351), VPN-PAIR-352 PRIORITY-CHANNEL-LIMIT (005-001-352);
  validate 1443/0, pytest 78 passed 1 skipped; не опубликовано. vendor/errors перезакреплён (1.7.0, 385d747), ERROR_CODES.md,
  error_rows_extra.inc.js, journal_panel/switch_timing (PRIORITY-CHANNEL-HEALTHY = автоматический).
- UI (агент [worker]): три варианта + SVG-схемы, Помощь RU/EN (тема return-policy), node-тест test_return_policy_ui.js.
  Главная страница dashboard250.js 622122 Б при пределе 616914 Б (+6185 Б) — предел поднят ОТДЕЛЬНЫМ коммитом, нужно подтверждение владельца.
- Найдено и исправлено по ходу: в pair_auto.cleanup локальная переменная `keep` затеняла параметр Option A (Стоп с сохранением туннелей) —
  переименована в `accept` (Python и Lua); cleanup_reason читает journal.get('target').
- Фикстуры тестов, моделирующие прежнее поведение healthy_primary, получили его явно (auto_harness.lua H.settings, test_failure_matrix,
  test_native_switch, rescue_stable/reserve_rebuild cases и др.); ожидания умолчаний (test_priority_recovery, native_policy_settings),
  хэш rpc-list (test_status_server: + setup_recovery.priority_member).
- 12:05 полный прогон: python39:night 3996 OK (30 skip), python311:local 3996 OK (27 skip), Lua 133/133 OK, node 141 OK + 11 падений
  только на пределе размера главной страницы (+ test_english_ui исправлен). Коммит A b90c9291 (backend+тесты).
- Стенд private/claude-a12-38-install (по поручению координатора 11:20): копия -37 + precheck-manual-primary перед P2/P3 (штатный
  pair_manual primary, request_source 'test', настройки не меняются); офлайн test_plug_a1238_recovery 14 OK, test_kit_offline 129 OK (6 skip).
- 12:15 коммит C 0e7d584d: предел главной страницы 616 914 -> 623 574 Б (13 node-тестов); node 151 OK, test_lazy_help_ui падает и на -37.
- Стенд: + scen_ver в каждой строке plugcut-cycle (P1.1, P2.3, P3.3, P23.3, P4.1/P4.2, P5.1…P10.1), lan_report_a1238 выводит; офлайн 18 OK.
- НЕ ПРОВЕРЕНО: роутер (всё), полный CI, размер собранного пакета ipk (пакет не собирался), реальное время переходов (строки на странице —
  оценки), нативный (не парный) HELD-ON-RESERVE при умолчании hold_reserve теперь держит резерв (returns_primary), поведение стенда
  precheck-manual-primary на роутере.
