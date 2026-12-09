# a12-29 integration check: the real capability probes (Python and Lua twins) against a REAL busybox build, not fakes.
# docker create busybox:1.36.1-musl; docker cp ID:/bin/busybox SCRATCH/busybox; then (Git Bash: MSYS_NO_PATHCONV=1)
#   docker run --rm --network none -v WORKTREE:/src:ro -v SCRATCH:/scratch:ro homensai-vpn-python39:night bash /src/router/tests/bench/busybox_capabilities.sh
# Expected for busybox 1.36.1: nslookup_port=port_eq (-p is refused there), timeout=plain, both twins write the same JSON file.
set -e
cp -r /src /tmp/w
mkdir -p /bbbin /bb
cp /scratch/busybox /bbbin/busybox; chmod +x /bbbin/busybox
/bbbin/busybox --install -s /bb
ln -s /bbbin/busybox /bb/busybox
echo "== applets"; /bbbin/busybox | head -1
echo "== Python probe (PATH=/bb)"
cd /tmp/w/router/files/usr/lib/homensai-vpn
PY=$(command -v python3)
HOMENSAI_RUNTIME=/tmp/rt1 PATH=/bb $PY capabilities.py probe
cat /tmp/rt1/capabilities.json
echo "== raw nslookup behaviour"
PATH=/bb sh -c 'nslookup -p 9 x.test 127.0.0.1 2>&1 | head -3; echo ---; nslookup x.test 127.0.0.1:9 2>&1 | head -3; echo ---; timeout 1 true; echo rc=$?; timeout -t 1 true; echo rc=$?'
echo "== Lua probe (PATH=/bb)"
LUA=$(command -v lua5.1)
cat > /tmp/probe.lua <<'LUAEOF'
package.path='/tmp/w/router/files/usr/lib/homensai-vpn/lua/?.lua;/tmp/w/router/tests/lua/stubs/?.lua;'..package.path
local caps=require('capabilities')
local own=require('own_carry')
local c=caps.ensure('/tmp/rt2',own.exec,nil,true)
for _,l in ipairs(caps.lines(c)) do print(l) end
LUAEOF
PATH=/bb $LUA /tmp/probe.lua
cmp /tmp/rt1/capabilities.json /tmp/rt2/capabilities.json && echo "JSON FILES IDENTICAL"
