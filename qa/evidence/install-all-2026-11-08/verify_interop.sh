set -u
cd /w
V="sh router-test-kit/pc-verify-usign.sh"
echo "== tools: $(command -v signify-openbsd openssl python3 | tr '\n' ' ')"; openssl version
echo "== picked: $($V --tool)"
# real signify verifies the pyusign signature directly
signify-openbsd -V -p test.pub -x msg.bin.sig -m msg.bin; echo "signify-openbsd direct rc=$?"
signify-openbsd -V -p test.pub -x msg.bin.sig -m msg.bad; echo "signify-openbsd tampered rc=$? (want 1)"
# signify signs, pyusign verifies (reverse direction)
signify-openbsd -G -n -p s.pub -s s.sec -c "signify key" >/dev/null && signify-openbsd -S -s s.sec -m msg.bin -x msg.s.sig && cat s.pub msg.s.sig
python3 -I -B scripts/signing/pyusign.py -V -m msg.bin -x msg.s.sig -p s.pub; echo "pyusign verifies signify sig rc=$?"
for t in signify-openbsd openssl python3; do
  mkdir -p /tmp/only-$t; ln -sf "$(command -v $t)" /tmp/only-$t/$t
  for b in sh sed tr od dd wc mktemp rm cat base64 dirname basename printf; do p=$(command -v $b) && ln -sf "$p" /tmp/only-$t/$b; done
  echo "-- only $t: picked=$(PATH=/tmp/only-$t $V --tool)"
  PATH=/tmp/only-$t $V msg.bin msg.bin.sig test.pub; echo "   good rc=$? (want 0)"
  PATH=/tmp/only-$t $V msg.bad msg.bin.sig test.pub; echo "   tampered rc=$? (want 1)"
  PATH=/tmp/only-$t $V msg.bin msg.s.sig test.pub; echo "   wrong key rc=$? (want 1)"
  PATH=/tmp/only-$t $V msg.bin msg.s.sig s.pub; echo "   signify-made sig rc=$? (want 0)"
done
mkdir -p /tmp/none; for b in sh sed tr od dd wc mktemp rm cat base64 dirname basename; do ln -sf "$(command -v $b)" /tmp/none/$b; done
PATH=/tmp/none $V msg.bin msg.bin.sig test.pub; echo "no tool rc=$? (want 2)"
printf 'untrusted comment: x\nnot*base64\n' > junk.sig; $V msg.bin junk.sig test.pub; echo "junk rc=$? (want 3)"
