-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-71 (B2, MT3000 22.11.2026 stand -70 with 3 lanes, private/fix-a1270/test70-B, private/fix-a1270/MULTI-71.ru.md): the restore of a pair
-- (rollback RESERVE-FAILED-PRIMARY-VERIFIED) took the stock rtp2.sh behind a 60 s vendor_settled wait (the two-tunnel fast path refuses a lane
-- layout), COMMAND-FAILED -> SUPERVISOR-EXIT-RECOVERY -> KERNEL-POLICY-UNVERIFIED x2 -> ROLLBACK-GIVEN-UP, LAN dead 4-7 min (3 of 3).
-- Lua twin of tests/test_a1271_multi_restore.py; shared cases: switch_nowait_cases.json (restore_lanes, restore_tolerated).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local S=require('switch_nowait')
local T=require('transaction')
local rollback=require('rollback')
local recovery=require('recovery')

local function read_cases()
  local f=assert(io.open(t.here..'/../switch_nowait_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text)
end

t.test('shared cases: restore_lanes and restore_tolerated give the Python result',function()
  local c=read_cases()
  t.truthy(#c.restore_lanes>5 and #c.restore_tolerated>50)
  for i,row in ipairs(c.restore_lanes) do t.eq(S.restore_lanes(row.facts),row.expect,'restore_lanes '..i) end
  for i,row in ipairs(c.restore_tolerated) do
    local u=row.fast_used;if u==canon.null then u=nil end
    t.eq(S.restore_tolerated(row.blockers,row.has_current,u),row.expect,'restore_tolerated '..i)
  end
end)

local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  return value
end

-- the backend of a 3-lane router: the two-tunnel fast path refuses (FAST-RULES) unless fast_lanes, then the stock rtp2.sh runs
local function lane_env(opts)
  opts=opts or {}
  local env=t.env()
  local B=env.backend
  B.log={}
  B.switch_nowait_enabled=function() return opts.setting~=false end
  B.fast_ready=function(lanes) return lanes==true,(lanes==true) and nil or 'FAST-RULES' end
  local real_apply=B.apply
  B.apply=function(write)
    local lanes=B.fast_lanes==true
    B.log[#B.log+1]=lanes and 'direct' or 'rtp2'
    real_apply(write)
    B.fast_path={used=lanes,changed=true,lanes=3,reason=lanes and nil or 'FAST-RULES'}
    if opts.busy_after then B.busy=true end
    if not lanes and opts.rtp_fails then error(setmetatable({code='COMMAND-FAILED'},require('auto_control').Refused),0) end
  end
  B.apply_lanes=function(write,lanes)
    local previous=B.fast_lanes
    B.fast_lanes=lanes==true
    local ok,err=pcall(B.apply,write)
    B.fast_lanes=previous==true
    if not ok then error(err,0) end
  end
  B.diagnostic=function()
    if B.busy then return {'VENDOR-WORKER-BUSY'},B.selection end
    return {},B.selection
  end
  return env
end

t.test('B2: the rollback to the primary takes the direct write of the lane layout, never the stock rtp2.sh',function()
  local env=lane_env({rtp_fails=true,busy_after=true})
  local value=committed(env)
  env.backend.log={}
  rollback.rollback(env,value,'RESERVE-FAILED-PRIMARY-VERIFIED')
  t.eq(env.backend.log,{'direct'})
  t.eq(t.journal(env).phase,'ROLLED-BACK');t.eq(env.backend.kernel,{'r1','r2'})
  t.eq(env.backend.fast_lanes==true,false,'the lane flag never outlives the apply')
  t.eq(env.backend.guarded,true,'the kill switch is never opened')
  for _,s in ipairs(env.slept) do t.truthy(s<30,'no long settle wait: '..tostring(s)) end
end)

t.test('B2: the setting off (switch_nowait 0) keeps the stock rebuild exactly as before',function()
  local env=lane_env({setting=false})
  local value=committed(env)
  env.backend.log={}
  rollback.rollback(env,value,'RESERVE-FAILED-PRIMARY-VERIFIED')
  t.eq(env.backend.log,{'rtp2'})
end)

t.test('B2: a kernel repair (activation_reapply) never takes the lane write',function()
  local env=lane_env()
  local value=committed(env)
  value.activation_reapply=true
  env.backend.log={}
  rollback.pair_apply(env,value)
  t.eq(env.backend.log,{'rtp2'})
end)

t.test('B2: a graph the direct write cannot plan falls back to the vendor rebuild (never a LAN without a route)',function()
  local env=lane_env()
  local value=committed(env)
  local direct=env.backend.apply
  env.backend.apply=function(write)
    direct(write)
    if env.backend.fast_lanes==true then env.backend.fast_path={used=false,reason='FAST-GRAPH-SHAPE'} end
  end
  env.backend.log={}
  rollback.pair_apply(env,value)
  t.eq(env.backend.log,{'direct'})
  t.eq(env.backend.fast_path.used,false)
end)

t.test('B2: settled() does not wait SETTLE_SECONDS for a busy GL after the direct write; without it the old wait runs',function()
  local env=lane_env({busy_after=true})
  env.backend.busy=true
  local started=env.run.clock()
  local blockers=recovery.settled(env,nil,true)
  t.eq(blockers,{'VENDOR-WORKER-BUSY'});t.truthy(env.run.clock()-started<recovery.SETTLE_POLL,'returned at once')
  started=env.run.clock()
  blockers=recovery.settled(env,nil,false)
  t.truthy(env.run.clock()-started>=recovery.SETTLE_SECONDS,'the old bounded wait')
end)


-- B4: the pair lamp flashed BLOCKED 4-30 s while an own lane apply restarted a lane tunnel (stand -70): the gap lasts longer then
local pair=require('pair')
local function clone(v) return canon.decode(canon.encode(v)) end
local function gap_input(age)
  local f=assert(io.open(t.here..'/../verify_gap_cases.json','rb'));local DATA=canon.decode(f:read('*a'));f:close()
  local case
  for _,c in ipairs(DATA.cases) do if c.expect~=canon.null then case=c;break end end
  local previous=clone(DATA.base)
  if case.previous then for k,v in pairs(case.previous) do previous[k]=v end end
  if case.path then for k,v in pairs(case.path) do previous.channel_path[k]=v end end
  local roles=case.roles or canon.object({source_id=DATA.source,target_id=DATA.target})
  return previous,clone(case.blockers),canon.number(previous.channel_path.checked_at)+age,roles
end
t.test('B4: lane_gap_limit follows the lane journal (pending or ended less than 30 s ago)',function()
  t.eq(pair.lane_gap_limit(nil,100),pair.VERIFY_GAP_SECONDS)
  t.eq(pair.lane_gap_limit({phase='APPLYING',time=1},100),pair.LANE_GAP_SECONDS)
  t.eq(pair.lane_gap_limit({phase='DONE',time=80},100),pair.LANE_GAP_SECONDS)
  t.eq(pair.lane_gap_limit({phase='DONE',time=60},100),pair.VERIFY_GAP_SECONDS)
  t.eq(pair.lane_gap_limit({phase='DONE',time=200},100),pair.VERIFY_GAP_SECONDS)
  t.eq(pair.lane_gap_limit('x',100),pair.VERIFY_GAP_SECONDS)
end)
t.test('B4: the gap outlives 15 s only with the longer limit, is bounded, and never keeps a real blocker',function()
  local previous,blockers,now,roles=gap_input(40)
  t.eq(pair.verify_gap(previous,clone(blockers),now,roles),nil)
  t.eq(pair.verify_gap(previous,clone(blockers),now,roles,pair.VERIFY_GAP_SECONDS),nil)
  local got=pair.verify_gap(previous,clone(blockers),now,roles,pair.LANE_GAP_SECONDS)
  t.truthy(got~=nil);t.eq(#got.blockers,0);t.eq(got.verifying,true)
  previous,blockers,now,roles=gap_input(61)
  t.eq(pair.verify_gap(previous,clone(blockers),now,roles,pair.LANE_GAP_SECONDS),nil)
  previous,_,now,roles=gap_input(40)
  t.eq(pair.verify_gap(previous,canon.array({'KERNEL-POLICY-UNVERIFIED'}),now,roles,pair.LANE_GAP_SECONDS),nil)
end)

t.run()
