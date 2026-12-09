# A12 fault-matrix findings F-155-1..4 — PROGRESS (08.11.2026)
Branch fix/a12-f155-20261108 from local integ/a12-20261108 @ 4db9ca4e (contains b361a212; Gitea integ head was still 73f0b1e2).
Harness: private/fault-matrix-20261108 (harness-side copies/subclasses of the trace drivers).

- [x] step 0: worktree C:\homensai\wt\a12-f155 created, harness read.
- [x] step 1: triage (evidence in the final report)
  - F-155-4 REAL: Python recover() -> cleanup() writes STOPPING first (pair_auto.py cleanup, `state['phase']='STOPPING';save(state)`);
    on a failed flash write the record stays RUNNING forever (recovery, every pass, Stop: STOP-UNCONFIRMED); after a power cut the
    nft guard is gone -> model LEAK:other-running. Network equals the normal post-power-cut STOPPED state, but the record lies,
    Lua restarts every 5 s (procd respawn 3600 5 0) and Stop's latch is not written (auto-resume marker survives the Stop).
  - F-155-1 PARTLY REAL: Lua pair.tick re-raises plain errors (pair.lua ~2403); durable.write raises plain strings on ENOSPC/EROFS
    -> Lua supervisor dies where Python catches OSError (real parity defect). Marker after Stop (latch unwritable) real.
    Remaining model divergence: no flash transitions in the model + harness injection asymmetry (Python: only atomic_json of
    agent/auto_control/native, no unlink; Lua: fs.write_atomic + fs.remove).
  - F-155-2 ARTEFACT: real Start runs auto_prepare (PREP-HNAT-CONFIG repair) before accepting; the driver patches it out.
    A refusal in begin() is not silent: fail_request -> auto_control.public_status failure.code -> page shows it.
  - F-155-3 REAL (minor): readopt_allowed drops entries with now-x<0 and writes the filtered list back: the 3/900 s budget
    is weakened by a wall-clock step back.
- [x] step 2: fixes in both runtimes
  - pair_auto.save/read_state + pair.save/read_state: an ENDING record (STOPPING/STOPPED/HELD/FAILED) whose flash write fails
    goes to RUNTIME/pair-auto-state.ram.json (storage_error PAIR-STATE-FLASH-UNWRITABLE), preferred for the same session id;
    starting/running records still raise; the tick writes the RAM record back once the flash takes writes (copy removed).
    Readers: monitor_status.lua cache key includes the RAM file, auto_live.py honours it. stopped_status names the code.
  - Lua: durable.write prefixes every failure 'durable: ' (durable.failure); pair.tick turns it into a Refused
    PAIR-STATE-FLASH-UNWRITABLE (no supervisor death); publish_failure names it in both runtimes (Python: errno ENOSPC/EROFS/EIO/EDQUOT).
  - Stop (auto_control.stop / control_request.stop): a latch that cannot be written removes the auto-resume marker; reply stays STOP-UNCONFIRMED.
  - readopt_allowed (both): entries from the future count as made now (min(x, now)).
  - trace drivers (both): events flash_full/flash_ro/flash_ok/wall_back (not in the formal model; tests only); readopt observation follows the product rule.
- [x] step 3: tests: tests/test_fault_findings_f155.py (6: shared scenarios on BOTH supervisors, RAM record files, codes, readopt)
  + tests/lua/test_flash_unwritable.lua (4) + shared tests/fault_findings_f155_cases.json. All fail before the fix (6 F + 4 E / 4 F), pass after.
  NOTE: use homensai-vpn-python39:local — on python311 the Python driver's plain switch (p_down) ends DOWN/ARMED (pre-existing, also without any fault).
- [x] step 4: docs via generators: error rows (lazy, router/error_rows_extra.inc.js) PAIR-STATE-FLASH-UNWRITABLE, BOOT-RECOVERY-STEP,
  ROLLBACK-BOOT-RETRY; STOP-UNCONFIRMED text (error_table.inc.js) names the flash case. build_sidebar_ui.py (dashboard212.js
  615 993 -> 616 468 B, bound 616 914: titles only), sync-documentation.py (ERROR_CODES.md 938 codes). Python fail_request names
  the storage code too (Start on a full flash refused with PAIR-STATE-FLASH-UNWRITABLE; new scenario + unit test, 7 tests OK).
- [x] step 5: checks (Docker homensai-vpn-python39:local + lua5.1, 1 GB, one job at a time; Windows for generators/Node/formal)
  - affected Python modules (pair*, auto_control, trace, boot*, held, outside, formal, recovery, live, control, lifecycle, ...): 718 OK
  - Lua suites (unittest discover test_lua*.py, runs tests/lua/test_*.lua): 180, 1 ERROR first (source mirror
    test_f26: literal `write_json(deps,persist..'/native-stop.json',record)`) -> kept the literal inside the pcall; rerun 26 OK
  - tests/test_fault_findings_f155.py 7 OK; tests/lua/test_flash_unwritable.lua 4 OK; test_control_request.lua 22 OK
  - tools/formal/trace_check.py --require-lua: steps=2746 new=0; tools/formal/ci_check.py --jobs 1: 12 profiles, 2 188 936 states, new=0 xpass=0 xfail=0
  - Node UI tests (repo root): 137/137 pass; sync-documentation --check OK; build reproducible; bump-version --fingerprint-only + --check VERSION-CURRENT
  - secret_scan --range 4db9ca4e..HEAD OK (27 files), --staged OK
- [x] step 6: harness one-factor study re-run on this branch (a COPY of private/fault-matrix-20261108 in the scratchpad, python39, N=20):
  as-is harness: F-155-4 0 (was the safety candidate), F-155-1 still classified (harness Lua raises 'injected flash fault', not
  'durable: '; the model has no flash transitions), F-155-2 56 (artefact), F-155-3 3 + 3 lua!=python (harness Lua readopt
  observation still `>=0`). With the recommended harness changes (Lua 'durable: ' message, removal fails only on EROFS, deps.remove,
  readopt observation as the product): flash full_after_start/ro_after_start/ro_mid_switch 0 failures (F-155-1 model-only
  divergences remain: RAM record / no switch without flash), full_then_ok 0, clockback back60 0, back_after_kill 1
  (readopt 0->1 at wall_back700: an entry older than 900 s by the old clock counts again after the step back - fail-safe,
  the model has no clock-back transition).
- [x] step 7: pushed fix/a12-f155-20261108 to local Gitea (no force). Router verification NOT done (no router access).
