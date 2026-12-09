# A12 plain OpenWrt — progress (branch feat/a12-plain-openwrt-20261108, base integ/a12-20261108 9fa3c58e)

ROADMAP "Still separate" item 7: plain (stock) OpenWrt 21.02+ without GL.iNet firmware.

| Step | What | State |
|---|---|---|
| 1 | Pure twins `lua/plain_openwrt.lua` + `plain_openwrt.py`: platform detection, WireGuard/OpenVPN channel reader, up/down/bring-up plans, request checks; shared cases `plain_openwrt_cases.json` | done |
| 2 | inventory.lua: plain profiles + `settings.platform` (GL path unchanged); route binding without fwmark on plain OpenWrt (device-bound) in Lua probe/backend and Python agent (unmarked sockets stay refused on GL) | done |
| 3 | Channel control: `plain_channel.lua` (Lua primary) + agent.py `plain_channel` (Python fallback), rpcd dispatch, write ACL, rpc-list (+ pinned hash in test_status_server) | done |
| 4 | Installer: 00-prerequisites.sh (PLATFORM=plain-openwrt, VPN-PACKAGES-MISSING + FIX line, NO-VPN-CHANNELS/ONE-VPN-CHANNEL on GL and plain, apk/non-OpenWrt NOT-SUPPORTED), postinst sets monitor_only itself (no conffile clash), 01-preflight, 02-install, install-all (VPN packages only with --install-router-packages); requirements.json plain_openwrt; python_modules + gzip, zlib (base bug of R6) | done |
| 5 | Page: plain-OpenWrt model row (PLAIN-OPENWRT-MONITOR-ONLY), error rows/families, Help topic rewritten; docs RU/EN (install guide 1a, AI prompt, ERROR_CODES, BUILTIN-HELP) | done |
| 7 | Owner 08.11 17:45 (R18): wizard «Добавить VPN-канал»: strict .conf/.ovpn parsers (Lua+Python, fuzz parity), UCI writes with revert, masking, channel_import RPC under the control lock, lazy page module vpnadd212.js + hook; GL: check only, writing refused honestly (VPN-IMPORT-GL-USE-PANEL) | done |
| 6 | Emulator check (homensai-openwrt-bare-emu:golden, stock 21.02.7; GL-like golden for the GL path) | done (see below) |

## Step 1-2 tests (Docker `homensai-vpn-python39:local`, -m 1g, one module at a time)
- New: test_plain_openwrt 31+ OK (Python twin, Lua 5.1 twin on the shared cases, Lua inventory/probe binding/run harness, agent binding).
- Unchanged and green: test_agent, test_icmp_ping, test_inventory_strict_numbers, test_lua_backend, test_lua_live_probe,
  test_lua_monitor, test_lua_monitor_item2, test_monitor_deployment, test_mtu_check, test_probe_target_log,
  test_website_response, check_inventory.py.
- Already failing on the base 9fa3c58e (not touched here): test_agent_ping_integration (1 failure),
  test_agent_website_integration (3 failures).

## Step 4 tests
- test_prerequisites OK (new: plain READY, VPN-PACKAGES-MISSING, ONE-VPN-CHANNEL, GL channel count, FIRMWARE-NOT-OPENWRT/apk,
  VPN_PACKAGES single source); test_package_lifecycle OK.
- test_install_all: 1 failure in the container only because it has no curl (PC-PREREQUISITES-NOT-READY before the tested step).

## Step 5/7 tests
- test_vpn_import 14 OK (40 fixtures, request cases, 2400-mutation fuzz Lua=Python, apply parity, CLI, plumbing); test_vpnadd_ui.js;
  all 137 router/tests/*_ui.js pass; test_package, test_sdk_staging, test_config_mode, test_prerequisites, check_versions OK.
- Size guards changed on purpose (owner rule: lazy module, tiny hook, never shrink): main page 49 % -> 49.1 % of alpha51
  (616 258 B; +809 B = hook, button, model row, one eager title); new install/import codes have no eager title
  (qa/export_lazy_titles.js); payload guard 2 MiB -> 2.25 MiB (test_integrity_faults: 2 137 176 B).

## Step 6: emulator run 08.11.2026 18:55-19:15 (resource level YELLOW/ONE-HEAVY-OK, one container at a time, 1 GB)
- Container limit: the stock emu.sh starts with --memory 1500m; at 1 GB QEMU's default TCG translation cache was OOM-killed
  (exit 137). Run with a scratch copy of the container's run script that adds `tb-size=160` (no shared file changed): stable
  at 510-620 MiB. Package: build_ipk.py from 6ff83c22 tree (2 176 605 B, sha 4c98d917...), kit fixture = 02-install.sh with
  the two pinned lines filled + --allow-unsigned (unreleased build, as INSTALL-RUN-1).
- Stock OpenWrt 21.02.7 (`linux,dummy-virt`, no /etc/glversion): 00-prerequisites #1 -> PLATFORM=plain-openwrt, dependency
  FAILs, VPN-PACKAGES-MISSING, NO-VPN-CHANNELS, one FIX line incl. the VPN packages; FIX run (fixture consent, rc 0);
  #2 -> `== RESULT: READY ==` (WireGuard + OpenVPN PASS). 01-preflight PASS `PLAIN-OPENWRT-MONITOR-ONLY`, READY to continue.
  02-install rc 0: postinst printed PLAIN-OPENWRT-MONITOR-ONLY, monitor_only=1, **no /etc/config/homensai_vpn-opkg**.
  03-verify wait: `== RESULT: PASS ==`; Lua monitor running.
- channel_import over ubus (rpcd -> channel_import.lua): check_only summary without keys; WireGuard vpnA and OpenVPN vpnB
  written (UCI as planned, /etc/openvpn/homensai_*.ovpn and .auth 0600, auth with a quote in the password = 2 lines, RAM
  request file removed); hostile ovpn04 -> OVPN-IMPORT-SCRIPT line 13 `up`; duplicate name -> VPN-IMPORT-NAME-EXISTS.
  inventory: settings.platform plain-openwrt, profiles wireguard:vpnA, openvpn:vpnB/vpnD with their netifd interfaces, no
  secret in the answer. plain_channel down/up/bring-up answered done; openvpn down removed the procd instance, up re-added it.
- FOUND: a WireGuard interface stayed down (NO_DEVICE) because netifd had started before wireguard-tools was installed
  (`ubus call network get_proto_handlers` had no wireguard). Fixed in code: 00-prerequisites WARN
  WIREGUARD-NETIFD-RESTART-NEEDED, channel_import answers notice WIREGUARD-NETIFD-RESTART-NEEDED (Lua + Python
  proto_notice parity), page module shows it, error row, guide section 1a. After `/etc/init.d/network restart` (fixture):
  vpnE (endpoint TEST-NET 192.0.2.20) up; the Lua monitor probed it with the device-only binding
  {device vpnE, mark 0, table 254} -> VPN-003 (no answer from the fake peer: correct), vpnB VPN-001 (tunnel down: correct).
- Python fallbacks on the router: agent.py call channel_import (check_only, hostile, a real write vpnF under the control
  lock: files 0600, UCI) and plain_channel bring-up; plain_openwrt.current_rows parsed `uci show` = Lua inventory.
- GL path (separate GL-like container from golden, ports 2232/8095, offline, removed afterwards; the other agent's stopped
  homensai-mt3000-emu container untouched): 00-prerequisites -> PLATFORM=gl, board/firmware PASS, `VPN channels
  configured: 2` from the GL profiles, no VPN-PACKAGES check.
- Not verified: a real plain-OpenWrt device, 22.03/23.05/24.10 images, a live VPN handshake (fixtures are fake), the page
  wizard in a browser (only the node harness), the WIREGUARD-NETIFD-RESTART-NEEDED code paths on the router (fakes only).
- The bare emulator container was removed after the run (golden image untouched; `EMU_VARIANT=bare ./emu.sh reset`
  recreates it).
