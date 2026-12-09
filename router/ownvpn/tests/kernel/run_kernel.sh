#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Own VPN module, stage Ф1: run the real-kernel suite for one twin in a throw-away container.
#   router/ownvpn/tests/kernel/run_kernel.sh <py|lua> <out dir> [--only a,b] [--profile gl21]
# a72c: --profile gl21 = the view of the stock GL 21.02 firmware (no /dev/stdin, nftables-nojson, no nft nat/fib, iptables-legacy nat);
# LAB_IMAGE=<image> picks another lab image (default homensai-ownvpn-lab:local). Needs a host kernel with iptables-legacy nat (WSL2 has it).
# Owner permission 21.11.2026 #4: Docker with NET_ADMIN on this PC (and the Linux test host); everything happens inside
# the container's own network namespace (--network none), nothing touches the host network or any router.
# --init (tini): the suite kills daemons / probes; orphans are reaped, no zombies pile up in the container.
# systempaths=unconfined: /proc/sys writable INSIDE the container (ip_forward of the lab namespaces).
# The image: docker build -t homensai-ownvpn-lab:local router/ownvpn/tests/kernel
set -eu
impl=${1:?py or lua}
out=${2:?out dir}
shift 2
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../.." && pwd)
mkdir -p "$out"
src=$repo
case "$(uname -s)" in MINGW*|MSYS*) src=$(cd "$repo" && pwd -W) ; out=$(cd "$out" && pwd -W) ;; esac
MSYS_NO_PATHCONV=1 docker run --init --rm --pull=never --network none --cap-add NET_ADMIN --cap-add SYS_ADMIN \
  --security-opt systempaths=unconfined \
  -e LUA_INIT=@/work/router/ownvpn/tests/lua/strict_fmt_init.lua \
  --mount "type=bind,source=$src,target=/work,readonly" --mount "type=bind,source=$out,target=/lab/out" \
  --workdir /work "${LAB_IMAGE:-homensai-ownvpn-lab:local}" \
  python3 router/ownvpn/tests/kernel/kernel_suite.py --impl "$impl" --out "/lab/out/$impl-$(date +%Y%m%dT%H%M%S).json" "$@"
