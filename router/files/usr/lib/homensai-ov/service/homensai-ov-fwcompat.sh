#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-108 fw (owner 29.11 20:13): the firmware compatibility check in plain busybox sh - no python, no module program - for what runs
# before or without the package: the recovery kit (hs-recover.sh --mode package reads the list from the package it is about to
# install), the stand and the owner's shell. The same list and rules as the module's own check (py/ov_gate.fw_compat over
# SHIPPED_ALLOW = <package>/usr/lib/homensai-ov/fw-compat.json, one board per line): the board, the GL version and the pinned sha256
# of /etc/init.d/vpn-client (or no such script); a fact that cannot be read is a refusal. wg / nft / the WireGuard protocol are
# checked by the module itself after the install (its boot check and its enable gate).
#   homensai-ov-fwcompat.sh <fw-compat.json>
#   -> one line `FWCOMPAT result=ok code=VPN-OWN-480 board=.. gl=..` (exit 0) or
#      `FWCOMPAT result=incompatible code=VPN-OWN-466 board=.. gl=.. why=board|firmware|vpn_client|unread|list` (exit 1; 2 = no list)
# Tests: OV_ROOT prefixes /tmp/sysinfo, /etc/glversion and /etc/init.d.
R="${OV_ROOT:-}"
L="${1:-}"
if [ -z "$L" ] || [ ! -r "$L" ]; then echo "FWCOMPAT result=incompatible code=VPN-OWN-466 why=list"; exit 2; fi
board=$(tr -d ' \r\n' 2>/dev/null <"$R/tmp/sysinfo/board_name")
gl=$(tr -d ' \r\n' 2>/dev/null <"$R/etc/glversion")
if [ -e "$R/etc/init.d/vpn-client" ]; then h=$(sha256sum "$R/etc/init.d/vpn-client" 2>/dev/null | cut -d' ' -f1); else h=absent; fi
why=
case "$board" in ''|*[!A-Za-z0-9,._-]*) why=unread ;; esac
case "$gl" in ''|*[!A-Za-z0-9._-]*) why=unread ;; esac
case "$h" in absent) ;; *[!0-9a-f]*|'') why=unread ;; esac
if [ -z "$why" ]; then
	line=$(grep -F "\"$board\": {" "$L" | head -n 1)
	if [ -z "$line" ]; then
		why=board
	else
		fws=$(echo "$line" | sed -n 's/.*"firmware": *\[\([^]]*\)\].*/\1/p' | tr -d ' ')
		hs=$(echo "$line" | sed -n 's/.*"vpn_client_sha256": *\[\([^]]*\)\].*/\1/p' | tr -d ' ')
		case ",$fws," in *",\"$gl\","*) ;; *) why=firmware ;; esac
		if [ -z "$why" ] && [ "$h" != absent ]; then
			case ",$hs," in *",\"$h\","*) ;; *) why=vpn_client ;; esac
		fi
	fi
fi
if [ -z "$why" ]; then
	echo "FWCOMPAT result=ok code=VPN-OWN-480 board=$board gl=$gl"
	exit 0
fi
echo "FWCOMPAT result=incompatible code=VPN-OWN-466 board=${board:--} gl=${gl:--} why=$why"
exit 1
