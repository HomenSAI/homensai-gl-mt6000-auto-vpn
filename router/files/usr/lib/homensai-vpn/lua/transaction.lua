-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- transaction.lua: the guarded switch transaction of native_switch.py in Lua (2.0.0-lua-alpha2).
--
-- attempt(): ARMED -> APPLYING (reorder / apply / verify-diagnostic / verify-kernel) -> WAIT-CLIENT
-- (router probes confirm the destination) -> COMMITTED (-> HELD-ON-RESERVE for an owner click); any failure
-- -> rollback.rollback_counted(); ROLLBACK_FAILURE_LIMIT=2 ends in rollback.give_up(). Also finish_committed,
-- committed_recovery_decision, operator_return/handle_return, publish() (native-status.json + history).
--
-- Deviation from Python, by design of the single uloop process: the APPLYING steps run in this process
-- (Python forks `native_switch.py apply <tx>`); journal.pid therefore stays null and recovery never has a
-- child to kill. The journal fields and their order of writes are unchanged, so a crash at any step is
-- recovered by rollback.lua exactly like a dead Python child.
--
-- env: run (runner.lua or fakes: fs/wall/clock/fenced/lock/require_revision/sha256), backend (Linux port:
-- policy/order/diagnostic/attest_policy/reorder/apply/guard/unguard/devices/health/recovery_ready/
-- kernel_fingerprint/guard_exists/candidates/acceleration/use_process_bindings/probe/trace/
-- clear_native_options/write_lease), deps (modules not ported yet, optional: from_kernel, testing_profile,
-- resolve_pair, profile_identity, scoped_samples, diagnose, rtp_boot, rollback_recovery, activation_finalize,
-- validate_delegated), runtime, persist, stop() -> bool, sleep(seconds).
local canon=require('canon')
local journal=require('journal')
local ctl=require('auto_control')

local M={}
local NULL=canon.null
local isnone,num,finite=ctl.isnone,ctl.num,ctl.finite
local refuse,is_refused=ctl.refuse,ctl.is_refused
M.Refused=ctl.Refused
M.refuse=refuse

M.RETURN_CHECKS=6
M.ROLLBACK_FAILURE_LIMIT=2
M.TRANSACTION_SECONDS=120
M.RTP_TIMEOUT=45
M.POST_RTP_SECONDS=30
M.RTP_DISPATCH_RESERVE=M.RTP_TIMEOUT+M.POST_RTP_SECONDS
M.RETURN_PAUSE=10
M.VERIFY_VENDOR_WAIT=20
M.VERIFY_POLL=0.5  -- C-2 (a12-16): s between the verify diagnostics while only the vendor worker is busy (was 2; same budget)
M.POST_APPLY_RESERVE=10  -- review F-30 (06.11.2026): seconds of the transaction kept for the final diagnostic and attestation
-- a12-57 W1 (Python: native_switch.lane_budget): the budgets above are sized for the two pair tunnels. With lane tunnels above the
-- pair stock rtp2.sh runs a firewall reload per VPN tunnel and GL restarts the failed one meanwhile; every post-dispatch stage grows
-- by LANE_TUNNEL_SECONDS per lane tunnel (at most LANE_TUNNEL_CAP of them). Without lane tunnels: exactly the numbers above.
M.LANE_TUNNEL_SECONDS=10
M.LANE_TUNNEL_CAP=3
M.LANE_VERIFY_MAX=60
M.LANE_EXTRA_MAX=2*M.LANE_TUNNEL_CAP*M.LANE_TUNNEL_SECONDS+2*M.LANE_TUNNEL_CAP*M.LANE_TUNNEL_SECONDS
-- lane_budget(count) -> rtp timeout, quiet wait, verify wait, extra transaction seconds
function M.budget_of(env)
  local method=env.backend.lane_budget
  if type(method)=='function' then
    local ok,rtp,quiet,verify,extra=pcall(method)
    if ok and type(rtp)=='number' and type(quiet)=='number' and type(verify)=='number' and type(extra)=='number' then return rtp,quiet,verify,extra end
  end
  return M.lane_budget(0)
end
function M.lane_budget(count)
  local extra=M.LANE_TUNNEL_SECONDS*math.min(M.LANE_TUNNEL_CAP,math.max(0,count or 0))
  if extra==0 then return M.RTP_TIMEOUT,20,M.VERIFY_VENDOR_WAIT,0 end
  local verify=math.min(M.LANE_VERIFY_MAX,M.VERIFY_VENDOR_WAIT+2*extra)
  return M.RTP_TIMEOUT+extra,20+extra,verify,2*extra+(verify-M.VERIFY_VENDOR_WAIT)
end
M.VERIFY_TRANSIENT={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true}
M.RECOVERY_PHASES={ARMED=true,APPLYING=true,['WAIT-CLIENT']=true,RESTORING=true,['RELEASE-PENDING']=true}
M.PROOF_SCOPE='external-lan'
M.SCOPES={['external-lan']=true,['router-hosted-ipv4']=true,['router-probed-ipv4']=true}
M.APPLY_STAGES={reorder=true,apply=true,['rtp-dispatch']=true,['rtp-returned']=true,['verify-diagnostic']=true,['verify-kernel']=true,done=true}

------------------------------------------------------------------------------------------------------
-- small helpers (Python list/dict semantics over canon values)
------------------------------------------------------------------------------------------------------
function M.paths(env)
  return {journal=env.persist..'/native-transaction.json',state=env.runtime..'/native-status.json',
          cert=env.persist..'/native-certificate.json',attempts=env.persist..'/native-attempts.json',
          alarm=env.persist..'/native-journal-alarm.json',stop=env.persist..'/native-stop.json',
          confirm=env.runtime..'/native-confirm.json',status=env.runtime..'/status.json',
          return_request=env.runtime..'/native-return.json',return_result=env.runtime..'/native-return-result.json',
          lease=env.runtime..'/native-lease.json',progress=env.runtime..'/native-apply-progress.json',
          attempt_result=env.runtime..'/native-attempt-result.json',timing=env.runtime..'/pair-manual-timing.json'}
end
local function same_list(a,b)
  if isnone(a) or isnone(b) or type(a)~='table' or type(b)~='table' or #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end
M.same_list=same_list
local function copy_list(a) local out={};for i=1,#a do out[i]=a[i] end;return canon.array(out) end
M.copy_list=copy_list
local function index_of(list,x) for i=1,#list do if list[i]==x then return i end end;return nil end
local function order_is(env,order,hash)  -- backend.order()==(order,hash)
  local live,live_hash=env.backend.order()
  return same_list(live,order) and live_hash==hash
end
M.order_is=order_is
local function in_orders(order,...)  -- `order in (a,b,...)`, skipping None entries
  for _,candidate in ipairs({...}) do if not isnone(candidate) and same_list(order,candidate) then return true end end
  return false
end
M.in_orders=in_orders
function M.code_of(err)
  if is_refused(err) and ctl.code_ok(err.code) then return err.code end
  if is_refused(err) and type(err.code)=='string' and string.find(err.code,'^[A-Z0-9_-]+$') and #err.code<=96 then return err.code end
  return 'NATIVE-SYSTEM-001'
end
local code_of=M.code_of
local function wall(env) return env.run.wall() end
local function mono(env) return env.run.clock() end
local function fwall(env) return canon.float(wall(env)) end
local function getd(t,k,default) local v=t[k];if isnone(v) then return default end;return v end
M.getd=getd

------------------------------------------------------------------------------------------------------
-- journal
------------------------------------------------------------------------------------------------------
-- a12-71 OP-M2 (Opus review 22.11): the journal of a proven hold fallback that the flash refuses (full, read-only) is kept in RAM
-- (RAM_JOURNAL beside the runtime files, the code PAIR-STATE-FLASH-UNWRITABLE, as the session record: pair.save) instead of undoing the
-- proven move. journal_read prefers it for the SAME transaction while the flash still holds the HELD-ON-RESERVE record it ends; every
-- successful journal_write removes it; journal_read tries to put it on the flash at most every RAM_FLUSH_EVERY s. A reboot loses it
-- (the flash record is read again and ended the same way). Other readers of the file (monitor, setup, instant switch) see the flash record.
-- Python: native_switch.journal_ram_keep / journal_read
M.RAM_JOURNAL='native-transaction.ram.json'
M.RAM_STORAGE_CODE='PAIR-STATE-FLASH-UNWRITABLE'
M.RAM_FLUSH_EVERY=30
M.ram_flush_last=nil
local RAM_PHASES={['HELD-ON-RESERVE']=true,['ROLLED-BACK']=true}
function M.journal_read(env)
  local flash=journal.read({fs=env.run.fs,path=M.paths(env).journal,hash=env.run.sha256})
  if not (type(flash)=='table' and flash.phase=='HELD-ON-RESERVE') then return flash end
  local path=env.runtime..'/'..M.RAM_JOURNAL
  local rok,ram=pcall(function()
    local text=env.run.fs.read(path)
    if text==nil then return nil end
    return journal.parse(text,env.run.sha256)
  end)
  if not (rok and type(ram)=='table' and ram.tx==flash.tx and RAM_PHASES[ram.phase] and ram.hash==flash.hash) then return flash end
  local now=env.run.clock()
  if type(now)=='number' and (M.ram_flush_last==nil or M.ram_flush_last>now or now-M.ram_flush_last>=M.RAM_FLUSH_EVERY) then
    M.ram_flush_last=now
    local copy=canon.decode(canon.encode(ram))
    if pcall(M.journal_write,env,copy) then return copy end  -- the flash took it: the RAM copy is gone (journal_write)
  end
  return ram
end
-- the proven journal copy into RAM when its flash write failed with a storage error. -> true when kept (never raises)
function M.journal_ram_keep(env,value)
  local ok=pcall(function()
    local copy=canon.decode(canon.encode(value))
    journal.validate(copy,{template=copy,writer=true})
    env.run.fs.write_atomic(env.runtime..'/'..M.RAM_JOURNAL,journal.envelope(copy,env.run.sha256))
  end)
  return ok
end
-- journal_write(): the delegated records (vendor_profiles, pair_transition, restore_* steps) are checked by
-- deps.validate_delegated when a port exists, else by pair.policy.metadata for pair_transition; the writer then
-- pins the value as its own template (journal.lua rule: never invent a record Python did not validate).
function M.journal_write(env,value)
  if env.deps and env.deps.validate_delegated then env.deps.validate_delegated(value) end
  if not isnone(value.pair_transition) then
    local ok=pcall(require('pair').policy.metadata,value)
    if not ok then refuse('JOURNAL-INTEGRITY-FAILED') end
  end
  local written=journal.write({fs=env.run.fs,path=M.paths(env).journal,now=env.run.wall,hash=env.run.sha256,template=value},value)
  pcall(env.run.fs.remove or os.remove,env.runtime..'/'..M.RAM_JOURNAL)  -- OP-M2: the flash has the newest journal, a RAM copy is stale
  return written
end
function M.note_phase(env,value,phase) journal.note_phase(value,phase,wall(env)) end
function M.require_control_revision(env,expected) env.run.require_revision(expected,env.runtime) end
-- F-155-5 (fault matrix 09.11.2026): the stop latch was written after a transaction began. Only a stamp the wall clock has
-- passed is compared: no RTC, after a backward clock step a latch (floored at the owner's marker, T1) stands ahead of the
-- clock and aborted every failover CLIENT-STOP until the clock caught up. A Stop or give-up during the transaction still
-- rotates the control revision (require_control_revision, checked right before). Python: native_switch.stop_after.
function M.stop_after(env,stopped,started)
  local requested=canon.is_object(stopped) and num(stopped.requested) or 0
  return requested>=num(started) and (requested<=wall(env) or requested==math.huge)
end
function M.bind_policy_context(env,record)
  if env.backend.use_process_bindings then env.backend.use_process_bindings(getd(record,'process_bindings',nil)) end
end

------------------------------------------------------------------------------------------------------
-- deadline(): a number, a numeric string or an ISO-8601 time with an offset
------------------------------------------------------------------------------------------------------
local function days_from_civil(y,m,d)
  y=(m<=2) and y-1 or y
  local era=math.floor(y/400)
  local yoe=y-era*400
  local doy=math.floor((153*(m+(m>2 and -3 or 9))+2)/5)+d-1
  local doe=yoe*365+math.floor(yoe/4)-math.floor(yoe/100)+doy
  return era*146097+doe-719468
end
-- F-42: one grammar with native_switch.deadline. A numeric string is decimal only (Python float(): no hex, Lua's
-- tonumber('0x10') must not widen it); 'inf'/'nan' fall through to the ISO branch and are refused like Python's
-- non-finite result. The calendar date must exist (2026-02-30 is refused); the offset is +HH:MM, +HHMM or +HH
-- (Python writes +HHMM/+HH as +HH:MM before fromisoformat) and strictly below 24 h in total (+23:60 is refused,
-- +00:60 is one hour, as datetime.timezone has it).
local function decimal_text(value)
  return string.find(value,'^%s*[+-]?%d+%.?%d*%s*$')~=nil or string.find(value,'^%s*[+-]?%d*%.%d+%s*$')~=nil
      or string.find(value,'^%s*[+-]?%d+%.?%d*[eE][+-]?%d+%s*$')~=nil or string.find(value,'^%s*[+-]?%d*%.%d+[eE][+-]?%d+%s*$')~=nil
end
local function days_in_month(y,m)
  if m==2 then return ((y%4==0 and y%100~=0) or y%400==0) and 29 or 28 end
  if m==4 or m==6 or m==9 or m==11 then return 30 end
  return 31
end
M.days_in_month=days_in_month
function M.deadline(value)
  if isnone(value) or value=='' then return 0 end
  local result=num(value)
  if result==nil then
    if type(value)~='string' then refuse('BOUNDED-DEADLINE-REQUIRED') end
    result=decimal_text(value) and tonumber(value) or nil
    if result==nil then
      local text=string.gsub(value,'Z$','+00:00')
      text=string.gsub(text,'([+-]%d%d)(%d%d)$','%1:%2')  -- +HHMM -> +HH:MM
      text=string.gsub(text,'([+-]%d%d)$','%1:00')        -- +HH   -> +HH:00
      local y,mo,d,h,mi,s,frac,sign,oh,om=string.match(text,'^(%d%d%d%d)%-(%d%d)%-(%d%d)[T ](%d%d):(%d%d):?(%d?%d?)%.?(%d*)([+-])(%d%d):(%d%d)$')
      if not y then
        if string.match(text,'^%d%d%d%d%-%d%d%-%d%d[T ]%d%d:%d%d') then refuse('DEADLINE-TIMEZONE-REQUIRED') end
        refuse('BOUNDED-DEADLINE-REQUIRED')
      end
      y,mo,d,h,mi=tonumber(y),tonumber(mo),tonumber(d),tonumber(h),tonumber(mi)
      s=tonumber(s) or 0
      if y<1 or mo<1 or mo>12 or d<1 or d>days_in_month(y,mo) or h>23 or mi>59 or s>59 then refuse('BOUNDED-DEADLINE-REQUIRED') end
      local offset=(tonumber(oh)*3600+tonumber(om)*60)*(sign=='-' and -1 or 1)
      if math.abs(offset)>=86400 then refuse('BOUNDED-DEADLINE-REQUIRED') end  -- datetime.timezone: strictly below 24 h
      result=days_from_civil(y,mo,d)*86400+h*3600+mi*60+s-offset
      if frac~='' then result=result+tonumber('0.'..string.sub(frac,1,6)) end
    end
  end
  if result~=result or result==math.huge or result==-math.huge or result<0 then refuse('BOUNDED-DEADLINE-REQUIRED') end
  return result
end

------------------------------------------------------------------------------------------------------
-- progress files, lease, expiry
------------------------------------------------------------------------------------------------------
function M.progress_read(env,path,kind)
  local ok,record=pcall(ctl.read_json,env.run,path,nil)
  if not ok then refuse('NATIVE-PROGRESS-UNVERIFIED') end
  if record==nil then return canon.object({}) end
  local function stamp(v) local x=num(v);return x~=nil and finite(x) and x>=0 end
  local valid=canon.is_object(record)
  if valid and kind=='attempts' then
    local trial=record.trial
    local count=record.count
    valid=record['until']~=nil and count~=nil and record.trial~=nil and record.time~=nil
      and type(count)=='number' and count%1==0 and count>=0 and count<=3
      and stamp(record['until']) and stamp(record.time)
      and ((trial==NULL and count==0) or (type(trial)=='string' and #trial>=1 and #trial<=96 and string.find(trial,'^[A-Za-z0-9_:.%-]+$')~=nil))
  elseif valid and kind=='return' then
    valid=record.request~=nil and record.ok~=nil and record.code~=nil and record.time~=nil
      and stamp(record.request) and num(record.request)>0 and stamp(record.time)
      and type(record.ok)=='boolean' and ctl.code_ok(record.code)
  else valid=false end
  if not valid then refuse('NATIVE-PROGRESS-UNVERIFIED') end
  return record
end

function M.monotonic_lease(env,settings,until_,wall_,mono_)
  wall_=wall_ or wall(env);mono_=mono_ or mono(env)
  local trial=settings.native_trial
  if type(trial)~='string' or trial=='' or not (wall_<until_ and until_<=wall_+14400) then return 0,'BOUNDED-DEADLINE-REQUIRED' end
  local identity=canon.digest(canon.object({trial=trial,['until']=canon.float(until_)}))
  -- Python: digest({'trial':trial,'until':until}) where until is a float from deadline(); an integral until
  -- (e.g. from a JSON int) is encoded as an int there. Keep the Python text: float unless the source was an int.
  if until_%1==0 and env.lease_until_is_int then identity=canon.digest(canon.object({trial=trial,['until']=until_})) end
  local path=M.paths(env).lease
  local ok,record=pcall(ctl.read_json,env.run,path,nil)
  if not ok then return 0,'LEASE-INTEGRITY-FAILED' end
  if record~=nil then
    if not canon.is_object(record) then return 0,'LEASE-INTEGRITY-FAILED' end
    local data=record.data
    if not canon.is_object(data) or record.sha256~=canon.digest(data) then return 0,'LEASE-INTEGRITY-FAILED' end
    local end_,start=num(data.monotonic_until),num(data.monotonic_start)
    if not ctl.hex(data.identity,64) or not end_ or not start or not finite(end_) or not finite(start)
       or not (0<=start and start<=mono_) or not (start<=end_ and end_<=start+14400) then return 0,'LEASE-INTEGRITY-FAILED' end
    if data.identity==identity then return end_,nil end
  end
  local data=canon.object({identity=identity,monotonic_start=canon.float(mono_),monotonic_until=canon.float(mono_+until_-wall_)})
  local wok=pcall(ctl.write_json,env.run,path,canon.object({data=data,sha256=canon.digest(data)}))
  if not wok then return 0,'LEASE-STORAGE-FAILED' end
  return mono_+until_-wall_,nil
end

function M.transaction_expired(env,value,wall_,mono_)
  wall_=wall_ or wall(env);mono_=mono_ or mono(env)
  local md=value.monotonic_deadline
  return wall_>=num(value.deadline) or (not isnone(md) and mono_>=num(md))
end

------------------------------------------------------------------------------------------------------
-- diagnostics files (no command text, no stderr: codes and stages only)
------------------------------------------------------------------------------------------------------
function M.apply_progress(env,tx,stage)
  if not ctl.hex(tx,32) or not M.APPLY_STAGES[stage] then return end
  pcall(ctl.write_json,env.run,M.paths(env).progress,canon.object({tx=tx,stage=stage,time=fwall(env)}))
end
function M.record_attempt_failure(env,tx,stage,err,started)
  local elapsed=mono(env)-started
  local result=canon.object({tx=tx,stage=stage,code=code_of(err),error_type=is_refused(err) and 'Refused' or 'LuaError',
    time=fwall(env),elapsed_ms=canon.float(math.floor(math.max(0,elapsed)*10000+0.5)/10),error_at=canon.array({})})
  local ok,progress=pcall(ctl.read_json,env.run,M.paths(env).progress,canon.object({}))
  if ok and canon.is_object(progress) and progress.tx==tx and M.APPLY_STAGES[progress.stage] then
    local t=num(progress.time)
    if t and finite(t) and 0<=t and t<=num(result.time)+5 then result.worker_stage=progress.stage;result.worker_stage_time=progress.time end
  end
  pcall(ctl.write_json,env.run,M.paths(env).attempt_result,result)
  return result
end
function M.manual_stamp(env,name,request_id)
  pcall(function()
    local path=M.paths(env).timing
    local row=ctl.read_json(env.run,path,canon.object({}))
    if request_id~=nil and (not canon.is_object(row) or row.request_id~=request_id) then row=canon.object({request_id=request_id,stages=canon.array({})}) end
    if not canon.is_object(row) or not canon.is_array(row.stages) or #row.stages>=32 then return end
    row.stages[#row.stages+1]=canon.array({name,canon.float(math.floor(wall(env)*1000+0.5)/1000)})
    ctl.write_json(env.run,path,row)
  end)
end

------------------------------------------------------------------------------------------------------
-- pair event fields / publish
------------------------------------------------------------------------------------------------------
function M.transition_kind(source,target)
  local sp=getd(source,'protocol',nil) or string.match(source.id,'^([^:]*)')
  local tp=getd(target,'protocol',nil) or string.match(target.id,'^([^:]*)')
  if sp~=tp then return 'protocol' end
  if getd(source,'vendor_tunnel_id',nil)~=getd(target,'vendor_tunnel_id',nil) then return 'channel' end
  return 'server'
end

function M.pair_event_fields(value,opts)
  opts=opts or {}
  local policy=require('pair').policy
  local context=policy.metadata(value)
  if context==nil then return {} end
  local before,after
  if opts.restoring then
    before=getd(value,'restore_before_order',value.after)
    after=opts.restore_order or getd(value,'restored_order',getd(value,'restore_target_order',context.primary_order))
  else before,after=value.before,value.after end
  local destination=opts.outcome=='refused' and context.destination_role or policy.role(context,after)
  local result={before_policy_role=policy.role(context,before),destination_role=destination,destination_profile_id=value[destination],
    before_order=copy_list(before),after_order=copy_list(after),session_order=copy_list(context.session_order),
    route_changed=(not same_list(before,after)) and opts.outcome~='refused',transition_completed=opts.completed==true,
    activation_reapply=value.activation_reapply==true and not opts.restoring,transition_metadata_present=true}
  -- a12-13 CR-01-T1: a restore with restore_before_verified=false must not fall back to kernel_before_verified (Python twin)
  local verified
  if opts.restoring then verified=value.restore_before_verified else verified=value.kernel_before_verified end
  if verified==true then
    local origin=policy.role(context,before)
    result.from_role=origin;result.from_profile_id=value[origin]
    local profiles=getd(value,'vendor_profiles',canon.object({}))
    if origin~=destination and not isnone(profiles[origin]) and not isnone(profiles[destination]) then
      result.transition_kind=M.transition_kind(profiles[origin],profiles[destination])
    end
  end
  if opts.restoring and not isnone(value.restored_order) then result.restored_order=copy_list(value.restored_order) end
  if opts.outcome~=nil then result.transition_outcome=opts.outcome end
  return result
end

-- dict(a,**b): a shallow merge as a canon object
function M.merge(...)
  local out=canon.object({})
  for _,t in ipairs({...}) do if t then for k,v in pairs(t) do out[k]=v end end end
  return out
end
local merge=M.merge

-- native_switch.publish(value): history record first, then native-status.json; HISTORY-001 blocks the status.
function M.publish(env,value)
  value=merge(value);value.time=fwall(env)
  local now=num(value.time)
  if getd(value,'proof_scope',M.PROOF_SCOPE)=='router-probed-ipv4' or value.mode=='continuous-pair' then
    value.mode='continuous-pair';value.transition_metadata_present=true
    if value.route_changed==nil then value.route_changed=false end
    local kernel=value.kernel_proof;value.kernel_proof=nil
    if env.deps and env.deps.from_kernel then
      value.channel_path=env.deps.from_kernel(kernel,value.source,value.target,now)
      local transitioning={BLOCKED=true,ARMED=true,APPLYING=true,['WAIT-CLIENT']=true,RESTORING=true}
      if transitioning[value.state] or (not isnone(value.blockers) and #value.blockers>0) then
        value.channel_path=env.deps.from_kernel(NULL,value.source,value.target,now)
        value.channel_path.transitioning=value.state=='ARMED' or value.state=='APPLYING' or value.state=='WAIT-CLIENT' or value.state=='RESTORING'
      end
      if not value.channel_path.confirmed then
        value.kernel_policy_verified=false
        if value.kernel_policy_verified~=true then value.readiness_verified=false end
      end
    end
  end
  value.latency=nil;value.website_response=nil
  local history=require('history')
  local role,identifier=history.transition_destination(value)
  if identifier and env.deps and env.deps.capture_latency then
    pcall(function()
      local current=M.journal_read(env)
      if current.source==value.source and current.target==value.target then
        local snapshot=ctl.read_json_safe(env.run,M.paths(env).status,canon.object({}))
        local binding=getd(getd(current,'vendor_profiles',canon.object({})),role,nil)
        local latency=env.deps.capture_latency(value,snapshot,binding,now)
        if latency~=nil then value.latency=latency end
        if env.deps.capture_website then
          local response=env.deps.capture_website(value,snapshot,binding,now)
          if response~=nil then value.website_response=response end
        end
      end
    end)
  end
  for k,v in pairs(ctl.action_context(env,now)) do value[k]=v end
  if value.reason=='PAIR-STOPPED' and value.control_action=='stop' and value.transition_source==nil then
    value.transition_source=getd(value,'control_source','unknown')
  end
  if value.manual==true or value.reason=='OPERATOR-MANUAL' or value.reason=='OPERATOR-RETURN' then
    if value.transition_source==nil then value.transition_source=ctl.manual_action_source(env,value,now) end
  elseif value.trial==true or value.reason=='OPERATOR-TRIAL' or value.reason=='TRIAL-PASSED' then
    if value.transition_source==nil then value.transition_source='test' end
  elseif value.reason=='SOURCE-FAILED' or value.reason=='PRIMARY-STABLY-RECOVERED' or value.reason=='RESERVE-FAILED-PRIMARY-VERIFIED' then
    local tested=value.reason=='SOURCE-FAILED' and value.source or value.target
    local testing=env.deps and env.deps.testing_profile and not isnone(tested) and env.deps.testing_profile(tested)
    if value.transition_source==nil then value.transition_source=testing and 'test' or 'automatic' end
  end
  if value.proof_scope==nil then value.proof_scope=M.PROOF_SCOPE end
  if value.proof_scope=='router-probed-ipv4' then
    if value.mode==nil then value.mode='continuous-pair' end
    value.external_lan_verified=false
  end
  local ok,err=pcall(function() history.new(env,env.persist,10000):record(value) end)
  if not ok then
    ctl.write_json(env.run,M.paths(env).state,canon.object({state='BLOCKED',blockers=canon.array({'HISTORY-001'})}))
    refuse('HISTORY-001')
  end
  if canon.is_object(value.channel_path) then
    -- the last LAN DNS follow of this process (dns_mark.lua), status only: not part of the history record
    local dns=require('dns_mark').view()
    if dns~=nil then value.channel_path=merge(value.channel_path,{dns_mark=dns}) end
  end
  ctl.write_json(env.run,M.paths(env).state,value)
end

------------------------------------------------------------------------------------------------------
-- selection proofs
------------------------------------------------------------------------------------------------------
-- The gate of a move onto a channel (review 04.11.2026, findings 1, 2; the reasons: native_switch.key_unaccepted).
function M.key_unaccepted(env,...)
  local check=env.backend.key_unaccepted
  if not check then return nil end
  local profiles={}
  for i=1,select('#',...) do
    local identifier=select(i,...)
    if type(identifier)=='string' then profiles[#profiles+1]=identifier end
  end
  return check(profiles)
end
-- The rule of a Start (owner 05.11.2026; the reasons: native_switch.carrying_unaccepted): only the channel the live policy order
-- names must be clean, an order that proves no role counts both channels.
function M.carrying_unaccepted(env,selection)
  local policy=require('pair').policy
  local ok,carrying=pcall(function()
    local order=env.backend.order()
    return selection[policy.role(policy.proof(selection),order)].id
  end)
  if ok then return M.key_unaccepted(env,carrying) end
  return M.key_unaccepted(env,selection.source and selection.source.id,selection.target and selection.target.id)
end

-- leave_source (a12-57 W1c; only a switch AWAY from the source, with or without lanes): GL restarting the failed
-- source during the switch changes only its generation and kernel binding - that alone is not a changed profile.
-- fctx (a12-66, optional): the no-wait context of apply_steps; GL-busy blockers alone do not refuse a no-wait pair switch (nowait_gate).
function M.assert_selection(env,selection,leave_source,fctx)
  env.backend.leave_source=leave_source==true
  local dok,blockers,current=pcall(env.backend.diagnostic)
  env.backend.leave_source=false
  if not dok then error(blockers,0) end
  if #blockers>0 then M.nowait_gate(env,fctx,blockers,current) end
  local identity=selection.vendor_identity
  if not ctl.hex(identity,64) or not current
     or (current.vendor_identity~=identity and not (leave_source==true and env.backend.source_restarted_only(current,selection)))
     or getd(current,'proof_scope','external-lan')~=getd(selection,'proof_scope','external-lan')
     or current.hash~=selection.hash or current.source.id~=selection.source.id or current.target.id~=selection.target.id then
    refuse('PROFILE-IDENTITY-CHANGED')
  end
  return current
end

local function vendor_profiles_of(selection)
  local out=canon.object({})
  for _,role in ipairs({'source','target'}) do
    local row=canon.object({})
    for _,key in ipairs({'id','protocol','interface','vendor_tunnel_id','vendor_generation'}) do
      local v=selection[role][key];row[key]=v==nil and NULL or v
    end
    out[role]=row
  end
  return out
end

------------------------------------------------------------------------------------------------------
-- a12-66: the pair switch without waiting for GL (private/fix-a1266/SWITCH-FIX.ru.md; pure rules: switch_nowait.lua)
------------------------------------------------------------------------------------------------------
-- The pair's two ROUTE_POLICY jumps are written directly (backend.apply -> apply_fast, the lane layout too) after the UCI order is
-- committed; the proof is the kernel attestation of the destination + the live probe of WAIT-CLIENT, never "GL's worker went quiet".
-- Off (setting switch_nowait '0', fast_switch '0', not the MT3000, a kernel repair, a graph the direct write cannot plan): every step
-- exactly as before. Python: native_switch.nowait_on / nowait_gate / fast_watch.
M.NOWAIT_CODE='PAIR-FAST-SWITCH-NOWAIT'
M.NOWAIT_BUSY_CODE='PAIR-FAST-VENDOR-BUSY-IGNORED'
M.NOWAIT_FALLBACK_CODE='PAIR-FAST-FALLBACK'
M.REASSERT_CODE='PAIR-FAST-REASSERT'
M.REASSERT_LIMIT_CODE='PAIR-FAST-REASSERT-LIMIT'
M.VERIFY_REASSERT_BOUND=(require('switch_nowait').REASSERT_LIMIT+1)*require('switch_nowait').REASSERT_SPACING  -- 8 s: the verify retry bound
local function flog(text) pcall(function() require('durable').log(text) end) end
-- nowait_on(env, value) -> the setting, fast_switch and a plannable live graph (read-only; a backend without the methods: false)
function M.nowait_on(env,value)
  local B=env.backend
  if isnone(value.pair_transition) or value.activation_reapply==true then return false end
  if type(B.switch_nowait_enabled)~='function' or type(B.fast_ready)~='function' or type(B.fast_switch_enabled)~='function' then return false end
  local setting=B.switch_nowait_enabled()==true
  local fast=setting and B.fast_switch_enabled()==true
  local ready,why=false,nil
  if fast then ready,why=B.fast_ready(true);ready=ready==true end
  local on=require('switch_nowait').active({pair=true,reapply=false,setting=setting,fast=fast,ready=ready})
  if setting and fast and not ready then
    flog(string.format('%s: the direct kernel write cannot take this switch (%s); GL rebuild with its waits as before',M.NOWAIT_FALLBACK_CODE,tostring(why or '-')))
  end
  M.fast_decision(env,value,setting,fast,ready,why,on)
  return on
end
-- a12-68 (OVPN-FAST-FIX F2; MT3000 21-22.11: no PAIR-FAST-* code was seen because the stand read only the events, the decision lives in
-- the durable log; switch_nowait off or fast_switch off left no trace at all): every pair switch writes its decision to RAM
-- (FAST_DECISION: on, setting, fast, ready, reason = FAST-NOWAIT-OFF | FAST-SWITCH-OFF | the fast_ready code | READY). Never raises.
-- Python: native_switch.fast_decision
M.FAST_DECISION='pair-fast.json'
function M.fast_decision(env,value,setting,fast,ready,why,on)
  pcall(function()
    local reason=(not setting and 'FAST-NOWAIT-OFF') or (not fast and 'FAST-SWITCH-OFF') or (not ready and tostring(why or 'FAST-PATH-UNVERIFIED')) or 'READY'
    env.run.fs.write_atomic(env.runtime..'/'..M.FAST_DECISION,canon.encode(canon.object({time=canon.float(env.run.wall()),tx=getd(value,'tx',NULL),
      on=on==true,setting=setting==true,fast=fast==true,ready=ready==true,reason=reason})))
  end)
end
-- nowait_gate(env, fctx, blockers, current): refuses blockers[1] unless this is a no-wait switch and they only say "GL busy" (one line per
-- transaction). fctx nil = the old rule.
function M.nowait_gate(env,fctx,blockers,current)
  if not (type(fctx)=='table' and fctx.nowait==true and require('switch_nowait').gate(blockers,current~=nil)=='tolerated') then refuse(blockers[1]) end
  if not fctx.busy_logged then
    fctx.busy_logged=true
    flog(string.format('%s: GL busy (%s) - the pair switch does not wait; proof by kernel attestation and live probe',M.NOWAIT_BUSY_CODE,table.concat(blockers,',')))
  end
end
-- fast_watch(env, fctx, revision, value) -> 'none' | 'wait' | 'reasserted'; refuses PAIR-FAST-REASSERT-LIMIT. Only after the direct write:
-- the kernel left the committed UCI order (GL rebuilt from an order it read before our commit) -> the pair's jumps are written again,
-- fenced, at most switch_nowait.REASSERT_LIMIT times, never sooner than REASSERT_SPACING apart. A changed UCI order is not ours to
-- re-assert: 'none' (the order checks refuse EXTERNAL-POLICY-CHANGE as before).
function M.fast_watch(env,fctx,revision,value)
  if not (type(fctx)=='table' and fctx.fast==true) or type(env.backend.fast_drift)~='function' or type(env.backend.fast_reassert)~='function' then return 'none' end
  if not order_is(env,value.after,value.hash) then return 'none' end
  local sw=require('switch_nowait')
  local action,state=sw.reassert(fctx.reassert,{drift=env.backend.fast_drift(true),now=mono(env)})
  if action=='limit' then
    flog(string.format('%s: GL rewrote the pair rule %d times during the switch; the switch is undone the normal way',M.REASSERT_LIMIT_CODE,sw.REASSERT_LIMIT))
    refuse(M.REASSERT_LIMIT_CODE)
  end
  if action~='reassert' then return action end
  fctx.reassert=state
  env.run.fenced(revision,function()
    -- Codex R1 (high): the first direct write may have changed nothing (GL had already built the new order), so rtp_dispatched can still
    -- be false; a later failure would then undo only UCI and leave the kernel on the destination. Journaled before the write, as write_command.
    if value.rtp_dispatched~=true then value.rtp_dispatched=true;M.journal_write(env,value) end
    env.backend.fast_reassert(nil,true)
  end)
  flog(string.format('%s: GL rewrote the pair rule during the switch; written again (%d of %d)',M.REASSERT_CODE,state.count,sw.REASSERT_LIMIT))
  return 'reasserted'
end

------------------------------------------------------------------------------------------------------
-- the APPLYING steps (native_switch.child, in-process)
------------------------------------------------------------------------------------------------------
-- returns fctx (a12-66): {nowait=, fast=, reassert=} - nowait: this switch may skip GL's waits; fast: the direct write was used
function M.apply_steps(env,value,selection,tx)
  local revision=value.control_revision
  if M.transaction_expired(env,value) then refuse('TRANSACTION-EXPIRED') end
  M.require_control_revision(env,revision)
  local fctx={nowait=false,fast=false,reassert=nil,written_at=nil}
  if not isnone(value.pair_transition) then
    local nok,on=pcall(M.nowait_on,env,value)
    fctx.nowait=nok and on==true
  end
  local blockers,current=env.backend.diagnostic()
  if #blockers>0 then M.nowait_gate(env,fctx,blockers,current) end
  if not current or isnone(value.vendor_identity) or current.vendor_identity~=value.vendor_identity then refuse('PROFILE-IDENTITY-CHANGED') end
  if canon.encode(getd(current,'process_bindings',NULL))~=canon.encode(getd(value,'process_bindings',NULL)) then refuse('POLICY-IDENTITY-CHANGED') end
  M.bind_policy_context(env,value)
  if not order_is(env,value.before,value.hash) then refuse('POLICY-GENERATION-CHANGED') end
  local pair=not isnone(value.pair_transition)
  if pair then
    local proof=env.backend.attest_policy(current)
    if not (proof.verified==true or proof.repairable_missing==true) or proof.kernel_fingerprint~=value.kernel_before_fingerprint then
      refuse('KERNEL-POLICY-UNVERIFIED')
    end
    if env.deps and env.deps.rtp_boot then env.deps.rtp_boot.prepare(revision) end
  end
  M.require_control_revision(env,revision)
  env.backend.guard(nil,revision)
  local _,_,verify_wait,lane_extra=M.budget_of(env)
  local pair_t=getd(value,'pair_transition',NULL)
  local leave=not isnone(pair_t) and pair_t.destination_role=='target'  -- a12-57 W1c
  local function before_write()
    M.require_control_revision(env,revision)
    M.assert_selection(env,current,leave,fctx)
    M.require_control_revision(env,revision)
    if M.transaction_expired(env,value) then refuse('TRANSACTION-EXPIRED') end
    if pair and env.backend.kernel_fingerprint()~=value.kernel_before_fingerprint then refuse('KERNEL-POLICY-UNVERIFIED') end
  end
  -- write(kind): kind is 'uci' (reorder/commit/sync), 'kernel' (iptables-restore or rtp2) - the backend runs the
  -- actual command inside run.fenced(revision).
  local function write_command(kind,fn,detail)
    before_write()
    if kind=='rtp' then
      local md=value.monotonic_deadline
      if isnone(md) or num(md)-mono(env)<M.RTP_DISPATCH_RESERVE+lane_extra then refuse('TRANSACTION-EXPIRED') end
      if env.deps and env.deps.rtp_boot then env.deps.rtp_boot.ready() end
    end
    if pair then
      -- C-3 (a12-16): the journal is written when a flag turns true; one more UCI command of the same kind would
      -- write the very same journal again (a flash write inside the LAN blackout). Python: native_switch.child.
      local flag=(kind=='rtp' or kind=='kernel') and 'rtp_dispatched' or 'forward_policy_touched'
      if value[flag]~=true then value[flag]=true;M.journal_write(env,value) end
    end
    if kind=='rtp' then M.apply_progress(env,tx,'rtp-dispatch') end
    local result=env.run.fenced(revision,fn)
    -- a command dispatched under the lock is awaited outside it (Python forward_dispatch)
    if type(result)=='function' then result=result() end
    if kind=='rtp' then M.apply_progress(env,tx,'rtp-returned') end
    return result
  end
  M.apply_progress(env,tx,'reorder')
  env.backend.reorder(value.after,nil,write_command)
  M.apply_progress(env,tx,'apply')
  local apply_started=mono(env)
  env.backend.fast_lanes=fctx.nowait==true  -- a12-66: only this apply() may take the direct write of the lane layout
  local aok,aerr=pcall(env.backend.apply,write_command)
  env.backend.fast_lanes=false
  if not aok then error(aerr,0) end
  local fast_path=env.backend.fast_path
  fctx.fast=fctx.nowait==true and type(fast_path)=='table' and fast_path.used==true
  fctx.written_at=mono(env)
  if fctx.nowait and not fctx.fast then
    flog(string.format('%s: the direct kernel write was not taken (%s); GL rebuild with its waits as before',M.NOWAIT_FALLBACK_CODE,
      tostring(type(fast_path)=='table' and fast_path.reason or '-')))
  end
  if pair then
    M.apply_progress(env,tx,'verify-diagnostic')
    local function verify_diagnostic()
      env.backend.leave_source=leave
      local vok,b,c=pcall(env.backend.diagnostic)
      env.backend.leave_source=false
      if not vok then error(b,0) end
      return b,c
    end
    blockers,current=verify_diagnostic()
    if fctx.fast then
      -- a12-66: the direct write is proven by the kernel below, not by GL going quiet (no transient wait)
      if #blockers>0 then M.nowait_gate(env,fctx,blockers,current) end
    else
      -- review F-30 (06.11.2026): the transient wait ends inside the journal's monotonic deadline, leaving
      -- POST_APPLY_RESERVE for the final diagnostic and attestation (native_switch.stage_budget)
      local md=value.monotonic_deadline
      local budget=verify_wait
      if not isnone(md) and finite(md) then budget=math.max(0,math.min(budget,num(md)-M.POST_APPLY_RESERVE-mono(env))) end
      local waited_until=mono(env)+budget
      local function transient(list)
        if #list==0 then return false end
        for _,b in ipairs(list) do if not M.VERIFY_TRANSIENT[b] then return false end end
        return true
      end
      while transient(blockers) and mono(env)<waited_until do env.sleep(M.VERIFY_POLL);blockers,current=verify_diagnostic() end
      if #blockers>0 then refuse(blockers[1]) end
    end
    M.apply_progress(env,tx,'verify-kernel')
    local destination=value.pair_transition.destination_role
    local proof=env.backend.attest_policy(current)
    -- a12-66 (formal model NO-GIVE-UP): GL's stale rebuilds may land again right after a re-assert; while fast_watch re-asserts or waits for
    -- its spacing, the proof is retried inside a short bound (VERIFY_REASSERT_BOUND) - then refused as before
    local bound_until=mono(env)+M.VERIFY_REASSERT_BOUND
    while (proof.verified~=true or proof.role~=destination) and fctx.fast and mono(env)<bound_until and not M.transaction_expired(env,value) do
      local watch=M.fast_watch(env,fctx,revision,value)
      if watch=='none' then break end
      if watch=='wait' then env.sleep(M.VERIFY_POLL) end
      proof=env.backend.attest_policy(current)
    end
    if proof.verified~=true or proof.role~=destination then refuse('KERNEL-POLICY-UNVERIFIED') end
    if fctx.fast then
      flog(string.format('%s: pair %s -> %s written directly to the kernel in %.1f s (swap %s ms, lanes %s); GL not awaited, kernel attested',
        M.NOWAIT_CODE,tostring(value.source),tostring(value[destination] or destination),mono(env)-apply_started,
        tostring(fast_path.swap_ms or 0),tostring(fast_path.lanes or 0)))
    end
  end
  M.apply_progress(env,tx,'done')
  return fctx
end

------------------------------------------------------------------------------------------------------
-- attempt()
------------------------------------------------------------------------------------------------------
-- opts: probe_evidence, control_revision, manual_request_id, request_source, pair_destination,
-- pair_session_order, on_dispatch, pair_reapply, pair_return
-- a12-40: settings of the pair_return late recheck - fresh policy settings, with the rescue marker when the decider used the short
-- check (rescue / priority return). Python: native_switch._return_check_settings
function M.return_check_settings(env,rescue)
  local settings=env.backend.policy().settings
  if rescue==true then return require('pair').rescue_settings(settings) end
  return settings
end
-- a12-65 B1 (private/fix-a1265/B-DIAG.ru.md B1b): a CONFIRMED return to the primary (pair_return) closes the journal: ROLLED-BACK with
-- restored_order = the return's order (the primary's), never COMMITTED. A COMMITTED journal whose destination is the primary was read
-- after a power cut as a held reserve (RESTART-INTERRUPTED-RESERVE-HOLD), the fast boot did not start the pair tunnels (own_boot_start
-- JOURNAL) and the boot cleanup waited for the reserve without end (PAIR-CLEANUP-WAIT RESERVE-NOT-CONNECTED, LAN dead 15+ min).
-- P.current_role of the closed journal is still 'source'. Python: native_switch.settle_return
function M.settle_return(value,reason,at)
  value.phase='ROLLED-BACK';value.reason=reason or 'PRIMARY-STABLY-RECOVERED'
  value.restored_order=copy_list(value.after)
  if at~=nil then value.finished=at elseif not isnone(value.confirmed) then value.finished=value.confirmed end
  return value
end
function M.attempt(env,selection,until_,trial,opts)
  opts=opts or {}
  local policy=require('pair').policy
  local rollback=require('rollback')
  M.PROOF_SCOPE=getd(selection,'proof_scope','external-lan')
  local scope=M.PROOF_SCOPE
  local manual_request_id,pair_destination,pair_session_order=opts.manual_request_id,opts.pair_destination,opts.pair_session_order
  local pair_reapply,pair_return=opts.pair_reapply==true,opts.pair_return==true
  if manual_request_id~=nil and (trial or not ctl.hex(manual_request_id,32)) then refuse('MANUAL-REQUEST-INVALID') end
  if pair_reapply and (manual_request_id~=nil or pair_destination==nil) then refuse('MANUAL-REQUEST-INVALID') end
  if pair_return and (manual_request_id~=nil or pair_destination~='source' or pair_reapply) then refuse('MANUAL-REQUEST-INVALID') end
  -- a12-40 (Nano round 9, attempt-pair-return-full-stable): the late recheck of a return uses the decider's short check (rescue/priority)
  local pair_rescue_check=opts.pair_rescue_check==true
  if pair_rescue_check and not pair_return then refuse('MANUAL-REQUEST-INVALID') end
  if pair_destination~=nil and ((manual_request_id==nil and not pair_reapply and not pair_return)
     or (pair_destination~='source' and pair_destination~='target') or scope~='router-probed-ipv4') then refuse('MANUAL-REQUEST-INVALID') end
  if pair_session_order~=nil and (trial or scope~='router-probed-ipv4') then refuse('MANUAL-REQUEST-INVALID') end
  if not pair_reapply then  -- a repair of the rules of the carrying channel moves nothing
    local pinned=M.key_unaccepted(env,selection[pair_destination or 'target'].id)
    if pinned then refuse(pinned) end
  end
  local control_revision=opts.control_revision or ctl.current_revision(env)
  M.bind_policy_context(env,selection)
  M.require_control_revision(env,control_revision)
  M.assert_selection(env,selection)
  local transition_source=manual_request_id~=nil and ctl.normalize_request_source(opts.request_source) or (trial and 'test' or 'automatic')
  local cause=trial and 'OPERATOR-TRIAL' or (opts.probe_evidence and opts.probe_evidence.source_streak_met==true and 'SOURCE-FAILED' or 'SOURCE-HEALTH-UNKNOWN')
  if manual_request_id~=nil then cause='OPERATOR-MANUAL' end
  if pair_reapply then cause='KERNEL-POLICY-UNVERIFIED' end
  if pair_return then cause='PRIMARY-STABLY-RECOVERED' end

  local before=copy_list(selection.order);local after=copy_list(before)
  local i,j=index_of(after,selection.source_rule),index_of(after,selection.target_rule)
  if not i or not j then refuse('POLICY-IDENTITY-CHANGED') end
  if pair_destination==nil and ((i>j and selection.direction=='first') or (i<j and selection.direction=='last')) then refuse('SOURCE-ORDER-MISMATCH') end
  local pair_context,kernel_before=nil,nil
  local destination=pair_destination or 'target'
  if pair_session_order~=nil then
    local ok,ctx,desired=pcall(function()
      local ctx=policy.transition(selection,pair_session_order,destination)
      return ctx,policy.desired_order(ctx,before,destination)
    end)
    if not ok then refuse('POLICY-IDENTITY-CHANGED') end
    pair_context=ctx;after=copy_list(desired)
  elseif pair_destination~=nil then refuse('MANUAL-REQUEST-INVALID') end
  if pair_reapply and not same_list(after,before) then refuse('POLICY-IDENTITY-CHANGED') end
  if pair_context~=nil then
    kernel_before=env.backend.attest_policy(selection)
    local fingerprint=kernel_before.kernel_fingerprint
    if not (kernel_before.verified==true or kernel_before.repairable_missing==true) or not ctl.hex(fingerprint,64) then refuse('KERNEL-POLICY-UNVERIFIED') end
    if pair_return and (kernel_before.verified~=true or kernel_before.role~='target'
                        or env.backend.recovery_ready(selection.source.id,M.return_check_settings(env,pair_rescue_check))~=true) then refuse('SOURCE-NOT-HEALTHY') end
    if env.deps and env.deps.rtp_boot then env.deps.rtp_boot.assess();env.deps.rtp_boot.prepare(control_revision) end
  end
  if trial then
    M.require_control_revision(env,control_revision)
    local baseline=env.backend.policy().settings.native_baseline_exit
    if isnone(baseline) or baseline=='' or env.backend.trace(selection.source)~=baseline then refuse('LAN-BASELINE-NOT-SOURCE') end
    M.require_control_revision(env,control_revision)
    if env.backend.trace(selection.target)==baseline then refuse('RESERVE-EXIT-NOT-DISTINCT') end
    M.require_control_revision(env,control_revision)
  end
  M.assert_selection(env,selection)
  M.require_control_revision(env,control_revision)
  if pair_context==nil then after[i],after[j]=after[j],after[i] end
  local tx=ctl.uuid_hex()
  local wall_,mono_=wall(env),mono(env)
  local settings=env.backend.policy().settings
  local lease_end,lease_error=M.monotonic_lease(env,settings,until_,wall_,mono_)
  if lease_error then refuse(lease_error) end
  local _,_,_,lane_extra=M.budget_of(env)  -- a12-57 W1: 0 without lane tunnels above the pair
  local leave=pair_context~=nil and destination=='target' and not pair_return and not pair_reapply  -- W1c
  local value=canon.object({tx=tx,phase='ARMED',before=before,after=after,hash=selection.hash,
    source=selection.source.id,target=selection.target.id,
    deadline=canon.float(math.min(until_,wall_+M.TRANSACTION_SECONDS+lane_extra)),monotonic_deadline=canon.float(math.min(lease_end,mono_+M.TRANSACTION_SECONDS+lane_extra)),
    lease_monotonic_until=canon.float(lease_end),trial=trial and true or false,trial_nonce=getd(settings,'native_trial',NULL),
    pid=NULL,started=fwall(env),vendor_identity=selection.vendor_identity,process_bindings=getd(selection,'process_bindings',NULL),
    proof_scope=scope,control_revision=control_revision,vendor_profiles=vendor_profiles_of(selection)})
  if manual_request_id~=nil then value.manual_request_id=manual_request_id end
  if pair_context~=nil then
    value.pair_transition=pair_context
    value.kernel_before_fingerprint=kernel_before.kernel_fingerprint;value.kernel_before_verified=kernel_before.verified==true
    value.forward_policy_touched=false;value.rtp_dispatched=false
  end
  value.transition_source=transition_source
  if pair_reapply then value.activation_reapply=true end

  local function publish_transition(row)
    if pair_context~=nil then
      row=merge(M.pair_event_fields(value),row)
      if row.from_role==nil then row.transition_kind=nil end
    end
    row=merge(row);row.transition_source=transition_source
    if pair_context~=nil then row.destination_role=destination;row.destination_profile_id=selection[destination].id end
    M.publish(env,row)
  end
  local kernel=nil
  local fctx=nil  -- a12-66: the no-wait context returned by apply_steps
  -- the destination's kernel proof; after the direct write a drift back to the old order is written again (fast_watch) and re-proven
  -- returns proof, watch ('none' | 'wait' | 'reasserted'): 'wait' = GL drifted again inside the re-assert spacing (Codex R4: the
  -- confirmation then waits for the next pass instead of refusing KERNEL-POLICY-UNVERIFIED with re-asserts left)
  local function attest_destination()
    local proof=env.backend.attest_policy(merge(selection,{order=copy_list(after)}))
    local watch='none'
    if proof.verified~=true or proof.role~=destination then
      watch=M.fast_watch(env,fctx,control_revision,value)
      if watch=='reasserted' then proof=env.backend.attest_policy(merge(selection,{order=copy_list(after)})) end
    end
    return proof,watch
  end
  local function publish_committed(row)
    if pair_context~=nil then
      row=merge(M.pair_event_fields(value,{completed=true,outcome=pair_reapply and 'policy-verified' or 'committed'}),row)
      row.readiness_verified=true;row.kernel_policy_verified=true;row.kernel_proof=kernel
    end
    local ok=pcall(publish_transition,row)
    if not ok then ctl.write_json(env.run,M.paths(env).state,merge(row,{time=fwall(env),history_error='HISTORY-001'})) end
  end
  local kind=M.transition_kind(selection.source,selection.target)
  publish_transition({state='ARMED',source=value.source,target=value.target,trial=trial and true or false,reason=cause,
    phase_evidence=getd(value,'phase_evidence',canon.array({})),probe_evidence=opts.probe_evidence or NULL,transition_kind=kind})
  M.require_control_revision(env,control_revision)
  M.journal_write(env,value)
  -- The fenced dispatch of Python (Popen of the apply child under the lock) is here the charge of the budget.
  local dok,derr=pcall(function()
    M.require_control_revision(env,control_revision)
    env.run.lock(function()
      M.require_control_revision(env,control_revision)
      if opts.on_dispatch then opts.on_dispatch() end
    end,env.runtime)
  end)
  if not dok then
    value.failure_detail=M.record_attempt_failure(env,tx,'dispatch',derr,mono_)
    value.phase='ROLLED-BACK';value.reason='FAILED-BEFORE-APPLY';value.finished=fwall(env)
    if pair_context~=nil then value.restored_order=copy_list(before) end
    M.journal_write(env,value)
    if pair_context~=nil then
      value.restore_before_order=copy_list(before);value.restore_before_verified=false
      publish_transition(merge(M.pair_event_fields(value,{completed=true,outcome='refused',restoring=true}),
        {state='ROLLED-BACK',reason='TRANSACTION-FAILED',source=value.source,target=value.target,blockers=canon.array({code_of(derr)})}))
    end
    error(derr,0)
  end
  value.phase='APPLYING'
  local released,stage=false,'arming'
  local settled=false  -- a12-65 B1: the confirmed return already closed the journal (ROLLED-BACK on the primary)
  local ok,err=pcall(function()
    publish_transition({state='APPLYING',source=value.source,target=value.target,trial=trial and true or false,reason=cause,
      phase_evidence=getd(value,'phase_evidence',canon.array({})),probe_evidence=opts.probe_evidence or NULL,transition_kind=kind})
    M.journal_write(env,value);released=true
    stage='worker'
    fctx=M.apply_steps(env,value,selection,tx)
    stage='post-apply'
    if not order_is(env,after,selection.hash) then refuse('POLICY-CHANGED-DURING-APPLY') end
    if pair_context~=nil then
      kernel=attest_destination()
      if kernel.verified~=true or kernel.role~=destination then refuse('KERNEL-POLICY-UNVERIFIED') end
    end
    if pair_reapply then
      M.assert_selection(env,selection,leave,fctx);M.require_control_revision(env,control_revision)
      env.backend.guard(env.backend.devices(),control_revision)
      env.run.lock(function()
        M.require_control_revision(env,control_revision)
        value.phase='ROLLED-BACK';value.restored_order=copy_list(before);value.kernel_confirmed=fwall(env)
        value.finished=fwall(env);value.reason='KERNEL-POLICY-VERIFIED'
        M.journal_write(env,value)
      end,env.runtime)
      publish_committed({state='OBSERVING',source=value.source,target=value.target,reason='KERNEL-POLICY-VERIFIED',policy_reapplied=true,proof_scope=scope})
      return
    end
    stage='trace'
    if pair_context~=nil then
      -- C-1 (a12-16, fastest operator switch): the destination's kernel policy is attested just above, so the LAN
      -- blackout of guard(nil) ends here: the VPN-only guard (the same checks first), then the exit trace (DNS, two
      -- HTTPS, the TLS exit lookup through the tunnel) with LAN traffic already on the destination. Its failure is
      -- refused and rolled back as before. Python: native_switch.attempt.
      M.assert_selection(env,selection,leave,fctx)
      M.require_control_revision(env,control_revision)
      env.backend.guard(env.backend.devices(),control_revision)
    end
    local target_exit=env.backend.trace(selection[destination])
    M.assert_selection(env,selection,leave,fctx)
    M.require_control_revision(env,control_revision)
    if pair_context==nil then env.backend.guard(env.backend.devices(),control_revision) end
    value.phase='WAIT-CLIENT';value.expected_exit=target_exit;M.journal_write(env,value)
    publish_transition({state='WAIT-CLIENT',tx=tx,expected_exit=target_exit,deadline=value.deadline,source=value.source,target=value.target,
      trial=trial and true or false,phase_evidence=getd(value,'phase_evidence',canon.array({})),
      requires='LAN client DNS/HTTPS and exit IP confirmation; no confirmation means rollback'})
    stage='confirmation'
    while not M.transaction_expired(env,value) and not env.stop() do
      repeat  -- a12-66: `break` = defer this pass (GL drifted inside the re-assert spacing); the loop sleeps and confirms again
      M.require_control_revision(env,control_revision)
      local stopped=ctl.read_json(env.run,M.paths(env).stop,canon.object({}))
      if M.stop_after(env,stopped,value.started) then refuse('CLIENT-STOP') end
      if fctx and fctx.fast then M.fast_watch(env,fctx,control_revision,value) end  -- a12-66: GL rewrote the pair's jumps -> written again (bounded)
      local confirmation=ctl.read_json(env.run,M.paths(env).confirm,canon.object({}))
      if scope=='router-probed-ipv4' then
        -- keep=true: the trace() right below may use this very measurement (backend.probe, within 2 s)
        local measured=env.backend.probe(selection[destination],true)
        M.require_control_revision(env,control_revision)
        if isnone(measured.code) and measured.dns_ok==true and (num(measured.https_success) or 0)>=2 and env.backend.trace(selection[destination])==target_exit then
          confirmation=canon.object({tx=tx,exit_ipv4=target_exit,dns_ok=true,https_ok=true,time=fwall(env),proof_scope=scope})
        end
      end
      local ctime=num(confirmation.time) or 0
      local now=wall(env)
      if confirmation.tx==tx and confirmation.exit_ipv4==target_exit and getd(confirmation,'proof_scope','external-lan')==scope
         and confirmation.dns_ok==true and confirmation.https_ok==true and num(value.started)<=ctime and ctime<=now and now-ctime<=30 then
        if not order_is(env,after,selection.hash) then refuse('EXTERNAL-POLICY-CHANGE') end
        if pair_context~=nil then
          local watch
          kernel,watch=attest_destination()
          if (kernel.verified~=true or kernel.role~=destination) and watch=='wait' then break end
          if kernel.verified~=true or kernel.role~=destination then refuse('KERNEL-POLICY-UNVERIFIED') end
          -- Nano X1 (a12-66): GL's worker still busy -> a rebuild that read the order before our commit may still land: COMMITTED waits
          -- (bounded, switch_nowait.hold), the LAN already runs on the destination and the loop re-asserts a drift meanwhile
          -- (router-probed only: its probe makes a fresh confirmation every pass, so the hold never ages a client confirmation; Nano r2 X2)
          if fctx and fctx.fast and scope=='router-probed-ipv4' and type(env.backend.vendor_busy)=='function' then
            local md=num(value.monotonic_deadline)
            if require('switch_nowait').hold(env.backend.vendor_busy() and true or false,mono(env),fctx.written_at,nil,md and md-mono(env) or nil) then
              if not fctx.hold_logged then fctx.hold_logged=true;flog(M.NOWAIT_BUSY_CODE..': GL still busy - COMMITTED waits for it (bounded), the LAN already runs on the destination') end
              break
            end
          end
        end
        if env.backend.trace(selection[destination])~=target_exit then refuse('EXIT-CHANGED') end
        M.assert_selection(env,selection,leave,fctx)
        M.require_control_revision(env,control_revision)
        if not order_is(env,after,selection.hash) then refuse('EXTERNAL-POLICY-CHANGE') end
        -- K5 (formal model 03.11.2026): the revision check and the COMMITTED write under the control lock, as the
        -- manual hold below: a Stop (which rotates the revision under this lock) is either before (CLIENT-STOP,
        -- rollback) or after the commit, never between the check and the write
        env.run.lock(function()
          M.require_control_revision(env,control_revision)
          value.phase='COMMITTED';value.confirmed=fwall(env)
          if pair_return then
            -- a12-65 B1: the confirmed return closes the journal in the same write (COMMITTED noted in the phase evidence)
            M.note_phase(env,value,'COMMITTED');M.settle_return(value,cause);settled=true
          end
          M.journal_write(env,value)
        end,env.runtime)
        if env.deps and env.deps.record_switch_time then pcall(env.deps.record_switch_time,env,num(value.confirmed)-num(value.started)) end
        -- The move is confirmed: end the LAN flows still NATed to the channel just left (a code, never a failure).
        M.reset_old_flows(env,value,destination)
        if manual_request_id~=nil then
          env.run.lock(function()
            M.require_control_revision(env,control_revision)
            value.phase='HELD-ON-RESERVE';value.reason='OPERATOR-MANUAL';value.reserve_healthy=true;M.journal_write(env,value)
          end,env.runtime)
          publish_committed({state=destination=='source' and 'OBSERVING' or 'STOPPED-ON-RESERVE',reason='OPERATOR-MANUAL',source=value.source,target=value.target,
            original_restored=false,reserve_healthy=true,trial=false,tx=tx})
          return
        end
        if trial and not M.finish_committed(env,value,'TRIAL-PASSED') then return end
        M.require_control_revision(env,control_revision)
        if not pair_return then
          pcall(ctl.write_json,env.run,M.paths(env).cert,canon.object({hash=selection.hash,source=selection.source.id,target=selection.target.id,
            direction=selection.direction,settings_hash=getd(selection,'settings_hash',NULL),vendor_identity=selection.vendor_identity,
            proof_scope=scope,time=fwall(env),['until']=canon.float(until_)}))
        end
        publish_committed({state=trial and 'ARMED' or ((pair_context~=nil and destination=='source') and 'OBSERVING' or 'COMMITTED'),tx=tx,
          source=value.source,target=value.target,['until']=canon.float(until_),trial=trial and true or false,
          phase_evidence=getd(value,'phase_evidence',canon.array({})),transition_kind=kind,
          reason=trial and 'TRIAL-PASSED' or 'CLIENT-CONFIRMED',guard='VPN-only; IPv6 forwarded traffic blocked'})
        return
      end
      until true
      env.sleep(1)
    end
    refuse('CLIENT-CONFIRMATION-TIMEOUT')
  end)
  if ok then return end
  local failure_code=code_of(err)
  local failure_detail=M.record_attempt_failure(env,tx,stage,err,mono_)
  -- a12-65 B1: a refusal after the return was confirmed and closed (a Stop that rotated the revision before the publish) never rolls the
  -- closed return back onto the reserve: the journal stays ROLLED-BACK on the primary, the code goes up as before
  if settled then error(err,0) end
  if pair_context~=nil then
    local sok,saved=pcall(M.journal_read,env)
    if sok and saved.tx==tx then value=saved end
    value.failure_code=failure_code;value.failure_detail=failure_detail;M.journal_write(env,value)
  end
  if type(err)=='table' and err.unresolved==true then
    -- R2-01: a dispatched writer whose exit could not be established may still run: no rollback now. The journal
    -- stays APPLYING with the guard in place; the supervisor's recovery rolls back once backend.writer_unresolved()
    -- sees the writer gone (rollback.rollback refuses WRITER-UNRESOLVED until then).
    pcall(require('durable').log,'WRITER-UNRESOLVED: a policy writer did not confirm its exit; the transaction stays APPLYING, no rollback')
  elseif not released and order_is(env,before,selection.hash) then
    value.phase='ROLLED-BACK';value.reason='FAILED-BEFORE-APPLY';M.journal_write(env,value)
  else
    rollback.rollback_counted(env,value,'TRANSACTION-FAILED')
  end
  if pair_context==nil then
    publish_transition({state='ROLLED-BACK',reason='TRANSACTION-FAILED',source=value.source,target=value.target,trial=trial and true or false,
      phase_evidence=getd(value,'phase_evidence',canon.array({})),blockers=canon.array({failure_code})})
  end
  error(err,0)
end

------------------------------------------------------------------------------------------------------
-- committed / return handling
------------------------------------------------------------------------------------------------------
-- reset_old_flows(env, value, new_role): after a verified move to value[new_role] (COMMITTED here, ROLLED-BACK
-- after a restore in rollback.lua) drop the LAN flows still NATed to the other channel (flow_reset.lua through
-- backend.flow_reset). A backend without it (test fakes) or any failure only returns a code: the switch is already
-- complete and is never failed or undone by this step. Twin: native_switch.reset_old_flows.
function M.reset_old_flows(env,value,new_role)
  local ok,code=pcall(function()
    local backend=env.backend
    if type(backend)~='table' or type(backend.flow_reset)~='function' then return nil end
    if new_role~='source' and new_role~='target' then return nil end
    local old_role=new_role=='source' and 'target' or 'source'
    -- a12-19 B: the LAN flows of an own boot carry on the channel just left are live: never cut them (pair.flow_reset_carried)
    local pok,pair=pcall(require,'pair')
    if pok and type(pair)=='table' and type(pair.flow_reset_carried)=='function' and pair.flow_reset_carried(env,value[old_role])==true then
      return 'FLOW-RESET-CARRIED'
    end
    local result=backend.flow_reset(value[old_role],value[new_role])
    return type(result)=='table' and result.code or nil
  end)
  if ok then return code end
  return 'FLOW-RESET-FAILED'
end

-- The return of a reserve that failed while carrying (pair.RESCUE_REASON) is proven with rescue_stable, exactly as
-- committed_recovery_decision decided it (else finish_committed would hold on the failed reserve).
function M.source_ready(env,value,settings,reason)
  if reason~='TRIAL-PASSED' then
    local pair=require('pair')
    -- a12-38: the move onto the priority primary is proven with the same short check (rescue_stable)
    if reason==pair.RESCUE_REASON or reason==pair.PRIORITY_REASON then settings=pair.rescue_settings(settings) end
    return env.backend.recovery_ready(value.source,settings)==true
  end
  for index=1,M.RETURN_CHECKS do
    if env.backend.health(value.source)==true then return true end
    if index<M.RETURN_CHECKS then env.sleep(M.RETURN_PAUSE) end
  end
  return false
end

function M.operator_return(env,value,reason,control_revision)
  reason=reason or 'OPERATOR-RETURN'
  if value.phase~='HELD-ON-RESERVE' and value.phase~='COMMITTED' then return 'RETURN-NOT-APPLICABLE' end
  -- the owner's request to move; not the 'PRIMARY-RECOVERED' end of a Stop that waited on the reserve (M.key_unaccepted)
  if reason=='OPERATOR-RETURN' then
    local pinned=M.key_unaccepted(env,value.source)
    if pinned then return pinned end
  end
  if env.backend.health(value.source)~=true then return 'SOURCE-NOT-HEALTHY' end
  if control_revision~=nil then M.require_control_revision(env,control_revision) end
  local context=require('pair').policy.metadata(value)
  local rollback=require('rollback')
  if context==nil then rollback.rollback(env,value,reason) else rollback.rollback(env,value,reason,context.primary_order) end
  return nil
end

function M.handle_return(env,value,request,last_time,control_revision)
  local stamp=canon.is_object(request) and num(request.time) or nil
  if not stamp or not finite(stamp) or stamp<=0 then return false,last_time end
  if stamp==last_time then return false,last_time end
  local now=wall(env)
  if type(last_time)~='number' or not finite(last_time) or not (0<=last_time and last_time<=now) then last_time=0 end
  if stamp<=last_time then return false,last_time end
  local code
  if type(request.tx)~='string' or request.tx=='' or request.tx~=value.tx then code='RETURN-TRANSACTION-MISMATCH'
  elseif not ((num(value.started) or 0)<=stamp and stamp<=now) or now-stamp>60 then code='RETURN-REQUEST-EXPIRED'
  else
    local ok,result=pcall(M.operator_return,env,value,nil,control_revision)
    if ok then code=result else if is_refused(result) then code=result.code else error(result,0) end end
  end
  if code==nil then
    local ok=pcall(env.backend.unguard)
    if not ok then code='GUARD-RELEASE-UNCONFIRMED' end
    if code==nil then
      env.backend.clear_native_options()
      pcall(M.publish,env,{state='STOPPED',reason='OPERATOR-RETURN',original_restored=order_is(env,value.before,value.hash),
        source=value.source,target=value.target,trial=getd(value,'trial',false)})
    end
  end
  ctl.write_json(env.run,M.paths(env).return_result,canon.object({request=canon.float(stamp),ok=code==nil,code=code or 'RETURNED',time=fwall(env)}))
  return true,stamp
end

-- finish_committed of a pair journal: the reason to stay on the reserve, or nil for the return. Python: pair_hold_reason.
-- owner_stop (fix 09.11.2026, MT3000 alpha11): the cleanup of a session the owner stopped (pair.cleanup: stop_revision or
-- pair.owner_stopped). hold_reserve is a rule of the RUNNING automation: it never keeps a stopped session on the reserve.
-- Before, an owner Stop on the reserve under hold_reserve wrote HELD-ON-RESERVE SOURCE-NOT-VERIFIED on every pass with a
-- healthy primary, the session stayed HELD for ever (settings CONFIG-STOP-AUTO-FIRST, Start TRANSACTION-IN-PROGRESS, the
-- return request never reached). Now the Stop returns exactly as under healthy_primary: to a primary proven ready
-- (recovery_ready), verified by the rollback; a primary not ready keeps the reserve under VPN-only until it is (K8).
local function pair_hold_reason(env,value,order,context,reason,desired,settings,recovery,owner_stop)
  local policy=require('pair').policy
  if not in_orders(desired,value.before,context.primary_order,context.session_order) then refuse('POLICY-IDENTITY-CHANGED') end
  local wanted=policy.role(context,desired)
  local ready
  if wanted=='source' then ready=M.source_ready(env,value,settings,reason) else ready=env.backend.recovery_ready(value[wanted],settings)==true end
  -- Owner decision 07.11.2026 (F-80): hold_reserve keeps a WORKING reserve only. The rescue from a reserve that
  -- committed_recovery_decision proved failed (RESCUE_REASON, a fresh negative probe) goes through under any policy.
  -- a12-38: keeps_reserve = hold_reserve or priority_channel on the reserve
  local pinned=wanted=='source' and require('pair').keeps_reserve(recovery) and reason~=require('pair').RESCUE_REASON and owner_stop~=true
  if not same_list(order,desired) and (not ready or pinned) then
    return wanted=='source' and 'SOURCE-NOT-VERIFIED' or 'RESERVE-NOT-CONNECTED'
  end
  return nil
end

-- T4 (trace conformance 04.11.2026), read-only: true when finish_committed would only write the same HELD-ON-RESERVE again
-- (pair.reserve_waits). Any doubt is false: finish_committed then decides as before. Python: hold_unchanged.
function M.hold_unchanged(env,value,reason,restore_order,hold,owner_stop,quick)
  local context=require('pair').policy.metadata(value)
  if context==nil or value.phase~='HELD-ON-RESERVE' then return false end
  local order,fingerprint=env.backend.order()
  if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restore_target_order,value.restored_order) then return false end
  local settings=env.backend.policy().settings
  local recovery=require('pair').recovery_normalized(settings)
  if hold~=nil then settings=merge(settings,{recovery_primary_stable=hold}) end
  if quick==true then settings=require('pair').rescue_settings(settings) end  -- a12-47: the owner's Stop returns at once
  local held=pair_hold_reason(env,value,order,context,reason,restore_order or context.primary_order,settings,recovery,owner_stop)
  return held~=nil and held==value.reason
end

-- hold (K2, pair.cleanup_hold): seconds of primary stability required for the return instead of primary_stable
-- owner_stop (pair.cleanup, fix 09.11.2026): the owner stopped this session - hold_reserve does not keep it on the reserve
-- a12-40 (Nano round 9, finish-held-guard-empty): the VPN-only guard on the tunnels that are up; with none (guard() refuses an empty
-- list: UNSAFE-GUARD-DEVICE) nothing to guard: logged, no guard, no error (Python: native_switch.guard_if_devices)
function M.guard_if_devices(env)
  local ok,devices=pcall(env.backend.devices)
  if ok and type(devices)=='table' and #devices>0 then env.backend.guard(devices);return true end
  pcall(function() require('durable').log('GUARD-DEVICE-UNAVAILABLE: the held journal is written without the VPN-only guard (no tunnel device is up)') end)
  return false
end
-- quick (a12-47, owner decision 17.11.2026, plug -45 P8 83610: after a power cut under the owner's Stop the held reserve waited 84 s
-- for primary_stable 120 s behind our guard): the cleanup of a session the owner stopped with Auto off (pair.stop_quick) proves the
-- primary with the short check of the rescue (rescue_stable, recovery_settings.rescue_settings) and returns at once; the rollback
-- still verifies the restored route. Python: native_switch.finish_committed
-- a12-47 (b): the return of the owner's Stop with Auto off gives GL its autostart back right before the rollback (pair.prep_before_rollback;
-- never raises). Only when the return really follows (Nano review of -47 X1: never on a pass that stays HELD). Python: native_switch._quick_prep
function M.quick_prep(env,quick)
  if quick~=true then return end
  pcall(function() require('pair').prep_before_rollback(env) end)
end
function M.finish_committed(env,value,reason,restore_order,hold,owner_stop,quick)
  local policy=require('pair').policy
  local rollback=require('rollback')
  M.bind_policy_context(env,value)
  local order,fingerprint=env.backend.order()
  if fingerprint~=value.hash or not in_orders(order,value.before,value.after,value.restore_target_order,value.restored_order) then
    rollback.abandon(env,value,'EXTERNAL-POLICY-CHANGE')
    refuse('EXTERNAL-POLICY-CHANGE-RELEASED')
  end
  local settings=env.backend.policy().settings
  local recovery=require('pair').recovery_normalized(settings)
  if hold~=nil then settings=merge(settings,{recovery_primary_stable=hold}) end
  if quick==true then settings=require('pair').rescue_settings(settings) end
  local context=policy.metadata(value)
  if context~=nil then
    local desired=restore_order or context.primary_order
    local held=pair_hold_reason(env,value,order,context,reason,desired,settings,recovery,owner_stop)
    if held~=nil then
      M.guard_if_devices(env)
      value.phase='HELD-ON-RESERVE';value.reason=held;value.finished=fwall(env)
      M.journal_write(env,value)
      return false
    end
    M.quick_prep(env,quick)
    rollback.rollback(env,value,reason,desired)
    return true
  end
  if same_list(order,value.after) then
    -- Owner decision 07.11.2026 (F-80): hold_reserve holds a WORKING reserve (or one whose fresh probe is unknown);
    -- a reserve a fresh probe proves failed is rescued to a verified primary (source_ready) like under healthy_primary.
    local hold_policy=require('pair').keeps_reserve(recovery) and owner_stop~=true  -- fix 09.11.2026: not after the owner's Stop; a12-38
    local healthy=nil
    if hold_policy then healthy=env.backend.health(value.target) end
    local pinned=hold_policy and healthy~=false
    if pinned or not M.source_ready(env,value,settings,reason) then
      if not hold_policy then healthy=env.backend.health(value.target) end
      healthy=healthy==true
      M.guard_if_devices(env)
      value.phase='HELD-ON-RESERVE';value.reason=pinned and 'OPERATOR-HOLD-RESERVE' or 'SOURCE-NOT-VERIFIED'
      value.finished=fwall(env);value.reserve_healthy=healthy
      M.journal_write(env,value)
      M.publish(env,{state='STOPPED-ON-RESERVE',reason=value.reason,source=value.source,target=value.target,expected_exit=getd(value,'expected_exit',NULL),
        reserve_healthy=healthy,original_restored=false,trial=getd(value,'trial',false)})
      return false
    end
  end
  M.quick_prep(env,quick)
  value.phase='RESTORING';M.journal_write(env,value)
  rollback.rollback(env,value,reason)
  return true
end

-- committed_recovery_decision(backend,journal,settings,samples,now,status,hold)
-- hold (continuous pair, pair.return_hold): seconds of primary stability required while the reserve is healthy;
-- the planned return then also waits max(cooldown, min_dwell), so the next failover is never inside the cooldown.
-- A failing reserve is left without the damped hold, after rescue_stable seconds of primary stability
-- (pair.rescue_settings; rescue_stable 0 = the full primary_stable, the rule before 03.11.2026).
M.RESERVE_STABLE={'id','protocol','interface','vendor_tunnel_id'}  -- the identity of a reserve without the monitor's epoch
-- a12-38 priority_channel with the primary chosen: the return from a working reserve too, after the short check (return_rule
-- 'priority'), reason pair.PRIORITY_REASON; while priority_open==false it waits with pair.PRIORITY_LIMIT (never the rescue).
function M.committed_recovery_decision(env,value,settings,samples,now,status,hold,priority_open,reserve_dead)
  local pair=require('pair')
  local recovery=pair.recovery_normalized(settings)
  local priority=pair.priority_role(recovery)=='source'
  if priority then hold=nil end  -- a12-38: no damping hold before the move onto the priority primary
  local limited=priority and priority_open==false
  local planned_kind=priority and 'priority' or 'planned'
  local age=pair.valid_for(settings)
  local pinned=M.key_unaccepted(env,value.source)  -- no return onto a primary with an unaccepted key; the decision to leave a failed reserve waits for the owner
  local selection_settings=merge(settings)
  for _,role in ipairs({'source','target'}) do
    if isnone(selection_settings['plan_'..role]) or selection_settings['plan_'..role]=='' then selection_settings['plan_'..role]=value[role] end
  end
  -- A primary the vendor keeps rebuilding does not make the held reserve's identity unknown.
  local resolved=env.deps.resolve_pair(status,selection_settings,now,age,pair.settle_for(settings),require('diagnosis').flap_window(pair.settle_for(settings)))
  local proofs=getd(value,'vendor_profiles',canon.object({}))
  local target=resolved.target
  local expected=canon.is_object(proofs) and getd(proofs,'target',nil) or nil
  -- Finding 7 (MT3000, 04.11.2026 14:06-15:33): the vendor rebuilt the reserve while it carried the traffic. Only its
  -- vendor_generation (the monitor's observation epoch) changed; every pass held RESERVE-IDENTITY-UNKNOWN for over an hour
  -- with both tunnels healthy, until the owner's Stop + Start. The vendor is quiet (READY: settled, stable samples) and
  -- the rule is now: the same id, protocol, interface and tunnel with a healthy streak OF THE NEW GENERATION is the same
  -- reserve (the decision goes on, the pair tick rebinds the journal proof: rebind). Anything else stays unknown, but
  -- an unknown reserve is no reason to stay on it: with the planned rule (min_dwell, max(primary_stable, hold), the
  -- model gate, the guarded finish_committed) the traffic returns to a stably healthy primary. Python: native_switch.
  local CM=require('channel_model')
  local ready=resolved.coordination.state=='READY'
  local known=ready and not isnone(target) and target.id==value.target
  local live=nil
  if known and expected~=nil then live=pair.profile_identity(env,target) end
  local differs=expected~=nil and canon.encode(live or NULL)~=canon.encode(expected)
  local proven=false
  if live~=nil and differs then
    proven=true
    for _,key in ipairs(M.RESERVE_STABLE) do if canon.encode(getd(live,key,NULL))~=canon.encode(getd(expected,key,NULL)) then proven=false end end
    proven=proven and pair.streak(samples,target.id,recovery.successes,now,age,true,target,env)==true
  end
  local dwell=now-(num(value.confirmed) or num(value.started) or now)
  local need=hold==nil and recovery.min_dwell or math.max(recovery.cooldown,recovery.min_dwell)
  if not known or (differs and not proven) then
    if ready and pair.returns_primary(recovery) and not limited and dwell>=need and not pinned then
      local ready_settings,model_gate=pair.return_rule(settings,planned_kind,hold)
      local source_row=resolved.source;if isnone(source_row) then source_row=nil end
      if (not model_gate or CM.return_ready(samples,value.source,recovery.primary_successes,now,age,settings,source_row,env))
         and env.backend.recovery_ready(value.source,ready_settings)==true then
        return {action='RESTORE-PRIMARY',reason=priority and pair.PRIORITY_REASON or 'PRIMARY-STABLY-RECOVERED'}
      end
    end
    -- a12-71 pairret (stand -71 test71e T3): an unknown identity of the carrying reserve says nothing about its failure, but a reserve the
    -- detector (or the live data-plane verdict) calls failed AND a fresh negative probe confirms is failed whatever its identity; hold_reserve
    -- had no rescue in this branch. The rescue of the known branch: rescue_stable, no model gate, a fresh verified primary; none yet: HOLD with
    -- reserve_healthy false (pair.committed_reserve_walk walks the servers of the reserve's channel first). Python: native_switch.
    local ok_f,unknown_dead=pcall(CM.channel_failed,samples,value.target,recovery.failures,now,age,settings,(not isnone(target)) and target or nil,env)
    unknown_dead=(reserve_dead==true) or (ok_f and unknown_dead==true)
    if unknown_dead and env.backend.health(value.target)==false then
      local ready_settings=pair.return_rule(settings,'failed',hold)
      if not pinned and env.backend.recovery_ready(value.source,ready_settings)==true then
        return {action='RESTORE-PRIMARY',reason='RESERVE-FAILED-PRIMARY-VERIFIED'}
      end
      return {action='HOLD',reason=pinned or 'RESERVE-IDENTITY-UNKNOWN',reserve_healthy=false}
    end
    return {action='HOLD',reason='RESERVE-IDENTITY-UNKNOWN',reserve_healthy=NULL}
  end
  local rebind=proven or nil
  -- The reserve carrying traffic failed: the owner's failure model (channel_model.lua, 'consecutive' = the streak).
  local failed=CM.channel_failed(samples,target.id,recovery.failures,now,age,settings,target,env)
  -- a12-71 (E3, native_switch.committed_recovery_decision): the live data-plane verdict "the carrying reserve carries nothing" is a failure too
  failed=failed or reserve_dead==true
  local fault_test=failed and env.deps.testing_profile and env.deps.testing_profile(value.target) or false
  local damped=hold~=nil and not failed and hold>recovery.primary_stable
  local refused=nil
  local health,probed=nil,false  -- the one fresh probe of a reserve the detector calls failed
  local deciding=(pair.returns_primary(recovery) and not (limited and not failed)) or fault_test
  if failed and not deciding then
    -- Owner decision 07.11.2026 (F-80): hold_reserve means "do not return from a WORKING reserve". A reserve the
    -- detector calls failed AND a fresh negative probe confirms is rescued to a verified primary (rescue_stable, no
    -- model gate) under any return policy; an unknown or stale probe (RESERVE-HEALTH-UNKNOWN) stays a hold.
    health=env.backend.health(value.target);probed=true
    deciding=health==false
  end
  if deciding then
    -- The one return rule of both deciders (pair.return_rule; Python recovery_settings.return_rule): from a FAILED
    -- reserve the rescue stability min(primary_stable, rescue_stable) and no model gate (the HMM return gate never
    -- delays leaving a dead reserve); a planned return wants max(primary_stable, hold) AND, in the HMM modes,
    -- channel_model.return_ready of the primary.
    local ready_settings,model_gate=pair.return_rule(settings,failed and 'failed' or planned_kind,hold)
    local source_row=resolved.source;if isnone(source_row) then source_row=nil end
    if (failed or dwell>=need)
       and (not model_gate or CM.return_ready(samples,value.source,recovery.primary_successes,now,age,settings,source_row,env))
       and env.backend.recovery_ready(value.source,ready_settings)==true then
      if not pinned then return {action='RESTORE-PRIMARY',reason=failed and 'RESERVE-FAILED-PRIMARY-VERIFIED' or (priority and pair.PRIORITY_REASON) or 'PRIMARY-STABLY-RECOVERED'} end
      refused=pinned  -- the return was due: the page names what it waits for
    end
  end
  if failed then
    if not probed then health=env.backend.health(value.target) end
    if health==false then return {action='HOLD',reason=refused or 'RESERVE-FAILED',reserve_healthy=false,rebind=rebind} end
    if health==nil then return {action='HOLD',reason=refused or 'RESERVE-HEALTH-UNKNOWN',reserve_healthy=NULL,rebind=rebind} end
  end
  return {action='OBSERVE',reason=refused or (limited and pair.PRIORITY_LIMIT) or ((damped and recovery.return_policy=='healthy_primary') and 'PAIR-RATE-LIMIT' or 'CLIENT-CONFIRMED'),rebind=rebind}
end

return M
