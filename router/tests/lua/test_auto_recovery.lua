-- Supervisor recovery with the real rollback_recovery port (recovery.lua) wired as env.deps.rollback_recovery:
-- restart in WAIT-CLIENT/APPLYING, a recorded restore step that cannot be authorized, the activation finalizer
-- refusing outside its narrow case, and Stop during the switch.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local R=require('rollback')
local A=require('auto')
local recovery=require('recovery')
local pair=require('pair')

local function wired(opts)
  local env=t.env(opts)
  env.deps.rollback_recovery=recovery.helpers()
  env.deps.activation_finalize=function(e,state,value,allow) return recovery.finalize(e,state,value,allow) end
  env.net={}
  return env
end
local function pair_attempt(env)
  return T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2})})
end

t.test('restart in WAIT-CLIENT: helpers.settled() proves the restored role, journal ROLLED-BACK, guard VPN-only',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env);j.phase='WAIT-CLIENT';j.confirmed=nil;T.journal_write(env,j)
  local diagnostics=0
  local diagnostic=env.backend.diagnostic
  env.backend.diagnostic=function() diagnostics=diagnostics+1;return diagnostic() end
  t.eq(A.recover(env),'ready')
  j=t.journal(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(j.reason,'SUPERVISOR-RECOVERY');t.eq(j.restored_order,canon.array({'r1','r2'}))
  t.eq(env.backend.uci,{'r1','r2'});t.eq(env.backend.kernel,{'r1','r2'})
  t.truthy(diagnostics>=1,'settled() read the diagnostic')
  t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
end)

t.test('power cut: recovery recreates the stock boot prefix before the rollback, without an Auto intent (soak trial)',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env);j.phase='RESTORING';T.journal_write(env,j)
  local order={}
  env.deps.rtp_boot={recovery_prefix=function() order[#order+1]='prefix';return true end}
  t.eq(A.recover(env),'ready')
  t.eq(order,{'prefix'})
  t.eq(t.journal(env).phase,'ROLLED-BACK')
end)

t.test('a failing boot prefix is logged, never an error of its own: the rollback decides',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env);j.phase='WAIT-CLIENT';T.journal_write(env,j)
  env.deps.rtp_boot={recovery_prefix=function() error({code='RTP-BOOT-PRECONDITION-UNVERIFIED'},0) end}
  t.eq(A.recover(env),'ready')
  t.eq(t.journal(env).phase,'ROLLED-BACK')
end)

t.test('a recorded restore step whose graph is unchanged needs authorize(): without the stopped session it refuses and counts',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env)
  j.phase='RESTORING';j.confirmed=nil;j.kernel_confirmed=nil
  j.restore_before_order=canon.array({'r2','r1'});j.restore_target_order=canon.array({'r1','r2'});j.restore_before_verified=true
  j.restore_kernel_fingerprint=env.backend.kernel_fingerprint()
  j.restore_order_step=recovery.order_steps(j.restore_before_order,j.restore_target_order)[1]
  T.journal_write(env,j)
  local err=t.code('KERNEL-POLICY-UNVERIFIED',R.rollback_counted,env,t.journal(env),'SUPERVISOR-RECOVERY')
  j=t.journal(env)
  t.eq(j.phase,'RESTORING');t.eq(j.rollback_failures,1)
  t.eq(env.backend.uci,{'r2','r1'},'nothing was written')
end)

-- soak, alpha16: a power cut in RESTORING; right after boot the vendor rebuilt the firewall under the rollback
local function restoring_after_boot(env,uptime)
  pair_attempt(env)
  local j=t.journal(env);j.phase='RESTORING';j.confirmed=nil;T.journal_write(env,j)
  env.run.mono_now=uptime
end
local function failing_rollback(times,code)
  local real,calls=R.rollback,{n=0}
  R.rollback=function(...)
    calls.n=calls.n+1
    if calls.n<=times then require('auto_control').refuse(code) end
    return real(...)
  end
  return calls,function() R.rollback=real end
end

t.test('boot window: KERNEL-POLICY-UNVERIFIED right after boot is retried, not counted (ROLLBACK-BOOT-RETRY)',function()
  local env=wired()
  restoring_after_boot(env,90)
  local calls,restore=failing_rollback(2,'KERNEL-POLICY-UNVERIFIED')
  local ok,res=pcall(A.recover,env)
  restore()
  t.truthy(ok,tostring(type(res)=='table' and res.code or res))
  t.eq(calls.n,3)
  t.eq(env.slept,{A.BOOT_RETRY_WAIT,A.BOOT_RETRY_WAIT})
  local j=t.journal(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(j.rollback_failures,nil)
end)

t.test('01.11.2026: the boot recovery trace logs each step while the boot is young, nothing later',function()
  local durable=require('durable')
  local lines={};local log=durable.log;durable.log=function(l) lines[#lines+1]=l end
  local env=wired()
  restoring_after_boot(env,90)
  local calls,restore=failing_rollback(1,'KERNEL-POLICY-UNVERIFIED')
  local ok=pcall(A.recover,env)
  restore()
  local text=table.concat(lines,' | ')
  t.truthy(ok)
  for _,step in ipairs({'recovery RESTORING','tunnel devices','rollback done','pair recovery','recovery finished'}) do
    t.truthy(string.find(text,'BOOT-RECOVERY-STEP: '..step..' at ',1,true),step)
  end
  t.truthy(string.find(text,'ROLLBACK-BOOT-RETRY: KERNEL-POLICY-UNVERIFIED',1,true))
  lines={}
  t.eq(durable.boot_step(durable.BOOT_TRACE_UPTIME,'late'),false);t.eq(durable.boot_step(0/0,'nan'),false)
  t.eq(durable.boot_step(12.34,'early'),true);t.eq(lines,{'BOOT-RECOVERY-STEP: early at 12.3'})
  durable.log=log
end)

-- a12-44 (MT3000 plug -43 cycle 8960): a failed boot rollback no longer raises out of recover() (procd respawn); it runs again in the
-- process after RESPAWN_RETRY_WAIT until the budget is spent, then give_up (stubbed here: 'stopped' = a service stop)
local function held(env)
  local gave={};local give_up=R.give_up
  R.give_up=function(e,value,code) gave[#gave+1]=code;return 'stopped' end
  return gave,function() R.give_up=give_up end
end

t.test('boot window ends: the same failure is counted as before, retried in the process, then given up (no process end)',function()
  local env=wired()
  restoring_after_boot(env,A.BOOT_SETTLE_UPTIME-A.BOOT_RETRY_WAIT-5)
  local calls,restore=failing_rollback(5,'KERNEL-POLICY-UNVERIFIED')
  local gave,unheld=held(env)
  local ok,result=pcall(A.recover,env)
  restore();unheld()
  t.eq(ok,true);t.eq(result,'stopped');t.eq(gave,{'ROLLBACK-GIVEN-UP'})
  t.eq(calls.n,3)
  t.eq(t.journal(env).rollback_failures,2)
end)

t.test('boot window: any other code is counted at once, then retried in the process',function()
  local env=wired()
  restoring_after_boot(env,90)
  local calls,restore=failing_rollback(1,'POLICY-IDENTITY-CHANGED')
  local gave,unheld=held(env)
  local ok,result=pcall(A.recover,env)
  restore();unheld()
  t.eq(ok,true);t.eq(result,'ready');t.eq(#gave,0);t.eq(calls.n,2)
  t.eq(t.journal(env).phase,'ROLLED-BACK')
end)

t.test('boot window: Stop ends the retries and counts the failure; the process ends cleanly',function()
  local env=wired()
  restoring_after_boot(env,90)
  env.stopped=true
  local calls,restore=failing_rollback(5,'ROLLBACK-UNVERIFIED')
  local gave,unheld=held(env)
  local ok,result=pcall(A.recover,env)
  restore();unheld()
  t.eq(ok,true);t.eq(result,'stopped');t.eq(calls.n,1);t.eq(#gave,0)
  t.eq(t.journal(env).rollback_failures,1)
end)

t.test('a12-44: an exec failure without a refusal code is a transient inside the boot window (retried, not counted)',function()
  local env=wired()
  restoring_after_boot(env,90)
  local rollback=R.rollback
  local n=0
  R.rollback=function(...) n=n+1;if n<=2 then error('exec timeout',0) end;return rollback(...) end
  local ok,result=pcall(A.recover,env)
  R.rollback=rollback
  t.eq(ok,true);t.eq(result,'ready');t.eq(t.journal(env).phase,'ROLLED-BACK');t.eq(t.journal(env).rollback_failures,nil)
end)

t.test('a12-44: the owner Stop ends ROLLBACK-GIVEN-UP: the order before the switch, journal ROLLED-BACK OWNER-RECOVERY, Auto off',function()
  local env=wired()
  restoring_after_boot(env,900)
  local j=t.journal(env);j.rollback_failures=2;T.journal_write(env,j)
  local ctl=require('auto_control')
  ctl.write_json(env.run,env.runtime..'/owner-recovery.json',canon.object({source='stop',time=canon.float(env.run.wall()+1)}))
  t.eq(R.give_up(env,t.journal(env),'ROLLBACK-GIVEN-UP'),'recovered')
  j=t.journal(env)
  t.eq(j.phase,'ROLLED-BACK');t.eq(j.reason,'OWNER-RECOVERY');t.eq(j.kernel_policy_verified,false);t.eq(j.rollback_failures,0)
  t.eq(env.backend.uci,{'r1','r2'})
  t.eq(env.backend.guard_calls[#env.backend.guard_calls],'vpn-only')
end)

t.test('a12-44: the give-up retries are bounded and a later success ends it',function()
  local env=wired()
  restoring_after_boot(env,900)
  local j=t.journal(env);j.rollback_failures=2;T.journal_write(env,j)
  local calls,restore=failing_rollback(2,'KERNEL-POLICY-UNVERIFIED')
  local result=R.give_up(env,t.journal(env),'ROLLBACK-GIVEN-UP')
  restore()
  t.eq(result,'recovered');t.eq(calls.n,3);t.eq(t.journal(env).phase,'ROLLED-BACK')
end)

-- a12-45 (Nano round 12 finding 4). Python: test_a1244_stuck_recovery test_a1245_the_retry_budget_survives_a_supervisor_restart
t.test('a12-45: the give-up retry budget survives a restart (counted in the journal before each try)',function()
  local env=wired()
  restoring_after_boot(env,900)
  local j=t.journal(env);j.rollback_failures=2;j.give_up_retries=#R.GIVE_UP_RETRY_WAITS-1;T.journal_write(env,j)
  local calls,restore=failing_rollback(99,'KERNEL-POLICY-UNVERIFIED')
  local sleeps=0;local sleep=env.sleep
  env.sleep=function(s) sleeps=sleeps+1;if sleeps>2000 then env.stopped=true end;return sleep(s) end  -- bounded: ends by a service stop
  local result=R.give_up(env,t.journal(env),'ROLLBACK-GIVEN-UP')
  restore();env.sleep=sleep
  -- a12-65 B2: the one counted retry left, then the slow phase (every GIVE_UP_SLOW_EVERY s, never counted) instead of silence for ever
  t.eq(calls.n>=2,true,'the counted retry and at least one slow try');t.eq(t.journal(env).give_up_retries,#R.GIVE_UP_RETRY_WAITS)
  t.eq(result~='recovered',true)
end)

-- a12-65 B2 (B-DIAG B2): the slow phase after the spent retries is paced by GIVE_UP_SLOW_EVERY and a later success ends it.
-- Python: test_a1265_b.GiveUpSlow
t.test('a12-65: the give-up does not go quiet after its retries; a slow try that succeeds ends it',function()
  local env=wired()
  restoring_after_boot(env,900)
  local j=t.journal(env);j.rollback_failures=2;j.give_up_retries=#R.GIVE_UP_RETRY_WAITS;T.journal_write(env,j)
  local calls,restore=failing_rollback(2,'POLICY-IDENTITY-CHANGED')
  local sleeps=0;local sleep=env.sleep
  env.sleep=function(s) sleeps=sleeps+1;if sleeps>5000 then env.stopped=true end;return sleep(s) end
  local result=R.give_up(env,t.journal(env),'ROLLBACK-GIVEN-UP')
  restore();env.sleep=sleep
  t.eq(result,'recovered');t.eq(calls.n,3);t.eq(t.journal(env).phase,'ROLLED-BACK')
  t.eq(t.journal(env).give_up_retries,#R.GIVE_UP_RETRY_WAITS,'the slow phase adds no count')
  t.eq(sleeps>=2*R.GIVE_UP_SLOW_EVERY,true,'paced: two slow periods before the third try')
end)

t.test('stop_flagged: /etc/init.d stop touches RUNTIME/service-stop.flag; only a flag newer than the process counts',function()
  local dir=os.tmpname();os.remove(dir);os.execute('mkdir -p "'..dir..'"')
  local now=os.time()
  t.eq(A.stop_flagged(dir,now-10),false)
  local f=assert(io.open(dir..'/'..A.STOP_FLAG,'w'));f:close()
  t.eq(A.stop_flagged(dir,now-10),true,'the old process sees a stop after its start')
  if pcall(require,'nixio.fs') then t.eq(A.stop_flagged(dir,now+10),false,'a process started after the stop ignores it') end
  os.remove(dir..'/'..A.STOP_FLAG);os.remove(dir)
end)

t.test('order_allowed with a recorded step allows exactly its before/after orders',function()
  local j=canon.object({phase='RESTORING',before=canon.array({'a','b','c'}),after=canon.array({'b','a','c'}),restore_before_order=canon.array({'b','a','c'}),
    restore_target_order=canon.array({'a','b','c'}),restore_before_verified=true,restore_kernel_fingerprint=string.rep('f',64)})
  j.restore_order_step=recovery.order_steps(j.restore_before_order,j.restore_target_order)[1]
  t.eq(recovery.order_allowed(j,canon.array({'b','a','c'})),true)
  t.eq(recovery.order_allowed(j,canon.array({'a','b','c'})),true)
  t.eq(recovery.order_allowed(j,canon.array({'c','a','b'})),false)
  j.restore_order_step.index=7
  t.truthy(not pcall(recovery.order_allowed,j,canon.array({'a','b','c'})),'a forged step is an integrity failure')
end)

t.test('vendor rebuild applies only to our own interrupted rtp2.sh dispatch',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env);j.phase='APPLYING';j.confirmed=nil
  t.eq(recovery.vendor_rebuild_applies(env,j),false)
  j.failure_detail=canon.object({worker_stage='rtp-returned'})
  t.eq(recovery.vendor_rebuild_applies(env,j),false)
  j.phase='RESTORING';j.restore_proof_source='vendor-rebuild'
  t.eq(recovery.vendor_rebuild_applies(env,j),true)
end)

t.test('activation finalizer refuses a journal outside its narrow case (no write)',function()
  local env=wired()
  env.backend.sys={lstat=function() return nil end,read=function() return nil end}
  pair_attempt(env)
  local j=t.journal(env);j.phase='APPLYING';j.activation_reapply=true;j.before=j.after
  t.code('PAIR-RECOVERY-REQUIRED',recovery.finalize,env,canon.object({phase='STOPPED',owned=canon.array({})}),j,true)
  t.eq(t.journal(env).phase,'COMMITTED','unchanged')
end)

t.test('Stop during the switch with the helpers wired: CLIENT-STOP, then the restart restores the primary',function()
  local env=wired()
  env.backend.probe_ok=false
  env.backend.on_probe=function()
    env.run.fs.write_atomic(env.runtime..'/auto-control-revision.json',canon.encode(canon.object({revision=string.rep('99',16)})))
  end
  pcall(pair_attempt,env)
  local j=t.journal(env)
  t.truthy(j.phase=='ROLLED-BACK' or j.phase=='RESTORING' or j.phase=='WAIT-CLIENT','left '..tostring(j.phase))
  if j.phase~='ROLLED-BACK' then t.eq(A.recover(env),'ready');j=t.journal(env) end
  t.eq(j.phase,'ROLLED-BACK');t.eq(env.backend.uci,{'r1','r2'})
end)

-- a memory fs with fs.key: every write gets a new "inode", like a rename into place on the router
local function keyed_fs()
  local fs=t.memory_fs()
  local version,next_version,reads={},0,{}
  local write,rename,read=fs.write_atomic,fs.rename,fs.read
  fs.write_atomic=function(path,text) next_version=next_version+1;version[path]=next_version;return write(path,text) end
  fs.rename=function(a,b) version[b]=version[a];version[a]=nil;return rename(a,b) end
  fs.read=function(path) reads[path]=(reads[path] or 0)+1;return read(path) end
  fs.key=function(path) if fs.files[path]==nil then return 'absent' end;return tostring(version[path])..':'..#fs.files[path] end
  fs.reads=reads
  return fs
end

t.test('history: an unchanged publish reuses the resident copy; any rewrite of the files is seen',function()
  require('history').forget_resident()
  local fs=keyed_fs()
  local env=wired({fs=fs})
  local path=env.persist..'/native-history.json'
  T.publish(env,{state='OBSERVING',reason='PAIR-WATCHING',source='wireguard:peer_1',target='openvpn:1_1'})
  T.publish(env,{state='OBSERVING',reason='PAIR-WATCHING',source='wireguard:peer_1',target='openvpn:1_1'})
  local reads=fs.reads[path] or 0
  for _=1,5 do T.publish(env,{state='OBSERVING',reason='PAIR-WATCHING',source='wireguard:peer_1',target='openvpn:1_1'}) end
  t.eq(fs.reads[path] or 0,reads,'no history read while the files are unchanged')
  t.eq(#t.history(env).events,1,'one event, not seven')
  -- someone else rewrites the history (a statistics reset): the next publish reloads it
  local data=t.history(env);data.events=canon.array({})
  require('history').new(env,env.persist,10000):atomic(path,require('history').new(env,env.persist,10000):envelope(data))
  T.publish(env,{state='OBSERVING',reason='PAIR-WATCHING',source='wireguard:peer_1',target='openvpn:1_1'})
  t.truthy((fs.reads[path] or 0)>reads,'reloaded after the external write')
  t.eq(#t.history(env).events,0,'the reset history was used (same last state: no new event)')
  T.publish(env,{state='BLOCKED',blockers=canon.array({'OBSERVATION-STALE'})})
  t.eq(#t.history(env).events,1)
  require('history').forget_resident()
end)

t.test('status.json is decoded once per monitor write',function()
  local fs=keyed_fs()
  local env=wired({fs=fs})
  local ctl=require('auto_control')
  local path=env.runtime..'/status.json'
  fs.write_atomic(path,canon.encode(canon.object({time=1,profiles=canon.array({})})))
  local a=ctl.read_json(env.run,path,canon.object({}))
  local b=ctl.read_json(env.run,path,canon.object({}))
  t.truthy(a==b,'same decoded object');t.eq(fs.reads[path],1)
  fs.write_atomic(path,canon.encode(canon.object({time=2,profiles=canon.array({})})))
  t.eq(ctl.read_json(env.run,path,canon.object({})).time,2)
  t.eq(ctl.read_json(env.run,env.runtime..'/missing/status.json','x'),'x')
end)

t.test('interruption code: a cut in RESTORING is one RESTART-INTERRUPTED-SWITCH event, then running on flash',function()
  local env=wired()
  pair_attempt(env)
  local j=t.journal(env);j.phase='RESTORING';T.journal_write(env,j)
  local files={['/etc/hv/service-run.json']='{"state":"running","time":1}'};local logs={}
  local before=#t.history(env).events
  env.interruption_io={read=function(p) return files[p] end,mtime=function() return nil end,uptime=function() return 40 end,
    write_ram=function(p,x) files[p]=x end,write_persist=function(p,x) files[p]=x end,log=function(l) logs[#logs+1]=l end}
  t.eq(A.recover(env),'ready')
  local events=t.history(env).events
  local found=0
  for i=before+1,#events do if events[i].state=='RESTART-INTERRUPTED-SWITCH' then found=found+1 end end
  t.eq(found,1)
  t.truthy(string.find(logs[1],'^RESTART%-INTERRUPTED%-SWITCH: '),logs[1])
  t.eq(canon.decode(files['/etc/hv/service-run.json']).state,'running')
  t.truthy(files['/run/hv/supervisor-run.json']~=nil)
end)

-- a12-46 (Nano review of -45, X7 confirmed): give_up publishes the alarm before its own latch, marks that latch origin give-up (never a
-- latch that already stopped the owner's marker), so boot_resume.resume_wanted presses the owner's Start. Python: test_a1246_give_up_resume
t.test('a12-46: give_up publishes the alarm first and marks its own latch; an owner Stop latch stays unmarked',function()
  local br=require('boot_resume');local ctl=require('auto_control')
  for _,owner_stop in ipairs({false,true}) do
    local env=wired()
    restoring_after_boot(env,900)
    local j=t.journal(env);j.rollback_failures=2;j.give_up_retries=#R.GIVE_UP_RETRY_WAITS;T.journal_write(env,j)
    local fs=env.run.fs
    fs.write_atomic(env.persist..'/'..br.MARKER,br.marker(env.run.wall()-500))
    if owner_stop then
      fs.write_atomic(env.persist..'/native-stop.json',canon.encode(canon.object({requested=canon.float(env.run.wall()-100),trial=canon.null,request_source='manual'})))
    end
    local latch=ctl.stop_latch;local seen
    ctl.stop_latch=function(e,...) local row=canon.decode(fs.read(e.runtime..'/native-status.json') or 'null');seen=canon.is_object(row) and row.alarm;return latch(e,...) end
    env.stopped=true
    local result=R.give_up(env,t.journal(env),'ROLLBACK-GIVEN-UP')
    ctl.stop_latch=latch
    t.eq(result,'stopped');t.eq(seen,'ROLLBACK-GIVEN-UP','the alarm was published before the latch')
    local row=canon.decode(fs.read(env.persist..'/native-stop.json'))
    local rd=function(p) return fs.read(p) end
    t.eq(br.wanted(rd,env.persist),false)
    if owner_stop then
      t.eq(row.origin,nil,'the owner Stop keeps winning');t.eq(br.resume_wanted(rd,env.persist,env.runtime)==true,false)
    else
      t.eq(row.origin,'give-up');t.eq(br.resume_wanted(rd,env.persist,env.runtime),true)
    end
  end
end)

-- a12-46 (Nano review of -45, X10 confirmed): a failed unguard with an unreadable journal keeps ROLLBACK-GIVEN-UP; the owner's next
-- request releases the guard. Python: test_a1246_give_up_resume UnreadableJournalRelease
t.test('a12-46: unreadable journal: a failed release keeps the alarm and the next owner request retries',function()
  local env=wired()
  restoring_after_boot(env,900)
  local ctl=require('auto_control')
  local read=T.journal_read
  T.journal_read=function() error({code='JOURNAL-INTEGRITY-FAILED'},0) end
  local unguards=0
  env.backend.unguard=function() unguards=unguards+1;if unguards==1 then error('nft busy',0) end end
  local sleeps=0;local sleep=env.sleep
  env.sleep=function(s)
    sleeps=sleeps+1
    if sleeps==2 or sleeps==40 then ctl.write_json(env.run,env.runtime..'/owner-recovery.json',canon.object({source='stop',time=canon.float(env.run.wall()+1)})) end
    if sleeps==20 then
      local row=canon.decode(env.run.fs.read(env.runtime..'/native-status.json'))
      t.eq(row.state,'BLOCKED','a failed release keeps ROLLBACK-GIVEN-UP published')
    end
    if sleeps>80 then env.stopped=true end
    return sleep(s)
  end
  local ok,result=pcall(R.give_up,env,{phase='RESTORING'},'ROLLBACK-GIVEN-UP')
  T.journal_read=read;env.sleep=sleep
  t.eq(ok,true,tostring(result));t.eq(result,'stopped');t.eq(unguards,2)
  local row=canon.decode(env.run.fs.read(env.runtime..'/native-status.json'))
  t.eq(row.state,'STOPPED');t.eq(row.guard,'released')
end)

t.run()
