#!/bin/sh
# HomenS.AI Auto VPN install kit, computer side (Linux or macOS): check the tools the install guide runs on YOUR computer
# and install the missing ones, or update the ones older than the minimum, automatically from the OFFICIAL repositories of
# your system (apt, dnf, yum, zypper, pacman, apk; Homebrew on macOS). Free archivers/encryptors (7-Zip, GnuPG, zip,
# unzip) are installed too, so the router backup can always be encrypted.
#
#   sh pc-prerequisites.sh            check, print the plan (what, why, from where), install/update, check again
#   sh pc-prerequisites.sh --check    read-only: check and print the plan, change nothing
#
# Before changing anything it prints every package it will install or update, why it is needed and from where. It uses
# sudo when it is not run as root (sudo asks for YOUR computer password itself; nobody else types it). It never adds
# foreign repositories, never downloads programs from other sites, never touches the router and writes no secrets.
# Ends with "== RESULT: READY ==" (exit 0) or with FIX lines and "== RESULT: NOT READY ==" (exit 1).
# Tests: router/tests/test_pc_prerequisites.py (fake package managers on PATH).
set -eu
umask 077
HERE=$(cd "$(dirname "$0")" && pwd)
LC_ALL=C
export LC_ALL

MODE=install
case "${1:-}" in
  ''|--install) MODE=install ;;
  --check) MODE=check ;;
  -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
  *) echo "usage: sh pc-prerequisites.sh [--check]" >&2; exit 2 ;;
esac

# tool | minimum version (empty: any) | tested versions | why the guide needs it
TOOLS='
ssh|7.6|OpenSSH 9.2p1 (Debian 12), 9.6p1 (Ubuntu 24.04)|connect to the router (OpenSSH client)
scp|||copy the package and the install scripts into /tmp of the router
ssh-keyscan|||read the host key the router offers, to compare it before the first connection
sha256|||compute the sha256 checksum of the downloaded package (sha256sum or shasum)
download|||download the release files over HTTPS only (curl; wget cannot refuse a redirect to http)
verify|3.0|OpenSSL 3.0.x (Debian 12), signify 31 (Debian 12), OpenSSL 3.5.8 in Git for Windows|check the usign signature of the release on this computer (openssl 3, signify, usign or python3)
tar|||unpack the source archive with the install scripts, check the router backup
gzip|||unpack .tar.gz files
7z|9.20|p7zip 16.02 and 16.02+really26.02 (Debian 12, reports 26.02), 7-Zip 23.01 (Ubuntu 24.04)|encrypt the router backup with AES-256 (the password is typed by you)
gpg|2.2.7|GnuPG 2.2.40 (Debian 12), 2.4.4 (Ubuntu 24.04)|encrypt the router backup with AES-256 (install-all.sh streams it into gpg --symmetric; never stored unencrypted)
zip|||optional: pack files as .zip
unzip|||optional: open the .zip form of the source archive
'
REQUIRED='ssh scp ssh-keyscan sha256 download verify tar gzip gpg'

say() { printf '%s\n' "$*"; }

# ---- detection -------------------------------------------------------------------------------------------------------
have() { command -v "$1" >/dev/null 2>&1; }
SEVENZIP=''
find_7z() { SEVENZIP=''; for c in 7z 7zz 7za; do if have "$c"; then SEVENZIP=$c; return 0; fi; done; return 1; }

# prints the version of a tool or nothing
version_of() {
  case "$1" in
    ssh) ssh -V 2>&1 | sed -n 's/.*OpenSSH[_a-zA-Z]*_\([0-9][0-9.]*p\{0,1\}[0-9]*\).*/\1/p' | head -n 1 ;;
    gpg) gpg --version 2>/dev/null | sed -n '1s/.* \([0-9][0-9.]*\)$/\1/p' ;;
    7z) find_7z >/dev/null && { "$SEVENZIP" 2>&1 || true; } | sed -e 's/\[[0-9]*\]//g' -n -e 's/^.*7-Zip[^0-9]*\([0-9][0-9.]*\).*$/\1/p' | head -n 1 ;;
    verify) case "$(sh "$HERE/pc-verify-usign.sh" --tool 2>/dev/null)" in
              openssl) openssl version 2>/dev/null | sed -n '1s/^OpenSSL \([0-9][0-9.]*\).*/\1/p' ;;
              '') ;;
              *) echo 3.0 ;;   # signify, usign or python3 passed the self-test: no OpenSSL version applies
            esac ;;
    download) curl --version 2>/dev/null | sed -n '1s/^curl \([0-9][0-9.]*\).*/curl \1/p' ;;
    *) printf '' ;;
  esac
}

present() {
  case "$1" in
    sha256) have sha256sum || have shasum ;;
    download) have curl ;;
    verify) [ -n "$(sh "$HERE/pc-verify-usign.sh" --tool 2>/dev/null)" ] ;;
    7z) find_7z ;;
    *) have "$1" ;;
  esac
}

# version_lt A B: true when A < B (numeric fields; "9.2p1" counts as 9.2.1)
version_lt() {
  awk -v a="$1" -v b="$2" 'BEGIN{gsub(/[^0-9]+/," ",a);gsub(/[^0-9]+/," ",b);na=split(a,x," ");nb=split(b,y," ");
    n=na>nb?na:nb;for(i=1;i<=n;i++){p=(i<=na)?x[i]+0:0;q=(i<=nb)?y[i]+0:0;if(p<q)exit 0;if(p>q)exit 1}exit 1}'
}

# ---- package manager --------------------------------------------------------------------------------------------------
OS=$(uname -s 2>/dev/null || echo unknown)
PM=''
if [ "$OS" = Darwin ]; then
  have brew && PM=brew
else
  for p in apt-get dnf yum zypper pacman apk; do if have "$p"; then PM=$p; break; fi; done
fi
DISTRO=$OS
if [ -r /etc/os-release ]; then
  DISTRO=$(sed -n 's/^PRETTY_NAME=//p' /etc/os-release | tr -d '"' | head -n 1)
  [ -n "$DISTRO" ] || DISTRO=$OS
elif [ "$OS" = Darwin ] && have sw_vers; then
  DISTRO="macOS $(sw_vers -productVersion 2>/dev/null || true)"
fi

# candidate package names of a tool, in order (the first one the repositories have is used)
packages_for() {
  t=$1
  case "$PM:$t" in
    apt-get:ssh|apt-get:scp|apt-get:ssh-keyscan) echo openssh-client ;;
    apt-get:sha256) echo coreutils ;;
    apt-get:download) echo 'curl ca-certificates' ;;
    apt-get:verify|dnf:verify|yum:verify|zypper:verify|pacman:verify|apk:verify) echo openssl ;;
    brew:verify) echo signify-osx ;;
    apt-get:7z) echo 'p7zip-full|7zip' ;;
    apt-get:gpg) echo gnupg ;;
    dnf:ssh|dnf:scp|dnf:ssh-keyscan|yum:ssh|yum:scp|yum:ssh-keyscan) echo openssh-clients ;;
    dnf:7z|yum:7z) echo '7zip|p7zip p7zip-plugins' ;;
    dnf:gpg|yum:gpg) echo gnupg2 ;;
    zypper:ssh|zypper:scp|zypper:ssh-keyscan) echo 'openssh-clients|openssh' ;;
    zypper:7z) echo '7zip|p7zip-full|p7zip' ;;
    zypper:gpg) echo gpg2 ;;
    pacman:ssh|pacman:scp|pacman:ssh-keyscan) echo openssh ;;
    pacman:7z) echo '7zip|p7zip' ;;
    pacman:gpg) echo gnupg ;;
    apk:ssh|apk:scp|apk:ssh-keyscan) echo 'openssh-client-default|openssh-client' ;;
    apk:download) echo 'curl ca-certificates' ;;
    apk:7z) echo '7zip|p7zip' ;;
    apk:gpg) echo gnupg ;;
    brew:ssh|brew:scp|brew:ssh-keyscan) echo openssh ;;
    brew:sha256) echo coreutils ;;
    brew:7z) echo 'sevenzip|p7zip' ;;
    brew:gpg) echo gnupg ;;
    *:sha256) echo coreutils ;;
    *:download) echo curl ;;
    *) echo "$t" ;;
  esac
}

SUDO=''
need_root() {
  [ "$PM" = brew ] && return 0          # Homebrew refuses to run as root
  [ "$(id -u)" = 0 ] && return 0
  if have sudo; then SUDO=sudo; return 0; fi
  return 1
}

pm_refresh() {
  case "$PM" in
    apt-get) $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -q update ;;
    apk) $SUDO apk update ;;
    *) : ;;
  esac
}
# pm_refresh and pm_install run in ( umask 022; ... ) (security review 08.11.2026, finding 6): the umask 077 of this script
# would otherwise reach apt lists, maintainer scripts or Homebrew files and make them unreadable for normal programs.

# pm_install MODE PKG...  (MODE install|upgrade); package names come only from packages_for above, never from input
pm_install() {
  m=$1; shift
  case "$PM:$m" in
    apt-get:install) $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -q install -y "$@" ;;
    apt-get:upgrade) $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -q install -y --only-upgrade "$@" ;;
    dnf:install|yum:install) $SUDO "$PM" install -y "$@" ;;
    dnf:upgrade|yum:upgrade) $SUDO "$PM" upgrade -y "$@" ;;
    zypper:install) $SUDO zypper --non-interactive install "$@" ;;
    zypper:upgrade) $SUDO zypper --non-interactive update "$@" ;;
    pacman:*) $SUDO pacman -S --needed --noconfirm "$@" ;;
    apk:install) $SUDO apk add "$@" ;;
    apk:upgrade) $SUDO apk add --upgrade "$@" ;;
    brew:install) brew install "$@" ;;
    brew:upgrade) brew upgrade "$@" ;;
    *) return 1 ;;
  esac
}

source_text() {
  case "$PM" in
    apt-get) echo "the official $DISTRO repositories configured in /etc/apt (apt-get)" ;;
    dnf|yum) echo "the official $DISTRO repositories configured in /etc/yum.repos.d ($PM)" ;;
    zypper) echo "the official $DISTRO repositories configured in /etc/zypp/repos.d (zypper)" ;;
    pacman) echo "the official $DISTRO repositories configured in /etc/pacman.conf (pacman)" ;;
    apk) echo "the official $DISTRO repositories configured in /etc/apk/repositories (apk)" ;;
    brew) echo "Homebrew (https://brew.sh), the macOS package manager, from its official formulae" ;;
  esac
}

# ---- check ------------------------------------------------------------------------------------------------------------
# fills MISSING (tools to install) and OLD (tools to update); prints one line per tool
check_all() {
  MISSING=''; OLD=''; BAD_REQUIRED=0
  echo "$TOOLS" | while IFS='|' read -r t min tested why; do
    [ -n "$t" ] || continue
    printf '%s|%s|%s|%s\n' "$t" "$min" "$tested" "$why"
  done > "$WORK/tools"
  while IFS='|' read -r t min tested why; do
    ver=''
    if present "$t"; then
      ver=$(version_of "$t" || true)
      if [ -n "$min" ] && [ -n "$ver" ] && version_lt "$ver" "$min"; then
        say "OLD   $t $ver is older than the minimum $min - $why"
        OLD="$OLD $t"; continue
      fi
      label=$t; [ "$t" = 7z ] && label=$SEVENZIP
      say "OK    $label${ver:+ $ver}${min:+ (minimum $min)} - $why"
    else
      say "MISS  $t${min:+ (minimum $min)} - $why"
      MISSING="$MISSING $t"
    fi
  done < "$WORK/tools"
}

encryptor_ok() { present 7z || present gpg; }
required_ok() {
  for t in $REQUIRED; do present "$t" || return 1; done
  for t in $OLD; do case " $REQUIRED 7z gpg " in *" $t "*) return 1 ;; esac; done
  encryptor_ok
}

WORK=$(mktemp -d 2>/dev/null || mktemp -d -t pcprereq)
chmod 700 "$WORK"
trap 'rm -rf "$WORK"' EXIT HUP INT TERM

say "== HomenS.AI Auto VPN: computer prerequisites ($DISTRO, $(uname -m 2>/dev/null || echo '?')) =="
say "package manager: ${PM:-none found}"
check_all

if [ -z "$MISSING$OLD" ]; then
  :
elif [ "$MODE" = check ]; then
  say "PLAN  (--check: nothing changed) install:${MISSING:- none}; update:${OLD:- none}"
elif [ -z "$PM" ]; then
  if [ "$OS" = Darwin ]; then
    say "FIX   install Homebrew from https://brew.sh (official), then run this script again"
  else
    say "FIX   no known package manager (apt-get, dnf, yum, zypper, pacman, apk): install with your system's own tool:$MISSING$OLD"
  fi
elif ! need_root; then
  say "FIX   run this script as root or install sudo: the missing tools come from the system repositories, which needs root"
else
  # the plan: every package, why, from where - printed before anything changes
  : > "$WORK/plan"
  for t in $MISSING; do
    printf 'install|%s|%s\n' "$t" "$(packages_for "$t")" >> "$WORK/plan"
  done
  for t in $OLD; do
    printf 'upgrade|%s|%s\n' "$t" "$(packages_for "$t")" >> "$WORK/plan"
  done
  say "PLAN  from $(source_text):"
  while IFS='|' read -r m t pk; do
    why=$(echo "$TOOLS" | awk -F'|' -v t="$t" '$1==t{print $4}')
    say "PLAN  $m $(echo "$pk" | sed 's/|/ or /g') - for $t: $why"
  done < "$WORK/plan"
  if [ -n "$SUDO" ]; then
    say "INFO  sudo will ask for YOUR computer password if it needs one; type it yourself"
    if ! sudo -n true 2>/dev/null && [ ! -t 0 ]; then
      say "FIX   SUDO-PASSWORD-NEEDED: sudo needs your password and this terminal cannot ask for it (an AI agent's terminal): run 'sh pc-prerequisites.sh' yourself in your own terminal window"
      : > "$WORK/plan"
    fi
  fi
  [ -s "$WORK/plan" ] && { ( umask 022; pm_refresh ) || say "WARN  refreshing the package lists failed; trying to install anyway"; }
  while IFS='|' read -r m t pk; do
    if [ "$m" = install ] && present "$t"; then continue; fi   # already brought in by an earlier package (scp with ssh)
    done_ok=0
    rest=$pk
    while [ -n "$rest" ]; do
      cand=${rest%%|*}
      if [ "$cand" = "$rest" ]; then rest=''; else rest=${rest#*|}; fi
      say "RUN   ${SUDO:+sudo }$PM $m $cand"
      # word splitting of $cand is intended: names like "p7zip p7zip-plugins" come from packages_for only
      # shellcheck disable=SC2086
      if ( umask 022; pm_install "$m" $cand ); then done_ok=1; break; fi
    done
    [ "$done_ok" = 1 ] || say "WARN  could not $m a package for $t from $(source_text)"
  done < "$WORK/plan"
  hash -r 2>/dev/null || true
  say "== check again =="
  check_all
fi

if [ -n "$MISSING$OLD" ] && [ "$MODE" != check ]; then
  for t in $MISSING $OLD; do
    hint="install it with your system's package manager ($(packages_for "$t" | sed 's/|/ or /g')), then run this script again"
    case " $REQUIRED " in
      *" $t "*) say "FIX   $t: $hint" ;;
      *) if encryptor_ok; then say "WARN  $t not available ($hint); the other encryptor is ready"; else say "FIX   $t: $hint"; fi ;;
    esac
  done
fi

if find_7z; then
  say "BACKUP-ENCRYPT  $SEVENZIP a -p -mhe=on router-backup.7z router-backup.tar.gz   (7-Zip AES-256; you type the password)"
fi
if present gpg; then
  say "BACKUP-ENCRYPT  gpg --symmetric --cipher-algo AES256 router-backup.tar.gz   (GnuPG AES-256; you type the password)"
fi
if required_ok; then
  say "== RESULT: READY =="
  exit 0
fi
if ! encryptor_ok; then
  if [ "$MODE" = check ]; then
    say "FIX   ARCHIVER-MISSING: neither 7-Zip nor GnuPG is installed yet; run this script without --check to install them"
  else
    say "FIX   ARCHIVER-MISSING: neither 7-Zip nor GnuPG could be installed; the router backup cannot be encrypted (keep it only on an encrypted disk)"
  fi
fi
[ "$MODE" = check ] && [ -n "$MISSING$OLD" ] && say "FIX   run: sh pc-prerequisites.sh   (installs or updates the tools of the PLAN line from your system's official repositories)"
say "== RESULT: NOT READY (PC-PREREQUISITES-NOT-READY) =="
exit 1
