-- a12-71 (owner 23.11.2026, golden rule: first EVERY server inside the lane's channel, only then another channel/protocol; stand -70
-- block B4). Twin of tests/test_a1271_lanes_repair.py: the shared hand-written cases (a1271_lanes_cases.json) and the pair-level moves.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local D=require('lane_dispatch')
local A=require('lane_apply')
local pair=require('pair')
local NULL=canon.null
local L=dofile(t.here..'/lanes_world.lua')(t)
local world=L.world
local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local DATA=canon.decode(read_file(t.here..'/../a1271_lanes_cases.json'))
local function enc(v) return canon.encode(v==nil and NULL or v) end

t.test('a12-71: the shared decision cases (every server in turn, the second stage, OpenVPN data-silent, stale lanes_auto)',function()
  t.truthy(#DATA.cases>=12,'cases')
  for _,c in ipairs(DATA.cases) do
    local memories=(c.memories~=NULL and next(c.memories)~=nil) and c.memories or nil
    local dispatch=D.decide_all(c.view,c.settings,c.ctx,c.now,memories)
    local want=c.expect.decision
    local got=nil
    for _,d in ipairs(dispatch.decisions) do if d.lane_id==want.lane_id then got=d;break end end
    t.truthy(got~=nil,c.name..': decision of lane '..tostring(want.lane_id))
    for k,v in pairs(want) do t.eq(enc(got[k]),enc(v),c.name..': '..k) end
    t.eq(dispatch.primary.lane_id,c.expect.primary_lane,c.name..' (primary)')
    t.eq(enc(dispatch.stale),enc(c.expect.stale),c.name..' (stale)')
    if want.execute==true then t.eq(dispatch.primary.execute,true,c.name..' (primary executes)') end
  end
end)
t.test('a12-71: repair_context names the newest failed move; the request carries verified',function()
  for _,c in ipairs(DATA.context) do
    local got=D.repair_context(c.picked,c.state,c.now)
    for tid,keys in pairs(c.expect) do for k,v in pairs(keys) do t.eq(enc(got[tid][k]),enc(v),c.name) end end
  end
  local c=DATA.cases[1]
  local dispatch=D.decide_all(c.view,c.settings,c.ctx,c.now,c.memories)
  local row=A.request(dispatch.primary,c.now)
  t.eq({row.reason,row.to,row.verified},{'repair','676_3',false})  -- a12-72: a ping answer is no handshake proof
end)

local REPAIR=canon.object({lanes='1',lanes_auto=''})
local function repair_row(W,verified)
  local row=canon.object({lane_id=6010,action='server',tunnel_id=6010,to_tunnel_id=NULL,from='10004_101',to='10004_999',reason='repair'})
  if verified then row.verified=true end
  W.hand_off_row(row)
end
t.test('a12-71: a verified WireGuard server is applied without a probe; an unverified one is probed',function()
  local env,W,state=world({journal='rolled-back'})
  repair_row(W,true)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(#(W.probes or {}),0,'no probe')
  t.eq({W.record().phase,W.R.net.wgclient2.config},{'VERIFYING','peer_999'})
  local env2,W2,state2=world({journal='rolled-back'})
  repair_row(W2,false)
  t.eq(pair.lane_start(env2,state2,REPAIR,env2.revision,W2.journal),true)
  t.eq(#(W2.probes or {}),1,'probed')
end)
t.test('a12-71: a failed move is remembered (rejected, counted) so the next server goes next',function()
  local env,W,state=world({journal='rolled-back'})
  W.fail_argv='uci commit network'
  repair_row(W,false)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.truthy(W.record().phase~='VERIFYING','not verifying')
  local st=canon.decode(W.files[env.runtime..'/server-pick-state.json'])
  t.truthy(st.rejected['6010:10004_999']~=nil,'rejected')
  t.eq(#((st.changes or {})['6010'] or {}),0,'a12-71 nolimit: the repair of a failed lane is not counted')
end)

t.run()
