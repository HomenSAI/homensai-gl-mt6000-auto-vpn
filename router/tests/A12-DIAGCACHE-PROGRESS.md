# A12 diagnostic cache (R10 = TODO-PERF 4.2, R11 = TODO-PERF 4.3) progress

Branch `feat/a12-diag-cache-20261108`, worktree `C:\homensai\wt\a12-diagcache`, base `d813f80f` (integ/a12 head).
No router, no GitHub, no version bump (only `bump-version --fingerprint-only`), no full Docker CI.

Owner decision 08.11.2026 (R11): walk /proc only right before a kernel write (always a full walk then); in idle a
full walk at least once a minute, so a foreign change is noticed within 60 s.

## Step 1 - worktree, reading (done)
- Read private/code-progress.md R10/R11, TODO-PERF 4.2/4.3/4.5, DIAGNOSTIC-CACHE-2026-11-01.ru.md, backend.lua,
  platform.lua, pair.lua tick, native_platform.py, mt3000_manual_platform._workers, native_switch.diagnostic,
  pair_auto.tick, tools/formal (model.py, trace_check.py).
- Design: one "idle view" rule in platform.lua / native_platform.py (shared cases). Default diagnostic stays fresh;
  only the idle pass (pair.tick, Python pair_auto.tick) and the page display ask for the idle view.

## Step 2 - product code Lua + Python, hotplug listener, Lua tests (done)
- platform.lua `view()` / native_platform.py `view()`: idle view (VIEW_MAX_AGE 50 s, event file key with the racy
  rule, forget_view on own writes, keep() = only a quiet /proc walk is kept).
- R11: `platform.workers(...,mode)` / `mt3000_manual_platform._workers(...,mode)`: the /proc walk is split out
  (`process_walk` / `_process_walk`); locks stay live; `assess(...,mode)`.
- R10: backend `route_reads(mode)` / native_switch `route_reads(mode)` + `agent.route_binding(logical, reads)`.
  A cached route view only confirms: any negative binding is read again (no false blocker).
- `diagnostic()` stays fresh for every caller; `diagnostic_idle()` + `view_reused()` used by pair.tick /
  pair_auto.tick (two idle diagnostics) and the page display (monitor.lua, manual_control.display_diagnostic).
- pair.tick: blockers of the fresh pre-write diagnostic b2 after a reused view -> `publish_pass_blockers`
  (BLOCKED/ARMED, as a fresh idle pass) instead of PAIR-READINESS-CHANGED (session HELD); reapply_missing_policy
  repeats itself fresh before any repair decision.
- Own writes: Lua `B.invalidate` -> `platform.forget_view`; Python `@drops_view` on reorder/apply/apply_fast/guard/
  unguard/dns_* and rollback/child/forward_dispatch/instant_manual.
- `/etc/hotplug.d/iface|net/60-homensai-view`: appends one byte to /var/run/homensai-vpn/view-events.
- Tests: test_diag_cache.lua 19 OK (8 new: reuse, foreign route change seen <= 60 s, hotplug event, write never
  stale, vendor worker <= 60 s and at once before a write, busy walk never cached, own write + negative re-read,
  shared rules). Regression: 13 Lua files and 14 Python modules OK (Docker homensai-vpn-python39:night, one at a time).

## Step 3 - shared cases, Python tests, tick b2 twins (done)
- test_lua_backend.py `view_cache_cases` (7 sequences) + backend_differential.lua `H.view_cache`: Lua = Python.
- test_diag_view.py (10): _workers idle/fresh/locks/event/own write; Linux.diagnostic idle reuse, foreign route change
  <= 60 s, assert_selection never stale, hotplug event, negative re-read; every write function wrapped by drops_view.
- test_late_switch.py / test_late_switch.lua: a blocker hidden by the idle view -> BLOCKED pass, session RUNNING;
  without a reused view -> PAIR-READINESS-CHANGED as before.
- Runs: test_diag_view 10 OK, test_late_switch 17 OK, test_lua_backend 9 OK, test_late_switch.lua 19 OK.

## Step 4 - offline measurement, formal model, docs (done)
- `router/tests/lua/bench_diag_view.lua`: simulated idle hour, before (every diagnostic fresh) / after (idle view):
  pass 5 s + hotplug event every 5 min: /proc walks 1440 -> 72, /proc/<pid>/* reads 518400 -> 25920, ip route/rule
  dumps 2880 -> 144 (-95 %), Lua work of the fake -68 %; pass 2 s + event every minute: -96.7 %, Lua -78 %;
  no events: -95 %, Lua -76 %. ip route get unchanged (6/h). No blocker in either run.
- Formal model: option `--diag-view` (edge FWD0 -> IDLE: a blocker the idle view hid ends the pass BLOCKED), CI profile
  `diag-view` (78048 states, no new violation); full ci_check 12 profiles green (new=0, existing state counts
  unchanged); TLA+ not restated (gen_cfg.NOT_RESTATED, SHA256SUMS updated); test_formal_ci 12 OK, test_tla_crosscheck
  45 OK; trace_check.py lua+python 2746 steps, new=0.
- Docs: DIAGNOSTIC-CACHE section 08.11 (rules, measurements, what to check on the router), TODO-PERF 4.2/4.3 [x],
  HOW-IT-WORKS RU/EN (diagnostics timing), MEASUREMENTS RU/EN table 4 row, tools/formal/README.md;
  qa/documentation-generated.json (agent.py source hash). sync-documentation --check OK.

## Step 5 - whole Lua suite (done)
- All 90 router/tests/lua/test_*.lua in one container, one at a time: 89 OK at once; test_sys.lua (process timing of
  setsid/terminate, sys.lua untouched by this branch) failed once under load and passed 9/9 alone.

## Needs the router (after the science run on the MT3000)
- profiler.lua 60 s idle window before/after: share of platform.workers/process_walk and route_reads; /proc walks and
  `ip` processes per 10 min; Auto CPU idle (utime+stime 10 min).
- /var/run/homensai-vpn/view-events grows on ifup/ifdown and on wg/tun create (hotplug iface/net classes on GL 4.11).
- a manual `ip route` outside the app: idle pass blocks within 60 s; a started rtp2.sh: no switch starts, page BLOCKED
  within 50 s; ab17.py switch time unchanged.
