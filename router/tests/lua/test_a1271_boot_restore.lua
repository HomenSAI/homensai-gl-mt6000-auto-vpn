-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-71 (boot, MT3000 23.11.2026 stand -70, test C11-1, private/fix-a1270/BOOT-71.ru.md): after a power cut the held journal of the last run was refused
-- KERNEL-POLICY-UNVERIFIED for 13 minutes (PAIR-KERNEL-UNVERIFIED: site diag:VENDOR-WORKER-BUSY, not repairable, PAIR-STUCK-HELD) and the pair stayed on the
-- reserve: the first attestation of the restore stopped at the GL diagnostic (GL's worker busy), had no kernel fingerprint, the restore refused - although
-- the direct write was plannable. Lua twin of tests/test_a1271_boot_restore.py; shared cases: boot_restore_cases.json.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local S=require('switch_nowait')
local T=require('transaction')
local rollback=require('rollback')

t.test('shared cases: diag_foreign gives the Python result',function()
  local f=assert(io.open(t.here..'/../boot_restore_cases.json','rb'));local c=canon.decode(f:read('*a')).diag_foreign;f:close()
  t.truthy(#c>10)
  local function list(x) return table.concat(x,',') end
  for i,row in ipairs(c) do t.eq(list(S.diag_foreign(row.blockers,row.tolerate_busy)),list(row.expect),'diag_foreign '..i) end
  t.eq(list(S.diag_foreign({'VENDOR-WORKER-BUSY'})),'VENDOR-WORKER-BUSY','the default is the old strict rule')
  t.eq(list(S.diag_foreign('x')),'?')
end)

t.test('restore_attest: tolerate only when the direct write is plannable',function()
  local calls={}
  local env={backend={attest_policy=function(sel,tol) calls[#calls+1]={sel,tol};return {verified=false} end}}
  rollback.restore_attest(env,true);t.eq(calls[1][2],true)
  rollback.restore_attest(env,false);t.eq(calls[2][2],nil)
  rollback.restore_attest(env,nil);t.eq(calls[3][2],nil)
end)

local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  return value
end

-- a router whose GL worker stays busy (lane repair, a tunnel flapping): the strict attestation stops at the diagnostic, with no kernel fingerprint
local function busy_env(opts)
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
    B.fast_path={used=lanes,changed=true,lanes=3}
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
  local real_attest=B.attest_policy
  B.attests={}
  B.attest_policy=function(sel,tolerate)
    B.attests[#B.attests+1]=tolerate==true and 'tolerant' or sel~=nil and 'selected' or 'strict'
    if B.busy and sel==nil and tolerate~=true then
      return canon.object({verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED',site='diag:VENDOR-WORKER-BUSY'})
    end
    return real_attest(sel)
  end
  return env
end

t.test('C11-1: a held journal is restored through the direct write while GL stays busy (no KERNEL-POLICY-UNVERIFIED for 13 minutes)',function()
  local env=busy_env({})
  local value=committed(env)
  env.backend.busy=true
  env.backend.log={};env.backend.attests={}
  local ok,err=pcall(rollback.rollback,env,value,'SUPERVISOR-RECOVERY')
  t.truthy(ok,'the restore finishes: '..tostring(type(err)=='table' and err.code or err))
  t.eq(t.journal(env).phase,'ROLLED-BACK')
  t.eq(env.backend.log,{'direct'});t.eq(env.backend.attests[1],'tolerant')
  t.eq(env.backend.guarded,true,'the kill switch is never opened')
end)

t.test('C11-1: without a plannable direct write (setting off) the strict attestation refuses as before; the LAN stays guarded',function()
  local env=busy_env({setting=false})
  local value=committed(env)
  env.backend.busy=true
  env.backend.log={};env.backend.attests={}
  local ok=pcall(rollback.rollback,env,value,'SUPERVISOR-RECOVERY')
  t.eq(ok,false);t.truthy(t.journal(env).phase~='ROLLED-BACK')
  t.eq(env.backend.attests[1],'strict');t.eq(env.backend.guarded,true)
end)

t.run()
