# A12 RST / F-44 / Lua history parity — progress (branch feat/a12-rst-f44-20261108, base integ/a12-20261108 be53ce6d)

Owner 08.11.2026 ~14:07: "100 % code today" includes the deferred R16 (TCP RST) and R17 (F-44). private/code-progress.md items R16, R17.

| Step | What | State |
|---|---|---|
| 1 | R16 active TCP reset (expert opt-in `option flow_reset_rst '1'`, OFF by default) + F-44 Lua `disable_acceleration` (Python parity, fresh kernel reads, honest step codes), error rows, generated help/docs | done (ff3bdeb0) |
| 2 | Architecture docs RU/EN (docs/architecture/RST-AND-F44-2026-11-08.{en,ru}.md), FLOW-RESET and LUA-AUTO-ITEM1 addenda | done |
| 3 | Lua history parity with Python (latency interface 1-4 digits; active_attempt/retry_episode/days null refused; state null -> HISTORY-STATE) + differential tests | done |

## Step 1 tests (Docker `homensai-vpn-python39:local`, 1 GB, one at a time)
- Python: test_flow_reset 19 OK, test_acceleration_prepare 7 OK, test_native_switch 32 OK, test_lua_backend 8 OK.
- Lua 5.1: test_auto_flow_reset 59 OK, test_backend_prepare_rst 10 OK.
- Mutations (container copy): removing `platform.forget_acceleration()` -> 3 Lua tests fail (SFE-DISABLE-UNVERIFIED);
  dropping the opt-in check in flow_reset.run -> 15 shared cases fail.
- Node: test_approved_ui (main module 615 185 B, bound holds; +262 B for 2 new error rows), test_lazy_help_ui, test_help_page_ui PASS.
- `scripts/sync-documentation.py --check` OK, `qa/audit_documentation.py` PASS.
- Formal model: not touched — flow reset runs after COMMITTED/ROLLED-BACK and never changes a decision; the preparation is
  a pre-pass step that was already a refusal path (tools/formal has no acceleration/flow-reset states).

## Needs the MT3000 (not done: router is used by the science run)
- R16: `nft -c -f` of the batch on GL 4.11 nft 0.9.6 (needs kmod nft_reject_inet: `opkg list-installed | grep nft-reject`);
  with `flow_reset_rst '1'`: LAN client long TCP flow through wgclient1, cut wgclient1, expect `FLOW-RESET-RST-DONE` in
  logread and the client error at its next retransmission from the router (time from COMMITTED), no RST to new connections,
  0 WAN leak; after 60 s `nft list set inet homensai_vpn_rst stale` empty.
- F-44: only on an owner request (native_prepare_acceleration=off-<32 hex>), with backup: Lua backend run on MT3000.

## Step 3 tests
- New differential tests in test_lua_history.py (same inputs through native_history.py and lua/history.lua, files compared by sha256):
  test_null_active_attempt_and_days_are_refused_like_python (active_attempt/retry_episode/days null, main only -> backup,
  both files -> HISTORY-CORRUPT), test_null_state_is_history_state_like_python, test_latency_interface_names_match_python.
- Against the ORIGINAL history.lua (container copy): 8 failures (all three gaps reproduced). With the fix: test_lua_history 19 OK (207 s).
- Lua 5.1 unchanged and green: test_auto_history 7, test_monitor_history 8, test_backend 23, test_auto_transaction 14, test_forward_resume 33.
- website_response stays Lua-not-kept by design (not compared). Doc: HISTORY-JOURNAL-2026-11-01.ru.md addendum 08.11.

## Final checks (08.11)
- `tools/formal/trace_check.py --require-lua`: runtimes=lua,python steps=2746 new=0 (formal model unchanged, nothing silenced).
- test_lua_fast_policy.LuaSuites (every tests/lua/test_*.lua, incl. the new test_backend_prepare_rst.lua): OK (121 s).
- private/code-progress.md: R16, R17 marked done (branch), total 90 % (174,7 of 194).
