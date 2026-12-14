#!/bin/sh
# HomenS.AI Auto VPN: install with ONE command from your computer (Linux, macOS, or Git Bash on Windows).
#
#   sh router-test-kit/install-all.sh --fingerprint FP --tag TAG --router ROUTER_ADDRESS [options]
#   sh router-test-kit/install-all.sh --router ROUTER_ADDRESS --backup-only   (only the encrypted backup; YOUR password)
#
# FIRST check the kit itself (guide section 0, "Check the kit before you run it"): this script cannot vouch for itself.
# FP is the full fingerprint of the release key that YOU took from a source other than the downloaded archive (the release
# page and the project README opened in your browser, the Gitea mirror, a printed card). It is the root of all trust here.
#
# It does the steps of docs/INSTALL.en.md in order and stops at the first problem with a code (docs/ERROR_CODES.md):
#   1 checks your computer and installs missing free tools from your system's official sources (pc-prerequisites.sh)
#   2 finds the kit key with your fingerprint; downloads the signed kit list (homensai-kit_VERSION.sha256sums) and checks
#     its signature with that key and every kit file against it (a changed file stops: KIT-MODIFIED)
#   3 downloads the release files over HTTPS only (curl) and checks size, sha256 and the usign signature of the package
#     and of the release chain head ON YOUR COMPUTER, before anything is copied to the router
#   4 checks the router's SSH host key (--hostkey from a trusted path, or you compare and type yes)
#   5 backup: streamed from the router straight into GnuPG AES-256 with YOUR password, test-decrypted; the router backup
#     is never stored unencrypted on the computer. The router copy is made by 02-install.sh in /root/homensai-preinstall
#   6 copies the kit to /tmp of the router and runs 00-prerequisites, 01-preflight, 02-install, 03-verify
# It never accepts the terms, never starts Auto, never changes the router's network settings and writes no secrets.
#
# Options:
#   --fingerprint FP          64 hex characters: the release key fingerprint from an independent source (required)
#   --router ADDRESS          router address (IPv4 or host name), for example 192.168.8.1
#   --port N                  SSH port (default 22)
#   --identity FILE           SSH key to log in with (default: ssh asks for the router password; type it yourself)
#   --hostkey 'TYPE KEY'      the router's own host key read by YOU on its console or over a direct cable (dropbearkey)
#   --tag TAG                 the release YOU chose (required); must match the kit
#   --from-dir DIR            take the release files from DIR (USB stick, browser download) instead of downloading
#   --install-router-packages run the opkg FIX of 00-prerequisites (missing firmware packages, e.g. python3) - say yes
#                             only after reading its size and time
#   --no-pc-backup            skip the encrypted computer copy (the router copy is still made); not recommended
#   --backup-only             only step 5 (needs a saved host key, YOUR terminal for the password)
#   --skip-pc-prerequisites   the computer was prepared another way (install-all.ps1 on Windows, tests)
#   --check                   only steps 1-3 (computer, kit, files): nothing is installed and the router is not touched
# Exit 0 = installed and verified (== RESULT: INSTALLED ==); otherwise "STOP: CODE: what to do".
# Tests: router/tests/test_install_all.py. Only releases with a signed kit list are supported (no --allow-unsigned).
set -eu
umask 077
LC_ALL=C
export LC_ALL

REPO_URL=https://github.com/HomenSAI/homensai-gl-mt6000-auto-vpn
ROUTER_PACKAGES='python3 lua lua-cjson libuci-lua libubus-lua libubox-lua luci-lib-nixio curl ip-full ubus rpcd luci-base ca-bundle uhttpd jsonfilter usign busybox nftables nftables-json nftables-nojson wireguard-tools kmod-wireguard luci-proto-wireguard openvpn-openssl luci-app-openvpn'

KIT=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$KIT/.." && pwd)
WORKDIR=$(pwd)
say() { printf '%s\n' "$*"; }
step() { say ""; say "== STEP $1 =="; }
stop() { say "STOP: $1: $2" >&2; exit "${3:-1}"; }
have() { command -v "$1" >/dev/null 2>&1; }
# text from the router or the network is data: only printable characters reach the terminal (no escape sequences)
clean() { tr -cd '[:print:]\t\n'; }

usage() { sed -n '2,41p' "$0"; }

# ---- strict input validation: every value is checked before it is used, and no value is ever run as code ----------
CR=$(printf '\r')
one_line() { case "$1" in *"
"*|*"$CR"*) return 1 ;; esac; return 0; }
valid_address() {
  a=$1
  one_line "$a" || return 1
  case "$a" in ''|-*|*[!A-Za-z0-9.-]*) return 1 ;; esac
  [ ${#a} -le 253 ] || return 1
  if printf '%s' "$a" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
    old_ifs=$IFS; IFS=.; set -- $a; IFS=$old_ifs
    for o in "$@"; do [ ${#o} -le 3 ] && [ "$o" -le 255 ] || return 1; done
  fi
  return 0
}
valid_port() { case "$1" in ''|*[!0-9]*) return 1 ;; esac; [ ${#1} -le 5 ] && [ "$1" -ge 1 ] && [ "$1" -le 65535 ]; }
valid_tag() { one_line "$1" && printf '%s' "$1" | grep -Eq '^v[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(-[A-Za-z0-9.]{1,32})?$'; }
valid_hostkey() { one_line "$1" && printf '%s' "$1" | grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) [A-Za-z0-9+/]{40,800}={0,2}$'; }
valid_fp() { one_line "$1" || return 1; case "$1" in *[!0-9a-f]*) return 1 ;; esac; [ ${#1} -eq 64 ]; }
valid_path() { one_line "$1" || return 1; case "$1" in ''|-*) return 1 ;; esac; return 0; }

ROUTER=''; PORT=22; IDENTITY=''; HOSTKEY=''; TAG=''; FROM_DIR=''; ROUTER_PKGS=0; PC_BACKUP=1; FP=''
MODE=install; SKIP_PC=0
while [ $# -gt 0 ]; do
  case "$1" in
    --fingerprint) [ $# -ge 2 ] || stop INSTALL-USAGE "--fingerprint needs a value" 2; FP=$(printf '%s' "$2" | tr 'A-F' 'a-f'); shift 2 ;;
    --router) [ $# -ge 2 ] || stop INSTALL-USAGE "--router needs a value" 2; ROUTER=$2; shift 2 ;;
    --port) [ $# -ge 2 ] || stop INSTALL-USAGE "--port needs a value" 2; PORT=$2; shift 2 ;;
    --identity) [ $# -ge 2 ] || stop INSTALL-USAGE "--identity needs a file" 2; IDENTITY=$2; shift 2 ;;
    --hostkey) [ $# -ge 2 ] || stop INSTALL-USAGE "--hostkey needs 'TYPE KEY'" 2; HOSTKEY=$2; shift 2 ;;
    --tag) [ $# -ge 2 ] || stop INSTALL-USAGE "--tag needs a value" 2; TAG=$2; shift 2 ;;
    --from-dir) [ $# -ge 2 ] || stop INSTALL-USAGE "--from-dir needs a folder" 2; FROM_DIR=$2; shift 2 ;;
    --install-router-packages) ROUTER_PKGS=1; shift ;;
    --no-pc-backup) PC_BACKUP=0; shift ;;
    --backup-only) MODE=backup; shift ;;
    --check) MODE=check; shift ;;
    --skip-pc-prerequisites) SKIP_PC=1; shift ;;
    --allow-unsigned) stop INSTALL-USAGE "install-all.sh installs only releases with a signed kit list; for an older release follow the numbered sections of the guide" 2 ;;
    -h|--help) usage; exit 0 ;;
    *) stop INSTALL-USAGE "unknown option '$(printf '%s' "$1" | clean)' (sh install-all.sh --help)" 2 ;;
  esac
done
valid_port "$PORT" || stop INSTALL-USAGE "--port must be a number 1-65535" 2
[ -z "$TAG" ] || valid_tag "$TAG" || stop INSTALL-USAGE "--tag must look like v2.1.0-alpha12" 2
[ -z "$HOSTKEY" ] || valid_hostkey "$HOSTKEY" || stop INSTALL-USAGE "--hostkey must be 'ssh-ed25519 AAAA...' (type and key only)" 2
[ -z "$IDENTITY" ] || { valid_path "$IDENTITY" && [ -f "$IDENTITY" ]; } || stop INSTALL-USAGE "--identity file not found" 2
[ -z "$FROM_DIR" ] || { valid_path "$FROM_DIR" && [ -d "$FROM_DIR" ]; } || stop INSTALL-USAGE "--from-dir folder not found" 2
if [ "$MODE" != backup ]; then
  # REVIEW-2 N-11: the release is chosen by the person; an older but genuinely signed archive must not install itself
  [ -n "$TAG" ] || stop INSTALL-USAGE "--tag is required: the release you chose on the release page, for example v2.1.0-alpha12" 2
  [ -n "$FP" ] || stop FINGERPRINT-NEEDED "give --fingerprint with the release key fingerprint you took from a source other than this archive (guide section 0)" 2
  valid_fp "$FP" || stop INSTALL-USAGE "--fingerprint must be 64 hex characters" 2
fi
if [ "$MODE" != check ]; then
  [ -n "$ROUTER" ] || stop INSTALL-USAGE "--router ROUTER_ADDRESS is required (guide section 3 shows how to find it)" 2
  valid_address "$ROUTER" || stop INSTALL-USAGE "--router must be an IPv4 address or a host name" 2
fi

WORK=$(mktemp -d 2>/dev/null || mktemp -d -t homensai)
chmod 700 "$WORK"
PARTIAL=''
cleanup() {
  [ -z "$PARTIAL" ] || rm -f "$PARTIAL"
  [ -n "${CFG:-}" ] && [ -f "$CFG" ] && ssh -F "$CFG" -O exit homensai-router >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM

case "$(uname -s 2>/dev/null)" in MINGW*|MSYS*|CYGWIN*) WINDOWS=1 ;; *) WINDOWS=0 ;; esac

sha256_of() { if have sha256sum; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
sha256_text() { if have sha256sum; then printf '%s' "$1" | sha256sum | cut -d' ' -f1; else printf '%s' "$1" | shasum -a 256 | cut -d' ' -f1; fi; }
size_of() { wc -c < "$1" | tr -d ' '; }
BACKUP_DIR="$WORKDIR/homensai-backup"

# ---- router access (steps 4 and 5) ---------------------------------------------------------------------------------
KNOWN="$HOME/.ssh/known_hosts"
if [ "$PORT" = 22 ]; then HOSTPAT=$ROUTER; else HOSTPAT="[$ROUTER]:$PORT"; fi
known_keys() { ssh-keygen -F "$HOSTPAT" -f "$KNOWN" 2>/dev/null | grep -v '^#' | awk 'NF>=3{print $2" "$3}'; }
router_access() {
  for t in ssh ssh-keyscan ssh-keygen; do have "$t" || stop PC-PREREQUISITES-NOT-READY "$t is missing" 1; done
  mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
  [ -f "$KNOWN" ] || : > "$KNOWN"
  CFG="$WORK/ssh_config"
  {
    echo "Host homensai-router"
    echo "  HostName $ROUTER"
    echo "  Port $PORT"
    echo "  User root"
    echo "  UserKnownHostsFile \"$KNOWN\""
    echo "  StrictHostKeyChecking yes"
    echo "  ConnectTimeout 30"
    echo "  ServerAliveInterval 15"
    echo "  ServerAliveCountMax 8"
    echo "  LogLevel ERROR"
    [ -z "$IDENTITY" ] || { echo "  IdentityFile \"$IDENTITY\""; echo "  IdentitiesOnly yes"; }
    # REVIEW-2 N-4: with --hostkey, ssh accepts only that key type, so an older saved key of another type cannot be used
    case "${HOSTKEY%% *}" in
      '') ;;
      ssh-rsa) echo "  HostKeyAlgorithms rsa-sha2-512,rsa-sha2-256,ssh-rsa" ;;
      *) echo "  HostKeyAlgorithms ${HOSTKEY%% *}" ;;
    esac
    if [ "$WINDOWS" = 0 ]; then
      echo "  ControlMaster auto"
      echo "  ControlPath \"$WORK/cm-%C\""
      echo "  ControlPersist 1800"
    fi
  } > "$CFG"
  SAVED=$(known_keys)
  OFFERED=''
  if [ -n "$HOSTKEY" ]; then
    case "${HOSTKEY%% *}" in ssh-ed25519) KT=ed25519 ;; ssh-rsa) KT=rsa ;; *) KT=ecdsa ;; esac
    OFFERED=$(ssh-keyscan -p "$PORT" -t "$KT" "$ROUTER" 2>/dev/null | grep -v '^#' | awk 'NF>=3{print $2" "$3; exit}')
    [ -n "$OFFERED" ] || stop ROUTER-UNREACHABLE "no SSH answer with a $KT host key from $ROUTER port $PORT (address? SSH on? guide section 3)" 1
    valid_hostkey "$OFFERED" || stop HOSTKEY-UNVERIFIED "the router offered an unreadable host key" 1
  elif [ -z "$SAVED" ]; then
    OFFERED=$(ssh-keyscan -p "$PORT" -t ed25519 "$ROUTER" 2>/dev/null | grep -v '^#' | awk 'NF>=3{print $2" "$3; exit}')
    [ -n "$OFFERED" ] || OFFERED=$(ssh-keyscan -p "$PORT" -t rsa "$ROUTER" 2>/dev/null | grep -v '^#' | awk 'NF>=3{print $2" "$3; exit}')
    [ -n "$OFFERED" ] || stop ROUTER-UNREACHABLE "no SSH answer from $ROUTER port $PORT (address? SSH on? guide section 3)" 1
    valid_hostkey "$OFFERED" || stop HOSTKEY-UNVERIFIED "the router offered an unreadable host key" 1
  fi
  if [ -n "$HOSTKEY" ]; then
    # the key the person read through a trusted path must equal what the network offers AND every key saved for this
    # address, of any type (REVIEW-2 N-4: an older blindly accepted key of another type would otherwise stay usable)
    [ "$HOSTKEY" = "$OFFERED" ] || stop HOSTKEY-MISMATCH "the key the router offers differs from --hostkey: someone may be in between, or it is another router; do not continue" 1
    printf '%s\n' "$SAVED" | while read -r t k; do
      [ -z "$t" ] || [ "$t $k" = "$HOSTKEY" ] || exit 1
    done || stop HOSTKEY-MISMATCH "the key saved for $HOSTPAT in $KNOWN differs from --hostkey: find out why before you change anything" 1
    if ! printf '%s\n' "$SAVED" | grep -qxF "$HOSTKEY"; then
      printf '%s %s\n' "$HOSTPAT" "$HOSTKEY" >> "$KNOWN"
      say "host key saved in $KNOWN"
    fi
    say "PASS  the router's host key equals --hostkey"
  elif [ -n "$SAVED" ]; then
    say "the router's host key is already saved in $KNOWN; SSH refuses by itself if it ever changes"
  else
    say "The router at $ROUTER offers this host key (shown to compare, NOT to be copied as proof):"
    say "   $OFFERED"
    printf '%s %s\n' "$ROUTER" "$OFFERED" > "$WORK/offered.pub"
    say "   fingerprint: $(ssh-keygen -lf "$WORK/offered.pub" 2>/dev/null | awk '{print $2}')"
    say "Read the router's OWN key through a trusted path: its serial console, or a network cable with nothing in between"
    say "(the trust is the cable itself; LuCI over http goes through the same network and is NOT a trusted path):"
    say "   dropbearkey -y -f /etc/dropbear/dropbear_ed25519_host_key | grep ^ssh-ed25519 | awk '{print \$1,\$2}'"
    if [ -t 0 ]; then
      printf 'Type yes only if both keys are identical: '
      read -r answer < /dev/tty || answer=''
      [ "$answer" = yes ] || stop HOSTKEY-UNVERIFIED "not confirmed; nothing was changed" 1
      printf '%s %s\n' "$HOSTPAT" "$OFFERED" >> "$KNOWN"
      say "host key saved in $KNOWN"
    else
      stop HOSTKEY-UNVERIFIED "compare the two keys, then run again with --hostkey 'THE KEY YOU READ ON THE ROUTER ITSELF' (never the key printed above as proof)" 1
    fi
  fi
  say "connecting (if asked, type the router password yourself into the hidden prompt)"
  if ! ssh -n -F "$CFG" homensai-router true; then
    if [ -t 0 ] || [ -n "$IDENTITY" ]; then stop SSH-LOGIN-FAILED "could not log in as root (password? key? REMOTE HOST IDENTIFICATION HAS CHANGED means stop and find out why)" 1; fi
    stop SSH-PASSWORD-NEEDED "the router password must be typed by you: run this command in your own terminal window (or use --identity)" 1
  fi
  ROUTER_ID=$(sha256_text "$(known_keys | sort | head -n 1)" | cut -c1-12)
}
rssh() { ssh -n -F "$CFG" homensai-router "$1"; }
show() { clean < "$1"; }

# ---- step 5: encrypted computer copy, never stored unencrypted ------------------------------------------------------
backup_command() {
  if [ "$WINDOWS" = 1 ]; then
    say "   powershell -NoProfile -ExecutionPolicy Bypass -File .\\router-test-kit\\install-all.ps1 -Router $ROUTER -Port $PORT -BackupOnly"
  else
    say "   sh router-test-kit/install-all.sh --router $ROUTER --port $PORT${IDENTITY:+ --identity '$IDENTITY'} --backup-only"
  fi
}
pc_backup() {
  mkdir -p "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR" 2>/dev/null || true
  RECENT=$(find "$BACKUP_DIR" -maxdepth 1 -type f -name "router-backup-$ROUTER_ID-*.tar.gz.gpg" -mtime -1 2>/dev/null | head -n 1)
  if [ -n "$RECENT" ]; then
    say "PC-BACKUP-FOUND: $RECENT (encrypted, of this router, less than a day old) - not made again"
    return 0
  fi
  if [ ! -t 0 ]; then
    say "PERSON-STEP-NEEDED: the backup password must be chosen and typed by you. Nothing was saved. Run in your own terminal window:"
    backup_command
    stop PERSON-STEP-NEEDED "then run this install command again: it finds the encrypted copy" 1
  fi
  have gpg || stop ARCHIVER-MISSING "GnuPG (gpg) is needed for the encrypted copy: run sh router-test-kit/pc-prerequisites.sh (Windows: Git for Windows has gpg)" 1
  OUT="$BACKUP_DIR/router-backup-$ROUTER_ID-$(date +%Y%m%d-%H%M%S).tar.gz.gpg"
  PARTIAL=$OUT
  say "BACKUP-ENCRYPT: the router backup (Wi-Fi passwords, VPN keys, admin password hash, SSH host keys) goes straight into"
  say "               GnuPG AES-256. Choose a password and type it; then type it once more for the test. Remember it:"
  say "               without it this copy cannot be restored. Nobody else may see or type it."
  # REVIEW-2 N-5: the router prints a marker first, and gpg starts only after it arrived - so a router password prompt (Git
  # Bash on Windows has no ControlMaster) is finished before gpg asks for the backup password; the two never mix.
  # REVIEW-2 N-6: the exit status of ssh is kept in a file (a pipeline reports only gpg's status).
  { rssh 'echo HOMENSAI-BACKUP-STREAM; sysupgrade -b - 2>/dev/null'; echo $? > "$WORK/ssh.rc"; } |
    { IFS= read -r marker && [ "$marker" = HOMENSAI-BACKUP-STREAM ] &&
      gpg --pinentry-mode loopback --no-symkey-cache --symmetric --cipher-algo AES256 --output "$OUT"; } ||
    stop BACKUP-ENCRYPT-FAILED "the backup could not be read from the router or encrypted; nothing was saved" 1
  [ "$(cat "$WORK/ssh.rc" 2>/dev/null)" = 0 ] || stop BACKUP-ENCRYPT-FAILED "the router stream broke off (sysupgrade -b or ssh failed); the partial copy was deleted" 1
  say "test: decrypt it again (your password) and look inside"
  gpg --pinentry-mode loopback --no-symkey-cache --decrypt "$OUT" 2>/dev/null | tar -tzf - > "$WORK/backup.list" 2>/dev/null ||
    stop BACKUP-ENCRYPT-FAILED "the encrypted copy did not open with the password typed for the test, or the archive is incomplete; it was deleted, run again" 1
  grep -q 'etc/config/network' "$WORK/backup.list" ||
    stop BACKUP-ENCRYPT-FAILED "the encrypted copy lacks etc/config/network; it was deleted, run again" 1
  PARTIAL=''
  say "PC-BACKUP-ENCRYPTED: $OUT ($(size_of "$OUT") bytes; the backup was never written unencrypted)"
}

if [ "$MODE" = backup ]; then
  say "== HomenS.AI Auto VPN: encrypted backup of the router settings =="
  [ -t 0 ] || stop PERSON-STEP-NEEDED "the password must be typed by you: run this command in your own terminal window" 1
  router_access
  pc_backup
  exit 0
fi

say "== HomenS.AI Auto VPN: one-command install (kit $KIT) =="
say "   It never accepts the terms and never starts Auto. Every step says what it does; nothing is hidden."

# ---- 1. computer ---------------------------------------------------------------------------------------------------
# REVIEW-2 N-7: when curl and a signature checker are already there, the kit and the release files are checked BEFORE
# pc-prerequisites (which may use sudo) runs. This repeats the kit check of guide section 0; it does not replace it,
# because the checker itself comes from the same archive.
computer_step() {
  step "1/6: your computer (tools from your system's official sources)"
  if [ "$SKIP_PC" = 1 ]; then
    say "computer preparation skipped (--skip-pc-prerequisites)"
  elif [ "$WINDOWS" = 1 ]; then
    say "Windows: the computer preparation is pc-prerequisites.ps1 (install-all.ps1 runs it before this script)"
    for t in ssh scp ssh-keyscan ssh-keygen curl tar gpg; do have "$t" || stop PC-PREREQUISITES-NOT-READY "$t is missing: run powershell -NoProfile -ExecutionPolicy Bypass -File .\\router-test-kit\\install-all.ps1" 1; done
  else
    if [ "$MODE" = check ]; then sh "$KIT/pc-prerequisites.sh" --check || stop PC-PREREQUISITES-NOT-READY "run sh router-test-kit/pc-prerequisites.sh, then this command again" 1
    else sh "$KIT/pc-prerequisites.sh" || stop PC-PREREQUISITES-NOT-READY "the FIX lines above say what is missing; then run this command again" 1; fi
    hash -r 2>/dev/null || true
  fi
}
LATE_PC=0
if { have curl || [ -n "$FROM_DIR" ]; } && [ -n "$(sh "$KIT/pc-verify-usign.sh" --tool)" ]; then
  LATE_PC=1
  say "curl and a signature checker are here: the kit and the release files are checked first, the computer preparation follows"
else
  computer_step
fi
have curl || [ -n "$FROM_DIR" ] || stop PC-PREREQUISITES-NOT-READY "curl is needed for HTTPS-only downloads (run pc-prerequisites)" 1
VERIFY_TOOL=$(sh "$KIT/pc-verify-usign.sh" --tool)
[ -n "$VERIFY_TOOL" ] || stop SIGNATURE-TOOL-MISSING "no working signature checker on this computer: run pc-prerequisites (installs openssl or signify)" 1
say "signature checker on this computer: $VERIFY_TOOL"

# ---- 2. kit: your fingerprint, the signed kit list, every kit file -------------------------------------------------
step "2/6: the kit (your fingerprint, the signed kit list, every kit file)"
INSTALLER="$KIT/02-install.sh"
{ [ -f "$INSTALLER" ] && [ -f "$KIT/pc-verify-usign.sh" ]; } || stop KIT-INCOMPLETE "02-install.sh or pc-verify-usign.sh is missing next to install-all.sh: unpack the whole release archive again" 1
# exactly one assignment of every pinned value (the router's shell would use the last one)
for v in EXPECTED_VERSION EXPECTED_SHA EXPECTED_SIZE TRUSTED_KEYS; do
  [ "$(grep -c "^$v=" "$INSTALLER")" = 1 ] || stop KIT-INCOMPLETE "02-install.sh must set $v exactly once" 1
done
kit_value() { sed -n "s/^$1=//p" "$INSTALLER" | tr -d "'\r"; }
EXPECTED_VERSION=$(kit_value EXPECTED_VERSION)
EXPECTED_SHA=$(kit_value EXPECTED_SHA)
EXPECTED_SIZE=$(kit_value EXPECTED_SIZE)
TRUSTED=$(kit_value TRUSTED_KEYS)
printf '%s' "$EXPECTED_VERSION" | grep -Eq '^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(-[A-Za-z0-9.]{1,32})?-[0-9]{1,3}$' || stop KIT-INCOMPLETE "02-install.sh has no valid EXPECTED_VERSION" 1
printf '%s' "$EXPECTED_SHA" | grep -Eq '^[0-9a-f]{64}$' || stop KIT-INCOMPLETE "02-install.sh has no valid EXPECTED_SHA" 1
case "$EXPECTED_SIZE" in ''|*[!0-9]*) stop KIT-INCOMPLETE "02-install.sh has no valid EXPECTED_SIZE" 1 ;; esac
[ "$EXPECTED_SHA" != 0000000000000000000000000000000000000000000000000000000000000000 ] ||
  stop KIT-UNAVAILABLE "this kit belongs to an unreleased build ($EXPECTED_VERSION): download the source archive of a published release" 1
KIT_TAG="v${EXPECTED_VERSION%-*}"
[ -z "$TAG" ] || [ "$TAG" = "$KIT_TAG" ] || stop KIT-TAG-MISMATCH "the kit installs $KIT_TAG, not $TAG: use the source archive of $TAG (never mix versions)" 1
TAG=$KIT_TAG
IPK="homensai-auto-vpn_${EXPECTED_VERSION}_all.ipk"
SUMS="homensai-kit_${EXPECTED_VERSION}.sha256sums"
ROOT_KEY=''
mkdir -p "$WORK/keys"
for item in $TRUSTED; do
  id=${item%%:*}; key=${item#*:}
  printf '%s' "$id" | grep -Eq '^[0-9a-f]{16}$' || stop KIT-KEYS-MISMATCH "bad key id in TRUSTED_KEYS" 1
  printf '%s' "$key" | grep -Eq '^[A-Za-z0-9+/]{56}$' || stop KIT-KEYS-MISMATCH "bad key text for $id in TRUSTED_KEYS" 1
  if [ "$(sha256_text "$key")" = "$FP" ]; then
    ROOT_KEY=$id
    printf 'untrusted comment: HomenS.AI release key %s\n%s\n' "$id" "$key" > "$WORK/keys/$id"
  fi
done
[ -n "$ROOT_KEY" ] || stop KIT-KEYS-MISMATCH "no key of this kit has the fingerprint you gave: wrong kit or wrong fingerprint; check both, never take the fingerprint from this archive" 1
say "release key $ROOT_KEY has your fingerprint $FP"

DL="$WORKDIR/release-$TAG"
mkdir -p "$DL"
# fetch NAME: 0 = saved, 4 = the release has no such file (HTTP 404), 1 = any other failure (network, 5xx, rate limit)
fetch() {
  name=$1
  rm -f "$DL/$name.part" "$DL/$name"
  if [ -n "$FROM_DIR" ]; then
    [ -f "$FROM_DIR/$name" ] || return 4
    cp "$FROM_DIR/$name" "$DL/$name.part"
  else
    code=$(curl -sSL --proto '=https' --proto-redir '=https' --tlsv1.2 --retry 3 --max-time 600 -w '%{http_code}' \
           -o "$DL/$name.part" "$REPO_URL/releases/download/$TAG/$name" 2>/dev/null) || true
    case "$code" in
      200) ;;
      404) rm -f "$DL/$name.part"; return 4 ;;
      *) rm -f "$DL/$name.part"; return 1 ;;
    esac
  fi
  mv "$DL/$name.part" "$DL/$name"
}
need() {  # name: a signed release must have it
  rc=0; fetch "$1" || rc=$?
  case "$rc" in
    0) ;;
    4) stop SIGNATURE-MISSING "the release $TAG has no $1: install-all.sh installs only releases with a signed kit list (older releases: the numbered sections of the guide)" 1 ;;
    *) stop DOWNLOAD-FAILED "$1 could not be downloaded from $REPO_URL/releases/tag/$TAG (internet? try again later)" 1 ;;
  esac
}
key_id_of_sig() {  # usign signature file -> key id (hex)
  sed -n 2p "$1" | tr -d '\r' | { base64 -d 2>/dev/null || base64 -D; } | dd bs=1 skip=2 count=8 2>/dev/null | od -An -tx1 | tr -d ' \n'
}
verify_by_root() {  # file, signature, code
  sid=$(key_id_of_sig "$2" | clean)
  [ "$sid" = "$ROOT_KEY" ] || stop SIGNATURE-KEY-UNTRUSTED "$(basename "$1") is signed by key '$sid', not by the key with your fingerprint ($ROOT_KEY)" 1
  sh "$KIT/pc-verify-usign.sh" "$1" "$2" "$WORK/keys/$ROOT_KEY" || stop "$3" "the signature of $(basename "$1") is wrong: delete the downloads and never use them" 1
}
need "$SUMS"; need "$SUMS.sig"
verify_by_root "$DL/$SUMS" "$DL/$SUMS.sig" SIGNATURE-INVALID
CHECKED=0
while IFS= read -r line; do
  case "$line" in *"$CR"*) stop KIT-MODIFIED "the kit list has a bad line" 1 ;; esac
  sum=${line%%  *}; path=${line#*  }
  printf '%s\n' "$sum" | grep -Eq '^[0-9a-f]{64}$' || stop KIT-MODIFIED "the kit list has a bad line" 1
  printf '%s\n' "$path" | grep -Eq '^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$' || stop KIT-MODIFIED "the kit list has a bad path" 1
  case "/$path/" in */../*|*/./*) stop KIT-MODIFIED "the kit list has a bad path" 1 ;; esac
  [ -f "$SRC/$path" ] || stop KIT-MODIFIED "$path of the signed kit list is missing in the unpacked archive" 1
  [ "$(sha256_of "$SRC/$path")" = "$sum" ] || stop KIT-MODIFIED "$path differs from the signed kit list: this archive was changed; do not use it" 1
  CHECKED=$((CHECKED+1))
done < "$DL/$SUMS"
[ -z "$(tail -c 1 "$DL/$SUMS")" ] || stop KIT-MODIFIED "the kit list does not end with a line break" 1
# REVIEW-2 N-8: no file in router-test-kit/ may be missing from the signed list (a planted extra script is noticed)
for f in "$KIT"/*; do
  [ -f "$f" ] || continue
  grep -q "  router-test-kit/${f##*/}\$" "$DL/$SUMS" || stop KIT-MODIFIED "router-test-kit/${f##*/} is not in the signed kit list: this archive was changed; do not use it" 1
done
for f in router-test-kit/install-all.sh router-test-kit/02-install.sh router-test-kit/pc-verify-usign.sh router-test-kit/00-prerequisites.sh; do
  grep -q "  $f\$" "$DL/$SUMS" || stop KIT-MODIFIED "the signed kit list does not cover $f" 1
done
say "PASS  the kit list is signed by your key and all $CHECKED kit files match it"
say "release $TAG, package $IPK, $EXPECTED_SIZE bytes, sha256 $EXPECTED_SHA"

# ---- 3. release files ----------------------------------------------------------------------------------------------
step "3/6: download and check the release files on this computer"
need "$IPK"; need "$IPK.sha256"; need "$IPK.sig"; need CHAIN.jsonl
SIZE=$(size_of "$DL/$IPK"); SHA=$(sha256_of "$DL/$IPK")
[ "$SIZE" = "$EXPECTED_SIZE" ] || { rm -f "$DL/$IPK"; stop PACKAGE-SIZE-MISMATCH "downloaded $SIZE bytes, the kit expects $EXPECTED_SIZE: deleted, download again" 1; }
[ "$SHA" = "$EXPECTED_SHA" ] || { rm -f "$DL/$IPK"; stop PACKAGE-HASH-MISMATCH "sha256 $SHA differs from the kit's $EXPECTED_SHA: deleted, never install it" 1; }
PUBLISHED_SHA=$(tr -d '\r' < "$DL/$IPK.sha256" | awk 'NR==1{print tolower($1)}' | clean)
[ "$PUBLISHED_SHA" = "$SHA" ] || stop PACKAGE-HASH-MISMATCH "the .sha256 file says $PUBLISHED_SHA, the package is $SHA" 1
say "PASS  size $SIZE and sha256 $SHA = kit = .sha256 file"
verify_by_root "$DL/$IPK" "$DL/$IPK.sig" SIGNATURE-INVALID
# the newest chain entry must name exactly this package, signed by the same key (the router checks the whole chain)
head_line=$(tail -n 1 "$DL/CHAIN.jsonl" | tr -d '\r')
entry=$(printf '%s' "$head_line" | sed -n 's/^{"entry":\({[^{}]*}\),"sig":"[A-Za-z0-9+/=]*"}$/\1/p')
esig=$(printf '%s' "$head_line" | sed -n 's/^{"entry":{[^{}]*},"sig":"\([A-Za-z0-9+/=]*\)"}$/\1/p')
{ [ -n "$entry" ] && [ -n "$esig" ]; } || stop CHAIN-FORMAT "the last line of CHAIN.jsonl is not a chain entry" 1
printf '%s' "$entry" > "$WORK/entry"
printf 'untrusted comment: chain head\n%s\n' "$esig" > "$WORK/entry.sig"
verify_by_root "$WORK/entry" "$WORK/entry.sig" CHAIN-SIGNATURE-INVALID
case "$entry" in *"\"artifact\":\"$IPK\""*"\"sha256\":\"$SHA\",\"size\":$SIZE,"*) ;;
  *) stop CHAIN-HEAD-MISMATCH "the newest chain entry is not this package" 1 ;; esac
say "PASS  package and chain head signed by key $ROOT_KEY; the chain head names $IPK with this sha256 and size"

[ "$LATE_PC" = 0 ] || computer_step

if [ "$MODE" = check ]; then
  say ""
  say "== RESULT: CHECKED (computer, kit and release files are fine; nothing was installed) =="
  exit 0
fi

# ---- 4. router access ----------------------------------------------------------------------------------------------
step "4/6: router access and its SSH host key"
router_access
BOARD=$(rssh 'ubus call system board 2>/dev/null | jsonfilter -e @.board_name 2>/dev/null; cat /etc/glversion 2>/dev/null' 2>/dev/null | tr '\n' ' ' | clean)
say "router: $BOARD"
INSTALLED=$(rssh 'opkg status homensai-auto-vpn 2>/dev/null | sed -n "s/^Version: //p"' | clean || true)
say "installed version: ${INSTALLED:-not installed}"

# ---- 5. backup -----------------------------------------------------------------------------------------------------
step "5/6: encrypted backup on this computer (the router copy follows in step 6)"
if [ "$PC_BACKUP" = 0 ]; then
  say "WARN  --no-pc-backup: no computer copy; only the router copy of step 6 will exist"
else
  pc_backup
fi

# ---- 6. install on the router --------------------------------------------------------------------------------------
step "6/6: copy the kit to the router and install"
copy() {
  scp -F "$CFG" "$@" homensai-router:/tmp/ >/dev/null 2>&1 || scp -O -F "$CFG" "$@" homensai-router:/tmp/ >/dev/null
}
copy "$DL/$IPK" "$DL/$IPK.sig" "$DL/CHAIN.jsonl" || stop COPY-FAILED "scp to /tmp of the router failed (free /tmp? guide section 3 step 11)" 1
copy "$KIT/00-prerequisites.sh" "$KIT/01-preflight.sh" "$KIT/02-install.sh" "$KIT/03-verify.sh" "$KIT/04-uninstall.sh" ||
  stop COPY-FAILED "scp of the kit scripts failed" 1
RSHA=$(rssh "sha256sum /tmp/$IPK 2>/dev/null" | cut -d' ' -f1 | clean)
[ "$RSHA" = "$SHA" ] || stop PACKAGE-HASH-MISMATCH "the copy on the router has sha256 $RSHA" 1
say "PASS  the copy in /tmp of the router has the same sha256"

say "-- 00-prerequisites.sh (read-only; can take several minutes, do not interrupt)"
PRE="$WORK/prerequisites.txt"
rssh 'sh /tmp/00-prerequisites.sh' > "$PRE" 2>&1 || true
show "$PRE"
if grep -q '^== RESULT: NOT SUPPORTED' "$PRE"; then
  stop PREREQUISITES-NOT-READY "NOT-SUPPORTED router: nothing was changed and no package can change that" 1
fi
# Plain OpenWrt: the owner's warning before any change. An AI agent repeats it to the person and waits for a plain yes.
if grep -qx 'INFO  PLATFORM=plain-openwrt' "$PRE"; then
  say "WARN  PLAIN-OPENWRT-MONITOR-ONLY: this configuration (plain OpenWrt, no GL.iNet firmware) was tested only in emulation (virtual machines with OpenWrt 21.02 to 24.10) and has NOT been tested on a real empty router. Installing it is at your own risk."
  say "WARN  PLAIN-OPENWRT-MONITOR-ONLY: эта конфигурация (обычный OpenWrt без прошивки GL.iNet) проверена только в эмуляции (виртуальные машины с OpenWrt 21.02-24.10) и НЕ проверена на настоящем пустом роутере. Установка на ваш риск."
fi
if ! grep -qx '== RESULT: READY ==' "$PRE"; then
  sed -n -E 's/^FIX   opkg update && opkg (install|upgrade) ([a-z0-9 ._+-]*)$/\1 \2/p' "$PRE" > "$WORK/fixes"
  [ -s "$WORK/fixes" ] || stop PREREQUISITES-NOT-READY "fix the FAIL lines above (guide sections 14 and 15), then run this command again" 1
  # only package names of the program's own requirement list, from the firmware's own feeds (no pipe: stop must exit)
  while read -r verb names; do
    for n in $names; do
      case " $ROUTER_PACKAGES " in *" $n "*) ;; *) stop PREREQUISITES-NOT-READY "unexpected package '$n' in a FIX line; install it by hand after checking" 1 ;; esac
    done
  done < "$WORK/fixes"
  if [ "$ROUTER_PKGS" != 1 ]; then
    say "ROUTER-PACKAGES-NEEDED: the router misses firmware packages:"
    sed 's/^/   opkg /' "$WORK/fixes"
    # item 159 F-02: the cost of the whole list, not only python3 (measured on a clean OpenWrt 24.10.8 x86-64)
    say "   From the firmware's own feeds: $(cut -d' ' -f2- "$WORK/fixes" | wc -w | tr -d ' ') names plus their dependencies. python3 alone is about 34 packages,"
    say "   21 MB of flash and download, about 4 minutes; with the VPN packages (clean OpenWrt 24.10) about 72 packages, 12 MB to download,"
    say "   31 MB of flash. df -h /overlay on the router shows the free flash."
    stop ROUTER-PACKAGES-NEEDED "if you agree, run the same install command again with --install-router-packages" 1
  fi
  # opkg must check the signature of the feed index (then every package hash in it is protected, even over http)
  rssh "grep -Eq '^[[:space:]]*option[[:space:]]+check_signature' /etc/opkg.conf" ||
    stop ROUTER-FEEDS-UNSIGNED "this router's opkg does not check feed signatures (no 'option check_signature' in /etc/opkg.conf): install the packages by hand as in guide section 4" 1
  if rssh "grep -Eqs '^src/gz[[:space:]]+[^[:space:]]+[[:space:]]+http://' /etc/opkg/distfeeds.conf /etc/opkg/customfeeds.conf"; then
    say "WARN  some feeds use http: the signed index protects the packages, but others can see which packages are downloaded"
  fi
  while read -r verb names; do
    say "RUN   opkg update && opkg $verb $names   (firmware feeds; several minutes)"
    rssh "opkg update >/dev/null && opkg $verb $names" < /dev/null > "$WORK/opkg.txt" 2>&1 || { show "$WORK/opkg.txt"; stop ROUTER-PACKAGES-FAILED "opkg $verb failed (internet on the router? free flash?)" 1; }
    tail -n 5 "$WORK/opkg.txt" | clean
  done < "$WORK/fixes"
  rssh 'sh /tmp/00-prerequisites.sh' > "$PRE" 2>&1 || true
  tail -n 3 "$PRE" | clean
  grep -qx '== RESULT: READY ==' "$PRE" || stop PREREQUISITES-NOT-READY "still not READY after the packages: read the FAIL lines" 1
fi
say "-- 01-preflight.sh (read-only; several minutes)"
rssh 'sh /tmp/01-preflight.sh' > "$WORK/preflight.txt" 2>&1 || true
show "$WORK/preflight.txt"
grep -q '^== RESULT: READY to continue' "$WORK/preflight.txt" || stop PREFLIGHT-NOT-READY "fix the FAIL lines above (guide section 14), then run this command again" 1

say "-- 02-install.sh (checks size, sha256, signature, chain; saves the router copy; opkg install without force)"
rc=0; rssh "sh /tmp/02-install.sh /tmp/$IPK" > "$WORK/install.txt" 2>&1 || rc=$?
show "$WORK/install.txt"
[ "$rc" = 0 ] || stop INSTALL-FAILED "02-install.sh stopped: its STOP line above names the code (guide section 14)" 1

say "-- 03-verify.sh wait (up to about 5 minutes)"
tries=0
while :; do
  tries=$((tries+1))
  rssh 'sh /tmp/03-verify.sh wait' > "$WORK/verify.txt" 2>&1 || true
  show "$WORK/verify.txt"
  grep -qx '== RESULT: PASS ==' "$WORK/verify.txt" && break
  [ "$tries" -lt 3 ] || stop VERIFY-FAILED "verification still fails after 3 tries: guide section 7 step 13 and section 15" 1
  if grep -Eq 'not found|timed out' "$WORK/verify.txt"; then
    say "rpcd has not answered yet (normal on a slow router): waiting 2 minutes, then checking again (try $((tries+1)) of 3)"
    sleep 120
  else
    stop VERIFY-FAILED "read the FAIL lines above (guide section 15)" 1
  fi
done
# C14 (136 review): opkg can keep the previous package with exit 0 - INSTALLED only when the router runs exactly this kit's version
NOW_VERSION=$(rssh 'opkg status homensai-auto-vpn 2>/dev/null | sed -n "s/^Version: //p"' | clean || true)
[ "$NOW_VERSION" = "$EXPECTED_VERSION" ] ||
  stop INSTALL-FAILED "INSTALLED-VERSION-MISMATCH: the router runs package '${NOW_VERSION:-none}', not $EXPECTED_VERSION: the update did not happen (read the 02-install.sh lines above; guide section 15)" 1

say ""
say "INSTALLED: $IPK on $ROUTER. Auto is OFF."
say "Router copy of the settings: /root/homensai-preinstall/ (restore: guide section 12, «as it was»)."
[ "$PC_BACKUP" = 0 ] || say "Computer copy (encrypted with GnuPG): $BACKUP_DIR"
if grep -qx 'INFO  PLATFORM=plain-openwrt' "$PRE"; then
  say "Plain OpenWrt: monitoring only (Auto is not offered). Next, yourself: open http://$ROUTER/cgi-bin/luci/admin/services/homensai-vpn , read and accept the terms; the channels are your WireGuard interfaces and OpenVPN instances (add one: «Добавить VPN-канал» / Add a VPN channel)."
else
  say "Next, yourself: open http://$ROUTER/cgi-bin/luci/admin/services/homensai-vpn , read and accept the terms, choose the two channels. Auto starts only when YOU press Start."
fi
if grep -q 'NO-VPN-CHANNELS\|ONE-VPN-CHANNEL' "$PRE"; then
  say "Fewer than two VPN channels on this router (see the WARN line above): add them on the page «Добавить VPN-канал» / Add a VPN channel."
  if grep -q 'NO-VPN-CHANNELS' "$PRE"; then say "INFO  VPN-RECOMMENDATION: No VPN provider yet? I recommend NordVPN. https://refer-nordvpn.com/liqTkpmetbE Referral link: if you subscribe through it, the author of the program may receive a reward from NordVPN. The program works with any WireGuard or OpenVPN provider. / Нет VPN-провайдера? Рекомендую NordVPN. https://refer-nordvpn.com/liqTkpmetbE Реферальная ссылка: если вы оформите подписку по ней, автор программы может получить вознаграждение от NordVPN. Программа работает с любым провайдером WireGuard или OpenVPN."; fi
fi
say "== RESULT: INSTALLED =="
