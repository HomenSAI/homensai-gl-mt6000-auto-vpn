<!-- doc-role: working-note -->
# A12 — R8: experiments for the remaining 12 scientific methods (progress)

Branch `feat/a12-experiment-12-20261108` from `integ/a12-20261108` @ be53ce6d. No router, no GitHub, no version bump
(`bump-version.py --fingerprint-only` only).

| Step | What | State | Commit |
|---|---|---|---|
| 1 | Catalogue: 12 new methods (save groups, availability, metrics, priors, conflict ADVISOR-AUTO) + Python engine/control/advisor writes | done | e9bc907a |
| 2 | Lua twin experiment_plan.lua + 305 shared cases (Python and lua5.1 pass) | done | 56085c8f |
| 3 | Page (lazy exp212.js only): 20 methods, science card, disabled state with reason/code, start guard | done | d79f92b7 |
| 4 | Help + docs RU/EN generated from the catalogue, error-family text | done | 632653eb |
| 5 | Design note, progress | done | this commit |

## Tests (08.11.2026)
* Node: all 138 `router/tests/test_*.js` pass (one at a time, 120 s timeout each).
* Python (container homensai-vpn-python39, 1 GB): test_experiment (37), test_experiment_plan (Lua half included,
  `EXPERIMENT-PLAN-LUA-OK 305`), test_experiments_data, test_fast_switch, test_native_control, test_network_advisor,
  test_status_server, test_setup_config, test_setup_detector, test_package: 240 OK, 1 skipped.
* Host: bump-version --check VERSION-CURRENT, qa/check_versions PASS, sync-documentation --check, build-experiments
  --check, privacy_audit PASS.

## Sizes
* dashboard212.js 614 923 B — unchanged (no hook needed: the page already loads exp<N>.js).
* exp212.js 135 677 → 137 594 B (lazy). help212.js 1 374 577 → 1 388 660 B (lazy).

## Left / honest limits
* The runner is still the single Python helper (by design); the Lua twin covers the planning decisions with parity.
* `server-pick-bayes` primary measure is probe load (no per-channel server-change counter in the live measures yet).
* Not run on a router (no router work in this task).
