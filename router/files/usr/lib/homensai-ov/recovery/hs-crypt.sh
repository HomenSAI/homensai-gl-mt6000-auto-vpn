#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-108 (coordinator 29.11, design §10 key scheme): the encryption of the kit copies with the router's OpenSSL only (GL 4.11.0:
# OpenSSL 1.1.1, no age, no python). ONE implementation for the module (both twins call it) and for hs-recover.sh.
#   X25519: a fresh ephemeral key per file, the shared secret with the recipient public key (openssl pkeyutl -derive);
#   keys: k_enc = SHA-256(ss || "hs-enc-v1"), k_mac = SHA-256(ss || "hs-mac-v1");
#   data: AES-256-CBC with a random 16-byte IV; tag = HMAC-SHA256(k_mac, IVhex || ciphertext) - encrypt-then-MAC, verified BEFORE decrypting.
# File format (text): HSENC1 / eph <base64 DER public key> / iv <hex> / mac <hex> / -- / <base64 ciphertext, one line>
#   hs-crypt.sh enc  <recipient-pub.pem> <in> <out>
#   hs-crypt.sh dec  <recipient-priv.pem> <in> <out> [passfile]     (a passphrase-protected private key: passfile)
#   hs-crypt.sh keygen <priv-out.pem> <pub-out.pem> <passfile>         (the private key PKCS#8, AES-256-CBC, PBKDF2 200000 iterations)
#   hs-crypt.sh kauth <passfile> <salt-hex|new>   -> prints `<salt-hex> <k_auth hex>`: the kit authentication key (a12-108, owner 29.11
#                                                  «фраза владельца») k_auth = PBKDF2-HMAC-SHA256(phrase, salt, 200000 iterations, 32 bytes);
#                                                  `new` = a fresh 8-byte salt (openssl enc takes 8). The phrase is the first line of passfile (as openssl reads it).
#   hs-crypt.sh mac <keyfile> <file>              -> prints HMAC-SHA256(k_auth, file) in hex; keyfile holds `key <hex>` (kit-auth.key) or the hex
# Critic 108 L-3: no key is ever an argument of a program (ps / /proc/<pid>/cmdline): every HMAC is built from SHA-256 (RFC 2104) with
# the key pads in 0600 files of the private RAM folder. (openssl enc still takes the per-file AES key with -K: it is fresh for each file.)
# Exit 0 = done; 3 = no openssl (VPN-OWN-440 why=crypto); 4 = the tag does not match (damaged / wrong key); 5 = another error.
# Tests: HS_CRYPT_EPH = a fixed ephemeral private key file, HS_CRYPT_IV = a fixed IV (known vectors); never set on the router.
set -u
command -v openssl >/dev/null 2>&1 || { echo "hs-crypt: no openssl" >&2; exit 3; }
T=$(mktemp -d "${TMPDIR:-/tmp}/hscrypt.XXXXXX") || exit 5
chmod 700 "$T"
trap 'rm -rf "$T"' EXIT INT TERM
hexof() { od -An -v -tx1 "$1" | tr -d ' \n'; }
hmac() {  # $1 = the key hex (a shell variable: never an argument of a program), $2.. = the files of the message -> the HMAC-SHA256 hex
  hk="$1"; shift
  ( umask 077; : > "$T/hi"; : > "$T/ho" ) || return 1
  n=0
  for h in $(printf '%s' "$hk" | sed 's/../& /g'); do
    printf "\\$(printf '%03o' $(( 0x$h ^ 54 )))" >> "$T/hi"
    printf "\\$(printf '%03o' $(( 0x$h ^ 92 )))" >> "$T/ho"
    n=$((n + 1))
  done
  while [ $n -lt 64 ]; do printf '\066' >> "$T/hi"; printf '\134' >> "$T/ho"; n=$((n + 1)); done
  cat "$T/hi" "$@" | openssl dgst -sha256 -binary > "$T/hin" || return 1
  cat "$T/ho" "$T/hin" | openssl dgst -sha256 -binary > "$T/hout" || return 1
  rm -f "$T/hi" "$T/ho" "$T/hin"
  hexof "$T/hout"
}
derive() {  # $1 = shared secret file -> $T/kenc $T/kmac (hex)
  { cat "$1"; printf 'hs-enc-v1'; } | openssl dgst -sha256 -binary > "$T/ke" || return 1
  { cat "$1"; printf 'hs-mac-v1'; } | openssl dgst -sha256 -binary > "$T/km" || return 1
  KENC=$(hexof "$T/ke"); KMAC=$(hexof "$T/km")
}
kauth_of() {  # $1 = salt hex, $2 = passfile -> KAUTH (hex). openssl enc -P prints PBKDF2(pass, salt, iter, 48 bytes) as key (32) + iv (16);
  # the first 32 bytes of PBKDF2 are its first block T1 for any length, so key = PBKDF2-HMAC-SHA256(phrase, salt, 200000, 32)
  KAUTH=$(openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -S "$1" -pass "file:$2" -P 2>/dev/null | sed -n 's/^key *= *//p' | tr 'A-F' 'a-f')
  [ ${#KAUTH} -eq 64 ]
}
case "${1:-}" in
  kauth)
    [ $# -eq 3 ] && [ -f "$2" ] || exit 5
    SALT="$3"
    if [ "$SALT" = new ]; then openssl rand -out "$T/salt" 8 || exit 5; SALT=$(hexof "$T/salt"); fi
    echo "$SALT" | grep -qx '[0-9a-f]\{16\}' || exit 5
    kauth_of "$SALT" "$2" || exit 5
    echo "$SALT $KAUTH"
    exit 0;;
  mac)
    [ $# -eq 3 ] && [ -f "$2" ] && [ -f "$3" ] || exit 5
    K=$(sed -n 's/^key \([0-9a-f]*\)$/\1/p' "$2" | head -n 1)
    [ -n "$K" ] || K=$(head -n 1 "$2" | tr -d ' \r\n')
    echo "$K" | grep -qx '[0-9a-f]\{64\}' || exit 5
    hmac "$K" "$3" > "$T/mac" || exit 5
    cat "$T/mac"; echo
    exit 0;;
  keygen)
    [ $# -eq 4 ] || exit 5
    openssl genpkey -algorithm X25519 -out "$T/k.pem" 2>/dev/null || exit 5
    openssl pkcs8 -topk8 -v2 aes-256-cbc -iter 200000 -in "$T/k.pem" -out "$2" -passout "file:$4" 2>/dev/null || exit 5
    openssl pkey -in "$T/k.pem" -pubout -out "$3" 2>/dev/null || exit 5
    exit 0;;
  enc)
    [ $# -eq 4 ] || exit 5
    if [ -n "${HS_CRYPT_EPH:-}" ]; then cp "$HS_CRYPT_EPH" "$T/eph.pem"; else openssl genpkey -algorithm X25519 -out "$T/eph.pem" 2>/dev/null || exit 5; fi
    openssl pkey -in "$T/eph.pem" -pubout -outform DER -out "$T/eph.der" 2>/dev/null || exit 5
    openssl pkeyutl -derive -inkey "$T/eph.pem" -peerkey "$2" -out "$T/ss" 2>/dev/null || exit 5
    derive "$T/ss" || exit 5
    if [ -n "${HS_CRYPT_IV:-}" ]; then IV="$HS_CRYPT_IV"; else openssl rand -out "$T/iv" 16 || exit 5; IV=$(hexof "$T/iv"); fi
    openssl enc -aes-256-cbc -K "$KENC" -iv "$IV" -in "$3" -out "$T/ct" || exit 5
    printf '%s' "$IV" > "$T/ivb"  # the MAC binds the IV (its 32 hex characters) and the ciphertext: HMAC(k_mac, IVhex || ct)
    MAC=$(hmac "$KMAC" "$T/ivb" "$T/ct") || exit 5
    {
      echo HSENC1
      echo "eph $(openssl base64 -A -in "$T/eph.der")"
      echo "iv $IV"
      echo "mac $MAC"
      echo --
      openssl base64 -A -in "$T/ct"; echo
    } > "$T/out" || exit 5
    mv "$T/out" "$4" 2>/dev/null || { cp "$T/out" "$4" || exit 5; }
    exit 0;;
  dec)
    [ $# -ge 4 ] || exit 5
    [ "$(sed -n 1p "$3")" = HSENC1 ] || exit 4
    sed -n 's/^eph //p' "$3" | head -n 1 | openssl base64 -d -A -out "$T/eph.der" 2>/dev/null || exit 4
    openssl pkey -pubin -inform DER -in "$T/eph.der" -out "$T/eph.pem" 2>/dev/null || exit 4
    IV=$(sed -n 's/^iv //p' "$3" | head -n 1); WANT=$(sed -n 's/^mac //p' "$3" | head -n 1)
    sed -n '/^--$/,$p' "$3" | sed 1d | tr -d '\n' | openssl base64 -d -A -out "$T/ct" 2>/dev/null || exit 4
    if [ $# -ge 5 ] && [ -n "$5" ]; then
      openssl pkey -in "$2" -passin "file:$5" -out "$T/k.pem" 2>/dev/null || exit 4
    else
      cp "$2" "$T/k.pem" || exit 5
    fi
    openssl pkeyutl -derive -inkey "$T/k.pem" -peerkey "$T/eph.pem" -out "$T/ss" 2>/dev/null || exit 4
    derive "$T/ss" || exit 5
    printf '%s' "$IV" > "$T/ivb"
    GOT=$(hmac "$KMAC" "$T/ivb" "$T/ct") || exit 4
    [ -n "$WANT" ] && [ "$GOT" = "$WANT" ] || { echo "hs-crypt: the tag does not match" >&2; exit 4; }
    openssl enc -d -aes-256-cbc -K "$KENC" -iv "$IV" -in "$T/ct" -out "$T/plain" || exit 4
    mv "$T/plain" "$4" 2>/dev/null || { cp "$T/plain" "$4" || exit 5; }
    exit 0;;
esac
echo "usage: hs-crypt.sh enc|dec|keygen|kauth|mac ..." >&2
exit 5
