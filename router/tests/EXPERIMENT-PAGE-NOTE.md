<!-- doc-role: working-note -->
# Experiment page «Эксперимент» (2.1.0-alpha11) — design, state, tests

Branch `feat/a11-experiment-page-20261107` (base `integ/a9-night-20261107` @ 98c9df38: the experimental-settings branch had
no commits when this work started). No push, no router, version not bumped (`bump-version.py --fingerprint-only` only).

## What it is

An on-router experiment: the user picks one scientific method (or a position of the science curve), a duration (1 h, then
1…14 days), a reporting period (1 h / 6 h / 1 day) and optionally Telegram reports, presses «Запустить эксперимент»; the
router compares the method with the owner's settings on live traffic and shows the result. «Остановить эксперимент» asks
for confirmation («Вы уверены, что хотите прервать эксперимент? Прошло X, осталось Y.»), restores the owner's settings
exactly and keeps every collected number (partial result marked «прерван»).

## Files

| File | Role |
|---|---|
| `router/files/usr/lib/homensai-vpn/experiment_methods.json` | catalogue: methods (kind, design, state, primary/secondary metrics, effect), metrics, priors, conflicts, science curve |
| `router/files/usr/lib/homensai-vpn/experiment.py` | pure engine: power calculation, curve, arms, schedule, streaming detectors (shadow), live tracker, statistics, report, flash compaction, Telegram text |
| `router/files/usr/lib/homensai-vpn/experiment_control.py` | RPC `experiment` / `experiment_start` / `experiment_stop`, runner process, boot resume, settings apply/restore, guards, Telegram |
| `agent.py` (dispatch + `list` signatures), `acl.d` (read `experiment`, write `experiment_start`/`experiment_stop`), `init.d` (one background line: `experiment_control.py boot` when `/etc/homensai-vpn/experiment.json` exists) | wiring |
| `router/ui/experiment.js` + `router/ui/experiment.css` | the page (optional module `homensai-vpn/exp<N>.js`, stylesheet appended to `ui<N>.css`) |
| `router/ui/exp_hook.js` + 6 small edits in `router/ui/views.js` | loader in the main page (menu entry «Эксперимент» in the simple view, tab «∿ Эксперимент» in the console, `#exp`) |
| `router/build_sidebar_ui.py`, `router/build_ipk.py`, `scripts/bump-version.py`, `qa/check_versions.py` | build/ship the third optional module (`EXP={n:'homensai-vpn.exp<N>'}` is the reference the package builder follows); VERSION.json declares `homensai-vpn/exp211.js` |
| `router/error_rows_extra.inc.js`, `docs/ERROR_CODES.md` (regenerated) | one family row `EXPERIMENT-*` (every engine code opens its explanation) |
| `router/tests/test_experiment.py` (26 tests, WSL/Linux: `fcntl`), `router/tests/test_experiment_ui.js`; `test_owner_wording_ui.js` / `test_switch_outliers_ui.js` now pick the help module by name (the list is sorted, `exp` comes first) | tests |

## Design: experiment type per method

| Method | Kind | Design | Settings written | Auto stop needed | Primary metric | Hours needed (priors) |
|---|---|---|---|---|---|---|
| `hmm-fast` | detector | **shadow** | none | — | detection delay | ≈ 298 h |
| `consecutive` (classic N in a row) | detector | **shadow** | none | — | false alarms / day | ≈ 593 h |
| `hmm-or-2` (model OR 2 in a row) | detector | **shadow** | none | — | detection delay | ≈ 298 h |
| `reserve-probe-60` | policy | crossover | `reserve_probe_interval=60` (setup_detector) | no | probe load / h | ≈ 2.4 h |
| `heartbeat-quorum` | detector (acts in the Lua heartbeat) | crossover | `heartbeat_quorum=1` | no | unnecessary departures / day | ≈ 9 000 h |
| `parallel-recheck` | timing | crossover | `parallel_recheck=1` | yes | unnecessary departures / day | ≈ 9 000 h |
| `fixed-backoff` | timing | crossover | `retry_backoff=fixed` | yes | time on reserve | ≈ 13 600 h |
| `flap-halflife` | policy | crossover | `recovery_flap_model=halflife` (setup_recovery, full block) | yes | departures / day | ≈ 7 100 h |
| `primary-stable-30` (R8) | policy | crossover | `recovery_primary_stable=30` (setup_recovery) | yes | time to return | ≈ 1 722 h |
| `return-hold-reserve` (R8) | policy | crossover | `recovery_return_policy=hold_reserve` (setup_recovery) | yes | time on reserve | ≈ 5 693 h |
| `probe-spread-off` (R8) | timing | crossover | `probe_spread=0` (setup_detector) | no | probe load / h | ≈ 2.4 h |
| `slider-zero` / `slider-reliable` (R8) | bundle | crossover | `slider_t=0` / `1` (advisor_control.apply, source `experiment`; owner's exact slider values back through `restore_raw`) | no | detection delay / unnecessary departures | ≈ 1 429 h / ≈ 28 465 h |
| `turbo` (R8) | bundle | crossover | `slider_t=-0.5`, only after the owner unlocked turbo himself (typed consent; else `EXPERIMENT-TURBO-ACK-OWNER`) | no | detection delay | ≈ 1 429 h |
| `advisor-advice` (R8) | policy | crossover | `advisor_mode=advice` (advisor_settings; owner already on advice → `EXPERIMENT-NO-DIFFERENCE`) | no | departures / day | ≈ 5 693 h |
| `server-pick-bayes` (R8) | policy | crossover | `server_pick=1`, `server_pick_model=bayes` (setup_response, the whole response group) | no | probe load / h | ≈ 2.4 h |
| `cusum-trigger` / `rtt-watch` (R8) | detector | crossover | `cusum_trigger=1` / `rtt_watch=1` (setup_detector) | no | detection delay / probe load | ≈ 1 429 h / ≈ 2.4 h |
| `flow-reset`, `lua-fast-detect` (R8) | — | **unavailable** | none: no product setting switches them (UCI only) → `EXPERIMENT-NOT-SWITCHABLE`, greyed with the reason | — | — | — |
| science curve t | bundle | crossover (+ shadow when the bundle contains `hmm-fast`) | the vector of t | when any Auto-loop option is in it | departures / day | — |

* **Shadow** (zero risk): both detectors run on the same live probes from the monitor's `status.json` samples — ours with
  the owner's constants (`channel_model.resolve`, `or_failures`), the alternative with the method's constants — using the
  product's own `channel_model.step/persist/observation/delay`; nothing is switched. Paired comparison.
* **Crossover** (methods that must act): randomised alternating periods A (owner) / B (method), balanced in blocks of two
  (AB or BA, seeded by the experiment id), period 1 h (2 h from 4 days, half the duration for a 1 h experiment); each change
  of settings opens a **washout** (600 s, 1800 s for the flap model, at most a third of the period) whose data is not
  counted; two periods of the same arm in a row continue without one. A boundary waits for a calm moment
  (`advisor.calm_codes`: no open outage, no switch, no owner click in flight, no speed test) up to 30 min, else it is
  skipped and noted (`EXPERIMENT-SWITCH-SKIPPED`).
* **Reference outages** (pre-registered labelling): a run of failed observations of one channel lasting ≥ 20 s
  (`channel_model.COST`) is an outage; shorter runs are transients. Fire in a transient = false alarm; fire time − outage
  start = detection delay; outage without a fire = missed.
* **Live measures** per period: departures (route source → target), unnecessary departures (the primary answered healthy
  within 60 s after leaving it), time on reserve, time to return, detection delay of a departure (first failed primary
  observation → departure), probe load (samples / h).
* **Statistics**: Wilson / Newcombe (shares, percentage points), log rate ratio (shadow counts), cluster (period) bootstrap
  for crossover measures, paired bootstrap for shadow delays (B = 400, seeded, deterministic), Holm for secondary measures.
  Fixed horizon: interim numbers are marked «предварительно», no early stopping. Every advantage is normalised so that
  **higher = better for the scientific arm** (lower-is-better measures are inverted: `(1 − sci/ours)·100`).
* **Verdict** (end only): better if the whole 95 % interval of the primary advantage is above 0, worse if below 0, same if it
  lies within ±effect/2, else inconclusive. **Recommendation** (owner rule, also in Telegram): experimental only if the whole
  interval is above 0, standard if the whole interval is below 0, otherwise «данных пока недостаточно».
* **Power calculation** (`experiment.hours_needed`, two-sided α = 0.05, power 0.8): Poisson rates
  `T_arm = (z_{α/2}+z_β)²(λ0+λ1)/(λ0−λ1)²`; probe load from per-period CV; mean delay `n = 2z²σ²/(δμ)²` (paired ×(1−ρ));
  missed share by the two-proportion formula; crossover = 2 arms ÷ (1 − washout/period); shadow = one stream. Rates come from
  the router's network journal (≥ 3 days, `source: router`) or the catalogue priors (`source: prior`, labelled on the page).
  Most methods honestly need hundreds to thousands of hours: they stay «не проверен» with the computed time and the note
  «можно проверить самому».

## Science curve

`t ∈ [0,1]`; component i of n owns `[(i−1)/n, i/n]`, progress `u = clamp((t−(i−1)/n)·n, 0, 1)`; a switch/enum takes its
scientific value from `u ≥ 0.5`; a numeric one moves linearly from `from` (u = 0.5) to `to` (u = 1), snapped to `step`.
Order (lowest risk first): reserve-probe 120→60 s, heartbeat quorum, parallel re-check, flap half-life, HMM-fast.
`t = 0` = the owner's settings. The page shows the vector (your value → curve value) under the slider (21 steps, table from
the router). Validation before start: catalogue `conflicts` (HMM-fast on top of the slider's fast end / turbo →
`EXPERIMENT-UNSAFE-COMBINATION`) and the product's own validators (`setup_config.detector_payload`,
`recovery_settings.payload`) on both the science and the owner vectors. Bundle note + «проверьте по одному» buttons in the
results.

## Safety and guards

* Never starts Auto by itself: `apply()` stops Auto only when an Auto-loop option changes and starts it again only when it
  was on right before that stop (start through `auto_control.start` with the current `control_revision`, source `manual`);
  never accepts terms. Settings go through `setup_config.save` (the page's validated path, control lock, rate limits,
  configuration guard). After every write the effective values are re-read and compared (`EXPERIMENT-VERIFY-MISMATCH`,
  `EXPERIMENT-RESTORE-MISMATCH` shown red with the code).
* Start refused on: maintenance marker (agent `maintenance_refusal` + `maintenance.blocker`), stale monitor
  (`EXPERIMENT-MONITOR-DOWN`), integrity no-auto/stopped for live designs, `PAIR-OUTSIDE-CHANGE-HELD`, calm codes / speed test,
  an active experiment, invalid fields, unsafe combination, any product validation code. Shadow experiments are allowed with
  integrity no-auto (they write nothing). The monitor is never touched.
* Stop: when putting the settings back needs Auto stopped and started (up to ~50 s), the rpc only marks the experiment
  `stopping` and a detached `experiment_control.py stop-finish` restores, verifies and marks it `interrupted` (an rpcd
  timeout can never cut a Stop/Start pair half-way); a shadow experiment or one already on the owner's values stops at
  once. The page shows «Останавливается: настройки возвращаются» and polls.
* A refused write (any code of the save path or of Start) puts the owner's settings back, pauses switching for 10 min and,
  after 3 refusals, ends the experiment as `failed` (`EXPERIMENT-APPLY-FAILED`): never a Stop/Start loop.
* Reboot / service restart: `init.d` runs `experiment_control.py boot` in the background; if a runner holds the lock it does
  nothing; after a reboot (RAM file gone) it records a gap, puts the owner's settings back if a method period was open, and
  the runner re-applies the method at its next planned period with a fresh washout; past the end it ends cleanly.
* Flash wear: raw notes + full aggregates in RAM (`/var/run/homensai-vpn/experiment-live.json`, every 30 s; report
  recomputed every 60 s); flash record `/etc/homensai-vpn/experiment.json` only at start, at every period switch, once per
  hour and at the end; bounded to 96 KiB (buckets ≤ 336, periods ≤ 336, delay lists ≤ 40, compaction merges the oldest).
  A 1-day crossover writes ≈ 30–50 times (test asserts ≤ 52).
* Telegram (checkbox + 1 h / 6 h / 1 day; final message at the end or on stop, marked «прерван»): the product's sender
  (`telegram_report.config_snapshot/send_message`: token/chat validation, Telegram rate-limit answers → retry pause 300–3600 s),
  only when Telegram is enabled; text = method/curve position, start, elapsed, remaining, primary advantage
  `+10 % ± 9 % [+1…+19 %]`, recommendation with its rule; RU then EN; numbers and codes only.

## Fibonacci (HomenS.AI Style F1 «Золотая сетка»)

The page reuses the product's `.gold` grid (38.2fr / 61.8fr: status card left, form/results right; one column below 900 px
in the order status → details), the status card is the `.hero` golden card, charts use a 610 × 377 viewBox
(`aspect-ratio: 1.618034/1`), the chart paddings are 55/13/21/34, and every gap, padding, radius and line in
`experiment.css` is a Fibonacci token of `fib-base.css` (`--f3 … --f34`, `--r`, `--r-s`); touch targets ≥ 44 px. Colours are
the core tokens only (`--ok`, `--bad`, their `-soft`, `--acc`, `--warn`, `--mute`, `--ink`, `--line`), so light/dark
follow the page theme. Lamps use the existing blinking `.lamp` classes (reduced motion respected).

## Sizes (local build, Node 24 / Python 3.15 host build)

* `dashboard211.js` 611 584 → **612 380 B** (+796 B: loader 0.6 KB, menu/tab/host edits, the eager title of the
  `EXPERIMENT-*` family). With the Help page branch (614 472 B) the sum is ≈ 615 268 B < 615 658 B (≈ 390 B headroom).
* `exp211.js` ≈ 32.6 KB (lazy). `ui177.css` + ≈ 4 KB.

## Tests

* `router/tests/test_experiment.py` (WSL Ubuntu, Python 3.12): power calculation with fixed inputs (593.0 h, crossover
  formula, delay formula), router baseline, curve formula and validation through the product validators, conflicts,
  balanced randomised schedule, shadow detectors on synthetic probes (outage/transient labelling), Wilson / Newcombe (1998
  example) / rate ratio / Holm / deterministic bootstrap, verdict and recommendation rules, runner over a simulated day
  (alternation, washout not counted, restore at the end, flash-write bound, flash size), Auto restarted only when it was
  on, stop with partial data + exact restore, reboot resume (gap note, owner settings first, offline end), guard refusals,
  shadow never writes settings, restore failure reported, Telegram schedule / retry / final message once, message builder,
  flash compaction, read reply.
* `router/tests/test_experiment_ui.js`: the shipped module and loader (see the header of the test).
* Whole suites re-run (07.11.2026): all 131 `router/tests/test_*.js` pass (Node 24; two tests fixed to pick the help module by
  name); `unittest discover -s router/tests` in WSL Ubuntu / Python 3.12: 2703 tests, the two RPC-signature tests updated
  for the new methods (`test_native_control`, `test_status_server` LIST_SHA256), one error left that is the same on the base
  `integ/a9-night-20261107` (`test_native_switch ... acceleration_prepare`: WSL denies `/sys/kernel/debug/hnat`);
  `unittest discover -s qa`: 580 OK; `qa/privacy_audit.py` PASS (host); `bump-version.py --check` VERSION-CURRENT;
  `qa/check_versions.py` PASS; `sync-documentation.py --check` OK (ERROR_CODES.md regenerated).

## Not done / next

1. **Experimental settings section** (part A) belongs to `feat/a11-experimental-settings-20261107` (no commits yet when this
   was built). Integration point: rpc `experiment` returns `catalogue.methods[]` with `state` (one of
   `tested-worse | tested-better | tested-same | not-tested`) and `needed.hours` (power calculation) — that section should
   read them (or the same `experiment_methods.json`) instead of keeping its own copy; the states in the catalogue are all
   `not-tested` until router evidence exists (nothing was fabricated).
2. Live measures are derived from `status.json` once per 10 s tick: switches shorter than a tick may be missed; the shadow
   detectors stream from the experiment start (the product replays a 600 s window) — same for both arms.
3. `heartbeat-quorum` acts only in the Lua heartbeat (`lua_fast_detect`); with the Python monitor its experiment measures
   nothing (no refusal yet).
4. No Lua twin (single Python helper by design, like `advisor_control.py`); Python tests need Linux (`fcntl`).
5. Not run on a router; flash-write counts and CPU of the runner (≈ one `status.json` parse per 10 s) to be measured on the
   MT3000 in an authorised window.
6. Merge with the Help page branch touches the same lines of `views.js` (`navA`, `render`); conflicts are textual and small.

## R8 (2.1.0-alpha12): all 20 methods

* Catalogue `methods` has all 20 (the 8 above + 12); `scripts/experiments_lib.validate_experiments` refuses a broken entry and
  generates the Help steps and the docs section «Эксперименты на роутере: все 20 методов». Each method keeps its science card
  (`experimental_settings.cards[].experiments`).
* Engine: `experiment.groups` (detector / recovery / response / advisor / slider), `needs_stop` (recovery options need Auto
  off; a slider write never does — advisor rule), `availability` (`unavailable` or `requires`), conflict rule
  `EXPERIMENT-ADVISOR-AUTO` (the advisor in auto mode would move the slider during a slider / primary_stable experiment);
  rpc `experiment` rows carry `available`, `unavailable` {code, why}, `note` (a refusal known in advance).
* Lua twin `lua/experiment_plan.lua` (availability, groups, arms, conflicts, curve, AS241 inverse normal, power calculation)
  with 305 shared cases `router/tests/experiment_plan_cases.json` (generated from experiment.py; `test_experiment_plan.py`
  runs both, Lua in the test image). The runner stays Python (writes only through the validated Python save paths).
* Page: only the lazy module `exp<N>.js` changed (dashboard212.js unchanged, 614 923 B).
