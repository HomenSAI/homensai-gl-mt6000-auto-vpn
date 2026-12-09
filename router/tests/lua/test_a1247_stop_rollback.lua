-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-47 (owner decision 17.11.2026 «откат как Стоп + журнал», plug -45 P8 83610). Lua twin of tests/test_a1247_stop_rollback.py:
-- (a) stop_quick -> finish_committed/hold_unchanged prove the primary with rescue_stable; (c) PAIR-CLEANUP-WAIT rate limit;
-- (d) the restore of the owner's Stop with Auto off keeps no full LAN block. Without the owner's Stop everything as before.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local T=require('transaction')
local rollback=require('rollback')

local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  return value
end

local function asked_backend(env,upto)
  local asked={}
  env.backend.settings.recovery_return_policy='hold_reserve'
  env.backend.recovery_ready=function(_,settings) local s=pair.stable_seconds(settings);asked[#asked+1]=s;return s<=upto end
  env.backend.health=function() return true end
  return asked
end

local function finish(quick,upto)
  local env=t.env()
  local value=committed(env)
  local asked=asked_backend(env,upto)
  local rolled=0
  local real=rollback.rollback
  rollback.rollback=function() rolled=rolled+1 end
  local ok,returned=pcall(T.finish_committed,env,value,'PAIR-STOPPED',nil,nil,true,quick)
  rollback.rollback=real
  if not ok then error(returned,0) end
  return returned,rolled,asked,value
end

t.test('(a) the owner Stop with Auto off returns after the rescue check (10 s), not primary_stable',function()
  local returned,rolled,asked=finish(true,10)
  t.eq({returned,rolled,asked},{true,1,{10}})
end)

t.test('(a) without quick the Stop still waits primary_stable 120 s',function()
  local returned,rolled,asked,value=finish(false,10)
  t.eq({returned,rolled,asked,value.phase,value.reason},{false,0,{120},'HELD-ON-RESERVE','SOURCE-NOT-VERIFIED'})
end)

t.test('(a) quick with a primary not ready keeps the hold',function()
  local returned,rolled,asked=finish(true,9)
  t.eq({returned,rolled,asked},{false,0,{10}})
end)

t.test('(a) hold_unchanged asks the same check',function()
  for _,case in ipairs({{true,10,false},{false,10,true},{true,9,true}}) do
    local env=t.env()
    local value=committed(env)
    asked_backend(env,case[2])
    value.phase='HELD-ON-RESERVE';value.reason='SOURCE-NOT-VERIFIED'
    t.eq(T.hold_unchanged(env,value,'PAIR-STOPPED',nil,nil,true,case[1]),case[3])
  end
end)

t.test('stop_quick: only the owner Stop with Auto off',function()
  local env=t.env()
  local real_stop,real_intent=pair.owner_stop,pair.intent
  local function case(stop,intent) pair.owner_stop=function() return stop end;pair.intent=intent;return pair.stop_quick(env,canon.object({}),nil) end
  t.eq(case(false,function() return canon.object({mode='off'}) end),false)
  t.eq(case(true,function() return canon.object({mode='off'}) end),true)
  t.eq(case(true,function() return canon.object({}) end),true)
  t.eq(case(true,function() return canon.object({mode='on'}) end),false)
  t.eq(case(true,function() error('PAIR-INTENT-UNVERIFIED',0) end),false)
  pair.owner_stop,pair.intent=real_stop,real_intent
end)

t.test('(d) rollback_guard: VPN-only for the Stop restore, no new block without tunnels, the full block otherwise',function()
  local real_quick,real_own,real_read=pair.stop_quick,pair.own_vpn_guard,pair.read_state
  local function run(reason,quick,devices,own)
    local env=t.env()
    local calls={}
    pair.stop_quick=function() return quick end
    pair.own_vpn_guard=function() return own==true end
    pair.read_state=function() return canon.object({}) end
    env.backend.devices=function() return devices end
    env.backend.guard=function(list) calls[#calls+1]=list or 'FULL' end
    rollback.rollback_guard(env,reason)
    return calls
  end
  t.eq(run('PAIR-STOPPED',true,{'wgclient1','ovpnclient1'}),{{'wgclient1','ovpnclient1'}})
  t.eq(#run('PAIR-STOPPED',true,{}),0,'no new block without tunnels')
  t.eq(run('PAIR-STOPPED',false,{'wgclient1'}),{'FULL'})
  t.eq(run('PRIMARY-STABLY-RECOVERED',true,{'wgclient1'}),{'FULL'})
  t.eq(run('PRIMARY-STABLY-RECOVERED',false,{'wgclient1'},true),{{'wgclient1'}})
  pair.stop_quick,pair.own_vpn_guard,pair.read_state=real_quick,real_own,real_read
end)

t.test('(c) PAIR-CLEANUP-WAIT on every change, at most every 30 s while unchanged',function()
  local env=t.env()
  local durable=require('durable');local real=durable.log
  local lines={}
  durable.log=function(line) lines[#lines+1]=line end
  local now=100
  env.run.clock=function() return now end
  pair.cleanup_wait_reset()
  local value=canon.object({phase='HELD-ON-RESERVE'})
  pair.cleanup_wait(env,'SOURCE-NOT-VERIFIED',value,true)
  now=110;pair.cleanup_wait(env,'SOURCE-NOT-VERIFIED',value,true)
  now=131;pair.cleanup_wait(env,'SOURCE-NOT-VERIFIED',value,true)
  now=132;pair.cleanup_wait(env,'RESERVE-NOT-CONNECTED',value,false)
  durable.log=real
  t.eq(lines,{'PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED (journal HELD-ON-RESERVE, owner Stop yes)',
              'PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED (journal HELD-ON-RESERVE, owner Stop yes)',
              'PAIR-CLEANUP-WAIT: RESERVE-NOT-CONNECTED (journal HELD-ON-RESERVE, owner Stop no)'})
end)

t.test('(b) prep_before_rollback calls the backend once and never raises',function()
  local env=t.env()
  local n=0
  env.backend.autostart_before_rollback=function() n=n+1;return canon.object({code=canon.null}) end
  t.eq(type(pair.prep_before_rollback(env)),'table')
  env.backend.autostart_before_rollback=function() error('python3 missing',0) end
  t.eq(pair.prep_before_rollback(env),nil)
  env.backend.autostart_before_rollback=nil
  t.eq(pair.prep_before_rollback(env),nil)
  t.eq(n,1)
end)

t.test('(b) Nano X4/X1: GL autostart comes back inside finish_committed(quick), right before the rollback, never on a held pass',function()
  local calls={}
  local real_prep,real_rb=pair.prep_before_rollback,rollback.rollback
  pair.prep_before_rollback=function() calls[#calls+1]='prep' end
  rollback.rollback=function() calls[#calls+1]='rollback' end
  local function run(quick,upto)
    calls={}
    local env=t.env();local value=committed(env);asked_backend(env,upto)
    local ok,err=pcall(T.finish_committed,env,value,'PAIR-STOPPED',nil,nil,true,quick)
    if not ok then error(err,0) end
    return calls
  end
  local ok,a,b,c=pcall(function() return run(true,10),run(true,9),run(false,10) end)
  pair.prep_before_rollback,rollback.rollback=real_prep,real_rb
  if not ok then error(a,0) end
  t.eq(a,{'prep','rollback'});t.eq(#b,0);t.eq(#c,0)
  local f=assert(io.open(t.here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua','rb'));local src=f:read('*a');f:close()
  local start=src:find('function M.cleanup(env,state,stop_revision,keep,restart)',1,true)
  local body=src:sub(start,(src:find('function M.recover(env)',start,true) or #src))
  t.eq(body:find('M.prep_before_rollback(env)',1,true),nil)
end)

t.run()
