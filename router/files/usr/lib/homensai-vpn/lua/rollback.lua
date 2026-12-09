-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- rollback.lua: native_switch.rollback / rollback_counted / give_up / abandon in Lua (2.0.0-lua-alpha2).
--
-- The journal phases and their writes are the Python ones: RESTORING with restore_target_order and
-- restore_kernel_fingerprint, ROLLED-BACK with restored_order, RELEASE-PENDING when our guard could not be
-- removed. rollback_counted() increments rollback_failures (bounded by ROLLBACK_FAILURE_LIMIT=2, checked by
-- journal.validate) so that a repeated failure ends in give_up() instead of a loop.
-- Not ported yet (called through env.deps.rollback_recovery when present, else the step is refused with the
-- Python code): vendor_rebuild_applies/rebuild (a worker that died inside rtp2.sh), authorize/promote_forward/
-- record_step/order_allowed (recorded restore steps), settled; and env.deps.activation_finalize.
local canon=require('canon')
local ctl=require('auto_control')
local T=require('transaction')

local M={}
local NULL=canon.null
local function ilog(text) pcall(function() require('durable').log(text) end) end  -- a12-65 (identity_close sits above give_up's log)
local isnone,num=ctl.isnone,ctl.num
local refuse=ctl.refuse
local same_list,copy_list,order_is,in_orders,getd,merge=T.same_list,T.copy_list,T.order_is,T.in_orders,T.getd,T.merge
local function fwall(env) return canon.float(env.run.wall()) end

function M.recovery_package(env) return env.version or '2.0.0-lua-alpha2' end

-- abandon(): the router policy was changed by someone else - stop, release our guard, never hold the LAN.
function M.abandon(env,value,code)
  local ok=pcall(env.backend.unguard)
  if not ok then
    value.phase='RELEASE-PENDING';value.reason=code;value.abandoned=true
    T.journal_write(env,value)
    ctl.stop_latch(env,getd(value,'trial_nonce',NULL))
    env.backend.clear_native_options()
    T.publish(env,{state='BLOCKED',reason='GUARD-RELEASE-UNCONFIRMED',blockers=canon.array({'GUARD-RELEASE-UNCONFIRMED'}),guard='unverified',
      original_restored=false,source=getd(value,'source',NULL),target=getd(value,'target',NULL)})
    refuse('GUARD-RELEASE-UNCONFIRMED')
  end
  value.phase='ROLLED-BACK';value.reason=code;value.abandoned=true;value.finished=fwall(env)
  -- a12-41 (Nano round 9, P2 abandon-latch-order): the Stop latch first, then the terminal journal. Python: native_switch.abandon
  pcall(ctl.stop_latch,env,getd(value,'trial_nonce',NULL))
  pcall(T.journal_write,env,value)
  env.backend.clear_native_options()
  pcall(T.publish,env,{state='STOPPED',reason=code,original_restored=false,source=getd(value,'source',NULL),target=getd(value,'target',NULL),trial=getd(value,'trial',false)})
end

local function rr(env) return env.deps and env.deps.rollback_recovery or nil end
-- a12-71 (B2, MT3000 22.11.2026, stand -70 with 3 lanes, the internal design notes): the restore of a pair was the only writer that did not take the
-- direct kernel write of the lane layout: with lanes above the pair the two-tunnel fast path refused (FAST-RULES), the stock rtp2.sh ran
-- behind a 60 s vendor_settled wait and did not finish (COMMAND-FAILED) -> SUPERVISOR-EXIT-RECOVERY -> KERNEL-POLICY-UNVERIFIED x2 -> ROLLBACK-GIVEN-UP,
-- LAN dead 4-7 min (3 of 3; the same restore without lanes finished). Every pair restore now goes through pair_apply: the direct write first (an
-- unplannable graph falls back to the vendor rebuild as before), no vendor_settled wait when the direct write is plannable (direct_ready),
-- GL-busy tolerated after it (fast_used). Python: native_switch.pair_apply / direct_ready
function M.pair_apply(env,value,write)
  local B=env.backend
  local lanes=false
  if type(B.apply_lanes)=='function' and type(B.switch_nowait_enabled)=='function' and type(B.fast_switch_enabled)=='function' then
    local ok,setting,fast=pcall(function() return B.switch_nowait_enabled()==true,B.fast_switch_enabled()==true end)
    lanes=ok and require('switch_nowait').restore_lanes({pair=not isnone(value.pair_transition),reapply=value.activation_reapply==true,setting=setting,fast=fast})
  end
  if lanes then return B.apply_lanes(write,true) end
  return B.apply(write)
end
function M.direct_ready(env,value)
  local ok,on=pcall(T.nowait_on,env,value)
  return ok and on==true
end
-- a12-71 (boot, C11-1): the first attestation of a pair restore. With the direct write plannable (ready) GL's busy worker is no blocker of it
-- (attest_policy tolerate_busy: a held journal after a power cut was refused KERNEL-POLICY-UNVERIFIED, site diag:VENDOR-WORKER-BUSY, for 13 min and
-- the LAN stayed on the reserve). Python: native_switch.restore_attest
function M.restore_attest(env,ready)
  if ready==true then return env.backend.attest_policy(nil,true) end
  return env.backend.attest_policy()
end
-- Nano 71b: the same tolerance for the rescue paths (identity_close, live_rescue, hold_fallback): after a power cut with GL busy they refused
-- again and again (ROLLBACK-GIVEN-UP until GL went quiet). Never raises: an error is "not plannable" (the strict attestation as before).
-- Python: native_switch.restore_ready
function M.restore_ready(env,value)
  local ok,ready=pcall(M.direct_ready,env,value)
  return ok and ready==true
end
local function fast_used(env)
  local fp=env.backend.fast_path
  return type(fp)=='table' and fp.used==true
end
-- The guard of the restore step. boot-B/P2 (plug data alpha12-10 P2a/P2b): with an own carry of this boot on an up pair tunnel
-- (pair.own_vpn_guard) the guard is VPN-only on the up tunnels - the self-releasing full block (nft forward hook, priority -310,
-- before our iptables chains) dropped the carried LAN for the whole restore and settle wait. Otherwise (and with no device) the
-- full block as before. Python: native_switch.rollback_guard
-- a12-47 (d) (owner decision 17.11.2026: internet before fail-closed here): the restore of the owner's Stop with Auto off (reason
-- PAIR-STOPPED, pair.stop_quick on the session record) keeps no full LAN block: VPN-only on the up tunnels, with none no new block.
function M.rollback_guard(env,reason)
  local pair=require('pair')
  local stop=false
  if reason=='PAIR-STOPPED' then
    local ok,quick=pcall(function() return pair.stop_quick(env,pair.read_state(env),nil) end)
    stop=ok and quick==true
  end
  if stop or pair.own_vpn_guard(env) then
    local ok,devices=pcall(env.backend.devices)
    if ok and type(devices)=='table' and #devices>0 then env.backend.guard(devices);return end
    if stop then return end
  end
  env.backend.guard()
end

-- a12-65 B2 (private/fix-a1265/B-DIAG.ru.md B2): the rollback of an interrupted switch refused POLICY-IDENTITY-CHANGED (GL rebuilt the
-- route policy: a new policy hash) on every try, 2 of 2, then ROLLBACK-GIVEN-UP for hours, while the kernel already carried the LAN on a
-- pair member. Now that refusal first asks the kernel: attested on the channel the rollback restores (the role of restore_order), or - for
-- a RETURN (destination 'source') - on the primary with a healthy live probe, the journal is closed there (ROLLED-BACK, reason
-- ROLLBACK-CLOSED-ON-LIVE-CHANNEL, restored_order = that channel's order, kernel_policy_verified=true); nothing is written to UCI or the
-- kernel, the VPN-only guard follows the up tunnels (never released here). The changed policy itself is then the session's outside
-- change, handled as before. One line ROLLBACK-IDENTITY-DIFF names what differed (for the maintainer). -> true when closed.
-- Python: native_switch.identity_close
M.LIVE_CLOSE_REASON='ROLLBACK-CLOSED-ON-LIVE-CHANNEL'
local function list_text(list)
  if type(list)~='table' then return tostring(list) end
  local out={};for i=1,math.min(#list,12) do out[i]=tostring(list[i]) end
  return string.sub(table.concat(out,',')..(#list>12 and ',...' or ''),1,200)
end
function M.identity_close(env,value,ctx,restore_order,reason,live_order,live_hash)
  local ok,closed=pcall(function()
    ilog(string.format('ROLLBACK-IDENTITY-DIFF: %s of %s in %s: journal hash %s live %s; live order [%s]; before [%s]; after [%s]',
      tostring(reason),tostring(value.tx),tostring(value.phase),string.sub(tostring(value.hash),1,12),string.sub(tostring(live_hash),1,12),
      list_text(live_order),list_text(value.before),list_text(value.after)))
    local phase=value.phase
    if not (phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING') or ctx==nil then return false end
    local policy=require('pair').policy
    local aok,proof=pcall(function() return M.restore_attest(env,M.restore_ready(env,value)) end)  -- Nano 71b: GL busy is no blocker where the direct write is plannable
    if not aok or type(proof)~='table' or proof.verified~=true or (proof.role~='source' and proof.role~='target') then return false end
    -- Nano 71b X2: GL's busy worker may still be rewriting the policy - the proof counts only when the live order is the one the refusal read
    local ook,order_now,hash_now=pcall(env.backend.order)
    if not ook or hash_now~=live_hash or not same_list(order_now,live_order) then return false end
    local wanted=policy.role(ctx,restore_order)
    local order=nil
    -- Nano X1 (review of -65 B): the channel the journal is closed on must pass its live probe too, else the refusal stays (give_up and
    -- its live_rescue then move the LAN onto the proven other channel)
    if proof.role==wanted and env.backend.health(value[proof.role])==true then order=restore_order
    elseif proof.role=='source' and ctx.destination_role=='source' and env.backend.health(value.source)==true then order=ctx.primary_order end
    if order==nil then return false end
    value.phase='ROLLED-BACK';value.reason=M.LIVE_CLOSE_REASON;value.finished=fwall(env);value.restored_order=copy_list(order)
    value.kernel_policy_verified=true;value.rollback_failures=0;value.rollback_package=M.recovery_package(env)
    T.journal_write(env,value)
    pcall(T.guard_if_devices,env)
    -- Nano X4 (review of -65, fixed in -66): the LAN flows still NATed to the channel left end now, as after a rollback and a live rescue
    -- (a code, never a failure)
    pcall(T.reset_old_flows,env,value,proof.role)
    ilog(string.format('%s: %s of %s: the route policy changed (POLICY-IDENTITY-CHANGED) but the kernel is attested on the %s %s; journal closed ROLLED-BACK there, nothing written, VPN-only guard kept',
      M.LIVE_CLOSE_REASON,tostring(reason),tostring(value.tx),proof.role=='source' and 'primary' or 'reserve',tostring(value[proof.role])))
    local fields=T.pair_event_fields(value,{completed=true,outcome='restored',restoring=true})
    pcall(T.publish,env,merge(fields,{state='ROLLED-BACK',reason=M.LIVE_CLOSE_REASON,source=value.source,target=value.target,
      proof_scope=getd(value,'proof_scope','router-probed-ipv4'),kernel_proof=proof,original_restored=false,blockers=canon.array({'POLICY-IDENTITY-CHANGED'})}))
    return true
  end)
  return ok and closed==true
end

function M.rollback(env,value,reason,restore_order)
  local policy=require('pair').policy
  local pair=require('pair')
  local restore_started=env.run.wall()
  -- R2-01: never restore while a dispatched policy writer may still run (its exit was not established)
  if type(env.backend.writer_unresolved)=='function' and env.backend.writer_unresolved() then refuse('WRITER-UNRESOLVED') end
  T.bind_policy_context(env,value)
  if value.activation_reapply==true and same_list(value.before,value.after)
     and (value.phase=='ARMED' or value.phase=='APPLYING' or value.phase=='RESTORING')
     and isnone(value.confirmed) and isnone(value.kernel_confirmed) and value.kernel_before_verified==false then
    if pair.intent(env).mode=='off' then
      if not (env.deps and env.deps.activation_finalize) then refuse('ACTIVATION-RECOVERY-UNAVAILABLE') end
      env.deps.activation_finalize(env,pair.read_state(env),value,true)
      return
    end
  end
  local restore_fingerprint,resume_check,recovery_revision=nil,nil,nil
  local pair_context=nil
  if not isnone(value.pair_transition) and value.rtp_dispatched==false
     and (value.phase=='ARMED' or value.phase=='APPLYING' or value.phase=='WAIT-CLIENT' or value.phase=='RESTORING') then
    -- The kernel may now be foreign: undo only our UCI ordering, never invoke RTP for a transaction that did not dispatch it.
    local order,fingerprint=env.backend.order()
    if fingerprint~=value.hash or not in_orders(order,value.before,value.after) then
      M.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
      refuse('EXTERNAL-POLICY-CHANGE-RELEASED')
    end
    if not same_list(order,value.before) then env.backend.reorder(value.before) end
    -- Power cut (POWER-CUT-INTEGRITY-2026-10-31.ru.md): the vendor rebuilt the kernel at boot from the MOVED UCI
    -- order, so undoing UCI alone would leave the traffic on the reserve while UCI and this journal say primary.
    -- When the kernel is no longer the one recorded before our move, the vendor's own reload from the restored UCI
    -- makes it follow again (the same rebuild every route-policy change triggers). Best effort: a failure keeps
    -- the previous behaviour (journal ROLLED-BACK, kernel_policy_verified=false, the loop's attestation blocks).
    -- Only in the recovery (a power cut is where the boot rebuilt it): inside a running pass this transaction wrote no
    -- kernel, a changed graph there is foreign and stays, as in Python (trace conformance 04.11.2026).
    if reason=='SUPERVISOR-RECOVERY' and ctl.hex(value.kernel_before_fingerprint,64) then
      local kok,live=pcall(env.backend.kernel_fingerprint)
      if kok and live~=value.kernel_before_fingerprint then pcall(env.backend.apply) end
    end
    local devices=env.backend.devices()
    if #devices>0 then env.backend.guard(devices) end
    value.phase='ROLLED-BACK';value.reason=reason;value.finished=fwall(env);value.restore_before_order=copy_list(order)
    value.restore_before_verified=false;value.restored_order=copy_list(value.before);value.kernel_policy_verified=false
    T.journal_write(env,value)
    local fields=T.pair_event_fields(value,{completed=true,outcome='refused',restoring=true})
    T.publish(env,merge(fields,{state='ROLLED-BACK',reason=reason,source=value.source,target=value.target,
      proof_scope=getd(value,'proof_scope','router-probed-ipv4'),blockers=canon.array(not isnone(value.failure_code) and {value.failure_code} or {}),
      original_restored=false,transition_source=getd(value,'transition_source','unknown')}))
    return
  end
  if not isnone(value.pair_transition) then
    local ok,ctx=pcall(policy.metadata,value)
    if not ok then refuse('JOURNAL-INTEGRITY-FAILED') end
    pair_context=ctx
    local helpers=rr(env)
    if helpers and helpers.vendor_rebuild_applies(env,value) then
      return helpers.rebuild(env,value,reason,restore_order or getd(value,'restore_target_order',nil) or value.before)
    end
    restore_order=restore_order or getd(value,'restore_target_order',nil) or value.before
    if not in_orders(restore_order,value.before,pair_context.primary_order,pair_context.session_order) then refuse('POLICY-IDENTITY-CHANGED') end
    local live_order,live_hash=env.backend.order()
    if live_hash~=value.hash then
      if M.identity_close(env,value,pair_context,restore_order,reason,live_order,live_hash) then return end  -- a12-65 B2
      refuse('POLICY-IDENTITY-CHANGED')
    end
    local known_order=in_orders(live_order,value.before,value.after,value.restored_order,value.restore_target_order)
    local ready=M.direct_ready(env,value)
    if helpers and not ready then helpers.vendor_settled(env) end  -- a12-71 (B2): no wait for GL when the direct write is plannable
    local kernel_before=M.restore_attest(env,ready)
    local pending_step=value.phase=='RESTORING' and value.restore_order_step~=nil
    local same_graph=false
    if pending_step then
      if not helpers then refuse('KERNEL-POLICY-UNVERIFIED') end
      if not helpers.order_allowed(value,live_order) then refuse('POLICY-IDENTITY-CHANGED') end
      same_graph=kernel_before.kernel_fingerprint==value.restore_kernel_fingerprint
      if not same_graph and not (kernel_before.verified==true and same_list(live_order,value.restore_target_order)
                                 and (value.restore_rtp_dispatched==true or value.rtp_dispatched==true)) then refuse('KERNEL-POLICY-UNVERIFIED') end
    end
    if (pending_step and same_graph) or not known_order or not (kernel_before.verified==true or kernel_before.repairable_missing==true) then
      if not helpers then refuse('KERNEL-POLICY-UNVERIFIED') end
      if value.phase=='APPLYING' or value.phase=='WAIT-CLIENT' then resume_check,recovery_revision=helpers.promote_forward(env,value,restore_order)
      else resume_check,recovery_revision=helpers.authorize(env,value) end
    end
    restore_fingerprint=kernel_before.kernel_fingerprint
    if not ctl.hex(restore_fingerprint,64) then refuse('KERNEL-POLICY-UNVERIFIED') end
    if resume_check~=nil and restore_fingerprint~=value.restore_kernel_fingerprint then refuse('KERNEL-POLICY-UNVERIFIED') end
    if env.backend.kernel_fingerprint()~=restore_fingerprint then refuse('KERNEL-POLICY-UNVERIFIED') end
    if not order_is(env,live_order,live_hash) then refuse('POLICY-IDENTITY-CHANGED') end
    if resume_check==nil then
      value.restore_before_order=copy_list(live_order);value.restore_before_verified=kernel_before.verified==true
      for _,key in ipairs({'restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched'}) do value[key]=nil end
    end
    if value.phase=='ARMED' and isnone(value.pid) and same_list(restore_order,value.before) and order_is(env,value.before,value.hash) then
      value.phase='ROLLED-BACK';value.reason=reason;value.finished=fwall(env);value.restored_order=copy_list(restore_order)
      T.journal_write(env,value);return
    end
    value.restore_target_order=copy_list(restore_order);value.phase='RESTORING';value.restore_kernel_fingerprint=restore_fingerprint
    T.journal_write(env,value)
    local fields=T.pair_event_fields(value,{restoring=true,restore_order=restore_order})
    T.publish(env,merge(fields,{state='RESTORING',reason=reason,source=value.source,target=value.target,proof_scope=getd(value,'proof_scope','router-probed-ipv4')}))
  elseif restore_order~=nil and not same_list(restore_order,value.before) then
    refuse('POLICY-IDENTITY-CHANGED')
  end
  restore_order=restore_order or value.before
  T.note_phase(env,value,'RESTORING')
  if value.phase=='ARMED' and isnone(value.pid) and order_is(env,value.before,value.hash) then
    value.phase='ROLLED-BACK';value.reason=reason;value.finished=fwall(env);T.journal_write(env,value);return
  end
  M.rollback_guard(env,reason)
  local function restore_check()
    if restore_fingerprint==nil then return end
    if resume_check~=nil then resume_check() end
    local _,h=env.backend.order()
    if h~=value.hash or env.backend.kernel_fingerprint()~=restore_fingerprint then refuse('KERNEL-POLICY-UNVERIFIED') end
  end
  -- detail: {op='reorder',section=,index=} | {op='commit'} | ... (the facts of Python's command line for record_step);
  -- fn may return a waiter: a command dispatched under the lock is awaited outside it (forward_dispatch)
  local function restore_command(kind,fn,detail)
    restore_check()
    if restore_fingerprint~=nil then
      local helpers=rr(env)
      if helpers then helpers.record_step(env,value,kind,detail) end
      restore_check()
    end
    if kind=='rtp' or kind=='kernel' then value.restore_rtp_dispatched=true;T.journal_write(env,value) end
    local result
    if recovery_revision~=nil then result=env.run.fenced(recovery_revision,fn) else result=fn() end
    if type(result)=='function' then result=result() end
    return result
  end
  local order,fingerprint=env.backend.order()
  if fingerprint~=value.hash or (resume_check==nil and not in_orders(order,value.before,value.after,value.restored_order,value.restore_target_order)) then
    M.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
    refuse('EXTERNAL-POLICY-CHANGE-RELEASED')
  end
  if restore_fingerprint~=nil then
    restore_check()
    if not same_list(order,restore_order) then env.backend.reorder(restore_order,restore_check,restore_command)
    elseif resume_check~=nil and value.restore_order_step~=nil then restore_command('uci',function() return env.backend.uci_commit() end,{op='commit'}) end
    restore_check()
    M.pair_apply(env,value,restore_command)
  else
    if not same_list(order,restore_order) then env.backend.reorder(restore_order) end
    M.pair_apply(env,value)
  end
  order,fingerprint=env.backend.order()
  if not same_list(order,restore_order) or fingerprint~=value.hash then
    pcall(function() env.backend.guard(env.backend.devices()) end)
    refuse('ROLLBACK-UNVERIFIED')
  end
  local proof={}
  if pair_context~=nil then
    local helpers=rr(env)
    -- T3 (trace conformance 04.11.2026): a reserve that is simply not connected says nothing about the route back to the
    -- primary. diagnostic() answers RESERVE-NOT-CONNECTED without a selection, so the proof of a return was refused with
    -- the kernel already on the primary: the journal stayed RESTORING, ROLLBACK-UNVERIFIED, then ROLLBACK-GIVEN-UP (and
    -- settled() kept the LAN blocked for its whole wait). attest_policy() without a selection tolerates exactly this
    -- blocker, as it does for the proof before the return. Python: native_switch.rollback.
    local tolerated=policy.role(pair_context,restore_order)=='source' and 'RESERVE-NOT-CONNECTED' or nil
    local blockers,current
    if helpers and helpers.settled then blockers,current=helpers.settled(env,tolerated,fast_used(env)) else blockers,current=env.backend.diagnostic() end
    if #blockers>0 and current and require('switch_nowait').restore_tolerated(blockers,true,fast_used(env)) then blockers={} end  -- a12-71 (B2)
    if #blockers==0 and current then proof=env.backend.attest_policy(current)
    elseif tolerated~=nil and #blockers==1 and blockers[1]==tolerated then proof=env.backend.attest_policy() end
    if proof.verified~=true or proof.role~=policy.role(pair_context,restore_order) then
      env.backend.guard(env.backend.devices())
      refuse('ROLLBACK-UNVERIFIED')
    end
  end
  value.phase='ROLLED-BACK';value.reason=reason;value.finished=fwall(env)
  if pair_context~=nil then value.restored_order=copy_list(restore_order) end
  T.journal_write(env,value)
  if (reason=='PRIMARY-STABLY-RECOVERED' or not isnone(value.manual_request_id)) and env.deps and env.deps.record_switch_time then
    pcall(env.deps.record_switch_time,env,num(value.finished)-restore_started)
  end
  env.backend.guard(env.backend.devices())
  -- The traffic is back on the restored channel: end the LAN flows still NATed to the channel just left.
  local rok,restored_role=pcall(function() if pair_context~=nil then return policy.role(pair_context,restore_order) end;return 'source' end)
  T.reset_old_flows(env,value,rok and restored_role or nil)
  if pair_context~=nil then
    local fields=T.pair_event_fields(value,{completed=true,outcome='restored',restoring=true})
    local state=(reason=='PAIR-STOPPED' or reason=='SERVICE-STOPPED' or reason=='SUPERVISOR-RECOVERY') and 'RESTORING' or 'ROLLED-BACK'
    local row=merge(fields,{state=state,reason=reason,source=value.source,target=value.target,proof_scope=getd(value,'proof_scope','router-probed-ipv4'),
      kernel_proof=proof,original_restored=same_list(restore_order,pair_context.session_order)})
    if reason=='TRANSACTION-FAILED' then
      row.transition_source=getd(value,'transition_source','unknown');row.manual=not isnone(value.manual_request_id)
      row.blockers=canon.array(not isnone(value.failure_code) and {value.failure_code} or {})
    end
    T.publish(env,row)
  end
end

function M.count_failure(env,value)
  value.rollback_failures=(num(getd(value,'rollback_failures',0)) or 0)+1
  value.rollback_package=M.recovery_package(env)
  pcall(T.journal_write,env,value)
end

-- R4-03: a writer whose exit is not yet established (WRITER-UNRESOLVED) is a pending condition, not a failed rollback:
-- it is never charged to rollback_failures (which would reach ROLLBACK-GIVEN-UP while the writer merely runs on).
function M.pending(err) return type(err)=='table' and err.code=='WRITER-UNRESOLVED' end

function M.rollback_counted(env,value,reason)
  local ok,err=pcall(M.rollback,env,value,reason)
  if ok then return err end
  if not M.pending(err) then M.count_failure(env,value) end
  error(err,0)
end

-- a12-44 (MT3000 plug -43 cycle 8960): the give-up is no longer for ever. Python: native_switch.GIVE_UP_RETRY_WAITS / OWNER_RECOVERY
M.GIVE_UP_RETRY_WAITS={60,120,240,480,600,600}
-- a12-65 B2: after the retries above the give-up no longer goes quiet for ever: the rollback (with its live-channel close, M.identity_close)
-- is tried again every GIVE_UP_SLOW_EVERY s while the journal stays interrupted; one line ROLLBACK-GIVE-UP-SLOW when that phase begins.
-- The VPN-only guard stays, Auto stays off, the owner's Start or Stop still ends it at once. A safety recovery (the guard is never released,
-- a journal is closed only on a channel the kernel proves), so no owner setting. Python: native_switch.GIVE_UP_SLOW_EVERY
M.GIVE_UP_SLOW_EVERY=600
M.GIVE_UP_SLOW_CODE='ROLLBACK-GIVE-UP-SLOW'
M.OWNER_RECOVERY_REASON='OWNER-RECOVERY'
M.GIVE_UP_RETRIES_FIELD='give_up_retries'  -- a12-45: slow retries already spent on this journal (survives a restart). Python: GIVE_UP_RETRIES_FIELD
local function log(text) pcall(function() require('durable').log(text) end) end
local function code_of(err)
  if type(err)=='table' and type(err.code)=='string' then return err.code end
  return 'ROLLBACK-TRANSIENT'
end
M.code_of=code_of

-- the owner's request (auto_control.owner_recovery_request, RAM) written at or after `since`, or nil. Python: native_switch.owner_recovery_request
function M.owner_request(env,since)
  local ok,row=pcall(ctl.read_json,env.run,env.runtime..'/owner-recovery.json',NULL)
  if not ok or not canon.is_object(row) or (row.source~='start' and row.source~='stop') then return nil end
  local t=num(row.time)
  if t==nil or t~=t or t<since-5 then return nil end
  return row
end

-- owner_release(): the owner's Start or Stop ends ROLLBACK-GIVEN-UP: the order before the switch back in UCI, the vendor rebuild,
-- the VPN-only guard, the journal ROLLED-BACK (OWNER-RECOVERY, kernel_policy_verified=false); a foreign policy is released (abandon).
-- Auto stays off. Python: native_switch.owner_release
function M.owner_release(env,value,source)
  local order,fingerprint=env.backend.order()
  if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restored_order,value.restore_target_order) then
    log('ROLLBACK-OWNER-RECOVERY: owner '..tostring(source)..'; the route policy was changed outside the app: released (EXTERNAL-POLICY-CHANGE)')
    M.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
    return
  end
  local target=copy_list(value.before)
  if not same_list(order,target) then env.backend.reorder(target) end
  local applied=pcall(M.pair_apply,env,value)
  local dok,devices=pcall(env.backend.devices)
  if dok and type(devices)=='table' and #devices>0 then pcall(env.backend.guard,devices) end
  value.restore_order_step=nil;value.restore_proof_source=nil;value.restore_order_origin=nil;value.restore_rtp_dispatched=nil
  value.phase='ROLLED-BACK';value.reason=M.OWNER_RECOVERY_REASON;value.finished=fwall(env);value.restored_order=target
  value.kernel_policy_verified=false;value.rollback_failures=0;value.rollback_package=M.recovery_package(env)
  T.journal_write(env,value)
  log('ROLLBACK-OWNER-RECOVERY: owner '..tostring(source)..' ended ROLLBACK-GIVEN-UP: the order before the switch is back in UCI, vendor rebuild '
    ..(applied and 'done' or 'failed (the loop attests the kernel)')..', journal ROLLED-BACK, Auto stays off')
  pcall(T.publish,env,{state='STOPPED',reason=M.OWNER_RECOVERY_REASON,original_restored=false,source=getd(value,'source',NULL),
    target=getd(value,'target',NULL),trial=getd(value,'trial',false)})
end

-- a12-50 (plug -48 P1.1/P10.1): the bounded end of the boot cleanup's wait for a reserve that is not ready (pair.cleanup_bound_due):
-- the session order back to UCI, the vendor rebuild, the VPN-only guard on the up tunnels, the journal ROLLED-BACK (PAIR-CLEANUP-BOUND,
-- kernel_policy_verified=false). A failed apply leaves the journal HELD (false). A foreign policy is released (abandon). true = closed.
-- a12-53 (X1, private/A1252-X1-REVIEW.ru.md): with carrier 'source' GL's order DOES move onto the reserve (the bound needs reason
-- RESERVE-NOT-CONNECTED, i.e. a session order of the reserve, while the live order is the primary's: the reorder + apply rebuild GL
-- reserve-first onto the reserve that is not connected). The LAN stays on the own carry, which is kept until GL's path is proven: the
-- journal names the carrier (bound_carry = the source id; pair.bound_keeps_carry, pair_own.lua bound_hold). Python: native_switch.release_unready_reserve
M.CLEANUP_BOUND_REASON='PAIR-CLEANUP-BOUND'
M.BOUND_CARRY_FIELD='bound_carry'  -- a12-53 (X1). Python: native_switch.BOUND_CARRY_FIELD
-- a12-52: carrier 'target' (pair.cleanup_bound_due CARRY-ON-TARGET): the own carry is on the healthy session target GL's view calls not
-- connected; the restore order (the session order, role target by the same reason; checked here, a12-53) routes to it, the LAN stays,
-- no bound_carry; one
-- line PAIR-CLEANUP-BOUND-TARGET names it.
function M.release_unready_reserve(env,value,restore_order,age,carrier)
  if type(env.backend.writer_unresolved)=='function' and env.backend.writer_unresolved()==true then refuse('WRITER-UNRESOLVED') end
  local cok,context=pcall(require('pair').policy.metadata,value)
  if not cok or context==nil or value.phase~='HELD-ON-RESERVE' then return false end
  if type(restore_order)~='table' or not (same_list(restore_order,context.session_order) or same_list(restore_order,context.primary_order)) then return false end
  local target=copy_list(restore_order)
  if carrier=='target' then
    -- a12-53 (Nano on -53, the role check moved here from pair.cleanup_bound_check): the writer's own precondition, independent of how
    -- the journal's reason was written - the order it writes must route to the target carrier, never away from it
    local rok,wanted=pcall(require('pair').policy.role,context,target)
    if not rok then wanted=nil end
    if wanted~='target' then
      log('PAIR-CLEANUP-BOUND-RETRY: CARRY-ON-TARGET restore order role='..tostring(wanted)..' does not route to the carrier; the journal stays HELD-ON-RESERVE')
      return false
    end
  end
  local order,fingerprint=env.backend.order()
  if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restored_order,value.restore_target_order) then
    M.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
    refuse('EXTERNAL-POLICY-CHANGE-RELEASED')
  end
  local applied=pcall(function()
    if not same_list(order,target) then env.backend.reorder(target) end
    M.pair_apply(env,value)
  end)
  local dok,devices=pcall(env.backend.devices)
  if dok and type(devices)=='table' and #devices>0 then pcall(env.backend.guard,devices) end
  if not applied then
    log('PAIR-CLEANUP-BOUND-RETRY: the vendor rebuild of the session order failed; the journal stays HELD-ON-RESERVE')
    return false
  end
  value.restore_order_step=nil;value.restore_proof_source=nil;value.restore_order_origin=nil;value.restore_rtp_dispatched=nil
  value.phase='ROLLED-BACK';value.reason=M.CLEANUP_BOUND_REASON;value.finished=fwall(env);value.restored_order=target
  value.kernel_policy_verified=false;value.rollback_failures=0;value.rollback_package=M.recovery_package(env)
  -- a12-53 (X1): the explicit mark of a close that moved GL off the carrier; never inferred from reason
  if carrier=='target' or type(value.source)~='string' or value.source=='' then value[M.BOUND_CARRY_FIELD]=nil
  else value[M.BOUND_CARRY_FIELD]=value.source end
  T.journal_write(env,value)
  local seconds=(type(age)=='number' and age==age and age>=0 and age<math.huge) and math.floor(age) or 0
  if carrier=='target' then
    log(string.format('PAIR-CLEANUP-BOUND-TARGET: CARRY-ON-TARGET reserve not connected in the vendor view after %d s of own carry on the healthy reserve %s; journal closed ROLLED-BACK, the order stays on that live channel, the next session checks it',
      seconds,tostring(value.target)))
  else
    log(string.format('PAIR-CLEANUP-BOUND: reserve not ready after %d s of own carry on the healthy primary %s; journal closed ROLLED-BACK, the reserve is checked by the next session',
      seconds,tostring(value.source)))
  end
  return true
end

local function maintenance_live(env)
  local ok,code=pcall(function()
    return require('maintenance').blocker(function(path) return env.run.fs.read(path) end,env.persist,env.run.wall())
  end)
  return ok and code~=nil
end

-- a12-65 P0 (private/fix-a1265/SRV-SINGLE-TEST.ru.md a3/a5, MT3000 21.11 14:10 and 14:41): the switch WG->OpenVPN failed (rtp-dispatch
-- COMMAND-FAILED while GL re-raised the dead WG), the rollback refused KERNEL-POLICY-UNVERIFIED 2 of 2, and ROLLBACK-GIVEN-UP held the
-- VPN-only guard with NO working route: LAN dead 9 min 40 s and 11 min while OpenVPN answered all the time. Safety invariant now: the
-- give-up never keeps the LAN dead while a pair channel is proven working. Every GIVE_UP_LIVE_EVERY s (first at once) it asks the kernel:
-- attested on a channel whose live probe passes - nothing to do; otherwise the first pair channel with a passing live probe gets the
-- known order that routes to it (the journal's before or after, same policy hash), one vendor rebuild, and the kernel must attest it.
-- Then the journal is closed there: ROLLED-BACK (restored_order) when that order is a closed one, else HELD-ON-RESERVE
-- SOURCE-NOT-VERIFIED (the reserve held with Auto off, as a Stop with a dead primary does). Auto stays off, the VPN-only guard stays (it
-- follows the up tunnels), the owner's Start/Stop still ends everything at once. One line ROLLBACK-GIVE-UP-RESCUED, or
-- ROLLBACK-GIVE-UP-NO-ROUTE (rate-limited) when no channel can be proven. -> true when the journal was closed. Python: native_switch.live_rescue
M.GIVE_UP_LIVE_EVERY=30
M.LIVE_RESCUE_CODE='ROLLBACK-GIVE-UP-RESCUED'
M.NO_ROUTE_CODE='ROLLBACK-GIVE-UP-NO-ROUTE'
M.NO_ROUTE_EVERY=600
M.no_route_last={}
local function no_route(env,value,why)
  pcall(function()
    local now=env.run.clock()
    if M.no_route_last.why==why and M.no_route_last.tx==value.tx and type(M.no_route_last.at)=='number' and now-M.no_route_last.at<M.NO_ROUTE_EVERY then return end
    M.no_route_last={why=why,tx=value.tx,at=now}
    ilog(M.NO_ROUTE_CODE..': '..tostring(why)..' - no pair channel is proven working for the LAN (journal '..tostring(value.phase)
      ..'); VPN-only guard kept, the check repeats every '..M.GIVE_UP_LIVE_EVERY..' s; your Start or Stop ends the state')
  end)
end
local RESCUE_PHASES={ARMED=true,APPLYING=true,['WAIT-CLIENT']=true,RESTORING=true}
-- a12-72c (E3, stand 23.11 -72 22:06: the failed switch's rollback left the OpenVPN reserve DOWN and the primary's only server was dead: no
-- channel was proven for 8 min, the LAN stayed dead until the owner's Stop): the pair clients (journal target, then source) that netifd reports
-- stopped are started through backend.tunnel_start (no restart of a client that is up or connecting, no UCI write); one log line per started
-- client. -> the interfaces started. Never raises. Python: native_switch.revive_pair_clients
function M.revive_pair_clients(env,value)
  local started={}
  pcall(function()
    local backend=env.backend
    if type(backend.tunnel_start)~='function' or type(backend.inventory)~='function' then return end
    local profiles=backend.inventory().profiles
    for _,role in ipairs({'target','source'}) do
      local profile=nil
      for _,p in ipairs(profiles) do if type(p)=='table' and p.id==value[role] then profile=p;break end end
      if profile~=nil then
        local ok,done=pcall(backend.tunnel_start,profile)
        if ok and done==true then
          started[#started+1]=profile.interface
          ilog('PAIR-RECOVERY-REVIVE: client '..tostring(profile.interface)..' started (ROLLBACK-GIVEN-UP: no channel is proven working and this pair client was down)')
        end
      end
    end
  end)
  return started
end

function M.live_rescue(env,value)
  local ok,res=pcall(function()
    if type(value)~='table' or not RESCUE_PHASES[value.phase] then return false end
    local policy=require('pair').policy
    local pok,ctx=pcall(policy.metadata,value)
    if not pok or ctx==nil then return false end
    if type(env.backend.writer_unresolved)=='function' and env.backend.writer_unresolved()==true then return false end
    local ready=M.restore_ready(env,value)  -- Nano 71b: the direct write is plannable: GL's busy worker is no blocker of the attestations below
    local aok,proof=pcall(M.restore_attest,env,ready)
    local carrying=nil
    if aok and type(proof)=='table' and proof.verified==true and (proof.role=='source' or proof.role=='target') then carrying=proof.role end
    if carrying~=nil and env.backend.health(value[carrying])==true then return false end  -- the LAN has a proven route
    local order,fingerprint=env.backend.order()
    if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restored_order,value.restore_target_order) then
      no_route(env,value,'POLICY-IDENTITY-CHANGED');return false
    end
    local roles=carrying=='source' and {'target'} or (carrying=='target' and {'source'} or {'source','target'})
    for _,role in ipairs(roles) do
      local target=nil
      if policy.role(ctx,value.before)==role then target=value.before elseif policy.role(ctx,value.after)==role then target=value.after end
      if target~=nil and env.backend.health(value[role])==true then
        local applied=pcall(function()
          if not same_list(order,target) then env.backend.reorder(target) end
          M.pair_apply(env,value)
        end)
        pcall(T.guard_if_devices,env)
        local vok,after=pcall(M.restore_attest,env,ready and fast_used(env))  -- Nano 71b X1: GL busy is tolerated after OUR move only when the direct write was used
        if not (applied and vok and type(after)=='table' and after.verified==true and after.role==role) then
          no_route(env,value,'RESCUE-UNPROVEN onto '..tostring(value[role])..(applied and '' or ' (vendor rebuild failed)'))
          return false
        end
        local now=fwall(env)
        for _,key in ipairs({'restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched','restore_kernel_fingerprint',
                             'restore_target_order','restore_before_order'}) do value[key]=nil end
        value.kernel_policy_verified=true;value.rollback_failures=0;value.rollback_package=M.recovery_package(env);value.finished=now
        local closed=same_list(target,value.before) or same_list(target,ctx.primary_order) or same_list(target,ctx.session_order)
        if closed then
          value.phase='ROLLED-BACK';value.reason=M.LIVE_RESCUE_CODE;value.restored_order=copy_list(target)
        else
          value.phase='HELD-ON-RESERVE';value.reason='SOURCE-NOT-VERIFIED';value.reserve_healthy=true
          if isnone(value.confirmed) then value.confirmed=now end
        end
        T.journal_write(env,value)
        T.reset_old_flows(env,value,role)  -- Nano round 2: the flows NATed to the dead channel go now, as after a rollback (a code, never a failure)
        ilog(string.format('%s: the LAN goes through the working %s %s again (kernel attested, live probe passed); journal %s; Auto stays off, VPN-only guard kept',
          M.LIVE_RESCUE_CODE,role=='source' and 'primary' or 'reserve',tostring(value[role]),value.phase))
        pcall(T.publish,env,{state=role=='source' and 'STOPPED' or 'STOPPED-ON-RESERVE',reason=M.LIVE_RESCUE_CODE,source=value.source,target=value.target,
          original_restored=false,reserve_healthy=role=='target' or NULL,trial=getd(value,'trial',false),kernel_proof=after})
        return true
      end
    end
    -- a12-72c (E3): a pair client that netifd reports stopped is started (backend.tunnel_start); the next live check can prove it
    M.revive_pair_clients(env,value)
    no_route(env,value,'NO-HEALTHY-CHANNEL')
    return false
  end)
  return ok and res==true
end

-- a12-70 (MT3000 22.11.2026 11:06-11:34, the internal design notes): the bounded end of a cleanup hold on the reserve
-- (pair.recovery_fallback after pair.HOLD_FALLBACK_BOUND s): the first pair channel the kernel can be proven on with a passing live probe
-- - the channel the kernel already carries first (no move), then the primary, then the reserve - gets the known order that routes to it
-- (the session's, the primary's, the journal's before or after; same policy hash), one vendor rebuild only when the order or the carrier
-- differs, and the kernel must attest it. An order of the journal's own policy (before, primary, session) closes the journal ROLLED-BACK
-- there (reason PAIR-RECOVERY-FALLBACK, restored_order, recovery_fallback = the role); the reserve order of a primary-first session cannot
-- be a closed order (pair_policy.metadata), so that journal stays HELD-ON-RESERVE (recovery_fallback='target') and the session hands it
-- over (pair.fallback_handover). Nothing proven: nothing is written, the VPN-only guard stays. -> role, closed (nil,false). Never raises.
-- Python: native_switch.hold_fallback
M.HOLD_FALLBACK_CODE='PAIR-RECOVERY-FALLBACK'
-- a12-70 Codex H1 (review 22.11): every path after a kernel change ends through one journaled completion - the proven move is
-- written as a copy of the journal (the caller's value changes only after the write succeeded); a failed journal write, an
-- unproven move or any error after the first kernel change restores the confirmed held state (hold_fallback_restore: the held
-- UCI order, the vendor rebuild and the VPN-only guard, and the kernel attested even when the UCI order already matches).
-- a12-71 OP-M2: a failed journal write after a PROVEN move is the exception - the kernel stays on the proven channel (RAM journal, see below)
function M.hold_fallback(env,value,session_order)
  local st={touched=false,journaled=false,proven=false,start=nil,start_role=nil}
  local ok,res=pcall(function()
    if type(value)~='table' or value.phase~='HELD-ON-RESERVE' then return nil end
    local policy=require('pair').policy
    local pok,ctx=pcall(policy.metadata,value)
    if not pok or ctx==nil then return nil end
    if type(env.backend.writer_unresolved)=='function' and env.backend.writer_unresolved()==true then return nil end
    local order,fingerprint=env.backend.order()
    if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restored_order,value.restore_target_order) then return nil end
    local ready=M.restore_ready(env,value)  -- Nano 71b: the direct write is plannable: GL's busy worker is no blocker of the attestations here
    local aok,proof=pcall(M.restore_attest,env,ready)
    local carrying=nil
    if aok and type(proof)=='table' and proof.verified==true and (proof.role=='source' or proof.role=='target') then carrying=proof.role end
    local roles={}
    if carrying~=nil then roles[1]=carrying end
    for _,r in ipairs({'source','target'}) do if r~=carrying then roles[#roles+1]=r end end
    local candidates={session_order,ctx.primary_order,ctx.session_order,value.before,value.after}
    st.start=copy_list(order);st.start_role=carrying  -- a12-70 NANO-A (hang 102bbace X2): an unproven move is rolled back to the held order
    for _,role in ipairs(roles) do
      if env.backend.health(value[role])==true then
        local target=nil
        for i=1,5 do
          local item=candidates[i]
          if target==nil and type(item)=='table' then
            local rok,r=pcall(policy.role,ctx,item)
            if rok and r==role then target=item end
          end
        end
        if target~=nil then
          local moved=not (carrying==role and same_list(order,target))
          local after=proof
          local proven=true
          if moved then
            st.touched=true
            local applied=pcall(function()
              if not same_list(order,target) then env.backend.reorder(target) end
              M.pair_apply(env,value)
            end)
            pcall(T.guard_if_devices,env)
            local vok,a=pcall(M.restore_attest,env,ready and fast_used(env))  -- Nano 71b X1: GL busy is tolerated after OUR move only when the direct write was used
            after=vok and a or nil
            if not (applied and type(after)=='table' and after.verified==true and after.role==role) then
              proven=false
              ilog(string.format('%s: the move onto the working %s %s was not proven by the kernel%s; the next try follows',
                M.HOLD_FALLBACK_CODE,role=='source' and 'primary' or 'reserve',tostring(value[role]),applied and '' or ' (vendor rebuild failed)'))
              order,fingerprint=env.backend.order()
              if fingerprint~=value.hash then return nil end
              carrying=nil
            end
          end
          if proven and not moved then
            -- Nano 71b (round 2): no move - the journal is closed on the proof read before the health probe; GL's busy worker may have rewritten the
            -- policy since: the live order must still be the one the proof was read on, else the next try follows
            local ook,order_now,hash_now=pcall(env.backend.order)
            if not ook or hash_now~=value.hash or not same_list(order_now,order) then
              ilog(M.HOLD_FALLBACK_CODE..': the policy changed while the carrying channel was proven; the next try follows')
              return nil
            end
          end
          if proven then
            local closed=same_list(target,value.before) or same_list(target,ctx.primary_order) or same_list(target,ctx.session_order)
            local nv=canon.decode(canon.encode(value))  -- Codex H1: the caller's journal changes only after the write succeeded
            for _,key in ipairs({'restore_order_step','restore_proof_source','restore_order_origin','restore_rtp_dispatched','restore_kernel_fingerprint',
                                 'restore_target_order','restore_before_order'}) do nv[key]=nil end
            nv.kernel_policy_verified=true;nv.rollback_failures=0;nv.rollback_package=M.recovery_package(env);nv.recovery_fallback=role
            if closed then nv.phase='ROLLED-BACK';nv.reason=M.HOLD_FALLBACK_CODE;nv.restored_order=copy_list(target);nv.finished=fwall(env)
            else nv.reserve_healthy=true end
            local wok,werr=pcall(T.journal_write,env,nv)
            local who=role=='source' and 'primary' or 'reserve'
            if not wok then
              -- a12-71 OP-M2 (Opus review 22.11): the move is proven (kernel attested, live probe passed) - an undone move would put the LAN back on
              -- the unhealthy carrier every HOLD_FALLBACK_EVERY s (two vendor rebuilds per try). The kernel STAYS on the proven channel. A flash
              -- that is full or read-only keeps the journal in RAM (PAIR-STATE-FLASH-UNWRITABLE, T.journal_ram_keep) and the hold ends as usual;
              -- any other write error leaves the journal as it is (the next try is a no-move try: no rebuild).
              local storage=false
              pcall(function() storage=require('pair').storage_error(werr)==true end)
              if storage and T.journal_ram_keep(env,nv) then
                ilog(string.format('%s: the journal of the proven %s %s is kept in RAM, the flash cannot be written (%s); the LAN stays on it',
                  T.RAM_STORAGE_CODE,who,tostring(value[role]),string.sub(tostring(werr),10,120)))
              else
                ilog(string.format('%s: the journal write of the proven %s %s failed (%s); the LAN stays on it, the journal stays HELD-ON-RESERVE',
                  M.HOLD_FALLBACK_CODE,who,tostring(value[role]),tostring(code_of(werr) or werr)))
                st.proven=true  -- the kernel stays on the proven channel: no restore
                return nil
              end
            end
            st.journaled=true;st.result={role,closed}
            for k in pairs(value) do value[k]=nil end
            for k,v in pairs(nv) do value[k]=v end
            if moved then pcall(T.reset_old_flows,env,value,role) end
            ilog(string.format('%s: the held recovery did not finish in time; the LAN goes through the working %s %s (kernel attested, live probe passed%s); %s',
              M.HOLD_FALLBACK_CODE,role=='source' and 'primary' or 'reserve',tostring(value[role]),moved and ', one vendor rebuild' or ', no move',
              closed and 'journal ROLLED-BACK, the session ends with the clients kept' or 'journal kept HELD-ON-RESERVE, the session hands it over (the next Start adopts the reserve)'))
            pcall(T.publish,env,{state=role=='source' and 'STOPPED' or 'STOPPED-ON-RESERVE',reason=M.HOLD_FALLBACK_CODE,source=value.source,target=value.target,
              original_restored=false,reserve_healthy=role=='target' or NULL,trial=getd(value,'trial',false),kernel_proof=after or NULL})
            return {role,closed}
          end
        end
      end
    end
    return nil
  end)
  if ok and type(res)=='table' then return res[1],res[2] end
  if st.journaled then return st.result[1],st.result[2] end  -- written: the journal on flash is the truth, never undone here
  if not ok then ilog(M.HOLD_FALLBACK_CODE..': the fallback stopped on an error ('..tostring(code_of(res) or res)..')'..(st.touched and '; the confirmed held state is restored' or '')) end
  if st.touched and not st.proven and st.start~=nil then M.hold_fallback_restore(env,value,st.start,st.start_role) end
  return nil,false
end
-- a12-70 NANO-A (hang 102bbace X2): no channel proven after a move - the UCI order goes back to the order the hold was held on (one
-- reorder + vendor rebuild + guard), so the next try starts from an order of the journal and the hold is not left on an unverified
-- order. Same policy hash only. Never raises. Python: native_switch.hold_fallback_restore
-- Codex H1: the kernel is attested even when the UCI order already matches (an interrupted rebuild on the held order leaves broken
-- rules behind): a verified kernel of the held carrier (start_role, any role when the hold was unproven) needs nothing, otherwise
-- the vendor rebuild runs again; the VPN-only guard follows every rebuild.
function M.hold_fallback_restore(env,value,start,start_role)
  pcall(function()
    local order,fingerprint=env.backend.order()
    if fingerprint~=value.hash then return end
    local same=same_list(order,start)
    if same then
      local aok,a=pcall(env.backend.attest_policy)
      if aok and type(a)=='table' and a.verified==true and (start_role==nil or a.role==start_role) then return end
    end
    local applied=pcall(function()
      if not same then env.backend.reorder(start) end
      M.pair_apply(env,value)
    end)
    pcall(T.guard_if_devices,env)
    local vok,a=pcall(env.backend.attest_policy)
    local proven=vok and type(a)=='table' and a.verified==true
    local parts={};for i,x in ipairs(start) do parts[i]=tostring(x) end
    ilog(string.format('%s: no pair channel was proven after the move; the held order is restored (%s)%s%s; kernel %s, the VPN-only guard stays',
      M.HOLD_FALLBACK_CODE,table.concat(parts,','),same and ' (the UCI order matched, the kernel rules were rebuilt)' or '',
      applied and '' or ' (vendor rebuild failed)',proven and 'attested' or 'not attested'))
  end)
end

-- a12-68 (OVPN-FAST-FIX F4; MT3000 22.11 01:32 and 02:05: the pair's WG 2066 and OpenVPN 2037 on one host failed together, LAN dead
-- 376 s / 452 s, ROLLBACK-GIVEN-UP, the live rescue closed the journal at +268 s - and Auto stayed STOPPED until the owner pressed
-- Start). A give-up that ends by itself (a retry rolled back, or the live rescue proved a working channel) is not the owner's word:
-- give_up records it on flash (RECOVERED_MARKER, the time of the give-up latch it ends) and the boot/restart resume presses the
-- owner's Start again when his resume marker stands (boot_resume.give_up_resume) - with every Start check. The owner's Stop
-- rewrites the latch (newer, not give-up) and wins; a new give-up's latch is newer than the record and needs its own. Until a
-- channel works the VPN-only guard stays and the rescue repeats every GIVE_UP_LIVE_EVERY s. Python: native_switch.give_up_recovered
M.RECOVERED_MARKER='give-up-recovered.json'
M.AUTO_RESUME_CODE='ROLLBACK-GIVE-UP-AUTO-RESUME'
function M.give_up_recovered(env,how)
  pcall(function()
    local latch=ctl.read_json_safe(env.run,env.persist..'/native-stop.json',nil)
    local at=canon.is_object(latch) and latch.origin=='give-up' and canon.number(latch.requested) or nil
    if at==nil or at~=at or at==math.huge or at==-math.huge then return end
    ctl.write_json(env.run,env.persist..'/'..M.RECOVERED_MARKER,canon.object({time=fwall(env),latch=canon.float(at),how=how}))
    log(M.AUTO_RESUME_CODE..': the give-up ended by itself ('..tostring(how)..'): a channel works again; Auto comes back on its own '
      ..'when your last word was Start (your Stop wins)')
  end)
end

-- give_up(): VPN-only guard, Auto stopped (not restartable by itself), alarm published. a12-44: a held interrupted journal gets
-- bounded slow retries (GIVE_UP_RETRY_WAITS) and the owner's Start/Stop ends it at once. -> 'recovered' when the journal is closed
-- (retry, owner or operator), 'stopped' on a service stop. Python: native_switch.give_up
function M.give_up(env,value,code)
  local guard='VPN-only; IPv6 forwarded traffic blocked'
  local ok=pcall(function() env.backend.guard(env.backend.devices()) end)
  if not ok then guard='VPN-only guard could not be confirmed' end
  local tok,trial=pcall(function() return env.backend.policy().settings.native_trial end)
  if not tok or isnone(trial) or trial=='' then trial=getd(value,'trial_nonce',NULL) end
  local blockers={code}
  -- a12-46 (Nano review of -45, X7): the alarm is published before give_up's own latch (origin give-up): a reader never sees that
  -- latch without ROLLBACK-GIVEN-UP (boot_resume.give_up_resume). Python: give_up
  pcall(T.publish,env,{state='BLOCKED',blockers=canon.array({code}),alarm=code,original_restored=false,source=getd(value,'source',NULL),
    target=getd(value,'target',NULL),guard=guard,recovery='owner-start-or-stop'})
  pcall(ctl.stop_latch,env,trial,'give-up')
  if not env.backend.clear_native_options() then blockers[#blockers+1]='AUTO-OPTIONS-NOT-CLEARED' end
  local state={state='BLOCKED',blockers=canon.array(blockers),alarm=code,original_restored=false,source=getd(value,'source',NULL),target=getd(value,'target',NULL),guard=guard}
  local since=env.run.wall()
  local phase=value.phase
  local waits={}
  -- a12-45 (Nano round 12 finding 4): the retries already spent on this journal are not given again by a restart. Python: give_up
  local spent=num(getd(value,M.GIVE_UP_RETRIES_FIELD,0))
  if spent==nil or spent~=math.floor(spent) or spent<0 or spent>#M.GIVE_UP_RETRY_WAITS then spent=0 end
  if phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING' then
    for i=spent+1,#M.GIVE_UP_RETRY_WAITS do waits[#waits+1]=M.GIVE_UP_RETRY_WAITS[i] end
  end
  local next_retry=nil
  if #waits>0 then next_retry=env.run.clock()+table.remove(waits,1) end
  local interrupted=phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING'
  local slow=false
  local function slow_next()  -- a12-65 B2: the slow phase after the bounded retries
    if not interrupted then return nil end
    if not slow then
      slow=true
      log(string.format('%s: the %d retries of ROLLBACK-GIVEN-UP are spent; the rollback is tried again every %d s (the journal is closed as soon as the kernel is proven on a channel); VPN-only guard kept, Auto off, your Start or Stop ends it at once',
        M.GIVE_UP_SLOW_CODE,#M.GIVE_UP_RETRY_WAITS,M.GIVE_UP_SLOW_EVERY))
    end
    return env.run.clock()+M.GIVE_UP_SLOW_EVERY
  end
  if next_retry==nil then next_retry=slow_next() end
  local next_live=env.run.clock()  -- a12-65 P0: the live-channel check runs at once, then every GIVE_UP_LIVE_EVERY s
  local released=nil
  while true do
    local pok=pcall(T.publish,env,released or merge(state,{recovery='owner-start-or-stop',retries_left=slow and 0 or #waits+(next_retry and 1 or 0),
      slow_retry=(slow and next_retry~=nil) and M.GIVE_UP_SLOW_EVERY or nil}))
    if not pok then ctl.write_json(env.run,T.paths(env).state,merge(released or state,{history_error='HISTORY-001',time=fwall(env)})) end
    if env.stop() then return 'stopped' end
    local jok,current=pcall(T.journal_read,env)
    if jok and (next(current)==nil or current.phase=='ROLLED-BACK') then M.give_up_recovered(env,'closed');return 'recovered' end  -- a12-68 (Nano a1268 X2)
    if not jok then current=nil end
    if not jok and released==nil and M.owner_request(env,since) then
      -- a12-45 (Nano round 12 finding 5): an unreadable journal no longer locks the owner out: the request does what Stop does (our
      -- guard goes, Auto stays off, the journal is kept for the operator, the process holds). Python: give_up
      pcall(env.run.fs.remove or os.remove,env.runtime..'/owner-recovery.json')
      -- a12-46 (Nano review of -45, X10): STOPPED only after a confirmed release; a failed unguard keeps ROLLBACK-GIVEN-UP published
      -- so the owner's next Start or Stop tries again. Python: give_up
      local gok,gerr=pcall(env.backend.unguard)
      if gok then
        released={state='STOPPED',reason=M.OWNER_RECOVERY_REASON,blockers=canon.array({'JOURNAL-INTEGRITY-FAILED'}),original_restored=false,
          source=getd(value,'source',NULL),target=getd(value,'target',NULL),guard='released'}
        log('ROLLBACK-OWNER-RECOVERY: owner request with an unreadable journal (JOURNAL-INTEGRITY-FAILED): our guard released'
          ..', Auto stays off, the journal is kept for the operator')
      else
        log('ROLLBACK-OWNER-RECOVERY-FAILED: unreadable journal, our guard could not be released ('..code_of(gerr)
          ..'); ROLLBACK-GIVEN-UP stays, the owner may try again')
      end
    end
    local request=current and M.owner_request(env,since) or nil
    if request then
      pcall(env.run.fs.remove or os.remove,env.runtime..'/owner-recovery.json')
      local rok,err=pcall(M.owner_release,env,current,request.source)
      if rok then return 'recovered' end
      log('ROLLBACK-OWNER-RECOVERY-FAILED: '..code_of(err))
    elseif current and next_retry and env.run.clock()>=next_retry and not maintenance_live(env) then
      if not slow then
        spent=spent+1;current[M.GIVE_UP_RETRIES_FIELD]=spent  -- a12-45: counted before the try (a12-65: the slow phase adds no count)
        pcall(T.journal_write,env,current)
      end
      local rok,err=pcall(M.rollback,env,current,'SUPERVISOR-RECOVERY')
      if rok then log('ROLLBACK-GIVE-UP-RETRY: rollback done; ROLLBACK-GIVEN-UP ended (Auto stays off)');M.give_up_recovered(env,'retry');return 'recovered' end
      log('ROLLBACK-GIVE-UP-RETRY: '..code_of(err)..(slow and (' (slow phase, next try in '..M.GIVE_UP_SLOW_EVERY..' s)') or ''))
      if #waits>0 then next_retry=env.run.clock()+table.remove(waits,1) else next_retry=slow_next() end
    end
    if current and not request and interrupted and env.run.clock()>=next_live and not maintenance_live(env) then
      next_live=env.run.clock()+M.GIVE_UP_LIVE_EVERY
      if M.live_rescue(env,current) then M.give_up_recovered(env,'rescue');return 'recovered' end  -- a12-65 P0: never a dead LAN while a channel is proven
    end
    -- a12-65 F3 (C5): the give-up guard keeps the lane tunnels of the configuration (paced, never raises). Python: give_up
    if released==nil and env.backend.guard_repair_paced then pcall(env.backend.guard_repair_paced) end
    for _=1,10 do
      if env.stop() or M.owner_request(env,since) then break end
      env.sleep(1)
    end
  end
end

return M
