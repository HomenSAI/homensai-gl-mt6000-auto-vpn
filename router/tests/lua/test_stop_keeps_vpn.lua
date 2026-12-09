-- Option A (owner 07.11.2026, MT3000 2.1.0-alpha10-1: a Stop from OBSERVING took both tunnels down; with the Kill Switch on
-- the LAN had no internet until the next Start). A Stop turns the automation off and never leaves the LAN without a working
-- VPN tunnel (pair.release_clients). Python twin: tests/test_pair_auto.py StopKeepsVpn.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local pair=require('pair')
local durable=require('durable')

local WG,OVPN='wgclient1','ovpnclient1'
local lines={}
durable.log=function(line) lines[#lines+1]=line end
local function logged(prefix) for _,line in ipairs(lines) do if string.sub(line,1,#prefix)==prefix then return true end end;return false end

-- a RUNNING pair session owning both clients (flags before the Start), both up, the live order the session's own
local function session(opts)
  opts=opts or {}
  lines={}
  local env=t.env()
  local B=env.backend
  local up={[WG]=true,[OVPN]=true}
  for k,v in pairs(opts.up or {}) do up[k]=v end
  local log={ifdown={},flags={},ifup={}}
  env.up,env.log=up,log
  env.identity_value=string.rep('aa',32)
  B.profiles=canon.array({canon.object({id='wireguard:peer_1',interface=WG}),canon.object({id='openvpn:1_1',interface=OVPN})})
  B.inventory=function() return canon.object({profiles=B.profiles}) end
  B.devices=function() local out={};for _,name in ipairs({OVPN,WG}) do if up[name] then out[#out+1]=name end end;return out end
  env.changed_value=false
  env.net={network=function() return canon.array({canon.object({['.name']=WG,proto='wgclient',auto='0',disabled='0'}),
      canon.object({['.name']=OVPN,proto='ovpnclient',auto='0',disabled='0'})}) end,
    identity=function() return env.identity_value end,configs=function() return canon.object({}) end,
    changed=function() return env.changed_value end,
    client_down=function(name) return not up[name] end,
    ifup=function(name,revision) env.run.require_revision(revision);log.ifup[#log.ifup+1]=name;up[name]=true end,
    ifdown=function(name) log.ifdown[#log.ifdown+1]=name;up[name]=false end,
    quiet=function() end,set_disabled=function(state,name,value) log.flags[#log.flags+1]=name..'='..value end,
    interface_exists=function(name) return up[name] end}
  local roles=pair.policy.proof(B.selection)
  if opts.roles then for k,v in pairs(opts.roles) do roles[k]=v end end
  local state=canon.object({id=string.rep('11',16),phase='RUNNING',ran=true,started=canon.float(env.run.wall()-600),revision=env.revision,
    network_identity=string.rep('aa',32),interfaces=canon.object({[WG]='wgclient',[OVPN]='ovpnclient'}),protected=canon.object({}),
    owned=canon.array({WG,OVPN}),before_flags=canon.object({[WG]=(opts.flags or {})[WG] or '0',[OVPN]=(opts.flags or {})[OVPN] or '0'}),
    process_bindings=B.selection.process_bindings,order=canon.array({'r1','r2'}),policy_hash=t.HEX64,policy_roles=roles})
  if opts.no_roles then state.policy_roles=nil end
  pair.save(env,state)
  B.guarded=true
  return env,state
end
local function stop(env,state) return pair.cleanup(env,state,nil,true) end

t.test('a Stop from OBSERVING keeps both tunnels, clears the ownership and removes the guard',function()
  local env,state=session()
  t.eq(stop(env,state),true)
  t.eq({#env.log.ifdown,#env.log.flags},{0,0})
  local saved=pair.read_state(env)
  t.eq({saved.phase,#saved.owned,saved.clients_kept},{'STOPPED',0,{WG,OVPN}})
  t.eq(env.backend.guarded,false,'the guard is removed')
  local status=pair.stopped_status(env,saved,true)
  t.eq({status.clients_kept,status.vpn_up},{{WG,OVPN},true})
end)

t.test('a reserve the owner had disabled goes down with its flag while the primary carries',function()
  local env,state=session({flags={[OVPN]='1'}})
  t.eq(stop(env,state),true)
  t.eq(env.log.ifdown,{OVPN});t.eq(env.log.flags,{OVPN..'=1'})
  t.eq(pair.read_state(env).clients_kept,{WG})
end)

t.test('the carrying client stays up even when the owner had disabled it',function()
  local env,state=session({flags={[WG]='1',[OVPN]='1'}})
  t.eq(stop(env,state),true)
  t.eq(env.log.ifdown,{OVPN});t.eq(env.log.flags,{OVPN..'=1'},'the carrier keeps its 0')
  t.truthy(logged('PAIR-STOP-KEPT-CARRYING: '..WG),'logged')
end)

t.test('the carrier is the role of the restored order',function()
  local env,state=session({flags={[WG]='1',[OVPN]='1'},roles={direction='last'}})
  t.eq(pair.carrying_interface(env,state),OVPN)
  t.eq(stop(env,state),true);t.eq(env.log.ifdown,{WG})
end)

t.test('a carrier that is down keeps the last working tunnel; with both down the disabled one returns to its flag',function()
  local env,state=session({flags={[OVPN]='1'},up={[WG]=false}})
  t.eq(stop(env,state),true)
  t.eq(#env.log.ifdown,0);t.eq(pair.read_state(env).clients_kept,{WG,OVPN})
  t.truthy(logged('PAIR-STOP-KEPT-LAST-TUNNEL: '..OVPN),'logged')
  t.eq(pair.vpn_up(env,pair.read_state(env)),true)
  local env2,state2=session({flags={[OVPN]='1'},up={[WG]=false,[OVPN]=false}})
  t.eq(stop(env2,state2),true);t.eq(env2.log.ifdown,{OVPN})
  t.eq(pair.stopped_status(env2,pair.read_state(env2),true).vpn_up,false)
end)

t.test('an unproven carrier keeps every client',function()
  for _,case in ipairs({'order','roles','inventory'}) do
    local env,state=session({flags={[OVPN]='1'},no_roles=case=='roles'})
    if case=='order' then env.backend.uci={'r2','r1'} end
    if case=='inventory' then env.backend.profiles=canon.array({}) end
    t.eq(pair.carrying_interface(env,state),nil,case)
    t.eq(pair.release_clients(env,state,nil),{WG,OVPN},case)
    t.eq(#env.log.ifdown,0,case)
  end
end)

t.test('an outside change before the Stop refuses before any action',function()
  local env,state=session({flags={[OVPN]='1'}})
  env.identity_value=string.rep('dd',32)
  t.code('PAIR-EXTERNAL-NETWORK-CHANGE',stop,env,state)
  t.eq(#env.log.ifdown,0);t.eq(env.backend.guarded,true)
  env.identity_value=string.rep('aa',32);env.changed_value=true;state.phase='RUNNING';pair.save(env,state)
  t.code('PAIR-EXTERNAL-CONFIG-CHANGE',stop,env,state)
  t.eq(#env.log.ifdown,0);t.eq(env.backend.guarded,true)
end)

t.test('a Stop on the reserve with a dead primary waits and stops nothing',function()
  local env,state=session({up={[WG]=false}})
  local read,finish,hold,handover=T.journal_read,T.finish_committed,pair.cleanup_hold,pair.boot_handover
  T.journal_read=function() return canon.object({phase='HELD-ON-RESERVE'}) end
  T.finish_committed=function() return false end
  pair.cleanup_hold=function() return nil end
  pair.boot_handover=function() return false end
  local ok,err=pcall(stop,env,state)
  T.journal_read,T.finish_committed,pair.cleanup_hold,pair.boot_handover=read,finish,hold,handover
  t.truthy(ok,tostring(err and (err.code or err)));t.eq(err,false)
  local saved=pair.read_state(env)
  t.eq({#env.log.ifdown,saved.phase,#saved.owned},{0,'HELD',2});t.eq(env.backend.guarded,true)
end)

t.test('the supervisor Stop path publishes the kept clients and vpn_up',function()
  local env=session()
  t.eq(pair.tick(env,env.backend.settings,env.revision),true)
  local status=t.read(env,env.runtime..'/native-status.json')
  t.eq({status.state,status.original_restored,status.clients_kept,status.vpn_up},{'STOPPED',true,{WG,OVPN},true})
  t.eq(#env.log.ifdown,0)
end)

-- R4 (owner decision 07.11.2026 "Stop = automation only", 08.11.2026): recover() releases like the owner's Stop; before, it
-- stopped every owned client (ROADMAP Lua item 5). No owner marker here: no restart Start, no keep.
t.test('the recovery after a restart follows the Stop rule (R4)',function()
  local env=session({flags={[OVPN]='1'}})
  t.eq(pair.recover(env),true)
  local saved=pair.read_state(env)
  t.eq(env.log.ifdown,{OVPN},'only the non-carrying client the owner had disabled');t.eq(env.log.flags,{OVPN..'=1'})
  t.eq({saved.phase,#saved.owned,saved.clients_kept,saved.kept},{'STOPPED',0,{WG},nil})
  t.eq(env.backend.guarded,false)
end)

t.test('the recovery never leaves the LAN without a tunnel and refuses after an outside change (R4)',function()
  local env=session({flags={[OVPN]='1'},up={[WG]=false}})
  t.eq(pair.recover(env),true)
  t.eq(#env.log.ifdown,0);t.eq(pair.read_state(env).clients_kept,{WG,OVPN})
  t.truthy(logged('PAIR-STOP-KEPT-LAST-TUNNEL: '..OVPN),'logged')
  local env2=session({flags={[OVPN]='1'}})
  env2.identity_value=string.rep('dd',32)
  t.eq(pair.recover(env2),false)
  t.eq(#env2.log.ifdown,0);t.eq(#pair.read_state(env2).owned,2,'the record is kept')
  t.eq(t.read(env2,env2.runtime..'/native-status.json').blockers,{'PAIR-EXTERNAL-NETWORK-CHANGE'})
end)

t.test('the cleanup of a failed Start keeps the old full release',function()
  local env,state=session()
  state.phase='STARTING';pair.save(env,state)
  t.eq(pair.cleanup(env,state),true)
  t.eq(env.log.ifdown,{OVPN,WG});t.eq(pair.read_state(env).clients_kept,nil)
end)

-- Plug-cut test 09.11.2026 (MT3000 alpha12): the boot resume's Start failed (the reserve's provider refused it after the boot) and
-- the full release of the failed Start took BOTH tunnels down. A failed programmatic Start releases by the rule of an owner Stop.
local function failed_start(source)
  local env,state=session({flags={[WG]='1',[OVPN]='1'},up={[OVPN]=false}})
  state.phase='STARTING';pair.save(env,state)
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,
    time=canon.float(env.run.wall()),id=string.rep('12',16),request_source=source})))
  t.eq(pair.tick(env,t.settings(),env.revision),true)
  return env
end
t.test('a failed resume (programmatic) Start keeps the carrying tunnel up (plug-cut test 09.11.2026)',function()
  local env=failed_start('programmatic')
  t.eq(env.log.ifdown,{OVPN},'only the non-carrying reserve the owner had disabled goes down');t.eq(env.up[WG],true,'the carrying primary is never stopped')
  t.eq(pair.read_state(env).phase,'STOPPED')
end)
t.test('the owner own failed Start keeps the old full release',function()
  local env=failed_start('manual')
  t.eq(env.up[WG],false);t.eq(pair.read_state(env).phase,'STOPPED')
end)

t.test('a Start after a kept Stop brings nothing up',function()
  local env,state=session()
  t.eq(stop(env,state),true)
  env.backend.preflight=nil
  local preflight=pair.preflight
  pair.preflight=function() return env.backend.selection end
  local ok,new=pcall(pair.begin,env,env.backend.settings,canon.object({id=string.rep('ee',16),revision=env.revision}))
  pair.preflight=preflight
  t.truthy(ok,tostring(type(new)=='table' and (new.code or canon.encode(new)) or new))
  t.eq({#env.log.ifup,#env.log.flags,new.phase,#new.owned},{0,0,'RUNNING',0})
  t.eq(new.clients_kept,nil)
end)

t.test('release_kept follows the same rule',function()
  local env,state=session()
  state.phase='STOPPED';state.kept=canon.array({WG,OVPN});state.kept_flags=canon.object({[WG]='0',[OVPN]='0'});state.kept_at=canon.float(1)
  pair.release_kept(env,state)
  local saved=pair.read_state(env)
  t.eq({#env.log.ifdown,#saved.owned,saved.clients_kept,saved.kept},{0,0,{WG,OVPN},nil});t.eq(env.backend.guarded,false)
  state.owned=canon.array({WG,OVPN});state.kept=canon.array({WG,OVPN});state.kept_flags=canon.object({[WG]='1',[OVPN]='1'});state.kept_at=canon.float(1)
  state.clients_kept=nil
  pair.release_kept(env,state)
  t.eq(env.log.ifdown,{OVPN});t.eq(pair.read_state(env).clients_kept,{WG})
end)

t.test('the kept record is verified',function()
  local env,state=session()
  t.eq(stop(env,state),true)
  local good=pair.read_state(env)
  for _,bad in ipairs({canon.array({'lan'}),canon.array({WG,WG}),WG}) do
    local s=canon.decode(canon.encode(good));s.clients_kept=bad;pair.save(env,s)
    t.code('PAIR-STATE-UNVERIFIED',pair.read_state,env)
  end
  local s=canon.decode(canon.encode(good));s.phase='RUNNING';s.clients_kept=canon.array({});pair.save(env,s)
  t.code('PAIR-STATE-UNVERIFIED',pair.read_state,env)
end)

t.test('the Python and Lua records agree byte for byte (an empty kept list stays an array)',function()
  local env,state=session({flags={[OVPN]='1'},up={[WG]=false,[OVPN]=false}})
  state.owned=canon.array({OVPN});pair.save(env,state)
  t.eq(stop(env,state),true);t.eq(env.log.ifdown,{OVPN})
  local text=env.run.fs.read(env.persist..'/pair-auto-state.json')
  t.truthy(string.find(text,'"clients_kept":[]',1,true),text)
  t.truthy(string.find(text,'"owned":[]',1,true),text)
end)

t.run()
