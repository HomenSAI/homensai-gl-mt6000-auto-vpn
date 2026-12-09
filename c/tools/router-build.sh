#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Router build of the C history journal (MT3000: aarch64 Cortex-A53, musl, OpenWrt 21.02), the same toolchain as
# canon_c.so (router/native/build.sh). Run inside homensai-vpn-sdk:20261020 with the repository at /s:
#   sh c/tools/router-build.sh <openwrt-sdk-21.02.7-mediatek-mt7622_gcc-8.4.0_musl.Linux-x86_64.tar.xz> <work-dir>
# SDK: downloads.openwrt.org/releases/21.02.7/targets/mediatek/mt7622/, sha256
#   723b08a90778779cbc20da03a36fa0e213b22dd63ce601803f0eae44f303681d (checked below; offline copy private/c-build/dl/).
# Only staging_dir/toolchain-* and staging_dir/host/lib are unpacked (once, into <work-dir>/sdk). Output in <work-dir>/build-a64:
#   hv-history (static, stripped), test_history, test_canon (static, for qemu), libhv.a, SHA256SUMS.
# Reproducible: fixed flags, no build id, -ffile-prefix-map, strip; the same inputs give the same bytes.
set -eu
sdk=$1
work=$2
here=$(cd "$(dirname "$0")/.." && pwd)
want=723b08a90778779cbc20da03a36fa0e213b22dd63ce601803f0eae44f303681d
got=$(sha256sum "$sdk" | cut -d' ' -f1)
[ "$got" = "$want" ] || { echo "router-build: SDK sha256 $got, want $want" >&2; exit 2; }
mkdir -p "$work/sdk"
# the compiler wrappers run through staging_dir/host/lib (ld-linux + runas.so): both directories are needed
if ! ls "$work"/sdk/*/staging_dir/host/lib/ld-linux-x86-64.so.2 >/dev/null 2>&1; then
  tar -xJf "$sdk" -C "$work/sdk" --wildcards '*/staging_dir/toolchain-aarch64_cortex-a53_gcc-8.4.0_musl/*' '*/staging_dir/host/lib/*'
fi
tc=$(find "$work/sdk" -maxdepth 3 -type d -name 'toolchain-aarch64_cortex-a53_gcc-8.4.0_musl' | head -n1)
export STAGING_DIR=$(dirname "$tc")
out=$work/build-a64
make -C "$here" BUILD="$out" CC="$tc/bin/aarch64-openwrt-linux-musl-gcc" AR="$tc/bin/aarch64-openwrt-linux-musl-ar" \
  OPT="-Os -pipe -mcpu=cortex-a53 -fno-caller-saves -fstack-protector" \
  EXTRA_CFLAGS="-ffile-prefix-map=$here=c" EXTRA_LDFLAGS="-static -Wl,--build-id=none" all
for f in hv-history test_history test_canon; do
  "$tc/bin/aarch64-openwrt-linux-musl-strip" --strip-all -R .comment "$out/$f"
done
"$tc/bin/aarch64-openwrt-linux-musl-readelf" -h "$out/hv-history" | grep -E 'Class|Machine|Type'
(cd "$out" && sha256sum hv-history test_history test_canon > SHA256SUMS && cat SHA256SUMS)
