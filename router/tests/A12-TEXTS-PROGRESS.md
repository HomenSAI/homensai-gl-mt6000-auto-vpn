<!-- doc-role: working-note -->
# A12 — texts: DeepSeek review decisions (08.11.2026)

Branch `fix/a12-texts-20261108` from `integ/a12-20261108`. No router, no GitHub, no version bump (fingerprint only).
Source of findings: private/ds-review/state.json (972 items; classes handled: unsafe-advice 1, wrong-advice 9, missing 23, typo 26).
Sources edited: router/error_table.inc.js, error_rows_extra.inc.js, auto_panel.inc.js, help_panel.inc.js, probe_panel.inc.js
(generated docs, help212.js, dashboard212.js regenerated). Error rows live in the lazy help module; main page 615 449 -> 615 466 B (bound 615 658).

Verdict key: F = fixed, N = not a problem.

| Item | DeepSeek said | Real verdict | Change |
|---|---|---|---|
| TERMS-VERSION (unsafe-advice) | "accept the terms again" accepts for the user | N: the text tells the user to reload and accept themselves; no automatic acceptance exists | none |
| SERVER-PICK-FAILED | `logread \| grep homensai` typo | N: valid shell pipeline | none |
| ADVISOR-UNAVAILABLE | reinstall package unclear | F: now "same verified package version (install guide); switching does not depend on this status" | RU+EN |
| RESTART-KERNEL-CRASH | EN grammar | F | "finishes an unfinished switch the same way as after any other interruption" |
| CLIENT-PROBE-ROUTE-CONFLICT | RU agreement | F | "текущий помощник маршруты не создаёт" |
| INTEGRITY-FILE-DAMAGED (+MISSING, same text) | no fallback | F | repeat: save homensai-vpn-diag, send to maintainer |
| UPGRADE-NOT-INSTALLED | force-reinstall without risks | F | install only from a file whose sha256/signature was checked |
| MAINTENANCE-CLEAR-FAILED, LIFECYCLE-MAINTENANCE-FAILED | read-only flash not covered | F: freeing space does not help on read-only | reboot once; else diag to maintainer |
| TARGET-ROUTER-PATH-UNVERIFIED | punctuation | F | "; Для/An" -> new sentence |
| VENDOR-BUSY-RTP-LOCK-DEAD | reboot presented as the only fix | F: reboot also kills leftover child commands | wait, check GL.iNet is not applying, then reboot deliberately |
| ONBOARDING-SAVE-UNCONFIRMED | immediate re-click vs rate limit | F | wait a minute, then press again |
| WAIT-CONFIRM | RU has no action | N: RU says "См. WAIT-CLIENT." | none |
| DNS-FAILED | "See DNS-001" unclear | N: code is a link in the table, DNS-001 row exists | none |
| UNSAFE-GUARD-DEVICE (+4 rows with same sentence) | which code | F | "give the code shown in the log or in this table" |
| FAULT-TIMEOUT-RULE-FAILED | no recourse if repeats | F | save `logread -e homensai-vpn`, send |
| FAULT-HISTORY-CORRUPT | RU phrasing | N: grammatical | none |
| LUA-CORE-UNAVAILABLE | where is the code | F | code = row name in log/table; switching continues on Python |
| JOURNAL-DELEGATED-UNVERIFIED | "turn Lua core off" is disabling a key part | N: optional core, Python path is the supported fallback; advice only if it repeats | none |
| DIAG-BUNDLE-UNSAFE-OUTPUT | deleting in /tmp unsafe | F | look first (`ls -ld PATH`), remove only that link/folder |
| PREINSTALL-BACKUP-SAVED | "nothing to do" beside restore command | N: restore labelled "To return..." with a warning that it replaces all settings | none |
| PREINSTALL-RESTORE-FAILED | EN grammar | F | "Restoring as it was failed" |
| PACKAGE-HASH-MISMATCH | RU "его" | F | "этот пакет" (RU+EN) |
| CA-BUNDLE | opkg fails | F | check internet/space; do not turn certificate checks off |
| RPC-INPUT-INVALID | no EN heading | N: Action present | none |
| SPEED-QUOTA-CORRUPT (wrong-advice) | "wait" leaves user stuck | F, real bug: speed_test.reserve_quota raises on a bad ledger and never rebuilds it, so "rebuilds itself" was false | honest text: not rebuilt, VPN/Auto unaffected, send diag, repair deliberately |
| EXPERIMENT-* | RU phrase | F | "при нажатии «Остановить»" |
| FLOW-RESET-* (2 items) | text cut at `nft delete tabl` | N: review sample was truncated; docs end with `nft delete table inet homensai_vpn_rst.` | none |
| UNSUPPORTED-BOARD, UNSUPPORTED-FIRMWARE, POLICY-ORDER-DIRECTION-UNVERIFIED, UPLINK-LINK-DOWN(EN-only note: RU already has the Help hint), LEASE-INTEGRITY-FAILED, VENDOR-APPLY-FAILED | "What to do" repeats the meaning | F, real: the generic blocker fix repeated the meaning | BLOCKER_FIX map with concrete safe actions; no bypass advice |
| HARDWARE-ACCELERATOR-UNVERIFIED, PREP-HNAT-CONFIG, PREP-SFE-BOOT/-AUTOLOAD/-RUNTIME | no instruction; sentences glued | F, real | fix = remedy title + GL.iNet path, full stop before the Help hint |
| LEASE-INTEGRITY-FAILED RU | grammar | F | "не прошла проверку целостности" |
| help 01/02/03/05/26/34 truncations, help 18 "Вс" | text cut | N: samples truncated; sources complete (diagnostic prompt builder has full text) | none |
| help brand "HomenS.AI" (01,07,10,12,35,44) | maybe typo | N: owner brand spelling | none |
| help 04 "свежее числа" | RU agreement | F | "Чаще числа свежее" (help_panel + probe_panel, same length) |
| help 40 "настройке1–7 дней" / "configured1–7" | missing space | F | spaces/colon |
| help 17 "refuses honestly" | odd | F | "refuses" |
| help 22 "пока не удалены" | grammar | F | "пока из него не удалены" |
| help 45 "научный 0 /к" | cut | N: sample truncated, text is "0 /канал·сут" | none |

Counts: fixed 28 items/groups, rejected 17. Unsafe-advice verdict (TERMS-VERSION): not a problem, the user accepts themselves.

## Checks (all on this branch)
sync-documentation --check, qa/audit_documentation PASS, 13 Node help/error tests PASS, bump-version --fingerprint-only + --check
(VERSION-CURRENT), main page 615 466 <= 615 658, secret scan (see commit).
