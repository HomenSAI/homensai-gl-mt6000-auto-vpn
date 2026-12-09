<!-- doc-role: rule -->
# Правила кодов ошибок

## Номера кодов: сначала резерв (scripts/reserve_codes.py), потом код

Правило владельца 01.12.2026: при работе с базой ошибок агент СНАЧАЛА резервирует свободные номера и только потом пишет код. Не «написал, потом проверил»: две параллельные ветки уже взяли один номер VPN-OWN-664.

Общий журнал: `private/codes-ledger.json` главной копии (вне git, общий для всех worktree машины). «Свободно» = нет в журнале, нет в `ov_codes.py` ни одной локальной ветки, нет в `vendor/errors` и `errdb_own`.

Команды (из корня репозитория или worktree):

```
py -3.14 -B scripts/reserve_codes.py --area OWN --count N --branch <ветка> --purpose "<зачем>"   # резерв, печатает номера
py -3.14 -B scripts/reserve_codes.py --list [--area OWN]                                           # показать резервы
py -3.14 -B scripts/reserve_codes.py --mark-used 670 --key OWN-ИМЯ                                 # код написан
py -3.14 -B scripts/reserve_codes.py --release 670                                                 # вернуть (номер не переиспользуется)
py -3.14 -B scripts/reserve_codes.py --check [--base REF]                                          # новые номера зарезервированы за этой веткой?
py -3.14 -B scripts/reserve_codes.py --seed                                                        # пересобрать журнал по веткам
```

Проверка `--check` вызывается из `.githooks/pre-commit` и из `router/ownvpn/run_tests.sh`; коммит с новым номером VPN-OWN без резерва за этой веткой блокируется. `--no-verify` не используется. Номер, который уже есть с тем же ключом в другой ветке (слияние), допускается; номер с другим ключом - коллизия, его нужно сменить.
