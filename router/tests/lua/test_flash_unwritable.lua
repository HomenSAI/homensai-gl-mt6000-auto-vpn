-- Fault matrix item 155 (08.11.2026): a full / read-only flash (F-155-4, F-155-1) and a wall clock stepped back (F-155-3)
-- on the Lua line. Shared readopt cases: ../fault_findings_f155_cases.json (the same as test_fault_findings_f155.py, whose
-- scenario tests also run tests/lua/trace_driver.lua with the flash_full / flash_ro / flash_ok / wall_back events).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local ctl=require('auto_control')
local durable=require('durable')
local P=pair.policy

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
local CASES=canon.decode(read_file(here..'/../fault_findings_f155_cases.json'))

local function session(env,phase)
  return canon.object({id=string.rep('11',16),phase=phase,started=canon.float(1),revision=env.revision,network_identity=string.rep('aa',32),
    interfaces=canon.object({wgclient1='wgclient',ovpnclient1='ovpnclient'}),owned=canon.array({'wgclient1'}),before_flags=canon.object({wgclient1='1',ovpnclient1='0'}),
    order=canon.array({'r1','r2'}),policy_hash=t.HEX64,policy_roles=P.proof(t.selection())})
end

-- every write to the flash directory fails as durable.write fails on a full or read-only flash
local function broken_flash(env)
  local fs=env.run.fs
  local real=fs.write_atomic
  local state={on=true}
  fs.write_atomic=function(path,text)
    if state.on and string.sub(path,1,#env.persist+1)==env.persist..'/' then error(durable.failure('cannot create '..path),0) end
    return real(path,text)
  end
  return state
end

t.test('F-155-1: durable failures carry their prefix, pair tells them from a bug',function()
  t.eq(durable.failure('No space left on device'),'durable: No space left on device')
  t.eq(durable.failure('durable: cannot create /x'),'durable: cannot create /x')
  t.eq(pair.storage_error('durable: cannot create /x'),true)
  t.eq(pair.storage_error('attempt to index a nil value'),false)
  t.eq(pair.storage_error(setmetatable({code='X'},ctl.Refused)),false)
end)

t.test('F-155-4: an ending record waits in RAM, a running one still raises, the next flash write removes the copy',function()
  local env=t.env()
  local running=session(env,'RUNNING')
  pair.save(env,running)
  local flash=broken_flash(env)
  local ok,err=pcall(pair.save,env,session(env,'RUNNING'))
  t.eq(ok,false);t.eq(pair.storage_error(err),true,'a running record is never RAM-only')
  t.eq(t.read(env,env.runtime..'/'..pair.RAM_STATE),nil)
  local stopping=session(env,'STOPPED')
  pair.save(env,stopping)
  t.eq(stopping.storage_error,pair.STORAGE_CODE)
  t.eq(t.read(env,env.persist..'/pair-auto-state.json').data.phase,'RUNNING','the flash keeps the old record')
  local back=pair.read_state(env)
  t.eq(back.phase,'STOPPED');t.eq(back.storage_error,pair.STORAGE_CODE)
  local status=pair.stopped_status(env,back,true)
  t.eq(status.reason,pair.STORAGE_CODE);t.eq(status.blockers,canon.array({pair.STORAGE_CODE}))
  flash.on=false
  pair.save(env,back)
  t.eq(t.read(env,env.persist..'/pair-auto-state.json').data.phase,'STOPPED')
  t.eq(t.read(env,env.persist..'/pair-auto-state.json').data.storage_error,nil)
  t.eq(t.read(env,env.runtime..'/'..pair.RAM_STATE),nil)
  t.eq(pair.read_state(env).storage_error,nil)
end)

t.test('F-155-4: a RAM copy of another session is ignored; the failure is published with the code',function()
  local env=t.env()
  pair.save(env,session(env,'RUNNING'))
  local other=session(env,'STOPPED');other.id=string.rep('ff',16);other.storage_error=pair.STORAGE_CODE
  ctl.write_json(env.run,env.runtime..'/'..pair.RAM_STATE,canon.object({data=other,sha256=canon.digest(other)}))
  t.eq(pair.read_state(env).phase,'RUNNING')
  broken_flash(env)
  pair.publish_failure(env,'durable: cannot create /etc/x')
  local held=pair.read_state(env)
  t.eq(held.phase,'HELD');t.eq(held.recovery_error,pair.STORAGE_CODE)
end)

t.test('F-155-3: shared readopt ledger cases (future entries count as made now)',function()
  local now=1794000000
  for _,case in ipairs(CASES.readopt) do
    local env=t.env()
    local events={}
    for i,x in ipairs(case.offsets) do
      if type(x)=='number' then events[i]=canon.float(now+x) else events[i]=x end
    end
    ctl.write_json(env.run,env.runtime..'/pair-readopt.json',canon.object({events=canon.array(events)}))
    local kept,allowed=pair.readopt_allowed(env,now)
    t.eq(#kept,case.count,case.name)
    local rel={};for i,x in ipairs(kept) do rel[i]=x-now end
    t.eq(canon.encode(canon.array(rel)),canon.encode(canon.array(case.clamped)),case.name)
    t.eq(allowed,case.allowed,case.name)
  end
end)

t.test('F-155-5: shared start marker cases (a Start is newer than a latch ahead of a stepped-back clock)',function()
  local br=require('boot_resume')
  local now=1794000000
  for _,case in ipairs(CASES.start_marker) do
    local env=t.env()
    local fs=env.run.fs
    local read=function(p) return fs.read(p) end
    if case.latch~=canon.null then
      local stamp=type(case.latch)=='number' and canon.float(now+case.latch) or case.latch
      ctl.write_json(env.run,env.persist..'/native-stop.json',canon.object({requested=stamp,trial=canon.null,all_trials=true}))
    end
    local at=br.start_time(read,env.persist,now)
    t.truthy(math.abs((at-now)-canon.number(case.time))<1e-5,case.name..': '..tostring(at-now))
    fs.write_atomic(env.persist..'/'..br.MARKER,br.marker(at))
    t.eq(br.wanted(read,env.persist)==true,case.wanted,case.name)
  end
end)

-- F-155-5 remaining places (09.11.2026): the legacy Start request stamped just after a latch ahead of the clock
-- (auto_control.request_horizon), every stop latch writer floored at it (auto_control.stop_latch here; control_request.stop
-- in test_control_request.lua) and pair.owner_stopped decided by the control revision. Python twins:
-- tests/test_fault_findings_f155.py LegacyIntent, StopFloor, OwnerStopped.
local function at(now,x) if x==canon.null or x==nil then return nil end;return canon.float(now+canon.number(x)) end

t.test('F-155-5: shared legacy_intent cases (auto_control.effective_intent)',function()
  local T=require('transaction')
  local now=1794000000
  local settings=canon.object({native_trial='nonce',native_until=tostring(now+3600)})
  for _,case in ipairs(CASES.legacy_intent) do
    local stopped=canon.object({})
    if case.latch~=canon.null then
      stopped=canon.object({requested=at(now,case.latch)})
      if case.all_trials then stopped.all_trials=true;stopped.trial=canon.null else stopped.trial='nonce' end
    end
    local request=canon.object({mode='on',trial='nonce',['until']=canon.float(now+3600),time=at(now,case.time)})
    local enabled,latched=ctl.effective_intent(settings,stopped,request,now,T.deadline)
    t.eq({enabled,latched},{case.intent[1],case.intent[2]},case.name)
  end
end)

t.test('F-155-5: shared stop_floor cases (auto_control.stop_latch, a give-up)',function()
  for _,case in ipairs(CASES.stop_floor) do
    local env=t.env()
    local now=env.run.wall()
    ctl.write_json(env.run,env.persist..'/native-stop.json',canon.object({requested=at(now,case.previous),trial='nonce'}))
    if case.request~=canon.null then
      ctl.write_json(env.run,env.runtime..'/auto-control.json',canon.object({mode='on',trial='nonce',['until']=canon.float(now+3600),
        time=at(now,case.request)}))
    end
    ctl.stop_latch(env,'nonce')
    local latch=t.read(env,env.persist..'/native-stop.json')
    t.truthy(math.abs((canon.number(latch.requested)-now)-canon.number(case.latch))<1e-5,case.name..': '..tostring(canon.number(latch.requested)-now))
  end
end)

t.test('F-155-5: shared owner_stopped cases (pair.owner_stopped)',function()
  local br=require('boot_resume')
  local revision=string.rep('a',32)
  for _,case in ipairs(CASES.owner_stopped) do
    local env=t.env()
    local now=env.run.wall()
    local latch=canon.object({requested=at(now,case.latch),trial=canon.null,all_trials=true})
    if case.failed then latch.control_revision_failed=true end
    ctl.write_json(env.run,env.persist..'/native-stop.json',latch)
    if case.marker~=canon.null then env.run.fs.write_atomic(env.persist..'/'..br.MARKER,br.marker(now+canon.number(case.marker))) end
    local path=env.runtime..'/auto-control-revision.json'
    if case.revision=='none' then pcall(env.run.fs.remove,path)
    else ctl.write_json(env.run,path,canon.object({revision=case.revision=='same' and revision or string.rep('b',32)})) end
    local state=canon.object({started=at(now,case.started),revision=revision})
    t.eq(pair.owner_stopped(env,state),case.stopped,case.name)
  end
end)

t.run()
