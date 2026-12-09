# A12 recover — R4 + R5 progress (branch fix/a12-recover-optionA-20261108, base d813f80f)

Owner decision 07.11.2026 "Stop = automation only (Option A)"; private/code-progress.md items R4, R5.

| Step | What | State |
|---|---|---|
| 1 | R4: `recover()` releases by `release_clients` (Lua `pair.lua` M.recover, Python `pair_auto.recover`); R5 variant В: the recovery pass keeps healthy clients for the restart Start (`restart_kept`, RAM `pair-restart-keep.json`); tests Python + Lua | done |
| 2 | Formal model: CL6 boot_keep also in the recovery pass (ctx `rec`) with the owner's marker; model.py + Supervisor.tla + counts | done |
| 3 | Help + docs RU/EN (Help topic auto-stop, HOW-IT-WORKS en/ru, BOOT-RECOVERY erratum 08.11, VENDOR-SETTLING addendum, ROADMAP item 5) | done |

## Step 1 tests (Docker `homensai-vpn-python39:local`, one module at a time)
- Python: test_pair_auto 54 OK, test_boot_held 30 OK, test_forward_resume 41 OK; unchanged and green: test_channel_reconfiguration,
  test_vendor_rebuild_recovery, test_formal_fixes, test_autostart_restore, test_held_start_handover, test_trace_fixes,
  test_stock_recovery, test_pair_server_pick_stage3, test_inventory_strict_numbers.
- Lua 5.1: test_stop_keeps_vpn 16 OK, test_boot_held 29 OK, test_forward_resume 33 OK; unchanged and green: test_auto_recovery,
  test_auto_pair, test_power_cut, test_formal_fixes, test_reserve_rebuild, test_vendor_retry, test_rescue_stable,
  test_flap_damping, test_budget_clock, test_maintenance_tick, test_native_policy, test_wave3_product, test_auto_transaction,
  test_auto_server_pick.

## Step 2 checks
- `python tools/formal/ci_check.py` (Windows, 11 profiles): new=0 xpass=0 xfail=0, 2 103 112 states, 65 s.
- `py_census.py` per profile: new states/transitions in tools/formal/tla/README.md (held unchanged; window states unchanged, +816 edges).
- `tools/tests/test_tla_crosscheck.py` 45 OK, `test_formal_ci.py` 12 OK; SHA256SUMS updated (`tlc_check.py --update-manifest`).
- `tools/formal/trace_check.py --require-lua` (Docker python39 + lua5.1): steps=2746, new=0.
- Not run: TLC itself (docker JVM, release CI).

## Step 3 checks
- Help source router/help_panel.inc.js (topic `auto-stop`, EN+RU); rebuilt with router/build_sidebar_ui.py (help212.js) and
  scripts/sync-documentation.py (BUILTIN-HELP en/ru, qa/documentation-generated.json); `sync-documentation.py --check` OK,
  qa/audit_documentation.py PASS; node test_help_ui, test_help_page_ui, test_docs_wording_ui, test_help_search_ui, test_lazy_help_ui PASS.
- No error code added or changed (catalog untouched): the keep uses the existing BOOT-RECOVERY-STEP `pair cleanup kept ...` line
  and PAIR-STOP-KEPT-* rows.

## Left (not code)
- MT3000 check of R4 and variant В (kill -9 of idle Auto at uptime > 15 min; Stop rule after a restart without the marker).
- TLC run of tools/formal/tla (release CI); full Docker CI.
- Failed-Start cleanup (phase STARTING) keeps the old full release by design (it returns the clients that Start brought up).
- A session still HELD after the restart (waiting for its primary proof) is released later by the Stop rule, not kept.
