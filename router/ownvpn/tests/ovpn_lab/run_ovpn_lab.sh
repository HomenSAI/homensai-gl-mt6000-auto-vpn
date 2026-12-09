#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Own VPN module, stage G lab: the real openvpn 2.5 binary with the ov_ovpn argv against a local server in a netns.
#   router/ownvpn/tests/ovpn_lab/run_ovpn_lab.sh <out dir>
# Owner permission 21.11.2026 #4: Docker with NET_ADMIN on this PC (and the Linux test host); everything happens inside
# the container's own network namespace (--network none). Fictitious credentials, a throw-away PKI, no provider.
# The image homensai-ovpn-lab:local (Debian 11: openvpn 2.5.1, python3, lua5.1 + cjson, iproute2).
set -eu
out=${1:?out dir}
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../.." && pwd)
mkdir -p "$out"
src=$repo
case "$(uname -s)" in MINGW*|MSYS*) src=$(cd "$repo" && pwd -W) ; out=$(cd "$out" && pwd -W) ;; esac
MSYS_NO_PATHCONV=1 docker run --rm --pull=never --network none --cap-add NET_ADMIN --cap-add SYS_ADMIN \
  --device /dev/net/tun --security-opt systempaths=unconfined \
  --mount "type=bind,source=$src,target=/work,readonly" --mount "type=bind,source=$out,target=/lab/out" \
  --workdir /work --entrypoint python3 homensai-ovpn-lab:local \
  router/ownvpn/tests/ovpn_lab/ovpn_lab.py --out "/lab/out/ovpn-$(date +%Y%m%dT%H%M%S).json"
