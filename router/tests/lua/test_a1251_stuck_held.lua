-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-51: the age of a stuck HELD-ON-RESERVE (KERNEL-POLICY-UNVERIFIED) on flash for the package guard (lifecycle_guard.stuck_held).
-- Python twin: tests/test_a1251_stuck_held.py (shared cases: tests/stuck_held_cases.json).
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
local t=dofile(here..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local durable=require('durable')

local KPU='KERNEL-POLICY-UNVERIFIED'
local TX=string.rep('c',32)

local function cases()
  local f=assert(io.open(here..'/../stuck_held_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text).cases
end


t.test('S6 stuck_next: the shared cases',function()
  for _,case in ipairs(cases()) do
    local name,row,tx,code,boot,up,expected=case[1],case[2],case[3],case[4],case[5],case[6],case[7]
    if row==canon.null then row=nil end
    local got=pair.stuck_next(row,tx,code,boot,up)
    if expected==canon.null then t.eq(got,nil,name) else t.eq(canon.encode(got),canon.encode(expected),name) end
  end
end)

local function with_clock(env,up,boot)
  env.run.mono_now=up
  env.run.fs.write_atomic(pair.BOOT_ID,boot..'\n')
end

local function row(env)
  local text=env.run.fs.read(env.persist..'/'..pair.STUCK_FILE)
  return text and canon.decode(text) or nil
end

t.test('S6 stuck_mark / stuck_sync / stuck_clear',function()
  local lines={};local log=durable.log
  durable.log=function(line) lines[#lines+1]=line end
  local ok,err=pcall(function()
    local env=t.env()
    local j={phase='HELD-ON-RESERVE',tx=TX}
    with_clock(env,100.7,'b1b1b1b1')
    t.eq(pair.stuck_mark(env,j,KPU),true)
    t.eq(canon.encode(row(env)),canon.encode(canon.object({tx=TX,code=KPU,boot_id='b1b1b1b1',up0=100,last_up=100,prior=0})))
    t.eq(#lines,1);t.truthy(string.find(lines[1],'^PAIR%-STUCK%-HELD: '))
    with_clock(env,150,'b1b1b1b1');t.eq(pair.stuck_mark(env,j,KPU),false,'paced')
    with_clock(env,161,'b1b1b1b1');t.eq(pair.stuck_mark(env,j,KPU),true);t.eq(row(env).last_up,161)
    t.eq(#lines,1,'one line per new record')
    with_clock(env,30,'b2b2b2b2');t.eq(pair.stuck_mark(env,j,KPU),true)
    t.eq(canon.encode(row(env)),canon.encode(canon.object({tx=TX,code=KPU,boot_id='b2b2b2b2',up0=30,last_up=30,prior=61})))
    t.eq(pair.stuck_sync(env,j),false,'the same journal still held: kept')
    t.eq(pair.stuck_sync(env,{phase='ROLLED-BACK',tx=TX}),true);t.eq(row(env),nil)
    t.eq(pair.stuck_mark(env,j,KPU),true);t.eq(pair.stuck_sync(env,{phase='HELD-ON-RESERVE',tx=string.rep('d',32)}),true)
    t.eq(pair.stuck_mark(env,j,KPU),true);t.eq(pair.stuck_clear(env),true);t.eq(pair.stuck_clear(env),false)
    t.eq(pair.stuck_sync(env,{}),false,'nothing to remove')
    env.run.fs.write_atomic(env.persist..'/'..pair.STUCK_FILE,'{')
    t.eq(pair.stuck_sync(env,j),true,'a damaged record goes')
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('S6 only a held journal refused KPU is marked; never raises',function()
  local env=t.env()
  with_clock(env,100,'b1b1b1b1')
  t.eq(pair.stuck_mark(env,{phase='ARMED',tx=TX},KPU),false)
  t.eq(pair.stuck_mark(env,{phase='ROLLED-BACK',tx=TX},KPU),false)
  t.eq(pair.stuck_mark(env,{phase='HELD-ON-RESERVE',tx=TX},'RESERVE-NOT-CONNECTED'),false)
  t.eq(pair.stuck_mark(env,{phase='HELD-ON-RESERVE'},KPU),false)
  t.eq(pair.stuck_mark(env,nil,KPU),false)
  t.eq(row(env),nil)
  env.run.fs.write_atomic=function() error('flash full',0) end
  t.eq(pair.stuck_mark(env,{phase='HELD-ON-RESERVE',tx=TX},KPU),false)
  env.run.fs.read=function() error('io',0) end
  t.eq(pair.stuck_sync(env,{phase='ROLLED-BACK'}),true,'an unreadable record is removed')
end)

t.test('Nano X2: a COMMITTED journal refused KPU is marked too',function()
  local env=t.env()
  env.run.mono_now=100;env.run.fs.write_atomic(pair.BOOT_ID,'b1b1b1b1')
  t.eq(pair.stuck_mark(env,{phase='COMMITTED',tx=TX},KPU),true)
  t.eq(pair.stuck_sync(env,{phase='COMMITTED',tx=TX}),false)
  t.eq(pair.stuck_sync(env,{phase='HELD-ON-RESERVE',tx=string.rep('d',32)}),true)
end)

t.test('the cleanup marks on a held KPU refusal, clears when finished and syncs at its start and in recover',function()
  local f=assert(io.open(here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua','rb'));local src=f:read('*a');f:close()
  local _,marks=string.gsub(src,"fin%.code=='KERNEL%-POLICY%-UNVERIFIED' then M%.cleanup_kernel_refused%(env%);M%.stuck_mark%(env,value,fin%.code%) end","")
  t.eq(marks,2,'both finish_committed branches (fast and plain)')
  t.truthy(string.find(src,"if finished then M.stuck_clear(env) end",1,true))
  t.truthy(string.find(src,"local value=T.journal_read(env)\n  M.stuck_sync(env,value)",1,true))
  t.truthy(string.find(src,"pcall(function() M.stuck_sync(env,T.journal_read(env)) end)",1,true))
end)

local function wait_cases()
  local f=assert(io.open(here..'/../stuck_held_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text).wait_cases
end

t.test('a12-71 stuck_wait_next: the shared wait cases',function()
  local list=wait_cases()
  t.truthy(#list>=10)
  for _,case in ipairs(list) do
    local name,row,journal,kpu,boot,up,expected=case[1],case[2],case[3],case[4],case[5],case[6],case[7]
    if row==canon.null then row=nil end
    local got=pair.stuck_wait_next(row,journal,kpu,boot,up)
    if expected==canon.null then t.eq(got,nil,name) else t.eq(canon.encode(got),canon.encode(expected),name) end
  end
end)

t.test('a12-71 a waiting cleanup pass marks only a KPU it observes, paced by the file',function()
  local env=t.env()
  local j={phase='HELD-ON-RESERVE',tx=TX,reason='SOURCE-NOT-VERIFIED'}
  local reads=0
  local verdict={verified=false,code=KPU,site='s'}
  env.backend.attest_policy=function() reads=reads+1;return verdict end
  with_clock(env,397,'b1b1b1b1')
  t.eq(pair.stuck_wait_mark(env,j),true,'the first wait pass with KPU writes the record')
  t.eq(row(env).up0,397)
  with_clock(env,429,'b1b1b1b1');t.eq(pair.stuck_wait_mark(env,j),false,'paced: no write')
  t.eq(reads,1,'and no attestation read while no write is due')
  local up=429
  for _=1,20 do up=up+32;with_clock(env,up,'b1b1b1b1');pair.stuck_wait_mark(env,j) end
  t.truthy(row(env).last_up-row(env).up0>=600,'the mark grows while the journal only waits')
  local last=row(env).last_up
  verdict={verified=true,role='source'}
  for _=1,10 do up=up+32;with_clock(env,up,'b1b1b1b1');t.eq(pair.stuck_wait_mark(env,j),false,'no KPU, no growth') end
  t.eq(row(env).last_up,last)
  t.eq(pair.stuck_wait_mark(env,{phase='ROLLED-BACK',tx=TX}),false)
  env.backend.attest_policy=function() error('boom',0) end
  verdict=nil
  with_clock(env,up+100,'b1b1b1b1');t.eq(pair.stuck_wait_mark(env,j),false,'an attestation error never raises')
  t.eq(pair.kpu_observed(env),false)
end)

t.test('a12-71 a healthy hold (no KPU) never leaves a record',function()
  local env=t.env()
  local j={phase='HELD-ON-RESERVE',tx=TX,reason='SOURCE-NOT-VERIFIED'}
  env.backend.attest_policy=function() return {verified=true,role='source'} end
  for up=100,3000,32 do with_clock(env,up,'b1b1b1b1');t.eq(pair.stuck_wait_mark(env,j),false) end
  t.eq(row(env),nil)
end)

t.test('a12-71 the waiting branch of the cleanup marks before it waits',function()
  local f=assert(io.open(here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua','rb'));local src=f:read('*a');f:close()
  t.truthy(string.find(src,"M.stuck_wait_mark(env,value)",1,true))
  local a=string.find(src,"M.stuck_wait_mark(env,value)",1,true)
  local b=string.find(src,"M.cleanup_wait(env,value.reason,value,quick)",1,true)
  t.truthy(a and b and a<b,'the mark comes before cleanup_wait in the waiting branch')
end)

t.run()
