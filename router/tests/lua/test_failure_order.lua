-- a12-71 (owner 22.11.2026 21:00, private/fix-a1270/LOGIC-71.ru.md): the failed server of the carrying channel is changed inside the
-- channel first; E3: the live data-plane verdict is never held back by a waiting blocker. Python twin: tests/test_failure_order.py over
-- the same failure_order_cases.json (the job cases of the carrying hand-off are in server_pick_cases.json, run by test_server_pick.lua).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local CM=require('channel_model')
local S=require('server_pick')
local pair=require('pair')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../failure_order_cases.json'))
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end
local function copy(tbl) local o={};for k,v in pairs(tbl) do o[k]=plain(v) end;return o end

t.test('options and the decision matrix (shared cases)',function()
  for _,c in ipairs(CASES.options) do
    local s=copy(c.settings)
    t.eq(CM.server_first_on(s),c.on,c.name);t.eq(CM.server_first_wait(s),c.wait,c.name)
  end
  for _,c in ipairs(CASES.decide) do
    local ctx=copy(c.ctx)
    t.eq(CM.server_first_decide(ctx),c.expect,c.name)
  end
end)

t.test('plane_dead_target on the A1-2 row of the stand (shared cases)',function()
  for _,c in ipairs(CASES.plane) do
    t.eq(CM.plane_dead_target(c.row,c.target,copy(c.settings),canon.number(c.now),plain(c.source),c.samples,plain(c.max_age),nil,nil,plain(c.wan_ok)),c.expect,c.name)
  end
end)

t.test('Nano p71c: plane_dead_target without the evidence (no samples, no max_age) is no verdict',function()
  local c=CASES.plane[1]
  t.eq(CM.plane_dead_target(c.row,c.target,copy(c.settings),canon.number(c.now),plain(c.source),c.samples,plain(c.max_age)),true)
  t.eq(CM.plane_dead_target(c.row,c.target,copy(c.settings),canon.number(c.now),plain(c.source)),false)
end)

t.test('first_evidence, gate and role_of for the carrying tunnel, rebind of the carrying reserve (shared cases)',function()
  for _,c in ipairs(CASES.evidence) do t.eq(S.first_evidence(c.text,c.interface,canon.number(c.now)),c.expect,c.name) end
  for _,c in ipairs(CASES.gate) do
    local ctx=copy(c.ctx)
    t.eq(S.gate(ctx),plain(c.gate),c.name);t.eq(S.role_of(ctx),plain(c.role),c.name)
  end
  for _,c in ipairs(CASES.rebind) do
    local ok,state,journal=pcall(S.rebind,c.state,c.journal,c.order,plain(c.hash),plain(c.target_id),plain(c.role),true)
    t.truthy(ok,c.name..': '..tostring(state))
    t.eq(canon.encode(state),canon.encode(c.expect.state),c.name)
    t.eq(canon.encode(journal==nil and NULL or journal),canon.encode(c.expect.journal),c.name)
  end
end)

t.test('gap_broken: the verdict breaks the gap, 30 s of waiting blockers too, a hard blocker restarts the run',function()
  local logs={}
  local dl=require('durable');local old=dl.log;dl.log=function(line) logs[#logs+1]=line end
  local dead=CASES.plane[1]
  local env={run={wall=function() return 0 end},runtime='/nonexistent'}
  local journal={target=dead.row.target}
  -- the plane row is read from the runtime file: write it where the harness reads it
  local ctl=require('auto_control')
  local saved=ctl.read_json_safe
  local row=dead.row
  local samples=dead.samples
  local wan='wan'
  env.server_io={wan=function() return wan end}
  -- the plane row and the monitor's status (the samples: a fresh failed probe of the reserve) come from the runtime files
  ctl.read_json_safe=function(_,path) if tostring(path):find('status.json',1,true) then return canon.object({samples=samples}) end;return row end
  local s={dataplane_verdict='1'}
  pair.GAP_STARVE={}
  t.eq(pair.gap_broken(env,s,journal,{'VENDOR-WORKER-BUSY'},canon.number(dead.now)),true,'the verdict breaks the gap at once')
  -- Nano p71c: like plane_failed - no uplink (both channels silent) or no failed probe of the reserve: no verdict, the gap is held
  pair.GAP_STARVE={};wan=nil
  t.eq(pair.gap_broken(env,s,journal,{'VENDOR-WORKER-BUSY'},canon.number(dead.now)),false,'no uplink: a WAN outage never counts')
  wan='wan';samples=canon.array({})
  pair.GAP_STARVE={}
  t.eq(pair.gap_broken(env,s,journal,{'VENDOR-WORKER-BUSY'},canon.number(dead.now)),false,'no failed probe of the reserve')
  local rj=canon.object({target=dead.row.target,source=dead.row.id})
  t.eq(pair.reserve_dead(env,s,rj,canon.number(dead.now),dead.samples),true,'samples given')
  t.eq(pair.reserve_dead(env,s,rj,canon.number(dead.now),canon.array({})),false)
  t.eq(pair.reserve_dead(env,{},rj,canon.number(dead.now),dead.samples),false,'option off')
  samples=dead.samples
  pair.GAP_STARVE={};row=canon.object({})
  t.eq(pair.gap_broken(env,s,journal,{'PROFILE-IDENTITY-CHANGED'},100),false,'no verdict, the first pass')
  t.eq(pair.gap_broken(env,s,journal,{'PROFILE-IDENTITY-CHANGED','VENDOR-WORKER-BUSY'},129),false,'29 s')
  t.eq(pair.gap_broken(env,s,journal,{'VENDOR-WORKER-BUSY'},130),true,'30 s of waiting blockers never hold a committed decision')
  pair.GAP_STARVE={}
  t.eq(pair.gap_broken(env,{},journal,{'VENDOR-WORKER-BUSY'},100),false)
  t.eq(pair.gap_broken(env,{},journal,{'KERNEL-POLICY-UNVERIFIED'},131),false,'a hard blocker restarts the run')
  t.eq(pair.gap_broken(env,{},journal,{'VENDOR-WORKER-BUSY'},132),false)
  t.eq(pair.gap_broken(env,{},journal,{},500),false)
  ctl.read_json_safe=saved;dl.log=old
  local found=false;for _,l in ipairs(logs) do if l:find('^PAIR%-GAP%-BROKEN') then found=true end end
  t.truthy(found,'PAIR-GAP-BROKEN is logged')
end)

t.run()
