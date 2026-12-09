#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-73 (owner 24.11 15:05): the experiment «всё выкл -> по одному» of the stop module ov_stops on the real-kernel lab.
# Runs the owner's scenario m73-owner-walk (10 WG + 10 OpenVPN blocked one after another -> kill switch -> return) once per variant:
#   default (every rule at its default), off (stops.master=off: every non-safety rule off), only:<rule> (master off + that one rule on)
# for every switchable rule of ov_stops (python3 ov_stops.py --switchable). The rules are toggled through the module SETTINGS
# (settings.json 'stops'), never by a code edit - the same variants can be replayed on the MT3000 by writing the same setting.
# The safety rules (Kill Switch, no leak, plan lock, restore rollback, gate) stay on in every run (ov_stops never switches them off).
#   router/ownvpn/tests/kernel/stops_matrix.sh <out dir> [py|lua] [parallel] [variant ...]
# Each variant writes <out>/<variant>/<impl>-<time>.json; then stops_matrix.py <out> prints the results table (Markdown).
# Uses run_kernel.sh (docker --init, --network none, NET_ADMIN only in the container); LAB_IMAGE and the gl21 profile as there.
set -eu
out=${1:?out dir}
impl=${2:-py}
par=${3:-3}
shift 3 2>/dev/null || shift $#
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../../.." && pwd)
mkdir -p "$out"
if [ $# -gt 0 ]; then
  variants="$*"
else
  variants="default off"
  for r in $(python3 "$repo/router/files/usr/lib/homensai-ov/py/ov_stops.py" --switchable 2>/dev/null \
             || python "$repo/router/files/usr/lib/homensai-ov/py/ov_stops.py" --switchable); do
    variants="$variants only:$(echo "$r" | tr -d '\r')"
  done
fi
echo "$variants" | tr ' ' '\n' > "$out/variants.txt"
git -C "$repo" rev-parse HEAD > "$out/head.txt" 2>/dev/null || true
run_one() {
  v=$1
  d="$out/$(echo "$v" | tr ':' '_')"
  mkdir -p "$d"
  sh "$here/run_kernel.sh" "$impl" "$d" --profile gl21 --only m73-owner-walk --stops "$v" > "$d/console.txt" 2>&1 || true
  echo "done $v: $(tail -1 "$d/console.txt")"
}
n=0
for v in $variants; do
  run_one "$v" &
  n=$((n + 1))
  if [ "$n" -ge "$par" ]; then wait; n=0; fi
done
wait
python3 "$here/stops_matrix.py" "$out" 2>/dev/null || python "$here/stops_matrix.py" "$out"
