-- R31 plain Linux/OpenWrt mode: the Lua twin replays tests/plain_owned_cases.json (generated from plain_owned.py by
-- tests/gen_plain_owned_cases.py). Developed and verified only in emulation.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local PL=require('plain_lanes')
local PO=require('plain_owned')
local R=dofile(t.here..'/plain_replay.lua')
local CASES=R.load(t.here..'/../plain_owned_cases.json')

t.test('plain_owned: every shared case',function() R.replay(CASES,{PL=PL,PO=PO},'PO',{pick=true}) end)
t.test('plain_owned: off by default, never on GL firmware',function()
  t.eq(PO.gate('plain-openwrt',{}),'PLAIN-OWNED-OFF')
  t.eq(PO.gate('gl',{plain_owned=true}),'PLAIN-OWNED-GL-FIRMWARE')
end)
t.run()
