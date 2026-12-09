# alpha11 release progress (integ/a11-20261107, 07-08.11.2026)

Goal: released and recorded 2.1.0-alpha11-1 (install on the MT3000 ~08:30 Berlin; record commit before 07:30).
No router, no GitHub, no signing. Push to gitea only. Commits with `git -c core.hooksPath=.githooks`.

## Step 1: merge fix/a11-stop-keeps-vpn-20261107 (5d073cf6)
- [x] 56efb60c merge (no-ff). Conflicts only in generated files (VERSION.json, qa/documentation-generated.json,
  qa/legacy-page/dashboard.js, dashboard211.js): ours + regenerated. dashboard211.js 616 473 B (> bound 615 658 B).
- [x] 63113500 size: build_sidebar_ui.py leaves every comment out of the shipped page (router/ui_extract.py
  strip_comments, token sequence verified unchanged; first attribution line kept). 616 473 -> 605 271 B, headroom
  10 387 B, bound unchanged, nothing removed. test_csp_ui.js anchor without its trailing comment.
- [x] Lua 89/89 (Docker python39:night, lua5.1). Node 141/141 local (Node 24).
- [x] router Python suite (Docker python39:night, root): 2 762 tests, only the 4 known container-only failures
  (test_failure_matrix.Settings x2, test_priority_recovery / test_setup_config pending_delta: RPC-RATE-LIMIT as root).
- [x] qa: CI image python311:local as nobody showed qa/test_signing_lab AllDrills FAIL (PREREQUISITES-NOT-READY: the
  install-fixes gate in 02-install.sh; the signing lab's simulated router had no kit/prerequisites.txt) -> bcd25e74 fixes the
  lab tooling; signing lab + signing install + CI coverage: 83 tests OK in the CI image. On the Windows host qa also shows
  test_offline_ci_coverage (backslash paths, host-only) and the 2 known test_version_current kit failures.
- [x] secret_scan --tree HEAD OK; sync-documentation --check, build-experiments --check, bump-version --check,
  check_versions PASS.
- [x] pushed gitea integ/a11-20261107 = bcd25e74.
- [x] offline-ci rehearsal PASS (receipt .git/handoff/ci-5fb5623c...-f890a75e....receipt.json; TLC PASS): worktree C:\homensai\wt\a11-rehearse, branch tmp/a11-rehearse-20261107 (local only, never
  pushed) = 9676ba9b + the release bump + notes (5fb5623c); TLC PASS, containers running.

## Step 2: install-fixes E-1..E-9 (coordinator trigger received ~21:50)
- The branch's first part reached the integration as the single-parent commit 28fbdb6b (squash; = branch 80cb61cc).
  A plain merge of 07f8a956 therefore conflicts on every install file (add/add). Done instead: `git merge --no-ff
  --no-commit`, `git read-tree --reset -u HEAD` (ours), `git apply -3` of exactly `git diff 80cb61cc 07f8a956` without
  the generated files, router/ai_prompt.inc.js by `git merge-file` (ours/80cb61cc/theirs; the one conflict = the two
  AI_PROMPT lines: the Help page's Start rule kept, the branch's new sentences added by a sentence-level resolver),
  rpc-list.json regenerated from agent.rpc('list') of the integrated agent (python39 container; experiment RPCs
  included), all generated files regenerated, fingerprint recorded. Every non-generated file equals the branch tip except
  the ones the integration changed too (00-prerequisites.sh `statistics`, 02-install.sh kit record, ROADMAP item 5,
  test_status_server.py LIST_SHA256, views.js, error_rows_extra.inc.js, ai_prompt.inc.js).
- [x] e8c13fc4 merge (parents 9676ba9b, 07f8a956). dashboard211.js 606 176 B (headroom 9 482 B); help topics 46.
- [x] Node 141/141; secret_scan tree OK; sync-documentation / build-experiments / bump-version --check, check_versions PASS.
- [x] Lua 90/90 (python39:night). Router Python suite (python39:night, root): 2 772 tests OK (the 4 former container-only
  failures are gone with 959dbc53). qa in the CI image (python311:local, nobody): 580 tests, only the 2 known
  test_version_current kit failures (kit still holds the alpha10 record; the release bump zeroes it).
- [x] pushed gitea integ/a11-20261107.
- Coordinator 22:15: one more docs/prompt batch (P1-P10) on fix/a11-install-fixes-20261107 by ~00:30; fetch and merge it
  before the release bump if present; without it after 01:00 (noted then).
- [x] 1424dc6e merge of a4e4d16e (P1-P10; coordinator ~22:40): error_rows_extra.inc.js keeps both family rows
  (EXPERIMENT- and SIGNATURE-/CHAIN-); ai_prompt.inc.js AI_PROMPT lines = ours + exactly the branch's sentence changes
  (sentence diff verified equal). dashboard211.js 606 176 B. Node 141/141; Docker Python+Lua run on 1424dc6e started.

## Step 3: release
- [x] 43e0180f release bump 2.1.0-alpha10 -> 2.1.0-alpha11 (bump-version.py with the recorded fingerprint marked stale
  first, since every step had recorded it): dashboard212.js / ui178.css / help212.js / exp212.js / pick212.js; the
  211/177 files stay frozen as generated; kit EXPECTED_SHA/SIZE zeroed (KIT-UNAVAILABLE until the record).
- [x] releases/v2.1.0-alpha11.md (RU first, then EN; changes since 2.1.0-alpha10; known limits; licence + contact),
  docs/CURRENT-STATE.* -> alpha11; help212.js version index head = 2.1.0-alpha11; audit_documentation PASS;
  check_versions PASS (kit unavailable-until-packaged). Node 141/141. dashboard212.js 606 176 B (headroom 9 482 B).
- [ ] offline-ci.ps1 on the notes commit (python311:local + python39:night), build in python39:night, record commit.
