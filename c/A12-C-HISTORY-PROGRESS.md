# R12 — C history journal (schema 2) — progress

Branch `feat/a12-c-history-20261108` from `d813f80f` (integ/a12). Task: TODO-PERF 3.2 (docs/handoff/TODO-PERF-2026-11-01.ru.md).
How to build/test and the known differences: `c/README.ru.md`.

| Step | State |
|---|---|
| 1. Worktree, port of the C JSON core from `feat/c-core-20261031` (json/canon/sha256/err + canon test/tool), trimmed Makefile (no merge of the stale branch) | done |
| 2. `src/history.c`: line-by-line port of `native_history.History` schema 2 (record, archive check/rebuild, compaction, budget, limit, migration v1, load/state/store, flock); decoder hardening (duplicate keys of big objects by sorting, qsort encode) | done |
| 3. `tools/hv-history` driver (Lua driver's case format) + `router/tests/test_c_history.py` (12 tests, Python/Lua/C) | done — 12/12 OK (x86 -O2) |
| 4. `tests/test_history.c` (every truncation, 400 random damages, archive lines, crash at every step) | done — 25623 checks OK; ASan+UBSan OK |
| 5. Parity suite with the ASan/UBSan binary (C vs Python) | done — 12/12 OK |
| 6. Router build `tools/router-build.sh` (OpenWrt SDK 21.02.7 mt7622 toolchain, offline copy; aarch64 musl static, gcc 8.4 -Werror clean) | done; aarch64 test_canon + test_history pass under qemu |
| 7. Parity suite with the aarch64 binary under qemu | done — 12/12 OK before step 9; re-run after step 9 NOT done: qemu binfmt vanished from Docker Desktop (Exec format error), re-registering needs a privileged container — left to the owner |
| 8. Docs (README, TODO-PERF 3.2, HISTORY-JOURNAL C section), wiring decision | done |
| 9. `public()` (page projection) in C + test (13th); repr(float) fast path + memo: C 4.7 ms CPU/record vs Python 10.6 (was 28.8); diff_canon 200900 floats 0 failures; ASan OK; aarch64 build reproducible | done |

Wiring: none on the router (design: C belongs to the future hv-core in C, R13). Help text unchanged.
| 10. Owner decision 08.11: no hv-core in C (R13 dropped); the C journal goes INTO THE PACKAGE, OFF by default. `hv-history record <dir> <limit> <days> <now> <wall>` (value on stdin, one-line answer, lock wait max 3 s -> HISTORY-LOCK-BUSY); `lua/c_journal.lua` + `History:record_c` (option c_history '1'; any C failure -> Lua writes, honest HISTORY-C-* code); package file `router/files/usr/lib/homensai-vpn/bin/hv-history` (0755) = reproducible aarch64 build, sha256 2ef7cab2... in `c/hv-history.aarch64.sha256` (two independent builds identical); Help «Ядро программы» + catalogue family HISTORY-C- (lazy) + docs RU/EN | done |
| 11. Tests: C make test (canon 89, history 25623); test_c_history 19/19 x86 and 19/19 with the aarch64 binary under qemu (after the float speed-up; this qemu preserves argv0, so the wrapper passes `hv-history` as argv[0]); aarch64 test_canon/test_history OK; lua/test_c_journal.lua 6; test_hv_history_package 4 | done |
