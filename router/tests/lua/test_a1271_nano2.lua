-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-71 Nano review (private/fix-a1270/NANO-REVIEW-71b.ru.md, part 2, MEDIUM): since c307098d only the FIRST attestation of rollback() tolerated GL's busy
-- worker (attest_policy tolerate_busy, with the direct write plannable). live_rescue, hold_fallback and identity_close still called attest_policy() strictly,
-- so after a power cut with GL busy they refused again and again (ROLLBACK-GIVEN-UP until GL went quiet). Now they attest through the same restore_attest.
-- Safety as before: the kernel graph is read and compared the same way, the VPN-only guard is untouched.
-- Lua twin of tests/test_a1271_nano2.py; shared cases: boot_restore_cases.json (rescue_busy).
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
local t=dofile(here..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local R=require('rollback')
local durable=require('durable')

local function cases()
  local f=assert(io.open(here..'/../boot_restore_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text).rescue_busy
end
local function arr(list) local o={};for i,x in ipairs(list) do o[i]=x end;return canon.array(o) end
local function quiet() local log=durable.log;durable.log=function() end;return function() durable.log=log end end

-- a router whose GL worker may stay busy: the strict attestation stops at the diagnostic, the tolerant one goes on to the kernel checks;
-- ready: the direct write of the pair is plannable (setting on)
local function rescue_env(ready,busy)
  local env=t.env()
  local B=env.backend
  B.switch_nowait_enabled=function() return ready==true end
  B.fast_ready=function(lanes) return lanes==true,(lanes==true) and nil or 'FAST-RULES' end
  local real_apply=B.apply
  B.apply=function(write)
    real_apply(write)
    B.fast_path={used=B.fast_lanes==true,changed=true,lanes=3}
  end
  B.apply_lanes=function(write,lanes)
    local previous=B.fast_lanes
    B.fast_lanes=lanes==true
    local ok,err=pcall(B.apply,write)
    B.fast_lanes=previous==true
    if not ok then error(err,0) end
  end
  local real_attest=B.attest_policy
  B.kinds={}
  B.attest_policy=function(sel,tolerate)
    B.kinds[#B.kinds+1]=tolerate==true and 'tolerant' or 'strict'
    if busy and sel==nil and tolerate~=true then
      return canon.object({verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED',site='diag:VENDOR-WORKER-BUSY'})
    end
    return real_attest(sel)
  end
  return env
end

local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=arr({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED','the failover commits')
  return j
end
local function interrupted_forward(env)
  local j=committed(env)
  j.phase='APPLYING';j.confirmed=nil;j.failure_code='COMMAND-FAILED';j.rollback_failures=2;j.rtp_dispatched=true
  T.journal_write(env,j)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r1','r2'}  -- the dispatch never moved the kernel: still on the dead primary
  return t.journal(env)
end
local function held(env)
  local j=committed(env)
  j.phase='HELD-ON-RESERVE';j.reason='SOURCE-NOT-VERIFIED';j.reserve_healthy=false
  T.journal_write(env,j)
  return t.journal(env)
end

local function run_case(case)
  local env=rescue_env(case.ready,case.busy)
  local result
  if case.path=='live_rescue' then
    local j=interrupted_forward(env)
    env.backend.health_of[j.source]=false
    env.backend.kinds={}  -- only the attestations of the path itself
    result=R.live_rescue(env,j)
  elseif case.path=='hold_fallback' then
    local j=held(env)
    env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
    env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
    env.backend.kinds={}
    local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
    if role==nil then result={canon.null,closed} else result={role,closed} end
  else
    local j=interrupted_forward(env)
    env.backend.hash=string.rep('cd',32)
    env.backend.health_of[j.source]=true
    env.backend.kinds={}
    pcall(R.rollback,env,j,'SUPERVISOR-RECOVERY')
    result=t.journal(env).phase=='ROLLED-BACK'
  end
  return env,result
end

t.test('shared cases: the rescue paths tolerate a busy GL when the direct write is plannable (Nano 71b)',function()
  local restore=quiet()
  local list=cases()
  t.truthy(#list>=9)
  for _,case in ipairs(list) do
    local env,result=run_case(case)
    local e=case.expect
    local want=e.result
    if type(want)=='table' then want={want[1],want[2]} end
    t.eq(result,want,case.name)
    t.eq(t.journal(env).phase,e.phase,case.name)
    t.truthy(#env.backend.kinds>0,case.name..': the path attests')
    for i,kind in ipairs(env.backend.kinds) do t.eq(kind,e.attests,case.name..' attestation '..i) end
  end
  restore()
end)

t.test('Nano 71b X1: after our own move GL busy is tolerated only when the direct write was used',function()
  local restore=quiet()
  local env=rescue_env(true,true)
  local j=interrupted_forward(env)
  env.backend.health_of[j.source]=false
  local apply=env.backend.apply
  env.backend.apply=function(write) apply(write);env.backend.fast_path={used=false,changed=true} end  -- the move fell back to the vendor rebuild
  env.backend.kinds={}
  t.eq(R.live_rescue(env,j),false)
  t.eq(env.backend.kinds,{'tolerant','strict'})
  t.eq(t.journal(env).phase,'APPLYING')
  restore()
end)

t.test('Nano 71b X2: identity_close does not close the journal when the order changed during the attestation',function()
  local restore=quiet()
  local env=rescue_env(true,true)
  local j=interrupted_forward(env)
  env.backend.hash=string.rep('cd',32);env.backend.health_of[j.source]=true
  local attest=env.backend.attest_policy
  env.backend.attest_policy=function(sel,tol) local proof=attest(sel,tol);env.backend.hash=string.rep('ef',32);return proof end
  t.code('POLICY-IDENTITY-CHANGED',R.rollback,env,j,'SUPERVISOR-RECOVERY')
  t.eq(t.journal(env).phase,'APPLYING')
  restore()
end)

t.test('Nano 71b (round 2): hold_fallback without a move refuses when the policy changed after the proof',function()
  local restore=quiet()
  local env=rescue_env(true,true)
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  env.backend.health_of[j.source]=false;env.backend.health_of[j.target]=true  -- the reserve carries and passes: no move
  local health=env.backend.health
  env.backend.health=function(id) local r=health(id);env.backend.hash=string.rep('ef',32);return r end  -- GL rewrites during the probe
  local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
  t.eq(role,nil);t.eq(closed,false)
  t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
  restore()
end)

t.test('restore_ready never raises: an error is "not plannable"',function()
  local env=t.env()
  env.backend.switch_nowait_enabled=function() error('boom') end
  t.eq(R.restore_ready(env,t.journal(env) or canon.object({})),false)
  local saved=R.direct_ready
  R.direct_ready=function() return true end
  t.eq(R.restore_ready(env,canon.object({})),true)
  R.direct_ready=function() return 'yes' end
  t.eq(R.restore_ready(env,canon.object({})),false)
  R.direct_ready=saved
end)

t.test('lane walk pacing (Nano 71b part 5): a rejected server is skipped for exactly REJECT_HOLD s, the first expiry is the next try',function()
  local S=require('server_pick')
  t.eq(S.REJECT_HOLD,1800)
  local state=canon.decode('{"rejected":{"676:10004_2056":1000.0,"676:10004_2057":1500.0}}')
  local function list(x) return table.concat(x,',') end
  t.eq(list(S.rejected(state,676,1000+1799)),'10004_2056,10004_2057')
  t.eq(list(S.rejected(state,676,1000+1800)),'10004_2057')
  t.eq(list(S.rejected(state,676,1500+1800)),'')
  t.eq(list(S.rejected(state,677,1000)),'')
end)

t.run()
