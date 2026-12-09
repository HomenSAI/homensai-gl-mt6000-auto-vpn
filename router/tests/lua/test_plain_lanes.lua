-- R31 plain Linux/OpenWrt lanes: the Lua twin replays tests/plain_lanes_cases.json (generated from plain_lanes.py by
-- tests/gen_plain_lanes_cases.py). Developed and verified only in emulation.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local PL=require('plain_lanes')
local R=dofile(t.here..'/plain_replay.lua')
local CASES=R.load(t.here..'/../plain_lanes_cases.json')

t.test('plain_lanes: every shared case',function() R.replay(CASES,{PL=PL},'PL') end)
t.test('plain_lanes: marks keep out of bit 31 and the low 16 bits',function()
  for n=1,32 do t.truthy(PL.lane_mark_ok(PL.lane_mark(n)),'lane '..n) end
  for k=1,127 do t.truthy(PL.chan_mark_ok(PL.chan_mark(k)),'chan '..k) end
  t.eq(PL.hex8(PL.chan_mark(127)),'0x7f000000')
end)
t.run()
