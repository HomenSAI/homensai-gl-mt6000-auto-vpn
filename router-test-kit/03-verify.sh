#!/bin/sh
# HomenSAI Auto VPN test kit, step 3: READ-ONLY post-install verification.
# Usage: sh 03-verify.sh            (add "wait" to give the monitor up to 90 s to produce a first sample and rpcd up to
#                                   5 min to register the RPC object homensai-vpn)
KIT=${HOMENSAI_KIT:-/tmp/homensai-kit}
RPC_WAIT=${HOMENSAI_RPC_WAIT:-300}
EXPECTED_VERSION=2.1.0-alpha13
FAIL=0
ok()  { echo "PASS  $*"; }
bad() { echo "FAIL  $*"; FAIL=1; }

INST=$(opkg status homensai-auto-vpn 2>/dev/null | sed -n 's/^Version: //p')
# 05.12 (owner «исправь сразу»): the package is <version>-<release revision> (2.1.0-alpha13-142), not always -1 - any numeric revision of THIS version passes
REV=${INST#${EXPECTED_VERSION}-}
# C14 (136 review): after 02-install.sh the EXACT package it installed ($KIT/version.expected) must be the installed one - opkg can return
# 0 while the previous package refused its removal and stays; only without that file (a standalone run) any numeric revision passes
WANT=$(cat "$KIT/version.expected" 2>/dev/null)
if [ -n "$WANT" ]; then
  [ "$INST" = "$WANT" ] && ok "package $INST (the one 02-install.sh installed)" || bad "package '$INST' (02-install.sh installed $WANT: INSTALLED-VERSION-MISMATCH)"
else
  case "$INST" in
    "${EXPECTED_VERSION}"-[0-9]*) [ -z "$(printf '%s' "$REV" | tr -d 0-9)" ] && ok "package $INST" || bad "package '$INST' (expected ${EXPECTED_VERSION}-<revision>)" ;;
    *) bad "package '$INST' (expected ${EXPECTED_VERSION}-<revision>)" ;;
  esac
fi

WAITED=
if [ "$1" = "wait" ]; then
  i=0; while [ $i -lt 18 ] && [ ! -s /var/run/homensai-vpn/status.json ]; do sleep 5; i=$((i+1)); done
  # E-3 (emulator install runs 3-4): right after an installation, and again after every rpcd reload, rpcd needs a while
  # before it lists the object homensai-vpn (older packages answered rpcd's "list" with a slow Python start; rpcd waits
  # for it). A reload restarts that wait, so the remedy is waiting, not reloading: poll for up to RPC_WAIT s.
  WAITED=0
  while ! ubus list homensai-vpn >/dev/null 2>&1 && [ "$WAITED" -lt "$RPC_WAIT" ]; do
    [ $((WAITED % 30)) -eq 0 ] && echo "INFO  waiting for rpcd to register the RPC object homensai-vpn: $WAITED s of up to $RPC_WAIT s (normal right after an installation; do not reload rpcd, that starts the wait again)"
    sleep 5; WAITED=$((WAITED+5))
  done
  # Item 159 F-18 (VM OpenWrt 21.02.7 and 24.10.8): remove + install again without a reboot found the previous
  # installation's status in RAM (SERVICE-STOPPED, no or an old time) and checked the restart in progress (the first new
  # sample came 20 s later). Wait (up to 90 s) until the status answer itself is a running sample: a time within 30 s of
  # the router clock and no SERVICE-STOPPED.
  i=0; while [ $i -lt 18 ]; do
    ST0=$(ubus -t 30 call homensai-vpn status 2>/dev/null)
    T0=$(echo "$ST0" | jsonfilter -e '@.time' 2>/dev/null | cut -d. -f1); E0=$(echo "$ST0" | jsonfilter -e '@.error' 2>/dev/null)
    N0=$(date +%s)
    [ -n "$T0" ] && [ "$E0" != SERVICE-STOPPED ] && [ $((N0 - T0)) -le 30 ] && [ $((N0 - T0)) -ge -5 ] && break
    sleep 5; i=$((i+1))
  done
fi

# G7 (install run 1, 07.11.2026): tell a slow answer from a missing RPC object. ubus waits 30 s by default; a timeout
# (rc 7) means the service is there but busy (first start, monitor restarting), "Not found" (rc 4) means rpcd does not
# know the object yet.
UBUS_ERR="$KIT/ubus-status.err"
mkdir -p "$KIT" 2>/dev/null
ST=$(ubus -t 60 call homensai-vpn status 2>"$UBUS_ERR"); UBUS_RC=$?
if [ -z "$ST" ]; then
  if [ "$UBUS_RC" = 7 ] || grep -qi 'timed out' "$UBUS_ERR" 2>/dev/null; then
    bad "status call timed out (rpcd gives the program 30 s): the router service answers too slowly (first start, a busy router, or the monitor keeps restarting - see the monitor line below); wait 2 minutes and run sh 03-verify.sh wait again"
  elif [ "$UBUS_RC" = 4 ] || grep -qi 'not found' "$UBUS_ERR" 2>/dev/null; then
    if [ -n "$WAITED" ]; then
      bad "status RPC object homensai-vpn not found after waiting $WAITED s: check that the package is installed (opkg status homensai-auto-vpn) and read logread -e rpcd; only then, once, /etc/init.d/rpcd restart and sh 03-verify.sh wait again"
    else
      bad "status RPC object homensai-vpn not found: rpcd has not registered it yet (normal for a few minutes after an installation); run sh 03-verify.sh wait (it waits up to 5 minutes); do not reload rpcd, that starts the wait again"
    fi
  else
    bad "status call failed (ubus exit $UBUS_RC: $(head -c 200 "$UBUS_ERR" 2>/dev/null)); see logread -e homensai-vpn"
  fi
else
  V=$(echo "$ST" | jsonfilter -e '@.version')
  [ "$V" = "$EXPECTED_VERSION" ] && ok "running agent version $V" || bad "running agent '$V' (stale bytecode? see README troubleshooting)"
  ERR=$(echo "$ST" | jsonfilter -e '@.error')
  [ -z "$ERR" ] && ok "no service error" || bad "service error: $ERR"
  T=$(echo "$ST" | jsonfilter -e '@.time' | cut -d. -f1)
  NOW=$(date +%s)
  if [ -n "$T" ] && [ $((NOW - T)) -le 90 ] && [ $((NOW - T)) -ge -5 ]; then ok "status fresh ($((NOW - T)) s old)"; else bad "status not fresh (time=$T now=$NOW; router clock correct? monitor running? see the monitor line below)"; fi
  echo "INFO  profiles seen: $(echo "$ST" | jsonfilter -e '@.profiles[*].id' | wc -l)"
  echo "INFO  auto_control: $(echo "$ST" | jsonfilter -e '@.auto_control.requested')"
  echo "INFO  native state: $(echo "$ST" | jsonfilter -e '@.native_failover.state')"
fi

[ "$(uci -q get homensai_vpn.main.native_enabled)" != "1" ] && ok "Auto (native_enabled) is OFF" || bad "native_enabled=1"
nft list table inet homensai_vpn_guard >/dev/null 2>&1 && bad "owned nft guard present" || ok "no owned nft guard"

# G7: the monitor is the Lua monitor (default since 2.0.0-alpha24), hv-core (Lua monitor + Auto in one process) or the
# Python monitor (option lua_monitor 0, integrity mode python, or LUA-MODULE-MISSING). Monitoring always runs
# (MONITOR-ALWAYS-ON): there is no switch to start it. One process whose pid stays the same for 10 s is a running monitor;
# a changing pid is a crash loop (procd restarts it).
MONITOR_RX='homensai-vpn/(agent[.]py|lua/monitor[.]lua|lua/hv_core[.]lua) daemon'
monitor_pids() { ps w 2>/dev/null | awk -v rx="$MONITOR_RX" '$0 ~ rx && $0 !~ /awk/ {printf "%s ", $1}'; }
monitor_kind() { ps w 2>/dev/null | awk -v rx="$MONITOR_RX" '$0 ~ rx && $0 !~ /awk/ {for (i = 1; i <= NF; i++) if ($i ~ /homensai-vpn\//) {sub(/.*homensai-vpn\//, "", $i); print $i; exit}}'; }
P1=$(echo $(monitor_pids)); N=$(echo $P1 | wc -w)
if [ "$N" = 1 ]; then
  sleep 10; P2=$(echo $(monitor_pids))
  if [ "$P1" = "$P2" ]; then ok "one monitor process ($(monitor_kind), pid $P1)"
  else bad "the monitor restarts again and again (pid $P1 -> ${P2:-none}): logread -e homensai-vpn | tail -n 30 shows why; a missing package is named there (LUA-MODULE-MISSING)"; fi
elif [ "$N" = 0 ]; then
  bad "no monitor process: monitoring always runs, so it crashed or did not start; logread -e homensai-vpn | tail -n 30 shows why, then /etc/init.d/homensai-vpn restart"
else
  bad "monitor processes: $N ($P1): more than one; /etc/init.d/homensai-vpn restart"
fi
LUAMISS=$(cat /var/run/homensai-vpn/lua-deps.json 2>/dev/null | jsonfilter -e '@.package' 2>/dev/null)
[ -z "$LUAMISS" ] || echo "WARN  LUA-MODULE-MISSING: the fast Lua monitor cannot run, the Python monitor runs instead; fix: opkg update && opkg install $LUAMISS && /etc/init.d/homensai-vpn restart"

# Self-check of the installed files (TODO item 15): every file matches the shipped manifest, the postinst made the
# pristine copy and the service start wrote its report. Read-only.
if [ -x /usr/sbin/homensai-vpn-integrity ]; then
  sh /usr/sbin/homensai-vpn-integrity verify >/dev/null 2>&1 && ok "program files match the manifest" || bad "program files differ from the manifest (homensai-vpn-emergency verify)"
  [ -s /etc/homensai-vpn/pristine/payload.tar.gz ] && ok "pristine copy present ($(wc -c </etc/homensai-vpn/pristine/payload.tar.gz) bytes)" || bad "no pristine copy (INTEGRITY-SNAPSHOT-* in logread)"
  echo "INFO  integrity report: $(cat /var/run/homensai-vpn/integrity.json 2>/dev/null || echo none)"
fi

if [ -f "$KIT/fingerprint.before" ]; then
  NOWFP=$( ( uci export network; uci export firewall; ip -4 route show table main ) 2>/dev/null | sha256sum | cut -d' ' -f1)
  [ "$NOWFP" = "$(cat "$KIT/fingerprint.before")" ] && ok "network/firewall/main-route fingerprint unchanged" || bad "protected fingerprint CHANGED (VPN reconnects can change routes; compare before blaming the package)"
else
  echo "WARN  no baseline fingerprint (run 01-preflight.sh before installing)"
fi
echo "== RESULT: $([ $FAIL -eq 0 ] && echo PASS || echo FAIL) =="
exit $FAIL
