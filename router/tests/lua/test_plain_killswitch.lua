-- R31 plain Linux/OpenWrt lanes: the Lua twin replays tests/plain_killswitch_cases.json (generated from plain_killswitch.py
-- by tests/gen_plain_killswitch_cases.py). Developed and verified only in emulation.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local PL=require('plain_lanes')
local KS=require('plain_killswitch')
local R=dofile(t.here..'/plain_replay.lua')
local CASES=R.load(t.here..'/../plain_killswitch_cases.json')

t.test('plain_killswitch: every shared case',function() R.replay(CASES,{PL=PL,KS=KS},'KS') end)
t.test('plain_killswitch: the KS file never sets a mark, the SEL file never adds the table',function()
  local d=CASES.models.m1
  local m=assert(PL.build(d.lanes,d.servers,d.ctx))
  t.truthy(not string.find(KS.render_ks(m),'mark set',1,true),'KS sets a mark')
  t.truthy(not string.find(KS.render_sel(m),'add table',1,true),'SEL adds the table')
end)
t.run()
