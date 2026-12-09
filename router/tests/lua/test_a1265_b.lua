-- a12-65 B (private/fix-a1265/B-DIAG.ru.md, B-FIX.ru.md): B1 a confirmed return closes the pair journal (no RESERVE-HOLD after a power
-- cut, the fast boot starts the pair, no endless cleanup wait), B2 an interrupted return is finished on the primary, a rollback refused
-- POLICY-IDENTITY-CHANGED closes on the channel the kernel proves, B3 the supervisor's own end names itself. Python twin: tests/test_a1265_b.py
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local R=require('rollback')
local FR=require('forward_resume')
local A=require('auto')
local pair=require('pair')
local I=require('interruption')
local P=pair.policy

local function arr(...) return canon.array({...}) end
local function on_reserve(env)
  env.backend.uci={'r2','r1'};env.backend.kernel={'r2','r1'}
  env.backend.selection.order=arr('r2','r1')
end
-- a planned return from the reserve-first session order to the primary, confirmed by the router probes
local function confirmed_return(env)
  on_reserve(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_destination='source',pair_return=true,
    pair_session_order=arr('r2','r1')})
  return t.journal(env)
end
local function has_phase(j,phase)
  for _,row in ipairs(j.phase_evidence or {}) do if row.phase==phase then return true end end
  return false
end
-- the COMMITTED journal alpha12-64 wrote for the same confirmed return
local function legacy(env)
  local j=confirmed_return(env)
  j.phase='COMMITTED';j.restored_order=nil;j.finished=nil;j.reason=nil
  T.journal_write(env,j)
  return t.journal(env)
end
-- the return journal of a process that ended in APPLYING after its in-place rollback refused (MT3000 21.11 01:15)
local function interrupted_return(env)
  local j=confirmed_return(env)
  j.phase='APPLYING';j.restored_order=nil;j.finished=nil;j.reason=nil;j.confirmed=nil
  j.failure_code='KERNEL-POLICY-UNVERIFIED';j.rollback_failures=1;j.rtp_dispatched=true
  T.journal_write(env,j)
  return t.journal(env)
end

t.test('B1: a confirmed return closes the journal ROLLED-BACK on the primary (COMMITTED only in the phase evidence)',function()
  local env=t.env()
  local j=confirmed_return(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(j.reason,'PRIMARY-STABLY-RECOVERED')
  t.eq(j.restored_order,{'r1','r2'});t.eq(P.current_role(j),'source')
  t.truthy(has_phase(j,'COMMITTED'),'COMMITTED noted');t.truthy(not pair.open_return(j),'nothing left open')
  t.truthy(j.confirmed~=nil and j.finished~=nil and canon.encode(j.finished)==canon.encode(j.confirmed),'confirmed and finished')
  t.eq(env.backend.uci,{'r1','r2'});t.eq(env.backend.kernel,{'r1','r2'})
end)

t.test('B1: a forward switch still commits (COMMITTED, role target)',function()
  local env=t.env()
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=arr('r1','r2'),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  local j=t.journal(env)
  t.eq(j.phase,'COMMITTED');t.eq(P.current_role(j),'target');t.truthy(not pair.open_return(j))
  t.eq(pair.settle_return_boot(env),false);t.eq(t.journal(env).phase,'COMMITTED')
end)

t.test('B1 safety net: the open journal of alpha12-64 is no reserve hold and the recovery closes it on its live order',function()
  local env=t.env()
  local j=legacy(env)
  t.truthy(pair.open_return(j),'open return')
  t.eq(I.classify({fresh=true,previous='running',phase=j.phase,role=P.current_role(j),auto_on=true}),'RESTART-INTERRUPTED-OPERATION')
  t.eq(I.classify({fresh=true,previous='running',phase=j.phase,role='target',auto_on=true}),'RESTART-INTERRUPTED-RESERVE-HOLD')
  t.eq(pair.settle_return_boot(env),true)
  local after=t.journal(env)
  t.eq(after.phase,'ROLLED-BACK');t.eq(after.restored_order,{'r1','r2'});t.eq(after.tx,j.tx)
  t.eq(pair.settle_return_boot(env),false,'once')
end)

t.test('B1 safety net: a live order that is not the return order leaves the open journal to the cleanup',function()
  local env=t.env()
  legacy(env)
  env.backend.uci={'r2','r1'}
  t.eq(pair.settle_return_boot(env),false);t.eq(t.journal(env).phase,'COMMITTED')
end)

t.test('B1: the cleanup keeps the working primary of a confirmed return (session started reserve-first)',function()
  local env=t.env()
  local j=confirmed_return(env)
  local ctx=P.metadata(j)
  local state=canon.object({order=arr('r2','r1'),policy_hash=t.HEX64})
  local saved=pair.owner_stop
  pair.owner_stop=function() return false end
  local ok,err=pcall(function()
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,nil,arr('r1','r2'),t.HEX64),true)
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,'rev',arr('r1','r2'),t.HEX64),false,'an owner Stop of this revision')
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,nil,arr('r2','r1'),t.HEX64),false,'live order elsewhere')
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,nil,arr('r1','r2'),string.rep('cd',32)),false,'another policy')
    t.eq(pair.cleanup_keeps_return(env,canon.object({order=arr('r1','r2'),policy_hash=t.HEX64}),j,ctx,nil,arr('r1','r2'),t.HEX64),false,'session on the primary: nothing to keep')
    env.backend.health_of[j.source]=false
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,nil,arr('r1','r2'),t.HEX64),false,'a failing primary')
    env.backend.health_of[j.source]=nil
    pair.owner_stop=function() return true end
    t.eq(pair.cleanup_keeps_return(env,state,j,ctx,nil,arr('r1','r2'),t.HEX64),false,'the owner stopped Auto')
  end)
  pair.owner_stop=saved
  if not ok then error(err,0) end
end)

t.test('B1 safety net: the held cleanup without own carry starts the down pair tunnels once per boot',function()
  local env=t.env()
  local started={}
  local up={wgclient1=false,ovpnclient1=true}
  env.backend.carry_pair=function() return {{id='wireguard:peer_1',interface='wgclient1'},{id='openvpn:1_1',interface='ovpnclient1'}} end
  env.backend.tunnel_up=function(m) return up[m.interface] end
  env.backend.tunnel_start=function(m) started[#started+1]=m.interface;return true end
  local saved={pair.owner_stop,pair.carry_marker}
  pair.owner_stop=function() return false end
  pair.carry_marker=function() return nil end
  pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  local ok,err=pcall(function()
    local held=canon.object({phase='HELD-ON-RESERVE',reason='RESERVE-NOT-CONNECTED'})
    env.run.mono_now=60
    t.eq(pair.cleanup_tunnel_start(env,{},held),'WAIT')
    env.run.mono_now=120
    -- a12-70 (A70-HANG B): SOURCE-NOT-VERIFIED and an owner Stop no longer keep the pair tunnels down; another hold reason does
    t.eq(pair.cleanup_tunnel_start(env,{},canon.object({phase='HELD-ON-RESERVE',reason='OPERATOR-HOLD-RESERVE'})),'JOURNAL')
    pair.carry_marker=function() return {own=true,carrier='wireguard:peer_1'} end
    t.eq(pair.cleanup_tunnel_start(env,{},held),'CARRY')
    pair.carry_marker=function() return nil end
    t.eq(pair.cleanup_tunnel_start(env,{},held),'STARTED');t.eq(started,{'wgclient1'})
    t.eq(pair.cleanup_tunnel_start(env,{},held),'DONE');t.eq(#started,1)
  end)
  pair.owner_stop,pair.carry_marker=saved[1],saved[2];pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  if not ok then error(err,0) end
end)

t.test('a12-66 (Nano -65 p5 X2): a raised tunnel start is tried again, bounded (3) and spaced (30 s); a clean refusal is final',function()
  local env=t.env()
  local calls={}
  env.backend.carry_pair=function() return {{id='wireguard:peer_1',interface='wgclient1'},{id='openvpn:1_1',interface='ovpnclient1'}} end
  env.backend.tunnel_up=function(m) return m.interface=='ovpnclient1' end
  env.backend.tunnel_start=function(m) calls[#calls+1]=m.interface;error('netifd',0) end
  local saved={pair.owner_stop,pair.carry_marker}
  pair.owner_stop=function() return false end
  pair.carry_marker=function() return nil end
  pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  local ok,err=pcall(function()
    local held=canon.object({phase='HELD-ON-RESERVE',reason='RESERVE-NOT-CONNECTED'})
    env.run.mono_now=120;t.eq(pair.cleanup_tunnel_start(env,{},held),'ERROR')
    env.run.mono_now=130;t.eq(pair.cleanup_tunnel_start(env,{},held),'WAIT')
    env.run.mono_now=150;t.eq(pair.cleanup_tunnel_start(env,{},held),'ERROR')
    env.run.mono_now=180;t.eq(pair.cleanup_tunnel_start(env,{},held),'ERROR')
    env.run.mono_now=900;t.eq(pair.cleanup_tunnel_start(env,{},held),'DONE')
    t.eq(#calls,3)
    pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
    env.backend.tunnel_start=function() return false end
    t.eq(pair.cleanup_tunnel_start(env,{},held),'START-REFUSED')
    t.eq(pair.cleanup_tunnel_start(env,{},held),'DONE')
  end)
  pair.owner_stop,pair.carry_marker=saved[1],saved[2];pair.cleanup_tunnel_done=false;pair.cleanup_tunnel_tries=0;pair.cleanup_tunnel_last=nil
  if not ok then error(err,0) end
end)

t.test('B2: an interrupted return whose kernel is on the healthy primary is closed there (SUPERVISOR-RETURN-FINISHED)',function()
  local env=t.env()
  local j=interrupted_return(env)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r1','r2'}
  t.eq(FR.try(env,j),true)
  local after=t.journal(env)
  t.eq(after.phase,'ROLLED-BACK');t.eq(after.reason,'SUPERVISOR-RETURN-FINISHED');t.eq(after.restored_order,{'r1','r2'})
  t.eq(after.rollback_failures,0);t.eq(after.kernel_policy_verified,true)
  t.eq(env.backend.uci,{'r1','r2'},'nothing written')
end)

t.test('B2: the interrupted return is not finished when the kernel, the order or the primary do not prove it',function()
  local env=t.env()
  local j=interrupted_return(env)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r2','r1'}
  t.eq(select(2,FR.finish_return(env,j)),'KERNEL')
  env.backend.kernel={'r1','r2'};env.backend.health_of[j.source]=false
  t.eq(select(2,FR.finish_return(env,j)),'SOURCE-NOT-HEALTHY')
  env.backend.health_of[j.source]=nil;env.backend.uci={'r2','r1'};env.backend.kernel={'r2','r1'}
  t.eq(select(2,FR.finish_return(env,j)),'ORDER')
  t.eq(t.journal(env).phase,'APPLYING','nothing written')
end)

t.test('B2: a rollback refused POLICY-IDENTITY-CHANGED closes the return on the primary the kernel proves',function()
  local env=t.env()
  local j=interrupted_return(env)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r1','r2'};env.backend.hash=string.rep('cd',32)
  local resets={}
  env.backend.flow_reset=function(old,new) resets[#resets+1]={old,new};return {code='FLOW-RESET-OK'} end
  R.rollback(env,j,'SUPERVISOR-RECOVERY')
  local after=t.journal(env)
  t.eq(after.phase,'ROLLED-BACK');t.eq(after.reason,R.LIVE_CLOSE_REASON);t.eq(after.restored_order,{'r1','r2'})
  t.eq(env.backend.uci,{'r1','r2'},'nothing written');t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
  -- Nano X4 (review of -65, fixed in -66): the flows NATed to the channel left end, as after a rollback / live rescue
  t.eq(resets,{{j.target,j.source}})
end)

t.test('B2: identity change with the kernel still on the reserve closes on the restored order; unverified still refuses',function()
  local env=t.env()
  local j=interrupted_return(env)
  env.backend.uci={'r2','r1'};env.backend.kernel={'r2','r1'};env.backend.hash=string.rep('cd',32)  -- the reserve: the role of restore_order (before)
  R.rollback(env,j,'SUPERVISOR-RECOVERY')
  local after=t.journal(env)
  t.eq(after.phase,'ROLLED-BACK');t.eq(after.restored_order,{'r2','r1'})
  local env2=t.env()
  local j2=interrupted_return(env2)
  env2.backend.hash=string.rep('cd',32);env2.backend.uci={'r1','r2'};env2.backend.kernel={'r2','r1'}  -- unverified
  t.code('POLICY-IDENTITY-CHANGED',R.rollback,env2,j2,'SUPERVISOR-RECOVERY')
  t.eq(t.journal(env2).phase,'APPLYING')
  -- Nano X1: the restore channel the kernel is on must pass its live probe, else the refusal stays (give_up / live_rescue decide)
  local env3=t.env()
  local j3=interrupted_return(env3)
  env3.backend.uci={'r2','r1'};env3.backend.kernel={'r2','r1'};env3.backend.hash=string.rep('cd',32);env3.backend.health_of[j3.target]=false
  t.code('POLICY-IDENTITY-CHANGED',R.rollback,env3,j3,'SUPERVISOR-RECOVERY')
  t.eq(t.journal(env3).phase,'APPLYING')
end)

t.test('B3: the supervisor\'s own end writes the exit note the next start reads',function()
  local env=t.env()
  A.exit_note(env,'PAIR-RECOVERY-REQUIRED',canon.object({phase='APPLYING',tx=string.rep('ab',16),failure_code='KERNEL-POLICY-UNVERIFIED',rollback_failures=1}))
  local row=t.read(env,env.runtime..'/'..I.SELF_EXIT)
  t.eq(row.code,'PAIR-RECOVERY-REQUIRED');t.eq(row.phase,'APPLYING');t.eq(row.failure,'KERNEL-POLICY-UNVERIFIED')
  t.truthy(row.time~=nil and row.time~=canon.null)
end)

-- a12-65 P0 (SRV-SINGLE-TEST a3/a5): the give-up never keeps the LAN dead while a pair channel is proven working
local function interrupted_forward(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=arr('r1','r2'),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
  local j=t.journal(env)
  j.phase='APPLYING';j.confirmed=nil;j.failure_code='COMMAND-FAILED';j.rollback_failures=2;j.rtp_dispatched=true
  T.journal_write(env,j)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r1','r2'}  -- the rtp2 dispatch never moved the kernel: still on the dead primary
  return t.journal(env)
end

t.test('P0: the give-up moves the LAN onto the proven reserve when the primary is dead (HELD-ON-RESERVE, Auto off)',function()
  local env=t.env()
  local j=interrupted_forward(env)
  env.backend.health_of[j.source]=false
  t.eq(R.live_rescue(env,j),true)
  local after=t.journal(env)
  t.eq(after.phase,'HELD-ON-RESERVE');t.eq(after.reason,'SOURCE-NOT-VERIFIED');t.eq(after.reserve_healthy,true)
  t.eq(env.backend.uci,{'r2','r1'});t.eq(env.backend.kernel,{'r2','r1'});t.eq(P.current_role(after),'target')
  t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only','the kill switch stays VPN-only')
end)

t.test('P0: give_up itself rescues at once and ends (recovered)',function()
  local env=t.env()
  local j=interrupted_forward(env)
  env.backend.health_of[j.source]=false
  local saved=R.rollback
  R.rollback=function() require('auto_control').refuse('KERNEL-POLICY-UNVERIFIED') end
  local ok,result=pcall(R.give_up,env,j,'ROLLBACK-GIVEN-UP')
  R.rollback=saved
  t.truthy(ok,tostring(result));t.eq(result,'recovered');t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
  -- a12-68 (OVPN-FAST-FIX F4): the give-up ended by itself records the latch it ended - the resume brings Auto back (boot_resume)
  local latch=canon.decode(env.run.fs.read(env.persist..'/native-stop.json'))
  t.eq(latch.origin,'give-up')
  local done=canon.decode(env.run.fs.read(env.persist..'/'..R.RECOVERED_MARKER))
  t.eq(canon.number(done.latch),canon.number(latch.requested));t.eq(done.how,'rescue')
  t.eq(require('boot_resume').RECOVERED,R.RECOVERED_MARKER,'one file name for the writer and the resume')
end)

t.test('P0: an unverified kernel after a return is rebuilt onto the healthy primary (ROLLED-BACK)',function()
  local env=t.env()
  local j=interrupted_return(env)
  env.backend.uci={'r1','r2'};env.backend.kernel={'r2','r1'}  -- UCI moved, the kernel did not: unverified
  t.eq(R.live_rescue(env,j),true)
  local after=t.journal(env)
  t.eq(after.phase,'ROLLED-BACK');t.eq(after.reason,R.LIVE_RESCUE_CODE);t.eq(after.restored_order,{'r1','r2'});t.eq(env.backend.kernel,{'r1','r2'})
end)

t.test('P0: nothing is touched while the carrying channel is proven, or when no channel is healthy',function()
  local env=t.env()
  local j=interrupted_forward(env)
  t.eq(R.live_rescue(env,j),false,'the primary carries and passes');t.eq(t.journal(env).phase,'APPLYING');t.eq(env.backend.uci,{'r1','r2'})
  env.backend.health_of[j.source]=false;env.backend.health_of[j.target]=false
  t.eq(R.live_rescue(env,j),false,'no healthy channel');t.eq(t.journal(env).phase,'APPLYING');t.eq(env.backend.uci,{'r1','r2'})
  env.backend.health_of[j.target]=nil;env.backend.hash=string.rep('cd',32)
  t.eq(R.live_rescue(env,j),false,'a foreign policy is never reordered');t.eq(env.backend.uci,{'r1','r2'})
end)

t.run()
