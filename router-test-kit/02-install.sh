#!/bin/sh
# HomenSAI Auto VPN test kit, step 2: install/upgrade the audited package. Monitor only; Auto stays OFF.
# Usage on the router:  sh 02-install.sh /tmp/homensai-auto-vpn_2.1.0-alpha13-150_all.ipk [--allow-unsigned] [--allow-downgrade]
#                       [--allow-same-version]
# Requires step 1 and verified Auto OFF/recovery. No firmware replacement.
# Package lifecycle may stop own services; never force past its guards.
# Release signature (docs/architecture/SIGNING-2026-11-03.ru.md): copy <ipk>.sig and CHAIN.jsonl next to the .ipk. The
# router's own usign checks both before anything is changed. A wrong signature, an untrusted or revoked key, a damaged,
# forked or rolled-back release chain, or a package that is not the newest chain entry stops with a SIGNATURE-*/CHAIN-*
# code. Missing files stop too (SIGNATURE-MISSING) unless --allow-unsigned is given (packages released before signing).
# All zeros: the package of EXPECTED_VERSION is not built yet and this kit refuses to install (KIT-UNAVAILABLE). The release
# record fills EXPECTED_SHA and EXPECTED_SIZE from the built package together; scripts/bump-version.py zeroes them again.
EXPECTED_SHA=2f8cb737930071359346a6f374874bf67f84c4748623573b6080d3a33555a3f4
EXPECTED_SIZE=6612356
EXPECTED_VERSION=2.1.0-alpha13-150
# Release keys trusted on a FIRST install ("<key id>:<usign public key>"). An upgrade trusts only the keys of the installed
# package plus the ones the administrator added with homensai-vpn-trust-key. Before a first install compare the full
# fingerprints (sha256 of the base64 key, `sha256sum` of line 2 of the .pub file) with the release page.
TRUSTED_KEYS='701cdf098a0f849f:RWRwHN8Jig+En4PPtK6DnWPE5dVwJZ8fsPcPErBJJkvJb08SqPKov3x3 a1c06016584475fa:RWShwGAWWER1+n6DHH2pzRX53mHsoWojoXFxbPU4+UJZL+lH/9QDEzVI'
REVOKED_KEYS=''
KIT=${HOMENSAI_KIT:-/tmp/homensai-kit}
KEYS=${HOMENSAI_KEYS:-/etc/homensai-vpn/keys}
LOCAL_KEYS=${HOMENSAI_LOCAL_KEYS:-/etc/homensai-vpn/keys.local}
INSTALLED_CHAIN=${HOMENSAI_CHAIN:-/etc/homensai-vpn/chain.jsonl}
IPK="$1"
die() { echo "STOP: $*" >&2; exit 1; }
# Exit codes: 20 missing, 21 invalid signature, 22 untrusted key, 23 revoked key, 24 no usign, 25 damaged chain,
# 26 package is not the chain head, 27 forked history, 28 downgrade without --allow-downgrade,
# 30 the same version is installed already (a reinstall) without --allow-same-version,
# 31 opkg returned 0 but the installed package is not EXPECTED_VERSION (INSTALLED-VERSION-MISMATCH: the old one stayed).
refuse() { echo "STOP: $1: $2" >&2; exit "$3"; }
case "$EXPECTED_SHA" in
  0000000000000000000000000000000000000000000000000000000000000000)
    die "KIT-UNAVAILABLE: package $EXPECTED_VERSION is not built and recorded yet; use the kit of a released package";;
esac
ALLOW_UNSIGNED=0; ALLOW_DOWNGRADE=0; ALLOW_SAME=0
[ $# -gt 0 ] && shift
for option in "$@"; do
  case "$option" in
    --allow-unsigned) ALLOW_UNSIGNED=1;;
    --allow-downgrade) ALLOW_DOWNGRADE=1;;
    --allow-same-version) ALLOW_SAME=1;;
    *) die "unknown option $option";;
  esac
done

[ -n "$IPK" ] && [ -f "$IPK" ] || die "usage: sh 02-install.sh /tmp/homensai-auto-vpn_${EXPECTED_VERSION}_all.ipk"
[ -f "$KIT/fingerprint.before" ] || die "run 01-preflight.sh first (no baseline fingerprint)"
# Install run 1 (07.11.2026): every package and module the program needs must be there before opkg runs (01-preflight.sh
# runs 00-prerequisites.sh and keeps its report); a missing one would leave a half-working installation.
# E-1: a router outside the supported scope (plain OpenWrt, another model) is named as such: no package can fix it.
if ! grep -qx '== RESULT: READY ==' "$KIT/prerequisites.txt" 2>/dev/null; then
  grep -q '^FAIL  NOT-SUPPORTED' "$KIT/prerequisites.txt" 2>/dev/null &&
    die "PREREQUISITES-NOT-READY: NOT-SUPPORTED router (see the NOT-SUPPORTED line of 00-prerequisites.sh): nothing was changed; installing packages does not make it supported"
  die "PREREQUISITES-NOT-READY: run sh 00-prerequisites.sh (01-preflight.sh runs it), install what its FIX lines name, then run 01-preflight.sh again"
fi
# Plain OpenWrt: the owner's warning, printed before anything is changed (install-all.sh prints it too; an AI agent must repeat it and get a plain yes).
if grep -qx 'INFO  PLATFORM=plain-openwrt' "$KIT/prerequisites.txt" 2>/dev/null; then
  echo "WARN  PLAIN-OPENWRT-MONITOR-ONLY: this configuration (plain OpenWrt, no GL.iNet firmware) was tested only in emulation (virtual machines with OpenWrt 21.02 to 24.10) and has NOT been tested on a real empty router. Installing it is at your own risk."
  echo "WARN  PLAIN-OPENWRT-MONITOR-ONLY: эта конфигурация (обычный OpenWrt без прошивки GL.iNet) проверена только в эмуляции (виртуальные машины с OpenWrt 21.02-24.10) и НЕ проверена на настоящем пустом роутере. Установка на ваш риск."
fi
SIZE=$(wc -c < "$IPK" | tr -d ' ')
SHA=$(sha256sum "$IPK" | cut -d' ' -f1)
[ "$SIZE" = "$EXPECTED_SIZE" ] || die "size $SIZE != $EXPECTED_SIZE"
[ "$SHA" = "$EXPECTED_SHA" ] || die "sha256 $SHA != $EXPECTED_SHA"
echo "package hash and size verified"

is_key_id() { case "$1" in ''|*[!0-9a-f]*) return 1;; esac; [ ${#1} -eq 16 ]; }
revoked_at() {  # key id, chain seq: true when a revocation "<key id>:<first seq>" covers it
  for item in $REVOKED; do [ "${item%%:*}" = "$1" ] && [ "$2" -ge "${item#*:}" ] && return 0; done
  return 1
}
add_revocations() {
  for item in $1; do
    case "${item#*:}" in ''|*[!0-9]*) refuse CHAIN-FORMAT "bad revocation '$item'" 25;; esac
    is_key_id "${item%%:*}" || refuse CHAIN-FORMAT "bad revocation '$item'" 25
    REVOKED="$REVOKED $item"
  done
}
# The keys this run trusts: the installed package's (upgrade) or else the kit's (first install), and the administrator's on top.
# Only the package's own keys mean an upgrade: keys.local outlives a firmware upgrade (keep.d), the package keys do not.
TRUST="$KIT/trusted-keys"
build_trust() {
  rm -rf "$TRUST" && mkdir -p "$TRUST" || die "cannot create $TRUST"
  TRUST_MODE=first-install
  for path in "$KEYS"/*; do
    [ -f "$path" ] && is_key_id "${path##*/}" && cp "$path" "$TRUST/" && TRUST_MODE=upgrade
  done
  if [ "$TRUST_MODE" = first-install ]; then
    for item in $TRUSTED_KEYS; do
      is_key_id "${item%%:*}" || die "kit key list damaged"
      printf 'untrusted comment: HomenS.AI Auto VPN release key %s\n%s\n' "${item%%:*}" "${item#*:}" > "$TRUST/${item%%:*}"
    done
  fi
  for path in "$LOCAL_KEYS"/*; do
    [ -f "$path" ] && is_key_id "${path##*/}" && cp "$path" "$TRUST/"
  done
  REVOKED=''
  add_revocations "$REVOKED_KEYS"
  for file in "$KEYS/revoked" "$LOCAL_KEYS/revoked"; do
    [ -f "$file" ] && add_revocations "$(sed 's/#.*//' "$file" | tr ',\n' '  ')"
  done
  echo "release keys ($TRUST_MODE): $(ls "$TRUST" | tr '\n' ' ')"
}
check_signature() {  # message, signature file, chain seq used for revocations
  SIGNER=$(usign -F -x "$2" 2>/dev/null)
  is_key_id "$SIGNER" || refuse SIGNATURE-INVALID "unreadable signature ${2##*/}" 21
  revoked_at "$SIGNER" "$3" && refuse SIGNATURE-KEY-REVOKED "key $SIGNER is revoked" 23
  [ -f "$TRUST/$SIGNER" ] || refuse SIGNATURE-KEY-UNTRUSTED "key $SIGNER is not trusted on this router" 22
  usign -V -q -m "$1" -x "$2" -p "$TRUST/$SIGNER" || refuse SIGNATURE-INVALID "${2##*/} does not sign ${1##*/}" 21
}
# One strict expression per chain line (the same shape scripts/signing/chain.py writes and checks):
# \1 entry  \2 key id  \3 package version  \4 prev  \5 revocations  \6 seq  \7 sha256  \8 size  \9 signature
LINE_RE='^{"entry":\({"artifact":"[A-Za-z0-9._+-]*","date_utc":"[0-9TZ:-]*","key_id":"\([0-9a-f]\{16\}\)","origin":"[a-z]*","package_version":"\([A-Za-z0-9._+-]*\)","prev":"\([0-9a-f]\{64\}\)","revoked":"\([0-9a-f: ]*\)","seq":\([0-9]\{1,9\}\),"sha256":"\([0-9a-f]\{64\}\)","size":\([0-9a-z]*\),"source_commit":"[0-9a-f]\{40\}","version":"[A-Za-z0-9._+-]*"}\),"sig":"\([A-Za-z0-9+/]\{99\}=\)"}$'
# An entry may carry the optional signed link to the release's test-evidence manifest, right after date_utc. Fields are read from
# the line without that link (still matched by the one strict expression above); the entry bytes that were signed are taken
# from the original line, so the signature check covers the link.
EVID_RE='\("date_utc":"[0-9TZ:-]*",\)"evidence_sha256":"[0-9a-f]\{64\}",'
ENTRY_RE='^{"entry":\({.*}\),"sig":"[A-Za-z0-9+/]\{99\}="}$'
check_chain() {
  add_revocations "$(sed "s|$EVID_RE|\1|" "$CHAIN" | sed -n "s|$LINE_RE|\5|p")"
  work="$KIT/chain-check"; rm -rf "$work" && mkdir -p "$work" || die "cannot create $work"
  expect=0; prev=0000000000000000000000000000000000000000000000000000000000000000
  while IFS= read -r line; do
    plain=$(printf '%s\n' "$line" | sed "s|$EVID_RE|\1|")
    fields=$(printf '%s\n' "$plain" | sed -n "s|$LINE_RE|\2 \3 \4 \6 \7 \8|p")
    [ -n "$fields" ] || refuse CHAIN-FORMAT "line $((expect+1)) of CHAIN.jsonl" 25
    set -- $fields
    [ "$4" = "$expect" ] || refuse CHAIN-SEQ-GAP "seq $4 where $expect was expected" 25
    [ "$3" = "$prev" ] || refuse CHAIN-PREV-MISMATCH "seq $4 does not link to the entry before it" 25
    printf '%s\n' "$line" | sed -n "s|$ENTRY_RE|\1|p" | tr -d '\n' > "$work/entry"
    printf 'untrusted comment: chain entry %s\n%s\n' "$4" "$(printf '%s\n' "$plain" | sed -n "s|$LINE_RE|\9|p")" > "$work/entry.sig"
    revoked_at "$1" "$4" && refuse CHAIN-KEY-REVOKED "seq $4 is signed by revoked key $1" 25
    [ -f "$TRUST/$1" ] || refuse CHAIN-KEY-UNTRUSTED "seq $4 is signed by key $1, not trusted on this router" 25
    usign -V -q -m "$work/entry" -x "$work/entry.sig" -p "$TRUST/$1" || refuse CHAIN-SIGNATURE-INVALID "seq $4" 25
    prev=$(sha256sum "$work/entry" | cut -d' ' -f1)
    HEAD_KEY=$1; HEAD_VERSION=$2; HEAD_SEQ=$4; HEAD_SHA=$5; HEAD_SIZE=$6
    HEAD_EVID=$(printf '%s\n' "$line" | sed -n "s|^{\"entry\":{\"artifact\":\"[A-Za-z0-9._+-]*\",\"date_utc\":\"[0-9TZ:-]*\",\"evidence_sha256\":\"\([0-9a-f]\{64\}\)\",.*|\1|p")
    expect=$((expect+1))
  done < "$CHAIN"
  [ "$expect" -gt 0 ] || refuse CHAIN-FORMAT "empty CHAIN.jsonl" 25
  [ "$HEAD_SHA" = "$SHA" ] && [ "$HEAD_SIZE" = "$SIZE" ] && [ "$HEAD_VERSION" = "$EXPECTED_VERSION" ] ||
    refuse CHAIN-HEAD-MISMATCH "the package is not the newest chain entry ($HEAD_VERSION)" 26
  if [ -f "$INSTALLED_CHAIN" ]; then
    # The installed history must be a prefix of the new one: no rewritten or forked past, no silent rollback.
    old=$(wc -l < "$INSTALLED_CHAIN"); new=$(wc -l < "$CHAIN")
    if [ "$new" -ge "$old" ] && [ "$(head -n "$old" "$CHAIN" | sha256sum)" = "$(sha256sum < "$INSTALLED_CHAIN")" ]; then
      echo "release chain extends the installed history ($old -> $new entries)"
    elif [ "$new" -lt "$old" ] && [ "$(head -n "$new" "$INSTALLED_CHAIN" | sha256sum)" = "$(sha256sum < "$CHAIN")" ]; then
      [ "$ALLOW_DOWNGRADE" = 1 ] || refuse CHAIN-DOWNGRADE "this is an older release than the installed history; add --allow-downgrade" 28
      echo "WARNING: downgrade to $HEAD_VERSION allowed by --allow-downgrade"
    else
      refuse CHAIN-FORK "the release history differs from the one installed on this router" 27
    fi
  fi
  echo "release chain verified: $expect entries, head seq $HEAD_SEQ signed by $HEAD_KEY"
}

# R9 (alpha12): the signed test-evidence manifest of the release (scripts/signing/report_manifest.py), when the kit carries it
# next to the package (EVIDENCE-MANIFEST.json + .sig, release assets). Its SHA-256 must be the evidence_sha256 of the verified
# chain head, its signature must verify with the very key that signed that entry, and it must name this package version.
# The reports it lists are checked on the computer (report_manifest.py verify): the router only proves the link.
# A head that links evidence while the kit has no manifest is told, not refused (the manifest is optional on the router).
check_evidence() {
  if [ ! -f "$EVIDENCE" ]; then
    [ -n "$HEAD_EVID" ] && echo "EVIDENCE-NOT-IN-KIT: release $HEAD_VERSION links test evidence ${HEAD_EVID%"${HEAD_EVID#????????????????}"}...; copy EVIDENCE-MANIFEST.json and its .sig next to the package to check the link here (on the computer: report_manifest.py verify)"
    return 0
  fi
  [ -n "$HEAD_EVID" ] || refuse EVIDENCE-NOT-IN-CHAIN "the kit carries ${EVIDENCE##*/} but the release entry $HEAD_VERSION links no evidence" 29
  evid=$(sha256sum "$EVIDENCE" | cut -d' ' -f1)
  [ "$evid" = "$HEAD_EVID" ] || refuse EVIDENCE-NOT-IN-CHAIN "${EVIDENCE##*/} is not the manifest linked from chain seq $HEAD_SEQ" 29
  [ -f "$EVIDENCE.sig" ] || refuse EVIDENCE-SIGNATURE-MISSING "no ${EVIDENCE##*/}.sig next to the manifest" 29
  signer=$(usign -F -x "$EVIDENCE.sig" 2>/dev/null)
  is_key_id "$signer" || refuse EVIDENCE-SIGNATURE-INVALID "unreadable ${EVIDENCE##*/}.sig" 29
  [ "$signer" = "$HEAD_KEY" ] || refuse EVIDENCE-SIGNER-MISMATCH "the manifest is signed by $signer, the chain entry by $HEAD_KEY" 29
  usign -V -q -m "$EVIDENCE" -x "$EVIDENCE.sig" -p "$TRUST/$signer" || refuse EVIDENCE-SIGNATURE-INVALID "${EVIDENCE##*/}.sig does not sign the manifest" 29
  grep -q "\"package_version\":\"$EXPECTED_VERSION\"" "$EVIDENCE" || refuse EVIDENCE-CHAIN-MISMATCH "the manifest is not for $EXPECTED_VERSION" 29
  echo "EVIDENCE-VERIFIED: test-evidence manifest ${evid%"${evid#????????????????}"}... signed by $signer, linked from chain seq $HEAD_SEQ"
}

SIG="$IPK.sig"
CHAIN="${IPK%/*}/CHAIN.jsonl"; [ "$CHAIN" = "$IPK/CHAIN.jsonl" ] && CHAIN=CHAIN.jsonl
EVIDENCE="${IPK%/*}/EVIDENCE-MANIFEST.json"; [ "$EVIDENCE" = "$IPK/EVIDENCE-MANIFEST.json" ] && EVIDENCE=EVIDENCE-MANIFEST.json
HEAD_EVID=
CHAIN_OK=0
if [ ! -f "$SIG" ] || [ ! -f "$CHAIN" ]; then
  [ "$ALLOW_UNSIGNED" = 1 ] || refuse SIGNATURE-MISSING "${SIG##*/} and CHAIN.jsonl must be next to the .ipk (--allow-unsigned only for packages released before signing)" 20
  # Security review 08.11.2026 (finding 2): a router that already runs a signed release keeps its own trust; an unsigned
  # package would skip the chain, the downgrade and the fork checks against it.
  if [ -s "$INSTALLED_CHAIN" ] || ls "$KEYS"/[0-9a-f]* >/dev/null 2>&1; then
    refuse SIGNATURE-MISSING "this router already runs a signed release (release keys or chain.jsonl present): --allow-unsigned is refused here; copy ${SIG##*/} and CHAIN.jsonl of a signed release" 20
  fi
  echo "WARNING: SIGNATURE-MISSING: installing without a complete signature check (--allow-unsigned); only the pinned hash protects this package"
fi
if [ -f "$SIG" ] || [ -f "$CHAIN" ]; then
  if ! command -v usign >/dev/null 2>&1; then
    [ "$ALLOW_UNSIGNED" = 1 ] || refuse SIGNATURE-TOOL-MISSING "usign is not available on this router" 24
    # REVIEW-2 N-9: the same guard as above - a router that already trusts release keys never skips the signature
    if [ -s "$INSTALLED_CHAIN" ] || ls "$KEYS"/[0-9a-f]* >/dev/null 2>&1; then
      refuse SIGNATURE-TOOL-MISSING "usign is missing on a router that already runs a signed release: --allow-unsigned is refused; reinstall usign from the firmware feed" 24
    fi
    echo "WARNING: SIGNATURE-TOOL-MISSING: usign absent, signature not checked (--allow-unsigned)"
  else
    build_trust
    HEAD_SEQ=999999999
    if [ -f "$CHAIN" ]; then check_chain; CHAIN_OK=1; fi
    if [ -f "$SIG" ]; then check_signature "$IPK" "$SIG" "$HEAD_SEQ"; echo "package signature verified (key $SIGNER)"; fi
    [ "$CHAIN_OK" = 1 ] && check_evidence
  fi
fi

if nft list table inet homensai_vpn_guard >/dev/null 2>&1; then die "owned nft guard present; see EMERGENCY.md"; fi
[ "$(uci -q get homensai_vpn.main.native_enabled)" = "1" ] && die "native_enabled=1; stop Auto first"
[ -n "$(uci -q changes homensai_vpn)" ] && die "pending uci changes for homensai_vpn"

# Complete a verified encrypted configuration export before this step.
# opkg preserves the own conffile; the kit never duplicates tokens in plaintext.
opkg status homensai-auto-vpn | sed -n 's/^Version: //p' > "$KIT/version.before"
echo "previous version: $(cat "$KIT/version.before" 2>/dev/null)"
# a12-111 rc4c W3 (stand rc3 02.12): a reinstall of the SAME version is opkg remove + install: the package removal (prerm) hands
# VPN control back to GL and withdraws the «Свой VPN» confirmation (its boot service goes too); the owner must press «Подтвердить»
# on the «Свой VPN» page again afterwards. Refused unless --allow-same-version is given on purpose; a new version string is an
# upgrade (the mode keeps running, nothing is reset).
# rc5 (critics A2 LOW-4 / B2 LOW-4): the build is compared too - the sha256 of the installed package is the head entry of the
# release chain recorded after its verified install ($INSTALLED_CHAIN); another sha256 = «другая сборка той же версии» (an rc of the
# same version string), no recorded chain = the installed build is unknown. Refused alike (exit 30), each with its own message.
SAME_VERSION=0
if [ "$(cat "$KIT/version.before" 2>/dev/null)" = "$EXPECTED_VERSION" ]; then
  INSTALLED_SHA=$(tail -n 1 "$INSTALLED_CHAIN" 2>/dev/null | sed -n 's|.*"sha256":"\([0-9a-f]\{64\}\)".*|\1|p')
  if [ -z "$INSTALLED_SHA" ]; then SAME_BUILD=unknown
  elif [ "$INSTALLED_SHA" = "$SHA" ]; then SAME_BUILD=same
  else SAME_BUILD=other; fi
  case "$SAME_BUILD" in
    same) SAME_WHAT="the same build (sha256 $SHA)";;
    other) SAME_WHAT="another build of the same version (installed sha256 $INSTALLED_SHA, this package $SHA) / другая сборка той же версии";;
    *) SAME_WHAT="the installed build is unknown (no recorded release chain; this package sha256 $SHA, maybe another build of the same version)";;
  esac
  if [ "$ALLOW_SAME" != 1 ]; then
    # the owner presses «Подтвердить» on the «Свой VPN» page; the output is ASCII (install-all.sh strips non-ASCII, AsciiOutputTests)
    echo "STOP: SAME-VERSION-REINSTALL build=$SAME_BUILD: $EXPECTED_VERSION is installed already: $SAME_WHAT." >&2
    echo "  A reinstall of the same version REMOVES the package first:" >&2
    echo "  VPN control goes back to GL, the \"Own VPN\" confirmation is RESET and its boot service is removed;" >&2
    echo "  afterwards the OWNER must press \"Confirm\" (Podtverdit) on the \"Own VPN\" page again (an agent never does it for him)." >&2
    echo "  Install a package with a NEW version string instead (an upgrade keeps the mode), or add --allow-same-version on purpose." >&2
    exit 30
  fi
  SAME_VERSION=1
  echo "WARNING: SAME-VERSION-REINSTALL build=$SAME_BUILD ($SAME_WHAT) allowed by --allow-same-version: GL takes VPN back, the \"Own VPN\" confirmation is RESET; the owner must press \"Confirm\" (Podtverdit) again"
fi

# Owner decision 07.11.2026: before every install a copy of the router settings (sysupgrade -b) also stays ON the router.
# The secrets in it already live on this router, so no new exposure and no archiver or password. The folder is outside the
# package (it survives removal), mode 0700/0600, the last 2 copies are kept. Too little free flash: a warning, not a stop.
# Restore ("as it was"): the page button «Вернуть как было» (alpha12) or sysupgrade -r FILE && reboot (guide section 12).
# The encrypted copy on the computer is section 6.
PREBACKUP_DIR=${HOMENSAI_PREBACKUP_DIR:-/root/homensai-preinstall}
# alpha12-25 (PLAN-REVIEW N2): never install, back up or prune while «Restore as it was» runs (its marker exists): a copy made
# during sysupgrade -r would hold half-restored settings and become the newest "whole" copy. Checked before the backup and
# again after it (a restore needs >= 8 s from its marker to sysupgrade -r, longer than the check after a backup).
RESTORE_MARKER=${HOMENSAI_RESTORE_MARKER:-/var/run/homensai-vpn/restore-running.json}
if [ -e "$RESTORE_MARKER" ] || [ -L "$RESTORE_MARKER" ]; then
  echo "ERROR: LIFECYCLE-RESTORE-IN-PROGRESS: 'Restore as it was' is running (or did not finish in this boot): nothing installed; wait for the router reboot, then run the install again" >&2
  exit 1
fi
preinstall_backup() {
  if ! command -v sysupgrade >/dev/null 2>&1; then
    echo "WARNING: PREINSTALL-BACKUP-SKIPPED: no sysupgrade on this system: no router copy; keep the copy on your computer"; return 0
  fi
  base=${PREBACKUP_DIR%/*}; [ -n "$base" ] || base=/
  free_kb=$(df -k "$base" 2>/dev/null | awk 'NR==2{print $4}')
  case "$free_kb" in ''|*[!0-9]*) free_kb=0;; esac
  if [ "$free_kb" -lt 1024 ]; then
    echo "WARNING: PREINSTALL-BACKUP-SKIPPED: only $free_kb KiB free flash (1024 needed): no router copy; keep the copy on your computer"; return 0
  fi
  if ! (umask 077; mkdir -p "$PREBACKUP_DIR") || ! chmod 700 "$PREBACKUP_DIR"; then
    echo "WARNING: PREINSTALL-BACKUP-FAILED: cannot create $PREBACKUP_DIR: no router copy; keep the copy on your computer"; return 0
  fi
  file="$PREBACKUP_DIR/backup-$(date +%Y%m%d-%H%M%S).tar.gz"
  if (umask 077; sysupgrade -b "$file") >/dev/null 2>&1 && tar -tzf "$file" >/dev/null 2>&1; then
    if [ -e "$RESTORE_MARKER" ] || [ -L "$RESTORE_MARKER" ]; then
      rm -f "$file"
      echo "ERROR: LIFECYCLE-RESTORE-IN-PROGRESS: 'Restore as it was' started during the backup: the new copy was discarded, no copy was pruned, nothing installed" >&2
      exit 1
    fi
    chmod 600 "$file"
    # R6 (alpha12): a checksum next to the copy; the page button «Вернуть как было» (restore_point.py) refuses a copy that
    # does not match it (PREINSTALL-RESTORE-COPY-DAMAGED). Without sha256sum the copy is still checked by its gzip stream.
    if command -v sha256sum >/dev/null 2>&1; then
      (umask 077; sha256sum "$file" | cut -d' ' -f1 > "$file.sha256") 2>/dev/null || rm -f "$file.sha256"
    fi
    echo "PREINSTALL-BACKUP-SAVED: $file ($(wc -c < "$file" | tr -d ' ') bytes, router settings before this install)"
    echo "  restore as it was (replaces the current settings, then reboots): sysupgrade -r $file && reboot"
    ls -1t "$PREBACKUP_DIR"/backup-*.tar.gz 2>/dev/null | tail -n +3 | while read -r old; do rm -f "$old" "$old.sha256"; done
  else
    rm -f "$file"
    echo "WARNING: PREINSTALL-BACKUP-FAILED: sysupgrade -b did not produce a readable archive: no router copy; keep the copy on your computer"
  fi
  return 0
}
preinstall_backup

# C14 (136 review): the exact version this kit installs; 03-verify.sh compares the installed package with it (not any alpha13 revision)
printf '%s\n' "$EXPECTED_VERSION" > "$KIT/version.expected"
if [ "$SAME_VERSION" = 1 ]; then
  echo "installing (opkg install --force-reinstall: the same version, see SAME-VERSION-REINSTALL above)..."
  opkg install --force-reinstall "$IPK"
else
  echo "installing (opkg install, no force flags)..."
  opkg install "$IPK"
fi
RC=$?
echo "opkg exit code: $RC"
# C14 (136 review): opkg can return 0 although the previous package's prerm guard refused - the old version stays installed. The
# installed version must be EXPECTED_VERSION exactly; another one = STOP exit 31 (no chain record, no cleanup, never «INSTALLED»).
INSTALLED_NOW=$(opkg status homensai-auto-vpn 2>/dev/null | sed -n 's/^Version: //p')
if [ "$RC" = 0 ] && [ "$INSTALLED_NOW" != "$EXPECTED_VERSION" ]; then
  refuse INSTALLED-VERSION-MISMATCH "opkg returned 0 but the installed package is '${INSTALLED_NOW:-none}', not $EXPECTED_VERSION: the update did not happen (the previous package refused its removal? read its lines above); run sh /tmp/03-verify.sh" 31
fi
# Remember the verified history only once the new version is really installed (the next install must extend it).
if [ "$RC" = 0 ] && [ "$CHAIN_OK" = 1 ] && [ "$(opkg status homensai-auto-vpn | sed -n 's/^Version: //p')" = "$EXPECTED_VERSION" ]; then
  mkdir -p "${INSTALLED_CHAIN%/*}" && cp "$CHAIN" "$INSTALLED_CHAIN" && echo "release chain recorded in $INSTALLED_CHAIN"
fi
# a13-127 (stand MT3000 05.12: seven earlier packages in /tmp held ~52 MB of RAM, MemAvailable 72 MB; MT6000 the same with 8): once the new
# version is installed, the OTHER package files of this product in /tmp (RAM) are removed - never this package, never anything else
if [ "$RC" = 0 ] && [ "$(opkg status homensai-auto-vpn | sed -n 's/^Version: //p')" = "$EXPECTED_VERSION" ]; then
  for OLD in /tmp/homensai-auto-vpn_*_all.ipk /tmp/homensai-auto-vpn_*_all.ipk.sig; do
    [ -f "$OLD" ] || continue
    case "${OLD##*/}" in "${IPK##*/}"|"${IPK##*/}.sig") continue ;; esac  # this package by its name, also when given as a relative path
    rm -f "$OLD" && echo "TMP-OLD-PACKAGE-REMOVED $OLD"
  done
fi
# Plain OpenWrt (ROADMAP item 7): the package's postinst set monitor-only mode in its own conffile (no homensai_vpn-opkg).
if [ "$RC" = 0 ] && grep -qx 'INFO  PLATFORM=plain-openwrt' "$KIT/prerequisites.txt" 2>/dev/null; then
  if [ "$(uci -q get homensai_vpn.main.monitor_only)" = 1 ]; then
    echo "PLAIN-OPENWRT-MONITOR-ONLY: plain OpenWrt: monitor-only mode is on; the channels are the netifd WireGuard interfaces and OpenVPN instances; Auto is not offered"
  else
    echo "WARNING: PLAIN-OPENWRT-MONITOR-ONLY: monitor-only mode is not set after the installation; the service does not start on this board (MONITOR-ONLY-DEPLOYMENT): run uci set homensai_vpn.main.monitor_only=1 && uci commit homensai_vpn && /etc/init.d/homensai-vpn restart"
  fi
fi
# a12-29: what this router's busybox supports (nslookup port form, fractional sleep, gzip -t, timeout syntax); probed now, cached in RAM
# for this boot, the software adapts to it (feature tests, never a version number). ASCII only. A failed probe does not fail the install.
if [ "$RC" = 0 ] && [ -f /usr/lib/homensai-vpn/capabilities.py ]; then
  echo "SYSTEM-CAPABILITIES: detected on this router (the software adapts to these):"
  if CAPS=$(python3 /usr/lib/homensai-vpn/capabilities.py probe 2>/dev/null) && [ -n "$CAPS" ]; then
    echo "$CAPS" | sed 's/^/  /'
  else
    echo "WARNING: SYSTEM-CAPABILITIES-PROBE-FAILED: not probed now; the first use probes again"
  fi
fi
# opkg can return 0 even when a prerm guard refused; always run 03-verify.sh next.
echo "NEXT: sh /tmp/03-verify.sh wait"
exit $RC
