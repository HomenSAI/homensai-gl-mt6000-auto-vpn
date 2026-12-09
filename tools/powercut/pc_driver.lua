-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Power-cut matrix 09.11.2026, Lua line: the twin of pc_driver.py. The REAL Lua supervisor (auto.recover / auto.iteration,
-- pair, transaction, rollback, control_request) and the REAL Lua boot-resume monitor (boot_resume.new, one tick every 5 s)
-- on the fake router of router/tests/lua/trace_driver.lua (auto_harness.lua), driven by the same WORLD (pc_world.py) on one
-- simulated time axis: the cut kills both at the scheduled instant (between passes, inside a sleep, or as a torn flash write:
-- not performed, a partial '.<name>.tornNNNN.pending' left), wipes RAM, the guard and the in-process state; the boot starts
-- the monotonic clock at 0 with a new boot_id. Usage (container, from /app/router/tests/lua):
--   lua5.1 /app/tools/powercut/pc_driver.lua worlds.json out.json
local THIS=arg[0]
-- the product tree: two levels above this file (tools/powercut), /app in the matrix containers (10.11.2026: also /work in the CI)
local ROOT=string.match(THIS,'^(.*)/tools/powercut/[^/]*$') or '/app'
arg[0]=ROOT..'/router/tests/lua/trace_driver.lua'   -- auto_harness.lua derives its module path from arg[0]
local t=dofile(ROOT..'/router/tests/lua/auto_harness.lua')
arg[0]=THIS
local canon=t.canon
local T=require('transaction')
local A=require('auto')
local ctl=require('auto_control')
local pair=require('pair')
local control=require('control_request')
local boot_resume=require('boot_resume')
local durable=require('durable')
local R=require('rollback')
local CM=require('channel_model')
durable.log=function() end

local READOPT=pair.READOPT_CODES
local KILLED=setmetatable({code='DRIVER-KILLED'},{__tostring=function() return 'DRIVER-KILLED' end})
local ENDED=setmetatable({code='DRIVER-ENDED'},{__tostring=function() return 'DRIVER-ENDED' end})
local WG,OVPN='wgclient1','ovpnclient1'
local MODULES,RENUMBER_BLOCK,REAL0=60,60,1794200000.0
local QUIET_JUMP=30.0

local function num(v) return canon.number(v) end
local function copy(list) local o={};for i,x in ipairs(list) do o[i]=x end;return canon.array(o) end
local function isnull(v) return v==nil or v==canon.null end

local function world_run(W)
  local env=t.env()
  local B=env.backend
  local run=env.run
  local fs=run.fs
  run.wall_now=REAL0;run.mono_now=5000
  local boots=0
  local function new_boot() boots=boots+1;fs.files['/proc/sys/kernel/random/boot_id']=string.format('%032x',boots)..'\n' end
  new_boot()
  B.settings.native_enabled='0'
  B.settings.recovery_return_policy='healthy_primary'
  local D={dead=false,ended=false,gave_up=false,in_sup=false,in_pass=false,in_mon=false,monitor=nil,mon_next=nil,
    armed=nil,tear=nil,cut_ev=nil,cut_fired={},cut_i=0,cut_seq=0,cuts_done=0,rec_done=0,new_sup=false,passes=0,quiet=0,
    last_gate=-1,last_key=nil,downs=0,errors={},mon_error=nil,sup_ready=true,powered=true,renumber_until=nil,last_on=nil}
  local sim,real=0.0,REAL0
  local wall_at_cut=REAL0
  local flags={wan=true,settling=false,auth=false,pf=false,rf=false}
  local up={[WG]=true,[OVPN]=true}
  local health={}
  local src,tgt=B.selection.source.id,B.selection.target.id
  env.up,env.names=up,{WG,OVPN}
  env.identity=string.rep('aa',32)
  env.prep=false
  local base_hash=B.hash
  local base_order=copy(B.uci)
  local samples,snaps,events_log,torn,cut_info={},{},{},{},{}
  local heap,seq={},0
  local function push(tt,ev)
    seq=seq+1
    local item={t=tt,s=seq,ev=ev}
    local i=#heap+1
    while i>1 and (heap[i-1].t>tt or (heap[i-1].t==tt and heap[i-1].s>seq)) do heap[i]=heap[i-1];i=i-1 end
    heap[i]=item
  end
  local function recompute()
    local base=D.powered and flags.wan and not flags.settling
    health[src]=(base and not flags.pf) and true or false
    health[tgt]=(base and not flags.auth and not flags.rf) and true or false
    D.reserve_lost=(D.powered and flags.auth) and true or false
  end
  local function note(what,reply) events_log[#events_log+1]=canon.object({t=canon.float(sim),e=what,reply=reply}) end

  local function alive() if D.dead then error(KILLED,0) end;if D.ended then error(ENDED,0) end end
  local observe,sample_obs,eval_trigger
  local counted={[env.persist..'/native-transaction.json']=true,[env.persist..'/pair-auto-state.json']=true,
    [env.runtime..'/pair-auto-control.json']=true,[env.persist..'/native-stop.json']=true,[env.persist..'/'..boot_resume.MARKER]=true}
  local write_atomic=fs.write_atomic
  local function cut_now() D.dead=true;error(KILLED,0) end
  fs.write_atomic=function(path,text)
    alive()
    -- an armed any_write cut with then='tear' fires on THIS write (so it is the one torn); twin of PCDriver.pre_trigger
    if D.armed~=nil and sim>=D.armed.t_arm and counted[path] and D.armed['then']=='tear' and not isnull(D.armed.cond)
       and D.armed.cond.field=='any_write' and D.in_sup and not D.in_mon then eval_trigger(true) end
    if D.tear~=nil and D.in_sup and not D.in_mon then
      local dir,name=string.match(path,'^(.*)/([^/]*)$')
      pcall(write_atomic,dir..'/.'..name..string.format('.torn%04d.pending',seq%10000),string.sub(text,1,math.max(1,math.floor(#text/2))))
      D.cut_ev={e='power_off',torn=true,cut=D.tear};D.tear=nil
      torn[#torn+1]=name
      cut_now()
    end
    write_atomic(path,text)
    if counted[path] then
      if D.armed~=nil and sim>=D.armed.t_arm then eval_trigger(true) end
    end
  end
  local function hooked() if D.armed~=nil and sim>=D.armed.t_arm then eval_trigger(true) end end
  local remove=fs.remove
  fs.remove=function(path) alive();remove(path) end

  -- fake router (as router/tests/lua/trace_driver.lua) + the world's blockers
  function B.health(id) return health[id]==true end
  B.recovery_ready=function(id) return B.health(id) end
  B.probe=function(profile) if B.health(profile.id) then return canon.object({code=canon.null,dns_ok=true,https_success=2}) end;return canon.object({code='VPN-001'}) end
  B.devices=function() local out={};for _,name in ipairs({OVPN,WG}) do if up[name] then out[#out+1]=name end end;return out end
  local function live() local s=canon.decode(canon.encode(B.selection));s.order=copy(B.uci);s.hash=B.hash;return s end
  B.diagnostic=function()
    local b={}
    if D.powered and flags.auth then b[#b+1]='RESERVE-NOT-CONNECTED' end
    if D.powered and flags.settling then b[#b+1]='VENDOR-SETTLING' end
    if D.renumber_until~=nil and sim<D.renumber_until then b[#b+1]='PROFILE-IDENTITY-CHANGED' end
    local s=live()
    if W.strict_attest==true then  -- a12-7: the live diagnostic selection carries the kernel bindings, as on the router
      for _,r in ipairs({'source','target'}) do s[r].kernel_binding=canon.object({code=canon.null,device=s[r].interface,mark=0,table='0'}) end
    end
    return b,s
  end
  B.pair_preflight=function(settings)
    if env.prep then error(setmetatable({code='PREP-TARGET-AUTOSTART',value_error=true},ctl.Refused),0) end
    -- the real preflight never reads the kernel graph: a cold boot of the prepared MT3000 (boot_kernel 'empty') has none yet
    if not (W.boot_kernel=='empty' and #B.kernel==0) and table.concat(B.kernel,',')~=table.concat(B.uci,',') then error(setmetatable({code='KERNEL-POLICY-UNVERIFIED',value_error=true},ctl.Refused),0) end
    local s=live()
    -- a12-7: pair_preflight is choose() - no live kernel bindings (MT3000 probe 11.11.2026)
    if W.strict_attest==true then s.source.kernel_binding=nil;s.target.kernel_binding=nil end
    return s
  end
  B.mode=nil
  local guard,unguard,reorder,apply=B.guard,B.unguard,B.reorder,B.apply
  B.guard=function(devices,revision)
    alive()
    if devices~=nil and #devices==0 then error(setmetatable({code='UNSAFE-GUARD-DEVICE'},ctl.Refused),0) end
    guard(devices,revision);B.mode=devices and 'vpn' or 'full';hooked()
  end
  B.unguard=function() alive();unguard();B.mode=nil;hooked() end
  B.guard_exists=function() return B.mode~=nil end
  B.reorder=function(...) alive();reorder(...);hooked() end
  B.apply=function(write_command) alive();apply(write_command);hooked() end
  -- a12-6: the boot rebuild gate and the rebuild of backend.lua (the MT3000 with a wholly missing graph; the vendor lock is free)
  B.boot_kernel_unrouted=function() return W.boot_kernel=='empty' and D.powered and #B.kernel==0 end
  -- the real attestation of a wholly missing stock graph: unverified, repairable_missing (kernel_policy.missing_only)
  local attest_policy=B.attest_policy
  B.attest_policy=function(...)
    local r=attest_policy(...)
    if W.boot_kernel=='empty' and #B.kernel==0 and type(r)=='table' then r.verified=false;r.repairable_missing=true end
    local sel=...
    if W.strict_attest==true and type(sel)=='table' and type(r)=='table' then
      local bound=type(sel.source)=='table' and type(sel.target)=='table' and type(sel.source.kernel_binding)=='table' and type(sel.target.kernel_binding)=='table'
      -- a12-7: kernel_policy.static_bindings refuses a selection without its live kernel bindings
      if not bound then r.verified=false;r.repairable_missing=false;r.site='static-source-binding:None' end
    end
    return r
  end
  B.boot_rebuild=function() B.apply() end
  -- a12-10 early carry (backend.lua carry_*; twin: pc_driver.py): the tunnel of a profile EXISTS when the router is powered with WAN
  -- and not settling (the reserve also needs its authentication); the quick probe (recheck) is the health; the kernel graph is B.kernel
  -- (empty on the prepared MT3000 after a boot), the saved order is B.uci. The carry lock is a stub (the memory fs has no link(2))
  local function tunnel_exists(id)
    local base=D.powered and flags.wan and not flags.settling
    if id==tgt then return (base and not flags.auth) and true or false end
    return (base and id==src) and true or false
  end
  local function saved_profiles()
    if table.concat(B.uci,',')==table.concat(base_order,',') then return {src,tgt} end
    return {tgt,src}
  end
  local function carry_refuse(code) error(setmetatable({code=code},ctl.Refused),0) end
  B.carry_platform=function() return true end
  B.tunnel_up=function(profile) return tunnel_exists(type(profile)=='table' and profile.id or nil) end
  B.recheck=function(id) return B.health(id)==true end
  B.carry_pair=function()
    local out={}
    for _,id in ipairs(saved_profiles()) do
      local role=id==src and 'source' or 'target'
      out[#out+1]={id=id,interface=B.selection[role].interface}
    end
    return out
  end
  B.carry_view=function()
    if #B.kernel==0 then carry_refuse('BOOT-CARRY-GRAPH') end
    return {profiles=saved_profiles(),tunnels={'1','2'},kernel_first=(table.concat(B.kernel,',')==table.concat(B.uci,',')) and '1' or '2'}
  end
  B.carry_build=function()
    if #B.kernel>0 then return false end
    B.kernel=copy(B.uci);return true
  end
  B.carry_swap=function(first)
    if #B.kernel==0 then carry_refuse('BOOT-CARRY-GRAPH') end
    local cur=copy(B.uci)
    if first==saved_profiles()[1] then B.kernel=cur else
      local k={cur[2],cur[1]};for i=3,#cur do k[#k+1]=cur[i] end;B.kernel=k
    end
    return {changed=true,first=first}
  end
  pair.carry_lock=function() return 'sim' end
  pair.carry_unlock=function() end
  CM.channel_failed=function(samples_,id) return not B.health(id) end
  CM.return_ready=function(samples_,id) return B.health(id) end
  pair.streak=function(samples_,id,count,now,age,good) return B.health(id)==(good==true) end
  pair.source_unstable=function() return false end
  env.deps.diagnose=function() return {suppress_switch=false} end
  env.net={network=function() return canon.array({canon.object({['.name']=WG,proto='wgclient',auto='0',disabled='0'}),
      canon.object({['.name']=OVPN,proto='ovpnclient',auto='0',disabled='0'})}) end,
    identity=function() return env.identity end,configs=function() return canon.object({}) end,
    changed=function() return false end,
    client_down=function(name) return not up[name] end,
    ifup=function(name,revision) run.require_revision(revision);up[name]=true end,
    ifdown=function(name) up[name]=false end,
    quiet=function() end,set_disabled=function() end,interface_exists=function(name) return up[name] end}
  local give_up=R.give_up
  R.give_up=function(...) D.gave_up=true;env.stopped=true;return give_up(...) end

  local function agent_start()
    local sok,state=pcall(pair.read_state,env)
    local iok,row=pcall(pair.intent,env)
    if not (sok and iok) then return end
    if state.phase=='HELD' and READOPT[state.recovery_error] and row.mode~='on' then
      pcall(pair.release_session,env,state,state.recovery_error);state=pair.read_state(env)
    end
    if env.prep and row.mode~='on' and (state.phase==nil or pair.TERMINAL[state.phase]) then env.prep=false end
  end
  local function deps()
    return {read=function(p) if p=='/proc/sys/kernel/random/uuid' then return ctl.uuid_hex() end;return fs.read(p) end,
      write=function(p,text) fs.write_atomic(p,text) end,remove=function(p) fs.remove(p) end,exists=function(p) return fs.read(p)~=nil end,
      now=run.wall,clock=run.clock,runtime=env.runtime,persist=env.persist,
      try_lock=function(fn) return true,fn() end,
      native_policy=function() return canon.encode(B.policy()) end,
      journal=function() return T.journal_read(env) end,auto_blocker=function() return nil end,
      preparation=function() if env.prep then return {checks={{code='PREP-TARGET-AUTOSTART',state='fail'}}} end;return {checks={}} end,
      read_state=function() return pair.read_state(env) end,intent=function() return pair.intent(env) end,
      terminalize=function() return require('manual').terminalize_pending_locked(env,'CANCELLED','CONTROL-REVISION-STALE') end,
      nft=function() return 1,'' end}
  end
  local function new_monitor()
    local d=deps()
    return boot_resume.new({read=d.read,exists=d.exists,now=run.wall,runtime=env.runtime,persist=env.persist,
      write_ram=function(p,text) fs.write_atomic(p,text) end,FALLBACK=control.FALLBACK,
      uptime=function() return run.clock() end,intent=function() return pair.intent(env) end,
      revision=function() return ctl.revision_locked(env) end,
      start=function(arguments) return control.start(d,arguments) end,
      fallback=function(arguments)
        agent_start()
        local again=control.start(d,arguments)
        if again==control.FALLBACK then error('still FALLBACK',0) end
      end})
  end

  -- observation (field names of pc_driver.py)
  local function role(order,hash,expected,primary)
    if hash~=expected then return 'F' end
    if table.concat(order,',')==table.concat(primary,',') then return 'P' end
    local a,b=copy(order),copy(primary);table.sort(a);table.sort(b)
    return table.concat(a,',')==table.concat(b,',') and 'R' or 'F'
  end
  observe=function()
    local iok,row=pcall(pair.intent,env);if not iok or type(row)~='table' then row={mode='BAD'} end
    local sok,state=pcall(pair.read_state,env);if not sok or type(state)~='table' then state={phase='BAD'} end
    local jok,j=pcall(T.journal_read,env);if not jok or type(j)~='table' then j={phase='BAD'} end
    local rtext=fs.read(env.runtime..'/auto-control-revision.json')
    local rok,rrow=pcall(canon.decode,rtext or '')
    local revision=rok and type(rrow)=='table' and rrow.revision or nil
    local on=row.mode=='on' and revision~=nil and row.revision==revision
    local wok,wanted=pcall(boot_resume.wanted,fs.read,env.persist)
    local marker=wok and wanted==true
    local readopt=0
    local ltext=fs.read(env.runtime..'/pair-readopt.json')
    local lok,ledger=pcall(canon.decode,ltext or '')
    if lok and type(ledger)=='table' and type(ledger.events)=='table' then
      for _,x in ipairs(ledger.events) do local v=canon.number(x);if v and run.wall()-v<900 then readopt=readopt+1 end end
    end
    local expected=type(state.policy_hash)=='string' and state.policy_hash or base_hash
    local primary=type(state.order)=='table' and state.order or base_order
    local PH={ARMED='ARMED',APPLYING='APPLYING',['WAIT-CLIENT']='WAIT',COMMITTED='COMMITTED',['HELD-ON-RESERVE']='HOR',
      RESTORING='RESTORING',['ROLLED-BACK']='RB',['RELEASE-PENDING']='RP'}
    local phase=j.phase
    local jr='NONE'
    if not isnull(phase) then jr=PH[phase] or ('BAD:'..tostring(phase)) end
    local fails=canon.number(j.rollback_failures) or 0
    local function has(v) return not isnull(v) end
    return {intent=on and 'on' or 'off',fresh=on and state.id~=row.id or false,marker=marker,
      sess=type(state.phase)=='string' and state.phase or 'NONE',
      readopt_code=state.phase=='HELD' and READOPT[state.recovery_error]==true or false,
      ran=state.ran==true,ho=has(state.handover),kept=has(state.kept),jr=jr,rtp=j.rtp_dispatched==true,
      fails=math.min(2,fails),fres=has(j.forward_resumed),failed=has(j.failure_code),
      uci=role(B.uci,B.hash,expected,primary),kern=role(B.kernel,B.hash,expected,primary),guard=B.mode or 'none',
      pUp=B.health(src),rUp=B.health(tgt),readopt=math.min(3,readopt),
      sc=has(state.server_change) and tostring(state.server_change.phase) or '-',_state=state}
  end
  sample_obs=function()
    local s=observe()
    local state=s._state;s._state=nil
    local ok,row=pcall(canon.decode,fs.read(env.runtime..'/'..boot_resume.STATE) or 'null')
    if not ok then row={state='BAD'} end
    if type(row)~='table' then row={} end
    s.mon=type(row.state)=='string' and row.state or '-'
    s.mon_code=type(row.code)=='string' and row.code or nil
    s.mon_n=type(row.attempts)=='number' and row.attempts or 0
    local cur=table.concat(B.uci,',')
    local a,b=copy(B.uci),copy(base_order);table.sort(a);table.sort(b)
    s.route=cur==table.concat(base_order,',') and 'primary' or (table.concat(a,',')==table.concat(b,',') and 'reserve' or 'foreign')
    s.running=(state.ran==true and (state.phase=='RUNNING' or state.phase=='HELD')) and true or false
    local code=state.recovery_error
    if isnull(code) then code=state.code end
    if isnull(code) then code=state.failure_code end
    s.code=type(code)=='string' and code or nil
    s.powered=D.powered
    s.sup=D.in_sup and 'run' or ((not D.powered) and 'off' or ((not D.sup_ready) and 'wait' or 'down'))
    return s
  end
  local KEYS={'intent','fresh','marker','sess','readopt_code','ran','ho','kept','jr','rtp','fails','fres','failed','uci','kern','guard',
    'pUp','rUp','readopt','sc','mon','mon_code','mon_n','route','running','code','powered','sup'}
  local function key_of(s) local parts={};for i,k in ipairs(KEYS) do parts[i]=tostring(s[k]) end;return table.concat(parts,'|') end
  local function to_obj(s)
    local o=canon.object({})
    for _,k in ipairs(KEYS) do if s[k]~=nil then o[k]=s[k] else o[k]=canon.null end end
    return o
  end
  local function sample(force)
    local s=sample_obs()
    local key=key_of(s)
    local changed=key~=D.last_key
    if changed or force then
      D.last_key=key
      local o=to_obj(s)
      o.t=canon.float(sim);o.boot=boots;o.rec=(D.rec_done~=boots)
      o.since_mod=D.powered and canon.float(run.mono_now-MODULES) or canon.null
      samples[#samples+1]=o
    end
    return changed
  end
  local function snap(tag)
    local s=sample_obs()
    local o=to_obj(s)
    o.t=canon.float(sim);o.mono=canon.float(run.mono_now);o.wall_minus_real=canon.float(run.wall_now-real)
    local ok,w,why=pcall(boot_resume.wanted,fs.read,env.persist)
    o.marker_wanted=canon.array({ok and w==true or false,(ok and (why or canon.null)) or tostring(w)})
    snaps[tag]=o
    sample(true)
  end

  eval_trigger=function(on_write)
    local a=D.armed
    local c=a.cond
    if isnull(c) then return end
    local f=c.field
    local hit=false
    if f=='any_write' then hit=on_write
    else
      local s=sample_obs()
      local v=s[f]
      if not isnull(c.ge) and type(v)=='number' and v>=num(c.ge) then hit=true end
      if not isnull(c['in']) then for _,x in ipairs(c['in']) do if v==x then hit=true end end end
      if c.eq~=nil and not isnull(c.eq) and v==c.eq then hit=true end
    end
    if not hit then return end
    D.armed=nil
    cut_info[#cut_info+1]=canon.object({trigger=f,hit_at=canon.float(sim)})
    if a['then']=='delay' then push(sim+(num(a.delay) or 0),{e='power_off',torn=false,cut=a})
    else D.tear=a;push(sim,{e='power_off',torn=false,cut=a}) end
  end

  local function lose_process()
    D.dead=false;env.stopped=false
    pcall(pair.revive_log_reset);pcall(pair.handover_log_reset);if pair.outside_guard_reset then pair.outside_guard_reset() end
    for k in pairs(pair.late_aborts) do pair.late_aborts[k]=nil end
  end
  local function fired(cut) return cut~=nil and D.cut_fired[tostring(cut.ci)]==true end
  local function live_power(ev) return (ev.e=='power_off' or ev.e=='power_on') and not fired(ev.cut) end
  local function schedule_cut(cut,ref)
    local c={};for k,v in pairs(cut) do c[k]=v end;c.ci=D.cut_i
    D.cut_i=D.cut_i+1
    local base=(c.ref=='abs') and 0 or ref
    if not isnull(c.cond) then push(base+num(c.arm),{e='arm',cut=c}) end
    push(base+num(c.tmax),{e='power_off',torn=false,cut=c})
  end
  local function set_sim(tt)
    local d=tt-sim
    if d>0 then sim=tt;run.mono_now=run.mono_now+d;run.wall_now=run.wall_now+d;real=real+d end
  end
  local function do_power_off(ev)
    D.monitor=nil;D.mon_next=nil
    D.powered=false;D.sup_ready=false;D.armed=nil;D.tear=nil
    D.cuts_done=D.cuts_done+1
    if ev.cut~=nil then D.cut_fired[tostring(ev.cut.ci)]=true end
    events_log[#events_log+1]=canon.object({t=canon.float(sim),e='power_off',torn=(ev.torn==true and #torn>0),n=D.cuts_done})
    wall_at_cut=run.wall_now
    for path in pairs(fs.files) do if string.sub(path,1,#env.runtime+1)==env.runtime..'/' then fs.files[path]=nil end end
    for name in pairs(up) do up[name]=false end
    B.mode=nil;B.guarded=false
    -- a12-6 (MT3000 plug P3, alpha12-5): world boot_kernel 'empty' = the prepared MT3000 - the stock vpn-client boot is removed,
    -- rtp2.sh builds nothing at the boot, the route-policy graph is missing until a rebuild (backend.apply). Default: from UCI.
    if W.boot_kernel=='empty' then B.kernel={} else B.kernel=copy(B.uci) end
    lose_process()
    recompute()
    if W.kind=='matrix' then push(sim+(num((ev.cut or {}).off) or 1),{e='power_on'}) end
  end
  local function do_power_on()
    if D.powered then return end
    local mode=W.clock
    new_boot()
    D.powered=true
    run.mono_now=0
    local wall=real
    if mode=='timeline' then wall=run.wall_now
    -- clock modes are named after the NTP step that follows the boot (spec.txt): back_1h boots 1 h AHEAD (NTP steps back), forward_1h 1 h BEHIND
    elseif mode=='back_1h' then wall=real+3600
    elseif mode=='forward_1h' then wall=real-3600
    elseif mode=='epoch_1970' then wall=0.0
    elseif mode=='back_during_off' then wall=wall_at_cut-3600
    elseif mode=='forward_during_off' then wall=real+3600
    elseif mode=='ntp_late_10min' then wall=wall_at_cut end
    run.wall_now=wall
    flags.settling=false;flags.wan=true;flags.auth=false;flags.rf=false
    if W.pf_persist~=true then flags.pf=false end
    D.renumber_until=nil
    events_log[#events_log+1]=canon.object({t=canon.float(sim),e='power_on',n=boots})
    local p=sim
    for _,x in ipairs(W.boot) do
      local ev={e=x.e,boot=boots}   -- dropped when another boot has begun meanwhile
      if not isnull(x.k) then ev.k=x.k;ev.v=x.v end
      push(p+num(x.dt),ev)
    end
    recompute()
    -- a12-10: the hotplug watcher starts with netifd (first pass 1 s after the power-on)
    push(p+1.0,{e='watch',boot=boots})
    if D.cut_i<#W.cuts then schedule_cut(W.cuts[D.cut_i+1],p)
    elseif W.kind=='matrix' then
      local any=false
      for _,h in ipairs(heap) do if live_power(h.ev) then any=true end end
      if not any then
        D.last_on=p
        for _,tag in ipairs({'f15','hour','hour11'}) do push(p+num(W.final[tag]),{e='sample',tag=tag}) end
        push(p+num(W.final.hour11)+1,{e='end'})
      end
    end
  end

  -- the GL firmware renumbered the RESERVE profile (MT3000 P3 10.11.2026): a new id, the same interface / protocol / vendor
  -- tunnel id / rule; selection, resolve_pair (same table), health and the diagnostic follow it, the old id has no health.
  -- Twin of PCDriver.renumber_reserve_profile.
  local renum_n=0
  local function renumber_reserve()
    local old=tgt
    renum_n=renum_n+1
    local base=string.match(old,'^(.*)_[^_]*$') or old
    local new=base..'_'..tostring(2000+renum_n)
    B.selection.target.id=new
    if B.settings.plan_target==old then B.settings.plan_target=new end
    health[old]=false
    tgt=new
    recompute()
    note('renumber_reserve',canon.object({old=old,new=new}))
  end

  -- a12-10: the hotplug watcher (61-homensai-carry -> carry-watch): one early_carry pass per second in the first 600 s of a boot
  local function early_watch()
    if type(pair.early_carry)~='function' or not D.powered or run.mono_now>(pair.FAST_CARRY_WINDOW or 600) then return end
    local ok,status=pcall(pair.early_carry,env)
    if not ok then status='RAISED' end
    if status=='CARRY' or status=='BOOT-CARRY-SAVED-FIRST' then note('early_carry',status);sample() end
    if not (pair.EARLY_STOP and pair.EARLY_STOP[status]) then push(sim+1.0,{e='watch',boot=boots}) end
  end
  local function apply_world(ev,in_sup)
    local e=ev.e
    if e=='power_off' then
      if not D.powered then return end
      if fired(ev.cut) then return end
      D.tear=nil
      if in_sup then D.cut_ev=ev;cut_now() end
      do_power_off(ev);return
    end
    if ev.boot~=nil and ev.boot~=boots then return end
    if not D.powered and e~='power_on' and e~='jump' and e~='sample' and e~='end' and e~='arm' then return end
    if e=='owner_start' then
      local ok,reply=pcall(control.start,deps(),canon.object({control_revision=ctl.revision_locked(env),request_source='manual'}))
      local r
      if not ok then r='error '..tostring(type(reply)=='table' and reply.code or reply)
      elseif reply==control.FALLBACK then
        agent_start()
        local rok,again=pcall(control.start,deps(),canon.object({control_revision=ctl.revision_locked(env),request_source='manual'}))
        if rok and again~=control.FALLBACK then r=(again.blockers and again.blockers[1]) or (again.accepted and 'accepted') or '?'
        else r='FALLBACK' end
      else r=(reply.blockers and reply.blockers[1]) or (reply.accepted and 'accepted') or '?' end
      note('owner_start',r)
    elseif e=='owner_stop' then
      local ok,reply=pcall(control.stop,deps(),canon.object({request_source='manual'}))
      local r
      if not ok then r='error' elseif reply==control.FALLBACK then r='FALLBACK'
      else r=reply.already_requested and 'already_requested' or (reply.queued and 'queued' or tostring(reply.code)) end
      note('owner_stop',r)
    elseif e=='policy' then B.settings.recovery_return_policy=ev.v
    elseif e=='set' then flags[ev.k]=(ev.v==true);recompute()
    elseif e=='renumber' then env.identity=run.sha256(env.identity..'renumber');D.renumber_until=sim+RENUMBER_BLOCK;note('renumber',canon.null)
    elseif e=='renumber_reserve' then renumber_reserve()
    elseif e=='watch' then early_watch()
    elseif e=='ntp' then run.wall_now=real
    elseif e=='jump' then run.wall_now=run.wall_now+num(ev.v)
    elseif e=='power_on' then do_power_on()
    elseif e=='modules' then
      if D.boot_of_modules~=boots then D.boot_of_modules=boots;D.sup_ready=true end
    elseif e=='arm' then
      if fired(ev.cut) then return end
      if not isnull(ev.cut.cond) then local a={};for k,v in pairs(ev.cut) do a[k]=v end;a.t_arm=sim;D.armed=a end
    elseif e=='sample' then snap(ev.tag)
    elseif e=='end' then D.ended=true;error(ENDED,0) end
  end

  local function mon_tick()
    D.in_mon=true
    local ok,err=pcall(D.monitor.tick)
    D.in_mon=false
    if not ok then
      if err==KILLED or err==ENDED then error(err,0) end
      if D.mon_error==nil then D.mon_error=tostring(type(err)=='table' and (err.code or canon.encode(err)) or err) end
    end
    D.mon_next=sim+boot_resume.EVERY
  end

  local function advance_to(target,in_sup)
    while true do
      local nxt=heap[1] and heap[1].t or math.huge
      local mt=(D.monitor~=nil and D.mon_next~=nil) and D.mon_next or math.huge
      local tt=math.min(nxt,mt)
      if tt>target then break end
      set_sim(math.max(tt,sim))
      if mt<=nxt then
        mon_tick()
        if D.powered then sample() end
      else
        local item=table.remove(heap,1)
        apply_world(item.ev,in_sup)
        local e=item.ev.e
        if D.powered and e~='sample' and e~='end' and e~='arm' and e~='watch' then sample() end
      end
    end
    set_sim(math.max(target,sim))
  end
  -- every sleep of the product and of the driver goes through the time axis
  -- at least 1 ms per sleep (as pc_driver.py: a real sleep always takes time)
  run.advance=function(seconds) if D.ended then error(ENDED,0) end;if D.dead then error(KILLED,0) end;advance_to(sim+math.min(math.max(seconds or 0,0.001),120),D.in_sup) end
  env.sleep=function(s) run.advance(tonumber(s) or 0) end

  -- no fast-forward near an owner click, an armed or timed cut (as pc_driver.py busy_soon)
  local function busy_soon()
    if D.armed~=nil then return true end
    for _,h in ipairs(heap) do
      local e=h.ev.e
      if h.t<sim+40 and (e=='owner_start' or e=='owner_stop' or e=='arm' or (e=='power_off' and live_power(h.ev))) then return true end
    end
    return false
  end
  local function supervisor()
    local ok,res=pcall(A.recover,env)
    if D.ended then return 'end' end
    if D.dead then return 'killed' end
    if not ok then return 'down',tostring(type(res)=='table' and res.code or res) end
    if res=='stopped' then return D.gave_up and 'giveup' or 'down' end
    local ctx={last_return=0,consumed=canon.object({}),last_trial=nil,last_attempt=0}
    while true do
      -- gate: the top of a pass
      if D.rec_done~=boots or D.new_sup then
        local first=D.rec_done~=boots
        D.rec_done=boots;D.new_sup=false
        if first and D.monitor==nil then D.monitor=new_monitor();D.mon_next=sim;mon_tick() end
      end
      if D.armed~=nil and sim>=D.armed.t_arm then eval_trigger(false) end
      local changed=sample()
      D.passes=D.passes+1
      D.quiet=changed and 0 or D.quiet+1
      if D.passes>20000 then error('too many passes',0) end
      if sim<=D.last_gate then advance_to(sim+1,true)
      elseif D.quiet>=3 and not busy_soon() then advance_to(sim+QUIET_JUMP,true) end
      D.last_gate=sim
      D.in_pass=true
      local pok,pause=pcall(A.iteration,env,ctx)
      D.in_pass=false
      if D.ended then return 'end' end
      if D.dead then return 'killed' end
      if not pok then return 'down',tostring(type(pause)=='table' and pause.code or pause) end
      if pause=='exit' then return 'down' end
      env.sleep(pause=='nap' and 2 or (tonumber(pause) or 2))
    end
  end

  -- start: the pre-phase events, the first cut
  recompute()
  for _,ev in ipairs(W.pre) do
    if ev.e=='power_off' and ev.torn==true then
      local cut={ref='abs',arm=num(ev.t),cond={field='any_write'},['then']='tear',tmax=num(ev.t)+(num(ev.win) or 1),ci='t'..D.cut_seq}
      D.cut_seq=D.cut_seq+1
      push(num(ev.t),{e='arm',cut=cut});push(cut.tmax,{e='power_off',torn=false,cut=cut})
    else
      local c={};for k,v in pairs(ev) do c[k]=v end
      push(num(ev.t),c)
    end
  end
  D.boot_of_modules=boots
  if #W.cuts>0 then schedule_cut(W.cuts[1],0)
  elseif W.kind=='timeline' then
    local lp=num(W.last_power_on)
    for _,tag in ipairs({'f15','hour','hour11'}) do push(lp+num(W.final[tag]),{e='sample',tag=tag}) end
    push(lp+num(W.final.hour11)+1,{e='end'})
    D.last_on=lp
  end
  lose_process()
  local function guarded(fn,...)
    local ok,a,b=pcall(fn,...)
    if ok then return a,b end
    if a==KILLED then return 'killed' end
    if a==ENDED then return 'end' end
    error(a,0)
  end
  while true do
    if D.powered and D.sup_ready then
      D.in_sup=true;D.dead=false;D.gave_up=false
      local why,err=guarded(supervisor)
      D.in_sup=false
      if why=='end' then break end
      if why=='killed' then
        D.dead=false
        local ev=D.cut_ev or {e='power_off',torn=true};D.cut_ev=nil
        local r=guarded(do_power_off,ev)
        if r=='end' then break end
      else
        D.downs=D.downs+1
        if err and #D.errors<5 then D.errors[#D.errors+1]=canon.object({t=canon.float(sim),err=string.sub(err,1,300)}) end
        -- v072 reverted (10.11.2026): the boot resume lives in the monitor process, not in the supervisor (twin: pc_driver.py)
        lose_process()
        events_log[#events_log+1]=canon.object({t=canon.float(sim),e='sup_'..why})
        if why=='giveup' then
          D.sup_ready=false
          local tn=math.huge
          for _,h in ipairs(heap) do if live_power(h.ev) or h.ev.e=='end' then tn=math.min(tn,h.t) end end
          if tn==math.huge then tn=sim+1 end
          if guarded(advance_to,tn,false)=='end' then break end
        else
          D.new_sup=true
          if guarded(advance_to,sim+5,false)=='end' then break end
        end
      end
    else
      if not heap[1] then break end
      if guarded(advance_to,heap[1].t,false)=='end' then break end
    end
  end
  local so=canon.object({});for k,v in pairs(snaps) do so[k]=v end
  return canon.object({samples=canon.array(samples),snaps=so,events=canon.array(events_log),downs=D.downs,errors=canon.array(D.errors),
    mon_error=D.mon_error or canon.null,cut_info=canon.array(cut_info),torn=canon.array(torn),passes=D.passes,boots=boots,
    last_on=D.last_on and canon.float(D.last_on) or canon.null})
end

local function main()
  local f=assert(io.open(arg[1],'rb'));local text=f:read('*a');f:close()
  local worlds=canon.plain(canon.decode(text))
  local out={}
  local errors=0
  for _,w in ipairs(worlds) do
    local started=os.clock()
    local ok,res=xpcall(function() return world_run(w) end,function(e) return debug.traceback(tostring(type(e)=='table' and (e.code or canon.encode(e)) or e),2) end)
    if not ok then res=canon.object({driver_error=string.sub(res,-3000),samples=canon.array({})});errors=errors+1 end
    res.id=w.id;res.runtime='lua';res.seconds=canon.float(os.clock()-started+0.0001)
    out[#out+1]=res
  end
  local g=assert(io.open(arg[2],'wb'));g:write(canon.encode(canon.array(out)));g:close()
  print(string.format('PC-DRIVER lua: %d worlds, %d driver errors',#out,errors))
end
main()
