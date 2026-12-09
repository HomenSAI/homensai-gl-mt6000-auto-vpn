# Experimental settings (owner rule 07.11.2026 18:00) - working note

Branch feat/a11-experimental-settings-20261107, rebased onto feat/a11-experiment-page-20261107 (coordinator 07.11: one source of
truth with the Experiment page). The first version (own data file + own lazy module) is preserved on
backup/a11-experimental-settings-before-unify-20261107. Owner rule: commit after every step, keep this note current.
No push, no router, version not bumped (bump-version.py --fingerprint-only only). Commit with `git -c core.hooksPath=.githooks`:
the configured shared hooksPath points at the main checkout's OLD hook, which runs a FULL version bump - it did so once inside
a cherry-pick here; those commits were discarded and redone cleanly, nothing of it is on the branch.

Owner rule: scientific methods are judged by experiments. Bad result -> documented in the report and the system docs and removed
from normal operation; good result -> implemented in code/settings. «Экспериментальные настройки» lets the person choose per method
"our method" or "scientific method" and shows next to it what the simulator predicted and what the router measured (n, date,
interval, agreement). Proven methods later move to the normal settings.

## Files
| file | role |
|---|---|
| router/files/usr/lib/homensai-vpn/experiment_methods.json | THE one data file (shipped). The Experiment page catalogue (read by experiment.py); its LAST key `experimental_settings` is this data |
| scripts/experiments_lib.py | schema validation (incl. links to the catalogue), agreement rule, Wilson / Poisson (Garwood) / median order-statistic intervals, docs + Help generation, `source_text` (rewrites only the last key) |
| scripts/build-experiments.py | writes the generated files below; `--check` exits 1 when one is stale |
| router/experiments_help.inc.js | generated Help topic `experimental-settings` (help module via legacy_page_build.py; docs via qa/export_documentation.js) |
| docs/EXPERIMENTS.en.md, docs/EXPERIMENTS.ru.md | generated "Scientific methods: simulation vs practice" |
| router/ui/experimental.js | the section (xsCreate), part of the Experiment page module homensai-vpn/exp<N>.js; build_sidebar_ui.py embeds `XS_DATA` from the catalogue |
| router/ui/experiment.js (3 small edits) | creates the section (`XS=xsCreate(...)`), appends `XS.html()` to the page, `XS.mount(host)` |
| router/ui/settings.js `xsLink` + router/ui/views.js | the only main-page part: a link «Экспериментальные настройки →» in Simple Settings (expert group) and Console System |
| scripts/experiments_night.py, scripts/update-experiments.py | night-report import (format below) |
| router/tests/test_experiments_data.py, router/tests/test_experimental_ui.js | tests |

## Data format (`experimental_settings`)
Keys: `updated` (YYYY-MM-DD), `title`/`intro` {en,ru}, `sources` {name: path}, `runs` {run_id: {date, router, version,
kind live|trace-replay, what {en,ru}, source}}, `methods` [..].

Method: `id`, `group` (detector|return|switching|probing|advisor|servers), `title`/`what`/`status_note` {en,ru},
`status` experimental|proven|rejected, `default_arm` ours|scientific (the arm equal to the product default),
`save` {rpc: setup_recovery|setup_detector|setup_response|advisor_settings|none, stop: bool (must equal the backend rule),
where {en,ru} when rpc is none}, optional `experiment` (catalogue method id) + `experiment_arm` (which of our arms equals that
experiment's `settings`; validated with experiment.OPTION_INVENTORY), `arms` {ours, scientific: {label {en,ru},
value {uci_option: inventory-typed value}}}, `metrics` [..], `verdict` {simulation CRITERIA_FAIL|PASS|PARTIAL|UNKNOWN|NOT_RUN,
registry STOP|DEFER|KEEP|null, note, source}.

Metric: `id`, `unit` (experiments_lib.UNITS), `better` lower|higher|none, `label` {en,ru}, optional `tolerance`,
`simulation` {ours, scientific: measure|null, scenario {en,ru}, source} (the prediction: value, CI, scenario/assumption, source),
`router` null | {run, ours, scientific: measure|null, note?} (the practice), `history` [earlier router objects, never dropped],
`agreement` (must equal the rule below).

Measure: `value` number|null (null needs `text`), optional `ci` [lo,hi] + `interval`
(wilson95|poisson95|median-order95|range|ci95|sd|reported), `n`, `text` {en,ru}, `k`, `exposure`.

Links (6): failure_model -> consecutive (arm ours), retry_backoff -> fixed-backoff (ours), flap_model -> flap-halflife
(scientific), reserve_probe -> reserve-probe-60 (scientific; our arm aligned to 60 s), heartbeat_quorum -> heartbeat-quorum,
parallel_recheck -> parallel-recheck. The section shows their `state` and `needed.hours` from rpc experiment (no copy).
Catalogue experiments without a settings arm here (hmm-fast, hmm-or-2) are only on the Experiment page.

### Agreement rule
levels: per arm with both numbers, the simulator interval (its CI, else point ±20 % or ±tolerance) overlaps the router interval
(its CI, else the point). direction: when both arms are known on both sides and the two router intervals do not overlap, the router
sign of (scientific − ours) equals the simulator sign (a simulated difference within 10 % of the larger value counts as none).
agree = all evaluable checks pass, disagree = all fail, partial = mixed, n/a = nothing evaluable, pending = no router value
(a rejected method without one is n/a).

## Seeded methods (19)
failure_model, primary_stable, rescue_stable, return_policy, flap_model, retry_backoff, probe_spread, reserve_probe (sqrt),
heartbeat_quorum, parallel_recheck, slider_fast, slider_turbo (no toggle: the typed consent stays in Auto-adaptation), advisor_mode,
cusum_trigger, rtt_watch (Kalman), server_pick_model, flow_reset (no toggle: not in the UCI writer), and two rejected ones
(golden_phases, flap_fibonacci). Simulation numbers: PRINCIPLES-SCIENCE, architecture docs, private science review/follow-up 07.11.
Router numbers so far: alpha8 baseline (3 WG cuts, n=3) and the trace replay of the healthy night 06.11.

## Backend change (needed for two methods)
setup_detector gained the optional booleans cusum_trigger and rtt_watch (setup_config.DETECTOR_BOOL, agent.py rpc list,
setup_save.lua allow-list). Monitor-side (no Auto stop), defaults unchanged (off). test_status_server LIST_SHA256 recomputed
(the experiment* methods of the Experiment branch + these two).

## Night report input (for the night runner: private/night-run-20261107/night-results.json)
Import: `python scripts/update-experiments.py <report> --dry-run` (validate, print the summary), then without `--dry-run`
(rewrites only `experimental_settings` + the generated files), then `python router/build_sidebar_ui.py` and
`python scripts/sync-documentation.py`. Full example: router/tests/fixtures/night-results.example.json (invented numbers).

```json
{
  "schema": "homensai-night-results/1",
  "run_id": "night-mt3000-2026-11-07",          // [a-z0-9][a-z0-9.-]{2,63}, new per run
  "date": "2026-11-08",                         // YYYY-MM-DD, becomes "updated"
  "router": "GL-MT3000", "version": "2.1.0-alpha10", "kind": "live",   // kind: live | trace-replay
  "what": {"en": "...", "ru": "..."},           // one line: what was done (cuts, durations, blocks)
  "source": "private/night-run-20261107/night-results.json",
  "methods": [
    {
      "id": "failure_model",                    // = the id in experimental_settings.methods
      "arms": {                                 // every arm measured, with the UCI values read back on the router (uci get)
        "ours":       {"uci": {"failure_model": "consecutive"}},
        "scientific": {"uci": {"failure_model": "hmm"}}
      },
      "metrics": [                              // one entry per (metric id, arm); exactly ONE of the four raw forms:
        {"id": "on_reserve_s", "arm": "ours", "samples": [19, 24, 18]},                 // -> median, order-statistic 95 % (n<6: min-max)
        {"id": "unneeded_20s_pct", "arm": "ours", "successes": 3, "trials": 4},          // -> %, Wilson 95 % (metric unit must be %)
        {"id": "false_leave_day", "arm": "ours", "events": 0, "exposure": 0.25, "exposure_unit": "day"},  // -> rate, exact Poisson 95 %
        {"id": "x", "arm": "ours", "value": 1.2, "ci": [1.0, 1.4], "n": 5, "interval": "reported"}        // already summarised
      ],
      "new_metrics": [{"id": "x", "unit": "%", "better": "lower", "label": {"en": "...", "ru": "..."}}],  // optional
      "note": {"en": "...", "ru": "..."},       // optional, kept with the router numbers
      "failed": false                           // true: the block did not run cleanly -> nothing imported, reported
    }
  ]
}
```
(The `//` comments are for this note only; the file is plain JSON.) UCI values are the strings `uci get` prints: booleans
"1"/"0", numbers as text ("120", "60"), enums as is. The metric unit decides the raw form: `%` -> successes/trials; `/day`,
`/channel-day` -> events + exposure in days; `/h` -> events + exposure in hours; seconds and the rest -> samples or value.
Each entry may carry `text` {en,ru}. Existing metric ids are in the catalogue (e.g. failure_model: on_reserve_s,
unneeded_20s_pct, cost_j_day, false_leave_day; primary_stable: flap_switches, reserve_s_day, return_after_cut_s; ...);
a new quantity goes in `new_metrics` (its simulator side reads "not simulated").
Refused (nothing written): another schema, unknown method/metric, arm settings different from the data file, a duplicate
(metric, arm), an arm measured without its `uci`, a rejected method, a malformed measure. A metric measured again keeps the
earlier router numbers in `history`. Statuses are not changed by the import: the summary prints per metric agree/disagree and
which arm won on the router (non-overlapping intervals); the owner decides (proven -> moved to the normal settings; rejected ->
status "rejected" + reason, the page greys it, the product default goes to the winner).
IMPORTANT for tonight: the reserve_probe scientific arm is now 60 s (the catalogue's reserve-probe-60); a block measured with
reserve_probe_interval=20 is refused - report it under new_metrics of another method or ask to change the arm.

Mapping of the night runner's METHODS.md rows to ids: 1 failure_model, 2 primary_stable, 3 rescue_stable, 4 return_policy,
5 flap_model, 6 retry_backoff, 7 probe_spread, 8 reserve_probe, 9 heartbeat_quorum, 10 parallel_recheck, 13 slider_fast,
14 slider_turbo (no toggle here), 15 advisor_mode, 16 server_pick_model, 18 cusum_trigger, 19 rtt_watch, 21 flow_reset
(no toggle). Rows 11, 12, 17, 20, 22, 23 are not methods of this file.

## UI placement and sizes
- The section is on the Experiment page (menu «Эксперимент» in Simple, tab «∿ Эксперимент» in Console), below the status/form
  grid, as a `details.sec` «Экспериментальные настройки» (open by default, remembers being closed). Settings links to it:
  Simple -> Settings -> For experts (after the expert sections), Console -> System (after «Язык и вид»).
- Main page: only `xsLink` (189 B line) + two calls: dashboard211.js 612 380 B (Experiment branch) -> 612 597 B (+217 B).
  With the Help page branch (+2 888 B over the base) the sum is about 615 485 B < 615 658 B (about 170 B left).
- Module exp211.js (Experiment page + section + XS_DATA) about 100.7 KB, lazy; ui177.css + the .xpm rules.
- Current router values: the section reads rpc inventory itself; the experiment state/hours come from the page's rpc experiment.
- Saving: setup_recovery (7 stored required fields + the changed ones), setup_detector (stop options in their own first call),
  setup_response, advisor_settings; Auto-off calls first, so CONFIG-STOP-AUTO-FIRST writes nothing; the page then explains
  "turn Auto off with the switch at the top, save again, turn Auto back on yourself" (no stop from this section).
- Style: HomenS.AI Style Fibonacci principle with the product's F1 «Золотая сетка» classes: each method is a `.gold` row
  (38.2 % state + choice / 61.8 % numbers), the chosen arm takes 1.618fr : 1fr, spacing --f5/--f8/--f13/--f21, core chips and
  colours, rejected rows at opacity .62; one column below 900 px (f1.css), stacked choices below 560 px.

## Done
- b6ed3bd9 data file + lib + docs/help + backend cusum_trigger/rtt_watch (re-applied); cb736c92 night import (re-applied);
  c77c132a one source of truth (data into experiment_methods.json, links); 5595d9d8 the section inside the Experiment module,
  Settings link, Help topic wiring, test_experimental_ui.js.

## Tests (targeted only until 20:15, coordinator CPU notice)
- python (Linux image): test_experiments_data (12), test_experiment, test_setup_detector, test_status_server - OK.
- node: test_experimental_ui, test_experiment_ui, approved, lazy_help, owner_wording, switch_outliers, minimum_settings, expert,
  help, csp, design, design_views, english, translation, a11y - OK. qa/check_versions PASS, build-experiments --check current.
- Full suites after 20:15.

## Next
- Tonight: import private/night-run-20261107/night-results.json; then owner decisions on statuses.
