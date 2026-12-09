-- Review LOGIC-71 (F1-F8, private/codex-review/LOGIC-71-REVIEW.md); Python twin: tests/test_failure_order_review.py. The limit server_first_wait
-- covers the probe, the connect window and the rollback (virtual clock), a refusal known beforehand ends the episode, the episode is keyed
-- by the interface, a change that did not come up is not rolled back, gap_starve is an option.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local CM=require('channel_model')
local S=require('server_pick')
local pair=require('pair')
local T=require('transaction')
local H=require('server_health')
local ctl=require('auto_control')
local dl=require('durable')

local SOURCE='wireguard:peer_2074'
local clock,files,logs,probes,saved,fresh,verdict,duration

local function setup()
  clock=100;files={};logs={};probes={};saved={};fresh=false;verdict='silent';duration=12
  pair.server_first_reset();pair.GAP_STARVE={}
  dl.log=function(line) logs[#logs+1]=line end
end
local function env_new()
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function() return 1,'' end,log=function(line) logs[#logs+1]=line end}
  return {run={wall=function() return clock end},runtime='/run',server_io=io_,
    backend={attest_policy=function() return canon.object({verified=true,role='source'}) end,order=function() return {'a','b'},'h' end,
      health=function() return false end}}
end
local function stub()
  local keep={}
  local function set(tbl,name,fn) keep[#keep+1]={tbl,name,tbl[name]};tbl[name]=fn end
  set(S,'wan_ok',function() return true end);set(S,'clock_ok',function() return true end);set(S,'vendor_busy',function() return false end)
  set(S,'account_blocked',function() return nil end);set(S,'budget_full',function() return false end)
  set(S,'claim',function(io,row) return {tunnel={tunnel_id=2,interface='wgclient2',protocol=row.protocol,section='cfg'},
    target={group_id='10004',profile_id='2001'},previous={group_id='10004',profile_id='2000'}} end)
  set(S,'probe_full',function() probes[#probes+1]=clock;clock=clock+duration;return verdict,'' end)
  set(S,'interface_up',function() return false end);set(S,'event',function() end)
  set(H,'fresh_ok',function() return fresh end);set(H,'note_probe',function() end)
  set(T,'key_unaccepted',function() return nil end);set(T,'publish',function() end)
  set(ctl,'revision_locked',function() return 1 end)
  set(pair,'server_interfaces',function() return 'wgclient2','ovpnclient1',{wgclient2=true,ovpnclient1=true} end)
  set(pair,'save',function(env,state) saved[#saved+1]=canon.decode(canon.encode(state)) end)
  set(pair.policy,'rest_order_matches',function() return true end);set(pair.policy,'state_order_matches',function() return true end)
  set(pair,'server_apply',function() return S.PICKED end)
  set(pair,'server_start',pair.server_start)
  set(pair,'intent',function() return {mode='on',revision=1} end)
  return function() for i=#keep,1,-1 do keep[i][1][keep[i][2]]=keep[i][3] end end
end
local function state_new() return {id='s1',phase='RUNNING',policy_roles=canon.object({source_id=SOURCE,target_id='openvpn:40354_2037'})} end
local function hand(protocol) files['/run/'..S.CHANGE]='{"rows":{"2":{"time":99,"tunnel_id":2,"section":"cfg","protocol":"'..protocol..'","interface":"wgclient2","from":"x","to":"y","group_id":"10004","profile_id":"2001"}}}' end
local function run(settings,since,at,protocol)
  files['/run/'..S.CHANGE]=nil;clock=since
  local env,state=env_new(),state_new()
  pair.server_start,pair._ss=function() return false end,pair.server_start  -- the first call only starts the episode (no hand-off yet)
  local first=pair.server_first_step(env,state,settings,1,canon.object({}),SOURCE,'wgclient2',since)
  pair.server_start=pair._ss
  hand(protocol);clock=at or since
  return pair.server_first_step(env,state,settings,1,canon.object({}),SOURCE,'wgclient2',clock),env,state,first
end
local function with_stub(fn) return function() setup();local undo=stub();local ok,err=pcall(fn);undo();if not ok then error(err,0) end end end

t.test('F1: a call at 9.5 s with a 20 s OpenVPN probe never starts the probe',with_stub(function()
  duration=20
  local got=run(canon.object({server_pick='1',server_first_wait='10'}),100,109.5,'openvpn')
  t.eq(got,false);t.eq(#probes,0,'the probe does not fit into the 0.5 s left');t.truthy(clock-100<=11,'the pair switches within wait + a small allowance')
  t.eq(canon.decode(files['/run/'..S.STATE]).taken_by['2'],99,'the hand-off is taken')
end))

t.test('F1: the default limit does not begin a WireGuard probe that cannot end in time; a fresh probe verdict skips the probe',with_stub(function()
  local got=run(canon.object({server_pick='1',server_first_wait='10'}),100,nil,'wireguard')
  t.eq(got,false);t.eq(#probes,0);t.eq(clock,100)
  setup();fresh=true
  local got2=run(canon.object({server_pick='1',server_first_wait='10'}),100,nil,'wireguard')
  t.eq(got2,true);t.eq(#probes,0)
  local found
  for _,s in ipairs(saved) do if s.server_change then found=s.server_change end end
  t.truthy(found and found.first==true);t.eq(canon.number(found.deadline),110,'the connect window ends with the limit')
end))

t.test('F1: the connect window of a probed change ends with the limit',with_stub(function()
  verdict='ok';duration=20
  local got=run(canon.object({server_pick='1',server_first_wait='30'}),100,nil,'openvpn')
  t.eq(got,true)
  local found;for _,s in ipairs(saved) do if s.server_change then found=s.server_change end end
  t.eq(canon.number(found.deadline),130,'max(probe end + 5, since + wait)')
end))

t.test('F1/F4: a change that did not come up is not rolled back',with_stub(function()
  local env=env_new()
  local state=state_new()
  state.server_change=canon.decode('{"phase":"CONNECTING","first":true,"role":"source","started":100,"deadline":110,"tunnel_id":2,"protocol":"wireguard","section":"cfg","interface":"wgclient2","from":{"group_id":"10004","profile_id":"2000"},"to":{"group_id":"10004","profile_id":"2001","id":"wireguard:peer_2001"},"request":99}')
  local applied=0
  pair.server_apply=function() applied=applied+1;return S.PICKED end
  local reject=0
  local old_reject,old_note,old_nh=pair.server_reject,pair.server_health_note,pair.server_no_handshake
  pair.server_reject=function() reject=reject+1 end;pair.server_health_note=function() return nil end;pair.server_no_handshake=function() return false end
  clock=111
  local ok,res=pcall(pair.server_pending,env,state,canon.object({server_pick='1'}),1)
  pair.server_reject,pair.server_health_note,pair.server_no_handshake=old_reject,old_note,old_nh
  t.truthy(ok,tostring(res));t.eq(res,true);t.eq(applied,0,'no rollback')
  t.eq(state.server_change.phase,'SETTLING');t.eq(state.server_change.rolled_back,false);t.eq(state.server_change.kept,true);t.eq(reject,1)
end))

t.test('F3: the dry run of the gate lets a manual COMMITTED journal through',with_stub(function()
  local env,state=env_new(),state_new()
  env.backend.attest_policy=function() return canon.object({verified=true,role='target'}) end
  local manual=canon.object({phase='COMMITTED',manual_request_id='m1'})
  t.eq(pair.server_first_refusal(env,state,{},manual,'ovpnclient1'),nil)
  -- a12-71 held-reserve (owner 23.11.2026, golden rule; stand -71 P1): the owner's hold HELD-ON-RESERVE keeps the channel, not the server
  t.eq(pair.server_first_refusal(env,state,{},canon.object({phase='HELD-ON-RESERVE',manual_request_id='m1'}),'ovpnclient1'),nil)
  local r=pair.server_first_refusal(env,state,{},canon.object({phase='RESTORING'}),'ovpnclient1')
  t.truthy(r and r:find('role%-not%-allowed'),'a transition in progress is never changed')
  state.phase='HELD';t.eq(pair.server_first_refusal(env,state,{},manual,'ovpnclient1'),'session-not-running')
  env.backend.attest_policy=function() return nil end;state.phase='RUNNING'
  t.eq(pair.server_first_refusal(env,state,{},manual,'ovpnclient1'),nil,'the kernel proof is not known')
end))

-- a12-71 held-reserve (Python twin: test_failure_order_review.HeldReserve): the servers of the SAME channel one after another, another protocol
-- only when none is left; the owner's hold (HELD-ON-RESERVE) and the owner's hold of the primary keep the channel, not the server
local function held_walk(interface,role,journal,candidates,with_hand,hold)
  local env,state=env_new(),state_new()
  env.backend.attest_policy=function() return canon.object({verified=true,role=role}) end
  state.manual_hold=hold
  files['/run/'..S.RESULT]=canon.encode(canon.object({time=canon.float and canon.float(99.5) or 99.5,tunnels=canon.array({canon.object({interface=interface,tunnel_id=4192,
    protocol=interface:find('^ovpn') and 'openvpn' or 'wireguard',current='40354_2043',candidates=canon.array(candidates)})})}))
  files['/run/'..S.CHANGE]=nil
  if with_hand then files['/run/'..S.CHANGE]='{"rows":{"4192":{"time":99,"tunnel_id":4192,"interface":"'..interface..'"}}}' end
  local calls={}
  local keep=pair.server_start
  pair.server_start=function(_,_,_,_,_,_,first) calls[#calls+1]=first;return true end
  local ok,got=pcall(pair.server_first_step,env,state,canon.object({server_pick='1'}),1,journal,'openvpn:40354_2043',interface,100)
  pair.server_start=keep
  assert(ok,tostring(got))
  return got,calls
end

t.test('held-reserve: the held OpenVPN reserve changes to the next OpenVPN server',with_stub(function()
  local got,calls=held_walk('ovpnclient1','target',canon.object({phase='HELD-ON-RESERVE',manual_request_id='m1'}),
    {canon.object({profile='40354_2043'}),canon.object({profile='40354_2041',alive=true,latency_ms=28})},true,'target')
  t.eq(got,true,'the pair does not switch');t.eq(calls,{'ovpnclient1'},'the server change of the carrying reserve is started')
  for _,l in ipairs(logs) do t.truthy(not l:find('refused',1,true),l) end
end))

t.test('held-reserve: every server of the held OpenVPN channel dead - only now the pair goes to WireGuard',with_stub(function()
  local got,calls=held_walk('ovpnclient1','target',canon.object({phase='HELD-ON-RESERVE',manual_request_id='m1'}),
    {canon.object({profile='40354_2043'}),canon.object({profile='40354_2041',alive=false}),canon.object({profile='40354_2065',alive=false})},false,'target')
  t.eq(got,false);t.eq(#calls,0)
  local found;for _,l in ipairs(logs) do if l:find('no live or unverified server left in the channel',1,true) then found=true end;t.truthy(not l:find('role%-not%-allowed')) end
  t.truthy(found,'the channel is dead, not refused')
end))

t.test('held-reserve: the owner hold of the primary WireGuard changes to the next WireGuard server, the hold stays',with_stub(function()
  local keep=pair.server_interfaces
  pair.server_interfaces=function() return 'wgclient1','ovpnclient3',{wgclient1=true,ovpnclient3=true} end
  local got,calls=held_walk('wgclient1','source',canon.object({}),{canon.object({profile='40354_2043'}),canon.object({profile='40354_2041',alive=true,latency_ms=30})},true,'source')
  pair.server_interfaces=keep
  t.eq(got,true);t.eq(calls,{'wgclient1'})
end))

t.test('held-reserve: a transition in progress (RESTORING) is still refused',with_stub(function()
  local got,calls=held_walk('ovpnclient1','target',canon.object({phase='RESTORING'}),{canon.object({profile='40354_2043'}),canon.object({profile='40354_2041',alive=true})},true,'target')
  t.eq(got,false);t.eq(#calls,0)
  local found;for _,l in ipairs(logs) do if l:find('role%-not%-allowed') then found=true end end
  t.truthy(found)
end))

t.test('F5: a WAN-class diagnosis neither waits nor touches the tunnel',with_stub(function()
  local n=0;local old=pair.server_first_step;pair.server_first_step=function() n=n+1;return true end
  t.eq(pair.server_first_guarded(true),false);t.eq(n,0);t.eq(pair.server_first_guarded(false),true);t.eq(n,1)
  pair.server_first_step=old
end))

t.test('F4/F8: the episode releases the waiting blockers at once; gap_starve is the owner option',with_stub(function()
  local env={run={wall=function() return 0 end},runtime='/nonexistent'}
  local saved_read=ctl.read_json_safe;ctl.read_json_safe=function() return canon.object({}) end
  pair.GAP_STARVE={}
  t.eq(pair.gap_broken(env,{},canon.object({}),{'PROFILE-IDENTITY-CHANGED'},100,true),true)
  pair.GAP_STARVE={}
  local s={gap_starve='12'}
  t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},100),false);t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},111.9),false)
  t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},112),true)
  for _,c in ipairs({{{},30},{{gap_starve=9},30},{{gap_starve=121},30},{{gap_starve='x'},30},{{gap_starve=120},120}}) do t.eq(CM.gap_starve_seconds(c[1]),c[2]) end
  ctl.read_json_safe=saved_read
end))

-- ---- owner 23.11.2026 (2nd decision): FIRST ALL servers of the protocol, only then the other protocol. Python twin: Walk / Warm in test_failure_order_review.py
local UCI_RP=[[route_policy.cfg0123ab=rule
route_policy.cfg0123ab.tunnel_id='5841'
route_policy.cfg0123ab.via_type='wireguard'
route_policy.cfg0123ab.via='wgclient1'
route_policy.cfg0123ab.group_id='10004'
route_policy.cfg0123ab.peer_id='2002'
route_policy.cfg0123ab.mark='0x1000'
route_policy.cfg0123ab.profiles='/etc/vpn_profiles.d/profile5841'
]]
local RESULT_TEXT='{"time":99,"tunnels":[{"tunnel_id":5841,"protocol":"wireguard","interface":"wgclient1","current":"10004_2002","candidates":['
  ..'{"profile":"10004_2002","alive":true,"latency_ms":10},{"profile":"10004_2000","alive":true,"latency_ms":20},{"profile":"10004_2003","alive":true,"latency_ms":30},'
  ..'{"profile":"10004_2004","alive":null,"latency_ms":null},{"profile":"10004_2005","alive":false,"latency_ms":null}]}]}'
local IDENT='wireguard:peer_2002'
local tried
local function walk_env()
  local env=env_new();env.server_io.persist='/etc/hv'
  env.server_io.exec=function(argv) if argv[1]=='uci' then return 0,UCI_RP end;return 1,'' end
  files['/run/'..S.RESULT]=RESULT_TEXT;tried={}
  return env
end
local function fake_start(env,state,settings,revision,value,down,first,deadline,outcome)
  local row
  for _,r in ipairs(S.hand_rows(files['/run/'..S.CHANGE])) do if r.interface==first then row=r;break end end
  tried[#tried+1]=row.to
  S.reject(env.server_io,row.tunnel_id,row.to,row.time,false);S.record(env.server_io,row.tunnel_id,row.time,nil,false,row.time)
  outcome.failed=true;return false
end
local function walk(env,settings,step,passes)
  local keep_start,keep_refusal=pair.server_start,pair.server_first_refusal
  pair.server_start,pair.server_first_refusal=fake_start,function() return nil end
  local out=nil
  local ok,err=pcall(function()
    for i=0,(passes or 20)-1 do
      if not pair.server_first_step(env,state_new(),settings,1,canon.object({}),IDENT,'wgclient1',100+i*(step or 1)) then out=i;return end
    end
  end)
  pair.server_start,pair.server_first_refusal=keep_start,keep_refusal
  if not ok then error(err,0) end
  return out
end
local function plain(fn) return function() setup();fn() end end  -- no stubs: the real gate, health and probe code
local function logged(text) for _,l in ipairs(logs) do if string.find(l,text,1,true) then return true end end;return false end
local function joined(list) return table.concat(list,',') end

t.test('walk: every server of the channel is tried in turn, then the pair switches',plain(function()
  local env=walk_env()
  t.eq(walk(env,canon.object({server_pick='1'})),3,'three passes keep the pair, the fourth finds no server left')
  t.eq(joined(tried),'10004_2000,10004_2003,10004_2004','live by latency first, then the unverified; the dead never')
  t.truthy(not logged('SERVER-PICK-EXHAUSTED') and not logged('SERVER-PICK-LIMIT'),'a12-71: a failed server never counts towards the exhaustion: only an empty list ends the walk')
end))
t.test('walk: no ceiling on the attempts (a12-71): 15 servers are walked to the end, then the pair switches',plain(function()
  local env=walk_env()
  local parts={}
  for i=0,14 do parts[#parts+1]='{"profile":"10004_'..(2002+i)..'","alive":null,"latency_ms":null}' end
  files['/run/'..S.RESULT]='{"time":99,"tunnels":[{"tunnel_id":5841,"protocol":"wireguard","interface":"wgclient1","current":"10004_2002","candidates":['..table.concat(parts,',')..']}]}'
  files['/run/'..S.STATE]='{"changes":{"5841":[90,91,92,93]},"exhausted":{"5841":90}}'
  t.eq(walk(env,canon.object({server_pick='1'}),1,40),14);t.eq(#tried,14)
  local seen,n={},0;for _,x in ipairs(tried) do if not seen[x] then seen[x]=true;n=n+1 end end;t.eq(n,14,'no server twice')
  t.truthy(logged('no live or unverified server left'))
end))
t.test('walk: a server known dead by the background check is skipped; no server left -> the pair switches',plain(function()
  local env=walk_env()
  local st=H.fail(H.load(nil),5841,'wireguard','10004_2000','WG-SERVER-SILENT',95)
  files['/etc/hv/server-health.json']=H.encode(st)
  t.eq(walk(env,canon.object({server_pick='1'})),2);t.eq(joined(tried),'10004_2003,10004_2004')
  t.truthy(logged('no live or unverified server left'))
end))
t.test('walk: the budget of changes spent and the exhaustion do not stop the walk; WAN down does not walk; the total limit is a guard (default none)',plain(function()
  local env=walk_env()
  files['/run/'..S.STATE]='{"changes":{"5841":[90,91,92,93]},"exhausted":{"5841":90}}'
  t.eq(walk(env,canon.object({server_pick='1'})),3);t.eq(joined(tried),'10004_2000,10004_2003,10004_2004');t.truthy(not logged('SERVER-PICK-LIMIT') and not logged('SERVER-PICK-EXHAUSTED'))
  files['/run/'..S.STATE]=nil;files['/run/'..S.CHANGE]=nil;pair.server_first_reset();tried={}  -- (the last hand-off of the first walk is gone with its memory)
  local keep=S.wan_ok;S.wan_ok=function() return false end
  local ok,got=pcall(walk,env,canon.object({server_pick='1'}));S.wan_ok=keep
  t.truthy(ok);t.eq(got,0);t.eq(#tried,0)
  pair.server_first_reset()
  t.eq(walk(env,canon.object({server_pick='1',server_first_total='10'}),6),2,'the guard (12 s >= 10 s) ends the walk');t.eq(joined(tried),'10004_2000,10004_2003')
  t.eq(CM.server_first_total({}),0);t.eq(CM.server_first_total({server_first_total='9'}),0);t.eq(CM.server_first_total({server_first_total='60'}),60)
  t.eq(CM.server_first_decide({on=true,wan_ok=true,evidence='alive',elapsed=9999,proof=true}),'WAIT')
end))
t.test('options: the fresh window, the background check and its pace; the limit of one attempt is 25 s',function()
  t.eq(CM.server_first_wait({}),25)
  for _,c in ipairs({{{},300},{{server_first_fresh_s='119'},300},{{server_first_fresh_s=901},300},{{server_first_fresh_s='200'},200}}) do t.eq(CM.server_first_fresh(c[1]),c[2]) end
  for _,c in ipairs({{{},true},{{server_warm='0'},false},{{server_warm=false},false},{{server_warm='1'},true}}) do t.eq(CM.server_warm_on(c[1]),c[2]) end
  for _,c in ipairs({{{},240},{{server_warm_every='59'},240},{{server_warm_every='100'},100},{{server_warm_every='900'},240},{{server_warm_every='900',server_first_fresh_s='200'},140}}) do
    t.eq(CM.server_warm_every(c[1]),c[2]) end
end)

-- the background check of the candidates (server_pick.warm_job)
local function warm_new()
  local w={files={['/run/ntp-synced']='1',['/etc/vpn_profiles.d/profile5841']='10004_2002\n10004_2000\n10004_2003\n10004_2004\n'},probes={},rc={},accounts='{"account":"wireguard:10004","used":3,"limit":10}',time=99900}
  local peers={}
  for _,n in ipairs({2002,2000,2003,2004}) do
    peers[#peers+1]=string.format("wireguard.peer_%d=peers\nwireguard.peer_%d.group_id='10004'\nwireguard.peer_%d.location='X'\nwireguard.peer_%d.end_point='5.6.7.%d:51820'\nwireguard.peer_%d.public_key='P%d='\nwireguard.peer_%d.private_key='K%d='\nwireguard.peer_%d.address_v4='10.5.0.2/16'\nwireguard.peer_%d.allowed_ips='0.0.0.0/0'\n",n,n,n,n,n%250,n,n,n,n,n,n)
  end
  w.io={runtime='/run',persist='/etc/hv',read=function(p) return w.files[p] end,write=function(p,x) w.files[p]=x;return true end,wan=function() return 'eth1' end,
    exec=function(argv)
      if argv[1]=='uci' then return 0,(argv[5]=='route_policy' and UCI_RP or argv[5]=='wireguard' and table.concat(peers) or '') end
      if argv[4]=='wg_probe' then w.probes[#w.probes+1]=argv[5]..':'..argv[#argv];return w.rc[argv[5]] or 0,'' end
      return 1,''
    end}
  w.req=canon.object({warm=true,warm_only=true,enabled=true,pair=canon.array({'wgclient1','ovpnclient1'}),every=240,failed=canon.array({})})
  function w.go(over)
    over=over or {}
    local function pick(k,d) if over[k]~=nil then return over[k] end;return d end
    local req=canon.object({warm=pick('warm',true),warm_only=true,enabled=pick('enabled',true),pair=pick('pair',canon.array({'wgclient1','ovpnclient1'})),every=240,failed=pick('failed',canon.array({}))})
    w.files['/run/'..S.RESULT]='{"time":'..w.time..',"tunnels":[{"tunnel_id":5841,"protocol":"wireguard","interface":"wgclient1","current":"10004_2002","candidates":['
      ..'{"profile":"10004_2002","alive":true,"latency_ms":10},{"profile":"10004_2000","alive":true,"latency_ms":20},{"profile":"10004_2003","alive":true,"latency_ms":30},{"profile":"10004_2004","alive":true,"latency_ms":40}]}],"accounts":['..w.accounts..']}'
    return S.job(w.io,req,100000)
  end
  return w
end
t.test('warm: the best two alive candidates are probed (no lock wait) and recorded; a fresh success is not probed again',plain(function()
  local w=warm_new();local out=w.go()
  t.eq(joined(w.probes),'peer_2000:0,peer_2003:0');t.eq(H.read(w.io).servers['5841:10004_2000'].last_ok,100000);t.eq(H.read(w.io).servers['5841:10004_2004'],nil)
  t.truthy(out.skip==canon.null)
  local w2=warm_new()
  local st=H.ok(H.load(nil),5841,'wireguard','10004_2000',99900);w2.files['/etc/hv/server-health.json']=H.encode(st)
  w2.go();t.eq(joined(w2.probes),'peer_2003:0')
end))
t.test('warm: a failed probe is the evidence the walk skips; the account budget keeps one session for the change',plain(function()
  local w=warm_new();w.rc['peer_2000']=1;w.go()
  t.truthy(H.fresh_fail(w.io,5841,'10004_2000',100000,300));t.truthy(not H.fresh_ok(w.io,5841,'10004_2000',100000,300));t.truthy(H.fresh_ok(w.io,5841,'10004_2003',100000,300))
  local b=warm_new();b.accounts='{"account":"wireguard:10004","used":9,"limit":10}';b.go();t.eq(#b.probes,0)
  b.accounts='{"account":"wireguard:10004","used":8,"limit":10}';b.go();t.eq(#b.probes,2)
end))
t.test('warm: nothing while a channel fails, without WAN, without a fresh round, when off; OpenVPN is never probed',plain(function()
  local w=warm_new()
  t.eq(w.go({failed=canon.array({'wgclient1'})}).skip,'failing')
  w.io.wan=function() return nil end;t.eq(w.go().skip,'wan');w.io.wan=function() return 'eth1' end
  t.eq(w.go({warm=false}).skip,'off');t.eq(w.go({enabled=false}).skip,'off')
  w.time=1;t.eq(w.go().skip,'no-fresh-round');w.time=99900
  w.go({pair=canon.array({'ovpnclient1'})});t.eq(#w.probes,0)
end))

-- a12-72c E3 (Python twin: test_a1272c_auto.py E3Lapse): the lapse line names the passes and what they saw
t.test('a12-72c E3: the lapse line names the passes and what they saw',with_stub(function()
  local env,state=env_new(),state_new()
  hand('wireguard')
  local keep=pair.server_start;pair.server_start=function() return false end
  local first=pair.server_first_step(env,state,canon.object({server_pick='1'}),1,canon.object({}),SOURCE,'wgclient2',100)
  clock=126
  local second=pair.server_first_step(env,state,canon.object({server_pick='1'}),1,canon.object({}),SOURCE,'wgclient2',126)
  pair.server_start=keep
  t.eq(first,true);t.eq(second,false)
  local line;for _,l in ipairs(logs) do if string.find(l,'no change could be started',1,true) then line=l end end
  t.eq(line,'PAIR-SERVER-FIRST VPN-PAIR-401 (005-001-401): '..SOURCE..' - the pair switches (no change could be started within 25 s (2 passes, hand-off in the file: yes)) [saw: round missing; wan up]')
end))

t.test('a12-72c E3: an empty first_next is named when the monitor gave no hand-off',with_stub(function()
  local env,state=env_new(),state_new()
  files['/run/'..S.CHANGE]=nil;files['/run/'..S.RESULT]='{"time":99,"tunnels":[]}'
  local first=pair.server_first_step(env,state,canon.object({server_pick='1'}),1,canon.object({}),SOURCE,'wgclient2',100)
  clock=104
  local second=pair.server_first_step(env,state,canon.object({server_pick='1'}),1,canon.object({}),SOURCE,'wgclient2',104)
  t.eq(first,true);t.eq(second,false)
  local line;for _,l in ipairs(logs) do if string.find(l,'no hand-off of the monitor',1,true) then line=l end end
  t.eq(string.sub(line,-76),'[saw: round 5 s old; wan up; first_next known no, 0 candidates, hand-off no]')
end))

t.test('a12-72c E3: silent is always false and keeps the first reason',function()
  local out={};local ctx={first='wgclient2',outcome=out}
  t.eq(pair.silent(ctx,'one'),false);t.eq(pair.silent(ctx,'two'),false);t.eq(out.silent,'one')
  t.eq(pair.silent({first=nil,outcome={}},'x'),false);t.eq(pair.silent({first='x',outcome=nil},'x'),false);t.eq(pair.silent(nil,'x'),false)
end)

t.run()
