#!/bin/sh
# HomenS.AI Auto VPN install kit, computer side: check a usign (OpenWrt) signature on YOUR computer, before anything
# downloaded is copied to the router or run.
#
#   sh pc-verify-usign.sh FILE SIGNATURE PUBLIC-KEY-FILE      exit 0 = signature valid (prints SIGNATURE-OK and the tool)
#   sh pc-verify-usign.sh --tool                               prints the verifier this computer would use, or nothing
#
# A usign signature is plain Ed25519 (RFC 8032) over the whole file; signify (OpenBSD) and OpenSSL 3 check the same
# bytes. Tools tried, in this order: usign, signify-openbsd / signify, openssl 3.0 or newer, python3 with the kit's own
# scripts/signing/pyusign.py. Before a tool is trusted it must pass a known-answer self-test: it must ACCEPT the
# RFC 8032 test vector 2 and REJECT the same signature with one flipped bit. A tool that fails the self-test is skipped;
# a tool that passed it and then rejects the file is final (no second opinion is asked).
# Exit codes: 0 valid, 1 SIGNATURE-INVALID, 2 SIGNATURE-TOOL-MISSING (no working verifier), 3 SIGNATURE-FORMAT, 4 usage.
# Interoperability with the real usign and signify-openbsd: qa/evidence/install-all-2026-11-08/ (debian:12).
set -eu
umask 077
LC_ALL=C
export LC_ALL

HERE=$(cd "$(dirname "$0")" && pwd)
PYUSIGN=''
for p in "$HERE/../scripts/signing/pyusign.py" "$HERE/pyusign.py"; do
  [ -f "$p" ] && { PYUSIGN=$p; break; }
done

have() { command -v "$1" >/dev/null 2>&1; }

WORK=$(mktemp -d 2>/dev/null || mktemp -d -t pcverify)
trap 'rm -rf "$WORK"' EXIT HUP INT TERM

b64d() {  # base64 text on stdin -> bytes on stdout
  if base64 -d 2>/dev/null; then return 0; fi
  base64 -D
}
hex_of() { od -An -tx1 | tr -d ' \n'; }
# bytes [from, from+count) of a file
slice() { dd if="$1" bs=1 skip="$2" count="$3" 2>/dev/null; }

# second line of a usign key or signature file -> raw bytes in $2; checks length and the "Ed" algorithm
decode_usign() {
  line=$(sed -n 2p "$1" | tr -d '\r')
  case "$line" in ''|*[!A-Za-z0-9+/=]*) return 1 ;; esac
  printf '%s' "$line" | b64d > "$2" 2>/dev/null || return 1
  [ "$(slice "$2" 0 2)" = Ed ] || return 1
  n=$(wc -c < "$2" | tr -d ' ')
  [ "$n" = "$3" ]
}

# ---- one verifier call per tool: TOOL FILE SIG PUB -> exit status of the tool -----------------------------------------
run_tool() {
  t=$1; f=$2; s=$3; k=$4
  case "$t" in
    usign) usign -V -q -m "$f" -x "$s" -p "$k" >/dev/null 2>&1 ;;
    signify-openbsd|signify) "$t" -V -q -p "$k" -x "$s" -m "$f" >/dev/null 2>&1 ;;
    openssl)
      decode_usign "$k" "$WORK/k.bin" 42 || return 1
      decode_usign "$s" "$WORK/s.bin" 74 || return 1
      # SubjectPublicKeyInfo of an Ed25519 key: fixed 12-byte DER prefix (RFC 8410) + the 32 key bytes
      { printf '\060\052\060\005\006\003\053\145\160\003\041\000'; slice "$WORK/k.bin" 10 32; } > "$WORK/k.der"
      slice "$WORK/s.bin" 10 64 > "$WORK/s.raw"
      openssl pkeyutl -verify -pubin -keyform DER -inkey "$WORK/k.der" -rawin -in "$f" -sigfile "$WORK/s.raw" >/dev/null 2>&1 ;;
    python3) python3 -I -B "$PYUSIGN" -V -q -m "$f" -x "$s" -p "$k" >/dev/null 2>&1 ;;
    *) return 1 ;;
  esac
}

# known-answer self-test (RFC 8032 section 7.1, test 2: the one-byte message 0x72; OpenSSL 3.0 refuses an empty message,
# so test 1 cannot be used), key id "RFC80322"
self_test() {
  t=$1
  printf 'r' > "$WORK/kat.msg"
  printf 'untrusted comment: RFC 8032 test 2\nRWRSRkM4MDMyMj1AF8PoQ4lakrcKp00bfrycmCzPLsSWjMDNVfEq9GYM\n' > "$WORK/kat.pub"
  printf 'untrusted comment: signed by key 5246433830333232\nRWRSRkM4MDMyMpKgCanw1Mq4cg6CC19kJUCisntUFlA/j7N2IiPr22naCFrB5D4VmW5FjzYT0PEdjDh7Lq60MCrusA0pFhK7DAA=\n' > "$WORK/kat.sig"
  printf 'untrusted comment: signed by key 5246433830333232\nRWRSRkM4MDMyMpOgCanw1Mq4cg6CC19kJUCisntUFlA/j7N2IiPr22naCFrB5D4VmW5FjzYT0PEdjDh7Lq60MCrusA0pFhK7DAA=\n' > "$WORK/kat.bad"
  run_tool "$t" "$WORK/kat.msg" "$WORK/kat.sig" "$WORK/kat.pub" || return 1
  if run_tool "$t" "$WORK/kat.msg" "$WORK/kat.bad" "$WORK/kat.pub"; then return 1; fi
  return 0
}

candidates() {
  have usign && echo usign
  have signify-openbsd && echo signify-openbsd
  have signify && echo signify
  have openssl && echo openssl
  [ -n "$PYUSIGN" ] && have python3 && echo python3
  return 0
}

pick_tool() {
  for t in $(candidates); do
    if self_test "$t"; then echo "$t"; return 0; fi
  done
  return 1
}

if [ "${1:-}" = --tool ]; then
  pick_tool || true
  exit 0
fi
[ $# -eq 3 ] || { echo "usage: sh pc-verify-usign.sh FILE SIGNATURE PUBLIC-KEY-FILE" >&2; exit 4; }
FILE=$1; SIG=$2; PUB=$3
for x in "$FILE" "$SIG" "$PUB"; do
  [ -f "$x" ] || { echo "SIGNATURE-MISSING: $x not found" >&2; exit 1; }
done
decode_usign "$PUB" "$WORK/p.bin" 42 || { echo "SIGNATURE-FORMAT: $PUB is not a usign public key" >&2; exit 3; }
decode_usign "$SIG" "$WORK/g.bin" 74 || { echo "SIGNATURE-FORMAT: $SIG is not a usign signature" >&2; exit 3; }
KEY_ID=$(slice "$WORK/p.bin" 2 8 | hex_of)
SIG_ID=$(slice "$WORK/g.bin" 2 8 | hex_of)
if [ "$KEY_ID" != "$SIG_ID" ]; then
  echo "SIGNATURE-INVALID: signed by key $SIG_ID, expected key $KEY_ID" >&2
  exit 1
fi
TOOL=$(pick_tool) || TOOL=''
if [ -z "$TOOL" ]; then
  echo "SIGNATURE-TOOL-MISSING: no working signature checker on this computer (usign, signify, openssl 3 or python3); run pc-prerequisites" >&2
  exit 2
fi
if run_tool "$TOOL" "$FILE" "$SIG" "$PUB"; then
  echo "SIGNATURE-OK: $(basename "$FILE") signed by key $KEY_ID (checked with $TOOL)"
  exit 0
fi
echo "SIGNATURE-INVALID: $(basename "$FILE") does not match its signature from key $KEY_ID (checked with $TOOL)" >&2
exit 1
