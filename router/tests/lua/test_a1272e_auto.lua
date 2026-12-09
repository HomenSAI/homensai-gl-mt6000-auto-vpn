-- a12-72e (stand test of -72d 24.11.2026, Auto S1-S5; report private/fix-a1270/FIX-72E-AUTO.ru.md). Python twin: tests/test_a1272e_auto.py
-- (shared cases: tests/a1272e_cases.json). Run under the Lua 5.3 string.format emulation (LUA_INIT=@tests/lua/strict_fmt_init.lua).
--   A2 a kept failed in-channel attempt does not refuse the walk (pair.kept_first); a probe success older than the last failed WireGuard change of the walk
--      does not skip the probe (pair.FIRST_DISTRUST / first_distrusted)
--   A4 the walk of the failed carrying primary does not wait for blockers that only wait for GL (pair.early_walk)
--   A5 a failure walk's exclusion expires after server_first_fresh s unless it belongs to the episode; re-verified candidates go last (server_pick.first_next)
--   E7 only a failover after a return is a flap (pair.flap_events, the ledger's 'returns'); the damped hold is named once (PAIR-RETURN-DAMPED VPN-PAIR-404)
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local S=require('server_pick')
local pair=require('pair')
local T=require('transaction')
local CM=require('channel_model')
local dl=require('durable')
local H=require('server_health')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../a1272e_cases.json'))
local function nn(v) if v==nil or v==canon.null then return nil end;return v end
local IFACE='wgclient1'
local function list(x) local out={};for i,v in ipairs(x or {}) do out[i]=v end;return out end
-- a comparable text of a list (numbers as numbers whatever their canon wrapping, strings as they are)
local function key(x) local o={};for i,v in ipairs(x or {}) do local n=canon.number(v);o[i]=(type(v)~='string' and n~=nil) and string.format('%.3f',n) or tostring(v) end;return '['..table.concat(o,',')..']' end

local function io_of(case)
  local files={['/run/'..S.RESULT]=canon.encode(case.round),['/run/'..S.STATE]=nn(case.state)==nil and 'x' or canon.encode(case.state)}
  return {runtime='/run',read=function(p) return files[p] end,write=function() return true end,
    exec=function(argv) if argv[1]=='uci' then return 0,CASES.uci end;return 1,'' end}
end

t.test('A5 first_next: the shared cases (an exclusion expires unless it belongs to this episode; re-verified ones last)',function()
  for _,case in ipairs(CASES.first_next) do
    local got=S.first_next(io_of(case),IFACE,case.now,case.fresh,'fastest',nn(case.since))
    t.eq(got.known,true,case.name)
    t.eq(got.hand and got.hand.to or nil,nn(case.expect.to),case.name)
    t.eq(got.candidates,case.expect.candidates,case.name)
    t.eq(got.recheck,case.expect.recheck,case.name)
  end
end)

t.test('A5 a re-verified server is never proven (it is probed before any change)',function()
  local real=H.fresh_ok;H.fresh_ok=function() return true end
  local case=CASES.first_next[2]
  local ok,got=pcall(S.first_next,io_of(case),IFACE,case.now,case.fresh,'fastest',nn(case.since))
  H.fresh_ok=real
  t.truthy(ok,tostring(got));t.eq(got.recheck,3);t.eq(got.hand.to,'10004_2000')
end)

t.test('A5 rejected_walk and hold_of: the shared cases',function()
  for _,case in ipairs(CASES.rejected_walk) do
    t.eq(key(S.rejected_walk(case.state,5841,case.now,case.hold,nn(case.since))),key(case.expect),case.name)
  end
  for _,c in ipairs(CASES.hold_of) do t.eq(S.hold_of(nn(c[1])),nn(c[2]),tostring(c[1])) end
end)

t.test('A5 the round request carries the owner\'s server_first_fresh',function()
  local text=read_file(t.here..'/../../files/usr/lib/homensai-vpn/lua/monitor.lua')
  t.truthy(string.find(text,"row.fresh=require('channel_model').server_first_fresh(settings)",1,true),'monitor.lua')
end)

t.test('A2 kept_first / first_distrusted, and the dry run of the gate lets the walk past its own kept record',function()
  pair.server_first_reset()
  local kept={first=true,kept=true,phase='SETTLING',interface='wgclient2',rolled_back=false}
  t.eq(pair.kept_first(kept,'wgclient2'),true)
  t.eq(pair.kept_first(kept,'ovpnclient1'),false)
  t.eq(pair.kept_first({first=true,phase='SETTLING',interface='wgclient2'},'wgclient2'),false)
  t.eq(pair.kept_first({first=true,kept=true,phase='CONNECTING',interface='wgclient2'},'wgclient2'),false)
  t.eq(pair.first_distrusted('wgclient2',100),false)
  pair.FIRST_DISTRUST.wgclient2=200
  t.eq(pair.first_distrusted('wgclient2',150),true);t.eq(pair.first_distrusted('wgclient2',200),true);t.eq(pair.first_distrusted('wgclient2',nil),true)
  t.eq(pair.first_distrusted('wgclient2',201),false);t.eq(pair.first_distrusted('ovpnclient1',150),false)
  pair.server_first_reset('wgclient2');t.eq(pair.first_distrusted('wgclient2',150),false)
  local env=t.env()
  env.backend.attest_policy=function() return canon.object({verified=true,role='source'}) end
  local real_if,real_key=pair.server_interfaces,T.key_unaccepted
  pair.server_interfaces=function() return 'wgclient2','ovpnclient1',{wgclient2=true,ovpnclient1=true} end
  T.key_unaccepted=function() return nil end
  local state={phase='RUNNING',server_change=kept,policy_roles=canon.object({source_id='a',target_id='b'})}
  local ok,err=pcall(function()
    t.eq(pair.server_first_refusal(env,state,canon.object({}),canon.object({}),'wgclient2'),nil)
    state.server_change={first=true,kept=true,phase='SETTLING',interface='ovpnclient1'}
    t.eq(pair.server_first_refusal(env,state,canon.object({}),canon.object({}),'wgclient2'),'server-change-pending')
  end)
  pair.server_interfaces,T.key_unaccepted=real_if,real_key
  if not ok then error(err,0) end
end)

t.test('A4 early_walk: the reserve connecting does not hold the walk of the failed carrying primary',function()
  local real_g,real_rule,real_un,real_if=pair.server_first_guarded,CM.leave_rule,pair.source_unstable,pair.server_interfaces
  local calls,rule={},'model'
  pair.server_first_guarded=function(...) calls[#calls+1]={...};return true end
  CM.leave_rule=function() return rule end
  pair.source_unstable=function() return false end
  pair.server_interfaces=function() return 'wgclient1','ovpnclient1',{} end
  local ok,err=pcall(function()
    local env=t.env();env.deps={diagnose=function() return {suppress_switch=false} end}
    local sel={source={id='wireguard:peer_2002'},target={id='openvpn:40354_2037'}}
    local kernel={verified=true,role='source'}
    t.eq(pair.early_walk(env,{id='s'},canon.object({}),1,canon.object({}),canon.object({}),{'VENDOR-WORKER-BUSY','RESERVE-NOT-CONNECTED'},sel,kernel),true)
    t.eq(#calls,1);t.eq(calls[1][7],'wireguard:peer_2002');t.eq(calls[1][8],'wgclient1')
    for _,c in ipairs({{{'KERNEL-POLICY-UNVERIFIED'},kernel,{id='s'}},{{'RESERVE-NOT-CONNECTED'},{verified=true,role='target'},{id='s'}},
                       {{'RESERVE-NOT-CONNECTED'},{verified=false,role='source'},{id='s'}},{{'RESERVE-NOT-CONNECTED'},kernel,{id='s',manual_hold='source'}},
                       {{},kernel,{id='s'}}}) do
      calls={}
      t.eq(pair.early_walk(env,c[3],canon.object({}),1,canon.object({}),canon.object({}),c[1],sel,c[2]),false)
      t.eq(#calls,0)
    end
    rule=nil;calls={}
    t.eq(pair.early_walk(env,{id='s'},canon.object({}),1,canon.object({}),canon.object({}),{'RESERVE-NOT-CONNECTED'},sel,kernel),false)
    t.eq(#calls,0,'no failure rule met: the old path')
  end)
  pair.server_first_guarded,CM.leave_rule,pair.source_unstable,pair.server_interfaces=real_g,real_rule,real_un,real_if
  if not ok then error(err,0) end
end)

t.test('E7 flap_events: the shared cases',function()
  for _,case in ipairs(CASES.flap) do
    local returns=nn(case.returns)
    t.eq(key(pair.flap_events(case.failovers,returns and list(returns) or nil,case.window)),key(case.expect),case.name)
  end
end)

t.test('E7 the stand case: the return waits primary_stable; an old ledger and a flapping primary are damped as before',function()
  local env=t.env();local now=env.run.wall();local path=env.persist..'/pair-auto-budget.json'
  local function put(row) env.run.fs.write_atomic(path,canon.encode(canon.object(row))) end
  local function arr(x) local out={};for i,v in ipairs(x) do out[i]=canon.float(v) end;return canon.array(out) end
  put({events=arr({now-1800,now-300}),returns=arr({now-1200})})
  t.eq(pair.ledger_hold(env,t.settings(),now),120)
  put({events=arr({now-1800,now-300})})
  t.eq(pair.ledger_hold(env,t.settings(),now),240)
  put({events=arr({now-900,now-600,now-300}),returns=arr({now-700,now-400})})
  t.eq(pair.ledger_hold(env,t.settings(),now),240)
end)

t.test('E7 a return is recorded and every writer keeps it',function()
  local env=t.env();local path=env.persist..'/pair-auto-budget.json'
  env.run.fs.write_atomic(path,canon.encode(canon.object({events=canon.array({canon.float(100)}),others=canon.array({canon.float(100)})})))
  pair.ledger_return(env,200)
  local row=t.read(env,path)
  t.eq(key(row.returns),key({200}));t.eq(key(row.others),key({100}))
  pair.ledger_charge(env,canon.array({canon.float(100)}),300,true)
  row=t.read(env,path)
  t.eq(key(row.returns),key({200}));t.eq(key(row.events),key({100,300}))
  env.run.fs.write_atomic(path,canon.encode(canon.object({events='bad'})))
  pair.ledger_return(env,500)
  t.eq(t.read(env,path).returns,nil,'a damaged ledger is never rewritten here')
  local many={};for i=1,20 do many[i]=canon.float(i) end
  env.run.fs.write_atomic(path,canon.encode(canon.object({events=canon.array({}),returns=canon.array(many)})))
  pair.ledger_return(env,30)
  row=t.read(env,path)
  t.eq(#row.returns,pair.RETURNS_KEEP);t.eq(canon.number(row.returns[#row.returns]),30)
end)

t.test('E7 the damped hold is named once, with the code and the numeric code',function()
  local env=t.env();local now=env.run.wall();local path=env.persist..'/pair-auto-budget.json'
  local function arr(x) local out={};for i,v in ipairs(x) do out[i]=canon.float(v) end;return canon.array(out) end
  env.run.fs.write_atomic(path,canon.encode(canon.object({events=arr({now-900,now-600,now-300}),returns=arr({now-700,now-400})})))
  local logs={};local real=dl.log;dl.log=function(line) logs[#logs+1]=line end
  pair.DAMPED_NOTED={}
  pair.damped_note(env,t.settings(),{source='wireguard:peer_2002',started=1.5},240,now)
  pair.damped_note(env,t.settings(),{source='wireguard:peer_2002',started=1.5},240,now+10)
  pair.damped_note(env,t.settings(),{source='wireguard:peer_2002',started=1.5},120,now)
  dl.log=real
  t.eq(#logs,1)
  t.truthy(string.find(logs[1],'PAIR-RETURN-DAMPED VPN-PAIR-404 (005-001-404)',1,true),logs[1])
  t.truthy(string.find(logs[1],'waits 240 s',1,true) and string.find(logs[1],'2 time(s)',1,true),logs[1])
end)

t.run()
