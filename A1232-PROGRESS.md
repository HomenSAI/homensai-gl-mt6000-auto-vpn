# a12-32 прогресс
- Worktree fix/a12-32 от fix/a12-31 (3057096a). Коммит 1 = ревизия пакета -32 (34f2e53d).
- Шаг 3 (часть, вне пакета): vendor/errors = выпуск базы 1.3.0 (коммит a9e7a8f9) — errors.VPN.json + errors.COMMON.json,
  errors.manifest.json (COMMON+VPN, ru+en, show_legacy_codes), errors.lock (версия, коммит, SHA-256); scripts/vendor_errors.py
  (--dist/--commit закрепить, --check сверить); .gitattributes vendor/errors/** -text (байты как в выпуске).
- Тест router/tests/test_error_database.py: lock, подмена файла, 1034 кода каталога есть в базе (aliases), цифровой код
  = PPP-AAA-NNN, SYSTEM-001 -> VPN-INST-163. py311 6 OK, py39 6 OK.
- РАЗМЕР (стоп по указанию координатора): база пакета (pristine payload.tar.gz) -31 = 2 751 955 B ±5, предел 2 752 512 B
  (запас ~557 B). Самая компактная вшитая таблица (только прежний код -> номер в области, без текстов; 24 102 B сырых,
  gzip -6 отдельно 6 858 B) даёт +12 596 B в pristine (2 764 556 B, за предел на 12 044 B); локальный tar.gz +10 695 B.
  Названия RU+EN к ней: +29.6 KB gzip отдельно. Встраивание в пакет НЕ сделано — ждёт решения владельца о пределе.
- 8b8e0bac: предел +16 КиБ (2 768 896 Б), подтверждено владельцем 15.11 ~09:50, отдельный коммит.
- База: VPN-MON-070/071 (CHANNEL-CONGESTED-ON/OFF) внесены в ERROR-DATABASE main 1ae1320a (клон wt/errdb-cc; validate 0,
  pytest 72 passed); vendor/errors перевыгружен из 1ae1320a, lock обновлён.
- Вшивание: router/errdb_build.py -> files/www/luci-static/resources/homensai-vpn/errdb.txt (26 579 Б: прежний код ->
  номер в области, 21 короткое название RU/EN для Телеграма); build_ipk.check_error_table: PACKAGE-ERRDB-LOCK / -STALE.
  Близнецы errdb.py / lua/errdb.lua; UI router/ui/error_db.js (карточка кода codeCatalogueBodyHTML).
- Телеграм: format_report(..., lang) в обоих близнецах (код — расшифровка (цифровой код ...)).
- rtt_watch: fast_detect.lua Pulse:congestion -> monitor_io.syslog (durable.log, logger) CHANNEL-CONGESTED-ON/OFF.
- Размер: pristine 2 765 301 Б, запас 3 595 Б до нового предела.
- Тесты: test_errdb.py (+ lua/errdb_fixture.lua, test_errdb_ui.js) зелёные в py311/py39; lua cusum 30 OK.
- 66c23f87 документация (README RU/EN, Помощь — текст справочника кодов, release notes RU+EN); fb12f59f исправления
  (язык отчёта только при таблице на роутере; сверка таблицы только для настоящего дерева; слот карточки защищён).
- ПОЛНЫЕ НАБОРЫ ЗЕЛЁНЫЕ (fb12f59f): py311 3901 OK (skipped 27), py39:night 3901 OK (skipped 30); lua 130/130
  (без arg-driven test_experiment_plan); UI node 149/149. Pristine 2 765 419..2 765 533 Б, предел 2 768 896 (запас ~3,4 КБ).
