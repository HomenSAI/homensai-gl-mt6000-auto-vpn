# a12-31 progress
- Worktree fix/a12-31 from fix/a12-30 (8546355e). Commit 1 = package revision -31 (1dce2b59).
- DONE: WG seed kept under Stop in the boot window (py+lua twins wg_seed / pair_own; tests StopBootTests + Lua a1231; Help row WG-SEED- extended; release notes RU+EN).
- Design: seed_boot(stop=True) from own_boot_start when own_gate says BOOT-CARRY-NOT-WANTED; state 'stop' -> _stop_pass (netifd up or WG_SEED_UP_HOLD after WAN, no kick/restart); stop(owner=True) keeps cache + a held in-window seed.
- FULL SUITES GREEN: py311 3878 OK (skipped 27), py39 3878 OK (skipped 29); lua 130/130 (excl. arg-driven test_experiment_plan). Package built by tests: 2792304 B vs a12-30 2790027 B (+2277 B).
