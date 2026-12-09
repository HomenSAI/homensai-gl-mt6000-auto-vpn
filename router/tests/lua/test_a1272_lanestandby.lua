-- a12-72 (stand 71e, 23.11.2026, lane 676 'Ukraine'). Twin of tests/test_a1272_lanestandby.py: the shared hand-written cases (a1272_lanes_cases.json).
-- 1. the lane member that does NOT carry the lane is repaired inside its own tunnel by the carrying member's rules (decide_repair standby);
-- 2. the `alive` of a WireGuard candidate is a ping, never a handshake: it never skips the probe (`verified`); only `proven` does.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local D=require('lane_dispatch')
local A=require('lane_apply')
local NULL=canon.null
local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local DATA=canon.decode(read_file(t.here..'/../a1272_lanes_cases.json'))
local function enc(v) return canon.encode(v==nil and NULL or v) end

local function run(c)
  local memories=(c.memories~=NULL and next(c.memories)~=nil) and c.memories or nil
  local contexts=(c.contexts~=NULL and next(c.contexts)~=nil) and c.contexts or nil
  return D.decide_all(c.view,c.settings,c.ctx,c.now,memories,contexts)
end
local function find(prefix)
  for _,c in ipairs(DATA.cases) do if string.sub(c.name,1,#prefix)==prefix then return c end end
  error('no case '..prefix)
end
local function decision(c,dispatch)
  for _,d in ipairs(dispatch.decisions) do if d.lane_id==c.expect.decision.lane_id then return d end end
end

t.test('a12-72: the shared decision cases (standby member repair, WireGuard alive is a ping)',function()
  t.truthy(#DATA.cases>=20,'cases')
  for _,c in ipairs(DATA.cases) do
    local dispatch,keep=run(c)
    local got=decision(c,dispatch)
    t.truthy(got~=nil,c.name..': decision of lane '..tostring(c.expect.decision.lane_id))
    for k,v in pairs(c.expect.decision) do t.eq(enc(got[k]),enc(v),c.name..': '..k) end
    if c.expect.no_member then t.eq(got.member,nil,c.name..': no member') end
    t.eq(dispatch.primary.lane_id,c.expect.primary_lane,c.name..' (primary)')
    if c.expect.decision.execute==true then t.eq(dispatch.primary.execute,true,c.name..' (primary executes)') end
    if c.expect.memory_keys~=nil then
      local have={}
      for k in pairs(keep) do if string.sub(k,1,7)=='repair:' then have[#have+1]=k end end
      table.sort(have)
      local want={};for _,k in ipairs(c.expect.memory_keys) do want[#want+1]=k end
      table.sort(want)
      t.eq(table.concat(have,','),table.concat(want,','),c.name..' (memory keys)')
    end
  end
end)

t.test('a12-72: stand 71e - the dead OpenVPN member is moved inside its own tunnel; the request names tunnel 9231',function()
  local c=find('standby OpenVPN member down 30 s')
  local dispatch=run(c)
  local d=decision(c,dispatch)
  t.eq({d.tunnel_id,d.from,d.to,d.member,d.execute},{9231,'9231_1','9231_2','standby',true})
  local row=A.request(dispatch.primary,c.now)
  t.eq({row.tunnel_id,row.reason,row.action,row.from,row.to},{9231,'repair','server','9231_1','9231_2'})
  t.truthy(A.is_repair(row))
end)

t.test('a12-72: a lane of one protocol has no standby; the standby memory is not kept while healthy',function()
  local c=find('WireGuard candidates alive by ping only')
  local d=D.decide_repair(c.view,c.settings,c.ctx,c.now,nil,676,true)
  t.eq({d.action,d.reason,d.member},{'none','healthy','standby'})
  local c2=find('both members healthy')
  local _,keep=run(c2)
  t.eq(keep['repair:676:standby'],nil)
end)

t.test('a12-72: WireGuard alive by ping is never verified, proven is; OpenVPN never',function()
  t.eq(decision(find('WireGuard candidates alive by ping only'),(run(find('WireGuard candidates alive by ping only')))).verified,false)
  local p=find('a WireGuard server with a real handshake proof')
  t.eq(decision(p,(run(p))).verified,true)
  local o=find('a handshake proof of an OLD round')
  t.eq(decision(o,(run(o))).verified,false)
  local v=find('an OpenVPN move has no probe session')
  t.eq(decision(v,(run(v))).verified,false)
end)

t.run()
