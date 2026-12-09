-- Fix 09.11.2026 (MT3000 2.1.0-alpha11): an owner Stop on the reserve under recovery_return_policy hold_reserve left the pair
-- session HELD for ever. hold_reserve is a rule of the RUNNING automation: finish_committed(..., owner_stop) of the cleanup
-- of a session the owner stopped returns as under healthy_primary (to a primary proven ready); a primary not ready holds
-- (K8). Shared cases tests/stop_hold_reserve_cases.json (hold_reason), Python twin tests/test_stop_hold_reserve.py (it also
-- runs the scenarios on both supervisors).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local T=require('transaction')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../stop_hold_reserve_cases.json'))
local function none(v) return v==nil or v==canon.null end

-- a real COMMITTED pair journal (as test_rescue_stable / test_auto_transaction)
local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  return value
end

t.test('hold_reason: the shared cases through finish_committed of a pair journal',function()
  for _,case in ipairs(CASES.hold_reason) do
    local env=t.env()
    local value=committed(env)
    t.eq(require('pair').policy.metadata(value)~=nil,true,case.name..': a pair journal')
    env.backend.settings.recovery_return_policy=case.policy
    env.backend.recovery_ready=function() return case.ready end
    local rolled=0
    local rollback=require('rollback');local real=rollback.rollback
    rollback.rollback=function() rolled=rolled+1 end
    local ok,returned=pcall(T.finish_committed,env,value,case.reason,nil,nil,case.owner_stop)
    rollback.rollback=real
    if not ok then error(returned,0) end
    if none(case.expect) then
      t.eq({returned,rolled},{true,1},case.name)
    else
      t.eq({returned,rolled,value.phase,value.reason},{false,0,'HELD-ON-RESERVE',case.expect},case.name)
    end
  end
end)

t.test('owner_stop: the Stop request or a Stop latch newer than the last Start; an unreadable latch is no Stop',function()
  local env=t.env()
  t.eq(pair.owner_stop(env,canon.object({}),string.rep('f',32)),true)
  local real=pair.owner_stopped
  pair.owner_stopped=function() return true end
  t.eq(pair.owner_stop(env,canon.object({})),true)
  pair.owner_stopped=function() return false end
  t.eq(pair.owner_stop(env,canon.object({})),false)
  pair.owner_stopped=function() error('flash',0) end
  t.eq(pair.owner_stop(env,canon.object({})),false)
  pair.owner_stopped=real
end)

t.test('the legacy single-switch journal: hold_reserve pins a working reserve, not after the owner Stop',function()
  local env=t.env()
  local value=committed(env);value.pair_transition=nil
  env.backend.settings.recovery_return_policy='hold_reserve'
  env.backend.recovery_ready=function() return true end
  env.backend.health=function() return true end
  local rolled=0
  local rollback=require('rollback');local real=rollback.rollback
  rollback.rollback=function() rolled=rolled+1 end
  local ok,returned=pcall(T.finish_committed,env,value,'PAIR-STOPPED')
  local ok2,returned2=pcall(T.finish_committed,env,value,'PAIR-STOPPED',nil,nil,true)
  rollback.rollback=real
  if not ok then error(returned,0) end
  if not ok2 then error(returned2,0) end
  t.eq({returned,returned2,rolled},{false,true,1})
end)

t.run()
