-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-70 A70-HANG B (private/fix-a1270/A70-HANG.ru.md; MT3000 22.11.2026 10:43 hang, boot 11:05, stuck 11:06-11:34): after a hard hang
-- with the journal COMMITTED on the reserve (Auto switched at 10:36) the boot cleanup held HELD-ON-RESERVE SOURCE-NOT-VERIFIED for 28+ min:
-- no pair tunnel was up (the fast boot skips a COMMITTED journal, ensure_devices saw the lane tunnels up, the a12-65 safety net covered
-- RESERVE-NOT-CONNECTED only), the owner's Stop never finished, Start was refused, the LAN had no internet. Now the held cleanup starts the
-- down pair tunnels for SOURCE-NOT-VERIFIED too (also after a Stop), and a hold never lasts for ever: after HOLD_FALLBACK_BOUND s the
-- journal is closed on a channel the kernel and a live probe prove (PAIR-RECOVERY-FALLBACK); nothing proven keeps the VPN-only guard
-- (PAIR-RECOVERY-FALLBACK-NO-ROUTE). Python twin: tests/test_a1270_hang.py (shared cases: tests/hang_recovery_cases.json).
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
local t=dofile(here..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local R=require('rollback')
local A=require('auto')
local ctl=require('auto_control')
local pair=require('pair')
local control=require('control_request')
local boot_resume=require('boot_resume')
local durable=require('durable')
local P=pair.policy

local function cases()
  local f=assert(io.open(here..'/../hang_recovery_cases.json','rb'));local text=f:read('*a');f:close()
  return canon.decode(text)
end
local function arr(list) local o={};for i,x in ipairs(list) do o[i]=x end;return canon.array(o) end
local function quiet() local log=durable.log;local lines={};durable.log=function(l) lines[#lines+1]=l end;return function() durable.log=log end,lines end

-- one automatic failover onto the reserve (COMMITTED), then the hold the boot cleanup writes
local function held(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=arr({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED','the failover commits')
  j.phase='HELD-ON-RESERVE';j.reason='SOURCE-NOT-VERIFIED';j.reserve_healthy=false
  T.journal_write(env,j)
  return t.journal(env)
end

t.test('shared cases: constants of both twins',function()
  local c=cases()
  t.eq({pair.HOLD_FALLBACK_BOUND,pair.HOLD_FALLBACK_EVERY},{c.bound,c.every})
  t.eq(R.HOLD_FALLBACK_CODE,'PAIR-RECOVERY-FALLBACK');t.eq(pair.HOLD_FALLBACK_NO_ROUTE_CODE,'PAIR-RECOVERY-FALLBACK-NO-ROUTE')
end)

t.test('shared cases: recovery_fallback_due bound and pacing',function()
  for _,case in ipairs(cases().due) do
    local env=t.env()
    pair.hold_fallback_reset()
    for i,step in ipairs(case.steps) do
      env.run.mono_now=step.clock
      t.eq(pair.recovery_fallback_due(env,canon.object({phase=step.phase,tx=step.tx})),step.due,case.name..' step '..i)
      if step.try then pair.hold_fallback_track.last=step.clock end
    end
  end
  pair.hold_fallback_reset()
end)

t.test('shared cases: hold_fallback closes on the proven channel, else writes nothing',function()
  local restore=quiet()
  for _,case in ipairs(cases().fallback) do
    local env=t.env()
    local j=held(env)
    local orders={before=j.before,after=j.after}
    env.backend.kernel=arr(orders[case.kernel]);env.backend.uci=arr(orders[case.uci or case.kernel])
    env.backend.health_of[j.source]=case.health.source;env.backend.health_of[j.target]=case.health.target
    if case.foreign then env.backend.hash=string.rep('cd',32) end
    local uci_before=table.concat(env.backend.uci,',')
    local applies=0;local apply=env.backend.apply
    env.backend.apply=function(...) applies=applies+1;return apply(...) end
    local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
    local after=t.journal(env)
    if case.role==canon.null then
      t.eq(role,nil,case.name);t.eq(closed,false,case.name);t.eq(applies,0,case.name)
      t.eq(after.phase,'HELD-ON-RESERVE',case.name);t.eq(table.concat(env.backend.uci,','),uci_before,case.name)
    else
      t.eq({role,closed},{case.role,case.closed},case.name)
      t.eq(after.recovery_fallback,case.role,case.name);t.eq(after.kernel_policy_verified,true,case.name)
      if case.closed then
        t.eq({after.phase,after.reason},{'ROLLED-BACK','PAIR-RECOVERY-FALLBACK'},case.name);t.eq(after.restored_order,orders[case.restored],case.name)
      else
        t.eq({after.phase,after.reason,after.reserve_healthy},{'HELD-ON-RESERVE','SOURCE-NOT-VERIFIED',true},case.name)
      end
      t.eq(env.backend.kernel,orders[case.restored],case.name)
      t.eq(applies>0,case.moved,case.name..' moved')
    end
  end
  restore()
end)

t.test('NANO-A (hang 102bbace X2): an unproven move restores the held order',function()
  local restore,lines=quiet()
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
  local applies=0
  env.backend.apply=function() applies=applies+1 end  -- the vendor rebuild moves nothing: the kernel attest stays on the reserve
  local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
  restore()
  t.eq(role,nil);t.eq(closed,false)
  t.eq(table.concat(env.backend.uci,','),table.concat(j.after,','),'the held order is back')
  t.eq(applies,2,'the unproven move and the restore')
  local text=table.concat(lines,string.char(10))
  t.truthy(string.find(text,'the held order is restored',1,true),text)
  t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
end)

t.test('Nano X2: an error reading the order after an unproven move restores the held order (test_a1270_hang.py twin)',function()
  local restore,lines=quiet()
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
  local applies=0;env.backend.apply=function() applies=applies+1 end
  local reads=0;local order=env.backend.order
  env.backend.order=function(...) reads=reads+1;if reads==2 then error('uci read failed') end;return order(...) end
  local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
  restore()
  t.eq(role,nil);t.eq(closed,false)
  t.eq(table.concat(env.backend.uci,','),table.concat(j.after,','),'the held order is back')
  t.eq(applies,2,'the unproven move and the restore')
  t.truthy(string.find(table.concat(lines,' | '),'the held order is restored',1,true))
end)

local function flash_journal(env)
  return require('journal').read({fs=env.run.fs,path=T.paths(env).journal,hash=env.run.sha256})
end
local function ram_present(env) return env.run.fs.read(env.runtime..'/'..T.RAM_JOURNAL)~=nil end

t.test('OP-M2 (Opus review 22.11; shared cases journal_write_failure): a failed journal write after the proven move keeps the kernel on the proven channel (test_a1270_hang.py twin)',function()
  local sc=cases().journal_write_failure_scenario
  for _,case in ipairs(cases().journal_write_failure) do
    local restore,lines=quiet()
    T.ram_flush_last=nil
    local env=t.env()
    local j=held(env)
    local orders={before=j.before,after=j.after}
    env.backend.kernel=arr(orders[sc.kernel_start]);env.backend.uci=arr(orders[sc.kernel_start])
    env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
    local applies=0;local apply=env.backend.apply
    env.backend.apply=function(...) applies=applies+1;return apply(...) end
    local write=T.journal_write
    T.journal_write=function() if case.error=='storage' then error('durable: No space left on device',0) end;error('JOURNAL-INTEGRITY-FAILED',0) end
    local counts,roles={}, {}
    local first=nil
    for try=1,3 do
      local before=applies
      local cur=t.journal(env)
      local ok,role,closed=pcall(R.hold_fallback,env,cur,arr({'r1','r2'}))
      t.truthy(ok,tostring(role))
      counts[try]=applies-before;roles[try]=role
      if try==1 then first={role,closed,cur} end
    end
    T.journal_write=write
    restore()
    t.eq(counts,case.applies,case.name..': vendor rebuilds per try')
    t.eq(first[1],case.role~=canon.null and case.role or nil,case.name);t.eq(first[2],case.closed,case.name)
    t.eq(table.concat(env.backend.kernel,','),table.concat(orders[sc.kernel_end],','),case.name..': the kernel stays on the proven channel')
    t.eq(table.concat(env.backend.uci,','),table.concat(orders[sc.kernel_end],','),case.name..': the UCI order stays on the proven channel')
    t.eq(flash_journal(env).phase,'HELD-ON-RESERVE',case.name..': the flash keeps the held record')
    t.eq(ram_present(env),case.ram_kept,case.name..': RAM journal')
    local text=table.concat(lines,' | ')
    if case.ram_kept then
      t.eq(t.journal(env).phase,'ROLLED-BACK',case.name..': the reader sees the RAM journal')
      t.eq(first[3].phase,'ROLLED-BACK',case.name..': the caller follows the RAM journal')
      t.truthy(string.find(text,sc.ram_code..': the journal of the proven primary',1,true),text)
    else
      t.eq(t.journal(env).phase,'HELD-ON-RESERVE');t.eq(first[3].recovery_fallback,nil,'the caller keeps the held journal')
      t.truthy(string.find(text,'the journal write of the proven primary',1,true),text)
    end
    t.truthy(not string.find(text,'the held order is restored',1,true),text)
  end
end)

t.test('OP-M2: the RAM journal goes to the flash when it takes writes again, and a newer flash write removes it (test_a1270_hang.py twin)',function()
  local restore=quiet()
  T.ram_flush_last=nil
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
  local write=T.journal_write
  T.journal_write=function() error('durable: Read-only file system',0) end
  local role=R.hold_fallback(env,j,arr({'r1','r2'}))
  t.eq(role,'source')
  t.eq(t.journal(env).phase,'ROLLED-BACK');t.eq(flash_journal(env).phase,'HELD-ON-RESERVE')
  env.run.mono_now=env.run.mono_now+10
  t.eq(t.journal(env).phase,'ROLLED-BACK','still unwritable and inside the pacing: the RAM journal stands')
  T.journal_write=write
  env.run.mono_now=env.run.mono_now+T.RAM_FLUSH_EVERY+1
  t.eq(t.journal(env).phase,'ROLLED-BACK');t.eq(flash_journal(env).phase,'ROLLED-BACK','the flash took the journal')
  t.eq(ram_present(env),false,'the RAM copy is gone')
  restore()
end)

t.test('OP-M2: a RAM journal of another transaction is ignored, a newer flash write removes it (test_a1270_hang.py twin)',function()
  local restore=quiet()
  T.ram_flush_last=nil
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
  local write=T.journal_write
  T.journal_write=function() error('durable: No space left on device',0) end
  R.hold_fallback(env,j,arr({'r1','r2'}))
  t.eq(t.journal(env).phase,'ROLLED-BACK')
  local f=flash_journal(env)
  f.tx=string.rep('ab',16)  -- another transaction held on the flash (written behind the writer)
  env.run.fs.write_atomic(T.paths(env).journal,require('journal').envelope(f,env.run.sha256))
  t.eq(t.journal(env).phase,'HELD-ON-RESERVE','the RAM journal of the other transaction is ignored')
  T.journal_write=write
  T.journal_write(env,f)
  t.eq(ram_present(env),false,'a successful write removes the RAM copy')
  restore()
end)

t.test('Codex H1: the restore attests the kernel when the UCI order already matches (test_a1270_hang.py twin)',function()
  local restore,lines=quiet()
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.before)
  env.backend.health_of[j.source]=true;env.backend.health_of[j.target]=false
  local applies=0;local apply=env.backend.apply
  env.backend.apply=function(...)
    applies=applies+1
    if applies==1 then env.backend.kernel=arr({'broken'});error('iptables-restore interrupted') end
    return apply(...)
  end
  local role,closed=R.hold_fallback(env,j,arr({'r1','r2'}))
  restore()
  t.eq(role,nil);t.eq(closed,false)
  t.eq(applies,2,'the failed rebuild and the rebuild of the restore')
  t.eq(table.concat(env.backend.kernel,','),table.concat(j.before,','),'the kernel rules match the held UCI order again')
  local text=table.concat(lines,' | ')
  t.truthy(string.find(text,'the UCI order matched, the kernel rules were rebuilt',1,true),text)
  t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
end)

t.test('Codex H1: a kernel attested on the held carrier with the same UCI order is left alone',function()
  local env=t.env()
  local j=held(env)
  env.backend.kernel=arr(j.after);env.backend.uci=arr(j.after)
  local applies=0;env.backend.apply=function() applies=applies+1 end
  R.hold_fallback_restore(env,j,arr(j.after),'target')
  t.eq(applies,0,'nothing rebuilt')
end)

t.test('NANO-A (hang 102bbace X1): a Start during the held recovery is not overwritten by the fallback handover',function()
  local env=t.env()
  local read,save=pair.read_state,pair.save
  local saved=0
  pair.save=function() saved=saved+1 end
  local state={id=string.rep('1',32),phase='STOPPING',order=arr({'r1','r2'}),policy_hash=string.rep('ab',32),owned=arr({})}
  for _,record in ipairs({canon.object({id=string.rep('2',32),phase='RUNNING'}),canon.object({id=string.rep('1',32),phase='STOPPED'})}) do
    pair.read_state=function() return record end
    t.eq(pair.fallback_handover(env,state,canon.object({tx=string.rep('t',32)})),false)
    t.eq(saved,0);t.eq(state.handover,nil)
  end
  pair.read_state=function() return canon.object({id=string.rep('1',32),phase='STOPPING'}) end
  t.eq(pair.fallback_handover(env,state,canon.object({tx=string.rep('t',32)})),true)
  t.eq({saved,state.phase,state.handover.fallback},{1,'STOPPED',true})
  pair.read_state,pair.save=read,save
end)

t.test('cleanup_tunnel_start: SOURCE-NOT-VERIFIED and an owner Stop start the down pair tunnels (incident 22.11)',function()
  local env=t.env()
  local started={}
  env.backend.carry_pair=function() return {{id='wireguard:peer_1',interface='wgclient2'},{id='openvpn:1_1',interface='ovpnclient3'}} end
  env.backend.tunnel_up=function() return false end
  env.backend.tunnel_start=function(m) started[#started+1]=m.interface;return true end
  local saved={pair.owner_stop,pair.carry_marker}
  pair.owner_stop=function() return true end
  pair.carry_marker=function() return nil end
  pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  local restore,lines=quiet()
  local ok,err=pcall(function()
    env.run.mono_now=120
    t.eq(pair.cleanup_tunnel_start(env,{},canon.object({phase='HELD-ON-RESERVE',reason='SOURCE-NOT-VERIFIED'})),'STARTED')
    t.eq(started,{'wgclient2','ovpnclient3'})
    t.truthy(string.find(lines[#lines],'HELD-ON-RESERVE SOURCE-NOT-VERIFIED',1,true),lines[#lines])
  end)
  restore()
  pair.owner_stop,pair.carry_marker=saved[1],saved[2];pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  if not ok then error(err,0) end
end)

------------------------------------------------------------------------------------------------------
-- the incident replay (the router fixture of test_boot_held.lua, trimmed): a RUNNING pair session, an automatic failover onto the
-- reserve (COMMITTED), a lane tunnel up that is no pair member, then the hang reboot (RAM gone, all tunnels down but the lane)
------------------------------------------------------------------------------------------------------
-- the harness selection names the pair wgclient1/ovpnclient1 (the stand: wgclient2/ovpnclient3); the lane tunnel is wgclient9
local WG,OVPN,LANE='wgclient1','ovpnclient1','wgclient9'
local function router(opts)
  opts=opts or {}
  local IFACE={['wireguard:peer_1']=WG,['openvpn:1_1']=OVPN}
  local env=t.env()
  local B=env.backend
  local up={[WG]=true,[OVPN]=true,[LANE]=true}
  local up_at={[WG]=-1e9,[OVPN]=-1e9,[LANE]=-1e9}
  local net_log={ifup={},ifdown={},started={}}
  env.up,env.up_at,env.net_log,env.dead=up,up_at,net_log,opts.dead or {}
  local guard=B.guard
  B.guard=function(devices,revision)
    if devices~=nil and #devices==0 then error(setmetatable({code='UNSAFE-GUARD-DEVICE'},ctl.Refused),0) end
    return guard(devices,revision)
  end
  -- the lane tunnel is a configured VPN profile too: devices() is never empty while it is up (ensure_devices revives nothing)
  B.devices=function() local out={};for _,name in ipairs({OVPN,WG,LANE}) do if up[name] then out[#out+1]=name end end;return out end
  B.health=function(id) local name=IFACE[id];return name~=nil and up[name]==true and env.dead[id]~=true end
  B.recovery_ready=function(id) return B.health(id) end
  B.carry_pair=function() return {{id='wireguard:peer_1',interface=WG},{id='openvpn:1_1',interface=OVPN}} end
  B.tunnel_up=function(m) return up[m.interface]==true end
  B.tunnel_start=function(m) net_log.started[#net_log.started+1]=m.interface;up[m.interface]=true;up_at[m.interface]=env.run.clock();return true end
  local rows=canon.array({canon.object({['.name']=WG,proto='wgclient',auto='0',disabled='0'}),canon.object({['.name']=OVPN,proto='ovpnclient',auto='0',disabled='0'})})
  env.net={network=function() return canon.decode(canon.encode(rows)) end,
    identity=function() return string.rep('aa',32) end,configs=function() return canon.object({}) end,
    changed=function() return false end,
    client_down=function(name) return not up[name] end,
    ifup=function(name,revision) env.run.require_revision(revision);net_log.ifup[#net_log.ifup+1]=name;up[name]=true;up_at[name]=env.run.clock() end,
    ifdown=function(name) net_log.ifdown[#net_log.ifdown+1]=name;up[name]=false end,
    quiet=function() end,set_disabled=function() end,interface_exists=function(name) return up[name] end}
  local sel=B.selection
  local id=string.rep('11',16)
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,time=canon.float(env.run.wall()),id=id,request_source='manual'})))
  pair.save(env,canon.object({id=id,phase='RUNNING',ran=true,started=canon.float(env.run.wall()-600),revision=env.revision,network_identity=string.rep('aa',32),
    interfaces=canon.object({[WG]='wgclient',[OVPN]='ovpnclient'}),protected=canon.object({}),owned=canon.array({WG,OVPN}),
    before_flags=canon.object({[WG]='0',[OVPN]='0'}),process_bindings=sel.process_bindings,order=canon.array({'r1','r2'}),policy_hash=t.HEX64,
    policy_roles=P.proof(sel)}))
  T.attempt(env,sel,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  t.eq(T.journal_read(env).phase,'COMMITTED','the automatic failover onto the reserve before the hang (10:36)')
  env.run.fs.write_atomic(env.persist..'/'..boot_resume.MARKER,boot_resume.marker(env.run.wall()-900))
  return env
end
local function hang_reboot(env)
  for path in pairs(env.run.fs.files) do if string.sub(path,1,#env.runtime+1)==env.runtime..'/' then env.run.fs.files[path]=nil end end
  env.up[WG]=false;env.up[OVPN]=false  -- GL autostart is off for the pair; the lane tunnel comes up by GL itself
  pair.revive_log_reset();pair.handover_log_reset();pair.hold_fallback_reset()
  pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  env.backend.guarded=false;env.backend.guard_calls={}
  env.backend.kernel={};for i,x in ipairs(env.backend.uci) do env.backend.kernel[i]=x end
  env.run.mono_now=60
  -- the stand refused the boot handover (RESERVE-HEALTH false at 120.4 s); the replay keeps it out, as test_boot_held 'today'
  env.run.fs.write_atomic(env.runtime..'/'..pair.HANDOVER_FILE,canon.encode(canon.object({state='handed'})))
end
local function start_deps(env)
  local fs=env.run.fs
  return {read=function(p) if p=='/proc/sys/kernel/random/uuid' then return ctl.uuid_hex() end;return fs.read(p) end,
    write=function(p,text) fs.write_atomic(p,text) end,exists=function(p) return fs.read(p)~=nil end,
    now=env.run.wall,clock=env.run.clock,runtime=env.runtime,persist=env.persist,try_lock=function(fn) return true,fn() end,
    native_policy=function() return canon.encode(env.backend.policy()) end,journal=function() return T.journal_read(env) end,
    auto_blocker=function() return nil end,preparation=function() return {checks={}} end,
    read_state=function() return pair.read_state(env) end,intent=function() return pair.intent(env) end}
end
-- one replay: seconds of uptime, an owner Stop at stop_at (uptime), the result row
local function replay(env,seconds,stop_at)
  A.recover(env)
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  local closed_at,stopped=nil,false
  while env.run.clock()<seconds do
    if stop_at and not stopped and env.run.clock()>=stop_at then
      stopped=true;ctl.stop_latch(env,canon.null);pair.stop_locked(env,ctl.revision_locked(env))
    end
    pcall(A.iteration,env,ctx)
    if closed_at==nil and T.journal_read(env).phase=='ROLLED-BACK' then closed_at=env.run.clock() end
    env.run.advance(15)
  end
  return {closed_at=closed_at,journal=T.journal_read(env),state=pair.read_state(env)}
end

t.test('replay control (the -69 logic): the hold never ends, the pair stays down, the owner Stop does not finish',function()
  local restore,lines=quiet()
  local reasons,bound=pair.CLEANUP_TUNNEL_REASONS,pair.HOLD_FALLBACK_BOUND
  pair.CLEANUP_TUNNEL_REASONS={['RESERVE-NOT-CONNECTED']=true};pair.HOLD_FALLBACK_BOUND=1e9
  local ok,err=pcall(function()
    local env=router({dead={['wireguard:peer_1']=true}})
    hang_reboot(env)
    local r=replay(env,1800,660)
    t.eq(r.closed_at,nil,'never closed in 30 min');t.eq(r.journal.phase,'HELD-ON-RESERVE');t.eq(r.journal.reason,'SOURCE-NOT-VERIFIED')
    t.eq({env.up[WG],env.up[OVPN]},{false,false},'nobody started the pair tunnels');t.eq(#env.net_log.started,0)
    local text=table.concat(lines,'\n')
    t.truthy(string.find(text,'PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED (journal HELD-ON-RESERVE, owner Stop yes)',1,true),'the stand line')
  end)
  pair.CLEANUP_TUNNEL_REASONS,pair.HOLD_FALLBACK_BOUND=reasons,bound
  restore()
  if not ok then error(err,0) end
end)

t.test('replay fix: a healthy primary - the pair is started by the held cleanup and the session returns to it (no fallback)',function()
  local restore,lines=quiet()
  local env=router()
  hang_reboot(env)
  local r=replay(env,1200)
  restore()
  t.truthy(r.closed_at~=nil and r.closed_at<=200,'closed at '..tostring(r.closed_at))
  t.eq(r.journal.phase,'ROLLED-BACK');t.truthy(r.journal.reason~='PAIR-RECOVERY-FALLBACK',tostring(r.journal.reason))
  t.eq(r.journal.restored_order,{'r1','r2'})
  local text=table.concat(lines,'\n')
  t.truthy(string.find(text,'PAIR-CLEANUP-TUNNEL-START: the boot cleanup waits (journal HELD-ON-RESERVE SOURCE-NOT-VERIFIED)',1,true),text)
end)

t.test('replay fix: a dead primary - after the bound the session hands the working reserve over, the Start adopts it',function()
  local restore,lines=quiet()
  local env=router({dead={['wireguard:peer_1']=true}})
  hang_reboot(env)
  local r=replay(env,900)
  restore()
  t.eq(r.closed_at,nil,'the journal stays on the reserve (a primary-first session cannot close there)')
  t.eq({r.journal.phase,r.journal.recovery_fallback,r.journal.reserve_healthy},{'HELD-ON-RESERVE','target',true})
  t.eq(env.backend.kernel,r.journal.after,'the kernel carries the working reserve')
  t.eq(r.state.phase,'STOPPED');t.eq(r.state.handover.fallback,true);t.eq(r.state.handover.tx,r.journal.tx)
  t.eq({env.up[WG],env.up[OVPN]},{true,true},'the pair tunnels were started by the held cleanup')
  local text=table.concat(lines,string.char(10))
  t.truthy(string.find(text,'PAIR-RECOVERY-FALLBACK: the held recovery did not finish in time; the LAN goes through the working reserve',1,true),text)
  t.truthy(pair.handover_valid(env,r.state.handover),'kept for the owner Start without a resume window')
  -- the owner's Start (much later) is accepted and the new session adopts the reserve (COMMITTED BOOT-RESERVE-ADOPTED)
  env.run.advance(3600)
  local reply=control.start(start_deps(env),canon.object({control_revision=ctl.revision_locked(env),request_source='manual'}))
  t.eq(reply.accepted,true,canon.encode(reply))
  local ctx={last_return=0,consumed=canon.object({}),last_attempt=0}
  local restore2,l2=quiet()
  local iok,ierr=pcall(A.iteration,env,ctx)
  restore2()
  if os.getenv('HANG_DEBUG') then print(iok,ierr and (type(ierr)=='table' and ierr.code or tostring(ierr)));for _,l in ipairs(l2) do print(l) end;print(canon.encode(pair.read_state(env)));print(canon.encode(pair.intent(env))) end
  local j=T.journal_read(env)
  t.eq({j.phase,j.reason},{'COMMITTED','BOOT-RESERVE-ADOPTED'})
end)

t.test('replay fix: the owner Stop with a dead primary finishes on the working reserve (bounded)',function()
  local restore=quiet()
  local env=router({dead={['wireguard:peer_1']=true}})
  hang_reboot(env)
  local r=replay(env,1500,200)
  restore()
  t.eq(r.journal.phase,'HELD-ON-RESERVE');t.eq(r.journal.recovery_fallback,'target')
  t.eq(r.state.phase,'STOPPED','the Stop finished (the session ends on the working reserve)')
end)

t.test('replay fix: nothing works - the kill switch stays, NO-ROUTE is said (rate-limited), tunnel starts are bounded',function()
  local restore,lines=quiet()
  local env=router({dead={['wireguard:peer_1']=true,['openvpn:1_1']=true}})
  hang_reboot(env)
  local r=replay(env,1800)
  restore()
  t.eq(r.closed_at,nil);t.eq(r.journal.phase,'HELD-ON-RESERVE')
  t.eq(env.backend.guarded,true,'the VPN-only guard stays');t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
  local no_route,tries=0,0
  for _,l in ipairs(lines) do
    if string.find(l,'PAIR-RECOVERY-FALLBACK-NO-ROUTE:',1,true) then no_route=no_route+1 end
    if string.find(l,'down pair tunnels started again',1,true) then tries=tries+1 end
  end
  t.truthy(no_route>=1 and no_route<=3,'NO-ROUTE lines '..no_route)
  t.truthy(tries<=pair.HOLD_FALLBACK_TUNNEL_TRIES,'tries '..tries)
end)

t.run()
