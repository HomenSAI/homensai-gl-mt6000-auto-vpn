#!/bin/sh
# HomenSAI Auto VPN test kit, step 1: READ-ONLY preflight. Changes nothing on the router
# except writing files under /tmp/homensai-kit. Prints no keys, tokens or passwords.
# Run on the router:  sh 01-preflight.sh
KIT=/tmp/homensai-kit
mkdir -p "$KIT" && chmod 700 "$KIT"
OUT="$KIT/preflight.txt"
FAIL=0
say() { echo "$*" | tee -a "$OUT"; }
: > "$OUT"
ok()   { say "PASS  $*"; }
bad()  { say "FAIL  $*"; FAIL=1; }
warn() { say "WARN  $*"; }

say "== HomenSAI preflight $(date -u '+%Y-%m-%dT%H:%M:%SZ') (read-only) =="

# 1. Exact device identity (gate 1). E-5 (emulator install run 3): the same scope and levels as 00-prerequisites.sh, so
# the two reports never disagree: plain OpenWrt 21.02-24.10 passes (monitoring only), no OpenWrt / apk and other models FAIL as NOT-SUPPORTED, an installed monitor-only mode on
# another GL model and an untested GL.iNet firmware are warnings (monitoring works; Auto is refused in the program).
BOARD=$(ubus call system board 2>/dev/null)
NAME=$(echo "$BOARD" | jsonfilter -e '@.board_name' 2>/dev/null)
GLV=$(cat /etc/glversion 2>/dev/null | tr -d '\n')
if [ -z "$GLV" ]; then
  # plain OpenWrt 21.02-24.10 (ROADMAP item 7): monitoring only; no OpenWrt or apk-based 25.x: NOT-SUPPORTED
  if grep -q "^DISTRIB_ID=.\{0,1\}OpenWrt" /etc/openwrt_release 2>/dev/null && command -v opkg >/dev/null 2>&1; then
    ok "board_name='$NAME' plain OpenWrt without GL.iNet firmware: monitoring only, Auto is not offered (PLAIN-OPENWRT-MONITOR-ONLY)"
  elif grep -q "^DISTRIB_ID=.\{0,1\}OpenWrt" /etc/openwrt_release 2>/dev/null; then
    bad "board_name='$NAME' plain OpenWrt without opkg (apk, 25.x): NOT-SUPPORTED plain OpenWrt (PLAIN-OPENWRT-NOT-SUPPORTED)"
  else bad "board_name='$NAME' without GL.iNet firmware and without an OpenWrt release file: NOT-SUPPORTED (FIRMWARE-NOT-OPENWRT)"; fi
else
  case "$NAME" in
    glinet,gl-mt6000|glinet,mt3000-snand) ok "board_name=$NAME";;
    *) if [ "$(uci -q get homensai_vpn.main.monitor_only 2>/dev/null)" = 1 ]; then warn "board_name='$NAME' is not a supported model; monitor-only mode is set: monitoring only, no Auto"
       else bad "board_name='$NAME': NOT-SUPPORTED model (MONITOR-ONLY-DEPLOYMENT; supported: GL-MT3000, GL-MT6000)"; fi;;
  esac
  [ "$GLV" = "4.11.0" ] && ok "GL.iNet firmware=$GLV" || warn "GL.iNet firmware='$GLV' is not the tested 4.11.0: monitoring works, Auto is refused (UNSUPPORTED-FIRMWARE)"
fi
say "INFO  kernel=$(uname -r) openwrt=$(echo "$BOARD" | jsonfilter -e '@.release.description' 2>/dev/null)"
say "INFO  python3=$(command -v python3 >/dev/null 2>&1 && python3 --version 2>&1 || echo missing) lua=$(command -v lua >/dev/null 2>&1 && lua -v 2>&1 | head -1 || echo missing)"

# 2. Currently installed application
INST=$(opkg status homensai-auto-vpn 2>/dev/null | sed -n 's/^Version: //p')
say "INFO  installed homensai-auto-vpn: ${INST:-none}"

# 3+4. Prerequisites: packages and modules with minimum/tested versions, Python modules, free and writable storage
# (00-prerequisites.sh, POSIX sh, no python3 needed; G1 of the install run 1: writability is no longer checked with
# python3, so a stock router without python3 shows only the dependency lines). Its report is what 02-install.sh requires.
PREREQ="$(dirname "$0")/00-prerequisites.sh"
if [ -f "$PREREQ" ]; then
  HOMENSAI_KIT="$KIT" sh "$PREREQ" | grep -E '^(PASS|WARN|FAIL|INFO|FIX) ' | sed 's/^/  /' | tee -a "$OUT"
  # E-5: the next step named by what actually failed (a router that is not supported has nothing to install)
  if grep -qx '== RESULT: READY ==' "$KIT/prerequisites.txt" 2>/dev/null; then ok "prerequisites READY (00-prerequisites.sh)"
  elif grep -q '^FAIL  NOT-SUPPORTED' "$KIT/prerequisites.txt" 2>/dev/null; then UNSUPPORTED=1; bad "prerequisites NOT SUPPORTED: this router is not supported (NOT-SUPPORTED line above); installing packages does not change that, do not install the program"
  elif grep -q '^FIX ' "$KIT/prerequisites.txt" 2>/dev/null; then bad "prerequisites NOT READY: run the FIX command(s) above, then run this preflight again"
  else bad "prerequisites NOT READY: fix the FAIL lines above (each says what to do), then run this preflight again"; fi
else
  rm -f "$KIT/prerequisites.txt"
  bad "00-prerequisites.sh is missing next to this script: copy it to /tmp with the other kit scripts"
fi

# 5. Vendor files pinned by the native controller (info only; Auto stays OFF in this kit)
check_hash() { # path expected
  if [ ! -f "$1" ]; then warn "vendor file missing: $1"; return; fi
  H=$(sha256sum "$1" | cut -d' ' -f1)
  [ "$H" = "$2" ] && ok "vendor hash $1" || warn "vendor hash differs: $1 (native switching would be blocked VENDOR-CODE-CHANGED)"
}
# Plain OpenWrt has no GL.iNet vendor files by design (monitoring only, no native switching): one INFO line instead of
# four "vendor file missing" warnings on a correct installation (item 159 F-03, OpenWrt 24.10.8 VM, 09.11.2026).
if [ -z "$GLV" ]; then
  say "INFO  GL.iNet vendor files not checked: plain OpenWrt has none (monitoring only, PLAIN-OPENWRT-MONITOR-ONLY)"
else
check_hash /usr/bin/rtp2.sh d6863630241e0bc68f56cc1eb8ccca45006083c1166e742e8500b28b5e2a544e
check_hash /usr/bin/setup_instance_via.lua d18e9659bed098ad3f381a921888429f8a50f314a21748eaa566db0d74ca37f8
check_hash /lib/functions/vpn_func/route_policy_func.sh 25a74cb70c609e3229a2f99ff2253171dc4ec3f491ffd2e140928f1b11f6c5a8
check_hash /lib/functions/vpn_func/global_leak_drop.sh b324ae48bd31190d7d00833c906e15a43a6f2bf10147eb892ac16fd594a71782
fi

# 6. Acceleration / IPv6 (info)
say "INFO  mtkhnat.global.enable=$(uci -q get mtkhnat.global.enable) glipv6.globals.enabled=$(uci -q get glipv6.globals.enabled)"
say "INFO  flow_offloading: $(uci -q show firewall | grep -E 'flow_offloading' | tr '\n' ' ')"

# 7. Own configuration: non-secret native_* options only
if [ -f /etc/config/homensai_vpn ]; then
  for k in enabled monitor_only native_enabled native_until native_proof_scope native_order_direction; do
    say "INFO  homensai_vpn.main.$k=$(uci -q get homensai_vpn.main.$k)"
  done
  [ "$(uci -q get homensai_vpn.main.native_enabled)" = "1" ] && bad "native_enabled=1 (Auto must be OFF before installing)"
  [ -n "$(uci -q get homensai_vpn.main.native_prepare_acceleration)" ] && bad "native_prepare_acceleration is set (remove before installing)"
  [ -n "$(uci -q changes homensai_vpn)" ] && bad "pending uci changes for homensai_vpn (commit or revert deliberately first)"
fi

# 8. Controller / guard state
if nft list table inet homensai_vpn_guard >/dev/null 2>&1; then bad "owned nft guard table present: LAN forwarding may be blocked (see EMERGENCY.md)"; else ok "no owned nft guard table"; fi
if [ -f /etc/homensai-vpn/native-transaction.json ]; then
  PH=$(sed -n 's/.*"phase": *"\([A-Z-]*\)".*/\1/p' /etc/homensai-vpn/native-transaction.json | head -1)
  say "INFO  native journal phase=${PH:-unparsed}"
  case "$PH" in ARMED|APPLYING|WAIT-CLIENT|COMMITTED|HELD-ON-RESERVE|RESTORING) bad "active native journal phase $PH";; esac
fi
[ -f /var/run/homensai-vpn/native-status.json ] && say "INFO  native-status: $(sed -n 's/.*"state": *"\([A-Z-]*\)".*/\1/p' /var/run/homensai-vpn/native-status.json | head -1)"

# 9. Fingerprint of protected network state (hash only, nothing printed)
( uci export network; uci export firewall; ip -4 route show table main ) 2>/dev/null | sha256sum | cut -d' ' -f1 > "$KIT/fingerprint.before"
ok "protected fingerprint saved ($(cut -c1-12 "$KIT/fingerprint.before")...)"

if [ -n "${UNSUPPORTED:-}" ]; then say "== RESULT: NOT SUPPORTED (this router; nothing to fix or install) =="
else say "== RESULT: $([ $FAIL -eq 0 ] && echo 'READY to continue' || echo 'NOT READY, fix FAIL lines') =="; fi
say "Report: $OUT (contains no secrets; copy it to your PC to keep it)"
exit $FAIL
