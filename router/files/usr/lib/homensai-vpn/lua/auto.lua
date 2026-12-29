-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- auto.lua: the hv-auto supervisor (native_switch.serve) in Lua on uloop (2.0.0-lua-alpha2).
--
--   lua auto.lua daemon          procd entry (homensai_vpn.main.lua_auto='1'): sys.lua + backend.lua (the
--                                native_switch.Linux port), holds native.lock, uloop (blocking driver without it)
--   lua auto.lua check           read-only: backend results + timings + memory as one JSON line
--
-- Start: rotate the control revision, read the journal (unreadable -> one timed LAN block, then give_up),
-- fence pair intent, then recover: RELEASE-PENDING -> abandon; ARMED/APPLYING/WAIT-CLIENT/RESTORING ->
-- rollback_counted (ROLLBACK_FAILURE_LIMIT -> give_up; APPLYING/WAIT-CLIENT of an automatic switch to the reserve
-- first try forward_resume.lua); COMMITTED -> guard (manual + confirmed ->
-- HELD-ON-RESERVE); then manual.recover_pending and pair.recover. The loop body is iteration(): one Python
-- loop pass that returns the pause until the next one (the Python sleep); the uloop timer reschedules it and a
-- QUEUED owner click (ubus notify or the pair-manual-control.json poll) ends the pause at once (nap()).
-- Stop: SIGTERM ends uloop.run() after the running pass; then finish_committed('SERVICE-STOPPED') + pair.recover.
local here=(arg and arg[0] and string.match(arg[0],'^(.*)/[^/]*$'))
if here then package.path=here..'/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
-- Load guard (integrity matrix 01.11.2026): a damaged module on the daemon's load path raised before the crash
-- counter existed, so LUA-AUTO-FALLBACK never happened and procd restarted the same broken command every 5 s.
-- The daemon now runs this file once more in protected mode; an error before M.daemon() started is a load
-- failure and hands over to the Python supervisor at once (LUA-AUTO-LOAD-FAILED). Errors after the start keep
-- the usual counted fallback.
if arg and arg[1]=='daemon' and arg[0] and string.match(arg[0],'auto%.lua$') and not rawget(_G,'HV_AUTO_GUARDED') then
  rawset(_G,'HV_AUTO_GUARDED',true)
  local ok,err=pcall(dofile,arg[0])
  if ok then os.exit(0) end
  if rawget(_G,'HV_AUTO_STARTED') then error(err,0) end
  local line='LUA-AUTO-LOAD-FAILED: '..string.gsub(string.sub(tostring(err),1,300),"[^%w%p ]",'?')..'; running the Python supervisor'
  os.execute("logger -t homensai-vpn '"..(string.gsub(line,"'",'')).."'")
  io.stderr:write(line..'\n')
  local nok,nixio=pcall(require,'nixio')
  if nok and type(nixio)=='table' and nixio.exec then nixio.exec('/usr/bin/python3','/usr/lib/homensai-vpn/native_switch.py','daemon') end
  io.stderr:write('LUA-AUTO-FALLBACK-FAILED\n')
  os.exit(1)
end
local canon=require('canon')
local ctl=require('auto_control')
local T=require('transaction')
local R=require('rollback')
local pair=require('pair')
local manual=require('manual')
local retry=require('retry_policy')

local M={}
-- shell-quote one argument (CWE-78 defence in depth): a name with ' or a newline/NUL is refused, never passed on
local function shq(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('auto: unsafe command argument',0) end
  return "'"..arg.."'"
end
local NULL=canon.null
local isnone,num=ctl.isnone,ctl.num
local is_refused=ctl.is_refused
local order_is,getd,merge=T.order_is,T.getd,T.merge

local function fwall(env) return canon.float(env.run.wall()) end
local function restored_order_is(env,active)
  return active.phase=='ROLLED-BACK' and order_is(env,getd(active,'restored_order',active.before),active.hash)
end

-- Power cut (POWER-CUT-INTEGRITY-2026-10-31.ru.md): after a boot the nft guard is gone (volatile) and the VPN
-- clients come up some seconds after this service. The recovery that ends in the VPN-only guard (COMMITTED, and
-- every rollback) first waits for a tunnel device, bounded: guard() refuses an empty device list
-- (UNSAFE-GUARD-DEVICE), which used to end the daemon at every boot until the tunnels were up and counted
-- towards the Python fallback. While it waits no guard exists: the LAN is never blocked by the wait.
M.BOOT_DEVICE_WAIT=60
function M.tunnel_devices(env,seconds)
  local ok,devices=pcall(env.backend.devices)
  if ok and type(devices)=='table' and #devices>0 then return devices end
  -- a prepared router does not start the VPN clients itself (the vendor autostart is off; the pair starts them):
  -- the pair session found on flash starts its own clients first (bounded, logged, no guard while it waits)
  local revived=pair.boot_devices(env)
  if revived then return revived end
  local deadline=env.run.clock()+(seconds or M.BOOT_DEVICE_WAIT)
  while true do
    local ok,devices=pcall(env.backend.devices)
    if ok and type(devices)=='table' and #devices>0 then return devices end
    if env.stop() or env.run.clock()>=deadline then return nil end
    env.sleep(2)
  end
end

-- A power cut during a switch (soak, alpha16: sysrq in RESTORING): right after boot the vendor still rebuilds the
-- firewall and the tunnels (the pair's own revive triggers firewall reloads), so the kernel graph changes under the
-- recovery rollback (KERNEL-POLICY-UNVERIFIED / ROLLBACK-UNVERIFIED). Two such failures ended in ROLLBACK-GIVEN-UP
-- and a RESTORING journal only the operator could close. Within the first BOOT_SETTLE_UPTIME seconds of uptime
-- these failures are not counted: wait BOOT_RETRY_WAIT and retry (ROLLBACK-BOOT-RETRY in the log). Later, or any
-- other code, counts as before.
-- 01.11.2026 (BOOT-RECOVERY-2026-11-01.ru.md): the wait was 20 s; every retry begins with the rollback's own
-- vendor_settled() (quiet GL workers, two equal kernel fingerprints, bounded), so the fixed pause only added time
-- (midcut soak: one retry per cut). The checks, the no-count window and the codes are unchanged.
M.BOOT_SETTLE_UPTIME=600
M.BOOT_RETRY_WAIT=5
M.BOOT_RETRY_CODES={['KERNEL-POLICY-UNVERIFIED']=true,['ROLLBACK-UNVERIFIED']=true}
-- 01.11.2026: one log line per recovery step while the boot is young (BOOT-RECOVERY-STEP: <step> at <uptime>), so a
-- power-cut soak can tell our steps from the firmware's (the status poll alone cannot). Python: native_switch.boot_step.
function M.boot_step(env,step)
  local ok,now=pcall(env.run.clock)
  if ok then pcall(function() require('durable').boot_step(now,step) end) end
end
-- R4-03: WRITER-UNRESOLVED (a dispatched policy writer whose exit is not established yet) is pending, not a failure:
-- it is never counted, the writer's completion is rechecked every WRITER_RECHECK_WAIT seconds (backend.writer_unresolved
-- sees its status appear, or the next boot clears it) and the normal recovery resumes once it is established. Only
-- Stop ends the wait, still without a count.
M.WRITER_RECHECK_WAIT=5
-- a12-44 (MT3000 plug -43 cycle 8960): a failure without a refusal code (an exec that failed or timed out) is a transient inside the boot
-- window (ROLLBACK-BOOT-RETRY: ROLLBACK-TRANSIENT), not counted at once. Python: native_switch.boot_code / BOOT_TRANSIENT_CODE
M.BOOT_TRANSIENT_CODE='ROLLBACK-TRANSIENT'
M.BOOT_RETRY_CODES[M.BOOT_TRANSIENT_CODE]=true
function M.boot_code(err)
  if is_refused(err) and type(err.code)=='string' then return err.code end
  if type(err)=='string' then return M.BOOT_TRANSIENT_CODE end
  return nil  -- not an error of this code (a kill, a test sentinel): it ends the recovery as before
end
-- a12-44: a failed boot rollback never ends the process; it runs again here after RESPAWN_RETRY_WAIT s until the budget is spent,
-- then give_up (slow retries, the owner's Start/Stop ends it). Python: native_switch.RESPAWN_RETRY_WAIT
M.RESPAWN_RETRY_WAIT=15
-- give_up of the boot recovery; ended by a service stop it leaves the shutdown record for the package guard. Python: held_give_up
function M.held_give_up(env,value)
  local result=R.give_up(env,value,'ROLLBACK-GIVEN-UP')
  if result=='stopped' then
    pcall(ctl.write_json,env.run,env.runtime..'/supervisor-shutdown.json',canon.object({ok=true,code='ROLLBACK-GIVEN-UP',time=fwall(env)}))
  end
  return result
end
function M.boot_rollback(env,value)
  local logged=false
  while true do
    local ok,err=pcall(R.rollback,env,value,'SUPERVISOR-RECOVERY')
    if ok then return end
    local code=is_refused(err) and err.code or nil
    if R.pending(err) then
      if env.stop() then error(err,0) end
      if not logged then logged=true;pcall(function() require('durable').log('WRITER-UNRESOLVED: recovery waits for the policy writer to end; not a rollback failure') end) end
      env.sleep(M.WRITER_RECHECK_WAIT)
    else
      code=M.boot_code(err)
      if not (code and M.BOOT_RETRY_CODES[code]) or env.stop() or env.run.clock()+M.BOOT_RETRY_WAIT>=M.BOOT_SETTLE_UPTIME then
        R.count_failure(env,value)
        error(err,0)
      end
      pcall(function() require('durable').log('ROLLBACK-BOOT-RETRY: '..code) end)
      env.sleep(M.BOOT_RETRY_WAIT)
    end
  end
end

-- Interruption codes (owner request 01.11.2026, interruption.lua): why this supervisor is starting - one code per start
-- in the system log and the history, decided before the recovery below changes the journal or the intent.
function M.interruption_context(env)
  local I=require('interruption')
  local ctx=I.context(env.runtime,env.persist,{now=env.run.wall,stopping=env.stop,record=function(code)
    require('history').new(env,env.persist,10000):record(canon.object({state=code,reason=code}))
  end})
  if env.interruption_io then for k,v in pairs(env.interruption_io) do ctx[k]=v end end  -- tests
  return I,ctx
end
-- only the daemons (env.interruption) and tests (env.interruption_io) take part
function M.start_cause(env,phase,role)
  if not (env.interruption or env.interruption_io) then return nil end
  local ok,handle=pcall(function() local I,ctx=M.interruption_context(env);return I.start(ctx,phase,role) end)
  if ok then env.start_cause=handle end
  return ok and handle or nil
end
-- a12-65 B2/B3 (private/fix-a1265/B-FIX.ru.md, item 3 «who kills the Auto process»): the observed RESTART-PROCESS during a return
-- (VPN-INST-146, 20.11 03:13 and 21.11 01:15/13:41/14:11) was no kill: the switch failed, its rollback refused in place (counted 1 of 2),
-- the journal stayed APPLYING and the pass ended this process on purpose ('exit': procd restarts it, recover() finishes the journal); the
-- monitor dumped its 'stop' trace one second before. The supervisor now says so before it ends: one line SUPERVISOR-EXIT-RECOVERY and
-- the RAM file interruption.SELF_EXIT, so the next start reads RESTART-SELF-RECOVERY with the code. Never raises. Python: native_switch.exit_note
M.EXIT_CODE='SUPERVISOR-EXIT-RECOVERY'
function M.exit_note(env,code,journal)
  pcall(function()
    local j=canon.is_object(journal) and journal or canon.object({})
    local phase=type(j.phase)=='string' and j.phase or 'none'
    local failure=type(j.failure_code)=='string' and j.failure_code or 'none'
    local up=nil;pcall(function() up=env.run.clock() end)
    ctl.write_json(env.run,env.runtime..'/'..require('interruption').SELF_EXIT,canon.object({code=tostring(code or 'UNKNOWN'),phase=phase,
      tx=type(j.tx)=='string' and j.tx or NULL,failure=failure,time=canon.float(env.run.wall()),uptime=type(up)=='number' and canon.float(up) or NULL}))
    require('durable').log(string.format('%s: %s (journal %s, switch failure %s, rollback failures %s); the supervisor ends itself, procd restarts it and the recovery finishes the journal',
      M.EXIT_CODE,tostring(code or 'UNKNOWN'),phase,failure,tostring(getd(j,'rollback_failures',0))))
  end)
end
function M.mark_running(env)
  if env.start_cause==nil then return end
  pcall(function() local I,ctx=M.interruption_context(env);I.mark_running(ctx,env.start_cause) end)
end
-- a12-9: the supervisor's idle loop calls this once per pass (self rate-limited to FAST_CARRY_EVERY s, never raises). Python: pair_auto.fast_carry_tick
function M.fast_carry_idle(env)
  return pair.fast_carry_tick(env)
end

-- serve() up to the loop: returns 'stopped' when the daemon must end (give_up / CONTROL-REVISION-STALE),
-- 'ready' otherwise.
function M.recover(env)
  local rok=pcall(ctl.current_revision,env,true)
  local revision_error=not rok
  local jok,value=pcall(T.journal_read,env)
  -- a12-65 B1: the journal's current role goes with the phase (an open journal of a confirmed return is no reserve hold)
  local role_ok,role=false,nil
  if jok and canon.is_object(value) then role_ok,role=pcall(pair.policy.current_role,value) end
  M.start_cause(env,jok and canon.is_object(value) and value.phase or nil,role_ok and role or nil)
  local paths=T.paths(env)
  if not jok then
    if not is_refused(value) then error(value,0) end
    local aok,alarm=pcall(ctl.read_json,env.run,paths.alarm,nil)
    local first=aok and alarm==nil
    if first then
      -- the damaged bytes are kept once for the maintainer (<persist>/quarantine), the journal itself stays in place:
      -- give_up() holds the VPN-only guard until the operator closes it (it is the only record of the orders)
      pcall(function() require('durable').quarantine(paths.journal,env.run.fs.read(paths.journal),'JOURNAL-INTEGRITY-FAILED',env.run.fs) end)
      pcall(env.backend.guard)
      pcall(ctl.write_json,env.run,paths.alarm,canon.object({first_block=fwall(env),code='JOURNAL-INTEGRITY-FAILED'}))
    end
    R.give_up(env,canon.object({}),'JOURNAL-INTEGRITY-FAILED')
    return 'stopped'
  end
  pcall(env.run.fs.remove or os.remove,paths.alarm)
  T.bind_policy_context(env,value)
  T.PROOF_SCOPE=getd(value,'proof_scope','external-lan')
  if not T.SCOPES[T.PROOF_SCOPE] then ctl.refuse('JOURNAL-INTEGRITY-FAILED') end
  pair.fence_recovery(env)
  -- server pick (stage 3): a server change cut short by a power cut or a crash (between its uci commits and the session
  -- write) is this supervisor's own write; re-bind the session and the journal to it before the COMMITTED journal is
  -- compared with the live order below (else abandon(EXTERNAL-POLICY-CHANGE)). The journal is read again whatever it
  -- returns: a re-bound journal whose session write failed must not be compared as the stale one.
  pcall(pair.server_resume_boot,env)
  -- lanes step 3b: a lane apply cut short (lane journal open on flash) is rolled back and the pair session follows the
  -- live router again, before the journal is compared with the live order below; nothing to do without one
  pcall(pair.lane_resume_boot,env)
  -- a12-65 B1: an open journal of a confirmed return (COMMITTED by alpha12-64 and older) on its live primary order is closed first, so
  -- the fast boot, the own carry and the cleanup below see a settled journal (pair.settle_return_boot; never raises)
  pair.settle_return_boot(env)
  local jok2,again=pcall(T.journal_read,env);if jok2 then value=again end
  -- a12-42 (serve-abandon-crashloop): an unconfirmed guard release does not end recovery; the loop retries. Python: native_switch recover
  if value.phase=='RELEASE-PENDING' then pcall(R.abandon,env,value,getd(value,'reason','EXTERNAL-POLICY-CHANGE')) end
  local phase=value.phase
  -- every recovery below may write the kernel through rtp2.sh: recreate the stock boot prefix a power cut removed
  if phase~=nil and phase~='ROLLED-BACK' and env.deps and env.deps.rtp_boot and env.deps.rtp_boot.recovery_prefix then
    local pok,perr=pcall(env.deps.rtp_boot.recovery_prefix)
    if not pok then pcall(function() require('durable').log('BOOT-PREFIX-UNVERIFIED: '..tostring(type(perr)=='table' and perr.code or perr)) end) end
  end
  -- a12-10 early carry (owner 11.11.2026): BOTH journal paths (settled and held) - ONE pair.early_carry under carry.lock (the a12-8
  -- rebuild is now its carry_build); never raises, never starts Auto. Python: native_switch.serve
  -- a12-11: leftovers of an own carry (an earlier start of this boot without a live own marker) are removed first; never raises
  pcall(pair.own_cleanup_start,env)
  -- boot-B (owner 11.11.2026 18:41): a type B boot (no tunnel; Auto on before the cut) brings up the first tunnel of the saved pair now
  -- instead of at the resume's Start (~140 s); never raises, never starts Auto, no UCI. Python: native_switch.serve
  pcall(pair.own_boot_start,env)
  pcall(pair.early_carry_once,env)
  if phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING' then
    -- No apply child exists in the Lua line (the steps ran in this process); a recorded pid is a Python child.
    if phase=='APPLYING' and not isnone(value.pid) and env.backend.kill_apply_child then env.backend.kill_apply_child(value.pid,value.tx) end
    local failures=num(getd(value,'rollback_failures',0)) or 0
    if failures>0 and value.rollback_package~=R.recovery_package(env) then
      value.rollback_failures=0;value.rollback_package=R.recovery_package(env);T.journal_write(env,value)
      failures=0
    end
    local spent=failures>=T.ROLLBACK_FAILURE_LIMIT
    if spent and M.held_give_up(env,value)~='recovered' then return 'stopped' end
    if not spent then
      M.boot_step(env,'recovery '..tostring(phase))
      M.tunnel_devices(env)  -- the rollback ends with guard(devices()): wait for a tunnel (bounded), never count its absence
      M.boot_step(env,'tunnel devices')
    end
    -- 03.11.2026 (forward_resume.lua): an automatic switch to the reserve cut short in this boot, with the primary still
    -- failing and the reserve healthy, is finished instead of rolled back; anything unproven rolls back as before
    local resumed=spent  -- a give-up that ended ('recovered'): nothing more to roll back
    if not spent and (phase=='APPLYING' or phase=='WAIT-CLIENT') then
      resumed=require('forward_resume').try(env,value)
      M.boot_step(env,resumed and 'forward resumed' or 'forward refused')
      if not resumed then
        local rok,again=pcall(T.journal_read,env)
        if not rok then error(again,0) end
        value=again
      end
    end
    if not resumed then
      -- boot-B/P2 (plug data alpha12-10 P2a/P2b): the LAN first - mark this boot's rollback of value.tx (RAM) and run ONE own early
      -- carry (the hotplug watcher does it when it holds the lock); attest accepts exactly that carry rule until the rollback ends.
      -- Never raises. Python: native_switch.serve
      pair.carry_rollback_mark(env,value)
      local cok,cstatus=pcall(pair.early_carry_once,env)
      M.boot_step(env,'rollback carry '..tostring(cok and cstatus or 'ERROR'))
      -- a12-44 (plug -43 cycle 8960): a failed boot rollback never ends this process (it raised: procd respawn). Python: native_switch.serve
      local tries=0  -- bounded in this process too: a failure count that could not be written never loops for ever
      while true do
        local ok,err=pcall(M.boot_rollback,env,value)
        M.boot_step(env,ok and 'rollback done' or 'rollback failed')
        if ok then break end
        if M.boot_code(err)==nil then error(err,0) end
        pcall(function() require('durable').log('ROLLBACK-BOOT-FAILED: '..M.boot_code(err)..' (failure '..tostring(getd(value,'rollback_failures',0))..' of '..tostring(T.ROLLBACK_FAILURE_LIMIT)..')') end)
        tries=tries+1
        if (num(getd(value,'rollback_failures',0)) or 0)>=T.ROLLBACK_FAILURE_LIMIT or tries>=T.ROLLBACK_FAILURE_LIMIT then
          if M.held_give_up(env,value)~='recovered' then return 'stopped' end
          break
        end
        if env.stop() then return 'stopped' end
        for _=1,M.RESPAWN_RETRY_WAIT do if env.stop() then break end;env.sleep(1) end
        if env.stop() then return 'stopped' end
        local rok,again=pcall(T.journal_read,env)
        if rok then
          value=again
          local p=value.phase
          if not (p=='ARMED' or p=='APPLYING' or p=='WAIT-CLIENT' or p=='RESTORING') then break end
        end
      end
    end
  elseif phase=='COMMITTED' then
    if not order_is(env,value.after,value.hash) then R.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
    else
      local devices=M.tunnel_devices(env)
      if devices then env.backend.guard(devices)
      else
        -- no tunnel came up: no guard rather than a LAN-wide block or a restart loop; the loop below decides
        -- (lease, Stop, return to the primary - each of those ends with its own guard step)
        pcall(function() require('durable').log('GUARD-DEVICE-UNAVAILABLE: COMMITTED journal recovered without the VPN-only guard') end)
      end
      if not isnone(value.manual_request_id) and not isnone(value.confirmed) then
        value.phase='HELD-ON-RESERVE';value.reason='OPERATOR-MANUAL';T.journal_write(env,value)
      end
    end
  elseif phase=='HELD-ON-RESERVE' and order_is(env,value.after,value.hash) then
    -- K3 (formal model 03.11.2026): a power cut drops the nft guard (RAM) while the route stays on the reserve (a
    -- session handed over, a Stop with a dead primary, an operator hold): the VPN-only guard the held journal had
    -- comes back here, not only after the handover is released (up to KEEP_SECONDS). Python: native_switch.serve.
    -- The pair's own clients are started (bounded, pair.boot_devices) without the extra wait: the cleanup below waits.
    local devices=M.tunnel_devices(env,0)
    if devices then env.backend.guard(devices)
    else
      pcall(function() require('durable').log('GUARD-DEVICE-UNAVAILABLE: HELD-ON-RESERVE journal recovered without the VPN-only guard') end)
    end
  end
  manual.recover_pending(env)
  M.boot_step(env,'pair recovery')
  pair.recover(env)
  M.boot_step(env,'recovery finished')
  M.mark_running(env)
  if revision_error then
    pcall(ctl.stop_latch,env,getd(value,'trial_nonce',NULL))
    T.publish(env,{state='BLOCKED',blockers=canon.array({'CONTROL-REVISION-STALE'}),alarm='CONTROL-REVISION-STALE',original_restored=false})
    return 'stopped'
  end
  -- Owner decision extension 31.10.2026 (boot_resume.lua): this start finished its recovery (the intent fence is
  -- behind it); a fresh token lets the monitor resume the owner's Auto after an unintended restart (crash, kill)
  pcall(function()
    env.run.fs.write_atomic(env.runtime..'/supervisor-start.json',canon.encode(canon.object({id=ctl.uuid_hex(),time=fwall(env)})))
  end)
  return 'ready'
end

-- One pass of the Python `while not STOP` loop. ctx keeps last_return/consumed/last_trial/last_attempt.
-- Returns the pause in seconds before the next pass ('nap' pauses are cut short by a QUEUED owner click).
-- a plain Lua error keeps the place it came from (the refusal tables pass through unchanged)
local function with_trace(e)
  if type(e)=='table' then return e end
  return debug.traceback(tostring(e),2)
end
M.with_trace=with_trace

function M.iteration(env,ctx)
  local paths=T.paths(env)
  local backend=env.backend
  -- before anything that can fail: a pass that never reaches consume must not keep a click queued for ever
  require('manual').expire_queued(env)
  local ok,err=xpcall(function()
    if backend.speed_gate and backend.speed_gate('auto') then return 1 end
    local decision_revision=ctl.current_revision(env)
    local progress_error=nil
    local pok,returned,attempts=pcall(function()
      return T.progress_read(env,paths.return_result,'return'),T.progress_read(env,paths.attempts,'attempts')
    end)
    if not pok then progress_error='NATIVE-PROGRESS-UNVERIFIED'
    else
      ctx.last_return=num(getd(returned,'request',0)) or 0;ctx.consumed=attempts
      ctx.last_trial=getd(attempts,'trial',nil);ctx.last_attempt=num(getd(attempts,'time',0)) or 0
    end
    local data=backend.policy();local settings=data.settings
    pcall(M.fast_carry_idle,env)  -- a12-9 early carry on the first proven tunnel (boot window only, rate-limited, never raises)
    local ticked=pair.tick(env,settings,decision_revision)
    -- a12-65 F3: in every state (BLOCKED, HELD, STOPPED with our guard too) a VPN-only guard of ours gets the lane tunnels of the
    -- configuration it misses (paced, never raises). Python: serve
    if backend.guard_repair_paced then pcall(backend.guard_repair_paced) end
    -- 03.11.2026: after the owner's Stop the GL VPN dashboard manages the pair's tunnels again (backend.lua)
    if backend.autostart_after_stop then pcall(backend.autostart_after_stop) end
    if ticked then
      local pending=T.journal_read(env)
      if T.RECOVERY_PHASES[pending.phase] then
        pair.fence_recovery(env)
        pair.publish_failure(env,'PAIR-RECOVERY-REQUIRED')
        M.exit_note(env,'PAIR-RECOVERY-REQUIRED',pending)  -- a12-65
        return 'exit'
      end
      return 'nap'
    end
    local until_=T.deadline(settings.native_until)
    local scope=getd(settings,'native_proof_scope','external-lan')
    if not T.SCOPES[scope] then ctl.refuse('LAN-TRIAL-REQUIRED') end
    -- D21: native_proof.requested raises PAIR-MODE-NOT-CONFIGURED for this mismatch, and the Python loop maps every
    -- failure of that validation to LAN-TRIAL-REQUIRED (`except ValueError: raise Refused('LAN-TRIAL-REQUIRED')`)
    if scope=='router-probed-ipv4' and settings.pair_auto_mode~='router-probed-ipv4' then ctl.refuse('LAN-TRIAL-REQUIRED') end
    T.PROOF_SCOPE=scope
    local active=T.journal_read(env)
    if active.phase=='RELEASE-PENDING' then R.abandon(env,active,getd(active,'reason','EXTERNAL-POLICY-CHANGE'));return 2 end
    local stopped=ctl.read_json(env.run,paths.stop,canon.object({}))
    local enabled,stop_latched=ctl.effective_intent(settings,stopped,ctl.read_json(env.run,env.runtime..'/auto-control.json',canon.object({})),env.run.wall(),T.deadline)
    local lease_error,lease_end=nil,0
    if enabled or active.phase=='COMMITTED' then lease_end,lease_error=T.monotonic_lease(env,settings,until_) end
    if active.phase=='COMMITTED' then
      if isnone(active.lease_monotonic_until) or num(active.lease_monotonic_until)==0 then lease_error='LEGACY-LEASE-RECOVERY'
      else lease_end=math.min(lease_end,num(active.lease_monotonic_until)) end
    end
    local now=env.run.wall()
    local lease_expired=now>=until_ or (lease_end>0 and env.run.clock()>=lease_end) or (active.phase=='COMMITTED' and lease_error~=nil)
    local request=ctl.read_json(env.run,paths.return_request,canon.object({}))
    if canon.is_object(request) and next(request)~=nil then
      local handled,last=T.handle_return(env,active,request,ctx.last_return)
      ctx.last_return=last
      if handled then return 2 end
    end
    if active.phase=='HELD-ON-RESERVE' and (not enabled or stop_latched or settings.native_trial==active.trial_nonce) then
      if not order_is(env,active.after,active.hash) then R.abandon(env,active,'EXTERNAL-POLICY-CHANGE');return 5 end
      if isnone(active.manual_request_id) and pair.returns_primary(pair.recovery_normalized(settings)) and backend.recovery_ready(active.source,settings)==true then
        if T.operator_return(env,active,'PRIMARY-RECOVERED')==nil then
          T.publish(env,{state='ROLLED-BACK',reason='PRIMARY-RECOVERED',source=active.source,target=active.target,original_restored=true,trial=getd(active,'trial',false)})
          return 2
        end
      end
      T.publish(env,{state='STOPPED-ON-RESERVE',reason=getd(active,'reason','SOURCE-NOT-VERIFIED'),source=active.source,target=active.target,expected_exit=getd(active,'expected_exit',NULL),
        original_restored=false,reserve_healthy=getd(active,'reserve_healthy',false),trial=getd(active,'trial',false)})
      return 5
    end
    local preparation=getd(settings,'native_prepare_acceleration','')
    if preparation~='' then
      if active.phase=='ARMED' or active.phase=='APPLYING' or active.phase=='WAIT-CLIENT' or active.phase=='COMMITTED' then ctl.refuse('ACCELERATION-PREPARE-DURING-TRANSACTION') end
      if not backend.disable_acceleration then ctl.refuse('ACCELERATION-PREPARE-UNAVAILABLE') end
      backend.disable_acceleration(preparation)
    end
    if active.phase=='COMMITTED' and (lease_expired or not enabled or stop_latched) then
      if not T.finish_committed(env,active,'TRIAL-ENDED') then return 5 end
      T.publish(env,{state='ROLLED-BACK',reason='TRIAL-ENDED'})
      active=T.journal_read(env);ctx.last_trial=getd(settings,'native_trial',nil)
    end
    local blockers,selection=backend.diagnostic()
    local function unguard_if_restored() if restored_order_is(env,active) then backend.unguard() end end
    if stop_latched then
      if progress_error then blockers[#blockers+1]=progress_error end
      unguard_if_restored()
      -- P5: a latch older than the owner's resume marker is not his last word (boot_resume.stop_label): only the label changes
      local reason,resume=require('boot_resume').stop_label(function(p) return env.run.fs.read(p) end,env.persist,env.runtime)
      local value={state='STOPPED',reason=reason,original_restored=restored_order_is(env,active),blockers=canon.array(blockers),candidates=backend.candidates()}
      if reason~='CLIENT-STOP' then value.auto_resume=resume or NULL end
      T.publish(env,value)
      return 5
    end
    if not enabled then
      if progress_error then blockers[#blockers+1]=progress_error end
      unguard_if_restored()
      T.publish(env,{state='DISABLED',original_restored=restored_order_is(env,active),blockers=canon.array(blockers),acceleration=backend.acceleration(),
        candidates=backend.candidates(),adapter='experimental-existing-rule-order'})
      return 5
    end
    if until_>0 and lease_expired then
      unguard_if_restored();backend.clear_native_options()
      T.publish(env,{state='EXPIRED',reason='TRIAL-ENDED'});return 5
    end
    if lease_error then blockers[#blockers+1]=lease_error end
    if settings.native_session_loss~='1' then blockers[#blockers+1]='SESSION-LOSS-NOT-ACCEPTED' end
    if not (now<until_ and until_<=now+14400) then blockers[#blockers+1]='BOUNDED-DEADLINE-REQUIRED' end
    if #blockers>0 then
      if now>=until_ then unguard_if_restored() end
      T.publish(env,{state='BLOCKED',blockers=canon.array(blockers)});return 5
    end
    if active.phase=='COMMITTED' then
      local status=ctl.read_json(env.run,paths.status,canon.object({}))
      local decision=T.committed_recovery_decision(env,active,settings,getd(status,'samples',canon.array({})),env.run.wall(),status)
      if decision.action=='RESTORE-PRIMARY' then
        if T.finish_committed(env,active,decision.reason) then
          T.publish(env,{state='ROLLED-BACK',reason=decision.reason,source=active.source,target=active.target,original_restored=true})
        end
      else
        local previous=ctl.read_json_safe(env.run,paths.state,canon.object({}))
        T.publish(env,merge(previous,{state=decision.action=='OBSERVE' and 'COMMITTED' or 'DEGRADED-ON-RESERVE',source=active.source,target=active.target,
          reason=decision.reason,blockers=canon.array({}),reserve_healthy=decision.reserve_healthy==nil and NULL or decision.reserve_healthy,candidates=backend.candidates()}))
      end
      return 5
    end
    if progress_error then T.publish(env,{state='BLOCKED',blockers=canon.array({progress_error})});return 5 end
    local trial=getd(settings,'native_trial','')
    local forced=trial~='' and trial~=ctx.last_trial
    local consumed=ctx.consumed or canon.object({})
    if num(consumed['until'])~=until_ then consumed=canon.object({['until']=canon.float(until_),count=0,trial=ctx.last_trial==nil and NULL or ctx.last_trial,time=canon.float(ctx.last_attempt or 0)}) end
    if (num(getd(consumed,'count',0)) or 0)>=3 then T.publish(env,{state='BLOCKED',blockers=canon.array({'TRIAL-ATTEMPT-LIMIT'})});return 5 end
    local status=ctl.read_json(env.run,paths.status,canon.object({}))
    local diagnosis=env.deps and env.deps.diagnose and env.deps.diagnose(status,selection.source.id,env.run.wall(),settings) or {}
    if diagnosis.suppress_switch then
      T.publish(env,{state='BLOCKED',blockers=canon.array({diagnosis.code}),reason=diagnosis.code,source=selection.source.id,target=selection.target.id,certified=false,next_action=diagnosis.next_action or NULL})
      return 5
    end
    local recovery=pair.recovery_normalized(settings);local age=pair.valid_for(settings)
    local samples=getd(status,'samples',canon.array({}))
    local failures=pair.streak(samples,selection.source.id,recovery.failures,env.run.wall(),age,false,selection.source,env)
    local healthy=pair.streak(samples,selection.target.id,recovery.successes,env.run.wall(),age,true,selection.target,env)
    local certificate=ctl.read_json(env.run,paths.cert,canon.object({}))
    local certified=certificate.hash==selection.hash and certificate.source==selection.source.id and certificate.target==selection.target.id
      and certificate.direction==selection.direction and (num(getd(certificate,'until',0)) or 0)>=until_ and getd(certificate,'settings_hash',NULL)==getd(selection,'settings_hash',NULL)
      and getd(certificate,'vendor_identity',NULL)==getd(selection,'vendor_identity',NULL) and getd(certificate,'proof_scope','external-lan')==getd(selection,'proof_scope','external-lan')
    if env.run.wall()-(ctx.last_attempt or 0)>=math.max(recovery.cooldown,recovery.min_dwell) and (forced or (certified and failures and healthy)) then
      ctx.last_attempt=env.run.wall();ctx.last_trial=trial
      consumed.trial=trial;consumed.time=canon.float(ctx.last_attempt);consumed.count=(num(getd(consumed,'count',0)) or 0)+1
      ctl.write_json(env.run,paths.attempts,consumed)
      T.attempt(env,selection,until_,forced,{probe_evidence=canon.object({source_streak_met=failures,reserve_streak_met=healthy,required_failures=recovery.failures,required_successes=recovery.successes}),
        control_revision=decision_revision})
    else
      T.publish(env,{state=certified and 'OBSERVING' or 'TRIAL-REQUIRED',certified=certified,source=selection.source.id,target=selection.target.id,
        source_generation=getd(selection.source,'vendor_generation',NULL),target_generation=getd(selection.target,'vendor_generation',NULL),
        vendor_identity=getd(selection,'vendor_identity',NULL),source_failures=failures,reserve_healthy=healthy})
    end
    return 5
  end,with_trace)
  if ok then return err end
  if not is_refused(err) then error(err,0) end  -- a plain Lua error is a bug: let procd restart and recover
  local reason=err.code
  local preparation=ctl.read_json_safe(env.run,env.persist..'/acceleration-prepare.json',canon.object({}))
  local failure={state='BLOCKED',blockers=canon.array({reason}),error_type='Refused',acceleration=backend.acceleration(),
    preparation=canon.object({phase=getd(preparation,'phase',NULL),step=getd(preparation,'step',NULL),attempts=getd(preparation,'attempts',NULL)})}
  local pok=pcall(T.publish,env,failure)
  if not pok then ctl.write_json(env.run,paths.state,merge(failure,{history_error='HISTORY-001',time=fwall(env)})) end
  local jok,pending=pcall(T.journal_read,env)
  if string.find(reason,'GUARD-RETAINED',1,true) or (jok and T.RECOVERY_PHASES[pending.phase]) then
    pair.fence_recovery(env)
    M.exit_note(env,reason,jok and pending or nil)  -- a12-65: the end is ours, not a crash or kill
    return 'exit'
  end
  -- A failed pass is retried (ifup, a refused step): Fibonacci 2..15 s with full jitter (retry_policy.lua).
  local rok,settings=pcall(function() return backend.policy().settings end)
  ctx.failed_passes,ctx.failed_at=retry.count(ctx.failed_passes or 0,ctx.failed_at,env.run.clock())
  local pause=retry.pause(ctx.failed_passes,rok and settings or nil)
  if rok and retry.mode(settings)=='fixed' then return pause end
  ctx.nap_seconds=pause
  return 'nap'
end

-- The end of serve(): a Stop while on a committed reserve restores it, then the pair session is cleaned up.
function M.shutdown(env)
  local active=T.journal_read(env)
  if active.phase=='COMMITTED' then
    if T.finish_committed(env,active,'SERVICE-STOPPED') and order_is(env,getd(active,'restored_order',active.before),active.hash) then env.backend.unguard() end
  end
  local ok=pair.recover(env)==true
  -- audit F-17 (plan item 54): the last word on the shutdown recovery for the package prerm guard after the stop
  -- (lifecycle_guard.shutdown_refusal); RAM only. Python: native_switch.shutdown_record
  pcall(ctl.write_json,env.run,env.runtime..'/supervisor-shutdown.json',canon.object({ok=ok,code=ok and canon.null or 'PAIR-RECOVERY-REQUIRED',
    time=canon.float(env.run.wall())}))
end

-- Blocking driver for tests and for a router without uloop: runs iterations until stop() or 'exit'.
function M.run_blocking(env,max_iterations)
  if M.recover(env)=='stopped' then return 'stopped' end
  local ctx={last_return=0,consumed=canon.object({}),last_trial=nil,last_attempt=0}
  local count=0
  while not env.stop() do
    local pause=M.iteration(env,ctx)
    if pause=='exit' then return 'exit' end
    count=count+1
    if max_iterations and count>=max_iterations then break end
    if pause=='nap' then M.nap(env,ctx.nap_seconds or 2);ctx.nap_seconds=nil else env.sleep(pause) end
  end
  M.shutdown(env)
  return 'stopped'
end

-- wake_due(): L1, the monitor left a new row in RAM (a failed sample of an Auto channel, probe_policy.wake_row). A hint
-- only: the tick that follows reads and proves everything itself. Each row ends one nap.
function M.wake_due(env)
  local row=ctl.read_json_safe(env.run,env.runtime..'/'..require('channel_model').WAKE_NAME,canon.object({}))
  local stamp=canon.is_object(row) and (num(row.since) or num(row.time)) or nil  -- a heartbeat row: one wake per run of lost beats
  if stamp==nil or stamp==env.wake_seen then return false end
  env.wake_seen=stamp
  return true
end

-- queued_click(): a QUEUED owner click that has not ended a pause yet, or nil. Each row ends one pause (review 04.11.2026,
-- finding 4): a pass that fails before manual.consume leaves the row QUEUED, and a pause cut short by it every time was
-- no pause at all, five passes a second until the click was gone. Python: native_switch.queued_click.
-- The key holds the numeric stamp: a decoded float is a table (canon.float) that differs at each read (review 05.11.2026).
function M.queued_click(env)
  local row=ctl.read_json_safe(env.run,env.runtime..'/pair-manual-control.json',canon.object({}))
  if not canon.is_object(row) or row.state~='QUEUED' then return nil end
  local key=(type(row.id)=='string' and row.id or '')..'|'..string.format('%.17g',canon.number(row.requested) or -1)
  if key==env.queued_seen then return nil end
  env.queued_seen=key
  return row
end

-- nap(): the pause between pair ticks; a new QUEUED owner click or a wake row ends it at once.
function M.nap(env,seconds)
  local end_=env.run.clock()+seconds
  while not env.stop() do
    local left=end_-env.run.clock()
    if left<=0 then return end
    local row=M.queued_click(env)
    if row then T.manual_stamp(env,'woke',row.id);return end
    if M.wake_due(env) then return end
    env.sleep(math.min(0.2,left))
  end
end

------------------------------------------------------------------------------------------------------
-- uloop daemon
------------------------------------------------------------------------------------------------------
-- Diagnostics only: `touch /var/run/homensai-vpn/lua-profile.request` profiles this process for 60 s into
-- lua-profile.json (profiler.lua). Off, it costs one failed open() per pass.
M.PROFILE_SECONDS=60
function M.profile_tick(runtime) return require('profiler').tick(runtime,'lua-profile',M.PROFILE_SECONDS) end

function M.serve(env,on_stop)
  local uloop=require('uloop')
  uloop.init()
  if M.recover(env)=='stopped' then return end
  local ctx={last_return=0,consumed=canon.object({}),last_trial=nil,last_attempt=0}
  local timer
  local finished=false
  local function pass()
    if env.stop() then finished=true;M.shutdown(env);uloop.cancel();return end
    pcall(M.profile_tick,env.runtime)
    local pause=M.iteration(env,ctx)
    if pause=='exit' then finished=true;uloop.cancel();return end
    if pause=='nap' then
      -- poll the owner click every 200 ms for up to 2 s (a failed pass: its retry pause), like nap()
      local waited=0
      local nap_seconds=ctx.nap_seconds or 2
      ctx.nap_seconds=nil
      local function poll()
        if env.stop() then pass();return end
        waited=waited+0.2
        if M.queued_click(env) or M.wake_due(env) or waited>=nap_seconds then pass() else timer:set(200) end
      end
      timer=uloop.timer(poll);timer:set(200)
      return
    end
    timer=uloop.timer(pass);timer:set(math.floor(pause*1000))
  end
  timer=uloop.timer(pass);timer:set(1)
  uloop.run()
  -- uloop.run() also returns on SIGTERM/SIGINT (procd stop): end like serve() after `while not STOP`
  if not finished then
    if on_stop then on_stop() end
    M.shutdown(env)
  end
end

-- native_switch.serve(): one supervisor per router. RUNTIME/native.lock is held with flock(LOCK_EX|LOCK_NB) for the
-- life of the process, so the Lua and the Python supervisor can never run at the same time. Long-lived children
-- (rtp2.sh, ifup, the guard release job, the probe bridge) never inherit it (sys.close_fds).
-- stop_flagged(runtime, since): /etc/init.d stop touches RUNTIME/service-stop.flag before procd's SIGTERM.
-- uloop's SIGTERM handler only sets a flag that a wait inside a pass (give_up, transaction waits) never sees,
-- so the process outlived the stop until procd's SIGKILL after term_timeout (soak, alpha16). Only a flag
-- touched after `since` (the process start, wall seconds) counts: a restart's new process ignores it, and the
-- old one still sees it (removing it at start hid it - MT3000, alpha17).
M.STOP_FLAG='service-stop.flag'
function M.stop_flagged(runtime,since)
  local path=runtime..'/'..M.STOP_FLAG
  local ok,fs=pcall(require,'nixio.fs')
  if ok and type(fs)=='table' and fs.stat then
    local mtime=fs.stat(path,'mtime')
    return type(mtime)=='number' and mtime>(since or 0)
  end
  local f=io.open(path,'r')
  if f then f:close();return true end
  return false
end

function M.hold_native_lock(runtime) return M.hold_lock(runtime,'native.lock') end
-- hold_lock(runtime, name): the same flock on RUNTIME/<name> (hv-core also holds agent.lock, the monitor's own)
function M.hold_lock(runtime,name)
  local path=runtime..'/'..name
  os.execute('mkdir -p '..shq(runtime)..' && chmod 700 '..shq(runtime))
  local file=io.open(path,'a')
  if not file then return nil end
  local p=io.popen('for f in /proc/$$/fd/*; do if [ "$f" -ef '..shq(path)..' ]; then flock -xn "${f##*/}" && echo "${f##*/}"; exit 0; fi; done; exit 97','r')
  local out=p and p:read('*a') or ''
  if p then p:close() end
  local fd=tonumber(string.match(out,'^(%d+)\n$'))
  if not fd then file:close();return nil end
  return file,fd
end

-- Safety net of the Lua line: a plain Lua error ends the daemon (procd restarts it and recover() puts the journal
-- right). After FALLBACK_CRASHES such ends within FALLBACK_WINDOW seconds the process releases native.lock and
-- replaces itself with the Python supervisor (same pid, so procd's Stop still reaches it), and says so in the
-- system log and in RUNTIME/lua-auto-fallback.json. The Python supervisor stays until the next service restart.
M.FALLBACK_CRASHES=3
M.FALLBACK_WINDOW=600
M.PYTHON_SUPERVISOR={'/usr/bin/python3','/usr/lib/homensai-vpn/native_switch.py','daemon'}
-- record_crash(path, now, message) -> number of crashes inside the window, this one included
function M.record_crash(fs,path,now,message)
  local times={}
  local text=fs.read(path)
  if text then
    local ok,value=pcall(canon.decode,text)
    if ok and canon.is_object(value) and type(value.times)=='table' then
      for _,x in ipairs(value.times) do
        local t=canon.number(x)
        if t and now-t<M.FALLBACK_WINDOW and t<=now then times[#times+1]=t end
      end
    end
  end
  times[#times+1]=now
  while #times>10 do table.remove(times,1) end
  local floats={};for i,t in ipairs(times) do floats[i]=canon.float(t) end
  fs.write_atomic(path,canon.encode(canon.object({times=canon.array(floats),last_error=string.sub(tostring(message),1,2000)})))
  return #times
end
local function fall_back(run,lockfile,count,message)
  local nixio_ok,nixio=pcall(require,'nixio')
  local line='LUA-AUTO-FALLBACK: '..count..' Lua supervisor errors in '..M.FALLBACK_WINDOW..' s; running the Python supervisor'
  os.execute('logger -t homensai-vpn '.."'"..line.."'")
  pcall(run.fs.write_atomic,run.RUNTIME..'/lua-auto-fallback.json',canon.encode(canon.object({code='LUA-AUTO-FALLBACK',
    time=canon.float(run.wall()),crashes=count,last_error=string.sub(tostring(message),1,2000)})))
  lockfile:close()  -- the flock goes with the last descriptor; Python takes native.lock itself
  if nixio_ok and type(nixio)=='table' and nixio.exec then
    nixio.exec(M.PYTHON_SUPERVISOR[1],M.PYTHON_SUPERVISOR[2],M.PYTHON_SUPERVISOR[3])
  end
  io.stderr:write('LUA-AUTO-FALLBACK-FAILED\n')
  os.exit(1)
end
M.fall_back=fall_back

-- procd entry: `lua /usr/lib/homensai-vpn/lua/auto.lua daemon` (homensai_vpn.main.lua_auto='1').
-- SIGTERM: uloop ends uloop.run() after the running pass; then shutdown() like the end of serve().
function M.daemon()
  local run=require('runner')
  local sys=require('sys')
  local canon_=require('canon')
  if not canon_.safe_directory(run.RUNTIME) then error('runtime directory',0) end
  local lockfile,lockfd=M.hold_native_lock(run.RUNTIME)
  if not lockfile then io.stderr:write('NATIVE-SUPERVISOR-BUSY\n');os.exit(1) end
  sys.close_fds={lockfd}
  -- leftovers of writes a power cut interrupted (.pending of this module and of the Python writers)
  for _,directory in ipairs({'/etc/homensai-vpn','/etc/homensai-vpn/session-recovery'}) do pcall(sys.sweep_pending,directory) end
  local backend=require('backend').new(sys)
  local stop=false
  local started=os.time()
  local env={run=run,backend=backend,runtime=run.RUNTIME,persist='/etc/homensai-vpn',
             stop=function() return stop or M.stop_flagged(run.RUNTIME,started) end,
             sleep=function(s) sys.sleep(s) end,
             history_lock=ctl.flock_file,version=backend.VERSION,interruption=true,
             c_history=require('c_journal').hook(sys)}  -- optional C journal, OFF unless option c_history '1'
  backend.bind(env)
  local ok,err=xpcall(function()
    if pcall(require,'uloop') then M.serve(env,function() stop=true end)
    else
      -- no libubox-lua: the blocking driver (same passes; SIGTERM then ends the process without shutdown(), and
      -- the next start recovers the journal like after a power cut)
      M.run_blocking(env)
    end
  end,with_trace)
  if not ok then
    local message=type(err)=='table' and ('code '..tostring(err.code)..(type(err.path)=='string' and (' '..err.path) or '')) or tostring(err)
    io.stderr:write(message,'\n')
    local count=1
    pcall(function() count=M.record_crash(run.fs,run.RUNTIME..'/lua-auto-crashes.json',run.wall(),message) end)
    if count>=M.FALLBACK_CRASHES then fall_back(run,lockfile,count,message) end
    lockfile:close()
    os.exit(1)
  end
  lockfile:close()
end

-- `lua auto.lua check`: read-only comparison with native_switch.Linux on the live router (LUA-AUTO-ITEM1 §5).
-- Two passes of diagnostic/order/kernel_fingerprint/attest_policy; prints one JSON line with the results, the
-- time of each call (second pass = cached inputs) and the memory. Takes no lock, writes no state (the sha256
-- pipe of canon.lua uses a temporary RAM file when nixio.crypto has no sha256).
function M.check()
  local run=require('runner')
  local sys=require('sys')
  local backend=require('backend').new(sys)
  local env={run=run,backend=backend,runtime=run.RUNTIME,persist='/etc/homensai-vpn',stop=function() return true end,sleep=function() end}
  backend.bind(env)
  local out=canon.object({version=backend.VERSION,sha256_backend=canon.sha256_backend()})
  local function ms(t0) return canon.float(math.floor((run.wall()-t0)*10000+0.5)/10) end
  local function code(err) return type(err)=='table' and err.code or tostring(err) end
  for pass=1,2 do
    local t0=run.wall()
    local blockers,selection=backend.diagnostic()
    out['diagnostic_ms_'..pass]=ms(t0)
    t0=run.wall();local ok,order,hash=pcall(backend.order);out['order_ms_'..pass]=ms(t0)
    if not ok then order,hash=canon.array({}),code(order) end
    t0=run.wall();local fingerprint=backend.kernel_fingerprint();out['kernel_fingerprint_ms_'..pass]=ms(t0)
    t0=run.wall();local aok,proof=pcall(backend.attest_policy,selection);out['attest_ms_'..pass]=ms(t0)
    if not aok then proof=canon.object({verified=false,code=code(proof)}) end
    if pass==1 then
      out.blockers=canon.array(blockers);out.order=order;out.hash=hash;out.kernel_fingerprint=fingerprint or canon.null
      local s=selection or canon.object({})
      out.selection=canon.object({hash=s.hash or canon.null,vendor_identity=s.vendor_identity or canon.null,settings_hash=s.settings_hash or canon.null,
        process_bindings=s.process_bindings or canon.null,source=s.source and s.source.id or canon.null,target=s.target and s.target.id or canon.null,
        source_binding=s.source and s.source.kernel_binding or canon.null,target_binding=s.target and s.target.kernel_binding or canon.null})
      out.attest=canon.object({verified=proof.verified,role=proof.role or canon.null,kernel_fingerprint=proof.kernel_fingerprint or canon.null,
        repairable_missing=proof.repairable_missing or false,code=proof.code or canon.null})
    end
  end
  out.memory=canon.object(run.memory())
  print(canon.encode(out))
end

function M.carry_watch(iface)
  -- a12-10: the early watcher (hotplug 61-homensai-carry): env as the read-only 'check', plus the backend; ONE watcher per boot (carry.lock)
  local ok,status=pcall(function()
    local run=require('runner')
    local sys=require('sys')
    local backend=require('backend').new(sys)
    local env={run=run,backend=backend,runtime=run.RUNTIME,persist='/etc/homensai-vpn',stop=function() return true end,sleep=function() end}
    -- a12-21: the watcher's pause in 0.25 s slices (sys.sleep: nixio.nanosleep) that end at once on the hotplug's kick (pair.carry_wait)
    env.carry_nap=function(seconds) sys.sleep(seconds) end
    backend.bind(env)
    return pair.carry_watch(env,iface)
  end)
  local final=ok and status or 'ERROR'
  print(final)
  return final
end

-- a12-22: the WAN-up of the WireGuard endpoint seed (hotplug 15-homensai-wgseed, only while the seed line exists): the seed goes
-- first, then the handshake check (wg_seed.seed_wan_up; once per boot by its claim). Python: native_switch main 'wg-seed-wan'
function M.wg_seed_wan(iface)
  local ok,status=pcall(function()
    local run=require('runner')
    local sys=require('sys')
    local backend=require('backend').new(sys)
    local env={run=run,backend=backend,runtime=run.RUNTIME,persist='/etc/homensai-vpn',stop=function() return true end,sleep=function() end}
    env.carry_nap=function(seconds) sys.sleep(seconds) end
    backend.bind(env)
    return require('wg_seed').seed_wan_up(env,true)  -- logs through pair's early_log (pair.lua sets wg_seed.log)
  end)
  local final=ok and status or 'ERROR'
  print(final)
  return final
end

-- a12-48 H6 (stand switch lab.stop_seed early): the hotplug 61-homensai-carry at the LAN ifup -> pair.lab_seed_early (the KEPT-STOP WG
-- endpoint seed under Stop, before GL's watcher window). 'OFF' without the switch. Python: native_switch main 'lab-seed-stop'
function M.lab_seed_stop(iface)
  local ok,status=pcall(function()
    local run=require('runner')
    local sys=require('sys')
    local backend=require('backend').new(sys)
    local env={run=run,backend=backend,runtime=run.RUNTIME,persist='/etc/homensai-vpn',stop=function() return true end,sleep=function() end}
    env.carry_nap=function(seconds) sys.sleep(seconds) end
    backend.bind(env)
    return pair.lab_seed_early(env,iface)
  end)
  local final=ok and status or 'ERROR'
  print(final)
  return final
end

local script=arg and arg[0]
if script and (script=='auto.lua' or string.match(script,'/auto%.lua$')) then
  if arg[1]=='daemon' then rawset(_G,'HV_AUTO_STARTED',true);M.daemon()
  elseif arg[1]=='check' then M.check()
  elseif arg[1]=='carry-watch' then M.carry_watch(arg[2])
  elseif arg[1]=='wg-seed-wan' then M.wg_seed_wan(arg[2])
  elseif arg[1]=='lab-seed-stop' then M.lab_seed_stop(arg[2]) end
end

return M
