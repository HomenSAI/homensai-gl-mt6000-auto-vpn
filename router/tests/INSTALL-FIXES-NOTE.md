# Install fixes for alpha11 (emulator install run 1, 07.11.2026) - working note

Branch fix/a11-install-fixes-20261107, base integ/a9-night-20261107 = alpha10 release 98c9df38 (alpha10 frozen; version
not bumped, only --fingerprint-only). Source report: private/emulator-20261107/INSTALL-RUN-1.md (+ run1/transcript.txt).
Owner rules: commit each fix; keep this note current; MAIN RULE (07.11 18:20): every barrier = product fix + Help/docs entry
+ a graceful fallback; 18:15 full dependency list, access section, 00-prerequisites.sh, AI prompt; 18:22 minimum and
tested versions in one machine-readable file, version compare with upgrade commands.

## Per problem: fixed / documented / fallback
| # | Fixed (product/kit) | Documented | Fallback |
|---|---|---|---|
| G1 | 01-preflight runs 00-prerequisites.sh; /etc/config writability = test -w + /proc/mounts (no python) | guide 7, 15 | stock router shows only the dependency lines + FIX command |
| G2 | - (guide) | guide 3 (dropbearkey -y vs ssh-keyscan, cable method), 6 (backup after 3), 15 | stop on a changed key |
| G3 | - (guide) | guide 1, 3 (OpenSSH Client optional feature, Git for Windows), 15 | Git Bash |
| G4 | Depends + libubus-lua libubox-lua luci-lib-nixio curl; init.d probe; monitor.lua python_fallback | catalogue LUA-MODULE-MISSING, DEPENDENCY-LUA; guide 4, 15; page amber line | Python monitor + Python Auto supervisor, logged code, RAM record status.lua_dependency |
| G5 | lifecycle_guard prepare_message: LIFECYCLE-INSTALL-READY on a first install | catalogue row; guide 7, 15 | - |
| G6 | postinst: restart only a registered service, else quiet stop + start | guide 7, 15 | - |
| G7 | 03-verify.sh: Lua/hv-core/Python monitor count, 10 s pid check, timed out vs not found, no "Start monitor" | guide 7, 14, 15 | WARN line with the opkg command for LUA-MODULE-MISSING |
| G8 | guide identify command `|| echo 'homensai-auto-vpn: not installed'` | guide 7, 15 | - |
| G9 | - (guide) | guide 6 (7-Zip AES-256, gpg --symmetric, encrypted disk), 15 | - |
| G10 | - (guide) | guide 3, 15 | - |
| G11 | - (guide) | guide 5 (TRUSTED_KEYS commands), 15 | - |
| G12 | page banner "router service is not answering yet" + Help link; poll retries inventory and opens the wizard | catalogue RPC-INVENTORY-UNAVAILABLE text; guide 9, 14, 15 | retry every 10 s; ?wizard=1 |
| G13 | pickLocale: ?lang > stored > router appearance > browser language (ru/uk/be/kk -> RU, else EN; RU when unknown) | guide 9, 15 | language button |

RU-by-default (G13): only a code comment and a test pinned it (approved mockups 03.11.2026); no recorded owner decision
was found, so the browser now decides when nothing is chosen; RU stays when the browser tells nothing. Owner may revert.

## Commits
1. f1929b90 G4 product (Depends, init.d probe, monitor.lua fallback, status field, page line, catalogue rows).
2. 2bbcdb29 G1 + requirements.json + 00-prerequisites.sh + 01/02 kit wiring (+ qa/test_signing_install fixture).
3. f13757bb G5, G6 lifecycle/postinst (+ package-hooks.mk).
4. 7e0f6529 G7 03-verify.sh.
5. e6458666 G12, G13 page.
6. 123ea326 guide/AI prompt (single source router/ai_prompt.inc.js; sync-documentation regenerated; package table
   from requirements.json; new sections 3 access, 4 packages, 15 G1-G13).

## Tests (docker homensai-vpn-python39:night, node 24 local)
- py targeted: test_monitor_boot, test_lua_auto_service, test_monitor_deployment, test_maintenance,
  test_lua_monitor_item2, test_integrity_faults, test_prerequisites, test_verify_kit, test_lifecycle_guard,
  test_package_lifecycle, test_lifecycle_upgrade_recovery, test_intreview_lifecycle, test_config_mode,
  test_audit_hardening, test_maintenance_gates, test_lifecycle_record_parity, qa.test_signing_install: OK.
- busybox 1.36.1 (sh/awk/sed/df from PATH): test_prerequisites + test_verify_kit OK (23 tests).
- lua5.1: tests/lua/test_monitor_module_fallback.lua OK.
- node: every router/tests/*.js passes (approved_ui 65 % of legacy, < 66 %); sync-documentation.py --check OK.
- full discover run: postponed (coordinator CPU notice until 20:15).

## Open / later
- Add 00-prerequisites.sh to the emulator run (owner: later); record real GL 4.11.0 versions of lua-cjson,
  libubox-lua, libubus-lua, luci-lib-nixio, curl, nftables into requirements.json (tested_router null today).
- lab SDK scripts (scripts/run-upstream-sdk.py feed-install, scripts/classify-platform.py) still list the old package
  set; update when the SDK build is next run.

## Emulator install runs 3-4 (E-1..E-9, 07.11.2026 evening)
Source: private/emulator-20261107/INSTALL-RUN-3.md (bare OpenWrt 21.02.7) and INSTALL-RUN-4.md (GL-MT3000 emulator), both
at 80cb61cc. Decided scope: GL.iNet firmware on GL-MT3000/GL-MT6000 = supported; plain OpenWrt = NOT-SUPPORTED (the inventory
reads only GL.iNet VPN client profiles, so no channel pair is possible); real support = docs/ROADMAP.md item 7.

| # | Fixed (product/kit) | Documented | Fallback |
|---|---|---|---|
| E-1 | 00-prerequisites.sh: one NOT-SUPPORTED line (PLAIN-OPENWRT-NOT-SUPPORTED / MONITOR-ONLY-DEPLOYMENT), no package lines, RESULT NOT SUPPORTED; 02-install.sh names it | guide intro, 1, 2, 14, 15; AI prompt; Help «Plain OpenWrt or another model: not supported yet»; catalogue rows; ROADMAP 7 | install refused before any change |
| E-2 | rpcd dispatcher: setup_onboarding(_skip) in a background job, answer within 8 s or ONBOARDING-SAVE-PENDING; page re-reads the settings up to 3 min (F-35 style) | guide 9, 14, 15; AI prompt; ONBOARDING-SAVE-PENDING / -UNCONFIRMED rows | UNCONFIRMED keeps the draft; ONBOARDING-SAVE-RESULT in logread |
| E-3 | rpcd "list" from shipped rpc-list.json (no Python start, 26 s on the emulator); 03-verify.sh wait polls the object up to 5 min | guide 7.10/7.11, 14, 15; AI prompt | agent.py answers list if the file is missing |
| E-4 | page: «OpenWrt · board», red readiness row with PLAIN-OPENWRT-NOT-SUPPORTED, MT6000 note only on MT6000, no GL.iNet → VPN link | guide 15 | - |
| E-5 | 01-preflight.sh: board/firmware levels equal to the prerequisites; next step named by the report | guide 15 | - |
| E-6 | - (guide) | guide 3.2, 15 | - |
| E-7 | preinst guard stdout dropped (postinst prints the one message) | guide 15 | - |
| E-8 | step 2: «No VPN clients found.» when none | guide 15 | - |
| E-9 | Lua monitor logs PAGE-CONTROLS-UNAVAILABLE once per 10 min | guide 15 | Python bridge answers |

Commits: 47a99a62 E-1, 0414a659 E-5, 72113c61 E-3, 6acc9966 E-7, 06ccced9 E-9, baf407d2 E-2 backend, 7a7d3597 page E-2/E-4/E-8,
0b5245c2 docs. Main module 615 612 B (bound 615 658 B). Emulator run 5: private/emulator-20261107/INSTALL-RUN-5.md.
