# alpha12 release integration progress

Branch `integ/a12-20261108`, worktree `C:\homensai\wt\a12-integ`. Base `707d9f60` (alpha11 record commit on `integ/a11-20261107`).
No router, no GitHub, no version bump in this preparation (release bump happens after the science run).

## Step 1 - worktree (done 2026-11-08)
- Created from `707d9f60`.

## Step 2 - merge fix/a12-lamps-20261108 @ 5b13ee8b (done 2026-11-08)
- One conflict: `VERSION.json`. Resolution: keep `sha256` b5433a4c... from the alpha11 record commit (it describes the
  released alpha11-1 package) and take `source_fingerprint` d775a200... from the lamps branch (it describes the merged
  source). `bump-version.py --check` -> VERSION-CURRENT 2.1.0-alpha11-1. The release bump will reset sha256 to zeros.
- Record-commit files (ipk, .sha256, `router-test-kit/02-install.sh`) merged cleanly.

### Still to merge later
- `fix/a11-install-fixes-20261107` (currently cf7b9bd2, being changed after a security review) - merge its final head.
- Science-run results (notes placeholder in `releases/v2.1.0-alpha12.md`).
- Then: `bump-version.py` release bump, generators, full CI (incl. TLC/formal), package build, sha256 record.

## Step 3 - light checks on b020884a (done 2026-11-08, Windows host, Node 24, Python 3.15)
- Node page sweep: every router/tests/*.js 142/142 PASS.
- Generators: sync-documentation --check OK (12 generated, 46/46 topics, 870 codes); build-experiments --check OK (19 methods);
  bump-version --check VERSION-CURRENT 2.1.0-alpha11-1; build_sidebar_ui.py rebuild = committed files (only CRLF in
  qa/legacy-page/*, which CI ignores; restored).
- Page size: dashboard212.js 611 909 B <= bound 615 658 B (headroom 3 749 B). NOTE: the alpha11 install fixes added ~3.1 KB to
  the page last time; check the bound again after merging fix/a11-install-fixes.
- Secret scan --tree HEAD: SECRET-SCAN-OK files=2855. qa/check_versions.py PASS.
- router/tests Python on the Windows host: not representative (fcntl missing -> 221 import errors/51 failures, all
  fcntl/POSIX; none in lamp/doc code, which this merge alone touched). Full router suite -> release CI (Linux container).
- Pending for the release CI (not run here, PC shared): full Docker offline CI (router 2 748 tests + Lua 5.1), tools/formal
  ci_check.py, TLC cross-check, trace_check, lab suites, package reproducibility/privacy audit.
- tools/tests: 103 OK.
- qa/ (580 tests, 41 skipped): 5 failures, none from the lamps merge:
  - test_version_current x2 (unbuilt-kit expectations) - known on every release record commit (see A11-INTEG-NOTE.md);
    the alpha12 bump zeroes the kit again.
  - test_test_history.test_every_release_note_and_package_appears: newest notes 2.1.0-alpha12 != VERSION 2.1.0-alpha11 -
    caused by the draft notes file; passes after the release bump (also rebuild the test-history HTML then).
  - test_offline_ci_coverage (Windows path separator `lab\...`) and test_signing_lab drills f/i/... - Windows-host
    specific; recheck in the Linux release CI.

## Step 4 - draft notes (done 2026-11-08)
- releases/v2.1.0-alpha12.md (RU then EN, vs alpha11, lamp fixes, placeholders: install security fixes, science results;
  license line only). Commit 7d163c78.

## Release checklist (after the science run)
1. Merge the final fix/a11-install-fixes-20261107 head (re-check the page size bound; resolve VERSION.json fingerprint by
   rerunning bump-version, not by hand).
2. Fill both placeholders in the notes; add science results/docs.
3. bump-version.py (release bump -> alpha12-1), regenerate, Node sweep, then full offline CI incl. TLC/formal.
4. Build, record sha256/size (VERSION.json + 02-install.sh), test-history HTML, publish per owner rules.

## Step 5 - qa failures explained (2026-11-08)
Both failures are PRE-EXISTING (same failure on base 707d9f60), Windows-host only, both fixed:
- test_offline_ci_coverage: `qa/run_offline_ci.py lab_exclusions` returned `str(Path.relative_to)` -> `lab\x.py` on Windows. Fixed with
  `.as_posix()` (manifest entries are now OS-independent; test unchanged).
- test_signing_lab drills f,i,j,k,l,o: `scripts/signing/lab_router.py` wrote kit/prerequisites.txt with `write_text` (CRLF on Windows);
  02-install.sh gate `grep -qx '== RESULT: READY =='` then failed -> PREREQUISITES-NOT-READY. Fixed by writing bytes (LF). Test unchanged.
  Result: both pass (8/8, 40/40).
- 08.11 12:48 coordinator: OWNER 08.11 ~12:50 «страницу не ужимай» -> page-shrink work abandoned; uncommitted diff saved to private/housekeeping-20261108/a12-page-shrink-abandoned-20261108.patch (compact_gaps in build_sidebar_ui.py, a suspect of the 12:25-12:40 memory leak) and reverted. Commit 8a48e970 (qa Windows portability) kept.

## Step 6 - science cards on the page (2026-11-08, done)
- Source: private/science-methods-catalog.json (20 methods, checked 08.11). Copied into experiment_methods.json ->
  experimental_settings.cards (20 catalog + 3 product-only cards: rescue-stable, golden-phases, flap-fibonacci; origin marked).
  Every method has "card"; every Experiment-page catalogue entry is linked from exactly one card (validator EXP-CARD-*).
- Bug fix: parallel_recheck said "re-check the reserve" - the code (pair_auto.py late_recheck) re-checks the PRIMARY. RU+EN what
  and arm labels fixed ("after the preparation" / "in parallel with the preparation"); catalogue entry parallel-recheck clarified.
- UI: Experimental settings card and Experiment page method row show method name, science, plain description, what it changes
  (from the product default arm -> other arm; experiment: settings for the scientific periods or "nothing, shadow"); code id
  small grey. Help topic experimental-settings + docs/EXPERIMENTS.* generated (incl. "other scientific methods" list).
- Generated: build-experiments, build_sidebar_ui (reproducible), sync-documentation, bump-version --fingerprint-only.
  dashboard212.js unchanged 611 909 B (cards live in the lazy exp212.js: 100 747 -> 135 677 B).
- Tests: new asserts in test_experimental_ui.js (card name/science/description/changes per method RU+EN, code id grey, every
  Experiment-page method has its card, parallel recheck = primary) and test_experiments_data.py (EXP-CARD-* refusals).
- Checks: Node sweep router/tests/*.js 140/140 PASS; build-experiments --check, sync-documentation --check, bump-version --check
  (VERSION-CURRENT 2.1.0-alpha11-1), build_sidebar_ui rebuild = committed; page bound: dashboard212.js 611 909 B <= 615 658 B
  (headroom 3 749 B, unchanged); secret scan --staged OK. test_experiments_data 11/12 (1 = fcntl on Windows, same on base).
- Resumed after a VS Code restart at ~13:07; state was intact.
- Committed 1262e9ec, pushed to gitea (integ/a12-20261108).
- Side task: private/night-run-dev-20261108/predictions/predictions.json (dev copy; live original untouched, sha256 abe573a2...)
  updated from the catalog: parallel-recheck, fast-segment, turbo predictions; flap-halflife base 1333 -> 724. Listed in SWAP-NOTE.md
  (dev 617dae2b...). Dev selftest 166/166.

## Secret-scan alert fix (GitHub "Telegram Bot Token" in gl_sensors_cases.json, alpha10 fcefcfd7)
- History NOT rewritten (owner closes the alert as "used in tests"). Branch fix only.
- Fixture: gen_gl_sensors_cases.py builds the fake tokens at run time (1234567 + ':' + FAKE.., 9876543 + ':' + NOTREAL..) and writes the colon
  as the JSON escape :, so neither source nor gl_sensors_cases.json holds a token-shaped literal. Regenerated JSON.
- Masking still proven: test_gl_sensors.py 44 OK (2 skipped = no Lua on this PC); with TOKEN regex disabled in a scratch copy it fails (2 failures).
- scripts/secret_scan.py telegram_token rule widened to 5-12 digits : 30+ chars; allowlist rows no longer exempt telegram_token for the two
  fixture files. New test test_short_telegram_shapes_are_findings_unless_marked; tools/tests/test_secret_scan.py 27 OK.
- Docs: docs/SECRET-SCANNING.md (fixtures must not contain token-shaped literals). Whole working tree scan OK; HEAD tree still shows the old fixture (expected).

## Step 7 - R2: final install fixes + publish-worktree merged (2026-11-08)
- 316f2bcf merge fix/a11-install-fixes-20261107 @48f28f41 (7 commits, security review fixes). Conflicts:
  ai_prompt.inc.js = a11 prompt + the 18 alpha12 "Start Auto only on explicit request" edits re-applied (all found);
  error_rows_extra.inc.js = EXPERIMENT- row kept + widened SIGNATURE- row; help211.js kept as released (alpha11-1);
  docs/help212/qa json regenerated (sync-documentation, 901 codes); VERSION.json via bump-version --fingerprint-only.
- 8158a465 merge fix/publish-worktree-20261108 @82f1a7ba (no conflicts; CHAIN seq 154 alpha10-1, OTS proofs).
- Checks: sync-documentation --check, build-experiments --check, bump-version --check (alpha11-1) OK; build_sidebar_ui rebuild =
  committed; Node sweep 142/142 PASS; page dashboard212.js 611 909 B (unchanged, headroom 3 749 B to 615 658 B);
  test_install_all 37 / test_pc_prerequisites 24 / test_prerequisites 24 OK on Windows (POSIX cases skipped);
  in Linux container homensai-vpn-python39:night: 1 failure each in test_install_all (no curl in image) and
  test_pc_prerequisites (Debian 11 openssl<3) - identical on the a11 head itself, image-specific, not merge-caused.
  qa/test_publication_record 71 OK, qa/test_signing_ots 47 OK.

## Step 8 - R3: writer ownership alarm + manual clear (2026-11-08, 6cc48969)
- New writer_alarm.py / lua/writer_alarm.lua (same rules; shared cases router/tests/writer_alarm_cases.json, 14 cases):
  alarm when the WRITER-UNRESOLVED wait is >= 300 s in the same boot or writer-pending.json is unreadable; not for a finished
  writer (status file present) or a record of another boot. status.writer_alarm {code,since,age,command,damaged}: agent.py
  (monitor pass + status RPC) and monitor.lua (pass + page_fields).
- RPC writer_clear {confirm:true} (agent.py -> writer_alarm.clear; write ACL; rpc-list.json regenerated, LIST_SHA256 updated):
  control lock, WRITER-STILL-RUNNING while the recorded pid+starttime lives, removes record + marker, logs WRITER-CLEARED-BY-OWNER.
- Telegram: writer_notice (Python + Lua, same text/key, gated like the VENDOR-BUSY notice, one per record).
- Page: red bar + "Clear the stuck writer record" with confirmation (ui/views.js writerBanner/writerClear).
- Catalogue: WRITER-UNRESOLVED-ALARM, WRITER-STILL-RUNNING, WRITER-CLEARED-BY-OWNER + family WRITER-; Help topic writer-stuck RU/EN.
- Tests: test_writer_alarm.py 14 OK (container; Windows 14, 2 skipped), lua/test_writer_alarm.lua 3 OK, test_writer_alarm_ui.js PASS;
  Node sweep 143/143; container: test_status_server 38, test_telegram 7, telegram_outside, vendor_retry (py+lua), lua_speed_telegram,
  lua_monitor(+item2), lua_page_controls, fool_regressions, monitor_deployment, integrity_faults 57, lifecycle parity, Lua
  monitor_status/monitor_rpc/backend all OK. Generators --check OK (905 codes, 47 topics); fingerprint-only.
- Page: dashboard212.js 611 909 -> 614 460 B (+2 551), bound 615 658 B, headroom 1 198 B.

## Step 9 - R7: owner switches apart from Auto's in the network journal (2026-11-08, 26dca596)
- netjournal.py / lua/netjournal.lua: owner_time(events) (newest transition_source manual|test), observe(..., owner): a route change
  within OWNER_WINDOW 360 s of an owner event newer than the last used (+ OWNER_GAP 60 s) goes to new day fields osw/ort, not
  sw/rt/us; a late-written event moves the counted change (same day). Old journals without osw/ort load (0).
  advisor.summary pair + owner_switches/owner_returns (Py/Lua); agent.py + monitor.lua read the history before the journal pass.
- Page: auto-adaptation card line "Switches in the window: Auto a / b (away / back), unnecessary u · you: o / r" (ui/advisor.js).
- Tests: shared case 'owner-and-auto' (advisor_cases.json regenerated); test_network_advisor.py + OwnerOrAuto 5 tests -> 43 OK
  (container), lua/test_network_advisor.lua 13 OK; test_owner_switches_ui.js PASS; Node sweep 144/144; Lua monitor suites
  (pass, history, guard, fallback, wave3, accounting, status, rpc) OK; test_lua_monitor(+item2), gl_sensors OK.
- Page: dashboard212.js 614 460 -> 614 923 B; bound 615 658 B, headroom 735 B (no shrinking).
- Limitation (documented in netjournal.py): two owner actions closer than 60 s - the second counts as Auto.

## Step 10 - R4 + R5 merged (2026-11-08, 77fd0869)
- Merge fix/a12-recover-optionA-20261108 @258275cc (4846f174 recover() Option A + variant В, 17a9a076 formal model, 258275cc help/docs).
  Conflicts: VERSION.json (bump-version --fingerprint-only), qa/documentation-generated.json (sync-documentation, 905 codes, 47 topics).
- Checks: container python39 one at a time: test_pair_auto 54, test_boot_held, test_forward_resume, test_formal_fixes,
  test_autostart_restore, test_held_start_handover OK; Lua 5.1 test_stop_keeps_vpn 16, test_boot_held 29, test_forward_resume 33,
  test_auto_recovery 17, test_power_cut 21, test_formal_fixes 30 OK; ci_check.py --jobs 1: 11 profiles, 2 103 112 states, new=0
  xpass=0 xfail=0; trace_check --require-lua (container): steps=2746 new=0; Node sweep 144/144; sync-documentation/bump-version --check OK.
- Page: dashboard212.js 614 923 B (unchanged), bound 615 658 B, headroom 735 B.

## Step 11 - R6: «Вернуть как было» button (2026-11-08, 62cce2ad)
- restore_point.py (+ lua/restore_point.lua, same checks/codes; shared router/tests/restore_point_cases.json, 21 cases):
  restore_info (read ACL; rpcd dispatcher -> `lua restore_point.lua call restore_info`, agent.py on no answer) and
  restore_apply {confirm,file} (write ACL, agent.py): control lock; refusals ALREADY-RUNNING / MAINTENANCE / WRITER-PENDING /
  NO-COPY / COPY-CHANGED / COPY-DAMAGED (sidecar sha256, gzip, etc/config/) / NO-SYSUPGRADE; owner's Stop (auto_control.stop);
  journal /root/homensai-preinstall/restore-journal.log + logger; detached run: Telegram notice, re-check, sysupgrade -r,
  removes PERSIST/auto-resume.json, sync, reboot; failures PREINSTALL-RESTORE-FAILED. 02-install.sh writes backup.tar.gz.sha256.
- Page: lazy module restore212.js (router/ui/restore.js) loaded by ui/restore_hook.js; button in Settings -> System and
  diagnostics; confirmation names the copy (date, size, check) + "all settings replaced / Auto stopped, no self start /
  router reboots, page reloads / program stays". build_ipk, bump-version, qa/check_versions know restore<N>.js; VERSION.json
  ui_lazy_modules + fingerprint-only.
- Catalogue: 14 PREINSTALL-RESTORE-* rows (no eager titles: qa/export_lazy_titles.js), Help topic restore-as-it-was RU/EN,
  install guide sentence updated (919 codes, 48 topics).
- Tests: test_restore_point.py 15 OK (Windows + container), lua/test_restore_point.lua 24 OK, test_restore_ui.js PASS,
  test_status_server 38 OK (LIST_SHA256 updated), test_writer_alarm OK, test_package OK, qa test_documentation_current,
  test_ui_build_assertions OK, check_versions PASS; Node sweep 145/145. Same as base (not caused here): test_install_all
  1 failure (no curl in image), qa/test_version_current 2 failures (recorded kit size / no prerequisites in image).
- Page: dashboard212.js 614 923 -> 615 449 B (+526: hook + button + action), bound 615 658 B, headroom 209 B.

## Step 12 - R9: evidence manifest on the router + publish-reviewed takes releases/evidence (2026-11-08, ab7dabe6)
- 02-install.sh check_evidence: kit EVIDENCE-MANIFEST.json + .sig next to the package -> sha256 = verified head evidence_sha256,
  usign by the head entry key, "package_version" = EXPECTED_VERSION -> EVIDENCE-VERIFIED; refusals exit 29 (EVIDENCE-NOT-IN-CHAIN,
  -SIGNATURE-MISSING/-INVALID, -SIGNER-MISMATCH, -CHAIN-MISMATCH); linked head without manifest -> EVIDENCE-NOT-IN-KIT (told only).
- publish-reviewed.py: signed record may add releases/evidence/<pv>/ (manifest, .sig, files/; added only, needs <ipk>.sig);
  checked_signatures -> checked_evidence (PUBLICATION-EVIDENCE-MISSING/-INCOMPLETE/-SCOPE/-NOT-LINKED/-UNVERIFIED via
  report_manifest.verify_dir with reports from the same commit); assets EVIDENCE-MANIFEST.json(.sig).
- Catalogue family EVIDENCE- (no eager title), SIGNING-2026-11-03.ru.md limits updated (920 codes).
- Tests: qa/test_signing_install 38 OK (container, pyusign), qa/test_publication_record 75 OK (Windows); Node sweep 145/145;
  sync-documentation / build-experiments / bump-version --check OK.
- Not done (follow-up): install-all.sh/.ps1 do not download EVIDENCE-MANIFEST.json yet (manual kit or a copy next to the package).
- Page: dashboard212.js 615 449 B (unchanged by R9), bound 615 658 B, headroom 209 B; restore212.js 7 597 B.

## Step 13 - R8: experiment for the remaining methods merged (2026-11-08)
- Merge feat/a12-experiment-12-20261108 @cad38c23 (experiment_plan.py/lua parity, 305 shared cases; lazy exp212.js).
  Conflicts: router/error_rows_extra.inc.js (EVIDENCE- family kept + the widened alpha12 EXPERIMENT- row from the branch);
  VERSION.json / qa/documentation-generated.json / help212.js regenerated (build-experiments, build_sidebar_ui,
  sync-documentation 920 codes 48 topics, bump-version --fingerprint-only).
- Tests (container python39, 1 GB, one at a time): test_experiment + test_experiment_plan + test_experiments_data 52 OK;
  lua/test_experiment_plan.lua EXPERIMENT-PLAN-LUA-OK 305; Node sweep 145/145; generators --check OK.
- Page: dashboard212.js 615 449 B (unchanged), bound 615 658 B, headroom 209 B.

## Step 14 - R10/R11: diagnostic cache + formal --diag-view merged (2026-11-08)
- Merge feat/a12-diag-cache-20261108 @83055082. Conflicts: tools/formal/README.md (R4 paragraph + diag-view paragraph kept),
  tools/formal/tla/SHA256SUMS (tlc_check.py --update-manifest: Supervisor.tla of integ, gen_cfg.py of the branch),
  VERSION.json / qa/documentation-generated.json regenerated (generators, fingerprint-only).
- Stale test fixed: test_native_control expected read ACL without restore_info (R6 added it; failing since 62cce2ad).
- Tests (container python39, 1 GB, one at a time): lua test_diag_cache 19, test_late_switch.lua 19; test_diag_view +
  test_late_switch + test_lua_backend 36 OK; manual_control 26, manual_dispatch 18, manual_native_boundary 5,
  mt3000_manual_platform 30, native_control 12, native_failure_diagnostics 3, native_platform 13, native_switch 32,
  native_supervisor 4, package 8, package_lifecycle 5, pair_auto 54, status_server 38 OK.
  ci_check.py --jobs 1: 12 profiles, 2 188 936 states, new=0 xpass=0 xfail=0; trace_check --require-lua: 2746 steps new=0;
  Node sweep 145/145; generators --check OK.
- Page: dashboard212.js 615 449 B (unchanged), bound 615 658 B, headroom 209 B.

## Step 15 - R16/R17: TCP RST opt-in, F-44 under Lua, Lua history parity merged (2026-11-08)
- Merge feat/a12-rst-f44-20261108 @089fbb4c. Conflicts only in generated files (VERSION.json, qa/documentation-generated.json,
  qa/legacy-page/dashboard.js) -> regenerated (sync-documentation 922 codes, build_sidebar_ui, fingerprint-only).
- PAGE SIZE (owner «страницу не ужимай»): the two new rows ACCELERATION-PREPARE-STEP-FAILED / -TIMEOUT would have made
  dashboard212.js 615 711 B > bound 615 658 B. Nothing was shrunk: both rows now come lazily with the help module
  (qa/export_lazy_titles.js, as PREINSTALL-RESTORE-*); the page shows the code, help212.js carries the row.
  dashboard212.js back to 615 449 B (headroom 209 B).
- Tests (container python39, 1 GB, one at a time): lua test_auto_flow_reset 59, test_backend_prepare_rst 10, test_diag_cache 19;
  test_flow_reset 19, test_acceleration_prepare 7, test_lua_history 19, test_native_switch 32, test_lua_backend 9,
  test_native_history 19 OK; Node sweep 145/145; generators --check OK.

## Step 16 - R12 C history journal merged + optional C journal in the package (2026-11-08)
- Merge feat/a12-c-history-20261108 @e5f4b928 (conflict: HISTORY-JOURNAL doc, both sections kept).
- OWNER DECISION 08.11: no hv-core in C (R13 dropped); the C journal ships OFF by default as an optional acceleration:
  `option c_history '1'` -> lua/history.lua hands each record to /usr/lib/homensai-vpn/bin/hv-history record (lua/c_journal.lua,
  wired in the auto.lua and hv_core.lua envs); option absent/0 -> Lua as before; any C failure -> Lua writes the event itself,
  log HISTORY-C-MISSING / -TIMEOUT / -REFUSED <code> / -FAILED. Python fallback always writes itself. The shipped config is
  not changed (conffile). Binary: reproducible aarch64 static build (c/tools/router-build.sh, offline SDK), sha256 2ef7cab2...
- Page: the HISTORY-C- family row is lazy (qa/export_lazy_titles.js); dashboard212.js 615 449 B unchanged (bound 615 658 B).
- Tests: see c/A12-C-HISTORY-PROGRESS.md steps 10-11 (x86 and aarch64-under-qemu parity 19/19 each).
- Coordinator CI input handled: test_native_control ACL fixed in step 14 (restore_info; channel_import belongs to the
  plain-OpenWrt branch, not in integ); test_sys.lua: 3 s waits turned into 20 s deadlines (pass 3x under 6 busy loops as
  user 65534); package size bound: see the separate commit after this one.

## Step 17 - package-size bound (separate commit 6750e424) + texts merged (2026-11-08)
- Pristine copy payload.tar.gz measured 2 206 431 B > 2 MiB bound (alpha11 base ~1.98 MB). Growth = features (hv-history
  +74 KB gz, Help module +56 KB, experiments +25 KB, restore +11 KB). Bound raised to 2.5 MiB (2 621 440 B, ~19 % headroom)
  in its own commit: owner to confirm, revert to restore 2 MiB.
- Merge fix/a12-texts-20261108 @80b7d5d6 (error/Help texts after the DeepSeek review). Conflicts only in generated files ->
  regenerated. Page: dashboard212.js 615 449 -> 615 466 B (two RU strings), bound 615 658 B, headroom 192 B. Node 145/145.

## Step 18 - R15 Gitea server-side CI merged + final light sweep (2026-11-08)
- Merge feat/a12-gitea-ci-20261108 @75c3b531 (no conflicts): tools/tests/test_gitea_ci 9 OK; generators --check OK.
- Final sweep on this tree: Node 145/145; ci_check.py --jobs 1: 12 profiles, 2 188 936 states, new=0 xpass=0 xfail=0;
  trace_check --require-lua: 2746 steps new=0; sync-documentation/build-experiments/bump-version --check OK (923 codes, 48
  topics); secret scan --tree SECRET-SCAN-OK; dashboard212.js 615 466 B <= 615 658 B (headroom 192 B).
- The 2.5 MiB pristine bound stays its own commit 6750e424 (owner to confirm).

## Step 19 - R18/ROADMAP 7 plain OpenWrt merged; pre-existing red tests fixed (2026-11-08)
- Merge feat/a12-plain-openwrt-20261108 @db42ab88 -> 493ef850. Conflicts: agent.py (platform_kind + route_reads; route_binding
  keeps R10 cached reads and the plain device-only binding), qa/export_lazy_titles.js (both lazy families), test_integrity_faults
  (integ 2.5 MiB kept, branch 2.25 MiB dropped), generated files regenerated (935 codes, 48 topics). 7de1e957: VERSION.json
  ui_lazy_modules lost in the resolution, restored from bump-version.shipped_lazy_modules() (vpnadd212.js).
- PAGE: before any raise, both lazy hooks share one loader lazyOpen(), model row reads VER().plain, PLAIN-OPENWRT-MONITOR-ONLY
  title lazy -> dashboard212.js 615 993 B, still 335 B over 615 658 B without removing a feature/text. The 49.1 % bound
  (616 914 B) is ONLY in the separate commit b361a212 (owner to confirm; revert = 49 %). Branch bug fixed in passing: its
  test_approved_ui.js comment had swallowed the legacy 66 % assertion.
- 65f2f77c: the 20 ovpn*.ovpn fixtures were never committed (.gitignore *.ovpn) -> test_vpn_import red in clean checkouts;
  committed (FAKE material, allowlisted by exact glob); functools added to python_modules (R10 import).
- 138604f3: ROOT CAUSE of test_agent_ping_integration / test_agent_website_integration (and latent test_agent_speed_integration):
  time.sleep patched process-wide; the boot-resume daemon thread's first sleep set STOP before the first pass. Tests stub
  boot_resume.start_thread; no assertion weakened. LuaSuites now passes test_experiment_plan.lua its arguments + marker.
- NOTE: the repo pre-commit hook runs bump-version.py; a commit with a stale fingerprint gets a VERSION BUMP. Happened once
  locally (86d9bbe5, never pushed) and was undone (reset to b361a212, recommitted after --fingerprint-only). Version stays
  2.1.0-alpha11-1.
- Tests (container python39, 1 GB, one at a time): plain_openwrt+vpn_import+prerequisites 82 OK; status_server+native_control+
  package+package_lifecycle+sdk_staging+config_mode+integrity_faults 128 OK (1 skip); agent, icmp_ping, inventory_strict_numbers,
  lua_backend, lua_live_probe, lua_monitor(+item2), monitor_deployment, mtu_check, probe_target_log, website_response,
  diag_view, late_switch, native_switch 236 OK; agent_speed/ping/website_integration + boot_resume 21 OK (3 runs);
  test_lua_fast_policy.LuaSuites OK; tools test_secret_scan 27 OK; Node sweep 146 files (all pass after b361a212).

## Step 20 - R14 remainder: plain-OpenWrt channel buttons (2026-11-08, 71390706)
- OWNER (coordinator 08.11): main page bound 49.1 % = 616 914 B confirmed; b361a212 stays (not temporary).
- Lazy panel in vpnadd212.js (open({ch,st})): per channel state + «Поднять / Опустить / Переподнять», confirmation (Down =
  danger), plain_channel RPC (Lua primary, Python fallback; unchanged), done / PLAIN-CHANNEL-* reason / lost answer = unknown,
  BUSY guard, disabled channel = Down only. Main page: one button in Settings -> System, only when VER().plain; GL unchanged.
  Help topic not-supported: new RU/EN step; docs regenerated (935 codes, 48 topics).
- Tests: test_vpnadd_ui.js PASS (+R14 block via the shipped page harness and the module); Node sweep 146/146;
  qa test_documentation_current 3 OK, qa test_ui_build_assertions 9 OK; generators --check OK; fingerprint-only.
- Page dashboard212.js 616 241 B <= 616 914 B (headroom 673 B); vpnadd212.js 12.3 KB -> ~17 KB (lazy).
- Not verified: the panel in a real browser / on a plain-OpenWrt router (node harness only).

## Step 21 - review-small merged + final full sweep (2026-11-08)
- Merge fix/a12-review-small-20261108 @e10095f7 -> 5fa41c3b (conflict qa/export_lazy_titles.js: FLOW-RESET-RST- kept with the
  plain families; generated files regenerated, 939 codes; package-hooks.mk regenerated = merged; root PROGRESS.md moved to
  router/tests/A12-REVIEW-SMALL-PROGRESS.md).
- 0701d4a0: test_pc_prerequisites (OpenSSL 1.1 in the image; script needs 3.0+) and test_install_all (online half downloads the
  published kit list) skip with the precondition stated; both failed on the base already; no assertion weakened.
- Full sweep on this head (container python39, 1 GB, one job at a time):
  router/tests discover 3003 tests in 2043 s: all green except test_c_history (150 = environment: the local, git-ignored
  c/build/hv-history needs GLIBC 2.33+; the image has 2.31) -> test_c_history 19/19 OK in homensai-vpn-python311 (glibc 2.36)
  with the same binary (built 18:06 after the last C source change 15:25); after 0701d4a0 test_pc_prerequisites +
  test_install_all 61 OK (6 skips).
  qa discover 595 tests: 3 failures = the same on the base (test_test_history: releases/ has alpha12 notes, VERSION still
  alpha11; test_version_current x2: the released alpha11 kit values; both resolve with the alpha12 release bump, which is not
  this agent's step). tools/tests 113 OK (27 skips). Node sweep 146/146.
  ci_check.py --jobs 1: 12 profiles, 2 188 936 states, new=0 xpass=0 xfail=0; trace_check --require-lua: 2746 steps new=0;
  generators --check OK (sync-documentation 939 codes / 48 topics, build-experiments, bump-version VERSION-CURRENT
  2.1.0-alpha11-1, build_sidebar_ui rebuild = committed); secret scan --tree HEAD SECRET-SCAN-OK (2999 files).
- Sizes: dashboard212.js 616 241 B <= 616 914 B (49.1 %, owner-confirmed; headroom 673 B); vpnadd212.js 19 604 B (lazy);
  pristine payload.tar.gz 2 257 911 B <= 2 621 440 B (2.5 MiB, owner-confirmed; 86 %).

## Step 22 - R23 F-155 merged (2026-11-08, 16a016f6)
- Merge fix/a12-f155-20261108 @f6f66556 (from local 4db9ca4e) -> 16a016f6. Conflicts only in generated files: VERSION.json
  fingerprint, qa/documentation-generated.json (integ side, then build_sidebar_ui.py + sync-documentation.py, 942 codes /
  48 topics; bump-version --fingerprint-only, 2.1.0-alpha11-1). F-155 rows PAIR-STATE-FLASH-UNWRITABLE, BOOT-RECOVERY-STEP,
  ROLLBACK-BOOT-RETRY stay lazy (error_rows_extra.inc.js; titles eager as on the branch).
- dashboard212.js 616 716 B <= 616 914 B (headroom 198 B).
- Affected suites (python39, 1 GB, one job): 964 tests (pair*, auto_control, trace*, boot*, held, *control*, lifecycle,
  recovery, formal, flow_reset, test_lua*, *live*, outside, monitor*, fault*): OK except a loader artefact of
  test_activation_recovery when imported as tests.<name> (it imports a sibling module) -> run from tests/: 11 OK.

## Step 23 - R24 fuzz findings F2 / F1 / 64K fixed in both twins (2026-11-08)
- F2: OpenVPN plan commits ['network','openvpn'] (the inert proto-none interface first, the live openvpn section last).
  apply() (vpn_import.py + lua/vpn_import.lua) compensates a config committed before a failure (uci delete of the sections
  the plan created + commit); a failed revert or compensation -> VPN-IMPORT-ROLLBACK-INCOMPLETE with the files kept (no
  section ever points to a removed file); otherwise VPN-IMPORT-WRITE-FAILED with nothing left.
- F1: an inline block closes only with the tag exactly as opened (<ca>...</CA> -> OVPN-IMPORT-INLINE-UNCLOSED, the line of
  the wrong close tag); shared cases inline-close-tag-other-case(+check-only) in vpn_import_cases.json (generator).
- 64K: MAX_REQUEST = 6 * 48 KiB + 16 KiB = 311 296 B (worst JSON escaping \u00XX of a legal file + credentials):
  channel_import.lua reads the whole request up to it (loop), the rpcd dispatcher hands channel_import head -c 311297,
  agent.py reads MAX_REQUEST+1 for channel_import (rpc_input.decode_request(limit)); beyond -> VPN-IMPORT-TOO-LARGE.
- Docs via generators: VPN-IMPORT-* family row (ROLLBACK-INCOMPLETE, manual removal steps, request size), wizard text in
  ui/vpnadd.js -> vpnadd212.js (lazy); page unchanged 616 716 B.
- Tests: test_vpn_import 24 OK in python39 (new: ApplyFaults - every execute step failing alone, in pairs and from k on,
  against a UCI model, OpenVPN/WireGuard/legacy order, 300+ items, Lua makes the same calls; RequestSize - agent.py and
  dispatcher; LuaCli 64K + exact limit). Against the pre-fix product the new tests fail (3 F, 6 E).
- Not verified: the uhttpd/ubus transport of a > 64 KiB request on a real router (no router access).

## Step 24 - R25 flow offload refused at Start; existing_leaks narrowed (2026-11-08)
- Fault matrix 100k on f6f66556 (combos 27, 90, 115, 119, 170, 196; 133/188 = a second Start after Stop): with firewall flow
  offloading on, Start answered accepted (auto_prepare cannot repair it, pair_auto.request has no preflight) and the next
  pass withdrew the intent (failure_code only in the status, not in the reply). Now auto_control.start and
  control_request.start refuse a pair Start with FLOW-OFFLOAD-ENABLED right after auto_blocker, before any hand-over,
  preparation or intent (native_switch.flow_offload_blocker = the rule of choose(); Lua control_request.flow_offload_blocker,
  same edge cases: unreadable rows -> no answer, begin()'s choose() keeps the final word). A session already RUNNING when
  offload appears publishes BLOCKED with FLOW-OFFLOAD-ENABLED (unchanged). The code already has its catalogue row
  (ERROR_CODES.md, Help "The Auto button refuses to start"); no new text, page unchanged 616 716 B.
- trace_expected.json existing_leaks LEAK:other-running carries tests ["test_forward_resume"]; trace_check.leak_listed
  accepts the leak only when every test showing it is named (any other test is RED, named in the line).
- Tests (python39): test_lua_control_request 9 OK (new R25 cross-check Lua = Python on 5 policies + choose() rule; Lua suite
  test_control_request.lua with the new R25 case); auto_control/native*/trace*/maintenance*/integrity/preparation*/
  lua_contracts/lua_wiring/boot_resume/formal: 365 OK (1 skip); tools/tests test_formal_ci 14 OK (leak_listed);
  trace_check --require-lua: 2746 steps new=0, LEAK:other-running 70 x only in test_forward_resume.
- Harness note: the fault matrix injects accel_flow through preflight/diagnostic patches only; to see the new refusal it must
  also put flow_offloading='1' into backend.policy()['firewall_defaults'] (harness side, not changed here).

## Step 25 - full sweep on 18e59e0f (2026-11-08)
- router/tests discover (python39, 1 GB, one job): 3018 tests in 1103 s, 150 failures = all test_c_history (environment:
  the git-ignored c/build/hv-history needs GLIBC 2.33+, the image has 2.31; 290 GLIBC lines), 9 skips; nothing else red.
  test_c_history in homensai-vpn-python311 (glibc 2.36), same binary (built 18:06): 19/19 OK.
- qa discover (python39): 595 tests, 159 skips, 3 failures = the known alpha12-bump waiters (test_test_history
  test_every_release_note_and_package_appears; test_version_current x2), unchanged.
- tools/tests: 115 OK. Node sweep from the repo root: 146/146.
- ci_check.py --jobs 1: 12 profiles, 2 188 936 states, new=0 xpass=0 xfail=0 (135 s).
- trace_check --require-lua: 2746 steps new=0; LEAK:other-running 70 x only in test_forward_resume (narrowed rule).
- generators: sync-documentation --check (942 codes, 48 topics), build-experiments --check (19 methods), bump-version --check
  VERSION-CURRENT 2.1.0-alpha11-1, build_sidebar_ui rebuild = committed, package_hooks rebuild = committed,
  gen_vpn_import_cases rebuild = committed. secret_scan --tree HEAD SECRET-SCAN-OK (3003 files).
- Sizes: dashboard212.js 616 716 B <= 616 914 B (headroom 198 B); vpnadd212.js 20 089 B (lazy); pristine payload.tar.gz
  2 266 103 B <= 2 621 440 B (86.4 %).
- Not verified: anything on a router (no router access): the > 64 KiB channel_import request through uhttpd/ubus/rpcd, the
  R25 refusal on a router with flow offloading, the F-155 flash cases on real flash.
