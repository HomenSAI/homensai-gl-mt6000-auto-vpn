# A12-29 progress
- 4849bb6a package revision -29
- 12d469c7 capabilities.py + lua/capabilities.lua; own_carry/sys/monitor_io/runner/diag_bundle/restore_point/readiness wired; tests
- 9b68af3d -port=N form (found by real busybox 1.36.1), 02-install.sh CAPABILITY lines, Help row SYSTEM-CAPABILITIES, release notes, bench/busybox_capabilities.sh
- 69bade7c payload bound +116 -> +128 KiB (measured 2747724 B)
- 340615f4 test_lua_readiness path fix
- full suites (both images) re-running at 340615f4; first run: only payload bound + readiness-differential import failures identified
