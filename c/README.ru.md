# Слой C: журнал истории переключений (schema 2) и канонический JSON

HomenS.AI / Serhii Khomenko — см. LICENSE. Задача R12 / TODO-PERF 3.2 (`docs/handoff/TODO-PERF-2026-11-01.ru.md`).

## Что здесь

| Файл | Что делает |
|---|---|
| `src/history.c`, `include/hv_history.h` | Журнал истории schema 2 и ответ страницы `public()` — построчный перенос `native_history.History` (эталон): состояние `native-history.json` + резервная копия + архив `native-history.events.jsonl` + копия `native-history.v1.json` при переходе со schema 1. Запись события, проверка и перестроение архива, сжатие (>25 % устаревших строк или больше `COMPACT_BYTES`), бюджет деталей 2 МБ, предел 10000 событий, срок деталей 1–30 дней, счётчики `counter_version 2`, связывание попыток/эпизодов, `load()`, `load_state()`, `store()` (сброс статистики). Тот же замок `native-history.lock` (flock), что у Python и Lua: писатели разных языков не мешают друг другу. |
| `src/canon.c`, `src/json.c`, `src/sha256.c`, `src/err.c` | Значения JSON в арене, канонический JSON (= `json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=True)`, `repr(float)`), разбор по правилам `agent.read_json`, SHA-256. Перенесены из ветки `feat/c-core-20261031` (без слияния устаревшей ветки). Добавлено: проверка повторных ключей у больших объектов сортировкой (без квадратичного времени на испорченном файле), сортировка больших объектов `qsort`. |
| `tools/hv-history.c` | Драйвер для сравнительных тестов: те же файлы-сценарии, что у Lua-драйвера (`journal`), операции `record` / `load` / `state` / `store`, `crash_at` — обрыв перед k-м шагом записи на флеш. |
| `tests/test_history.c` | Края: каждая обрезка состояния, резерва и архива; 400 случайных порч; разбор строк архива; обрыв на каждом шаге. Под ASan/UBSan. |
| `../router/tests/test_c_history.py` | Общие наборы Python / Lua / C (см. ниже). |

## Совпадение с Python и Lua (проверено 08.11.2026)

`router/tests/test_c_history.py` — 13 тестов, каждый ход сравнивается побайтно (sha256 состояния, резерва, архива, v1) и по ответам `load()` / `load_state()`:

* 300 событий с малыми пределами (срок 1 день, tail 5, бюджет 60000 Б, сжатие 70000 Б) — Python = Lua = C на каждом шаге;
* 160 событий со штатными пределами; предел 25 событий;
* 13 видов порчи (оборванная строка, архив отстаёт на 1 и больше `tail`, нет архива, пустой, впереди, испорчена строка в середине, старое состояние, нет основного, основной испорчен/слишком большой → резерв, оба испорчены → `HISTORY-CORRUPT`, архив — каталог); ссылки (symlink) на состояние и архив → `HISTORY-PATH`, как в Python;
* переход со schema 1 (файл старого писателя alpha20) и `load_state()` непереведённого каталога;
* обрыв питания на каждом шаге записи C (обычная запись, запись со сжатием, переход со schema 1); дальше Python и C продолжают с одного и того же повреждённого каталога и совпадают;
* `store()` (сброс статистики) и новый каталог;
* ответ страницы `public()` (Python `History.public` = Lua `monitor_status.history_public` = C `hv_history_public`), в том числе для непереведённого каталога schema 1;
* сохранённые замеры сайтов (`website_response`) и RTT (`latency`);
* 120 случайных порч трёх файлов (обрезка, биты, вставки, перестановка/повтор строк, чужой JSON, NUL, глубокая вложенность) и 120 «враждебных» значений (не те типы полей, строка вместо списка, лишние фазы, часы назад) — одинаковые ответы и файлы;
* неделя 1450 входов / ~1300 событий — итоговые файлы равны, строка `HISTORY-JOURNAL-BENCH-C` печатает время на запись: x86 (Docker) C **4,7 мс процессора** на запись, Python 10,6 мс (до ускорения `repr(float)` C было 28,8 мс: перебор 1..17 знаков через snprintf/strtod; теперь 15 знаков сразу для нормальных чисел — доказательство в `src/canon.c` — и память последних 4096 результатов; `tools/diff_canon.py` на 200 900 числах против Python — 0 расхождений).

Коды отказов `HISTORY-*` совпадают буквально. Где Python бросает обычное исключение (TypeError/OSError на вручную испорченном значении), C отказывает кодом `HISTORY-VALUE` / `HISTORY-IO` и **никогда не падает и не пишет того, чего не записал бы Python**; тест считает это одним классом.

Известные отличия (не встречаются в файлах, которые пишут наши программы; только в изготовленных вручную с верной контрольной суммой):
1. C и Lua не принимают целые больше 2^53, повторные ключи и вложенность больше 64 (правила `agent.read_json`); Python `json.loads` принимает. Такой файл C считает повреждённым и берёт резерв.
2. Событие schema 1 без числовых `sequence`/`time` — C отказывает (`HISTORY-VALUE`); Python иногда доходит дальше и падает позже.
3. Lua (не C) отличается от эталона в мелочах, найденных при переносе: Lua не сохраняет `website_response` (`lua/deps.lua`: монитор Lua сайты не меряет), Lua допускает имя интерфейса `wgclient` + 5 и больше цифр в `latency` (Python: 1–4), `"active_attempt": null` и `"days": null` Lua принимает, Python — нет; `state: null` в значении Lua считает `UNKNOWN`, Python — `HISTORY-STATE`. C везде следует Python.

## Сборка и тесты на ПК (Windows + Docker, по одному контейнеру)

```sh
# 1) сборка и тесты C (gcc 12, Debian 12)
docker run --rm -m 1g -v "<repo>:/s" -w /s/c --entrypoint sh homensai-vpn-sdk:20261020 -c 'make test'
# 2) ASan + UBSan (setarch -R нужен из-за ASLR ядра WSL; personality() запрещён seccomp по умолчанию)
docker run --rm -m 1500m --security-opt seccomp=unconfined -v "<repo>:/s" -w /s/c --entrypoint sh homensai-vpn-sdk:20261020 -c 'make asan'
# 3) Python / Lua / C (lua5.1 и python3.11 есть в этом образе; бинарь из шага 1)
docker run --rm -m 1500m -v "<repo>:/s" -w /s -e PYTHONDONTWRITEBYTECODE=1 --entrypoint sh homensai-vpn-python311:local \
  -c 'python3 -m unittest router.tests.test_c_history -v'
```

`HOMENSAI_HV_HISTORY=<путь>` подставляет другой бинарь (ASan-сборку или aarch64 под qemu). `HOMENSAI_C_FUZZ_ROUNDS` / `HOMENSAI_C_FUZZ_SEED` — объём и зерно случайной порчи.

## Сборка для роутера (MT3000: aarch64 Cortex-A53, musl, OpenWrt 21.02)

Нужен тот же набор инструментов, что для `canon_c.so` (`router/native/build.sh`): `openwrt-sdk-21.02.7-mediatek-mt7622_gcc-8.4.0_musl.Linux-x86_64.tar.xz` (downloads.openwrt.org, sha256 `723b08a90778779cbc20da03a36fa0e213b22dd63ce601803f0eae44f303681d`; локальная копия — `private/c-build/dl/`). Офлайн доступен. Шаги см. `tools/router-build.sh`:

```sh
sh c/tools/router-build.sh <sdk.tar.xz> <work-dir>   # в homensai-vpn-sdk:20261020; распаковывает только toolchain
```

Результат — статический `hv-history` и `libhv.a` для aarch64 musl (`-Os -mcpu=cortex-a53`, без build-id, `-ffile-prefix-map`, strip — воспроизводимо). Проверка без роутера: тот же `test_c_history.py` с `HOMENSAI_HV_HISTORY=<work-dir>/hv-history` — Docker Desktop запускает aarch64-бинарь через qemu (binfmt).

## Где это используется (и где нет)

Решение владельца 08.11.2026: hv-core на C не делается (R13 снят); журнал на C **входит в пакет как необязательное ускорение, по умолчанию выключен**. Файл пакета `router/files/usr/lib/homensai-vpn/bin/hv-history` — эта самая воспроизводимая сборка aarch64 (`tools/router-build.sh`, sha256 в `c/hv-history.aarch64.sha256`; две независимые сборки дали одинаковые байты). Режим для роутера: `hv-history record <dir> <limit> <detail_days> <now> <wall>`, значение на stdin, ответ одной строкой `HISTORY-C-RECORDED` / `HISTORY-C-SAME` / `HISTORY-C-REFUSED <CODE>`; замок ждёт не дольше 3 с (`HISTORY-LOCK-BUSY`). Включение: `option c_history '1'` в `/etc/config/homensai_vpn` (раздел main), действует со следующей записи. Тогда `lua/history.lua` через `lua/c_journal.lua` отдаёт запись программе; без параметра и при любом сбое C (`HISTORY-C-MISSING` / `-TIMEOUT` / `-REFUSED` / `-FAILED` в системном журнале) пишет сам Lua. Запасной Python (`native_history.py`) всегда пишет сам. Тесты: `router/tests/test_c_history.py` (`CJournalInThePackage`: Lua один = Lua + C побайтно, все отказы, замок, обрыв внутри C), `router/tests/lua/test_c_journal.lua`, `router/tests/test_hv_history_package.py`. Справка «Ядро программы» и каталог кодов (`HISTORY-C-`) описывают это RU/EN. Файлы, которые пишет C, Python и Lua читают без перевода, и наоборот — это проверено тестами выше; общий замок `native-history.lock` позволяет им писать по очереди.
