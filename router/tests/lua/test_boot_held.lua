-- Power cut with a held journal (MT3000 sysrq-b, 31.10.2026, evidence-alpha13-powercut-held.json):
-- before the cut Auto was on, the journal HELD-ON-RESERVE (OPERATOR-MANUAL), the pair session RUNNING. After the
-- boot the intent (RAM) is gone, the prepared router leaves the VPN clients down (the vendor autostart is off; the
-- pair starts them), the guard refuses an empty device list (UNSAFE-GUARD-DEVICE). Before the fix the pair cleanup
-- failed on every pass, the journal stayed HELD-ON-RESERVE and Start (and the boot resume) was refused
-- TRANSACTION-IN-PROGRESS forever. Now the supervisor starts the pair's own clients, the journal settles without
-- any owner action, and the boot resume's Start succeeds - also across a forward NTP step of the wall clock.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local A=require('auto')
local ctl=require('auto_control')
local pair=require('pair')
local control=require('control_request')
local boot_resume=require('boot_resume')
local durable=require('durable')

-- a router with a RUNNING pair session and a manual switch held on the reserve
-- opts: settle, wg/ovpn (interface names), owned (list), flow ('held' | 'committed'), protected/live (config digests)
local function router(opts)
  opts=opts or {}
  local WG,OVPN=opts.wg or 'wgclient1',opts.ovpn or 'ovpnclient1'
  local IFACE={['wireguard:peer_1']=WG,['openvpn:1_1']=OVPN}
  local env=t.env()
  local B=env.backend
  local up={[WG]=true,[OVPN]=true}
  local up_at={[WG]=-1e9,[OVPN]=-1e9}
  env.names={WG,OVPN}
  local net_log={ifup={},ifdown={}}
  env.up,env.up_at,env.net_log=up,up_at,net_log
  -- the real guard refuses an empty device list
  local guard=B.guard
  B.guard=function(devices,revision)
    if devices~=nil and #devices==0 then error(setmetatable({code='UNSAFE-GUARD-DEVICE'},ctl.Refused),0) end
    return guard(devices,revision)
  end
  B.devices=function() local out={};for _,name in ipairs({OVPN,WG}) do if up[name] then out[#out+1]=name end end;return out end
  -- a channel is healthy only some time after its client came up (probes need fresh samples)
  local settle=opts.settle or 0
  B.health=function(id) local name=IFACE[id];return name~=nil and up[name] and env.run.clock()-up_at[name]>=settle end
  B.recovery_ready=function(id) return B.health(id) end
  local rows=canon.array({canon.object({['.name']=WG,proto='wgclient',auto='0',disabled='0'}),
    canon.object({['.name']=OVPN,proto='ovpnclient',auto='0',disabled='0'})})
  env.rows=rows
  env.live=opts.live or canon.object({})
  env.net={network=function() return canon.decode(canon.encode(rows)) end,
    identity=function() return string.rep('aa',32) end,configs=function() return canon.decode(canon.encode(env.live)) end,
    changed=function(state,observed,skip)  -- net.changed: protected digests against the live ones, minus skip
      local skipped={};for k,v in pairs(skip or {}) do if type(k)=='number' then skipped[v]=true else skipped[k]=v end end
      for name,sha in pairs(state.protected) do if name~='route_policy' and not skipped[name] and observed[name]~=sha then return true end end
      return false
    end,
    client_down=function(name) return not up[name] end,
    ifup=function(name,revision)
      env.run.require_revision(revision)  -- Stop-fenced like forward_dispatch
      net_log.ifup[#net_log.ifup+1]=name;up[name]=true;up_at[name]=env.run.clock()
    end,
    ifdown=function(name) net_log.ifdown[#net_log.ifdown+1]=name;up[name]=false end,
    quiet=function() end,set_disabled=function() end,interface_exists=function(name) return up[name] end}
  local sel=B.selection
  local id=string.rep('11',16)
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,time=canon.float(env.run.wall()),id=id,request_source='manual'})))
  pair.save(env,canon.object({id=id,phase='RUNNING',ran=true,started=canon.float(env.run.wall()-600),revision=env.revision,network_identity=string.rep('aa',32),
    interfaces=canon.object({[WG]='wgclient',[OVPN]='ovpnclient'}),protected=opts.protected or canon.object({}),owned=canon.array(opts.owned or {WG,OVPN}),
    before_flags=canon.object({[WG]='0',[OVPN]='0'}),process_bindings=sel.process_bindings,order=canon.array({'r1','r2'}),policy_hash=t.HEX64,
    policy_roles=pair.policy.proof(sel)}))
  if opts.flow=='committed' then
    -- an automatic switch to the reserve: COMMITTED, reason null
    T.attempt(env,sel,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
      probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
    local j=T.journal_read(env)
    t.eq(j.phase,'COMMITTED','the committed journal before the cut')
  else
    -- the owner's manual switch: HELD-ON-RESERVE / OPERATOR-MANUAL as its stable phase
    T.attempt(env,sel,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),manual_request_id=string.rep('ab',16),
      request_source='manual',pair_destination='target',probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
    local j=T.journal_read(env)
    t.eq({j.phase,j.reason},{'HELD-ON-RESERVE','OPERATOR-MANUAL'},'the held journal before the cut')
  end
  -- the owner's own Start was remembered on flash before
  env.run.fs.write_atomic(env.persist..'/'..boot_resume.MARKER,boot_resume.marker(env.run.wall()-900))
  return env
end

-- the router after sysrq-b: flash kept, RAM (runtime) empty, the tunnels down, no nft guard, the kernel from UCI
local function cut(env)
  for path in pairs(env.run.fs.files) do if string.sub(path,1,#env.runtime+1)==env.runtime..'/' then env.run.fs.files[path]=nil end end
  for _,name in ipairs(env.names) do env.up[name]=false end
  pair.revive_log_reset();pair.handover_log_reset()
  env.backend.guarded=false;env.backend.guard_calls={}
  env.backend.kernel={};for i,x in ipairs(env.backend.uci) do env.backend.kernel[i]=x end
  env.run.mono_now=40  -- uptime when the supervisor starts
  env.slept={}
end

-- today's path (no variant D handover at this boot): the one-per-boot RAM marker of a handover already made is there
local function today(env) env.run.fs.write_atomic(env.runtime..'/'..pair.HANDOVER_FILE,canon.encode(canon.object({state='handed'}))) end

-- the monitor's Start (control_request.start) on this router
local function start_deps(env)
  local fs=env.run.fs
  return {read=function(p) if p=='/proc/sys/kernel/random/uuid' then return ctl.uuid_hex() end;return fs.read(p) end,
    write=function(p,text) fs.write_atomic(p,text) end,exists=function(p) return fs.read(p)~=nil end,
    now=env.run.wall,clock=env.run.clock,runtime=env.runtime,persist=env.persist,
    try_lock=function(fn) return true,fn() end,
    native_policy=function() return canon.encode(env.backend.policy()) end,
    journal=function() return T.journal_read(env) end,auto_blocker=function() return nil end,
    preparation=function() return {checks={}} end,
    read_state=function() return pair.read_state(env) end,intent=function() return pair.intent(env) end}
end
local function resume_of(env)
  local deps=start_deps(env)
  return boot_resume.new({read=deps.read,exists=deps.exists,now=env.run.wall,runtime=env.runtime,persist=env.persist,
    write_ram=function(p,text) env.run.fs.write_atomic(p,text) end,FALLBACK=control.FALLBACK,
    uptime=function() return env.run.clock() end,
    intent=function() return pair.intent(env) end,
    revision=function() return ctl.revision_locked(env) end,
    start=function(arguments) return control.start(deps,arguments) end,
    fallback=function() error('no agent.py here',0) end})
end
local function status(env) return t.read(env,env.runtime..'/native-status.json') or canon.object({}) end

t.test('control: without the fix the held journal never settles and Start is refused forever',function()
  local log=durable.log;durable.log=function() end
  local env=router()
  cut(env)
  local ensure=pair.ensure_devices
  pair.ensure_devices=function() return nil end
  local boot=pair.boot_devices
  pair.boot_devices=function() return nil end
  local ok,err=pcall(function()
    t.eq(A.recover(env),'ready')
    local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
    for _=1,20 do A.iteration(env,ctx);env.run.advance(15) end
    t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE')
    t.eq(status(env).blockers,canon.array({'PAIR-RECOVERY-REQUIRED'}))  -- a12-40: no UNSAFE-GUARD-DEVICE any more (held without a guard)
    local reply=control.start(start_deps(env),canon.object({control_revision=ctl.revision_locked(env),request_source='programmatic'}))
    t.eq(reply.blockers,canon.array({'TRANSACTION-IN-PROGRESS'}))
  end)
  pair.ensure_devices=ensure;pair.boot_devices=boot;durable.log=log
  if not ok then error(err,0) end
end)

t.test('boot recovery starts the pair clients, the held journal settles at once, Start then succeeds',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  t.eq(A.recover(env),'ready')
  durable.log=log
  t.eq(env.net_log.ifup,{'ovpnclient1','wgclient1'},'the pair started its own two clients')
  local j=T.journal_read(env)
  t.eq({j.phase,j.reason},{'ROLLED-BACK','PAIR-STOPPED'})
  t.eq(env.backend.uci,{'r1','r2'});t.eq(env.backend.kernel,{'r1','r2'})
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED')
  -- owner decision 01.11.2026 (variant C): the boot resume will press Start, both clients are up: they stay up
  t.eq(#env.net_log.ifdown,0,'the healthy clients are kept for the boot resume Start')
  t.eq(state.kept,canon.array({'wgclient1','ovpnclient1'}));t.eq(state.kept_flags,canon.object({wgclient1='0',ovpnclient1='0'}))
  t.eq(env.backend.guarded,true,'the guard stays');t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
  for _,call in ipairs(env.backend.guard_calls) do t.truthy(call=='vpn-only' or call=='full') end
  local text=table.concat(lines,'\n')
  t.truthy(string.find(text,'PAIR-RECOVERY-REVIVE: ifup wgclient1',1,true),'logged')
  t.truthy(string.find(text,'BOOT-RECOVERY-STEP: pair cleanup kept wgclient1 ovpnclient1',1,true),text)
  local r=resume_of(env)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  t.eq(pair.intent(env).mode,'on')
end)

------------------------------------------------------------------------------------------------------
-- Owner decision 01.11.2026 (variant C): healthy clients kept across the boot cleanup for the boot resume Start
------------------------------------------------------------------------------------------------------
local function quiet_log() local log=durable.log;durable.log=function() end;return function() durable.log=log end end

t.test('variant C: the next Start adopts the kept clients as owned (flags before the old session), no second ifup',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  t.eq(A.recover(env),'ready')
  local old=pair.read_state(env)
  local r=resume_of(env)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  A.iteration(env,ctx)
  restore()
  local state=pair.read_state(env)
  t.truthy(state.id~=old.id,'a new session');t.eq(state.kept,nil)
  t.eq(state.owned,canon.array({'wgclient1','ovpnclient1'}),'still owned: a later Stop returns them')
  t.eq(state.before_flags,canon.object({wgclient1='0',ovpnclient1='0'}))
  t.eq(env.net_log.ifup,{'ovpnclient1','wgclient1'},'only the revive brought them up')
  t.eq(#env.net_log.ifdown,0)
  -- the owner's Stop of the new session returns them as before
  ctl.stop_latch(env,canon.null);pair.stop_locked(env,ctl.revision_locked(env))
  pair.cleanup(env,state)
  t.eq(env.net_log.ifdown,{'ovpnclient1','wgclient1'})
end)

-- R4 (owner decision 07.11.2026 "Stop = automation only", 08.11.2026): without a keep for the Start the recovery releases the
-- clients like the owner's Stop (Option A); both were enabled before Auto ('0'), so neither is stopped (before: both stopped)
t.test('variant C off: no owner marker, a newer Stop latch, or a client down - the recovery releases by the Stop rule (R4)',function()
  local restore=quiet_log()
  for _,case in ipairs({'no-marker','stop','down'}) do
    local env=router()
    cut(env)
    if case=='no-marker' then env.run.fs.files[env.persist..'/'..boot_resume.MARKER]=nil end
    if case=='stop' then ctl.stop_latch(env,canon.null) end
    if case=='down' then
      local up=env.net.client_down;env.net.client_down=function(name) if name=='ovpnclient1' then return true end;return up(name) end
    end
    t.eq(A.recover(env),'ready')
    local state=pair.read_state(env)
    t.eq(state.phase,'STOPPED',case);t.eq(state.kept,nil,case)
    t.eq(#env.net_log.ifdown,0,case);t.eq({#state.owned,#state.clients_kept},{0,2},case)
    t.eq(env.backend.guarded,false,case)
  end
  restore()
end)

t.test('variant C: without the Start (expiry, Stop, failed boot resume) the kept clients are released by the Stop rule (Option A)',function()
  local restore=quiet_log()
  for _,case in ipairs({'expiry','stop','failed'}) do
    local env=router()
    cut(env)
    t.eq(A.recover(env),'ready')
    t.eq(#pair.read_state(env).kept,2,case)
    local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
    A.iteration(env,ctx)
    t.eq(#env.net_log.ifdown,0,case..': kept while the Start is still coming')
    if case=='expiry' then env.run.advance(pair.KEEP_SECONDS) end
    if case=='stop' then env.run.advance(5);ctl.stop_latch(env,canon.null) end
    if case=='failed' then env.run.fs.write_atomic(env.runtime..'/'..boot_resume.STATE,canon.encode(canon.object({state='FAILED'}))) end
    A.iteration(env,ctx)
    local state=pair.read_state(env)
    -- Option A (07.11.2026): kept_flags '0' - the owner had both enabled: they stay up, ownership ends, the guard goes
    t.eq(#env.net_log.ifdown,0,case);t.eq(state.kept,nil,case);t.eq(state.phase,'STOPPED',case)
    t.eq({#state.owned,#state.clients_kept},{0,2},case)
    local status=t.read(env,env.runtime..'/native-status.json')
    t.eq({status.state,status.vpn_up,#status.clients_kept},{'STOPPED',true,2},case..': the publication says the VPN stays up')
    t.eq(env.backend.guarded,false,case..': guard removed')
  end
  restore()
end)

t.test('variant C: an unaccepted key refuses the Start, the kept clients go as after any failed resume',function()
  local restore=quiet_log()
  local env=router({flow='committed'})
  cut(env)
  env.backend.health=function(id) return env.up[({['wireguard:peer_1']='wgclient1',['openvpn:1_1']='ovpnclient1'})[id]] end
  env.backend.recovery_ready=function(id) return env.backend.health(id) end
  t.eq(A.recover(env),'ready')
  local old=pair.read_state(env)
  t.truthy(old.kept~=nil,'the fixture keeps the clients')
  env.backend.key_unaccepted=function() return 'SERVER-KEY-UNACCEPTED' end
  local r=resume_of(env);local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  A.iteration(env,ctx)
  local intent=pair.intent(env)
  t.eq({intent.mode,intent.failure_code},{'off','SERVER-KEY-UNACCEPTED'})
  t.eq(pair.read_state(env).id,old.id,'no new session');t.truthy(pair.read_state(env).kept~=nil);t.eq(#env.net_log.ifdown,0)
  env.run.fs.write_atomic(env.runtime..'/'..boot_resume.STATE,canon.encode(canon.object({state='FAILED'})))
  A.iteration(env,ctx)
  restore()
  -- Option A (07.11.2026): released by the rule of an owner Stop - both were enabled before (kept_flags '0'): they stay up
  t.eq(pair.read_state(env).kept,nil);t.eq(#env.net_log.ifdown,0,'never stopped: the LAN keeps its tunnels')
  t.eq(#pair.read_state(env).clients_kept,2)
end)

t.test('variant C: a key on the idle reserve does not stop the Start (owner 05.11.2026)',function()
  local restore=quiet_log()
  local env=router({flow='committed'})
  cut(env)
  env.backend.health=function(id) return env.up[({['wireguard:peer_1']='wgclient1',['openvpn:1_1']='ovpnclient1'})[id]] end
  env.backend.recovery_ready=function(id) return env.backend.health(id) end
  t.eq(A.recover(env),'ready')
  local old=pair.read_state(env)
  t.truthy(old.kept~=nil,'the fixture keeps the clients')
  env.backend.key_unaccepted=function(profiles) for _,x in ipairs(profiles) do if x=='openvpn:1_1' then return 'SERVER-KEY-UNACCEPTED' end end end
  local r=resume_of(env);local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  A.iteration(env,ctx)
  restore()
  t.eq(pair.intent(env).failure_code,nil);t.eq(pair.read_state(env).phase,'RUNNING');t.truthy(pair.read_state(env).id~=old.id)
end)

t.test('variant C: an owner Stop of a running session never keeps; the kept fields are validated',function()
  local restore=quiet_log()
  local env=router()
  local state=pair.read_state(env)
  env.run.mono_now=40
  local revision=ctl.revision_locked(env);pair.stop_locked(env,revision)
  t.eq(pair.cleanup(env,state,revision),true)
  t.eq(env.net_log.ifdown,{'ovpnclient1','wgclient1'})
  restore()
  t.eq(pair.read_state(env).kept,nil)
  local bad=pair.read_state(env);bad.phase='RUNNING';bad.kept=canon.array({'wgclient1'});bad.kept_flags=canon.object({wgclient1='0'});bad.kept_at=1
  pair.save(env,bad)
  t.code('PAIR-STATE-UNVERIFIED',pair.read_state,env)
  bad.phase='STOPPED';bad.kept_flags=canon.object({wgclient1='2'});pair.save(env,bad)
  t.code('PAIR-STATE-UNVERIFIED',pair.read_state,env)
  bad.kept_flags=canon.object({wgclient1='1'});pair.save(env,bad)
  t.eq(pair.read_state(env).kept_flags.wgclient1,'1')
end)

------------------------------------------------------------------------------------------------------
-- Owner decision 01.11.2026 (variant D): a completed switch on the reserve is handed over to the boot resume Start
------------------------------------------------------------------------------------------------------
-- the primary is not proven yet after the boot (no fresh probes), the reserve is healthy
local function reserve_only(env)
  local sel=env.backend.selection
  local primary={ok=false}
  env.backend.health=function(id) if id==sel.target.id then return env.up['ovpnclient1'] end;return primary.ok and env.up['wgclient1'] end
  env.backend.recovery_ready=function(id) return env.backend.health(id) end
  return primary
end
local function fresh_ctx() return {last_return=0,consumed=canon.object({}),last_attempt=0} end

t.test('variant D: the held reserve is handed over at once; Start adopts it (COMMITTED BOOT-RESERVE-ADOPTED); the return policy brings the primary back',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  local primary=reserve_only(env)
  t.eq(A.recover(env),'ready')
  local old=pair.read_state(env);local held=T.journal_read(env)
  t.eq(old.phase,'STOPPED');t.eq(old.handover.tx,held.tx);t.eq(old.handover.order,canon.array({'r1','r2'}))
  t.eq({held.phase,held.reason},{'HELD-ON-RESERVE','OPERATOR-MANUAL'},'the journal is untouched until the Start')
  t.eq(env.backend.uci,{'r2','r1'},'traffic stays on the reserve');t.eq(env.backend.guarded,true,'the guard stays')
  t.eq(#env.net_log.ifdown,0)
  local ctx=fresh_ctx()
  A.iteration(env,ctx)
  t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE','nothing else finishes the journal while the Start is coming')
  t.eq(resume_of(env).tick(),'WAITING','Start accepted without the primary proof');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  A.iteration(env,ctx)
  restore()
  local j=T.journal_read(env);local state=pair.read_state(env)
  t.eq({j.phase,j.reason,j.tx},{'COMMITTED','BOOT-RESERVE-ADOPTED',held.tx})
  t.eq({j.boot_adopted.session,j.boot_adopted.from_phase,j.boot_adopted.from_reason},{state.id,'HELD-ON-RESERVE','OPERATOR-MANUAL'})
  t.eq(j.manual_request_id,nil,'automatic from here')
  t.eq(state.phase,'RUNNING');t.truthy(state.id~=old.id);t.eq(state.order,canon.array({'r1','r2'}),'the old session order')
  t.eq(state.owned,canon.array({'wgclient1','ovpnclient1'}));t.eq(state.handover,nil)
  t.eq(env.backend.uci,{'r2','r1'});t.eq(env.net_log.ifup,{'ovpnclient1','wgclient1'},'no second ifup')
  -- the normal committed return policy: the primary proven, min_dwell counted from the adoption
  primary.ok=true
  A.iteration(env,ctx)
  t.eq(T.journal_read(env).phase,'COMMITTED','min_dwell from the adoption')
  env.run.advance(61)
  A.iteration(env,ctx)
  j=T.journal_read(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(env.backend.uci,{'r1','r2'});t.eq(pair.read_state(env).phase,'RUNNING')
end)

-- 01.11.2026 (MT3000 beta3 cut: no handover, no reason): bounded retry on every cleanup pass, each refusal logged once
local function handover_lines(lines)
  local out={};for _,l in ipairs(lines) do local r=string.match(l,'^BOOT%-RECOVERY%-STEP: handover refused (.-) at ') if r then out[#out+1]=r end end;return out
end

t.test('variant D retry: the reserve not healthy yet at the first pass - refused once in the log, handed over on a later pass',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  reserve_only(env)
  local probe=env.backend.health
  local ready=false
  env.backend.health=function(id) if id==env.backend.selection.target.id and not ready then return nil end;return probe(id) end
  t.eq(A.recover(env),'ready')
  t.eq(pair.read_state(env).phase,'HELD');t.eq(pair.read_state(env).handover,nil)
  local ctx=fresh_ctx()
  for _=1,3 do env.run.advance(2);A.iteration(env,ctx) end
  t.eq(handover_lines(lines),{'RESERVE-HEALTH UNKNOWN'},'one line per reason, not per pass')
  ready=true
  env.run.advance(2);A.iteration(env,ctx)
  durable.log=log
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED');t.truthy(state.handover~=nil,'handed over on a later pass')
  t.eq(t.read(env,env.runtime..'/'..pair.HANDOVER_FILE).state,'handed')
end)

-- a12-5 bounded wait (MT3000 plug P3 on alpha12-4, cycle 1: PRIMARY-PROVEN, then the damped return hold, Auto back at 351 s):
-- a proven primary refuses only for PRIMARY_GRACE s from the first check; then the proven reserve is handed over. History kept.
t.test('a12-5: the primary grace, then the first working channel; the refusal history survives the rewrites',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  local primary=reserve_only(env)
  local probe=env.backend.health
  local ready=false
  env.backend.health=function(id) if id==env.backend.selection.target.id and not ready then return nil end;return probe(id) end
  env.backend.recovery_ready=function(id) return env.backend.health(id) end
  t.eq(A.recover(env),'ready')
  local ctx=fresh_ctx()
  -- the return to the proven primary waits for its damped return hold (cycle 1: 120 s): finish_committed holds the reserve
  local finish=T.finish_committed
  T.finish_committed=function() return false end
  primary.ok=true;ready=true
  env.run.advance(2);A.iteration(env,ctx)
  t.eq(pair.read_state(env).handover,nil,'inside the grace the proven primary still wins')
  env.run.advance(pair.PRIMARY_GRACE-10);A.iteration(env,ctx)
  t.eq(pair.read_state(env).handover,nil)
  t.eq(handover_lines(lines),{'RESERVE-HEALTH UNKNOWN','PRIMARY-PROVEN'})
  env.run.advance(10);A.iteration(env,ctx)
  T.finish_committed=finish
  durable.log=log
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED');t.truthy(state.handover~=nil,'the grace is over: the first working channel is kept')
  local marker=t.read(env,env.runtime..'/'..pair.HANDOVER_FILE)
  local f=canon.float
  t.eq({marker.state,marker.first,marker.reason,marker.reason_at},{'handed',f(40),'PRIMARY-PROVEN',f(42)})
  t.eq(#marker.history,2)
  t.eq({marker.history[1].reason,marker.history[1].at,marker.history[2].reason,marker.history[2].at},{'RESERVE-HEALTH UNKNOWN',f(40),'PRIMARY-PROVEN',f(42)})
end)

-- a12-6 (MT3000 plug P3 #1 on alpha12-5: 'KERNEL KERNEL-POLICY-UNVERIFIED' from uptime 77 s for 10 min, the only reason in the
-- history, no log of which check): the refusal reason carries attest_policy's site. Python: test_a126_a_kernel_refusal_names...
t.test('a12-6: a kernel refusal names the failing check',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  reserve_only(env)
  env.backend.attest_policy=function() return canon.object({verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED',site='diag:VENDOR-WORKER-BUSY'}) end
  A.recover(env)
  durable.log=log
  t.eq(handover_lines(lines)[1],'KERNEL KERNEL-POLICY-UNVERIFIED@diag:VENDOR-WORKER-BUSY')
  local marker=t.read(env,env.runtime..'/'..pair.HANDOVER_FILE)
  t.eq(marker.history[1].reason,'KERNEL KERNEL-POLICY-UNVERIFIED@diag:VENDOR-WORKER-BUSY')
end)

-- a12-6 root cause (MT3000 plug P3 on alpha12-5, read-only probes at uptime 91/153/214 s): after the cold boot the mangle table had
-- no route-policy graph; nothing rebuilt it while the journal was held on the reserve. The boot handover rebuilds the stock graph of
-- the committed order once per boot (unrouted kernel only) and hands over. Python: test_a126_the_missing_kernel_graph_is_rebuilt...
local function kernel_world(env,busy)
  env.backend.kernel={}  -- the graph is missing after the boot (rtp2.sh exits without the stock vpn-client boot)
  env.applied=0
  local apply=env.backend.apply
  env.backend.apply=function(write_command) env.applied=env.applied+1;return apply(write_command) end
  -- the two methods of backend.lua (MT3000, unrouted kernel, vendor lock free; recovery_prefix + apply)
  env.backend.boot_kernel_unrouted=function() return #env.backend.kernel==0 and busy~=true end
  env.backend.boot_rebuild=function() env.backend.apply() end
  return function() end
end

t.test('a12-6: the missing kernel graph is rebuilt once, then the reserve is handed over',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  reserve_only(env)
  local undo=kernel_world(env)
  A.recover(env)
  undo();durable.log=log
  t.eq(env.applied,1)
  t.eq(env.backend.kernel,env.backend.uci,'the committed (reserve) order, unchanged')
  local rebuilt=false
  for _,l in ipairs(lines) do if string.find(l,'pair cleanup rebuilt the missing kernel route policy on the reserve',1,true) then rebuilt=true end end
  t.truthy(rebuilt,'logged')
  t.eq(table.concat(handover_lines(lines),"|"),"")
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED');t.truthy(state.handover~=nil,'handed over in the pass that rebuilt the graph')
end)

t.test('a12-6: the rebuild is tried once per boot and never over a routed or busy kernel',function()
  -- the vendor lock busy: no rebuild
  local restore=quiet_log()
  local env=router()
  cut(env)
  reserve_only(env)
  local undo=kernel_world(env,true)
  A.recover(env)
  undo()
  t.eq(env.applied,0)
  t.eq(pair.read_state(env).handover,nil)
  -- rtp2.sh that builds nothing: not repeated in this boot
  env=router()
  cut(env)
  reserve_only(env)
  undo=kernel_world(env)
  env.backend.apply=function() env.applied=env.applied+1 end
  A.recover(env)
  local ctx=fresh_ctx()
  local finish=T.finish_committed
  T.finish_committed=function() return false end
  for _=1,3 do env.run.advance(2);A.iteration(env,ctx) end
  T.finish_committed=finish
  undo()
  t.eq(env.applied,1,'once per boot')
  t.eq(pair.read_state(env).handover,nil)
  -- a routed graph the attestation refuses is never overwritten
  env=router()
  cut(env)
  reserve_only(env)
  undo=kernel_world(env)
  env.backend.kernel={'r2','r1'}
  A.recover(env)
  undo();restore()
  t.eq(env.applied,0)
end)

-- a12-7 (MT3000 plug P3 on alpha12-6, read-only probe 11.11.2026 00:53): attest_policy(preflight selection) fails
-- static-source-binding:None on the router (choose() has no live kernel bindings) while attest_policy() of the live selection
-- verifies: adoptable() refused BOOT-RESERVE-UNVERIFIED, the handover was released and handed over again for the whole resume window.
-- Python: test_a127_the_start_adopts_with_the_live_kernel_proof_not_the_preflight_selection.
t.test('a12-7: the Start adopts with the live kernel proof, not the preflight selection',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  reserve_only(env)
  local live=env.backend.attest_policy
  env.backend.attest_policy=function(sel)
    if sel~=nil and (sel.source.kernel_binding==nil or sel.target.kernel_binding==nil) then
      return canon.object({verified=false,repairable_missing=false,code='KERNEL-POLICY-UNVERIFIED',site='static-source-binding:None'})
    end
    return live(sel)
  end
  local preflight=env.backend.pair_preflight
  if preflight then
    env.backend.pair_preflight=function(settings)
      local s=preflight(settings);s.source.kernel_binding=nil;s.target.kernel_binding=nil;return s
    end
  end
  t.eq(A.recover(env),'ready')
  local held=T.journal_read(env)
  t.truthy(pair.read_state(env).handover~=nil,'handed over')
  local ctx=fresh_ctx()
  A.iteration(env,ctx)
  resume_of(env).tick()
  A.iteration(env,ctx)
  restore()
  local j=T.journal_read(env)
  t.eq({j.phase,j.reason,j.tx},{'COMMITTED','BOOT-RESERVE-ADOPTED',held.tx})
end)

-- a12-8 FAST BOOT core (owner 11.11.2026): after a boot with a settled journal, the owner's Auto wanted and boot_mode 'fast' (default),
-- the stock route policy of the saved order is built at once (pair.boot_fast_carry). Python: test_fast_boot.py.
local function fast_world(opts)
  opts=opts or {}
  local env=t.env()
  env.rebuilds=0
  -- a12-10: boot_fast_carry is a thin wrapper of early_carry_once (carry.lock + early_carry); the graph is built by carry_build on an
  -- unrouted kernel once a tunnel of the pair exists; the quick probe (recheck) picks the carrier; health is never called
  local routed=opts.routed==true
  env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id','boot-fast\n')
  env.run.mono_now=80  -- a12-10: the early carry acts in the first 600 s of uptime (the field: ~75 s)
  env.backend.carry_platform=function() return true end
  env.backend.carry_pair=function() return {{id='A',interface='wgclient1'},{id='B',interface='wgclient2'}} end
  env.backend.tunnel_up=function() return opts.up~=false end
  env.backend.carry_view=function()
    if not routed then error(setmetatable({code='BOOT-CARRY-GRAPH'},ctl.Refused),0) end
    return {profiles={'A','B'},tunnels={'1','2'},kernel_first='1'}
  end
  env.backend.carry_build=function()
    env.rebuilds=env.rebuilds+1
    if opts.fail then error(setmetatable({code='COMMAND-FAILED'},ctl.Refused),0) end
    routed=true;return true
  end
  env.backend.recheck=function() return true end
  env.backend.carry_swap=function() end
  env.backend.boot_kernel_unrouted=function() return not routed end
  env.backend.boot_rebuild=function() env.rebuilds=env.rebuilds+1 end
  if opts.mode then env.backend.settings.boot_mode=opts.mode end
  if opts.wanted~=false then env.run.fs.write_atomic(env.persist..'/'..boot_resume.MARKER,boot_resume.marker(env.run.wall()-900)) end
  if opts.stopped then
    env.run.fs.write_atomic(env.persist..'/native-stop.json',canon.encode(canon.object({requested=canon.float(env.run.wall()-10),request_source='manual'})))
  end
  return env
end

t.test('a12-8: fast boot - the saved order is built at once when Auto is wanted (default fast)',function()
  local restore=quiet_log()
  local lock,unlock=pair.carry_lock,pair.carry_unlock
  pair.carry_lock=function() return 'lock' end;pair.carry_unlock=function() end
  -- {opts, carried, builds}: a routed kernel carries without a build (a12-10); no tunnel up: nothing
  for _,case in ipairs({{{},true,1},{{mode='fast'},true,1},{{mode='bogus'},true,1},{{mode='same'},false,0},{{wanted=false},false,0},
                        {{stopped=true},false,0},{{routed=true},true,0},{{up=false},false,0}}) do
    local env=fast_world(case[1])
    t.eq(pair.boot_fast_carry(env),case[2],canon.encode(canon.object(case[1])))
    t.eq(env.rebuilds,case[3])
  end
  local env=fast_world({fail=true})
  t.eq(pair.boot_fast_carry(env),false,'a failed rebuild is reported, never raised')
  t.eq(env.rebuilds,1)
  pair.carry_lock,pair.carry_unlock=lock,unlock
  restore()
  t.eq({pair.boot_mode(canon.object({})),pair.boot_mode(canon.object({boot_mode='same'})),pair.boot_mode(canon.object({boot_mode='SAME'}))},{'fast','same','fast'})
end)

t.test('a12-8/a12-10: fast boot - the supervisor start runs the early carry once for both journal paths',function()
  local restore=quiet_log()
  local lock,unlock=pair.carry_lock,pair.carry_unlock
  pair.carry_lock=function() return 'lock' end;pair.carry_unlock=function() end
  local env=fast_world()
  A.recover(env)
  t.eq(env.rebuilds,1,'no journal: built once')
  -- a12-10: a held reserve also gets ONE early carry at the supervisor start (the handover undoes a swap first, later)
  env=router()
  cut(env)
  local once=pair.early_carry_once;local calls=0
  pair.early_carry_once=function(e) calls=calls+1;return 'WAIT' end
  A.recover(env)
  pair.early_carry_once=once
  pair.carry_lock,pair.carry_unlock=lock,unlock
  restore()
  t.eq(calls,1,'HELD-ON-RESERVE journal: called once')
end)

t.test('a12-8: boot-carry marker once per boot (the Telegram boot message input)',function()
  local env=t.env()
  env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id','b1\n')
  t.eq(pair.boot_carry(env,canon.object({id='wireguard:peer_1',name='WG NL'}),'source'),true)
  local row=t.read(env,env.runtime..'/'..pair.BOOT_CARRY_FILE)
  t.eq({row.profile,row.name,row.primary,row.boot_id},{'wireguard:peer_1','WG NL',true,'b1'})
  t.eq(pair.boot_carry(env,canon.object({id='openvpn:1_1'}),'target'),false,'once per boot')
  env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id','b2\n')
  t.eq(pair.boot_carry(env,canon.object({id='openvpn:1_1'}),'target'),true,'a new boot writes again')
  row=t.read(env,env.runtime..'/'..pair.BOOT_CARRY_FILE)
  t.eq({row.name,row.primary},{'openvpn:1_1',false})
end)

t.test('a12-5: the refusal history is bounded and a repeat adds nothing',function()
  local marker=canon.object({})
  for i=0,pair.HANDOVER_HISTORY+2 do marker.history=pair.history_add(marker,'R'..i,i) end
  t.eq(#marker.history,pair.HANDOVER_HISTORY);t.eq(marker.history[1].reason,'R3')
  t.eq(#pair.history_add(marker,'R'..(pair.HANDOVER_HISTORY+2),99),pair.HANDOVER_HISTORY)
  local one=pair.history_add(canon.object({history='junk'}),'X',1)
  t.eq({#one,one[1].reason},{1,'X'})
end)

t.test('variant D retry: the primary client still connecting does not block the handover; all owned clients are kept',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  reserve_only(env)
  local down=env.net.client_down
  env.net.client_down=function(name) if name=='wgclient1' then return true end;return down(name) end
  t.eq(A.recover(env),'ready')
  restore()
  local state=pair.read_state(env)
  t.truthy(state.handover~=nil);t.eq(state.kept,canon.array({'wgclient1','ovpnclient1'}))
end)

t.test('HOR-1a: the retry goes on past the old 60 s for the whole resume window (vendor settling 150 s); the Start then adopts the reserve',function()
  -- PC power-cut matrix 10.11.2026: HANDOVER_WAIT=60 s refused the handover for good, every resume Start got TRANSACTION-IN-PROGRESS
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  reserve_only(env)
  local probe=env.backend.health
  local ready=false
  env.backend.health=function(id) if id==env.backend.selection.target.id and not ready then return false end;return probe(id) end
  t.eq(A.recover(env),'ready')
  local ctx=fresh_ctx()
  for _=1,8 do env.run.advance(10);A.iteration(env,ctx) end
  t.eq(t.read(env,env.runtime..'/'..pair.HANDOVER_FILE).state,'waiting','still waiting after 80 s')
  t.eq(t.read(env,env.runtime..'/'..pair.HANDOVER_FILE).reason,'RESERVE-HEALTH false','MT3000 P3: the refusal reason is kept in the RAM marker')
  t.eq(pair.read_state(env).phase,'HELD')
  ready=true
  env.run.advance(2);A.iteration(env,ctx)
  durable.log=log
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED');t.truthy(state.handover~=nil,'handed over when the reserve became usable')
  t.eq(handover_lines(lines),{'RESERVE-HEALTH false'},'one line per reason, no WAIT-OVER')
  t.eq(control.start(start_deps(env),canon.object({control_revision=ctl.revision_locked(env),request_source='programmatic'})).accepted,true)
end)

t.test('HOR-1a: past the boot window the handover still comes while the boot resume presses (its hour and the 10-min retries); not after SKIPPED or a failed restart resume',function()
  local restore=quiet_log()
  for _,case in ipairs({{'WAITING','TRANSACTION-IN-PROGRESS','boot',true},{'FAILED','TRANSACTION-IN-PROGRESS','boot',true},
                        {'SKIPPED','AUTO-RESUME-STOPPED','boot',false},{'FAILED','TRANSACTION-IN-PROGRESS','supervisor-restart',false},
                        {'FAILED','JOURNAL-INTEGRITY-FAILED','boot',false}}) do
    local env=router()
    cut(env)
    reserve_only(env)
    local probe=env.backend.health
    local ready=false
    env.backend.health=function(id) if id==env.backend.selection.target.id and not ready then return false end;return probe(id) end
    t.eq(A.recover(env),'ready')
    local ctx=fresh_ctx()
    env.run.advance(1000)  -- uptime past BOOT_KEEP_UPTIME (900)
    env.run.fs.write_atomic(env.runtime..'/'..boot_resume.STATE,canon.encode(canon.object({state=case[1],code=case[2],attempts=40,time=canon.float(env.run.wall()),trigger=case[3],supervisor=canon.null})))
    ready=true
    A.iteration(env,ctx)
    local state=pair.read_state(env)
    -- a12-70 (A70-HANG B): past HOLD_FALLBACK_BOUND of the hold the working reserve is handed over by the bounded fallback
    -- (handover.fallback) even without the resume; the boot handover itself still follows the resume window
    local fallback=state.handover~=nil and state.handover.fallback==true
    t.eq(state.handover~=nil and not fallback,case[4],case[1]..' '..case[2]..' '..case[3])
    t.eq(state.phase,'STOPPED')
    if not case[4] then t.eq(fallback,true,'the hold does not last for ever') end
  end
  restore()
end)

t.test('HOR-1b: under hold_reserve a proven primary does not refuse the handover (the policy keeps the reserve); healthy_primary still returns',function()
  local restore=quiet_log()
  for _,policy in ipairs({'hold_reserve','healthy_primary'}) do
    local env=router()
    cut(env)
    local primary=reserve_only(env)
    primary.ok=true
    env.backend.settings.recovery_return_policy=policy
    t.eq(A.recover(env),'ready')
    local state=pair.read_state(env)
    if policy=='hold_reserve' then
      t.eq(state.phase,'STOPPED',policy);t.truthy(state.handover~=nil,policy)
      local ctx=fresh_ctx()
      t.eq(resume_of(env).tick(),'WAITING');A.iteration(env,ctx)
      local j=T.journal_read(env)
      t.eq({j.phase,j.reason},{'COMMITTED','BOOT-RESERVE-ADOPTED'},policy);t.eq(env.backend.uci,{'r2','r1'},'the policy keeps the reserve')
      t.eq(pair.read_state(env).phase,'RUNNING')
    else
      t.eq(state.handover,nil,policy)
    end
  end
  restore()
end)

t.test('HOR-1b: under hold_reserve the cleanup returns from a reserve proven failed to a proven primary (F-80 rescue); healthy_primary keeps PAIR-STOPPED',function()
  for _,c in ipairs({{'hold_reserve',false,'RESERVE-FAILED-PRIMARY-VERIFIED'},{'hold_reserve',nil,'PAIR-STOPPED'},{'healthy_primary',false,'PAIR-STOPPED'}}) do
    local env=router()
    env.backend.settings.recovery_return_policy=c[1]
    local health=c[2]
    env.backend.health=function(id) if id==env.backend.selection.target.id then return health end;return true end
    local state=pair.read_state(env);local value=T.journal_read(env)
    t.eq(pair.cleanup_reason(env,state,value,nil),c[3],c[1]..' '..tostring(c[2]))
    t.eq(pair.cleanup_reason(env,state,value,env.revision),'PAIR-STOPPED','an owner Stop: as before')
  end
end)

t.test('RN: a renumbered WireGuard peer while Auto runs on the reserve is re-adopted; the journal stays, the guard stays VPN-only',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router({flow='committed'})
  local ctx=fresh_ctx()
  local old=pair.read_state(env);local held=T.journal_read(env)
  t.eq(old.phase,'RUNNING');t.eq(env.backend.uci,{'r2','r1'},'on the reserve')
  env.net.identity=function() return string.rep('bb',32) end  -- GL renumbered the peer: a new network identity
  A.iteration(env,ctx)
  local state=pair.read_state(env)
  t.eq(state.phase,'STOPPED');t.eq({state.handover.tx,state.handover.readopt},{held.tx,true})
  t.eq(state.operator_resolution.reason,'AUTOMATIC-EXTERNAL-CHANGE-READOPT')
  local intent=pair.intent(env);t.eq(intent.mode,'on');t.truthy(intent.id~=old.id,'a new request')
  A.iteration(env,ctx)
  durable.log=log
  state=pair.read_state(env)
  t.eq(state.phase,'RUNNING');t.eq(state.id,intent.id);t.eq(state.handover,nil);t.eq(state.network_identity,string.rep('bb',32))
  local j=T.journal_read(env)
  t.eq({j.phase,j.tx,j.confirmed},{held.phase,held.tx,held.confirmed},'the journal stays as the switch left it')
  t.eq(j.boot_adopted,nil);t.eq(env.backend.uci,{'r2','r1'});t.eq(#env.net_log.ifdown,0,'no client stopped')
  local found=false;for _,l in ipairs(lines) do if string.find(l,'PAIR-OUTSIDE-CHANGE-ADOPTED',1,true) then found=true end end
  t.truthy(found,'the adoption is told')
end)

t.test('review v032: a re-adoption that cannot be adopted keeps Auto on and HELD with its readopt code (no boot code, no fail_request)',function()
  local restore=quiet_log()
  local env=router({flow='committed'})
  local ctx=fresh_ctx()
  local old=pair.read_state(env)
  env.net.identity=function() return string.rep('bb',32) end
  A.iteration(env,ctx)
  t.eq(pair.read_state(env).handover.readopt,true)
  env.backend.attest_policy=function() return canon.object({verified=false,code='KERNEL-POLICY-UNVERIFIED'}) end  -- the route not proven at begin
  A.iteration(env,ctx)
  restore()
  local state=pair.read_state(env);local intent=pair.intent(env)
  t.eq({state.phase,state.recovery_error,state.id},{'HELD','PAIR-EXTERNAL-NETWORK-CHANGE',old.id})
  t.eq(state.handover,nil)
  t.eq({intent.mode,intent.id},{'on',old.id},'Auto stays on: the old request');t.eq(intent.failure_code,nil)
  t.eq(t.read(env,env.runtime..'/'..pair.HANDOVER_FILE),nil,'the boot marker untouched')
  t.eq(pair.retry_readopt(env,state),true,'the next outside-change pass tries again')
end)

t.test('review v055: an identity refusal of the adoption is not retried (no handover loop)',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  reserve_only(env)
  t.eq(A.recover(env),'ready')
  t.truthy(pair.read_state(env).handover~=nil)
  t.eq(resume_of(env).tick(),'WAITING')
  local adoptable=pair.adoptable
  pair.adoptable=function(e,s,v,p,why) why[#why+1]='IDENTITY';return nil end
  A.iteration(env,fresh_ctx())
  pair.adoptable=adoptable
  restore()
  t.eq(t.read(env,env.runtime..'/'..pair.HANDOVER_FILE).state,'handed','no second handover this boot')
  t.eq(pair.read_state(env).phase,'HELD')
end)

t.test('RN: re-adoption on the reserve needs the kernel route on the reserve (not its health) and this policy\'s journal',function()
  for _,case in ipairs({'reserve-down','kernel','other-hash'}) do
    local env=router({flow='committed'})
    if case=='reserve-down' then local sel=env.backend.selection;local h=env.backend.health;env.backend.health=function(id) if id==sel.target.id then return false end;return h(id) end end
    if case=='kernel' then env.backend.attest_policy=function() return canon.object({verified=false,code='KERNEL-POLICY-UNVERIFIED'}) end end
    if case=='other-hash' then local j=T.journal_read(env);t.eq(pair.reserve_readopt(env,canon.object({order=canon.array({'r1','r2'}),policy_hash=string.rep('cd',32)})),nil,case);local _=j end
    if case~='other-hash' then
      env.net.identity=function() return string.rep('bb',32) end
      A.iteration(env,fresh_ctx())
      local state=pair.read_state(env)
      if case=='reserve-down' then
        -- final matrix 10.11.2026 (dsx-135-3): a reserve that is down is still re-adopted (the running session rescues it)
        t.eq(state.phase,'STOPPED',case);t.eq(state.handover.readopt,true,case)
      else
        t.eq({state.phase,state.recovery_error},{'HELD','PAIR-EXTERNAL-NETWORK-CHANGE'},case);t.eq(state.handover,nil,case)
      end
    end
  end
end)

t.test('variant D: every refusal names its reason (kernel, order, primary proven, no marker)',function()
  for _,case in ipairs({'kernel','primary','marker'}) do
    local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
    local env=router()
    cut(env)
    local primary=reserve_only(env)
    if case=='kernel' then env.backend.kernel={'r1','r2'} end
    if case=='primary' then primary.ok=true end
    if case=='marker' then env.run.fs.files[env.persist..'/'..boot_resume.MARKER]=nil end
    A.recover(env)
    durable.log=log
    local got=handover_lines(lines)[1] or ''
    local want=({kernel='KERNEL ',primary='PRIMARY-PROVEN',marker='AUTO-RESUME-NOT-REQUESTED'})[case]
    t.truthy(string.find(got,want,1,true)==1,case..': '..got)
  end
end)

t.test('variant D off: an unhealthy reserve, an unverified kernel, a proven primary, no marker - today\'s path',function()
  local restore=quiet_log()
  for _,case in ipairs({'reserve-down','kernel','primary-proven','no-marker'}) do
    local env=router()
    cut(env)
    local primary=reserve_only(env)
    if case=='reserve-down' then env.backend.health=function() return false end end
    if case=='kernel' then env.backend.kernel={'r1','r2'} end
    if case=='primary-proven' then primary.ok=true end
    if case=='no-marker' then env.run.fs.files[env.persist..'/'..boot_resume.MARKER]=nil end
    t.eq(A.recover(env),'ready')
    local state=pair.read_state(env)
    t.eq(state.handover,nil,case)
    if case=='primary-proven' then  -- returns at once, as today
      t.eq(T.journal_read(env).phase,'ROLLED-BACK',case)
    elseif case~='kernel' then
      t.eq(state.phase,'HELD',case);t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE',case)
    end
  end
  restore()
end)

t.test('variant D: a reserve that fails the fresh check at Start - the request fails, the old session is HELD, today\'s path',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  reserve_only(env)
  t.eq(A.recover(env),'ready')
  t.truthy(pair.read_state(env).handover~=nil)
  t.eq(resume_of(env).tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  env.backend.health=function() return false end  -- the reserve dropped before the new session began
  A.iteration(env,fresh_ctx())
  restore()
  local intent=pair.intent(env)
  t.eq({intent.mode,intent.failure_code},{'off','BOOT-RESERVE-UNVERIFIED'})
  local state=pair.read_state(env)
  t.eq(state.phase,'HELD');t.eq(state.handover,nil);t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE','not adopted')
end)

-- Review 05.11.2026: the resume's Start meets the same refusal as the owner's: no exception for a power cut. Python: test_boot_held.py.
-- step: seconds between the ticks (the owner's hour of 09.11.2026 needs big steps to reach FAILED)
local function run_resume(env,step)
  local r=resume_of(env);local ctx=fresh_ctx();local final
  for _=1,(step and 80 or 20) do
    final=r.tick()
    if final=='FAILED' then break end
    A.iteration(env,ctx)
    env.run.advance(step or boot_resume.EVERY)
  end
  return final
end

t.test('a key on the idle primary: the boot resume adopts the reserve, no return onto the primary until the owner\'s word',function()
  local restore=quiet_log()
  local env=router()
  cut(env)
  local primary=reserve_only(env)
  t.eq(A.recover(env),'ready')
  local held=T.journal_read(env)
  local bad={['wireguard:peer_1']=true}
  env.backend.key_unaccepted=function(profiles) for _,x in ipairs(profiles) do if bad[x] then return 'SERVER-KEY-UNACCEPTED' end end end
  local ctx=fresh_ctx()
  t.eq(resume_of(env).tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  A.iteration(env,ctx)
  local j=T.journal_read(env);local state=pair.read_state(env)
  t.eq({j.phase,j.reason,j.tx},{'COMMITTED','BOOT-RESERVE-ADOPTED',held.tx});t.eq(state.phase,'RUNNING')
  t.truthy(state.selected_policy~=nil,'the route is proved: no BLOCKED first pass');t.eq(env.backend.uci,{'r2','r1'})
  primary.ok=true
  env.run.advance(61)
  A.iteration(env,ctx)
  t.eq(T.journal_read(env).phase,'COMMITTED','a healthy primary with its key unaccepted: no return');t.eq(env.backend.uci,{'r2','r1'})
  bad['wireguard:peer_1']=nil
  env.run.advance(61)
  A.iteration(env,ctx)
  restore()
  t.eq(T.journal_read(env).phase,'ROLLED-BACK','his word lets the return go');t.eq(env.backend.uci,{'r1','r2'})
end)

t.test('a key on the reserve that carries: the boot resume starts nothing, the code is visible, the handover ends on today\'s path',function()
  local restore=quiet_log()
  for _,id in ipairs({'openvpn:1_1'}) do
    local env=router()
    cut(env)
    reserve_only(env)
    t.eq(A.recover(env),'ready')
    local held=T.journal_read(env)
    t.truthy(pair.read_state(env).handover~=nil)
    local ups=#env.net_log.ifup;local guards=#env.backend.guard_calls
    env.backend.key_unaccepted=function(profiles) for _,x in ipairs(profiles) do if x==id then return 'SERVER-KEY-UNACCEPTED' end end end
    t.eq(run_resume(env,boot_resume.HOUR/40),'FAILED',id)  -- owner 09.11.2026: FAILED only after the hour of retries
    local row=canon.decode(env.run.fs.read(env.runtime..'/'..boot_resume.STATE))
    t.eq(row.state,'FAILED')  -- the last code: the key, or TRANSACTION-IN-PROGRESS once the hand-over window ended (held journal)
    t.truthy(row.code=='SERVER-KEY-UNACCEPTED' or row.code=='TRANSACTION-IN-PROGRESS',tostring(row.code))
    local intent=pair.intent(env)
    t.eq({intent.mode,intent.failure_code},{'off','SERVER-KEY-UNACCEPTED'})
    t.eq({T.journal_read(env).phase,T.journal_read(env).tx},{'HELD-ON-RESERVE',held.tx},'not adopted')
    t.eq(env.backend.uci,{'r2','r1'},'the traffic stays');t.eq(env.backend.guarded,true,'the guard stays')
    t.eq(#env.net_log.ifup,ups,'no client started');local _=guards  -- owner 09.11.2026: an hour of supervisor passes re-arms the held VPN-only guard as on every pass; no client started is the check
    A.iteration(env,fresh_ctx())
    local state=pair.read_state(env)
    t.eq(state.handover,nil);t.eq(state.phase,'HELD','the failed resume releases it, as every failed resume')
  end
  restore()
end)

t.test('variant D: an owner Stop, a failed boot resume or no Start within HANDOVER_KEEP release the handover',function()
  local restore=quiet_log()
  for _,case in ipairs({'stop','failed','expiry'}) do
    local env=router()
    cut(env)
    reserve_only(env)
    t.eq(A.recover(env),'ready')
    local ctx=fresh_ctx()
    if case=='stop' then env.run.advance(5);ctl.stop_latch(env,canon.null) end
    if case=='failed' then env.run.fs.write_atomic(env.runtime..'/'..boot_resume.STATE,canon.encode(canon.object({state='FAILED'}))) end
    if case=='expiry' then env.run.advance(pair.HANDOVER_KEEP) end
    A.iteration(env,ctx)
    local state=pair.read_state(env)
    t.eq(state.handover,nil,case)
    A.iteration(env,ctx)
    t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE',case)
    if case=='expiry' then
      -- review a12-3 v033: expired while the boot resume still presses Start (uptime inside the window): handed over again
      t.eq(pair.read_state(env).phase,'STOPPED',case);t.truthy(pair.read_state(env).handover~=nil,case..': re-armed')
    else
      t.eq(pair.read_state(env).phase,'HELD',case..': the old cleanup waits for the primary proof again')
      t.eq(control.start(start_deps(env),canon.object({control_revision=ctl.revision_locked(env),request_source='programmatic'})).blockers[1],'TRANSACTION-IN-PROGRESS',case)
    end
  end
  restore()
end)

t.test('variant D: an interrupted switch still rolls back; Start accepts only the handed-over journal',function()
  local restore=quiet_log()
  local env=router()
  local j=T.journal_read(env);j.phase='WAIT-CLIENT';T.journal_write(env,j)
  cut(env)
  reserve_only(env)
  A.recover(env)
  t.eq(T.journal_read(env).phase,'ROLLED-BACK');t.eq(pair.read_state(env).handover,nil)
  local env2=router()
  cut(env2)
  reserve_only(env2)
  A.recover(env2)
  local deps=start_deps(env2)
  t.eq(control.handover_matches(deps,T.journal_read(env2)),true)
  local other=T.journal_read(env2);other.tx=string.rep('9',32)
  t.eq(control.handover_matches(deps,other),false)
  restore()
end)

t.test('settles by itself ~80 s later through the supervisor passes; boot resume waits and survives an NTP step',function()
  local log=durable.log;durable.log=function() end
  local env=router({settle=80})
  cut(env)
  today(env)
  t.eq(A.recover(env),'ready')
  t.eq(env.net_log.ifup,{'ovpnclient1','wgclient1'})
  -- the primary is not verified yet: held (the guard on the started devices), not a dead end
  t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE');t.eq(pair.read_state(env).phase,'HELD')
  t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
  local r=resume_of(env)
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  local states={}
  local settled_at=nil
  for step=1,40 do
    A.iteration(env,ctx)
    if not settled_at and T.journal_read(env).phase=='ROLLED-BACK' then settled_at=env.run.clock() end
    local s=r.tick()
    states[#states+1]=s
    if s=='RESUMED' then break end
    env.run.advance(5)
    if step==3 then env.run.wall_now=env.run.wall_now+4*3600 end  -- chrony: "time sync success" right after the boot
  end
  durable.log=log
  t.eq(states[1],'WAITING')
  t.eq(states[#states],'RESUMED','the boot resume Start succeeded: '..table.concat(states,','))
  t.truthy(settled_at and settled_at-40<=180,'settled within the supervisor passes')
  t.eq(t.read(env,env.runtime..'/boot-resume.json').state,'RESUMED')
  t.eq(pair.intent(env).mode,'on')
  t.eq(env.net_log.ifup,{'ovpnclient1','wgclient1'},'no extra ifup: the clients stayed up until the cleanup')
end)

t.test('a changed profile definition (wireguard/ovpnclient config): the clients are not touched, the skip is logged',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router({protected=canon.object({wireguard='a',ovpnclient='b'}),live=canon.object({wireguard='a',ovpnclient='b'})})
  cut(env)
  env.live.wireguard='changed'
  t.eq(A.recover(env),'ready')
  durable.log=log
  t.eq(#env.net_log.ifup,0,'no ifup')
  t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE')
  t.eq(status(env).state,'BLOCKED')
  t.truthy(string.find(table.concat(lines,'\n'),'PAIR-RECOVERY-REVIVE-SKIPPED: PAIR-EXTERNAL-CONFIG-CHANGE',1,true),'logged')
end)

t.test('a disabled or foreign-protocol row is never started; a client that is not stopped is not restarted',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=router()
  cut(env)
  env.rows[1].disabled='1';env.rows[2].proto='static'
  t.eq(A.recover(env),'ready')
  durable.log=log
  t.eq(#env.net_log.ifup,0)
  local text=table.concat(lines,'\n')
  t.truthy(string.find(text,'PAIR-PROFILES-UNVERIFIED wgclient1',1,true) and string.find(text,'PAIR-PROFILES-UNVERIFIED ovpnclient1',1,true),text)
end)

t.test('alpha14 power cut: COMMITTED journal, pair HELD with owned [], both clients down, no revive ledger, vendor-rewritten wireless',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local live=canon.object({wireguard='w1',ovpnclient='o1',wireless='before',dhcp='d',['gl-dns-v2']='g'})
  local env=router({flow='committed',wg='wgclient1',ovpn='ovpnclient2',owned={},protected=canon.decode(canon.encode(live)),live=live})
  -- the state the router found after the boot (evidence-alpha14-powercut-committed.json)
  local state=pair.read_state(env);state.phase='HELD';state.recovery_error='UNSAFE-GUARD-DEVICE';pair.save(env,state)
  cut(env)
  env.live.wireless='rewritten-by-the-repeater-at-boot'
  env.net.identity=function() return string.rep('bb',32) end  -- the whole network config differs (vendor wwan edit)
  t.eq(env.run.fs.read(env.persist..'/pair-revive.json'),nil);t.eq(env.run.fs.read(env.runtime..'/pair-revive.json'),nil)
  t.eq(A.recover(env),'ready')
  durable.log=log
  local text=table.concat(lines,'\n')
  t.eq(env.net_log.ifup,{'ovpnclient2','wgclient1'},'the pair\'s two configured clients, not only owned ones: '..text)
  t.truthy(string.find(text,'PAIR-RECOVERY-REVIVE: ifup ovpnclient2',1,true))
  t.truthy(not string.find(text,'GUARD-DEVICE-UNAVAILABLE',1,true),'the COMMITTED guard found its devices')
  local j=T.journal_read(env)
  t.eq({j.phase,j.reason},{'ROLLED-BACK','PAIR-STOPPED'})
  t.eq(env.backend.uci,{'r1','r2'});t.eq(env.backend.kernel,{'r1','r2'})
  t.eq(pair.read_state(env).phase,'STOPPED')
  t.eq(#env.net_log.ifdown,0,'clients the session did not own stay up, as before the session')
  t.eq(env.backend.guarded,false,'no guard left')
  local r=resume_of(env)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING');t.eq(pair.intent(env).mode,'on')  -- P5: accepted, proven later
end)

t.test('alpha14 state, control: the old owned-only/identity-gated revive leaves the journal COMMITTED and Start refused',function()
  local log=durable.log;durable.log=function() end
  local env=router({flow='committed',wg='wgclient1',ovpn='ovpnclient2',owned={}})
  local state=pair.read_state(env);state.phase='HELD';pair.save(env,state)
  cut(env)
  local ensure,boot=pair.ensure_devices,pair.boot_devices
  pair.ensure_devices=function() return nil end;pair.boot_devices=function() return nil end
  local ok,err=pcall(function()
    t.eq(A.recover(env),'ready')
    local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
    for _=1,10 do A.iteration(env,ctx);env.run.advance(15) end
    t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE')  -- a12-40: held without a guard (was: stuck COMMITTED on UNSAFE-GUARD-DEVICE)
    t.eq(status(env).blockers,canon.array({'PAIR-RECOVERY-REQUIRED'}))
    t.eq(control.start(start_deps(env),canon.object({control_revision=ctl.revision_locked(env),request_source='programmatic'})).blockers,canon.array({'TRANSACTION-IN-PROGRESS'}))
  end)
  pair.ensure_devices,pair.boot_devices=ensure,boot;durable.log=log
  if not ok then error(err,0) end
end)

t.test('the revive is bounded: an ifup that never brings a device waits DEVICE_WAIT, then the pause applies',function()
  local log=durable.log;durable.log=function() end
  local env=router()
  cut(env)
  env.net.ifup=function(name) env.net_log.ifup[#env.net_log.ifup+1]=name end  -- the client never comes up
  local t0=env.run.clock()
  t.eq(A.recover(env),'ready')
  t.truthy(env.run.clock()-t0<=pair.DEVICE_WAIT+A.BOOT_DEVICE_WAIT+10,'bounded')
  t.eq(#env.net_log.ifup,2,'one attempt per client inside REVIVE_PAUSE')
  t.eq(env.backend.guarded,false,'the LAN is never blocked while waiting')
  t.eq(T.journal_read(env).phase,'HELD-ON-RESERVE')
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  for _=1,10 do A.iteration(env,ctx);env.run.advance(15) end
  t.truthy(#env.net_log.ifup<=2*pair.REVIVE_LIMIT,'bounded by the revive budget ('..#env.net_log.ifup..')')
  durable.log=log
end)

-- Variant В (owner's vendor-wait plan 01.11.2026, VENDOR-SETTLING-2026-11-01.ru.md; ROADMAP Lua item 5; 08.11.2026): Auto killed
-- while idle long after the boot. Before, the recovery stopped both healthy clients, the restart Start brought them up again
-- and Auto waited for the vendor to settle (~100-130 s). Python twin: tests/test_forward_resume.py IdleKill.
local function running_session(env)
  cut(env)
  t.eq(A.recover(env),'ready')
  local r=resume_of(env)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')  -- P5: accepted, proven later
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  A.iteration(env,ctx)
  t.eq(pair.read_state(env).phase,'RUNNING','the session the owner started')
  -- owner decision 10.11.2026: the session runs, its channel is not proven yet; the next pass proves it (kernel + health probe)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,boot_resume.CHANNEL_WAIT)
  A.iteration(env,ctx)
  t.eq(t.read(env,env.runtime..'/'..boot_resume.TRAFFIC).session,pair.read_state(env).id,'the traffic proof of this session')
  -- P5: the session of the resume's request ran and carries traffic - the proof; the monitor ticks on until the end of the boot window
  t.eq(r.tick(),'RESUMED','proven')
  env.run.mono_now=4900;t.eq(r.tick(),'RESUMED');t.truthy(r.done,'the boot run is over')
  return r,ctx
end
local function kill_idle(env)
  env.run.mono_now=5000  -- long past the boot window; RAM kept (a kill, not a boot)
  t.eq(A.recover(env),'ready')
end

t.test('variant В: killed while idle past the boot window - the healthy clients are kept, the restart Start adopts them (no ifdown, no ifup)',function()
  local restore=quiet_log()
  local env=router()
  local r,ctx=running_session(env)
  local ups,downs=#env.net_log.ifup,#env.net_log.ifdown
  kill_idle(env)
  local state=pair.read_state(env)
  t.eq({state.phase,#state.kept,#env.net_log.ifdown},{'STOPPED',2,downs});t.eq(state.kept_tx,nil)
  t.eq(t.read(env,env.runtime..'/'..pair.RESTART_KEEP_FILE).session,state.id)
  t.truthy(pair.restart_kept(env,state),'tied to this restart')
  t.eq(env.backend.guarded,true,'the VPN-only guard stays until the Start')
  A.iteration(env,ctx)
  t.eq(#pair.read_state(env).kept,2,'still kept while the restart Start is coming')
  t.eq(r.tick(),'WAITING');t.eq(pair.intent(env).mode,'on','the monitor pressed the owner Start')
  A.iteration(env,ctx)
  t.eq(r.tick(),'WAITING','the new session runs, its channel not proven yet (owner decision 10.11.2026)')
  A.iteration(env,ctx)
  t.eq(r.tick(),'RESUMED','P5: proven by the new session')
  restore()
  local new=pair.read_state(env)
  t.truthy(new.id~=state.id,'a new session');t.eq(#new.owned,2,'adopted as owned')
  t.eq({#env.net_log.ifup,#env.net_log.ifdown},{ups,downs},'nothing stopped, nothing rebuilt')
end)

t.test('variant В: without the restart Start (failed resume, Stop, expiry, RAM lost) the kept clients are released by the Stop rule',function()
  local restore=quiet_log()
  for _,case in ipairs({'failed','stop','expiry','power-cut'}) do
    local env=router()
    local _,ctx=running_session(env)
    local downs=#env.net_log.ifdown
    kill_idle(env)
    t.eq(#pair.read_state(env).kept,2,case)
    if case=='failed' then
      local token=t.read(env,env.runtime..'/supervisor-start.json').id
      env.run.fs.write_atomic(env.runtime..'/'..boot_resume.STATE,canon.encode(canon.object({state='FAILED',supervisor=token})))
    end
    if case=='stop' then env.run.advance(5);ctl.stop_latch(env,canon.null) end
    if case=='expiry' then env.run.advance(pair.KEEP_SECONDS) end
    if case=='power-cut' then env.run.fs.files[env.runtime..'/'..pair.RESTART_KEEP_FILE]=nil end
    A.iteration(env,ctx)
    local state=pair.read_state(env)
    t.eq(state.kept,nil,case);t.eq(state.phase,'STOPPED',case)
    t.eq({#state.owned,#state.clients_kept,#env.net_log.ifdown},{0,2,downs},case..': Option A, both enabled before Auto stay up')
    t.eq(env.backend.guarded,false,case)
  end
  restore()
end)

t.test('variant В off: no owner marker or a newer Stop - released at once by the Stop rule, no restart marker, the LAN keeps its tunnels',function()
  local restore=quiet_log()
  for _,case in ipairs({'no-marker','stop'}) do
    local env=router()
    running_session(env)
    local downs=#env.net_log.ifdown
    if case=='no-marker' then env.run.fs.files[env.persist..'/'..boot_resume.MARKER]=nil end
    if case=='stop' then env.run.advance(5);ctl.stop_latch(env,canon.null) end
    kill_idle(env)
    local state=pair.read_state(env)
    t.eq({state.phase,#state.clients_kept,#env.net_log.ifdown},{'STOPPED',2,downs},case);t.eq(state.kept,nil,case)
    t.eq(t.read(env,env.runtime..'/'..pair.RESTART_KEEP_FILE),nil,case)
    t.eq(env.backend.guarded,false,case)
  end
  restore()
end)

t.test('owner decision extension: supervisor killed in idle (procd restart, no reboot) resumes; after a Stop it stays off',function()
  local log=durable.log;durable.log=function() end
  local env=router()
  cut(env)
  t.eq(A.recover(env),'ready')
  local first=t.read(env,env.runtime..'/supervisor-start.json').id
  t.truthy(type(first)=='string' and #first==32,'the supervisor start token')
  local r=resume_of(env)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING');t.eq(pair.intent(env).mode,'on')  -- P5: accepted, proven later
  -- kill -9 in idle: procd restarts the supervisor, its recovery fences (revokes) the intent
  env.run.advance(600)
  t.eq(A.recover(env),'ready')
  t.eq(pair.intent(env).mode,'off','the restarted supervisor never resumes by itself')
  t.truthy(t.read(env,env.runtime..'/supervisor-start.json').id~=first,'a fresh token')
  -- P5: the boot run still watches its Start (the hour): the fenced intent is a lost Start of this run, pressed again after
  -- the back-off (the supervisor token is taken over by the run)
  t.eq(r.tick(),'WAITING');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-START-LOST')
  env.run.advance(boot_resume.BACKOFF[1])
  t.eq(r.tick(),'WAITING');t.eq(pair.intent(env).mode,'on','the monitor resumed the owner Auto')
  t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STARTING')
  -- the owner presses Stop, then the supervisor is killed again: Auto stays off
  env.run.advance(60)
  ctl.stop_latch(env,canon.null)
  t.eq(A.recover(env),'ready')
  t.eq(r.tick(),'SKIPPED');t.eq(t.read(env,env.runtime..'/boot-resume.json').code,'AUTO-RESUME-STOPPED')
  t.eq(pair.intent(env).mode,'off')
  durable.log=log
end)

-- alpha12-17 (MT3000 plug 12.11.2026: HELD KERNEL-POLICY-UNVERIFIED 4-9 min after a power cut): inside the boot window a HELD session
-- re-attests on a fresh view every 3 s at most and resumes RUNNING once verified; the HELD record names the attest site.
-- Python twin: test_boot_held.py HeldReattest
local function held_world()
  local env=router()
  local state=pair.read_state(env)
  state.phase='HELD';state.recovery_error='KERNEL-POLICY-UNVERIFIED';pair.save(env,state)
  pair.held_reattest_reset()
  local B=env.backend
  env.calls={};env.blockers={}
  local function diag(kind)
    return function()
      env.calls[#env.calls+1]=kind
      local list={};for i,x in ipairs(env.blockers) do list[i]=x end
      return canon.array(list),B.selection
    end
  end
  B.diagnostic=diag('fresh');B.diagnostic_idle=diag('idle');B.view_reused=function() return false end
  B.attest_policy=function() return canon.object({verified=true,role='target',policy_hash=t.HEX64,order=canon.array({'r2','r1'}),time=canon.float(env.run.wall())}) end
  env.run.mono_now=100
  return env,pair.read_state(env)
end
local function reattest_pass(env,state,value)
  local remember,gap=pair.remember_selected,pair.verify_gap_publish
  pair.remember_selected=function() return false end;pair.verify_gap_publish=function() return false end
  local ok,res=pcall(pair.reapply_missing_policy,env,state,env.backend.settings,env.revision,value or T.journal_read(env),{})
  pair.remember_selected,pair.verify_gap_publish=remember,gap
  if not ok then error(res,0) end
  return res
end
local function reattested(lines) local o={};for _,l in ipairs(lines) do if string.find(l,'PAIR-HELD-REATTESTED',1,true) then o[#o+1]=l end end;return o end

t.test('alpha12-17: the window is the boot keep window',function()
  t.eq({pair.HELD_REATTEST_UPTIME,pair.HELD_REATTEST_EVERY},{pair.BOOT_KEEP_UPTIME,3})
end)

t.test('alpha12-17: HELD + verified in the boot window resumes RUNNING once and logs',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=held_world()
  local ok,err=pcall(function()
    t.eq(reattest_pass(env,state),false)
    t.eq({state.phase,state.recovery_error},{'RUNNING',nil});t.eq(pair.read_state(env).phase,'RUNNING')
    t.eq(env.calls,{'fresh'})
    t.eq(reattested(lines),{'PAIR-HELD-REATTESTED: kernel policy verified (target) at 100 s uptime'})
    env.run.mono_now=110;reattest_pass(env,state)
    t.eq(env.calls,{'fresh','idle'});t.eq(#reattested(lines),1)
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('alpha12-17: outside the window the idle view and HELD stay',function()
  local restore=quiet_log()
  local env,state=held_world()
  env.run.mono_now=pair.BOOT_KEEP_UPTIME+1
  local ok,err=pcall(function()
    t.eq(reattest_pass(env,state),false)
    t.eq({state.phase,pair.read_state(env).phase},{'HELD','HELD'});t.eq(env.calls,{'idle'})
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17: paced, no second fresh diagnostic within 3 s',function()
  local restore=quiet_log()
  local env,state=held_world()
  env.blockers={'VENDOR-WORKER-BUSY'}
  local ok,err=pcall(function()
    for _,up in ipairs({100,102,103}) do env.run.mono_now=up;t.eq(reattest_pass(env,state),true) end
    t.eq(env.calls,{'fresh','idle','fresh'});t.eq(state.phase,'HELD')
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17: an open ARMED journal is never resumed',function()
  local restore=quiet_log()
  local env,state=held_world()
  env.blockers={'VENDOR-WORKER-BUSY'}
  local value=T.journal_read(env);value.phase='ARMED'
  local ok,err=pcall(function()
    t.eq(reattest_pass(env,state,value),true)
    t.eq(env.calls,{'idle'});t.eq(state.phase,'HELD')
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17: fresh blockers keep it HELD and BLOCKED',function()
  local restore=quiet_log()
  local env,state=held_world()
  env.blockers={'VENDOR-WORKER-BUSY'}
  local ok,err=pcall(function()
    t.eq(reattest_pass(env,state),true)
    t.eq(env.calls,{'fresh'});t.eq(state.phase,'HELD');t.eq(pair.read_state(env).phase,'HELD')
    t.eq(status(env).state,'BLOCKED');t.eq(status(env).blockers,canon.array({'VENDOR-WORKER-BUSY'}))
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17: the HELD record names the failing attest site',function()
  local env=router()
  local function kpu(site) return setmetatable({code='KERNEL-POLICY-UNVERIFIED',site=site},ctl.Refused) end
  pair.publish_failure(env,kpu('route-policy'))
  local state=pair.read_state(env)
  t.eq({state.phase,state.recovery_error,state.recovery_site},{'HELD','KERNEL-POLICY-UNVERIFIED','route-policy'})
  pair.publish_failure(env,'KERNEL-POLICY-UNVERIFIED')
  t.eq(pair.read_state(env).recovery_site,nil,'no site: none stored')
  pair.publish_failure(env,kpu('route-policy; reboot'))
  t.eq(pair.read_state(env).recovery_site,nil,'never anything but a site name')
  pair.publish_failure(env,kpu('rules-source-prior:5000'))
  state=pair.read_state(env);t.eq(state.recovery_site,'rules-source-prior:5000')
  pair.resume_running(env,state)
  state=pair.read_state(env);t.eq({state.phase,state.recovery_site},{'RUNNING',nil})
end)

-- alpha12-17 GL settle (MT3000 plug 12.11.2026 alpha12-16 P1: the reapply attempt blacked the LAN out 17-22 s while GL built the graph
-- itself). Python twin: test_boot_held.py GlSettling
local function gl_world(opts)
  opts=opts or {}
  local env,state=held_world()
  if not opts.held then state.phase='RUNNING';state.recovery_error=nil;pair.save(env,state);state=pair.read_state(env) end
  pair.gl_settle_reset()
  local B=env.backend
  env.graph=opts.graph or 'missing';env.carry=opts.carry~=false;env.attempts=0
  B.boot_kernel_unrouted=nil;B.boot_rebuild=nil  -- alpha12-18: the rebuild only where a test gives it
  B.view_reused=function() return env.calls[#env.calls]=='idle' end
  local verified=B.attest_policy
  B.attest_policy=function(sel)
    if env.graph=='built' then return verified(sel) end
    return canon.object({verified=false,repairable_missing=env.graph=='missing',code='KERNEL-POLICY-UNVERIFIED'})
  end
  return env,state
end
local function gl_pass(env,state,revision)
  local saved={pair.own_active,pair.carry_session_live,pair.configure_lease,T.attempt,pair.remember_selected,pair.verify_gap_publish}
  pair.own_active=function() return env.carry end
  pair.carry_session_live=function() return true end
  pair.configure_lease=function() return env.run.wall()+180 end
  T.attempt=function() env.attempts=env.attempts+1 end
  pair.remember_selected=function() return false end
  pair.verify_gap_publish=function() return false end
  local ok,res=pcall(pair.reapply_missing_policy,env,state,env.backend.settings,revision or env.revision,T.journal_read(env),{})
  pair.own_active,pair.carry_session_live,pair.configure_lease,T.attempt,pair.remember_selected,pair.verify_gap_publish=unpack(saved)
  if not ok then error(res,0) end
  return res
end
local function gl_lines(lines,word) local o={};for _,l in ipairs(lines) do if string.find(l,word,1,true) then o[#o+1]=l end end;return o end

t.test('alpha12-17 GL: own carry on and the graph wholly missing - BLOCKED GL-SETTLING, no attempt, no ledger charge, logged once',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=gl_world()
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true)
    t.eq(status(env).state,'BLOCKED');t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    t.eq(env.attempts,0);t.eq(env.run.fs.read(env.persist..'/pair-auto-budget.json'),nil)
    env.run.mono_now=105;t.eq(gl_pass(env,state),true);t.eq(env.attempts,0)
    t.eq(gl_lines(lines,'PAIR-GL-SETTLING'),{'PAIR-GL-SETTLING: waiting for GL to build its route policy (own carry on) at 100 s'})
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('alpha12-17 GL: paced by the shared 3 s',function()
  local restore=quiet_log()
  local env,state=gl_world()
  local ok,err=pcall(function()
    for _,up in ipairs({100,102,103}) do env.run.mono_now=up;t.eq(gl_pass(env,state),true) end
    t.eq(env.calls,{'idle','fresh','idle','idle','fresh'});t.eq(env.attempts,0)
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17 GL: the graph appears - the verified path, HELD resumes RUNNING',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=gl_world({held=true})
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true);t.eq(state.phase,'HELD');t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    env.graph='built';env.run.mono_now=103
    t.eq(gl_pass(env,state),false)
    t.eq(state.phase,'RUNNING');t.eq(pair.read_state(env).phase,'RUNNING');t.eq(env.attempts,0)
    t.eq(gl_lines(lines,'PAIR-GL-SETTLED'),{'PAIR-GL-SETTLED: GL route policy verified at 103 s'})
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('alpha12-17 GL: no carry, uptime past 420 s or a partly present graph - as before',function()
  local restore=quiet_log()
  local ok,err=pcall(function()
    for _,case in ipairs({'no-carry','late','partial'}) do
      local env,state=gl_world({carry=case~='no-carry',graph=case=='partial' and 'partial' or nil})
      if case=='late' then env.run.mono_now=pair.BOOT_GL_SETTLE_UPTIME end
      t.eq(gl_pass(env,state),true,case)
      if case=='partial' then
        t.eq(env.attempts,0,case);t.eq(status(env).blockers,canon.array({'KERNEL-POLICY-UNVERIFIED'}),case)
      else
        t.eq(env.attempts,1,case..': the reapply attempt as before')
      end
    end
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-17 GL: a Stop still wins (CLIENT-STOP)',function()
  local restore=quiet_log()
  local env,state=gl_world()
  local ok,err=pcall(function()
    t.code('CLIENT-STOP',gl_pass,env,state,string.rep('f',32))
    t.eq(env.attempts,0)
  end)
  restore()
  if not ok then error(err,0) end
end)

-- alpha12-18 (plug alpha12-17 P1: GL never builds the graph alone): the no-switch stock rebuild once per boot while GL-SETTLING.
-- Python twin: test_boot_held.py GlSettling test_a1218_*
local function rebuild_world(opts)
  opts=opts or {}
  local env,state=gl_world({held=opts.held})
  env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id','boot-1\n')
  env.rebuilds=0
  env.backend.boot_kernel_unrouted=function() return opts.unrouted~=false end
  env.backend.boot_rebuild=function()
    env.rebuilds=env.rebuilds+1
    env.marker_first=env.run.fs.read(env.runtime..'/'..pair.GL_REBUILD_FILE)~=nil
    if opts.fail then error(setmetatable({code='RTP-BOOT-PRECONDITION-UNVERIFIED'},ctl.Refused),0) end
    if opts.build~=false then env.graph='built' end
  end
  return env,state
end

t.test('alpha12-18: the bound is 240 s',function() t.eq(pair.BOOT_GL_SETTLE_UPTIME,240) end)

t.test('alpha12-18: the first settling pass rebuilds once, the marker first; no attempt, no ledger charge',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=rebuild_world({build=false})
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true)
    t.eq({env.rebuilds,env.marker_first},{1,true})
    local m=t.read(env,env.runtime..'/'..pair.GL_REBUILD_FILE)
    t.eq({m.boot_id,m.at},{'boot-1',canon.float(100)})
    t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    t.eq(gl_lines(lines,'PAIR-GL-REBUILT'),{'PAIR-GL-REBUILT: stock route policy rebuilt without a switch (own carry on) at 100 s'})
    t.eq(env.attempts,0);t.eq(env.run.fs.read(env.persist..'/pair-auto-budget.json'),nil)
    env.run.mono_now=103;t.eq(gl_pass(env,state),true);t.eq(env.rebuilds,1,'once per boot')
    env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id','boot-2\n')
    env.run.mono_now=106;gl_pass(env,state);t.eq(env.rebuilds,2,'a new boot rebuilds again')
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('alpha12-18: a routed or busy kernel is not rebuilt, still GL-SETTLING',function()
  local restore=quiet_log()
  local env,state=rebuild_world({unrouted=false})
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true)
    t.eq(env.rebuilds,0);t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    t.eq(env.run.fs.read(env.runtime..'/'..pair.GL_REBUILD_FILE),nil);t.eq(env.attempts,0)
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-18: a failed rebuild is logged, still GL-SETTLING, never retried this boot',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=rebuild_world({build=false,fail=true})
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true)
    t.eq(gl_lines(lines,'PAIR-GL-REBUILD-FAILED'),{'PAIR-GL-REBUILD-FAILED: RTP-BOOT-PRECONDITION-UNVERIFIED'})
    t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    env.run.mono_now=103;t.eq(gl_pass(env,state),true)
    t.eq(env.rebuilds,1);t.eq(env.attempts,0)
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('alpha12-18: after the rebuild the graph verifies, HELD resumes RUNNING',function()
  local restore=quiet_log()
  local env,state=rebuild_world({held=true})
  local ok,err=pcall(function()
    t.eq(gl_pass(env,state),true);t.eq({env.rebuilds,state.phase},{1,'HELD'})
    t.eq(status(env).blockers,canon.array({'GL-SETTLING'}))
    env.run.mono_now=103
    t.eq(gl_pass(env,state),false)
    t.eq(state.phase,'RUNNING');t.eq(pair.read_state(env).phase,'RUNNING');t.eq({env.attempts,env.rebuilds},{0,1})
  end)
  restore()
  if not ok then error(err,0) end
end)

t.test('alpha12-18: past the bound the reapply path as before; a Stop wins before any rebuild',function()
  local restore=quiet_log()
  local ok,err=pcall(function()
    local env,state=rebuild_world()
    env.run.mono_now=pair.BOOT_GL_SETTLE_UPTIME
    t.eq(gl_pass(env,state),true);t.eq({env.rebuilds,env.attempts},{0,1})
    env,state=rebuild_world()
    t.code('CLIENT-STOP',gl_pass,env,state,string.rep('f',32))
    t.eq({env.rebuilds,env.attempts},{0,0})
  end)
  restore()
  if not ok then error(err,0) end
end)

------------------------------------------------------------------------------------------------------
-- a12-22 NO RESERVE DETOUR (owner 13.11.2026: zero LAN gaps once the client is online). Replay of MT3000 plug P3 x2 on alpha12-20
-- (power cut in RESTORING): the journal COMMITTED on the reserve, the kernel graph missing, the own carry on the healthy primary from
-- 70 s, the ledger damped. Before: the reserve-first rebuild at ~102 s, the carry followed GL onto the reserve, adoption, the return
-- ~70 s later reset 92-119 LAN flows. Now BOOT-CARRY-PRIMARY-WAIT and the cleanup's return. a12-37 (owner 16.11.2026, no boot fast
-- return): only without damping in the ledger (opts.undamped); a damped ledger keeps today's path.
-- Python: test_boot_held.NoReserveDetour.
------------------------------------------------------------------------------------------------------
local DETOUR_BOOT='b00710e5-0000-4000-8000-0000000a1222'
local DETOUR_OWN_AT=70
local function detour_world(opts)
  opts=opts or {}
  local env=router({flow='committed'})
  cut(env)
  pair.boot_return_memo={}
  env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id',DETOUR_BOOT..'\n')
  local B=env.backend
  local sel=B.selection
  B.settings.recovery_primary_stable='60'
  if opts.policy then B.settings.recovery_return_policy=opts.policy end
  if opts.member then B.settings.recovery_priority_member=opts.member end
  local now=env.run.wall()
  if opts.undamped then
    t.truthy(pair.ledger_hold(env,B.settings,now)<=60,'no damping in the ledger')
  else
    ctl.write_json(env.run,env.persist..'/pair-auto-budget.json',canon.object({events=canon.array({canon.float(now-3000),canon.float(now-2000),canon.float(now-1000)})}))
    t.truthy(pair.ledger_hold(env,B.settings,now)>60,'the earlier plug cycles damp the hold')
  end
  for _,name in ipairs(env.names) do env.up[name]=true end  -- both tunnels up (GL / the carry watcher), as at ~70 s
  env.proven=opts.proven or 135  -- primary_stable 60 s of monitor samples from ~75 s
  local health=B.health
  B.recovery_ready=function(id,settings)
    if id~=sel.source.id then return health(id)==true end
    local need=tonumber(settings and settings.recovery_primary_stable) or 60
    return health(id)==true and env.run.clock()>=env.proven-60+need
  end
  kernel_world(env)
  env.rebuilt={}
  B.boot_rebuild=function() env.rebuilt[#env.rebuilt+1]=table.concat(B.uci,',');B.apply() end
  -- the restore itself (rollback.lua, its kernel proof with the carry rule) is not under test here: the decision is
  env.restored={}
  local R=require('rollback')
  local real=R.rollback
  R.rollback=function(_,value,reason,order)
    local list={};for i,x in ipairs(order or value.before) do list[i]=x end
    env.restored[#env.restored+1]={env.run.clock(),table.concat(list,',')}
    B.uci={};B.kernel={};for i,x in ipairs(list) do B.uci[i]=x;B.kernel[i]=x end  -- rtp2.sh of the restore: the graph primary-first
    value.phase='ROLLED-BACK';value.reason=reason;value.restored_order=canon.array(list);T.journal_write(env,value)
  end
  local carrier=opts.carrier or sel.source.id
  if carrier~='none' then
    local dev=(carrier==sel.source.id) and 'wgclient1' or 'ovpnclient1'
    ctl.write_json(env.run,env.runtime..'/'..pair.FAST_CARRY_FILE,canon.object({own=true,early=true,carrier=carrier,primary=sel.target.id,dev=dev,
      own_at=canon.float(DETOUR_OWN_AT),swapped=false,done=false,used=true,fails=0,boot_id=DETOUR_BOOT,uptime=canon.float(DETOUR_OWN_AT)}))
  end
  if opts.spent then ctl.write_json(env.run,env.runtime..'/'..pair.BOOT_RETURN_FILE,canon.object({boot_id=DETOUR_BOOT,state='spent',at=canon.float(60)})) end
  env.run.mono_now=72
  return env,function() R.rollback=real end
end
local function detour_boot(env,undo)
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local ok,err=pcall(function()
    A.recover(env)
    local ctx=fresh_ctx()
    while env.run.clock()<230 and T.journal_read(env).phase~='ROLLED-BACK' and pair.read_state(env).handover==nil do
      env.run.advance(3);A.iteration(env,ctx)
    end
  end)
  durable.log=log;undo()
  if not ok then error(err,0) end
  return lines
end

local function accepted(env,lines,what)
  t.eq(#env.rebuilt,0,what..': no reserve-first graph')
  t.eq(pair.read_state(env).handover,nil,what..': no adoption of the reserve')
  t.eq(#env.restored,1,what);t.eq(env.restored[1][2],'r1,r2',what)
  t.truthy(env.restored[1][1]>=env.proven and env.restored[1][1]<env.proven+3.1,what..': accepted at '..tostring(env.restored[1][1]))
  t.eq(T.journal_read(env).phase,'ROLLED-BACK',what)
  local waited=false;for _,r in ipairs(handover_lines(lines)) do if r==pair.BOOT_PRIMARY_WAIT then waited=true end end
  t.truthy(waited,what..': BOOT-CARRY-PRIMARY-WAIT')
  local kept=0;for _,l in ipairs(lines) do if string.find(l,pair.BOOT_PRIMARY_KEPT,1,true) then kept=kept+1 end end
  t.eq(kept,1,what..': one line names the acceptance')
end
-- a12-38 (owner 16.11.2026 09:50, "keep the channel that works"; plug P23 nt10-plugp233329 on -35: FLOW-RESET-MOVED 45 flows at 124 s
-- off the working primary carry, the ledger damped). Was (a12-37): the reserve-first rebuild, the handover, the damped hold.
t.test('a12-38: a damped ledger accepts the working primary (no reserve detour)',function()
  local env,undo=detour_world()
  accepted(env,detour_boot(env,undo),'damped')
  t.eq(t.read(env,env.runtime..'/'..pair.BOOT_RETURN_FILE),nil)
end)
t.test('a12-38: hold_reserve (the default) keeps the working primary too',function()
  for _,undamped in ipairs({false,true}) do
    local env,undo=detour_world({policy='hold_reserve',undamped=undamped})
    accepted(env,detour_boot(env,undo),'hold_reserve undamped='..tostring(undamped))
  end
  local env,undo=detour_world({policy=nil})
  env.backend.settings.recovery_return_policy=nil
  accepted(env,detour_boot(env,undo),'default')
end)
t.test('a12-38: priority_channel on the reserve keeps the reserve path of today',function()
  local env,undo=detour_world({policy='priority_channel',member='reserve'})
  local lines=detour_boot(env,undo)
  for _,r in ipairs(handover_lines(lines)) do t.truthy(r~=pair.BOOT_PRIMARY_WAIT,r) end
  t.eq(env.rebuilt,{'r2,r1'});t.truthy(pair.read_state(env).handover~=nil);t.eq(#env.restored,0)
end)

t.test('a12-22: P3 healthy primary, no damping - no reserve-first graph, no handover, the cleanup returns',function()
  local env,undo=detour_world({undamped=true})
  local lines=detour_boot(env,undo)
  local sel=env.backend.selection
  t.eq(#env.rebuilt,0,'no reserve-first graph: the own carry never follows GL onto the reserve')
  t.eq(pair.read_state(env).handover,nil,'no adoption of the reserve, so no later return and no flow reset')
  t.eq(#env.restored,1);t.eq(env.restored[1][2],'r1,r2')
  t.truthy(env.restored[1][1]>=env.proven and env.restored[1][1]<env.proven+3.1,'returned at '..tostring(env.restored[1][1]))
  t.eq(T.journal_read(env).phase,'ROLLED-BACK');t.eq(env.backend.uci,{'r1','r2'})
  t.eq(handover_lines(lines),{'BOOT-CARRY-OWN-WAIT',pair.BOOT_PRIMARY_WAIT})
  t.eq(t.read(env,env.runtime..'/'..pair.BOOT_RETURN_FILE),nil,'a12-37: no boot fast return marker')
  t.truthy(pair.carry_session_live(env),'the session mark keeps the carry through the restore')
  local carry=pair.carry_marker(env)
  t.eq({carry.own,carry.carrier},{true,sel.source.id},'the carry stays on the primary (SESSION-GL later)')
  local held=0;for _,l in ipairs(lines) do if string.find(l,'pair cleanup HELD-ON-RESERVE',1,true) then held=held+1 end end
  t.truthy(held<=12,'the wait for the proof is quiet: '..held)
  local fast=0;for _,l in ipairs(lines) do if string.find(l,'boot fast return',1,true) then fast=fast+1 end end
  t.eq(fast,0,'a12-37: no boot fast return line')
end)

t.test('a12-22: P3 unhealthy primary - today\'s path after the bounded wait',function()
  local env,undo=detour_world({proven=1e9,undamped=true})
  local lines=detour_boot(env,undo)
  local bound=DETOUR_OWN_AT+60+pair.BOOT_PRIMARY_SLACK
  t.eq(env.rebuilt,{'r2,r1'},'the reserve-first graph after the wait, as before')
  t.truthy(pair.read_state(env).handover~=nil);t.eq(#env.restored,0)
  t.truthy(env.run.clock()>=bound and env.run.clock()<bound+3.1,'handed over at '..env.run.clock())
  local refused=handover_lines(lines)
  t.eq({refused[1],refused[2]},{'BOOT-CARRY-OWN-WAIT',pair.BOOT_PRIMARY_WAIT})
  t.eq(t.read(env,env.runtime..'/'..pair.BOOT_RETURN_FILE),nil)
end)

-- a12-38: hold_reserve now accepts the working primary carry (above); the a12-21 'spent' marker is gone
t.test('a12-22: a carry on the reserve, no carry or priority_channel on the reserve - today\'s path',function()
  for _,case in ipairs({'reserve','none','priority_reserve'}) do
    local env,undo=detour_world({proven=1e9,carrier=(case=='reserve' and 'openvpn:1_1') or (case=='none' and 'none') or nil,
      policy=case=='priority_reserve' and 'priority_channel' or nil,member=case=='priority_reserve' and 'reserve' or nil})
    local lines=detour_boot(env,undo)
    for _,r in ipairs(handover_lines(lines)) do t.truthy(r~=pair.BOOT_PRIMARY_WAIT,case) end
    t.eq(env.rebuilt,{'r2,r1'},case);t.truthy(pair.read_state(env).handover~=nil,case)
    t.truthy(env.run.clock()<DETOUR_OWN_AT+pair.OWN_HANDOVER_WAIT+3.1,case..': handed over right after the carry wait')
  end
end)

t.test('a12-22: boot_primary_wait gates (bounded, the primary carrier only, no Stop, never raises)',function()
  local env,undo=detour_world()
  undo()
  local state=pair.read_state(env);local value=T.journal_read(env);local context=pair.policy.metadata(value)
  local function wait() return pair.boot_primary_wait(env,state,value,context) end
  env.run.mono_now=100;t.eq(wait(),true,'a12-38: a damped ledger no longer drives the LAN off the working primary carry')
  env.backend.settings.recovery_return_policy='priority_channel';env.backend.settings.recovery_priority_member='reserve'
  t.eq(wait(),false,'priority_channel on the reserve: the journal reserve is the owner channel')
  env.backend.settings.recovery_priority_member='primary';t.eq(wait(),true)
  env.backend.settings.recovery_return_policy='hold_reserve';t.eq(wait(),true)
  env.run.fs.files[env.persist..'/pair-auto-budget.json']=nil
  t.eq(wait(),true)
  local h=env.backend.health;env.backend.health=function() return false end
  t.eq(wait(),false,'a failing primary takes the reserve path at once (review D1)');env.backend.health=h
  env.run.mono_now=DETOUR_OWN_AT+60+pair.BOOT_PRIMARY_SLACK;t.eq(wait(),false,'bounded from the carry start')
  env.run.mono_now=100
  local other=canon.decode(canon.encode(value));other.source='other'
  t.eq(pair.boot_primary_wait(env,state,other,context),false,'the carry on another channel')
  t.eq(pair.boot_primary_wait(env,state,value,nil),false)
  env.run.advance(5);ctl.stop_latch(env,canon.null);t.eq(wait(),false,'an owner Stop')
  env.run.fs.files[env.persist..'/native-stop.json']=nil;t.eq(wait(),true)
  local marker=pair.carry_marker;pair.carry_marker=function() error('ram',0) end
  t.eq(wait(),false,'never raises');pair.carry_marker=marker
  -- a12-40 (Nano round 9, boot-return-window-cap): primary_stable 300 (preset) - the wait goes on past uptime 300 s
  env.backend.settings.recovery_primary_stable=300
  env.run.mono_now=DETOUR_OWN_AT+299;t.truthy(env.run.mono_now>pair.BOOT_RETURN_WINDOW)
  t.eq(wait(),true,'primary_stable 300: still waiting for the acceptance after uptime 300 s')
  env.run.mono_now=DETOUR_OWN_AT+300+pair.BOOT_PRIMARY_SLACK;t.eq(wait(),false,'bounded from the carry start')
end)
------------------------------------------------------------------------------------------------------
-- a12-22 rebuild pending (plug alpha12-21 P3 10:55, a 12 s client gap): the carry followed GL onto the reserve at 100 s, SESSION-GL
-- released it at 108.5 s, the boot rebuild was refused VENDOR-WORKER-BUSY at 115.5 s, the LAN without a route ~115-127 s.
-- pair.boot_rebuild_pending (what own_step's SESSION-GL release now waits for) on the real journal and handover marker.
-- Python: test_boot_held.RebuildPending; the own_step side: test_own_carry.lua 'a1222 rebuild pending'.
------------------------------------------------------------------------------------------------------
local function pending_replay(busy)
  local env,undo=detour_world({proven=1e9,carrier='openvpn:1_1'})  -- the carry followed GL onto the reserve (no primary wait)
  local B=env.backend
  local left=busy
  env.tries={}
  B.boot_rebuild=function()
    env.tries[#env.tries+1]=env.run.clock()
    if left>0 then left=left-1;error(setmetatable({code='VENDOR-WORKER-BUSY'},ctl.Refused),0) end
    B.apply()
  end
  local seen={}
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local ok,err=pcall(function()
    A.recover(env)
    local p,r=pair.boot_rebuild_pending(env);seen[#seen+1]={env.run.clock(),p,r}
    local ctx=fresh_ctx()
    while env.run.clock()<230 and pair.read_state(env).handover==nil do
      env.run.advance(3);A.iteration(env,ctx)
      p,r=pair.boot_rebuild_pending(env);seen[#seen+1]={env.run.clock(),p,r}
    end
  end)
  durable.log=log;undo()
  if not ok then error(err,0) end
  return env,seen
end

t.test('a12-22 rebuild pending: P3 - pending through the busy try, free after the rebuild',function()
  local env,seen=pending_replay(1)
  t.eq(#env.tries,2,'one busy try and the retry')
  local busy,done=env.tries[1],env.tries[2]
  t.truthy(done-busy>=pair.BOOT_REBUILD_EVERY)
  t.eq({seen[1][2],seen[1][3]},{true,nil},'never tried, the handover open: no SESSION-GL release')
  for _,s in ipairs(seen) do
    if s[1]<done then t.eq(s[2],true,'pending at '..tostring(s[1])) end
    if s[1]>=busy and s[1]<done then t.eq(s[3],busy) end
  end
  t.truthy(pair.read_state(env).handover~=nil)
  t.eq(seen[#seen][2],false,'handed over after the rebuild: free')
end)

t.test('a12-22 rebuild pending: given up after the tries frees the release',function()
  local env=pending_replay(pair.BOOT_REBUILD_TRIES)
  t.eq(#env.tries,pair.BOOT_REBUILD_TRIES)
  local p,r=pair.boot_rebuild_pending(env)
  t.eq({p,r},{false,env.tries[#env.tries]},'given up: SESSION-GL goes by GL proven again')
end)

t.test('a12-22 rebuild pending: gates',function()
  local env,undo=detour_world({carrier='openvpn:1_1'})
  undo()
  env.run.mono_now=100
  local path=env.runtime..'/'..pair.HANDOVER_FILE
  local function pend() local p,r=pair.boot_rebuild_pending(env);return {p,r} end
  t.eq(pend(),{true,nil})
  ctl.write_json(env.run,path,canon.object({state='waiting',first=canon.float(100),rebuilt=canon.float(101),rebuild_tries=1}))
  t.eq(pend(),{false,101},'tried, not busy: finished')
  ctl.write_json(env.run,path,canon.object({state='waiting',first=canon.float(100),rebuilt=canon.float(101),rebuild_tries=2,rebuild_busy=true}))
  t.eq(pend(),{true,101},'busy, a try left (spacing aside)')
  ctl.write_json(env.run,path,canon.object({state='waiting',first=canon.float(100),rebuilt=canon.float(101),rebuild_tries=3,rebuild_busy=true}))
  t.eq(pend(),{false,101},'given up')
  ctl.write_json(env.run,path,canon.object({state='handed',first=canon.float(100)}))
  t.eq(pend(),{false,nil},'handed over')
  env.run.fs.files[path]=nil
  local hp=pair.handover_pending;pair.handover_pending=function() return false,env.run.clock(),'UPTIME' end
  t.eq(pend(),{false,nil},'the handover window is over');pair.handover_pending=hp
  local value=T.journal_read(env)
  local rolled=canon.decode(canon.encode(value));rolled.phase='ROLLED-BACK';T.journal_write(env,rolled)
  t.eq(pend(),{false,nil})
  T.journal_write(env,value);t.eq(pend(),{true,nil})
  local jp=pair.carry_journal_phase;pair.carry_journal_phase=function() error('flash',0) end
  t.eq(pend(),{false,nil},'never raises');pair.carry_journal_phase=jp
  t.eq(pair.boot_rebuild_left(canon.object({})),true);t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.null})),true)
  t.eq(pair.boot_rebuild_left(nil),false)
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(1),rebuild_busy=true,rebuild_tries=3})),false)
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(1),rebuild_busy=true})),true,'one try without a count')
  -- review D3: the tries read leniently as a number (num(), as the Python twin's int/float)
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(1),rebuild_busy=true,rebuild_tries=canon.float(2)})),true)
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(1),rebuild_busy=true,rebuild_tries=canon.float(3)})),false)
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(1),rebuild_busy=true,rebuild_tries=true})),true,'a bool is no count')
end)

t.test('a12-22 rebuild pending: review D1 - the busy window closes without a new try',function()
  local env,undo=detour_world({carrier='openvpn:1_1'})
  undo()
  env.run.mono_now=120
  ctl.write_json(env.run,env.runtime..'/'..pair.HANDOVER_FILE,canon.object({state='waiting',first=canon.float(100),rebuilt=canon.float(101),rebuild_tries=1,rebuild_busy=true}))
  local window=pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
  t.eq(window,20)
  local p,r=pair.boot_rebuild_pending(env,101+window-0.5);t.eq({p,r},{true,101})
  p,r=pair.boot_rebuild_pending(env,101+window);t.eq({p,r},{false,101},'no new try within EVERY+GRACE: closed')
  t.eq(pair.boot_rebuild_left(canon.object({rebuilt=canon.float(101),rebuild_busy=true,rebuild_tries=1}),101+window),false)
  t.eq(pair.boot_rebuild_left(canon.object({}),1e9),true,'never tried: bounded in own_step (OWN_REBUILD_WAIT), not here')
end)

t.test('a12-22 rebuild pending: post-fix review - a stalled pass never tries after the window closed',function()
  local busy=function() return canon.object({rebuilt=canon.float(100),rebuild_tries=1,rebuild_busy=true}) end
  local window=pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
  t.eq(pair.boot_rebuild_open(busy(),100+pair.BOOT_REBUILD_EVERY-0.1),false)
  t.eq(pair.boot_rebuild_open(busy(),100+pair.BOOT_REBUILD_EVERY),true)
  t.eq(pair.boot_rebuild_open(busy(),100+window-0.1),true)
  t.eq(pair.boot_rebuild_open(busy(),100+window),false,'closed => no try')
  t.eq(pair.boot_rebuild_open(canon.object({}),1e9),true,'never tried: as before')
  local env,undo=detour_world({proven=1e9,carrier='openvpn:1_1'})
  local B=env.backend
  local tries={}
  B.boot_kernel_unrouted=function() return true end  -- still unrouted, the vendor lock free
  B.boot_rebuild=function() tries[#tries+1]=env.run.clock();error(setmetatable({code='VENDOR-WORKER-BUSY'},ctl.Refused),0) end
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local ok,err=pcall(function()
    A.recover(env)
    local state=pair.read_state(env);local value=T.journal_read(env);local context=pair.policy.metadata(value)
    local path=env.runtime..'/'..pair.HANDOVER_FILE
    for _,case in ipairs({{112,1},{124,0}}) do  -- a pass 12 s after the try retries; one stalled 24 s after it does not
      tries={}
      ctl.write_json(env.run,path,canon.object({state='waiting',first=canon.float(100),rebuilt=canon.float(100),rebuild_tries=1,rebuild_busy=true}))
      env.run.mono_now=case[1];t.eq(pair.boot_handover(env,state,value,context),false)
      t.eq(#tries,case[2],tostring(case[1]))
    end
  end)
  durable.log=log;undo()
  if not ok then error(err,0) end
end)

t.test('a12-22 rebuild pending: review D1 - the HANDOVER bound fires after the busy window',function()
  local env,undo=detour_world({proven=1e9,carrier='openvpn:1_1'})
  local B=env.backend
  local due=true
  env.tries={}
  B.boot_kernel_unrouted=function() return due end
  B.boot_rebuild=function() env.tries[#env.tries+1]=env.run.clock();due=false;error(setmetatable({code='VENDOR-WORKER-BUSY'},ctl.Refused),0) end
  local calls={}
  local real=pair.own_handover_bound
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local ok,err=pcall(function()
    A.recover(env)
    local ctx=fresh_ctx()
    while env.run.clock()<130 and #env.tries==0 do env.run.advance(3);A.iteration(env,ctx) end
    t.eq(#env.tries,1)
    local closed=env.tries[1]+pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
    pair.own_handover_bound=function(_,reason) calls[#calls+1]={env.run.clock(),tostring(reason)};return false end
    local state=pair.read_state(env);local value=T.journal_read(env);local context=pair.policy.metadata(value)
    for _,at in ipairs({closed-15,closed-0.5,closed,closed+30}) do
      env.run.mono_now=at;t.eq(pair.boot_handover(env,state,value,context),false)
    end
    t.eq(#env.tries,1,'no retry: the kernel is not unrouted any more')
    t.eq({calls[1] and calls[1][1],calls[2] and calls[2][1],#calls},{closed,closed+30,2},'held only inside the busy window')
    for _,c in ipairs(calls) do t.eq(string.sub(c[2],1,6),'KERNEL') end
  end)
  pair.own_handover_bound=real;durable.log=log;undo()
  if not ok then error(err,0) end
end)


-- a12-72c E12 (stand -72, 23.11.2026: three lanes, the 180 s lease left 172.8 s of the 175 s the stock rtp2.sh reserve needs -> TRANSACTION-EXPIRED x3,
-- PAIR-RATE-LIMIT). Python twin: test_a1272c_auto.py E12Lease / E12Repair (shared cases: tests/a1272c_cases.json).
local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES72=canon.decode(read_file(t.here..'/../a1272c_cases.json'))

t.test('a12-72c E12: the lease grows with the lane budget (shared cases)',function()
  local env=t.env()
  for count,want in pairs(CASES72.lease_seconds) do
    env.backend.lane_budget=function() return T.lane_budget(tonumber(count)) end
    t.eq(pair.lease_seconds(env),want,count)
    t.eq(select(4,T.lane_budget(tonumber(count))),CASES72.lane_extra[count],count)
  end
  env.backend.lane_budget=nil;t.eq(pair.lease_seconds(env),180)
  env.backend.lane_budget=function() error('uci',0) end;t.eq(pair.lease_seconds(env),180)
  env.backend.lane_budget=function() return 'x',1,2,'y' end;t.eq(pair.lease_seconds(env),180)
  -- the stock rebuild fits the deadline the lease allows (the child refuses rtp2.sh below RTP_DISPATCH_RESERVE + lane_extra; it checked ~4.7 s in)
  for count=0,3 do
    local extra=select(4,T.lane_budget(count))
    local lease=180+extra
    t.eq(math.min(lease,T.TRANSACTION_SECONDS+extra)-5>=T.RTP_DISPATCH_RESERVE+extra,true,count)
  end
  t.eq(180-2.5-4.7<T.RTP_DISPATCH_RESERVE+select(4,T.lane_budget(3)),true,'the fixed lease failed with three lanes')
end)

t.test('a12-72c E12: configure_lease writes the longer lease',function()
  local env=t.env();local written
  env.backend.lane_budget=function() return T.lane_budget(3) end
  env.backend.write_lease=function(mode,id,text) written=text end
  local until_=pair.configure_lease(env,{revision=env.revision,id=string.rep('i',32)})
  t.eq(until_,env.run.wall()+280);t.eq(written,canon.repr_float(env.run.wall()+280))
end)

local function repair_pass(env,state,mode)
  env.attempts=0
  local value=T.journal_read(env)
  local saved={pair.own_active,pair.carry_session_live,pair.configure_lease,T.attempt,T.journal_read}
  pair.own_active=function() return false end
  pair.carry_session_live=function() return false end
  pair.configure_lease=function() return env.run.wall()+180 end
  T.journal_read=function()
    return {phase='ROLLED-BACK',failure_code=mode=='other' and 'KERNEL-POLICY-UNVERIFIED' or 'TRANSACTION-EXPIRED',started=canon.float(env.run.wall()-5),
      pair_transition=canon.object({destination_role='target'}),rtp_dispatched=mode=='written',forward_policy_touched=false}
  end
  T.attempt=function(_,_,_,_,opts)
    env.attempts=env.attempts+1
    opts.on_dispatch()
    error(setmetatable({code=mode=='other' and 'KERNEL-POLICY-UNVERIFIED' or 'TRANSACTION-EXPIRED'},ctl.Refused),0)
  end
  local ok,res=pcall(pair.reapply_missing_policy,env,state,env.backend.settings,env.revision,value,{})
  pair.own_active,pair.carry_session_live,pair.configure_lease,T.attempt,T.journal_read=unpack(saved)
  return ok,res
end
local function repair_world()
  local env,state=gl_world({carry=false})
  env.run.mono_now=pair.BOOT_GL_SETTLE_UPTIME  -- past the GL settle window: the repair is dispatched
  return env,state
end

t.test('a12-72c E12: a repair refused before any write is refunded, logged, paced, not rate limited',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=repair_world()
  local ok,err=pcall(function()
    local rok,res=repair_pass(env,state,'expired')
    t.eq(rok,false);t.eq(type(res)=='table' and res.code,'TRANSACTION-EXPIRED')
    local ledger=t.read(env,env.persist..'/pair-auto-budget.json')
    t.eq(#ledger.events,0,'not charged');t.eq(#ledger.aborted,1)
    t.eq(gl_lines(lines,'PAIR-REPAIR-REFUNDED'),{CASES72.refund_log})
    -- the next pass waits for the backoff, BLOCKED without PAIR-RATE-LIMIT, no second dispatch
    local rok2,res2=repair_pass(env,state,'expired')
    t.eq(rok2,true);t.eq(res2,true);t.eq(env.attempts,0)
    t.eq(status(env).state,'BLOCKED');t.eq(status(env).blockers,canon.array({'KERNEL-POLICY-UNVERIFIED'}))
    env.run.advance(pair.RETRY_BASE+1)
    local rok3=repair_pass(env,state,'expired')
    t.eq(rok3,false);t.eq(env.attempts,1,'after the backoff the repair is tried again')
    t.eq(#t.read(env,env.persist..'/pair-auto-budget.json').aborted,2)
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('a12-72c E12: boot replay - five refused repairs never reach the rate limit',function()
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env,state=repair_world()
  local ok,err=pcall(function()
    for i=1,5 do
      local rok,res=repair_pass(env,state,'expired')
      if not rok then t.eq(type(res)=='table' and res.code,'TRANSACTION-EXPIRED') end
      local blockers=status(env).blockers
      for _,b in ipairs(blockers or {}) do t.truthy(b~='PAIR-RATE-LIMIT',i) end
      env.run.advance(70)
    end
    t.eq(#t.read(env,env.persist..'/pair-auto-budget.json').events,0,'no charge is left')
  end)
  durable.log=log
  if not ok then error(err,0) end
end)

t.test('a12-72c E12: a charge stays when the kernel was written or the code is another',function()
  for _,mode in ipairs({'written','other'}) do
    local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
    local env,state=repair_world()
    local ok,err=pcall(function()
      local rok=repair_pass(env,state,mode)
      t.eq(rok,false,mode)
      local ledger=t.read(env,env.persist..'/pair-auto-budget.json')
      t.eq(#ledger.events,1,mode);t.eq(ledger.aborted==nil or #ledger.aborted==0,true,mode);t.eq(#gl_lines(lines,'PAIR-REPAIR-REFUNDED'),0,mode)
    end)
    durable.log=log
    if not ok then error(err,0) end
  end
end)

t.test('a12-72c E12: the refund codes (shared cases)',function()
  local got={};for k in pairs(pair.REAPPLY_REFUND_CODES) do got[#got+1]=k end;table.sort(got)
  t.eq(got,CASES72.refund_codes_reapply)
  local base={};for k in pairs(pair.ABORT_REFUND_CODES) do base[#base+1]=k end;table.sort(base)
  t.eq(base,CASES72.refund_codes_failover)
end)


t.run()
