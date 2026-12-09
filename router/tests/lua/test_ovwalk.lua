-- a12-71 ovwalk (owner 23.11.2026, golden rule; stand -71 test71-P2 O1); Python twin: tests/test_ovwalk.py over the same ovwalk_cases.json.
-- The failed carrying OpenVPN reserve is walked through its own channel whatever the primary does (the committed decision HOLD), the end of both
-- channels is the honest code PAIR-NO-LIVE-SERVER, nothing is repeated.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local CM=require('channel_model')
local S=require('server_pick')
local pair=require('pair')
local T=require('transaction')
local H=require('server_health')
local dl=require('durable')

local RESERVE='openvpn:40354_2043'
local SOURCE='wireguard:peer_2078'
local UCI=[[route_policy.cfgov=rule
route_policy.cfgov.tunnel_id='4192'
route_policy.cfgov.via_type='openvpn'
route_policy.cfgov.via='ovpnclient3'
route_policy.cfgov.group_id='40354'
route_policy.cfgov.client_id='2043'
route_policy.cfgov.mark='0x3000'
route_policy.cfgov.profiles='/etc/vpn_profiles.d/profile4192'
]]
local files,logs,tried,calls

local function round_text(wg_alive,at)
  local wg='{"profile":"10004_2078","alive":false}'
  for _,i in ipairs({2079,2080,2081,2074}) do wg=wg..',{"profile":"10004_'..i..'","alive":'..((wg_alive and i==2081) and 'true' or 'false')..'}' end
  return '{"time":'..tostring(at or 99.5)..',"tunnels":[{"interface":"ovpnclient3","tunnel_id":4192,"protocol":"openvpn","current":"40354_2043","candidates":['
    ..'{"profile":"40354_2043","alive":false},{"profile":"40354_2065","alive":true,"latency_ms":27},{"profile":"40354_2041","alive":true,"latency_ms":28},'
    ..'{"profile":"40354_2060","alive":true,"latency_ms":35}]},'
    ..'{"interface":"wgclient1","tunnel_id":5841,"protocol":"wireguard","current":"10004_2078","candidates":['..wg..']}]}'
end

local keep
local function setup()
  files={};logs={};tried={};calls={}
  pair.server_first_reset();pair.GAP_STARVE={}
  dl.log=function(line) logs[#logs+1]=line end
  files['/run/'..S.RESULT]=round_text(false)
  keep={}
  local function set(tbl,name,fn) keep[#keep+1]={tbl,name,tbl[name]};tbl[name]=fn end
  set(S,'wan_ok',function() return true end);set(S,'clock_ok',function() return true end);set(S,'vendor_busy',function() return false end)
  set(T,'key_unaccepted',function() return nil end)
  set(pair,'server_interfaces',function() return 'wgclient1','ovpnclient3',{wgclient1=true,ovpnclient3=true} end)
  set(pair.policy,'rest_order_matches',function() return true end);set(pair.policy,'state_order_matches',function() return true end)
  -- the real gate of the dry run and the real hand-off of the next candidate; only the change itself is simulated (it did not come up)
  set(pair,'server_start',function(env,state,settings,revision,value,down,first,deadline,outcome)
    calls[#calls+1]=first
    local row
    for _,r in ipairs(S.hand_rows(files['/run/'..S.CHANGE])) do if r.interface==first then row=r;break end end
    tried[#tried+1]=row.to
    S.reject(env.server_io,row.tunnel_id,row.to,row.time,false);S.record(env.server_io,row.tunnel_id,row.time,nil,false,row.time)
    outcome.failed=true;return false
  end)
end
local function undo() for i=#keep,1,-1 do keep[i][1][keep[i][2]]=keep[i][3] end end
local function env_new()
  local io_={runtime='/run',persist='/etc/hv',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv) if argv[1]=='uci' then return 0,UCI end;return 1,'' end,log=function(line) logs[#logs+1]=line end}
  return {run={wall=function() return 100 end},runtime='/run',server_io=io_,
    backend={attest_policy=function() return canon.object({verified=true,role='target'}) end,order=function() return {'a','b'},'h' end,health=function() return false end}}
end
local function state_new() return {id='s1',phase='RUNNING',policy_roles=canon.object({source_id=SOURCE,target_id=RESERVE})} end
local function journal_new(phase,manual) return canon.object({phase=phase or 'COMMITTED',source=SOURCE,target=RESERVE,manual_request_id=manual}) end
local HOLD_FAILED={action='HOLD',reason='RESERVE-FAILED',reserve_healthy=false}
local env,state
local function walk(decision,dead,now,journal,settings)
  local done,reason=pair.committed_reserve_walk(env,state,settings or canon.object({server_pick='1'}),1,journal or journal_new(),decision or HOLD_FAILED,dead==true,canon.object({}),now or 100)
  return done,reason
end
local function with(fn) return function() setup();env,state=env_new(),state_new();local ok,err=pcall(fn);undo();if not ok then error(err,0) end end end
local function count_logs(text) local n=0;for _,l in ipairs(logs) do if string.find(l,text,1,true) then n=n+1 end end;return n end
local function joined(list) return table.concat(list,',') end

t.test('reserve_failed_hold on the shared cases',function()
  local f=assert(io.open((arg[0]:match('^(.*)/[^/]*$') or '.')..'/../ovwalk_cases.json','r'));local text=f:read('*a');f:close()
  local cases=canon.decode(text)
  for _,c in ipairs(cases.hold) do
    t.eq(pair.reserve_failed_hold(c.decision,c.dead,c.monitor==true),c.expect,c.name)
  end
end)

t.test('O1: the failed OpenVPN reserve walks to the next OpenVPN server while every WireGuard server is dead',with(function()
  local done,reason=walk()
  t.eq(done,true,'the pair does not switch');t.eq(reason,nil);t.eq(calls,{'ovpnclient3'});t.eq(tried,{'40354_2065'},'the best latency first')
end))

t.test('O1: every OpenVPN server in turn, then the honest code, nothing repeated',with(function()
  for i=0,2 do local done=walk(nil,false,100+i);t.eq(done,true) end
  t.eq(joined(tried),'40354_2065,40354_2041,40354_2060');t.eq(count_logs(CM.NO_LIVE_CODE),0)
  local done,reason=walk(nil,false,103)
  t.eq(done,false);t.eq(reason,CM.NO_LIVE_CODE,'no live server in either channel');t.eq(#calls,3)
  for i=0,4 do local d,r=walk(nil,false,104+i);t.eq(d,false);t.eq(r,CM.NO_LIVE_CODE) end
  t.eq(#calls,3,'no loop');t.eq(count_logs(CM.NO_LIVE_CODE),1,'one line per episode');t.eq(count_logs('no live or unverified server left in the channel'),1)
end))

t.test('a live WireGuard server: no honest code, the pair returns when the primary is ready',with(function()
  files['/run/'..S.RESULT]=round_text(true)
  for i=0,2 do walk(nil,false,100+i) end
  local done,reason=walk(nil,false,103)
  t.eq(done,false);t.eq(reason,nil)
end))

t.test('the owner hold of the reserve walks too; a transition in progress is still refused',with(function()
  t.eq((walk(nil,false,100,journal_new('HELD-ON-RESERVE','m1'))),true);t.eq(calls,{'ovpnclient3'})
  setup();env,state=env_new(),state_new()
  local done,reason=walk(nil,false,100,journal_new('RESTORING'))
  t.eq(done,false);t.eq(reason,nil);t.eq(#calls,0)
  local found;for _,l in ipairs(logs) do if l:find('role%-not%-allowed') then found=true end end
  t.truthy(found)
end))

t.test('the old path RESTORE-PRIMARY walks first and returns only when the channel is empty; an observing reserve is never touched',with(function()
  local restore={action='RESTORE-PRIMARY',reason='RESERVE-FAILED-PRIMARY-VERIFIED'}
  t.eq((walk(restore,false,100)),true)
  for i=1,2 do walk(restore,false,100+i) end
  local done,reason=walk(restore,false,103);t.eq(done,false);t.eq(reason,nil)
  setup();env,state=env_new(),state_new()
  for _,d in ipairs({{action='OBSERVE',reason='CLIENT-CONFIRMED'},{action='RESTORE-PRIMARY',reason='PRIMARY-STABLY-RECOVERED'},
                     {action='HOLD',reason='RESERVE-IDENTITY-UNKNOWN',reserve_healthy=canon.null}}) do
    local dn,rs=walk(d,false,100);t.eq(dn,false);t.eq(rs,nil)
  end
  t.eq(#calls,0)
end))

t.test('identity unknown walks only on the data-plane verdict; health unknown walks like a failed reserve',with(function()
  t.eq((walk({action='HOLD',reason='RESERVE-IDENTITY-UNKNOWN',reserve_healthy=canon.null},true,100)),true);t.eq(calls,{'ovpnclient3'})
  setup();env,state=env_new(),state_new()
  t.eq((walk({action='HOLD',reason='RESERVE-HEALTH-UNKNOWN',reserve_healthy=canon.null},false,100)),true);t.eq(calls,{'ovpnclient3'})
end))

-- Nano review (ovwalk1): D1 an episode of a held reserve that ended LAPSED (protective total limit) is begun again after a minute;
-- D2 the end of the walk of a held reserve does not say the pair switches
t.test('Nano D1: a lapsed episode of the held reserve is begun again after a minute',with(function()
  local settings=canon.object({server_pick='1',server_first_total='10'})
  files['/run/'..S.RESULT]=round_text(false,100)
  local d=walk(nil,false,100,nil,settings);t.eq(d,true)
  files['/run/'..S.RESULT]=round_text(false,112)
  local d2,r2=walk(nil,false,112,nil,settings);t.eq(d2,false);t.eq(r2,nil)
  local n=#calls
  files['/run/'..S.RESULT]=round_text(false,150)
  local d3=walk(nil,false,150,nil,settings);t.eq(d3,false);t.eq(#calls,n,'inside the minute nothing is started')
  files['/run/'..S.RESULT]=round_text(false,175)
  local d4=walk(nil,false,175,nil,settings);t.eq(d4,true);t.eq(#calls,n+1)
end))

t.test('Nano D2: the end of the walk of a held reserve says the pair stays; a return to a ready primary says the pair switches',with(function()
  for i=0,2 do walk(nil,false,100+i) end
  walk(nil,false,103)
  local found
  for _,l in ipairs(logs) do if l:find('PAIR-SERVER-FIRST',1,true)==1 and l:find('no live or unverified server left',1,true) then found=l end end
  t.truthy(found and found:find('the pair stays on it',1,true) and not found:find('the pair switches',1,true),found)
  setup();env,state=env_new(),state_new()
  local restore={action='RESTORE-PRIMARY',reason='RESERVE-FAILED-PRIMARY-VERIFIED'}
  for i=0,2 do walk(restore,false,100+i) end
  walk(restore,false,103)
  found=nil
  for _,l in ipairs(logs) do if l:find('PAIR-SERVER-FIRST',1,true)==1 and l:find('no live or unverified server left',1,true) then found=l end end
  t.truthy(found and found:find('the pair switches',1,true),found)
end))

-- Coordinator 23.11 (stand -71 test71-P1d d3): a change right after the previous change; the monitor's own word (an untaken hand-off of the interface or
-- TUNNEL-DATA-SILENT in the round) is evidence enough for the walk although the identity of the held reserve is unknown (Python twin: QuickChange)
local UNKNOWN={action='HOLD',reason='RESERVE-IDENTITY-UNKNOWN',reserve_healthy=canon.null}
local function round_after_change(now,silent)
  local ds=silent and (',"data_silent":{"profile":"40354_2065","time":'..tostring(now-1)..'}') or ''
  files['/run/'..S.RESULT]='{"time":'..tostring(now-0.5)..',"tunnels":[{"interface":"ovpnclient3","tunnel_id":4192,"protocol":"openvpn","current":"40354_2065"'..ds..',"candidates":['
    ..'{"profile":"40354_2065","alive":false},{"profile":"40354_2041","alive":true,"latency_ms":28},{"profile":"40354_2060","alive":true,"latency_ms":35},{"profile":"40354_2043","alive":false}]},'
    ..'{"interface":"wgclient1","tunnel_id":5841,"protocol":"wireguard","current":"10004_2078","candidates":[{"profile":"10004_2078","alive":false},{"profile":"10004_2079","alive":false}]}]}'
end
local function hand_off(now)
  files['/run/'..S.CHANGE]='{"rows":{"4192":{"time":'..tostring(now-1)..',"tunnel_id":4192,"interface":"ovpnclient3","protocol":"openvpn","from":"40354_2065","to":"40354_2041","group_id":"40354","profile_id":"2041"}}}'
end
t.test('P1d: a change right after the previous change walks on the monitor hand-off (identity unknown)',with(function()
  local held=journal_new('HELD-ON-RESERVE','m1')
  files['/run/'..S.RESULT]=round_text(false,100)
  t.eq((walk(nil,false,100,held)),true);t.eq(tried,{'40354_2065'})
  round_after_change(122);hand_off(122)
  local keep=pair.server_start
  pair.server_start=function(env2,state2,settings2,revision,value,down,first,deadline,outcome)
    calls[#calls+1]=first
    local row;for _,r in ipairs(S.hand_rows(files['/run/'..S.CHANGE])) do if r.interface==first then row=r;break end end
    tried[#tried+1]=row.to;return true
  end
  local done,reason=walk(UNKNOWN,false,122,held)
  pair.server_start=keep
  t.eq(done,true);t.eq(reason,nil);t.eq(calls,{'ovpnclient3','ovpnclient3'});t.eq(tried[2],'40354_2041')
end))
t.test('P1d: TUNNEL-DATA-SILENT in the round is the monitor word too; without any word an unknown identity does not walk; taken or old rows say nothing',with(function()
  local held=journal_new('HELD-ON-RESERVE','m1')
  round_after_change(122,true)
  t.eq((walk(UNKNOWN,false,122,held)),true);t.eq(calls,{'ovpnclient3'})
  setup();env,state=env_new(),state_new()
  round_after_change(122,false)
  t.eq((walk(UNKNOWN,false,122,held)),false);t.eq(#calls,0)
  hand_off(122)
  files['/run/'..S.CHANGE]=nil;round_after_change(120,true)
  files['/run/'..S.STATE]='{"last":{"4192":{"from":"40354_2065","to":"40354_2041","time":125}}}'
  t.eq(S.monitor_failed(env.server_io,'ovpnclient3',126),false,'a round taken before the last change speaks about the old server')
  files['/run/'..S.STATE]='{"last":{"4192":{"from":"40354_2062","to":"40354_2065","time":110}}}'
  t.eq(S.monitor_failed(env.server_io,'ovpnclient3',126),true)
  round_after_change(122,false);hand_off(122)
  files['/run/'..S.STATE]='{"taken_by":{"4192":122}}'
  t.eq(S.monitor_failed(env.server_io,'ovpnclient3',122),false)
  files['/run/'..S.STATE]='{}'
  t.eq(S.monitor_failed(env.server_io,'ovpnclient3',122),true)
  t.eq(S.monitor_failed(env.server_io,'ovpnclient3',122+S.REQUEST_AGE+10),false)
  t.eq(S.monitor_failed(env.server_io,'wgclient1',122),false)
end))

t.test('wiring: the committed branch of the tick enters the walk for every decision',function()
  local f=assert(io.open((arg[0]:match('^(.*)/[^/]*$') or '.')..'/../../files/usr/lib/homensai-vpn/lua/pair.lua','r'));local src=f:read('*a');f:close()
  t.truthy(src:find('M.committed_reserve_walk(env,state,settings,revision,value,decision,dead_reserve==true,status,now)',1,true))
  t.truthy(src:find('hold_reason or decision.reason',1,true))
  local a=src:find("if applied_target and P.current_role(value)~='source' then",1,true)
  local b=src:find('local blockers,selection=M.idle_diagnostic(env)',a,true)
  t.truthy(a and b and not src:sub(a,b):find('server_first_guarded',1,true),'no direct call of the walk in the committed branch')
end)

-- a12-71 pairret (Python: test_a1271_pairret.WindowOfOneAttempt): the window of ONE attempt counts from the start of the attempt, not from the start of the pass
t.test('the window of one attempt counts from its start',with(function()
  local seen
  pair.server_start=function(_,_,_,_,_,_,_,deadline) seen=deadline;return true end  -- restored by undo(): setup() recorded the original
  t.eq((walk(nil,false,92)),true)
  t.eq(canon.number(seen),125,'the wall clock is 100: 25 s from now, not 25 s from the start of the pass (117)')
  seen=nil;t.eq((walk(nil,false,100)),true);t.eq(canon.number(seen),125)
end))

t.run()
