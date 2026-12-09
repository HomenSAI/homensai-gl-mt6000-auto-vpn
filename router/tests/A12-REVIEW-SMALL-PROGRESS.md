# fix/a12-review-small-20261108 — progress
Base 73f0b1e2 (integ/a12-20261108). Worktree C:\homensai\wt\a12-review-small.
- [x] 1a remove() in flow_reset.lua/.py + shared cases (flow_reset_cases.json "remove") + tests written
- [x] 1b wiring: backend.lua/native_switch.py rst_off() in unguard; init.d stop_service; prerm (package_hooks.py -> package-hooks.mk regenerated); emergency remove-guard
- [ ] tests run
- [ ] 2 C journal without timeout
- [ ] 3 docs rows
- [ ] full checks, commits, push
- step1 code+tests green (test_flow_reset 22, test_auto_flow_reset 70, test_backend_prepare_rst 11); step2 code+test (test_c_journal 7); rows added in error_rows_extra.inc.js (not yet regenerated)
- docs rows FLOW-RESET-RST-{DONE,FAILED,NO-TOOL,TIMEOUT} in error_rows_extra.inc.js + qa/export_lazy_titles.js exclusion (lazy); HISTORY-C-MISSING row text covers missing timeout; generators run; dashboard212.js 615466 B (unchanged); fingerprint-only done
- next: full test runs, commits, push
