#!/bin/sh
# HomenSAI Auto VPN test kit, step 0: READ-ONLY prerequisite check. POSIX sh/busybox only: no python3, no lua needed.
# Checks, before anything is installed: the package manager, board and firmware, every package and module the program
# needs (with minimum and tested versions), the Python modules, free and writable storage and the package lists.
# Prints PASS/WARN/FAIL/INFO per item and, for anything missing or too old, the exact command to fix it.
# Changes nothing on the router except files under /tmp/homensai-kit. Prints no keys, tokens or passwords.
# Run on the router:  sh 00-prerequisites.sh      (01-preflight.sh runs it too; 02-install.sh requires its READY)
# The table below must equal router/files/usr/share/homensai-vpn/requirements.json (router/tests/test_prerequisites.py).
KIT=${HOMENSAI_KIT:-/tmp/homensai-kit}
ROOT=${HOMENSAI_ROOT:-}
mkdir -p "$KIT" && chmod 700 "$KIT"
OUT="$KIT/prerequisites.txt"
: > "$OUT"
rm -f "$KIT/.missing" "$KIT/.upgrade" "$KIT/.newer"
FAIL=0
say()  { echo "$*" | tee -a "$OUT"; }
ok()   { say "PASS  $*"; }
bad()  { say "FAIL  $*"; FAIL=1; }
warn() { say "WARN  $*"; }
info() { say "INFO  $*"; }
MISSING=''; UPGRADE=''; ABSENT_FROM_FEEDS=''

# kind|package|alternatives(,)|install name|check (cmd|file|lua)|target|minimum|highest known version (router record or the
# OpenWrt 21.02.7 feed reference, whichever is newer)
REQUIREMENTS='
depends|python3|||cmd|/usr/bin/python3|3.9|3.9.16-1
depends|lua|||cmd|/usr/bin/lua|5.1.5|5.1.5-9
depends|lua-cjson|||lua|cjson||2.1.0-2
depends|libuci-lua|||lua|uci||2021-04-14-4b3db117-5
depends|libubus-lua|||lua|ubus||2021-06-30-4fc532c8-2
depends|libubox-lua|||lua|uloop||2021-05-16-b14c4688-2
depends|luci-lib-nixio|||lua|nixio||git-20.234.06894-c4a4e43
depends|curl|||cmd|/usr/bin/curl||7.83.1-4.1
depends|ip-full|||file|/usr/libexec/ip-full||5.11.0-3
depends|ubus|||cmd|/bin/ubus||2021-06-30-4fc532c8-2
depends|rpcd|||cmd|/sbin/rpcd||2022-02-19-8d26a1ba-1
depends|luci-base|||file|/www/luci-static/resources/luci.js||git-23.093.57360-e98243e
depends|ca-bundle|||file|/etc/ssl/certs/ca-certificates.crt||20211016-1
system|uhttpd|||cmd|/usr/sbin/uhttpd||2021-03-21-15346de8-2
system|jsonfilter|||cmd|/usr/bin/jsonfilter||2018-02-04-c7e938d6-1
system|usign|||cmd|/usr/bin/usign||2020-05-23-f1f65026-1
system|busybox|||cmd|/bin/busybox||1.33.2-2
auto|nftables|nftables-json,nftables-nojson|nftables-json|cmd|/usr/sbin/nft||0.9.6-2
optional|wireguard-tools|||cmd|/usr/bin/wg||1.0.20210223-2
optional|openvpn-openssl|||cmd|/usr/sbin/openvpn||2.6.12-1
optional|conntrack|||cmd|/usr/sbin/conntrack||1.4.6-3
optional|tc-tiny|tc-full,tc-bpf||cmd|/sbin/tc||5.11.0-3
'
# plain OpenWrt: the VPN software installed when the router has neither (requirements.json plain_openwrt.vpn_packages)
VPN_PACKAGES='wireguard-tools kmod-wireguard luci-proto-wireguard openvpn-openssl luci-app-openvpn'
PYTHON_MODULES='argparse base64 bisect collections concurrent.futures contextlib copy ctypes datetime errno fcntl functools gc glob gzip hashlib hmac http.client importlib io ipaddress json math pathlib random re select shlex shutil signal socket ssl stat statistics struct subprocess tarfile tempfile threading unicodedata urllib.request uuid zlib'

# ver_cmp A B: prints lt, eq or gt (numbers compare as numbers, words as text; "3.9" < "3.9.16-1")
ver_cmp() {
  awk -v a="$1" -v b="$2" '
  function parts(s, val, num,   n) { n = 0
    while (s != "") {
      if (match(s, /^[0-9]+/)) { n++; val[n] = substr(s, 1, RLENGTH); num[n] = 1; s = substr(s, RLENGTH + 1) }
      else if (match(s, /^[A-Za-z]+/)) { n++; val[n] = substr(s, 1, RLENGTH); num[n] = 0; s = substr(s, RLENGTH + 1) }
      else s = substr(s, 2)
    }
    return n }
  BEGIN { na = parts(a, va, ta); nb = parts(b, vb, tb); n = (na > nb) ? na : nb; r = "eq"
    for (i = 1; i <= n && r == "eq"; i++) {
      if (i > na) r = "lt"; else if (i > nb) r = "gt"
      else if (ta[i] && tb[i]) { if (va[i] + 0 < vb[i] + 0) r = "lt"; else if (va[i] + 0 > vb[i] + 0) r = "gt" }
      else if (va[i] < vb[i]) r = "lt"; else if (va[i] > vb[i]) r = "gt"
    }
    print r }'
}

# installed version of a package (or of the first installed alternative); empty when opkg does not list it
pkg_version() {
  local name v
  for name in "$@"; do
    v=$(opkg status "$name" 2>/dev/null | awk '/^Version:/ {v=$2} /^Status:.* installed$/ {i=1} END {if (i) print v}')
    [ -n "$v" ] && { echo "$v"; return 0; }
  done
  return 1
}

# config storage writable without python (G1, install run 1): test -w plus the options of the mount that holds it
config_writable() {
  [ -d "$ROOT/etc/config" ] && [ -w "$ROOT/etc/config" ] || return 1
  awk -v p="${ROOT:-}/etc/config" '
    { m = $2; if ((m == "/" || p == m || index(p, m "/") == 1) && length(m) >= length(best)) { best = m; opt = $4 } }
    END { split(opt, o, ","); exit (o[1] == "rw") ? 0 : 1 }' "${HOMENSAI_MOUNTS:-/proc/mounts}"
}

say "== HomenSAI prerequisites $(date -u '+%Y-%m-%dT%H:%M:%SZ') (read-only, no python needed) =="

# 1. Package manager
if command -v opkg >/dev/null 2>&1; then ok "package manager opkg"
elif command -v apk >/dev/null 2>&1; then bad "package manager apk (OpenWrt 25.x): this .ipk package needs opkg (OpenWrt 21.02 to 24.10)"
else bad "no package manager (opkg) found: this is not an OpenWrt-based firmware"; fi

# 2. Board, firmware, OpenWrt release. Supported scope: GL.iNet firmware on a GL-MT3000 or GL-MT6000 (monitoring; Auto on
# the GL-MT3000) and, since 2.1.0-alpha12 (ROADMAP item 7), plain OpenWrt 21.02 to 24.10 on any board: monitoring only, the
# channels are the netifd WireGuard interfaces and the OpenVPN client instances; the package sets monitor-only mode itself
# (postinst, no conffile clash) and Auto is not offered there (it is verified only with GL.iNet 4.11.0).
# NOT-SUPPORTED (READY impossible, no package offered): no OpenWrt at all, an apk-based OpenWrt 25.x, GL.iNet firmware on
# another board without the monitor-only switch.
NOT_SUPPORTED=''
unsupported() { say "FAIL  NOT-SUPPORTED $*"; FAIL=1; NOT_SUPPORTED=1; }
BOARD_JSON=$(ubus call system board 2>/dev/null)
BOARD=$(echo "$BOARD_JSON" | jsonfilter -e '@.board_name' 2>/dev/null)
GLV=$(cat "$ROOT/etc/glversion" 2>/dev/null | tr -d '\n')
PLATFORM=gl
if [ -z "$GLV" ]; then
  if grep -q "^DISTRIB_ID=.\{0,1\}OpenWrt" "$ROOT/etc/openwrt_release" 2>/dev/null; then
    PLATFORM=plain-openwrt
    if command -v opkg >/dev/null 2>&1; then
      ok "plain OpenWrt without GL.iNet firmware (board '${BOARD:-unknown}'; PLAIN-OPENWRT-MONITOR-ONLY): monitoring only - the channels are the netifd WireGuard interfaces and the OpenVPN client instances; the package turns on monitor-only mode itself; Auto is not offered (verified only with GL.iNet firmware 4.11.0)"
      warn "PLAIN-OPENWRT-MONITOR-ONLY: this configuration (plain OpenWrt, no GL.iNet firmware) was tested only in emulation (virtual machines with OpenWrt 21.02 to 24.10) and has NOT been tested on a real empty router. Installing it is at your own risk. / эта конфигурация (обычный OpenWrt без прошивки GL.iNet) проверена только в эмуляции (виртуальные машины с OpenWrt 21.02-24.10) и НЕ проверена на настоящем пустом роутере. Установка на ваш риск."
    else
      unsupported "plain OpenWrt with apk (25.x) (board '${BOARD:-unknown}'; PLAIN-OPENWRT-NOT-SUPPORTED): this .ipk package needs opkg (OpenWrt 21.02 to 24.10). Do not install packages for it"
    fi
  else
    PLATFORM=unknown
    unsupported "no GL.iNet firmware and no OpenWrt release file (board '${BOARD:-unknown}'; FIRMWARE-NOT-OPENWRT): this is not an OpenWrt-based firmware. Do not install packages for it"
  fi
else
  case "$BOARD" in
    glinet,mt3000-snand) ok "board $BOARD (GL-MT3000: monitoring and continuous Auto)";;
    glinet,gl-mt6000) ok "board $BOARD (GL-MT6000: monitoring; continuous Auto not accepted yet)";;
    *) if [ "$(uci -q get homensai_vpn.main.monitor_only 2>/dev/null)" = 1 ]; then warn "board '${BOARD:-unknown}' is not a supported model; monitor-only mode is set, so only monitoring will run (no Auto)"
       else unsupported "board '${BOARD:-unknown}' is not a GL-MT3000 or GL-MT6000 (MONITOR-ONLY-DEPLOYMENT): the package does not start its services on other models. Do not install packages for it. What to do: use a GL-MT3000 or GL-MT6000 with GL.iNet firmware 4.11.0"; fi;;
  esac
  case "$GLV" in
    4.11.0) ok "GL.iNet firmware $GLV (tested)";;
    *) warn "GL.iNet firmware $GLV is not the tested 4.11.0: monitoring works; Auto is refused (UNSUPPORTED-FIRMWARE)";;
  esac
fi
info "PLATFORM=$PLATFORM"
OWRT=$(sed -n "s/^DISTRIB_RELEASE='\{0,1\}\([^']*\)'\{0,1\}$/\1/p" "$ROOT/etc/openwrt_release" 2>/dev/null | head -n 1)
OWRT_NUM=$(echo "$OWRT" | sed -n 's/^\([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p')
if [ -z "$OWRT_NUM" ]; then warn "OpenWrt release '${OWRT:-unknown}' unknown (needs 21.02 or newer; tested 21.02)"
elif [ "$(ver_cmp "$OWRT_NUM" 21.02)" = lt ]; then bad "OpenWrt $OWRT is older than 21.02: not supported"
elif [ "$(ver_cmp "$OWRT_NUM" 25)" != lt ]; then bad "OpenWrt $OWRT uses apk: this .ipk package needs OpenWrt 21.02 to 24.10 (opkg)"
elif [ "$(ver_cmp "$OWRT_NUM" 21.02)" = gt ]; then warn "OpenWrt $OWRT is newer than the tested 21.02: not yet verified, expected to work"
else ok "OpenWrt $OWRT"; fi
info "kernel=$(uname -r) architecture=$(uname -m) (the package is architecture-independent)"

# NOT-SUPPORTED: the package and storage checks would only invite installing packages that cannot make this router work
if [ -n "$NOT_SUPPORTED" ]; then
  info "package and storage checks skipped: this router is not supported (NOT-SUPPORTED line above); nothing needs to be installed for this program"
  say "== RESULT: NOT SUPPORTED =="
  say "This router is not supported: do not install packages or the program. Guide: section 1 'What you need' and Help 'Plain OpenWrt and other models'."
  say "Report: $OUT (contains no secrets)"
  exit 1
fi

# 3. Packages and modules
LUA_OK=0; [ -x "$ROOT/usr/bin/lua" ] && LUA_OK=1
echo "$REQUIREMENTS" | while IFS='|' read -r kind package alternatives install check target minimum tested; do
  [ -n "$package" ] || continue
  names="$package $(echo "$alternatives" | tr ',' ' ')"
  [ -n "$install" ] || install=$package
  version=$(pkg_version $names)
  case "$check" in
    cmd) present=0; [ -x "$ROOT$target" ] && present=1; what="$target";;
    file) present=0; [ -e "$ROOT$target" ] && present=1; what="$target";;
    lua) what="Lua module $target"
         if [ "$LUA_OK" = 1 ] && "$ROOT/usr/bin/lua" -e "require('$target')" >/dev/null 2>&1; then present=1
         elif [ "$LUA_OK" = 1 ]; then present=0; else present=unknown; fi;;
  esac
  case "$kind" in depends|system) level=bad;; auto) level=warn;; *) level=info;; esac
  if [ -z "$version" ] && [ "$present" != 1 ]; then
    case "$kind" in
      depends|system) $level "dependency $package missing ($what) -> opkg update && opkg install $install"; echo "$install" >> "$KIT/.missing";;
      auto) warn "$package missing ($what): monitoring works, Auto cannot run its protection table -> opkg update && opkg install $install";;
      *) info "$package not installed ($what): needed only for this feature -> opkg install $install";;
    esac
    continue
  fi
  if [ -n "$version" ] && [ "$present" = 0 ]; then
    $level "$package $version is installed but $what does not work (a damaged or incomplete install); do not force anything: compare with the guide, section "Packages the program needs", and ask for help"
    continue
  fi
  if [ -z "$version" ]; then
    warn "$package: $what is present but opkg does not list the package; opkg will add it from the feed during the installation"
    continue
  fi
  if [ -n "$minimum" ] && [ "$(ver_cmp "$version" "$minimum")" = lt ]; then
    $level "$package $version is older than the minimum $minimum -> opkg update && opkg upgrade $install"; echo "$install" >> "$KIT/.upgrade"
    continue
  fi
  if [ -n "$tested" ] && [ "$(ver_cmp "$version" "$tested")" = gt ]; then
    echo "$package $version|$tested" >> "$KIT/.newer"
  else
    ok "$package $version (minimum ${minimum:-any 21.02}, known up to $tested)"
  fi
done
# Item 159 F-03: a newer firmware (OpenWrt 24.10) has ~20 such packages; one WARN line instead of twenty (the loop runs in
# a pipe, so its findings come back through a file like .missing)
if [ -s "$KIT/.newer" ]; then
  if [ "$(wc -l < "$KIT/.newer")" -eq 1 ]; then
    IFS='|' read -r one tested_one < "$KIT/.newer"
    warn "$one is newer than the highest known version $tested_one: not yet verified, expected to work"
  else
    warn "$(wc -l < "$KIT/.newer" | tr -d ' ') packages are newer than the highest known versions (not yet verified, expected to work): $(cut -d'|' -f1 "$KIT/.newer" | tr '\n' ';' | sed 's/;$//; s/;/, /g')"
  fi
fi
rm -f "$KIT/.newer"
# 3b. VPN software on plain OpenWrt (GL.iNet firmware has its own). The same package names on 21.02, 22.03, 23.05 and 24.10:
# WireGuard = wireguard-tools (wg) + kmod-wireguard (kernel module) + luci-proto-wireguard (LuCI page), OpenVPN =
# openvpn-openssl + luci-app-openvpn. Without either the router has no VPN channel to watch: FAIL with one FIX line for
# both (install-all.sh runs it only with --install-router-packages, i.e. with the owner's consent).
if [ "$PLATFORM" = plain-openwrt ]; then
  WG_OK=0; OVPN_OK=0
  if [ -x "$ROOT/usr/bin/wg" ] && { [ -d "$ROOT/sys/module/wireguard" ] || ls "$ROOT"/lib/modules/*/wireguard.ko >/dev/null 2>&1; }; then WG_OK=1; fi
  [ -x "$ROOT/usr/sbin/openvpn" ] && OVPN_OK=1
  # netifd reads its protocol handlers only when it starts: right after wireguard-tools was installed it does not know
  # proto wireguard (emulator run 08.11.2026: interface error NO_DEVICE) until a reboot or a network restart
  if [ "$WG_OK" = 1 ] && command -v ubus >/dev/null 2>&1 && ubus call network get_proto_handlers >/dev/null 2>&1 &&
     ! ubus call network get_proto_handlers 2>/dev/null | grep -q '"wireguard"'; then
    warn "WIREGUARD-NETIFD-RESTART-NEEDED: WireGuard was installed after netifd started, so netifd does not know proto wireguard yet: reboot the router once before adding WireGuard channels (or /etc/init.d/network restart: every interface goes down for a few seconds)"
  fi
  if [ "$WG_OK" = 1 ]; then ok "WireGuard present (wg and the wireguard kernel module)"; else info "WireGuard not installed (wireguard-tools kmod-wireguard luci-proto-wireguard)"; fi
  if [ "$OVPN_OK" = 1 ]; then ok "OpenVPN present (/usr/sbin/openvpn)"; else info "OpenVPN not installed (openvpn-openssl luci-app-openvpn)"; fi
  if [ "$WG_OK" = 0 ] && [ "$OVPN_OK" = 0 ]; then
    bad "VPN-PACKAGES-MISSING: neither WireGuard nor OpenVPN is installed, so this router has no VPN channel to watch -> opkg update && opkg install $VPN_PACKAGES"
    for p in $VPN_PACKAGES; do echo "$p" >> "$KIT/.missing"; done
    info "VPN-RECOMMENDATION: No VPN provider yet? I recommend NordVPN. https://refer-nordvpn.com/liqTkpmetbE Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider. / Нет VPN-провайдера? Рекомендую NordVPN. https://refer-nordvpn.com/liqTkpmetbE Реферальная ссылка: если вы оформите подписку по ней, автор программы может получить вознаграждение от NordVPN. Программа работает с любым провайдером WireGuard или OpenVPN."
  fi
fi
# Lines shown to the person stay ASCII: install-all.sh strips every non-ASCII byte of router output (F-01, item 159).
# 3c. VPN channels (both platforms): the program watches a pair, Auto needs two. Fewer is said honestly; it does not block
# the installation (monitoring of one channel works). Add channels afterwards: page "Add a VPN channel" («Добавить
# VPN-канал») (a provider .conf or .ovpn file), the GL.iNet VPN client page, or LuCI Network > Interfaces / VPN > OpenVPN.
count_channels() {
  if [ "$PLATFORM" = gl ]; then
    { uci -q show wireguard 2>/dev/null | grep -c "^wireguard\.peer_[0-9]*="
      uci -q show ovpnclient 2>/dev/null | grep -c "^ovpnclient\.[0-9]*_[0-9]*="; } | awk '{n+=$1} END {print n+0}'
  else
    { uci -q show network 2>/dev/null | awk -F= '$1 ~ /^network\.[A-Za-z0-9_.-]*\.proto$/ && $2 == "'"'"'wireguard'"'"'" {n++} END {print n+0}'
      uci -q show openvpn 2>/dev/null | awk -F= '
        $2 == "openvpn" { split($1, k, "."); s[k[2]] = 1 }
        { split($1, k, "."); if (k[3] == "enabled") en[k[2]] = $2; if (k[3] == "mode" && $2 == "'"'"'server'"'"'") srv[k[2]] = 1
          if (k[3] == "server" || k[3] == "server_bridge") srv[k[2]] = 1 }
        END { for (x in s) if (!srv[x] && !((x == "sample_server" || x == "sample_client" || x == "custom_config") && en[x] != "'"'"'1'"'"'")) n++
              print n + 0 }'; } | awk '{n+=$1} END {print n+0}'
  fi
}
if [ "$PLATFORM" != unknown ]; then
  CHANNELS=$(count_channels)
  case "$CHANNELS" in
    0) warn "NO-VPN-CHANNELS: no VPN channel is configured on this router yet: the program has nothing to watch. After the installation add two: page 'Add a VPN channel' (a provider .conf or .ovpn file)$([ "$PLATFORM" = gl ] && echo ', or the GL.iNet VPN client page' || echo ', or LuCI')";;
    1) warn "ONE-VPN-CHANNEL: one VPN channel is configured: monitoring works, a primary/reserve pair needs a second one. Add it after the installation: page 'Add a VPN channel'";;
    *) ok "VPN channels configured: $CHANNELS";;
  esac
  if [ "$CHANNELS" = 0 ]; then info "VPN-RECOMMENDATION: No VPN provider yet? I recommend NordVPN. https://refer-nordvpn.com/liqTkpmetbE Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider. / Нет VPN-провайдера? Рекомендую NordVPN. https://refer-nordvpn.com/liqTkpmetbE Реферальная ссылка: если вы оформите подписку по ней, автор программы может получить вознаграждение от NordVPN. Программа работает с любым провайдером WireGuard или OpenVPN."; fi
fi
[ ! -f "$KIT/.missing" ] || { MISSING=$(tr '\n' ' ' < "$KIT/.missing"); FAIL=1; }
[ ! -f "$KIT/.upgrade" ] || { UPGRADE=$(tr '\n' ' ' < "$KIT/.upgrade"); FAIL=1; }
rm -f "$KIT/.missing" "$KIT/.upgrade"
# the while loop above runs in a subshell: its FAIL lines are counted again from the report
grep -q '^FAIL  ' "$OUT" && FAIL=1

# 4. Python modules the program imports (python3 split into python3-* parts on OpenWrt; the full python3 pulls them all)
if [ -x "$ROOT/usr/bin/python3" ]; then
  PYMISS=''
  for m in $PYTHON_MODULES; do "$ROOT/usr/bin/python3" -c "import $m" >/dev/null 2>&1 || PYMISS="$PYMISS $m"; done
  if [ -z "$PYMISS" ]; then ok "python3 modules: all $(echo $PYTHON_MODULES | wc -w) the program imports load"
  else bad "python3 modules missing:$PYMISS -> opkg update && opkg install python3 (the full package pulls every part)"; fi
fi

# 5. Storage and memory
FREE_KB=$(df -k "$ROOT/overlay" 2>/dev/null | awk 'NR==2{print $4}')
[ -n "$FREE_KB" ] || FREE_KB=$(df -k "$ROOT/etc" 2>/dev/null | awk 'NR==2{print $4}')
if [ "${FREE_KB:-0}" -ge 20480 ]; then ok "free writable flash ${FREE_KB} KiB (needs 20480)"; else bad "free writable flash ${FREE_KB:-?} KiB, needs 20480 KiB: remove files you do not need (never remount or reformat the flash)"; fi
TMP_KB=$(df -k "$ROOT/tmp" 2>/dev/null | awk 'NR==2{print $4}')
if [ "${TMP_KB:-0}" -ge 8192 ]; then ok "free /tmp ${TMP_KB} KiB (needs 8192 for the package copy)"; else bad "free /tmp ${TMP_KB:-?} KiB, needs 8192: delete old files in /tmp or reboot the router"; fi
if config_writable; then ok "configuration storage /etc/config is writable"; else bad "configuration storage /etc/config is read-only or not writable (overlay full or damaged): free space; never remount or repair the flash by force"; fi
info "MemAvailable=$(awk '/MemAvailable/{print $2" kB"}' /proc/meminfo 2>/dev/null)"

# 6. Package lists and the fix commands
if [ -n "$MISSING$UPGRADE" ]; then
  if [ -z "$(ls -A "$ROOT/var/opkg-lists" 2>/dev/null)" ]; then
    info "the package lists are not downloaded yet: the commands below start with opkg update (needs internet on the router)"
  else
    for p in $MISSING $UPGRADE; do
      [ -n "$(opkg info "$p" 2>/dev/null)" ] || ABSENT_FROM_FEEDS="$ABSENT_FROM_FEEDS $p"
    done
    [ -z "$ABSENT_FROM_FEEDS" ] || bad "not in the configured package feeds:$ABSENT_FROM_FEEDS -> see the guide, section "A package is not in the feed" (official downloads.openwrt.org packages of your exact release and architecture, never random sources)"
  fi
  [ -z "$MISSING" ] || say "FIX   opkg update && opkg install $MISSING"
  [ -z "$UPGRADE" ] || say "FIX   opkg update && opkg upgrade $UPGRADE"
fi

say "== RESULT: $([ $FAIL -eq 0 ] && echo READY || echo 'NOT READY') =="
[ $FAIL -eq 0 ] || say "Fix the FAIL lines (the FIX lines are the commands), then run sh 00-prerequisites.sh again. WARN lines do not block."
say "Report: $OUT (contains no secrets)"
exit $FAIL
