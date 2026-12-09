# Help page work note (alpha11, owner decision 07.11.2026 17:20)

Branch feat/a11-help-page-20261107 (base integ/a9-night-20261107, b26b02d2; alpha10 is frozen there).
Goal: Help becomes a full page with two layouts, A (topic tree + article + "on this page") and C (Help inside the app:
"?" buttons and code chips open a side panel / bottom sheet), switchable like the main page view switch.
Mockups: private/help-page-design-20261107/variant-a-docs-tree.html, variant-c-contextual.html, COMPARE.ru.md, RESEARCH.ru.md.
Extra owner decisions (coordinator, same day): real offline full-text search (results on Enter only) and the AI install
prompt may press Start on the person's explicit request.

No push, no router. Version not bumped (fingerprint only).

## Done
- step 1: AI install prompt (router/ai_prompt.inc.js): the agent may press Start only when the person explicitly asks
  ("start Auto" / "включи Auto"); otherwise never; never sets native_enabled by hand; terms are accepted only by the
  person (if not accepted it does not start). Install guide safety/AI sections say the same. Contract updated in
  router/tests/test_monitor_ui.js. Regenerated: help210.js, docs/AI-INSTALL.*.md, docs/INSTALL.*.md, docs/BUILTIN-HELP.*.md.

- step 1b: the EN prompt keeps Latin examples ("start Auto" / "turn Auto on"; test_english_ui.js forbids Cyrillic in EN);
  the RU prompt names «включи Auto» and "start Auto".
- step 2: full Help page in the lazy module (router/ui/help_page.js, appended by router/lazy_help_build.py; API page:HELP_PAGE).
  Main page (router/ui/*.js) only: route HV.help={r} (#help, #help/t/<id>[/<step>], #help/code/<C>, #help/codes,
  #help/search/<q>, #help/news; the old #help/topic/<id> still works), helpHost() placeholder, openHelp/helpDo/hq/showCode,
  "?" buttons (Home, Console tabs, every Settings section via SEC_HELP), code chip on the channel card, Help button in the
  Console tools, "/" and Ctrl+K, hashchange, go() leaves Help, setHash, HVX.help hooks (ctx.page()), openHelpTopic bridged
  to the full page. Layout switch: HELP_LAYOUT_KEY='homensai-vpn-help-layout' in localStorage through the page's store,
  HV.hlay keeps it for the session (same pattern as VIEW_KEY/HV.view); default C. Styles in router/ui/app.css (hp-*).
  The old modal stays as the fallback (failed module: "Short topic list", codes open the old dialog with Retry).
  Setup guide steps hoisted to ONBOARDING_GUIDE_STEPS (help_panel.inc.js) for the step-by-step mode.
- step 3: router/tests/test_help_page_ui.js (shipped page + shipped module in router/tests/mini_dom.js, a tiny HTML DOM):
  header in both views, deep links, A/C switch persistence, "?" panel (C) / article (A), code chips, Back, layout A
  parts, C step-by-step, phone drawer/bottom sheet CSS and behaviour, "/" Ctrl+K, RU/EN, size/CSP. test_help_failure_ui.js
  part 3 adapted (codes open in Help; the old dialog is the failure fallback).
- step 4: full-text search (router/ui/help_search.js, in the lazy module; index built in the browser at the first search,
  ~200 ms, then ~30 ms per query). Scope: every topic in full (steps, commands, install-guide sections, setup steps, the AI
  prompts; RU+EN), all catalogue codes (code, title, meaning, what to do), settings and buttons (HS_CONTROLS: a result
  jumps to the control in Simple or Console, opens its section, scrolls and focuses), version history (HELP_VERSIONS,
  generated at build time by router/help_versions.py from releases/v2.*.md: version, title, up to 4 EN and 4 RU leads;
  ~13 KB; shown on #help/news, a result opens #help/news/<version>). Light RU/EN stemming, prefix forms, bounded
  Damerau-Levenshtein typos (on the stem and the whole word), wrong keyboard layout (ЙЦУКЕН↔QWERTY, the page says it
  corrected it), synonyms (HS_SYN: нет инета / пропал интернет / не грузится / internet down → no-internet; впн → VPN;
  запасной → резерв; …), cross-language (both languages of every field are indexed; titles in the page language, a
  snippet from the other language is marked (EN)/(RU)). Results only on Enter (form submit), full page #help/search/<q>
  with <mark> snippets and links straight to the matching step. No as-you-type list; "/" and Ctrl+K still focus.
  Fix found on the way: version ids use dashes (hp-v-2-1-0-alpha9) so querySelector works; linked step/version focus is
  placed again after go()/repaint.
- tests: router/tests/test_help_search_ui.js (concrete queries per feature); router/tests/help_page_harness.js shared.

## Next
- coordinator review; owner look at both layouts on the router after alpha11 is cut (no router in this task).
- possible later: split help210.js (~1.06 MB) into catalogue + articles (COMPARE.ru.md item 5); not part of this task.

## Tests
- node router/tests/test_monitor_ui.js: PASS (AI prompt contract).
- every router/tests/*.js: PASS after step 3 (main page 614 472 B <= 615 658 B; help210.js 1 027 575 B).
- every router/tests/*.js: PASS after step 4 (main page 614 472 B; help210.js 1 062 888 B; ui176.css 56 468 B).
- qa.test_ui_build_assertions, qa.test_version_current: PASS (fingerprint recorded, version unchanged).
