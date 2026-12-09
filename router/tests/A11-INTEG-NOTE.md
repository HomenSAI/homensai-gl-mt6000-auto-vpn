# alpha11 integration (integ/a11-20261107), 07.11.2026

Base: integ/a9-night-20261107 = f97df750 (alpha10 release record, 2.1.0-alpha10-1). Version stays 2.1.0-alpha10-1
(fingerprint re-recorded after every step, no bump). No push, no router. Commits with `git -c core.hooksPath=.githooks`.

## Merges (no-ff, in order)

| # | Branch | Commit | Conflicts | Resolution |
|---|---|---|---|---|
| 1 | fix/a11-install-fixes-20261107 | 28fbdb6b | VERSION.json | ours + `bump-version.py --fingerprint-only` |
| 2 | feat/a11-experimental-settings-20261107 (contains feat/a11-experiment-page-20261107, checked with merge-base --is-ancestor) | 3369f850 | VERSION.json, qa/documentation-generated.json, qa/legacy-page/dashboard.js, dashboard211.js | all generated: ours, then regenerated; VERSION.json keeps the record and gains the `exp211.js` lazy module |
| 3 | feat/a11-help-page-20261107 (based on b26b02d2) | 7ad12707 | VERSION.json, docs/AI-INSTALL.*, docs/INSTALL.*, qa/documentation-generated.json (generated); router/ai_prompt.inc.js, router/ui/app.css, router/ui/views.js (hand) | see below |

All generated files are regenerated after every merge (build-experiments, build_sidebar_ui, package_hooks,
sync-documentation), never hand-merged. Line-ending-only differences of the regenerated files were dropped.

### Merge 3 details
- views.js: navA keeps the Experiment item and gets the Help `aria-current` marks (`HV.page===p[0]&&!HV.help`, help
  button current when the Help page is open); the boot hash accepts `#exp` and `#help/...`; boot keeps the G12 retry
  poll (install fixes) after the Help `hashchange` and "/" / Ctrl+K listeners.
- app.css: both blocks kept (experimental settings `.xs/.xpm`, Fibonacci `hp-*` Help page styles).
- ai_prompt.inc.js: the install-fixes guide content is kept; the help-page owner rule replaces the Start wording in both
  languages: "Start Auto only when I explicitly ask" (examples "start Auto" / "turn Auto on"; RU «включи Auto» / "start
  Auto"), show the step, press Start after my yes, confirm from a fresh status (ACK or queued is not a start); without an
  explicit request never press Start; never set native_enabled by hand; terms not accepted -> do not start. Install
  guide items, the intro and the final report wording say the same.
- The help branch had edited the frozen alpha9 artifacts dashboard210.js, help210.js, ui176.css (its base predates the
  211/177 rename): they stay exactly as released.

## Integration fixes (small commits)
- d70a3065: EN prompt example "turn Auto on" (the help branch's later commit a3830f4f; test_monitor_ui.js /
  test_english_ui.js expect Latin-only EN text).
- b85549c9: page size. After the three merges dashboard211.js was 618 544 B > bound 615 658 B (49 % of alpha51; the
  help/experimental estimate of 615 485 B did not include the install fixes' +3.1 KB). Bound unchanged. Comments only:
  build_sidebar_ui.py leaves the leading file-documentation comment of each router/ui file out of the shipped page
  (stays in the source; -2 220 B); the comments newly added by the alpha11 branches shortened (-795 B). Result
  615 529 B (129 B headroom).
- a9107014: D-1 (MT3000 UI check, coordinator request): `.hvx .ch .nm{overflow-wrap:anywhere;min-width:0}` in
  router/ui/app.css; a long host name (de1469.nordvpn.com.tcp) wraps inside the reserve card at 1366 px. Only ui177.css
  changes; dashboard211.js stays 615 529 B.
- 4c879ff4: requirements.json and the 00-prerequisites.sh table name the stdlib module `statistics` (experiment.py imports
  NormalDist; the install-fixes single-source list did not know the experiment engine). The package depends on full
  python3, which ships statistics/decimal/fractions.
- 5843252b: test_help_search_ui.js: the version index head is the newest releases/v2.*.md (2.1.0-alpha10 since its
  release record), not a fixed alpha9; "network journal" must still find 2.1.0-alpha9.

## Sizes (bytes)
| File | alpha10 record | after merge 1 | after merge 2 | after merge 3 | final |
|---|---|---|---|---|---|
| dashboard211.js | 611 584 | 614 642 | 615 655 | 618 544 | 615 529 |

Other generated modules at the end: help211.js 1 164 823 B (alpha10 988 920), exp211.js 100 747 B (new),
ui177.css 61 281 B (alpha10 48 001).

## Tests (Docker homensai-vpn-python39:night, root container, complete tree; Node 24 locally)
- Node: every router/tests/*.js: 141/141 pass (after 5843252b).
- Lua: router/tests/lua/test_*.lua with lua5.1: 88/88 pass.
- Router Python suite: 2 748 tests; 4 known container-only failures (test_failure_matrix.Settings x2,
  test_priority_recovery / test_setup_config pending_delta: RPC-RATE-LIMIT as root) + test_prerequisites
  statistics (fixed in 4c879ff4; the affected modules rerun: 229 tests OK).
  Final run on 4c879ff4 (complete tree): 2 748 tests, only the 4 known container-only failures.
- Node final run on 4c879ff4: 141/141 pass.
- QA (qa/ unittest discover): 580 tests, 2 failures in test_version_current (test_substituted_identities_are_refused,
  test_unbuilt_kit_refuses_before_anything_else). Pre-existing on the alpha10 release record f97df750 itself (same two
  failures there): they expect the unbuilt kit (EXPECTED_SHA zeros, EXPECTED_SIZE=0) that the release record filled;
  the alpha11 version bump zeroes the kit again. Not changed here.
- privacy_audit PASS (2 839 files, run locally: the container has no git); sync-documentation --check, build-experiments
  --check, bump-version --check, check_versions PASS; secret_scan --tree HEAD OK.
