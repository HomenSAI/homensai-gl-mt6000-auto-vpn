#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-108 (owner 29.11; design the internal design notes §11, §12a.1): the recovery program of the USB stick kit.
# POSIX sh / busybox ash, no python (not stock on GL 4.x). It never formats the internal memory, never runs firstboot / jffs2reset,
# never `sysupgrade -n`, never changes the LAN address, never starts Auto, never accepts terms.
#
#   hs-recover.sh [--check]                 (default) checks only: the kit copy (A/B, the newest whole one), the model, the firmware, the
#                                            sha256 of every file, the free RAM, a running transition, the authenticity - changes nothing
#   hs-recover.sh --mode package|config|full --passfile FILE [--accept-stale] [--accept-firmware]
#   (config / full decrypt the kit copies with the owner's key: key.pem of the kit under the recovery phrase in FILE; hs-crypt.sh,
#    the router's OpenSSL only - no openssl = refused why=crypto)
#   options: --kit DIR (the recovery folder; default: the folder of this script or its parent)
#
# a12-108 (Nano usb108 X4, owner 29.11 ~19:54 «фраза владельца»): THE KIT NEVER TRUSTS ITSELF. Every change mode needs the owner's
# recovery phrase: MANIFEST.txt carries `auth <salt>` and MANIFEST.mac = HMAC-SHA256(k_auth, MANIFEST.txt), k_auth =
# PBKDF2-HMAC-SHA256(phrase, salt, 200000, 32) - the router keeps k_auth (kit-auth.key) since the keygen, never the phrase; the stick
# holds no key, so whoever changes the stick cannot make a valid MAC. Before ANY change: the program proven (auth=signed|installed;
# auth=kit-list only for --check), the manifest MACed (no MAC = why=unsigned), --passfile given (why=phrase), the MAC verified with the
# phrase (why=kit-auth), then every file used is copied to RAM and its sha256 checked against the MACed manifest (why=kit-bad) and only
# that RAM copy is used. Without the phrase only --check runs; --check --passfile FILE verifies the MAC as well (nothing changes).
#
# Every run writes a log recovery/logs/YYYYMMDD-HHMMSS__recover.log (no secrets) and prints `HSREC key=value` lines; the last line is
# `HSREC result=ok|refused code=VPN-OWN-439|VPN-OWN-440 why=...`. The page runs ONLY the copy installed with the package
# (/usr/lib/homensai-ov/recovery/hs-recover.sh, M-123 / M-124); a copy started from the stick checks its own sha256 against the
# installed list (or the release signature) first and says when its authenticity is not proven.
# Tests: HS_ROOT prefixes the system paths (/tmp/sysinfo, /etc/glversion, /proc/meminfo, /var/run/homensai-ov), HS_BIN the command
# folder (fake opkg / sysupgrade / usign), HS_NOW the time.
set -u
ROOT="${HS_ROOT:-}"
[ -n "${HS_BIN:-}" ] && PATH="$HS_BIN:$PATH"
MODE=check; KIT=''; STALE=0; FW=0; CONT=0; PASSF=''
while [ $# -gt 0 ]; do
  case "$1" in
    --check) MODE=check;;
    --mode) shift; MODE="${1:-}";;
    --kit) shift; KIT="${1:-}";;
    --accept-stale) STALE=1;;
    --accept-firmware) FW=1;;
    --continue) CONT=1;;
    --passfile) shift; PASSF="${1:-}";;
    *) echo "HSREC result=refused code=VPN-OWN-440 why=usage"; exit 2;;
  esac
  shift
done
case "$MODE" in check|package|config|full) ;; *) echo "HSREC result=refused code=VPN-OWN-440 why=usage"; exit 2;; esac
SELF="$0"
if [ -z "$KIT" ]; then
  d=$(cd "$(dirname "$SELF")" 2>/dev/null && pwd)
  if [ -d "$d/A" ] || [ -d "$d/B" ]; then KIT="$d"; else KIT=$(dirname "$d"); fi
fi
NOW="${HS_NOW:-$(date +%s)}"
STAMP=$(date -u -d "@$NOW" +%Y%m%d-%H%M%S 2>/dev/null || date -u +%Y%m%d-%H%M%S)
LOGD="$KIT/logs"
mkdir -p "$LOGD" 2>/dev/null
LOG="$LOGD/${STAMP}__recover.log"
say() { echo "HSREC $*"; echo "HSREC $*" >>"$LOG" 2>/dev/null; }
refuse() { say "result=refused code=VPN-OWN-440 why=$1${2:+ detail=$2}"; exit 1; }
sha() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
hmac() {  # critic 108 L-3: HMAC-SHA256 (RFC 2104) with $1 = the key hex kept in a shell variable - never an argument of a program
  # (ps / /proc/<pid>/cmdline); the key pads are 0600 files of the private RAM folder $W. $2 = the message file -> the hex
  hk="$1"
  ( umask 077; : > "$W/hi"; : > "$W/ho" ) || return 1
  n=0
  for h in $(printf '%s' "$hk" | sed 's/../& /g'); do
    printf "\\$(printf '%03o' $(( 0x$h ^ 54 )))" >> "$W/hi"
    printf "\\$(printf '%03o' $(( 0x$h ^ 92 )))" >> "$W/ho"
    n=$((n + 1))
  done
  while [ $n -lt 64 ]; do printf '\066' >> "$W/hi"; printf '\134' >> "$W/ho"; n=$((n + 1)); done
  cat "$W/hi" "$2" | openssl dgst -sha256 -binary > "$W/hin" || return 1
  cat "$W/ho" "$W/hin" | openssl dgst -sha256 -binary | od -An -v -tx1 | tr -d ' \n'
  rm -f "$W/hi" "$W/ho" "$W/hin"
}
say "mode=$MODE kit=$KIT"
W=$(mktemp -d "${TMPDIR:-/tmp}/hsrec.XXXXXX") || refuse tmp "no RAM folder"
chmod 700 "$W"
trap 'rm -rf "$W"' EXIT
# ---- the copy: the newest generation whose manifest and files all match (A/B, design §12a.1) ----
best=''; bestgen=-1
for X in A B; do
  M="$KIT/$X/MANIFEST.txt"
  [ -f "$M" ] && [ -f "$KIT/$X/MANIFEST.sha256" ] || { say "copy=$X state=missing"; continue; }
  want=$(cut -d' ' -f1 "$KIT/$X/MANIFEST.sha256")
  [ "$(sha "$M")" = "$want" ] || { say "copy=$X state=bad file=MANIFEST.txt"; continue; }
  ok=1
  while read -r k a b c; do
    [ "$k" = file ] || continue
    case "$c" in */*|..*|'') ok=0; say "copy=$X state=bad file=$c why=name"; break;; esac
    [ -f "$KIT/$X/$c" ] && [ ! -L "$KIT/$X/$c" ] || { ok=0; say "copy=$X state=bad file=$c why=missing"; break; }
    [ "$(sha "$KIT/$X/$c")" = "$a" ] || { ok=0; say "copy=$X state=bad file=$c why=sha256"; break; }
  done <"$M"
  [ $ok = 1 ] || continue
  g=$(sed -n 's/^gen \([0-9][0-9]*\)$/\1/p' "$M")
  say "copy=$X state=ok gen=${g:-0}"
  if [ "${g:-0}" -gt "$bestgen" ]; then bestgen="${g:-0}"; best="$X"; fi
done
[ -n "$best" ] || refuse kit-bad "no whole copy A/B"
C="$KIT/$best"
# the manifest is read ONCE into RAM: what is MACed below is what every later step reads (a stick changed meanwhile changes nothing)
cp "$C/MANIFEST.txt" "$W/MANIFEST.txt" 2>/dev/null || refuse copy "MANIFEST.txt was not copied to RAM"
[ "$(sha "$W/MANIFEST.txt")" = "$(cut -d' ' -f1 "$C/MANIFEST.sha256")" ] || refuse kit-bad "MANIFEST.txt changed while it was read"
M="$W/MANIFEST.txt"
val() { sed -n "s/^$1 //p" "$M" | head -n 1; }
say "use=$best gen=$bestgen pkg=$(val pkg) model=$(val model) gl=$(val gl) made=$(val t)"
# ---- authenticity of this program (design §11.6) ----
mine=$(sha "$SELF")
inst="$ROOT/usr/lib/homensai-ov/recovery/hs-recover.sha256"
auth=unproven
if [ -f "$C/hs-recover.sha256.sig" ] && command -v usign >/dev/null 2>&1; then
  for k in "$ROOT"/etc/homensai-vpn/keys/*; do
    [ -f "$k" ] || continue
    case "$(basename "$k")" in revoked|untrusted*) continue;; esac
    grep -qx "$(basename "$k")" "$ROOT/etc/homensai-vpn/keys/revoked" 2>/dev/null && continue
    usign -V -q -p "$k" -m "$C/hs-recover.sha256" -x "$C/hs-recover.sha256.sig" 2>/dev/null && { auth=signed; break; }
  done
fi
if [ "$auth" = unproven ] && [ -f "$inst" ] && grep -q "^$mine  *hs-recover.sh$" "$inst" 2>/dev/null; then auth=installed; fi
if [ "$auth" = unproven ] && [ -f "$C/hs-recover.sha256" ] && grep -q "^$mine  *hs-recover.sh$" "$C/hs-recover.sha256"; then auth=kit-list; fi
say "auth=$auth"
# ---- the router ----
board=$(cat "$ROOT/tmp/sysinfo/board_name" 2>/dev/null)
gl=$(cat "$ROOT/etc/glversion" 2>/dev/null)
mem=$(sed -n 's/^MemAvailable: *\([0-9][0-9]*\).*/\1/p' "$ROOT/proc/meminfo" 2>/dev/null)
say "router model=$board gl=$gl mem_kb=${mem:-0}"
[ "$board" = "$(val model)" ] || refuse model "router $board, kit $(val model)"
if [ -d "$ROOT/var/run/homensai-ov/lock" ]; then refuse transition "the module runs a transition now"; fi
age=$(( NOW - $(val t | sed 's/[^0-9]//g; s/^$/0/') ))
stale=0
[ "$age" -gt 604800 ] && stale=1
ipkg="$ROOT/usr/lib/homensai-ov/recovery/KIT.json"
cur=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$ipkg" 2>/dev/null | head -n 1)
[ -n "$cur" ] && [ "$cur" != "$(val pkg)" ] && stale=1
say "kit age_s=$age stale=$stale installed_pkg=${cur:-unknown}"
has() { grep -q "^file [0-9a-f]* [0-9]* $1$" "$M"; }
# ---- the owner's phrase (a12-108 X4): the manifest MAC ----
salt=$(val auth)
signed=no
[ -n "$salt" ] && [ -f "$C/MANIFEST.mac" ] && signed=yes
kit_auth() {  # the MAC of the RAM manifest with k_auth from the phrase; refuses before any change
  [ "$signed" = yes ] || refuse unsigned "the kit is not protected by the recovery phrase (no MANIFEST.mac): create the recovery key on the page first"
  echo "$salt" | grep -qx '[0-9a-f]\{16\}' || refuse unsigned "the salt of the kit manifest is not valid"
  [ -n "$PASSF" ] && [ -f "$PASSF" ] || refuse phrase "--passfile FILE with the recovery phrase is needed for every change"
  command -v openssl >/dev/null 2>&1 || refuse crypto "no openssl on the router"
  # k_auth = PBKDF2-HMAC-SHA256(phrase, salt, 200000, 32) - the first 32 bytes of openssl enc -P (see hs-crypt.sh kauth)
  ka=$(openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -S "$salt" -pass "file:$PASSF" -P 2>/dev/null | sed -n 's/^key *= *//p' | tr 'A-F' 'a-f')
  [ ${#ka} -eq 64 ] || refuse crypto "the key of the phrase was not derived"
  got=$(hmac "$ka" "$M" 2>/dev/null)
  want=$(cut -d' ' -f1 "$C/MANIFEST.mac" 2>/dev/null)
  ka=''
  [ -n "$want" ] && [ "$got" = "$want" ] || refuse kit-auth "the recovery phrase is wrong or the kit manifest was changed (the MAC does not match)"
  say "kit_auth=ok"
}
if [ "$MODE" = check ]; then
  if [ "$signed" = yes ]; then
    if [ -n "$PASSF" ]; then kit_auth; else say "kit_auth=phrase-needed note=the kit is protected by the recovery phrase - a change needs --passfile"; fi
  else
    say "kit_auth=unsigned note=the kit is not protected by the recovery phrase (комплект не защищён фразой) - only --check runs"
  fi
  say "result=ok code=VPN-OWN-439 why=checked package=$(has package.ipk && echo yes || echo no) firmware=$(has firmware.tar && echo yes || echo no) config=$(has cfg.tgz.hse && echo yes || echo no) phrase=$signed"
  exit 0
fi
# ---- the modes (each refuses before it changes anything) ----
case "$auth" in signed|installed) ;; *) refuse auth "this program is not proven (auth=$auth: no release signature, not the installed copy) - run the installed /usr/lib/homensai-ov/recovery/hs-recover.sh";; esac
kit_auth
[ "$stale" = 1 ] && [ "$STALE" = 0 ] && refuse stale "the kit is older than 7 days or of another package version (gen $bestgen) - check it and add --accept-stale"
take() {  # $1 = a kit file -> the RAM copy $W/f.$1 whose sha256 equals the MACed manifest; only that copy is used
  w=$(sed -n "s/^file \([0-9a-f]*\) [0-9]* $1\$/\1/p" "$M" | head -n 1)
  [ -n "$w" ] || refuse missing "$1 is not in the kit"
  cp "$C/$1" "$W/f.$1" 2>/dev/null || refuse copy "$1 was not copied to RAM"
  [ "$(sha "$W/f.$1")" = "$w" ] || refuse kit-bad "$1 does not match the phrase-protected manifest"
}
decrypt() {  # $1 = the kit file, $2 = the plain output (RAM); refuses on a missing key / openssl / a wrong tag
  has key.pem || refuse key "key.pem (the owner's key under the phrase) is not in the kit"
  take key.pem
  take "$1"
  crypt="$ROOT/usr/lib/homensai-ov/recovery/hs-crypt.sh"  # the installed program; else the kit copy checked by the MACed manifest
  if [ ! -f "$crypt" ]; then take hs-crypt.sh; crypt="$W/f.hs-crypt.sh"; fi
  sh "$crypt" dec "$W/f.key.pem" "$W/f.$1" "$2" "$PASSF" >>"$LOG" 2>&1
  case $? in 0) ;; 3) refuse crypto "no openssl on the router";; 4) refuse key "the phrase is wrong or $1 is damaged (the tag does not match)";; *) refuse crypto "decryption failed";; esac
}
case "$MODE" in
  package)
    take package.ipk
    # a12-108 fw (owner 29.11 20:13): after a firmware upgrade the package comes back only onto a firmware ITS OWN compatibility list names
    # (usr/lib/homensai-ov/fw-compat.json of that package, checked by its own service/homensai-ov-fwcompat.sh: the board, the GL version,
    # the pinned hash of GL's vpn-client script); no override (project rule: never bypass the detected hardware / firmware checks)
    tar -xzOf "$W/f.package.ipk" ./data.tar.gz 2>/dev/null | tar -xzf - -C "$W" ./usr/lib/homensai-ov/fw-compat.json \
      ./usr/lib/homensai-ov/service/homensai-ov-fwcompat.sh 2>/dev/null
    fl="$W/usr/lib/homensai-ov/fw-compat.json"; fs="$W/usr/lib/homensai-ov/service/homensai-ov-fwcompat.sh"
    if [ -s "$fl" ] && [ -s "$fs" ]; then
      fc=$(OV_ROOT="$ROOT" sh "$fs" "$fl"); say "fw ${fc#FWCOMPAT }"
      case "$fc" in *"result=ok"*) ;; *) say "result=refused code=VPN-OWN-466 why=firmware detail=the package is not verified for this router firmware (board $board, GL $gl): install a version whose list has it or go back to the previous firmware"; exit 1;; esac
    else
      say "fw result=unknown why=no-list (a package older than a12-108)"
    fi
    touch "$ROOT/overlay/.hsrec-rw" 2>/dev/null && rm -f "$ROOT/overlay/.hsrec-rw" || refuse read-only "the internal memory is read-only: only --mode full can help"
    mv "$W/f.package.ipk" "$W/package.ipk" || refuse copy "package.ipk"
    opkg install "$W/package.ipk" >>"$LOG" 2>&1 || refuse opkg "opkg install failed (see the log)"
    say "result=ok code=VPN-OWN-439 why=package-installed auto=off";;
  config)
    has module.tgz.hse || refuse missing "module.tgz.hse is not in the kit"
    decrypt module.tgz.hse "$W/mod.tgz"
    tar tzf "$W/mod.tgz" >/dev/null 2>&1 || refuse damaged "the module state archive does not open"
    touch "$ROOT/overlay/.hsrec-rw" 2>/dev/null && rm -f "$ROOT/overlay/.hsrec-rw" || refuse read-only "the internal memory is read-only: only --mode full can help"
    [ -x "$ROOT/etc/init.d/homensai-ov" ] && "$ROOT/etc/init.d/homensai-ov" stop >>"$LOG" 2>&1
    mkdir -p "$ROOT/etc/homensai-ov" && tar xzf "$W/mod.tgz" -C "$ROOT/etc/homensai-ov" >>"$LOG" 2>&1 || refuse extract "the module state was not extracted"
    say "result=ok code=VPN-OWN-439 why=module-state-restored auto=off service=stopped";;
  full)
    has firmware.tar || refuse missing "firmware.tar is not in the kit"
    [ "$gl" = "$(val gl)" ] || [ "$FW" = 1 ] || refuse firmware "the kit firmware $(val gl) differs from the router $gl - add --accept-firmware"
    has cfg.tgz.hse || refuse missing "cfg.tgz.hse (the encrypted settings copy) is not in the kit"
    fws=$(sed -n 's/^file \([0-9a-f]*\) \([0-9]*\) firmware.tar$/\2/p' "$M")
    [ "${mem:-0}" -ge $(( ${fws:-0} / 1024 + 32768 )) ] || refuse ram "not enough free RAM for the firmware copy"
    decrypt cfg.tgz.hse "$W/cfg.tgz"
    take firmware.tar
    mv "$W/f.firmware.tar" "$W/fw.tar" || refuse copy "the firmware was not copied to RAM"
    sysupgrade -T "$W/fw.tar" >>"$LOG" 2>&1 || refuse sysupgrade-test "sysupgrade -T refused the firmware"
    echo "{\"step\":2,\"t\":$NOW}" > "$KIT/PENDING-STEP2.json" 2>/dev/null
    say "result=ok code=VPN-OWN-439 why=firmware-starting step2=package"
    sysupgrade -f "$W/cfg.tgz" "$W/fw.tar" >>"$LOG" 2>&1;;
esac
exit 0
