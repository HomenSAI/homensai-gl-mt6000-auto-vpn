-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- pair.lua: pair_auto.py + pair_policy.py (+ the small pure helpers they use: recovery_settings.normalized/
-- stable_success, observation_freshness.valid_for/settle_for, failover_plan.streak) for the Lua supervisor.
--
-- State files are the Python ones: pair-auto-control.json (intent), pair-auto-state.json
-- ({"data":...,"sha256":checksum(data)}), pair-auto-budget.json, pair-readopt.json, pair-revive.json.
-- The network side of begin()/cleanup()/revive()/set_disabled (uci network read/write, config digests,
-- stock_derived.network_partition) is not ported yet: it is env.net {network(), identity(rows,managed),
-- configs(managed), changed(state,observed,skip), set_disabled(state,interface,value,revision),
-- client_down(interface), ifup(interface,revision), ifdown(interface), quiet(seconds,revision)}; without it
-- every path that needs it refuses with PAIR-NETWORK-UNVERIFIED (fail closed, as the Python ValueError).
local canon=require('canon')
local ctl=require('auto_control')
local T=require('transaction')

local M={}
local NULL=canon.null
local isnone,num,finite=ctl.isnone,ctl.num,ctl.finite
local refuse,is_refused=ctl.refuse,ctl.is_refused
local same_list,copy_list,order_is,getd,merge=T.same_list,T.copy_list,T.order_is,T.getd,T.merge

M.MODE='router-probed-ipv4'
-- a12-34 (install of -33: BUSY, then 3 s later VENDOR-WORKER-QUIET-UNVERIFIED -> FAILED; the stand's retry 28 s later passed): not proven
-- quiet right after a busy spell is retried inside TRANSIENT_START_SECONDS like BUSY, then failed as before. Python: pair_auto.TRANSIENT_START
M.TRANSIENT_START={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['OBSERVATION-STALE']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true}
M.TRANSIENT_START_SECONDS=90
M.TERMINAL={STOPPED=true,FAILED=true}
M.INTERFACES={wgclient1='wgclient',ovpnclient1='ovpnclient'}
M.READOPT_CODES={['PAIR-EXTERNAL-NETWORK-CHANGE']=true,['PAIR-EXTERNAL-CONFIG-CHANGE']=true,['PAIR-EXTERNAL-POLICY-CHANGE']=true,['SOURCE-ORDER-MISMATCH']=true}
M.READOPT_LIMIT=3
M.REVIVE_PAUSE=120
M.REVIVE_LIMIT=4
-- VENDOR-WORKER-BUSY has no timeout: with a dead primary Auto waits without an attempt for as long as it lasts, and a long
-- wait looked like every short one. After BUSY_SEEN_SECONDS with the same thing in the way (the same file: inode and pid)
-- the publication names what was seen: its own code per cause, one log line, one journal event, a Telegram notice
-- (telegram.vendor_notice). It changes no decision: the blocker stays, no lock is touched. The codes say what was observed,
-- never that GL is idle (platform.vendor_busy_seen). Lock study 05.11.2026: threshold about 120 s; only-this-blocker episodes
-- at most 2.3 s, the longest with other blockers 213.5-222.3 s. Twin: pair_auto.busy_seen_step.
M.BUSY_SEEN_SECONDS=120
M.BUSY_SCAN_SECONDS=30  -- seconds between worker scans; a longer gap in busy ends the episode
M.BUSY_CODES={['rtp-lock-dead']='VENDOR-BUSY-RTP-LOCK-DEAD',['rtp-lock-live']='VENDOR-BUSY-RTP-LOCK-LIVE',['tunnel-switch']='VENDOR-BUSY-TUNNEL-SWITCH',
  workers='VENDOR-BUSY-WORKERS',unidentified='VENDOR-BUSY-UNIDENTIFIED'}
M.DEVICE_WAIT=60   -- seconds a recovery revive waits for a revived tunnel device (bounded; no guard meanwhile)

local function fwall(env) return canon.float(env.run.wall()) end
local function value_error(code) error(setmetatable({code=code,value_error=true},ctl.Refused),0) end
local function set_of(list) local s={};for _,x in ipairs(list) do s[x]=true end;return s end
local function same_set(a,b)
  local sa,sb=set_of(a),set_of(b)
  for k in pairs(sa) do if not sb[k] then return false end end
  for k in pairs(sb) do if not sa[k] then return false end end
  return true
end
local function index_of(list,x) for i=1,#list do if list[i]==x then return i end end;return nil end
local function distinct(list) local s={};for _,x in ipairs(list) do if s[x] then return false end;s[x]=true end;return true end

------------------------------------------------------------------------------------------------------
-- pure helpers of other Python modules
------------------------------------------------------------------------------------------------------
-- primary_stable 120 s (was 30) together with rescue_stable 10 s (0..60, 0 = the full primary_stable): the offline study
-- of 03.11.2026, see recovery_settings.py (Python twin) and docs/architecture/RESCUE-STABLE-2026-11-03.ru.md
-- a12-38 (owner 16.11.2026): return_policy 'hold_reserve' ("keep the working channel", the DEFAULT since alpha12-38),
-- 'healthy_primary', 'priority_channel' (+ priority_member 'primary' | 'reserve'); see recovery_settings.py (Python twin)
local DEFAULTS={failures=3,successes=2,cooldown=60,min_dwell=60,return_policy='hold_reserve',priority_member='primary',primary_successes=2,primary_stable=120,attempt_limit=3,attempt_window=15,rescue_stable=10,
  flap_model='double',flap_limit=2,flap_window=60,flap_halflife=1800,flap_suppress=1500,flap_reuse=500}  -- recovery_settings.py: why flap_* stands apart from attempt_*
local RANGES={failures={2,10},successes={2,10},cooldown={60,1800},min_dwell={60,3600},primary_successes={2,10},primary_stable={30,600},attempt_limit={1,10},attempt_window={1,15},rescue_stable={0,60},
  flap_limit={1,10},flap_window={1,120},flap_halflife={600,3600},flap_suppress={1000,3000},flap_reuse={200,1000}}
M.RESCUE_REASON='RESERVE-FAILED-PRIMARY-VERIFIED'
M.PRIORITY_REASON='PRIORITY-CHANNEL-HEALTHY'  -- a12-38: recovery_settings.PRIORITY_REASON / PRIORITY_LIMIT
M.PRIORITY_LIMIT='PRIORITY-CHANNEL-LIMIT'
local RETURN_POLICIES={hold_reserve=true,healthy_primary=true,priority_channel=true}
function M.recovery_normalized(settings)
  local result={}
  for key,default in pairs(DEFAULTS) do
    local value=settings['recovery_'..key]
    if isnone(value) then value=default end
    if key=='return_policy' then result[key]=(type(value)=='string' and RETURN_POLICIES[value]) and value or default
    elseif key=='priority_member' then result[key]=(value=='primary' or value=='reserve') and value or default
    elseif key=='flap_model' then result[key]=(value=='double' or value=='halflife') and value or default
    elseif key=='attempt_limit' or key=='attempt_window' or key=='flap_limit' or key=='flap_window' then
      local number
      if type(value)=='number' and value%1==0 then number=value
      elseif type(value)=='string' and string.find(value,'^[0-9][0-9]?[0-9]?$') then number=tonumber(value)
      else number=default end
      local lo,hi=RANGES[key][1],RANGES[key][2]
      result[key]=(lo<=number and number<=hi) and number or default
    else
      local number
      -- review F-46 (06.11.2026): one grammar with recovery_settings.normalized: a whole number or a decimal string
      -- R2-03: at most 9 digits, and a failed conversion takes the default (recovery_settings.normalized)
      if type(value)=='number' and value%1==0 then number=value
      elseif type(value)=='string' and string.find(value,'^%s*[+-]?%d+%s*$') and #string.match(value,'%d+')<=9 then number=tonumber(value) or default
      else number=default end
      if type(number)~='number' or number~=number or number==math.huge or number==-math.huge then number=default end
      local lo,hi=RANGES[key][1],RANGES[key][2]
      result[key]=math.max(lo,math.min(hi,number))
    end
  end
  return result
end
-- a12-38: recovery_settings.priority_role / returns_primary / keeps_reserve (policy = recovery_normalized(settings))
function M.priority_role(policy)
  if policy.return_policy~='priority_channel' then return nil end
  return policy.priority_member=='reserve' and 'target' or 'source'
end
function M.returns_primary(policy) return policy.return_policy=='healthy_primary' or M.priority_role(policy)=='source' end
function M.keeps_reserve(policy) return not M.returns_primary(policy) end
-- recovery_settings.rescue_settings / stable_seconds: the reserve carrying the traffic has failed itself, so the
-- primary is proven with min(primary_stable, rescue_stable) seconds of stability (rescue_stable 0 = primary_stable).
-- rescue_return is a transient boolean, never a UCI option.
function M.rescue_settings(settings)
  local out=canon.object({})
  for k,v in pairs(settings) do out[k]=v end
  out.rescue_return=true
  return out
end
function M.stable_seconds(settings,policy)
  policy=policy or M.recovery_normalized(settings)
  if type(settings)=='table' and settings.rescue_return==true and policy.rescue_stable>0 then
    return math.min(policy.primary_stable,policy.rescue_stable)
  end
  return policy.primary_stable
end
-- The one return rule of both deciders - M.tick (kernel on the reserve) and transaction.committed_recovery_decision
-- (COMMITTED journal); Python twin: recovery_settings.return_rule. reserve: 'failed' (the reserve carrying the traffic
-- failed itself) -> the rescue: rescue_settings (min(primary_stable, rescue_stable) s) and NO model gate, the HMM return
-- gate never delays leaving a dead reserve; 'planned' (the reserve did not fail) -> max(primary_stable, hold) s (hold:
-- the flap-damping return_hold) AND, in the HMM modes, channel_model.return_ready; 'unknown' (pair tick only: neither
-- the reserve's success streak nor its failure) -> primary_stable, no model gate. -> settings for recovery_ready, gate.
function M.return_rule(settings,reserve,hold)
  if reserve=='failed' then return M.rescue_settings(settings),false end
  if reserve=='planned' then
    local policy=M.recovery_normalized(settings)
    local ready=settings
    if hold~=nil and hold>policy.primary_stable then ready=merge(settings,{recovery_primary_stable=hold}) end
    return ready,require('channel_model').name(settings)~='consecutive'
  end
  if reserve=='unknown' then return settings,false end
  -- a12-38: the move onto the owner's priority channel: the short check of the rescue, no hold, no model gate
  if reserve=='priority' then return M.rescue_settings(settings),false end
  error('return_rule: unknown reserve state',2)
end
function M.valid_for(settings)
  local value=canon.is_object(settings) and settings.interval or nil
  if type(value)=='string' and string.find(value,'^[0-9][0-9]?[0-9]?$') then value=tonumber(value) end
  if type(value)~='number' or value%1~=0 or value<10 or value>300 then return 90 end
  return math.max(30,math.min(900,value*3))
end
-- observation_freshness.settle_for: at most SETTLE_MAX s (owner decision 01.11.2026, variant B; see there).
M.SETTLE_MAX=45
function M.settle_for(settings) return math.max(30,math.min(M.SETTLE_MAX,math.floor(M.valid_for(settings)*2/3))) end

local GENERATION='^[a-f0-9]+$'
function M.profile_identity(env,profile)
  if env and env.deps and env.deps.profile_identity then return env.deps.profile_identity(profile) end
  if not canon.is_object(profile) then return nil end
  local tunnel=profile.vendor_tunnel_id
  local generation=profile.generation~=nil and profile.generation or profile.vendor_generation
  if isnone(tunnel) or tunnel=='' or not (type(generation)=='string' and #generation==32 and string.find(generation,GENERATION)) then return nil end
  local out=canon.object({})
  for _,key in ipairs({'id','protocol','interface','vendor_tunnel_id','vendor_generation'}) do out[key]=profile[key]==nil and NULL or profile[key] end
  return out
end
function M.scoped_samples(env,samples,profile)
  local identity=M.profile_identity(env,profile)
  if not identity or type(samples)~='table' or canon.is_object(samples) then return {} end
  local changed=num(profile.vendor_changed_at)
  if not changed or not finite(changed) then return {} end
  local points={}
  for _,point in ipairs(samples) do
    local t=num(point.time)
    if canon.is_object(point) and point.id==identity.id and t and finite(t) and t>=changed
       and point.interface==identity.interface and point.vendor_tunnel_id==identity.vendor_tunnel_id and point.vendor_generation==identity.vendor_generation then
      points[#points+1]=point
    end
  end
  return points
end
local FAILURES={['VPN-001']=true,['VPN-003']=true,['DNS-001']=true,['VPN-MTU']=true}  -- VPN-MTU: mtu_check.lua
function M.streak(samples,identifier,count,now,max_age,good,profile,env)
  if not (type(samples)=='table') or type(count)~='number' or count%1~=0 or count<1 or count>10
     or not finite(now) or not finite(max_age) or max_age<=0 then return false end
  if profile~=nil then samples=M.scoped_samples(env,samples,profile) end
  local points={}
  for _,s in ipairs(samples) do
    local t=num(s.time)
    if canon.is_object(s) and s.id==identifier and t and finite(t) and 0<=now-t and now-t<=max_age*count then points[#points+1]=s end
  end
  table.sort(points,function(a,b) return num(a.time)>num(b.time) end)
  local unique,seen={},{}
  for _,point in ipairs(points) do
    local stamp=num(point.time)
    local health=canon.encode(canon.array({getd(point,'code',NULL),getd(point,'dns_ok',NULL),getd(point,'https_success',NULL)}))
    if seen[stamp]~=nil and seen[stamp]~=health then return false end
    if seen[stamp]==nil then unique[#unique+1]=point;seen[stamp]=health end
  end
  if #unique<count or now-num(unique[1].time)>max_age then return false end
  for index=1,count do
    local point=unique[index]
    if index>1 and num(unique[index-1].time)-num(point.time)>max_age then return false end
    if good then
      local hs=point.https_success
      if not isnone(point.code) or point.dns_ok~=true or type(hs)~='number' or hs%1~=0 or hs<2 then return false end
    elseif type(point.code)~='string' or not FAILURES[point.code] then return false end
  end
  return true
end
function M.stable_success(samples,identifier,count,seconds,now,max_age)
  max_age=max_age or 90
  local points={}
  for _,point in ipairs(samples) do
    local t=num(point.time)
    if point.id==identifier and t and finite(t) and 0<=now-t and now-t<=seconds+max_age*count then points[t]=point end
  end
  local stamps={};for t in pairs(points) do stamps[#stamps+1]=t end
  table.sort(stamps,function(a,b) return a>b end)
  local previous,good=nil,{}
  for _,stamp in ipairs(stamps) do
    local point=points[stamp]
    if previous==nil and now-stamp>max_age then return false end
    if previous~=nil and previous-stamp>max_age then break end
    if not isnone(point.code) or point.dns_ok~=true or (num(point.https_success) or 0)<2 then break end
    good[#good+1]=stamp;previous=stamp
  end
  return #good>=count and (good[1]-good[#good])>=seconds
end

-- Late-switch recheck (MT3000 phase 2, 02.11.2026, 2.1.0-alpha5): a 15 s blackout of the primary was left at
-- about 20 s, after the primary had already recovered at 15 s. The streak above was met by three dense samples
-- whose checks all ran inside the blackout (started at about 3.5/7.5/11.5 s, published about 2.5 s later), and the
-- tick that read them needed a few more seconds (diagnostics, lease, kernel proof) before APPLYING; the monitor's
-- first healthy sample (started at 15.5 s) arrived only while the switch was already running. Right before the
-- failover commits the source is therefore looked at once more: a healthy source sample the monitor published
-- after the decision's evidence, else one bounded live probe (RECHECK_SECONDS per check). Only positive health
-- evidence aborts (a dead primary can never pass DNS + 2 of 3 HTTPS); a timeout, an error or an unavailable probe
-- goes on with the switch exactly as before. Python: pair_auto.late_recheck and its helpers.
M.LATE_RECHECK_CODE='PRIMARY-RECOVERED-BEFORE-SWITCH'
M.RECHECK_SECONDS=1
-- L2 (FAST-SWITCH-2026-11-04.ru.md): the live probe of the recheck starts with the decision and runs beside the preparation
-- (lease, readiness), its answer is taken right before the failover commits; the monitor's newest sample is still read
-- last. Owner 05.11.2026: off until measured on a router (option parallel_recheck '1' turns it on, a saved value stays). Never
-- skipped: without the parallel start (the default, no start) the old sequential probe runs.
-- Failures the short live probe cannot see: VPN-MTU (mtu_check.lua, large packets lost) passes DNS + HTTPS with small
-- packets, and Auto's live probes never run the large-packet check. With such evidence only a newer healthy monitor
-- sample (the monitor re-runs that check on every probe after a black hole) may stop the failover.
M.PROBE_BLIND_CODES={['VPN-MTU']=true}
-- source id -> the newest source sample stamp a recheck contradicted (memory only): the same evidence never
-- starts a second decision; the monitor's next sample of the source decides again.
-- 'beat:'..source id -> the `since` of the run of lost heartbeats a recheck contradicted (review 04.11.2026, finding 3). The
-- rule 'heartbeat' speaks on healthy monitor samples, so with ICMP filtered on the primary's targets the next sample was
-- new evidence for a verdict the live probe had just refuted: a lease on flash and a probe every pass, ~8640 writes a
-- day. The refutation holds for the whole run; a new run, or a failure the monitor itself sees (rule 'model'/'streak'),
-- decides again.
M.late_aborts={}
local function good_point(point)
  local hs=point.https_success
  return isnone(point.code) and point.dns_ok==true and type(hs)=='number' and hs%1==0 and hs>=2
end
M.good_point=good_point
-- newest_sample(samples, identifier, profile, env): the newest sample of identifier inside its profile generation
-- (scoped_samples); nil without one, or when two samples of one stamp disagree (failure_diagnosis.scoped_samples).
function M.newest_sample(samples,identifier,profile,env)
  if profile~=nil then samples=M.scoped_samples(env,samples,profile) end
  if type(samples)~='table' then return nil end
  local best,seen=nil,{}
  for _,point in ipairs(samples) do
    local t=canon.is_object(point) and point.id==identifier and num(point.time) or nil
    if t and finite(t) then
      local health=canon.encode(canon.array({getd(point,'code',NULL),getd(point,'dns_ok',NULL),getd(point,'https_success',NULL)}))
      if seen[t]~=nil and seen[t]~=health then return nil end
      seen[t]=health
      if best==nil or t>num(best.time) then best=point end
    end
  end
  return best
end
-- monitor_recovered: the monitor published a healthy sample of the source newer than the decision's evidence
-- (and not from the future).
function M.monitor_recovered(samples,identifier,evidence,now,profile,env)
  if not finite(evidence) or not finite(now) then return false end
  local point=M.newest_sample(samples,identifier,profile,env)
  if not point then return false end
  local t=num(point.time)
  return t>num(evidence) and t<=num(now) and good_point(point)
end
-- same_evidence: a recheck already contradicted this very evidence (no newer source sample since)
function M.same_evidence(aborted,evidence)
  return finite(aborted) and finite(evidence) and num(evidence)<=num(aborted)
end
-- recheck_begin(env, selection, evidence_code, settings) -> pending | nil: L2, the live probe of late_recheck starts now
-- (nil: not started; late_recheck then probes sequentially, or not at all for a PROBE_BLIND_CODES failure, as before)
function M.recheck_begin(env,selection,evidence_code,settings)
  local on=settings.parallel_recheck
  if (on~=true and on~='1') or not env.backend.recheck_begin then return nil end
  if type(evidence_code)=='string' and M.PROBE_BLIND_CODES[evidence_code] then return nil end
  local ok,pending=pcall(env.backend.recheck_begin,selection.source.id,M.RECHECK_SECONDS)
  if ok then return pending end
  return nil
end
-- recheck_finish(env, pending) -> the live answer (true | false | nil); any failure of the last look goes on with the switch
function M.recheck_finish(env,pending)
  local ok,healthy=pcall(env.backend.recheck_finish,pending)
  if ok then return healthy end  -- a12-13 CR-01-T2: false stays false (`ok and healthy or nil` gave nil)
  return nil
end
-- late_recheck(env, selection, evidence, evidence_code, pending) -> code, how | nil: the last look at the source before a
-- failover commits. evidence_code: the code of the decision's newest source sample; a PROBE_BLIND_CODES failure is
-- never contradicted by the live probe. pending: the probe recheck_begin started; its answer takes the place of a new one.
function M.late_recheck(env,selection,evidence,evidence_code,pending)
  local identifier=selection.source.id
  local ok,status=pcall(ctl.read_json,env.run,T.paths(env).status,canon.object({}))
  if ok and canon.is_object(status) and M.monitor_recovered(getd(status,'samples',canon.array({})),identifier,evidence,env.run.wall(),selection.source,env) then
    if pending then M.recheck_finish(env,pending) end
    return M.LATE_RECHECK_CODE,'monitor'
  end
  if pending then
    if M.recheck_finish(env,pending)==true then return M.LATE_RECHECK_CODE,'probe' end
    return nil
  end
  if env.backend.recheck and not (type(evidence_code)=='string' and M.PROBE_BLIND_CODES[evidence_code]) then
    local pok,healthy=pcall(env.backend.recheck,identifier,M.RECHECK_SECONDS)
    if pok and healthy==true then return M.LATE_RECHECK_CODE,'probe' end
  end
  return nil
end

-- a12-70: one durable line per data-plane verdict (DATAPLANE-SILENT = VPN-MON-078): what the monitor saw. The switch itself
-- still goes through every guard and the late recheck below. Python: pair_auto.plane_log.
function M.flog_plane(env,selection,row)
  local function n(v) local x=num(v);return x and string.format('%d',math.floor(x)) or '?' end
  pcall(function() require('durable').log(require('channel_model').PLANE_CODE..': '..tostring(selection.source.id)..' silent '..n(getd(row,'silent'))
    ..' echoes, rx quiet '..n(getd(row,'quiet_s'))..' s, full probe failed; reserve '..tostring(selection.target.id)..' answers') end)
end

-- a12-70 A70-DETECT §10 (option dataplane_prepare, default on, only with dataplane_verdict): while the data-plane row says the
-- source is silent and the reserve answers (the verdict is building), a tick takes the FRESH diagnostic the decision would take
-- after its lease, at most once per PREPARE_EVERY s and only in the first PLANE_PREPARE_WINDOW s of the silence. A 'dataplane'
-- decision of the same silence, the same session revision, profile identity and hash, within PLANE_PREPARE_MAX s, uses it instead
-- of a new one. Nothing else moves: the lease is written, T.attempt asserts the selection against a new diagnostic twice before
-- ARMED, the late recheck runs. Memory only, one use. Python: no twin (its monitor has no pulse, the row never exists).
M.prepared=nil
M.PREPARE_EVERY=1.0
function M.plane_building(row,selection,now)
  local CM=require('channel_model')
  if type(row)~='table' or row==NULL or row.reason~='dataplane' then return false end
  local t,since,silent=num(row.time),num(row.since),num(row.silent)
  if not finite(t) or now-t<0 or now-t>CM.BEAT_FRESH or not finite(since) or not silent or silent<1 then return false end
  if now-since<-CM.PLANE_SLACK or now-since>CM.PLANE_PREPARE_WINDOW then return false end
  return row.id==selection.source.id and row.target==selection.target.id and row.target_ok==true
end
function M.plane_prepare_now(env,state,selection,row,now)
  if not M.plane_building(row,selection,now) then return false end
  local p=M.prepared
  if p and p.since==num(row.since) and now-p.at>=0 and now-p.at<M.PREPARE_EVERY then return false end
  local ok,blockers,fresh=pcall(env.backend.diagnostic)
  if not ok or type(blockers)~='table' or #blockers>0 or not canon.is_object(fresh) then M.prepared=nil;return false end
  M.prepared={at=env.run.wall(),since=num(row.since),revision=state.revision,source=selection.source.id,target=selection.target.id,
    identity=fresh.vendor_identity,hash=fresh.hash,selection=fresh}
  return true
end
function M.plane_prepared(env,state,selection,row,now)
  local p=M.prepared
  M.prepared=nil  -- one use
  if not p or type(row)~='table' or row==NULL or num(row.since)~=p.since or state.revision~=p.revision then return nil end
  if now-p.at<0 or now-p.at>require('channel_model').PLANE_PREPARE_MAX then return nil end
  if p.source~=selection.source.id or p.target~=selection.target.id or p.identity~=selection.vendor_identity or p.hash~=selection.hash then return nil end
  if not canon.is_object(p.selection) or p.selection.source.id~=selection.source.id or p.selection.target.id~=selection.target.id then return nil end
  return p.selection
end

-- pair_auto.decision_timing: the stamps of the last decision in RAM (FAST-SWITCH-2026-11-04.ru.md); measurement only
function M.decision_timing(env,decided,prepared,rechecked,rule,parallel,ahead)
  local row=canon.object({decided=canon.float(decided),prepared=canon.float(prepared),rechecked=canon.float(rechecked),rule=rule,parallel=parallel})
  if ahead then row.ahead=true end  -- a12-70 §10: the diagnostic was prepared while the verdict built
  pcall(ctl.write_json,env.run,env.runtime..'/pair-decision-timing.json',row)
end

------------------------------------------------------------------------------------------------------
-- pair_policy
------------------------------------------------------------------------------------------------------
local P={}
M.policy=P
local function pvalid(value,order)
  if not canon.is_object(value) or not canon.is_array(order) or #order<2 or #order>400 then value_error('PAIR-POLICY-UNVERIFIED') end
  for _,k in ipairs(order) do if type(k)~='string' or k=='' then value_error('PAIR-POLICY-UNVERIFIED') end end
  if not distinct(order) or (value.direction~='first' and value.direction~='last') then value_error('PAIR-POLICY-UNVERIFIED') end
  for _,key in ipairs({'source_rule','target_rule','source_id','target_id'}) do
    if type(value[key])~='string' or value[key]=='' then value_error('PAIR-POLICY-UNVERIFIED') end
  end
  if value.source_rule==value.target_rule or value.source_id==value.target_id then value_error('PAIR-POLICY-UNVERIFIED') end
  local generic=value.generic_rules
  if not canon.is_array(generic) or #generic<2 or #generic>16 then value_error('PAIR-POLICY-UNVERIFIED') end
  local oset=set_of(order)
  for _,k in ipairs(generic) do if type(k)~='string' or not oset[k] then value_error('PAIR-POLICY-UNVERIFIED') end end
  if not distinct(generic) then value_error('PAIR-POLICY-UNVERIFIED') end
  local gset=set_of(generic)
  if not gset[value.source_rule] or not gset[value.target_rule] then value_error('PAIR-POLICY-UNVERIFIED') end
  return value
end
P.validate=pvalid
function P.proof(selection)
  local value=canon.object({source_rule=getd(selection,'source_rule',NULL),target_rule=getd(selection,'target_rule',NULL),direction=getd(selection,'direction',NULL)})
  local generic=getd(selection,'generic_rules',nil)
  local list={}
  if generic then for i,x in ipairs(generic) do list[i]=x end else list={value.source_rule,value.target_rule} end
  table.sort(list);value.generic_rules=canon.array(list)
  value.source_id=getd(getd(selection,'source',canon.object({})),'id',NULL)
  value.target_id=getd(getd(selection,'target',canon.object({})),'id',NULL)
  pvalid(value,selection.order)
  return value
end
function P.role(value,order)
  pvalid(value,order)
  local generic={};for i,x in ipairs(value.generic_rules) do generic[i]=x end
  table.sort(generic,function(a,b) return index_of(order,a)<index_of(order,b) end)
  local chosen=value.direction=='first' and generic[1] or generic[#generic]
  for _,key in ipairs({'source','target'}) do if value[key..'_rule']==chosen then return key end end
  value_error('PAIR-POLICY-UNVERIFIED')
end
function P.desired_order(value,order,destination)
  if destination~='source' and destination~='target' then value_error('PAIR-POLICY-UNVERIFIED') end
  local current=P.role(value,order)
  local result=copy_list(order)
  if current~=destination then
    local a,b=index_of(result,value.source_rule),index_of(result,value.target_rule)
    result[a],result[b]=result[b],result[a]
  end
  if P.role(value,result)~=destination then value_error('PAIR-POLICY-UNVERIFIED') end
  return result
end
function P.transition(selection,session_order,destination)
  local identity=P.proof(selection);local before=selection.order
  if not canon.is_array(session_order) or #session_order~=#before or not same_set(session_order,before) then value_error('PAIR-POLICY-UNVERIFIED') end
  if not (same_list(session_order,P.desired_order(identity,before,'source')) or same_list(session_order,P.desired_order(identity,before,'target'))) then
    value_error('PAIR-POLICY-UNVERIFIED')
  end
  local out=merge(identity)
  out.destination_role=destination;out.before_policy_role=P.role(identity,before)
  out.session_order=copy_list(session_order);out.primary_order=P.desired_order(identity,before,'source')
  return out
end
local META_KEYS={source_rule=true,target_rule=true,direction=true,generic_rules=true,source_id=true,target_id=true,destination_role=true,before_policy_role=true,session_order=true,primary_order=true}
function P.metadata(value)
  local ctx=value.pair_transition
  if isnone(ctx) then return nil end
  if not canon.is_object(ctx) then value_error('PAIR-POLICY-UNVERIFIED') end
  local n=0
  for k in pairs(ctx) do if not META_KEYS[k] then value_error('PAIR-POLICY-UNVERIFIED') end;n=n+1 end
  if n~=10 then value_error('PAIR-POLICY-UNVERIFIED') end
  local identity=pvalid(ctx,value.before)
  if identity.source_id~=value.source or identity.target_id~=value.target or (ctx.destination_role~='source' and ctx.destination_role~='target')
     or ctx.before_policy_role~=P.role(identity,value.before) or not same_list(value.after,P.desired_order(identity,value.before,ctx.destination_role)) then
    value_error('PAIR-POLICY-UNVERIFIED')
  end
  for _,key in ipairs({'session_order','primary_order'}) do
    if not canon.is_array(ctx[key]) or #ctx[key]~=#value.before or not same_set(ctx[key],value.before) then value_error('PAIR-POLICY-UNVERIFIED') end
  end
  if not same_list(ctx.primary_order,P.desired_order(identity,value.before,'source')) then value_error('PAIR-POLICY-UNVERIFIED') end
  if not (same_list(ctx.session_order,P.desired_order(identity,value.before,'source')) or same_list(ctx.session_order,P.desired_order(identity,value.before,'target'))) then
    value_error('PAIR-POLICY-UNVERIFIED')
  end
  for _,key in ipairs({'restored_order','restore_target_order'}) do
    local restored=value[key]
    if not isnone(restored) and not T.in_orders(restored,value.before,ctx.primary_order,ctx.session_order) then value_error('PAIR-POLICY-UNVERIFIED') end
  end
  return ctx
end
function P.current_order(value)
  if value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE' then return value.after end
  if value.phase=='ROLLED-BACK' then return getd(value,'restored_order',value.before) end
  return nil
end
function P.current_role(value)
  local ctx=P.metadata(value);local order=P.current_order(value)
  if ctx~=nil and order~=nil then return P.role(ctx,order) end
  return nil
end
function P.state_order_matches(state,value,live_order,live_hash)
  local ok,ctx=pcall(P.metadata,value)
  if not ok then return false end
  if same_list(live_order,state.order) and live_hash==state.policy_hash and (value.phase==nil or value.phase=='ROLLED-BACK') then return true end
  local identity=getd(state,'policy_roles',nil)
  if ctx==nil or not same_list(ctx.session_order,state.order) or value.hash~=state.policy_hash then return false end
  if identity~=nil then for key,item in pairs(identity) do if canon.encode(getd(ctx,key,NULL))~=canon.encode(item) then return false end end end
  local current=P.current_order(value)
  return current~=nil and same_list(live_order,current) and live_hash==value.hash
end

-- a12-64 (F6a): state_order_matches for a pair AT REST (no journal) whose traffic is held on the
-- reserve (owner policy hold_reserve after a Stop/Start): GL's live order may put the reserve rule where the session order has the
-- source rule (the two pair rules swapped, every other rule in its place, the same policy hash). Any other difference is an outside
-- edit and does not match. Python: pair_policy.rest_order_matches.
function P.rest_order_matches(state,value,live_order,live_hash)
  if P.state_order_matches(state,value,live_order,live_hash) then return true end
  -- a12-65 (P1): the same rest with the previous transaction's journal closed ROLLED-BACK
  if not isnone(value.phase) and value.phase~='ROLLED-BACK' then return false end
  local old=state.order
  local roles=getd(state,'policy_roles',nil)
  if live_hash~=state.policy_hash or type(old)~='table' or type(live_order)~='table' or #old~=#live_order or not canon.is_object(roles) then return false end
  local a,b
  for i,x in ipairs(old) do if x==roles.source_rule then a=i end;if x==roles.target_rule then b=i end end
  if roles.source_rule==roles.target_rule or a==nil or b==nil then return false end
  local swapped=copy_list(old)
  swapped[a],swapped[b]=swapped[b],swapped[a]
  return same_list(live_order,swapped)
end

------------------------------------------------------------------------------------------------------
-- state files
------------------------------------------------------------------------------------------------------
function M.paths(env) return env.runtime..'/pair-auto-control.json',env.persist..'/pair-auto-state.json',env.persist..'/pair-auto-budget.json' end

function M.state_interfaces(data)
  local managed=canon.is_object(data) and data.interfaces or nil
  if isnone(managed) then return M.INTERFACES end
  if not canon.is_object(managed) then value_error('PAIR-STATE-UNVERIFIED') end
  local count=0
  for name,proto in pairs(managed) do
    if not ((string.find(name,'^wgclient[1-9]%d*$') and proto=='wgclient') or (string.find(name,'^ovpnclient[1-9]%d*$') and proto=='ovpnclient')) or #name>14 then
      value_error('PAIR-STATE-UNVERIFIED')
    end
    count=count+1
  end
  if count~=2 then value_error('PAIR-STATE-UNVERIFIED') end
  return managed
end

-- F-155-4 (fault matrix 08.11.2026): flash full or read-only. A record that ENDS or HOLDS a session is kept in RAM when
-- its flash write fails (durable.write raised): read_state prefers it for the same session, the status names
-- STORAGE_CODE, the next successful flash write removes it; a starting or running record still raises. Python:
-- pair_auto.save / read_state.
M.RAM_STATE='pair-auto-state.ram.json'
M.STORAGE_CODE='PAIR-STATE-FLASH-UNWRITABLE'
M.ENDING={STOPPING=true,STOPPED=true,HELD=true,FAILED=true}
local storage_logged=false
-- durable.write prefixes every failure with 'durable: ' (open/write/fsync/rename on ENOSPC, EROFS, EIO)
function M.storage_error(err) return type(err)=='string' and string.sub(err,1,9)=='durable: ' end

local checked
function M.read_state(env)
  local _,path=M.paths(env)
  if env.run.fs.unsafe and env.run.fs.unsafe(path) then value_error('PAIR-STATE-UNVERIFIED') end
  local data=checked(env,ctl.read_json(env.run,path,canon.object({})))
  -- a damaged RAM copy is ignored: flash stays the source of truth
  local ok,ram=pcall(function() return checked(env,ctl.read_json(env.run,env.runtime..'/'..M.RAM_STATE,canon.object({}))) end)
  if ok and next(ram)~=nil and M.ENDING[ram.phase] and ram.storage_error==M.STORAGE_CODE and (next(data)==nil or data.id==ram.id) then return ram end
  return data
end

checked=function(env,envelope)
  if canon.is_object(envelope) and next(envelope)==nil then return canon.object({}) end
  local data=canon.is_object(envelope) and envelope.data or nil
  local managed
  if canon.is_object(data) then managed=M.state_interfaces(data) else managed={} end
  local PH={STARTING=true,RUNNING=true,STOPPING=true,HELD=true,STOPPED=true,FAILED=true}
  if not canon.is_object(data) or envelope.sha256~=canon.digest(data) or not PH[data.phase] or not ctl.hex(data.id,32)
     or not canon.is_array(data.owned) or not canon.is_object(data.before_flags) or not ctl.hex(data.network_identity,64) then
    value_error('PAIR-STATE-UNVERIFIED')
  end
  for _,x in ipairs(data.owned) do if type(x)~='string' or not managed[x] then value_error('PAIR-STATE-UNVERIFIED') end end
  if not distinct(data.owned) then value_error('PAIR-STATE-UNVERIFIED') end
  local flags=0
  for k,v in pairs(data.before_flags) do
    if not managed[k] or (v~='0' and v~='1') then value_error('PAIR-STATE-UNVERIFIED') end
    flags=flags+1
  end
  local mcount=0;for _ in pairs(managed) do mcount=mcount+1 end
  if flags~=mcount then value_error('PAIR-STATE-UNVERIFIED') end
  if data.protected_static~=nil then
    local ps=data.protected_static
    if not canon.is_object(ps) or ps.firewall==nil or not ctl.hex(ps.firewall,64) then value_error('PAIR-STATE-UNVERIFIED') end
    for k in pairs(ps) do if k~='firewall' then value_error('PAIR-STATE-UNVERIFIED') end end
  end
  if data.kept~=nil or data.kept_flags~=nil or data.kept_at~=nil or data.kept_tx~=nil then
    -- the boot handover (M.boot_keep): only on a STOPPED session, owned clients with their flags before the session;
    -- kept_tx: kept for the restart Start after this supervisor's forward resume of that transaction (no boot)
    local kept,kf=data.kept,data.kept_flags
    if data.phase~='STOPPED' or not canon.is_array(kept) or #kept==0 or not canon.is_object(kf) or not finite(data.kept_at) or num(data.kept_at)<0
       or (data.kept_tx~=nil and not ctl.hex(data.kept_tx,32)) then
      value_error('PAIR-STATE-UNVERIFIED')
    end
    for _,x in ipairs(kept) do if type(x)~='string' or not managed[x] or (kf[x]~='0' and kf[x]~='1') then value_error('PAIR-STATE-UNVERIFIED') end end
    if not distinct(kept) then value_error('PAIR-STATE-UNVERIFIED') end
    local n=0;for _ in pairs(kf) do n=n+1 end
    if n~=#kept then value_error('PAIR-STATE-UNVERIFIED') end
  end
  if data.clients_kept~=nil then
    -- Option A (M.release_clients): the clients an owner Stop left as they were; only on a STOPPED session
    local kept=data.clients_kept
    if data.phase~='STOPPED' or not canon.is_array(kept) or not distinct(kept) then value_error('PAIR-STATE-UNVERIFIED') end
    for _,x in ipairs(kept) do if type(x)~='string' or not managed[x] then value_error('PAIR-STATE-UNVERIFIED') end end
  end
  if data.handover~=nil then
    -- the boot handover on the reserve (M.boot_handover): only on a STOPPED session, its own order and policy;
    -- readopt (RN, M.reserve_readopt): true when the session left the reserve route to its re-adopted successor
    local h=data.handover
    local ok=data.phase=='STOPPED' and canon.is_object(h) and ctl.hex(h.tx,32) and h.policy_hash==data.policy_hash and canon.is_array(h.order)
      and canon.is_array(data.order) and same_list(h.order,data.order) and finite(h.at) and num(h.at)>=0 and (h.readopt==nil or h.readopt==true)
      and (h.fallback==nil or h.fallback==true)  -- a12-70 (A70-HANG B): the hold fallback's handover (pair.fallback_handover)
    if ok then local n=0;for _ in pairs(h) do n=n+1 end;ok=n==4+(h.readopt==nil and 0 or 1)+(h.fallback==nil and 0 or 1) end
    if not ok then value_error('PAIR-STATE-UNVERIFIED') end
  end
  if data.manual_hold~=nil and data.manual_hold~='source' and data.manual_hold~='target' then value_error('PAIR-MANUAL-HOLD-UNVERIFIED') end
  local mhs=data.manual_hold_source
  if mhs~=nil and mhs~='manual' and mhs~='test' and mhs~='programmatic' and mhs~='unknown' then value_error('PAIR-MANUAL-HOLD-UNVERIFIED') end
  if data.policy_roles~=nil then
    local ok=pcall(pvalid,data.policy_roles,data.order)
    if not ok then value_error('PAIR-STATE-UNVERIFIED') end
  end
  if data.selected_policy~=nil then
    local s=data.selected_policy
    local ok=canon.is_object(s) and s.hash==data.policy_hash and (s.role=='source' or s.role=='target') and finite(s.since) and num(s.since)>0
    if ok then local n=0;for _ in pairs(s) do n=n+1 end;ok=n==4 and s.order~=nil end
    if ok then local rok,role=pcall(P.role,data.policy_roles,s.order);ok=rok and role==s.role end
    if not ok then value_error('PAIR-STATE-UNVERIFIED') end
  end
  if data.manual_selection~=nil then
    local s=data.manual_selection
    local ok=canon.is_object(s) and ctl.hex(s.request_id,32) and (s.role=='source' or s.role=='target') and s.role==data.manual_hold
      and canon.is_array(s.order) and s.hash==data.policy_hash and canon.is_array(data.order) and #s.order==#data.order and same_set(s.order,data.order)
      and ctl.hex(s.vendor_identity,64) and canon.is_object(s.profiles)
    if ok then local n=0;for _ in pairs(s) do n=n+1 end;ok=n==6 end
    if ok then
      local n=0
      for key,profile in pairs(s.profiles) do
        n=n+1
        if (key~='source' and key~='target') or not canon.is_object(profile) or canon.encode(M.profile_identity(env,profile) or NULL)~=canon.encode(profile) then ok=false end
      end
      ok=ok and n==2
    end
    if not ok then value_error('PAIR-STATE-UNVERIFIED') end
  end
  return data
end

-- a12-24 review G1: the RAM mark {boot_id, id} of the session record written RUNNING in THIS boot (a record still RUNNING from the
-- boot before a power cut has none). carry_session_phase counts RUNNING only with it. Python: pair_auto.SESSION_RUN_FILE
M.SESSION_RUN_FILE='carry-session-run.json'
local function session_run_mark(env,state)
  if state.phase~='RUNNING' then return end
  pcall(function()
    ctl.write_json(env.run,env.runtime..'/'..M.SESSION_RUN_FILE,canon.object({boot_id=M.carry_boot_id(env),id=state.id}))
  end)
end
function M.save(env,state)
  local _,path=M.paths(env)
  state.storage_error=nil
  local ok,err=pcall(ctl.write_json,env.run,path,canon.object({data=state,sha256=canon.digest(state)}))
  if ok then pcall(env.run.fs.remove or os.remove,env.runtime..'/'..M.RAM_STATE);session_run_mark(env,state);return end
  if not (M.ENDING[state.phase] and M.storage_error(err)) then error(err,0) end
  state.storage_error=M.STORAGE_CODE
  ctl.write_json(env.run,env.runtime..'/'..M.RAM_STATE,canon.object({data=state,sha256=canon.digest(state)}))
  if not storage_logged then
    storage_logged=true
    pcall(require('durable').log,M.STORAGE_CODE..': '..tostring(state.phase)..' kept in RAM ('..string.sub(tostring(err),10,120)..')')
  end
end

function M.intent(env)
  local path=M.paths(env)
  local row=ctl.read_json(env.run,path,canon.object({}))
  if not canon.is_object(row) then value_error('PAIR-INTENT-UNVERIFIED') end
  if next(row)~=nil and ((row.mode~='on' and row.mode~='off') or type(row.revision)~='string' or not finite(row.time)) then value_error('PAIR-INTENT-UNVERIFIED') end
  return row
end

function M.stop_locked(env,revision,request_source)
  ctl.write_json(env.run,(M.paths(env)),canon.object({mode='off',revision=revision,time=fwall(env),request_source=ctl.normalize_request_source(request_source or 'programmatic')}))
end

-- pair_auto.budget: the ledger lives longer than the rate limit looks back (the flap damping remembers failovers);
-- LEDGER_SIZE bounds the file, failovers older than RATE_MEMORY give way first.
M.RATE_MEMORY=900;M.LEDGER_MEMORY=14400;M.LEDGER_SIZE=15
function M.budget(events,now,window,limit)
  window=window or 900;limit=limit or 3
  if not canon.is_array(events) or #events>16 or not finite(now) then value_error('PAIR-BUDGET-UNVERIFIED') end
  local values={}
  for i,x in ipairs(events) do
    local v=num(x)
    if not v or not finite(v) or v<0 then value_error('PAIR-BUDGET-UNVERIFIED') end
    values[i]=math.min(v,now)
  end
  if type(window)~='number' or window%1~=0 or window<60 or window>900 or type(limit)~='number' or limit%1~=0 or limit<1 or limit>10 then value_error('PAIR-BUDGET-UNVERIFIED') end
  local recent,older={},{}
  for _,x in ipairs(values) do
    if now-x<M.RATE_MEMORY then recent[#recent+1]=x elseif now-x<M.LEDGER_MEMORY then older[#older+1]=x end
  end
  table.sort(recent);table.sort(older)
  local count=0
  for _,x in ipairs(recent) do if now-x<window then count=count+1 end end
  local out={}
  for i=#older-math.max(0,M.LEDGER_SIZE-#recent)+1,#older do
    if i>=1 then out[#out+1]=canon.float(older[i]) end
  end
  for _,x in ipairs(recent) do out[#out+1]=canon.float(x) end
  return canon.array(out),count<limit and #recent<16
end

-- BH3-03 (bug hunt 07.11.2026), twin of pair_auto.charge_clock/effective_events/clock_note: after a backward clock step
-- the clamped future stamps kept the cooldown spacing from ever elapsing (every failover PAIR-RATE-LIMIT for the size of
-- the step). Ages are measured on the monotonic clock of this boot (RAM note: uptime second + boot_id of each charge); a
-- stamp more than CLOCK_SKEW s in the future without a note (another boot, an old ledger) is as old as the current uptime:
-- at most one cooldown from now. The wall age still wins when it is larger (tests/budget_clock_cases.json).
M.CLOCK_SKEW=120;M.CLOCK_NAME='pair-budget-clock.json';M.BOOT_ID='/proc/sys/kernel/random/boot_id'
function M.boot_clock(env)
  local okc,up=pcall(env.run.clock)
  up=okc and num(up) or nil
  if not up or not finite(up) or up<0 then return nil,nil end
  local okb,text=pcall(env.run.fs.read,M.BOOT_ID)
  local boot=okb and type(text)=='string' and string.match(text,'^%s*([0-9a-f%-]+)%s*$') or nil
  if not boot or #boot<8 or #boot>64 then return nil,nil end
  return up,boot
end
function M.charge_clock(events,record,now,uptime,boot)
  if not canon.is_array(events) then return events end
  local out={}
  if not (type(uptime)=='number' and finite(uptime) and uptime>=0 and finite(now)) then
    for i,x in ipairs(events) do out[i]=x end
    return canon.array(out)
  end
  local noted={}
  if canon.is_object(record) and type(boot)=='string' and boot~='' and record.boot==boot and canon.is_array(record.at) then
    for _,p in ipairs(record.at) do
      if canon.is_array(p) and #p==2 then
        local w,u=num(p[1]),num(p[2])
        if w and u and finite(w) and finite(u) and u>=0 then noted[w]=u end
      end
    end
  end
  for i,x in ipairs(events) do
    local v=num(x)
    if not v or not finite(v) or v<0 then out[i]=x
    else
      local age,bound=now-v,nil
      if noted[v] then if uptime>=noted[v] then bound=uptime-noted[v] end
      elseif age< -M.CLOCK_SKEW then bound=uptime end
      if bound and bound>age then out[i]=canon.float(now-bound) else out[i]=x end
    end
  end
  return canon.array(out)
end
function M.effective_events(env,ledger,now)
  local events=canon.is_object(ledger) and ledger.events or nil
  local up,boot=M.boot_clock(env)
  if not up then return events end
  local record=ctl.read_json_safe(env.run,env.runtime..'/'..M.CLOCK_NAME,canon.object({}))
  return M.charge_clock(events,record,now,up,boot)
end
function M.clock_note(env,events,stamp)
  local up,boot=M.boot_clock(env)
  if not up then return end
  pcall(function()
    local record=ctl.read_json_safe(env.run,env.runtime..'/'..M.CLOCK_NAME,canon.object({}))
    local present={}
    for _,x in ipairs(events) do local v=num(x);if v then present[v]=true end end
    local at={}
    if canon.is_object(record) and record.boot==boot and canon.is_array(record.at) then
      for _,p in ipairs(record.at) do
        if canon.is_array(p) and #p==2 and num(p[1]) and present[num(p[1])] and num(p[1])~=stamp then at[#at+1]=p end
      end
    end
    at[#at+1]=canon.array({canon.float(stamp),canon.float(up)})
    local list={}
    for i=math.max(1,#at-15),#at do list[#list+1]=at[i] end
    ctl.write_json(env.run,env.runtime..'/'..M.CLOCK_NAME,canon.object({boot=boot,at=canon.array(list)}))
  end)
end

-- Flap damping (MT3000 flap test 02.11.2026, primary 60 s down / 120 s up): the rolling attempt limit used to
-- block the FAILOVER, so after three switches traffic stayed on a dead primary while every recovery still
-- returned after ~70 s. Like RFC 2439/7196 route-flap damping and BFD/VRRP hold-down, leaving a failed
-- primary is never limited (only the cooldown spacing bounds retries of a failed attempt); the RETURN is
-- damped instead. HOLD_CAP is the longest primary stability the settings allow (RANGES.primary_stable).
M.HOLD_CAP=600
M.PENALTY=1000
-- flap_model 'halflife' (RFC 2439 penalty, study wave 3): pair_auto.halflife_hold, replayed from the ledger on every call.
function M.halflife_hold(events,now,recovery)
  local half,stable,reuse=recovery.flap_halflife,recovery.primary_stable,recovery.flap_reuse
  local stamps={}
  for _,x in ipairs(events) do local v=num(x);if v and v<=now then stamps[#stamps+1]=v end end
  table.sort(stamps)
  local penalty,last,suppressed=0.0,nil,false
  for _,stamp in ipairs(stamps) do
    penalty=last and penalty*0.5^((stamp-last)/half) or 0.0
    if suppressed and penalty<reuse then suppressed=false end
    penalty=penalty+M.PENALTY;last=stamp
    if penalty>recovery.flap_suppress then suppressed=true end
  end
  if not last then return stable end
  penalty=penalty*0.5^((now-last)/half)
  if not suppressed or penalty<reuse then return stable end
  return math.floor(math.min(M.HOLD_CAP,math.max(stable,stable+half*math.log(penalty/reuse)/math.log(2))))
end
-- Seconds the primary must be stably healthy before Auto returns to it. flap_model 'double' (default): primary_stable
-- below flap_limit failovers within flap_window minutes; the failover that reaches the limit, and every further one,
-- doubles it (capped); failovers ageing out of the window decay it. 'halflife': M.halflife_hold.
-- Twin: pair_auto.return_hold (flap_damping_cases.json).
function M.return_hold(events,now,recovery)
  if recovery.flap_model=='halflife' then return M.halflife_hold(events,now,recovery) end
  local window=recovery.flap_window*60
  local count=0
  for _,x in ipairs(events) do local v=num(x);if v and now-v>=0 and now-v<window then count=count+1 end end
  local excess=count-recovery.flap_limit+1
  if excess<=0 then return recovery.primary_stable end
  return math.floor(math.min(M.HOLD_CAP,recovery.primary_stable*2^math.min(excess,6)))
end

-- Aborted failover retry (MT3000 59-cycle primary-drop soak 03-04.11.2026, 2.1.0-alpha7, cycle 28): the failover was
-- dispatched (APPLYING, ledger charged), apply_steps' first diagnostic saw VENDOR-WORKER-QUIET-UNVERIFIED and the
-- transaction rolled back before any switch; the charge stayed, so the next failover waited the whole cooldown spacing
-- (PAIR-RATE-LIMIT, ~60 s) while the primary was dead: traffic moved after 84 s instead of 20-35 s. A failover refused
-- by a transient vendor state (M.ABORT_REFUND_CODES) whose journal is verifiably ROLLED-BACK and never COMMITTED is not
-- a switch: its charge is refunded (neither the cooldown spacing nor the flap damping counts it) and the abort is kept
-- under 'aborted'. While the primary stays failed the retry waits RETRY_BASE*2^(n-1) s after the n-th consecutive
-- abort, capped at max(cooldown, min_dwell): 5, 10, 20, 40, 60 s - prompt, never hot. Every vendor gate stays as it
-- was: a busy vendor worker still refuses the switch itself. Twin: pair_auto.retry_wait / refund_abort
-- (tests/vendor_retry_cases.json).
M.ABORT_REFUND_CODES={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true}
-- a12-72c E12 (Python: pair_auto.REAPPLY_REFUND_CODES / CODE_TAG): the repair of a missing route-policy graph that the child refused before it wrote
-- anything is no switch either; TRANSACTION-EXPIRED joins the refundable codes for that path only.
M.REAPPLY_REFUND_CODES={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true,['TRANSACTION-EXPIRED']=true}
M.CODE_TAG={['TRANSACTION-EXPIRED']='TRANSACTION-EXPIRED VPN-PAIR-231 (005-001-231)',['VENDOR-WORKER-BUSY']='VENDOR-WORKER-BUSY VPN-SRV-042 (005-010-042)'}
M.RETRY_BASE=5
M.ABORT_KEEP=16
-- The ledger's 'aborted' stamps inside the 900 s ledger window, oldest first, at most ABORT_KEEP. Lenient: a damaged
-- entry is dropped (the next refund writes a clean list); a missing key is no abort.
function M.abort_stamps(raw,now)
  local kept={}
  if not canon.is_array(raw) then return kept end
  for _,x in ipairs(raw) do
    local v=num(x)
    -- BH3-03: a stamp more than CLOCK_SKEW s in the future predates a backward clock step: dropped, not clamped
    if v and finite(v) and v>=0 and now-v<900 and v-now<=M.CLOCK_SKEW then kept[#kept+1]=math.min(v,now) end
  end
  table.sort(kept)
  local out={}
  for i=math.max(1,#kept-M.ABORT_KEEP+1),#kept do out[#out+1]=kept[i] end
  return out
end
-- Seconds before a failover aborted by the vendor may be dispatched again (0: now). Only the aborts after the last
-- charged switch count (a completed switch ends the series).
function M.retry_wait(aborted,events,now,recovery)
  local last=nil
  for _,x in ipairs(events or {}) do local v=num(x);if v and (last==nil or v>last) then last=v end end
  local recent={}
  for _,x in ipairs(M.abort_stamps(aborted,now)) do if last==nil or x>last then recent[#recent+1]=x end end
  if #recent==0 then return 0 end
  local wait=math.min(math.max(recovery.cooldown,recovery.min_dwell),M.RETRY_BASE*2^math.min(#recent-1,8))
  return math.max(0,recent[#recent]+wait-now)
end
local function ledger_events(env,now)
  local _,_,path=M.paths(env)
  local ledger=ctl.read_json(env.run,path,canon.object({events=canon.array({})}))
  if not canon.is_object(ledger) then return NULL end
  return M.effective_events(env,ledger,now) or NULL  -- BH3-03: ages on the monotonic clock of this boot
end
-- What flap damping counts (review 04.11.2026, finding 5). The ledger's events are every charge, the rate limit and the
-- cooldown need them all; the return of the pair_return path, a kernel repair and a manual switch are charges too but no
-- failovers, and the documented hold (240 s for two failovers in an hour) was reached by one failover and one of those.
-- They are listed under 'others'. A ledger written before this key has none: every charge counts, as it did.
-- Python: pair_auto.failover_events.
-- a12-72e (E7): of those failovers only the real flaps count (M.flap_events, the ledger's 'returns'); window = flap_window in s.
function M.failover_events(events,ledger,window)
  local others=canon.is_object(ledger) and ledger.others or nil
  local failovers=events
  if canon.is_array(others) then
    local skip,out={},{}
    for _,x in ipairs(others) do local v=num(x);if v then skip[v]=true end end
    for _,x in ipairs(events) do if not skip[num(x)] then out[#out+1]=x end end
    failovers=canon.array(out)
  end
  return M.flap_events(failovers,M.ledger_returns(ledger),window)
end
-- a12-72e (E7, stand -72d 24.11: the return S4 took 283-364 s with primary_stable 120 s; Python: pair_auto.flap_events / ledger_returns /
-- ledger_return): a flap is a primary that failed AGAIN after the traffic was returned to it - a failover counts towards the damping only when a
-- return lies between the previous failover and it, no longer than flap_window before it. The first failover of an outage never counts; a
-- ledger without 'returns' (written before a12-72e): every failover counts, as it did.
M.RETURNS_KEEP=16
function M.ledger_returns(ledger)
  local raw=canon.is_object(ledger) and ledger.returns or nil
  if not canon.is_array(raw) then return nil end
  local out={}
  for _,x in ipairs(raw) do local v=num(x);if v and finite(v) and v>=0 then out[#out+1]=v end end
  table.sort(out)
  return out
end
function M.flap_events(failovers,returns,window)
  if returns==nil or type(failovers)~='table' then return failovers end
  local stamps={}
  for _,x in ipairs(failovers) do local v=num(x);if v and finite(v) then stamps[#stamps+1]=v end end
  table.sort(stamps)
  local out,prev={},nil
  for _,f in ipairs(stamps) do
    for _,r in ipairs(returns) do
      if (prev==nil or r>prev) and r<f and (window==nil or f-r<=window) then out[#out+1]=f;break end
    end
    prev=f
  end
  return canon.array(out)
end
-- the 'returns' a ledger rewrite keeps (nil: the ledger had none, the key stays absent)
function M.returns_kept(ledger,now)
  local kept=M.ledger_returns(ledger)
  if kept==nil then return nil end
  local recent={}
  for _,x in ipairs(kept) do if now-x>=0 and now-x<M.LEDGER_MEMORY then recent[#recent+1]=x end end
  local out={}
  for i=math.max(1,#recent-M.RETURNS_KEEP+1),#recent do out[#out+1]=canon.float(recent[i]) end
  return out
end
local function ledger_row(env)
  local _,_,path=M.paths(env)
  local ledger=ctl.read_json(env.run,path,canon.object({events=canon.array({})}))
  return canon.is_object(ledger) and ledger or canon.object({})
end
-- a12-38: true while fewer than attempt_limit switches of the ledger happened inside attempt_window (the priority_channel limit);
-- an unreadable ledger pauses. Python: pair_auto.priority_room
function M.priority_room(env,settings,now)
  local recovery=M.recovery_normalized(settings)
  local ok,allowed=pcall(function()
    local _,room=M.budget(M.effective_events(env,ledger_row(env),now) or NULL,now,recovery.attempt_window*60,recovery.attempt_limit)
    return room
  end)
  return ok and allowed==true
end
-- a12-38: the pass would move onto the priority channel but the limit pauses it. Python: pair_auto.priority_paused
function M.priority_paused(priority,room,on_reserve,on_primary,reserve_healthy)
  if priority==nil or room then return false end
  return (priority=='source' and on_reserve==true) or (priority=='target' and on_primary==true and reserve_healthy==true)
end
-- return_hold from the persistent failover ledger; an unreadable ledger holds the longest.
function M.ledger_hold(env,settings,now)
  local recovery=M.recovery_normalized(settings)
  local ok,events=pcall(function()
    local ledger=ledger_row(env)
    return M.failover_events((M.budget(M.effective_events(env,ledger,now) or NULL,now,recovery.attempt_window*60,recovery.attempt_limit)),ledger,recovery.flap_window*60)
  end)
  if not ok then return M.HOLD_CAP end
  return M.return_hold(events,now,recovery)
end
-- a12-37 NO BOOT FAST RETURN (owner decision 16.11.2026 ~09:27; replaces the a12-21 BOOT FAST RETURN of 13.11.2026): "the
-- internet is given - keep the working channel; the move to the primary only after the stabilisation and only if the settings
-- choose it". After a power-on the planned return from a HEALTHY reserve waits the usual damped hold (K2) as at any other time;
-- hold_reserve keeps a working reserve; the rescue is unchanged. Evidence: MT3000 plug P23 on alpha12-35 (nt10-plugp233329): the one
-- undamped boot return was refused KERNEL-POLICY-UNVERIFIED, spent, then the damped 600 s (rto 735.2 s). boot_return_hold /
-- boot_return_now always answer the hold (never fast): the a12-22 users (cleanup_hold_fast, boot_hold, boot_primary_wait) behave
-- as without the exception; pair-boot-return.json is neither read nor written (boot_return_used / boot_return_mark: no caller).
-- Python: pair_auto.boot_return_hold / boot_return_now.
M.BOOT_RETURN_WINDOW=300
M.BOOT_RETURN_FILE='pair-boot-return.json'
local BOOT_RETURN_STATES={returning=true,spent=true,aborted=true}
local BOOT_RETURN_USED={returning=true,spent=true}
M.boot_return_memo={}  -- boot_id -> state in this process (a failed RAM write still spends it here; Python: _boot_return_memo)
function M.boot_return_hold(hold,recovery,uptime,used)
  return hold  -- a12-37: no boot exception
end
function M.boot_return_used(env)
  local okb,boot=pcall(M.carry_boot_id,env)
  if not okb or type(boot)~='string' or boot=='' then return true end
  if BOOT_RETURN_USED[M.boot_return_memo[boot] or ''] then return true end
  local ok,marker=pcall(ctl.read_json,env.run,env.runtime..'/'..M.BOOT_RETURN_FILE,NULL)
  if not ok then return true end
  if marker==NULL or marker==nil then return false end
  if not canon.is_object(marker) or type(marker.state)~='string' or not BOOT_RETURN_STATES[marker.state] then return true end
  return marker.boot_id==boot and BOOT_RETURN_USED[marker.state]==true
end
-- -> hold, false: a12-37, no boot fast return; nothing is read (no uptime, no marker)
function M.boot_return_now(env,hold,settings)
  return hold,false
end
-- record this boot's fast return ('returning', 'spent' or 'aborted'): process memo + RAM marker + one boot step line (none when
-- quiet: a12-22, the boot cleanup's passes that may only hold); never raises
function M.boot_return_mark(env,state,detail,quiet)
  local okb,boot=pcall(M.carry_boot_id,env)
  if not okb or type(boot)~='string' or boot=='' then return end
  M.boot_return_memo[boot]=state
  local okc,up=pcall(env.run.clock)
  if not okc or type(up)~='number' then up=nil end
  local text=detail and string.sub(tostring(detail),1,96) or nil
  pcall(function()
    local row=canon.object({boot_id=boot,state=state,at=up and canon.float(up) or NULL})
    if text and text~='' then row.detail=text end
    ctl.write_json(env.run,env.runtime..'/'..M.BOOT_RETURN_FILE,row)
  end)
  if up and quiet~=true then pcall(function() require('durable').boot_step(up,'boot fast return '..state..((text and text~='') and ' '..text or '')) end) end
end
-- a12-22 NO RESERVE DETOUR AT THE BOOT (owner 13.11.2026: once the LAN client is online after a power cut it is never interrupted
-- again). MT3000 plug P3 x2 on alpha12-20 (power cut in RESTORING): the journal COMMITTED on the reserve, the own carry on the healthy
-- primary from ~70 s; boot_handover rebuilt the reserve-first graph at ~102 s, the carry followed GL onto the reserve, the session
-- adopted it and returned ~70 s later (FLOW-RESET-DONE 92-119 LAN flows, 1.5-3.1 s client gaps). Now the boot's one K2 exception
-- (the fast return) is also the hold of the boot cleanup (M.cleanup_hold_fast) and of handover_check (M.boot_hold), and while the own
-- carry rides the saved primary the handover is refused BOOT-CARRY-PRIMARY-WAIT before the reserve-first rebuild, for at most
-- primary_stable + BOOT_PRIMARY_SLACK s from the carry start: the cleanup's finish_committed returns to the proven primary, the
-- restore builds the graph primary-first and the carry goes by SESSION-GL onto the same tunnel. Otherwise today's path.
-- Python: pair_auto.boot_hold / boot_primary_wait / cleanup_hold_fast.
M.BOOT_PRIMARY_SLACK=60
M.BOOT_PRIMARY_WAIT='BOOT-CARRY-PRIMARY-WAIT'
-- a12-38 KEEP THE WORKING CHANNEL AT THE BOOT (owner decision 16.11.2026 ~09:50; MT3000 plug P23 nt10-plugp233329 on -35: the own carry
-- on the healthy primary followed GL onto the reserve of the COMMITTED journal at 124 s, FLOW-RESET-MOVED 45 flows, the ledger damped).
-- The wait applies with any ledger and under every return policy but priority_channel on the reserve; the cleanup accepts the working
-- primary (finish_committed's verified restore with primary_stable, not pinned by hold_reserve); own_step does not follow GL meanwhile.
-- One line BOOT_PRIMARY_KEPT. Python: pair_auto.BOOT_PRIMARY_KEPT / boot_keeps_primary / boot_keeps_carry / cleanup_keeps_primary.
M.BOOT_PRIMARY_KEPT='BOOT-CARRY-PRIMARY-KEPT'
-- a12-48 EXPERIMENT SWITCHES (stand-only, lab_switch.lua; every default = -47). Python: pair_auto._lab / _lab_action
local function lab_get(name,default)
  local ok,lab=pcall(require,'lab_switch')
  if not ok then return default end
  local gok,value=pcall(lab.get,name)
  if gok and value~=nil then return value end
  return default
end
local function lab_action(name,detail,every)
  local ok,lab=pcall(require,'lab_switch')
  if ok then return lab.action(name,detail,every) end
  return false
end
M.lab_get=lab_get
function M.boot_keeps_primary(recovery)
  if lab_get('boot_keep_primary',true)~=true then  -- a12-48 H8 (lab.boot_keep_primary 0): the -37 path, the reserve-first rebuild
    lab_action('boot_keep_primary','the boot does not keep the working primary carry',0)
    return false
  end
  return M.priority_role(recovery)~='target'
end
-- -> hold, fast, damped: the damped ledger hold, or primary_stable by this boot's unused fast return (M.boot_return_now)
function M.boot_hold(env,settings,now)
  local damped=M.ledger_hold(env,settings,now or env.run.wall())
  local hold,fast=M.boot_return_now(env,damped,settings)
  return hold,fast,damped
end
-- true while boot_handover waits for the primary proof instead of building the reserve-first graph; read-only, never raises
function M.boot_primary_wait(env,state,value,context)
  local ok,result=pcall(function()
    if context==nil or type(state)~='table' or type(value)~='table' then return false end
    if P.current_role(value)~='target' or not same_list(context.session_order,state.order) then return false end
    local source=value.source
    local marker=M.carry_marker(env)
    if not (type(marker)=='table' and marker.own==true and type(source)=='string' and source~='' and marker.carrier==source) then return false end
    if M.owner_stop(env,state,nil)~=false then return false end
    local settings=env.backend.policy().settings
    local recovery=M.recovery_normalized(settings)
    if not M.boot_keeps_primary(recovery) then return false end  -- a12-38 (was: hold_reserve)
    local up=env.run.clock();local own_at=num(marker.own_at)
    -- a12-40 (Nano round 9, boot-return-window-cap): the carry START lies in the boot window, not the current uptime (primary_stable
    -- 300 could never be accepted before uptime 300 s). Python: pair_auto.boot_primary_wait
    if type(up)~='number' or up~=up or up<0 then return false end
    if type(own_at)~='number' or own_at~=own_at or own_at<0 or own_at>M.BOOT_RETURN_WINDOW then return false end
    if up-own_at<0 or up-own_at>=recovery.primary_stable+M.BOOT_PRIMARY_SLACK then return false end
    -- the carry has no GL graph to follow while it waits: only a healthy primary is worth the wait, a failing one takes today's
    -- reserve-first rebuild at once (the carry follows GL onto the reserve)
    return env.backend.health(source)==true  -- a12-38: no damped-ledger exit any more (was: boot_hold <= primary_stable)
  end)
  return ok and result==true
end
-- a12-38: own_step's view of boot_primary_wait (reads the session record and the journal itself); read-only, never raises
function M.boot_keeps_carry(env)
  local ok,result=pcall(function()
    local value=T.journal_read(env)
    if type(value)~='table' or (value.phase~='COMMITTED' and value.phase~='HELD-ON-RESERVE') then return false end
    return M.boot_primary_wait(env,M.read_state(env),value,P.metadata(value))
  end)
  return ok and result==true
end
-- a12-53 (X1, private/A1252-X1-REVIEW.ru.md): the journal was closed by the cleanup bound while the own carry rode the healthy primary
-- (rollback.release_unready_reserve, carrier 'source': the explicit field bound_carry = the source id); that close rebuilt GL reserve-first
-- onto the reserve that was not connected. true while the journal is still that ROLLED-BACK close and the active carry is on the named
-- carrier: pair_own.lua then releases only onto GL's proven first tunnel. A journal without the field, any new journal, the carry on
-- another tunnel: false (as before). Read-only, never raises. Python: pair_auto.bound_keeps_carry
function M.bound_keeps_carry(env,marker)
  local ok,result=pcall(function()
    local R=require('rollback')
    local value=T.journal_read(env)
    if type(value)~='table' or value.phase~='ROLLED-BACK' or value.reason~=R.CLEANUP_BOUND_REASON then return false end
    local carrier=value[R.BOUND_CARRY_FIELD]
    return type(carrier)=='string' and carrier~='' and carrier==value.source and type(marker)=='table' and marker.own==true
      and marker.carrier==carrier
  end)
  return ok and result==true
end
-- a12-38: the cleanup accepts the working primary carry (not after an owner Stop request); never raises
function M.cleanup_keeps_primary(env,state,value,stop_revision)
  if stop_revision~=nil then return false end
  local ok,result=pcall(function() return M.boot_primary_wait(env,state,value,P.metadata(value)) end)
  return ok and result==true
end
-- One charge: events are the budget()ed stamps before it. 'aborted' and 'others' stay with the file, so that no writer
-- loses what another one recorded. Python: pair_auto.ledger_charge.
function M.ledger_charge(env,events,stamp,failover)
  local _,_,path=M.paths(env)
  local okr,ledger=pcall(ledger_row,env)
  if not okr then ledger=canon.object({}) end
  local value=canon.object({})
  -- 'aborted' is kept: a refund of this charge must still see the earlier aborts of the series (M.retry_wait)
  local aborted=M.abort_stamps(ledger.aborted,stamp)
  if #aborted>0 then
    local list={};for i,x in ipairs(aborted) do list[i]=canon.float(x) end
    value.aborted=canon.array(list)
  end
  local present,others={},{}
  for _,x in ipairs(events) do local v=num(x);if v then present[v]=true end end
  if canon.is_array(ledger.others) then
    for _,x in ipairs(ledger.others) do if present[num(x)] then others[#others+1]=x end end
  end
  if not failover then others[#others+1]=canon.float(stamp) end
  if #others>0 then value.others=canon.array(others) end
  local kept=M.returns_kept(ledger,stamp)  -- a12-72e (E7): the returns stay with the file
  if kept~=nil then value.returns=canon.array(kept) end
  events[#events+1]=canon.float(stamp)
  value.events=events
  ctl.write_json(env.run,path,value)
  M.clock_note(env,events,stamp)  -- BH3-03: the monotonic age of this charge
end
local function ledger_aborted(env)
  local _,_,path=M.paths(env)
  local ledger=ctl.read_json(env.run,path,canon.object({events=canon.array({})}))
  return canon.is_object(ledger) and ledger.aborted or nil
end
-- The failover charged at `stamp` was refused by `code` and rolled back before COMMITTED: drop its charge and
-- remember the abort. Anything unproven (other code, journal not ROLLED-BACK by this very failure, charge not found)
-- keeps the charge: the cooldown spacing then applies as before. True when refunded.
-- Review 04.11.2026 (finding 6): the same VENDOR-* codes also come AFTER the switch itself (the verify wait after the rtp2
-- dispatch, wait_quiet after it): that rollback followed a real kernel switch, so the charge stays. Refunded only when the
-- journal proves that nothing was written: rtp_dispatched and forward_policy_touched both exactly false.
function M.refund_abort(env,stamp,code,codes)
  if type(code)~='string' or not (codes or M.ABORT_REFUND_CODES)[code] or not finite(stamp) then return false end
  stamp=num(stamp)
  local journal=T.journal_read(env)
  local started=num(journal.started)
  if journal.phase~='ROLLED-BACK' or journal.failure_code~=code or not isnone(journal.confirmed)
     or isnone(journal.pair_transition) or started==nil or started>stamp
     or journal.rtp_dispatched~=false or journal.forward_policy_touched~=false then return false end
  local _,_,path=M.paths(env)
  local ledger=ctl.read_json(env.run,path,canon.object({events=canon.array({})}))
  if not canon.is_object(ledger) or not canon.is_array(ledger.events) then return false end
  local events,found={},false
  for _,x in ipairs(ledger.events) do
    if not found and num(x)==stamp then found=true else events[#events+1]=x end
  end
  if not found then return false end
  local now=env.run.wall()
  local aborted=M.abort_stamps(ledger.aborted,now);aborted[#aborted+1]=now
  local list={};for i=math.max(1,#aborted-M.ABORT_KEEP+1),#aborted do list[#list+1]=canon.float(aborted[i]) end
  local row=canon.object({events=canon.array(events),aborted=canon.array(list)})
  if canon.is_array(ledger.others) and #ledger.others>0 then row.others=ledger.others end
  local kept=M.returns_kept(ledger,now)  -- a12-72e (E7): the returns stay with the file
  if kept~=nil then row.returns=canon.array(kept) end
  ctl.write_json(env.run,path,row)
  return true
end
-- a12-72e (E7; Python: pair_auto.ledger_return): record a finished return to the primary in the ledger ('returns'); every other key stays.
-- Never raises (a lost stamp only weakens the damping of the next flap)
function M.ledger_return(env,stamp)
  pcall(function()
    local _,_,path=M.paths(env)
    local ledger=ctl.read_json(env.run,path,canon.object({events=canon.array({})}))
    if not canon.is_object(ledger) then return end  -- a damaged ledger is left to its own readers (they hold the longest)
    if ledger.events==nil then ledger.events=canon.array({}) end  -- no charge yet
    if not canon.is_array(ledger.events) then return end  -- damaged: never rewritten here
    local kept=M.returns_kept(ledger,stamp) or {}
    local list={}
    for i=math.max(1,#kept+1-M.RETURNS_KEEP+1),#kept do list[#list+1]=kept[i] end
    list[#list+1]=canon.float(stamp)
    ledger.returns=canon.array(list)
    ctl.write_json(env.run,path,ledger)
  end)
end
M.RETURN_DAMPED_LOG='PAIR-RETURN-DAMPED VPN-PAIR-404 (005-001-404)'  -- a12-72e (E7; Python: pair_auto.RETURN_DAMPED_LOG)
M.DAMPED_NOTED={}
-- a12-72e (E7; Python: pair_auto.damped_note): the planned return waits a damped hold longer than primary_stable: one log line per journal and hold
function M.damped_note(env,settings,value,hold,now)
  pcall(function()
    local recovery=M.recovery_normalized(settings)
    if type(hold)~='number' or hold<=recovery.primary_stable then return end
    local key=tostring(type(value)=='table' and value.started or '')..'/'..string.format('%.0f',math.floor(hold))
    if M.DAMPED_NOTED.key==key then return end
    M.DAMPED_NOTED.key=key
    local ledger=ledger_row(env)
    local events=M.budget(M.effective_events(env,ledger,now) or NULL,now,recovery.attempt_window*60,recovery.attempt_limit)
    local window=recovery.flap_window*60
    local flaps=0
    for _,x in ipairs(M.failover_events(events,ledger,window)) do local v=num(x);if v and now-v>=0 and now-v<window then flaps=flaps+1 end end
    require('durable').log(M.RETURN_DAMPED_LOG..': the return to '..tostring(type(value)=='table' and value.source or '?')..' waits '
      ..string.format('%.0f',math.floor(hold))..' s of primary stability instead of primary_stable '..string.format('%.0f',recovery.primary_stable)
      ..' s: the primary failed again after a return '..string.format('%.0f',flaps)..' time(s) within flap_window '..string.format('%.0f',recovery.flap_window)
      ..' min (flap_limit '..string.format('%.0f',recovery.flap_limit)..', flap_model '..tostring(recovery.flap_model)..'); a failure of the reserve or of the walk is never held by it')
  end)
end

function M.require_running(env,revision)
  T.require_control_revision(env,revision)
  if env.stop() then refuse('CLIENT-STOP') end
end

function M.publish_failure(env,err)
  local code=(type(err)=='string' and ctl.code_ok(err)) and err or (is_refused(err) and ctl.code_ok(err.code) and err.code) or 'PAIR-SYSTEM-001'
  if M.storage_error(err) then code=M.STORAGE_CODE end  -- F-155-4/F-155-1: flash full or read-only is named (Python: storage_error)
  -- K11 (formal model 03.11.2026): read and write under the control lock. The owner's Start hands a session HELD by an
  -- outside change over under this lock (release_session: STOPPED); a HELD written from an older read would undo that
  -- hand-over (the Start then refused PAIR-RECOVERY-REQUIRED). Python: pair_auto.publish_failure.
  -- alpha12-17: the failing attest check (attest bad(site)) is kept with the HELD record (recovery_site). Python: publish_failure
  local site=nil
  if code==M.HELD_REATTEST_CODE and type(err)=='table' and type(err.site)=='string' and #err.site<=96
     and string.match(err.site,'^[%w:_@%.%+%-]+$') then site=err.site end
  local outside=nil
  pcall(env.run.lock,function()
    local pending=M.read_state(env)
    -- review 04.11.2026 (finding 3): an unchanged HELD record is not written again on every pass
    if next(pending)~=nil and not M.TERMINAL[pending.phase]
       and not (pending.phase=='HELD' and pending.recovery_error==code and pending.recovery_site==site) then
      pending.phase='HELD';pending.recovery_error=code;pending.recovery_site=site;M.save(env,pending)
    end
    -- owner decision 07.11.2026: a hold decided by readopt_class is named with its class (never a value)
    if pending.phase=='HELD' and canon.is_object(pending.outside_change) and pending.outside_change.trigger==code then outside=pending.outside_change end
  end,env.runtime)
  local value={state='BLOCKED',mode='continuous-pair',proof_scope=M.MODE,original_restored=false,blockers=canon.array({code})}
  if outside~=nil then value.reason=M.HOLD_CODE;value.outside_change=outside end
  local ok=pcall(T.publish,env,value)
  if not ok then ctl.write_json(env.run,T.paths(env).state,merge(value,{time=fwall(env),history_error='HISTORY-001'})) end
end

function M.fail_request(env,request,revision,err)
  local code=is_refused(err) and ctl.code_ok(err.code) and err.code or 'PAIR-SYSTEM-001'
  return env.run.lock(function()
    local current=M.intent(env)
    if ctl.revision_locked(env)~=revision or current.revision~=revision or current.mode~='on' or current.id~=request.id then return false end
    ctl.write_json(env.run,(M.paths(env)),canon.object({mode='off',revision=revision,time=fwall(env),failed_request_id=request.id,failure_code=code,
      request_source=getd(current,'request_source','unknown')}))
    return true
  end,env.runtime)
end

function M.fence_recovery(env)
  env.run.lock(function()
    if env.run.fs.read((M.paths(env)))~=nil then M.stop_locked(env,ctl.revision_locked(env)) end
    pcall(require('manual').terminalize_pending_locked,env,'UNCONFIRMED','PAIR-MANUAL-RECOVERED')
  end,env.runtime)
end

function M.resume_running(env,state)
  if state.phase=='HELD' and state.ran==true then state.phase='RUNNING';state.recovery_error=nil;state.recovery_site=nil;M.save(env,state) end
end

function M.remember_selected(env,state,kernel)
  if kernel.verified~=true or (kernel.role~='source' and kernel.role~='target') or kernel.policy_hash~=state.policy_hash or not finite(kernel.time) then
    value_error('KERNEL-POLICY-UNVERIFIED')
  end
  if P.role(state.policy_roles,kernel.order)~=kernel.role then value_error('KERNEL-POLICY-UNVERIFIED') end
  local old=getd(state,'selected_policy',canon.object({}))
  if old.role==kernel.role and old.hash==kernel.policy_hash and same_list(old.order,kernel.order) then return false end
  state.selected_policy=canon.object({role=kernel.role,order=copy_list(kernel.order),hash=kernel.policy_hash,since=kernel.time})
  M.save(env,state);return true
end

-- Record a dispatched automatic switch. limited=false (leaving a failed path) ignores the attempt count:
-- only the cooldown spacing applies; it bounds retries of a failed attempt (<=15 per 15 min, the ledger size).
-- failover=false: a charge flap damping does not count (M.failover_events): a kernel repair, the return of pair_return.
function M.charge_attempt(env,settings,revision,limited,failover)
  M.require_running(env,revision)
  local now=env.run.wall();local policy=M.recovery_normalized(settings)
  local events,allowed=M.budget(ledger_events(env,now),now,policy.attempt_window*60,policy.attempt_limit)
  local aborted=M.abort_stamps(ledger_aborted(env),now)
  if (limited~=false and not allowed) or (#events>0 and now-num(events[#events])<math.max(policy.cooldown,policy.min_dwell))
     or M.retry_wait(canon.array(aborted),events,now,policy)>0 then refuse('PAIR-RATE-LIMIT') end
  M.ledger_charge(env,events,now,failover~=false)
  return now
end

-- configure_lease(): a fresh bounded transaction lease written to the own config (fenced).
-- a12-72c E12 (Python: pair_auto.LEASE_SECONDS / lease_seconds): the lease grows with the lane tunnels' extra transaction seconds, else the child
-- refuses the stock rtp2.sh dispatch (remaining < RTP_DISPATCH_RESERVE + lane_extra) of the repair of a missing graph: TRANSACTION-EXPIRED x3 on the stand.
M.LEASE_SECONDS=180
function M.lease_seconds(env)
  local ok,extra=pcall(function() return select(4,T.budget_of(env)) end)
  if not ok or type(extra)~='number' or extra~=extra or extra<0 then extra=0 end
  return M.LEASE_SECONDS+math.min(extra,T.LANE_EXTRA_MAX or 120)
end
function M.configure_lease(env,state)
  M.require_running(env,state.revision)
  local until_=env.run.wall()+M.lease_seconds(env)
  local text=canon.repr_float(until_)  -- Python: str(time.time()+lease_seconds(backend))
  env.run.fenced(state.revision,function() env.backend.write_lease(M.MODE,state.id,text) end)
  return until_
end

local function net(env) if not env.net then value_error('PAIR-NETWORK-UNVERIFIED') end;return env.net end

function M.readopt_allowed(env,now)
  local ledger=ctl.read_json_safe(env.run,env.runtime..'/pair-readopt.json',canon.object({}))
  local events={}
  local raw=canon.is_object(ledger) and ledger.events or nil
  if canon.is_array(raw) then
    -- F-155-3: an adoption stamped "in the future" (the wall clock stepped back) counts as made now (pair_auto.readopt_allowed)
    for _,x in ipairs(raw) do local v=num(x);if v and finite(v) and now-v<900 then events[#events+1]=math.min(v,now) end end
  end
  return events,#events<M.READOPT_LIMIT
end

-- Owner decision 07.11.2026 ('by risk + notification', review F-32 / A9 finding 2): a RUNNING session that meets a change
-- made outside the app adopts the current configuration by itself only when the change is proven to touch nothing but
-- ADOPT_PACKAGES (Wi-Fi, DHCP, the GL DNS page) or the network interface/address class of PAIR-EXTERNAL-NETWORK-CHANGE
-- (net.identity without the pair's interfaces; unchanged, not widened). The VPN profiles (wireguard, ovpnclient), the
-- firewall, the pair's route_policy rules (PAIR-EXTERNAL-POLICY-CHANGE, SOURCE-ORDER-MISMATCH), any other package, or a
-- class that cannot be read is HELD: PAIR-OUTSIDE-CHANGE-HELD, the K9 guard stays, only the owner's Start (release_session
-- from control_request / pair_auto.release_for_start) or Stop ends it. Every decision is told: a history event, the status
-- field outside_change (class and package names, never a value), one log line. Python: pair_auto.readopt_class.
M.ADOPT_PACKAGES={wireless=true,dhcp=true,['gl-dns-v2']=true}
M.ADOPT_CODE='PAIR-OUTSIDE-CHANGE-ADOPTED'
M.HOLD_CODE='PAIR-OUTSIDE-CHANGE-HELD'

function M.changed_packages(env,state,observed)
  local n=net(env)
  local names={}
  for name in pairs(state.protected) do if name~='route_policy' then names[#names+1]=name end end
  table.sort(names)
  local out={}
  for _,name in ipairs(names) do
    local skip={}
    for _,other in ipairs(names) do if other~=name then skip[other]=true end end
    if n.changed(state,observed,skip) then out[#out+1]=name end
  end
  return out
end

-- a12-48 H12: lab.adopt_firewall (stand-only; default false). Python: pair_auto.lab_adopt_firewall
function M.lab_adopt_firewall() return lab_get('adopt_firewall',false)==true end
function M.readopt_class(env,state,code,now)
  local row=canon.object({decision='HOLD',trigger=code,packages=canon.array({}),why='UNCLASSIFIED',time=canon.float(now or env.run.wall())})
  if code~='PAIR-EXTERNAL-NETWORK-CHANGE' and code~='PAIR-EXTERNAL-CONFIG-CHANGE' then
    row.packages=canon.array({'route_policy'});row.why='POLICY-OR-ORDER';return row
  end
  local ok,packages=pcall(function() return M.changed_packages(env,state,net(env).configs(M.state_interfaces(state))) end)
  if not ok then row.why='UNREADABLE';return row end
  if code=='PAIR-EXTERNAL-NETWORK-CHANGE' then table.insert(packages,1,'network') end
  row.packages=canon.array(packages)
  if #packages==0 then return row end
  local lab=M.lab_adopt_firewall()  -- a12-48 H12 (lab.adopt_firewall, default off: the firewall is held as before)
  local firewall=false
  for _,name in ipairs(packages) do
    if name=='firewall' then firewall=true end
    if name~='network' and not M.ADOPT_PACKAGES[name] and not (lab and name=='firewall') then row.why='FOREIGN-PACKAGES';return row end
  end
  row.decision='ADOPT';row.why='ADOPT-PACKAGES-ONLY'
  if lab and firewall then
    lab_action('adopt_firewall','firewall change adopted instead of held ('..tostring(code)..', packages '..table.concat(packages,' ')..')')
  end
  return row
end

local function outside_change_log(verdict,adopted_by)
  pcall(function()
    local names={};for _,x in ipairs(verdict.packages) do names[#names+1]=x end
    require('durable').log((verdict.decision=='ADOPT' and M.ADOPT_CODE or M.HOLD_CODE)..': '..tostring(verdict.trigger)..' by '..(adopted_by or 'automatic')
      ..', packages '..(#names>0 and table.concat(names,' ') or '-')..' ('..tostring(verdict.why)..')')
  end)
end

-- Owner decision 07.11.2026: the decision goes to the Telegram sender's RAM ring (telegram.outside_push), told on its next
-- round. One local write, never the network, never raises. Python: pair_auto.outside_notice.
local function outside_notice(env,verdict)
  pcall(function()
    local tg=require('telegram')
    local path=env.runtime..'/'..tg.OUTSIDE_FILE
    local okc,mono=pcall(env.run.clock)  -- BH-05: the monotonic stamp the sender ages the item by
    ctl.write_json(env.run,path,tg.outside_push(ctl.read_json_safe(env.run,path,canon.object({})),verdict,okc and mono or nil))
  end)
end

-- adopted_by='owner-stop' (M.end_hold_on_stop): the owner's Stop ends the hold - no adoption, outside the readopt budget.
-- handover (RN, M.reserve_readopt): the record of the reserve route this session leaves to its re-adopted successor; the
-- journal must then be exactly that transaction, COMMITTED or HELD-ON-RESERVE (else none or ROLLED-BACK as before).
function M.release_session(env,state,code,verdict,adopted_by,handover)
  local now=env.run.wall()
  adopted_by=adopted_by or 'owner-start'
  local stop=adopted_by=='owner-stop'
  if verdict==nil then
    verdict=canon.object({decision=stop and 'STOP' or 'ADOPT',trigger=code,packages=canon.array({}),why=stop and 'OWNER-STOP' or 'OWNER-START',time=canon.float(now)})
    if canon.is_object(state.outside_change) and canon.is_array(state.outside_change.packages) then
      verdict.packages=canon.array(copy_list(state.outside_change.packages))  -- the hold's classification, no values
    end
  end
  local events,allowed=M.readopt_allowed(env,now)
  local journal=T.journal_read(env)
  local phase=journal.phase
  local held
  if handover~=nil then held=(phase=='COMMITTED' or phase=='HELD-ON-RESERVE') and journal.tx==handover.tx and not stop
  else held=phase==nil or phase=='ROLLED-BACK' end
  if (not allowed and not stop) or not held then return false end
  local _,path=M.paths(env)
  local raw=env.run.fs.read(path)
  local directory=env.persist..'/session-recovery'
  local archive=directory..'/pair-'..state.id..(stop and '-stop-' or '-readopt-')..string.format('%d',math.floor(now))..'.json'
  if env.run.fs.read(archive)~=nil then value_error('PAIR-STATE-UNVERIFIED') end
  env.run.fs.write_atomic(archive,raw)
  if env.run.fs.read(archive)~=raw then value_error('PAIR-STATE-UNVERIFIED') end
  local resolved=canon.decode(canon.encode(state))
  resolved.phase='STOPPED';resolved.owned=canon.array({});resolved.original_restored=false;resolved.recovery_error=NULL
  resolved.operator_resolution=canon.object({reason='AUTOMATIC-EXTERNAL-CHANGE-READOPT',time=canon.float(now),archive=string.match(archive,'[^/]+$'),
    trigger=code,original_sha256=canon.sha256(raw),retired_owned=copy_list(getd(state,'owned',canon.array({}))),old_flags_restored=false,
    adopted_by=adopted_by,outside_change=verdict})
  resolved.outside_change=nil
  if handover~=nil then resolved.handover=canon.decode(canon.encode(handover)) end  -- begin() of the next request adopts the reserve route
  M.save(env,resolved)
  if not stop then  -- the owner's Stop adopts nothing: it never spends (nor is refused by) the 3/900 s adoption budget
    local list={};for i,x in ipairs(events) do list[i]=canon.float(x) end;list[#list+1]=canon.float(now)
    ctl.write_json(env.run,env.runtime..'/pair-readopt.json',canon.object({events=canon.array(list)}))
  end
  outside_change_log(verdict,adopted_by)
  if adopted_by=='owner-stop' or adopted_by=='owner-start' then  -- owner decision 07.11.2026: the hold the owner ended is told (class RELEASE)
    outside_notice(env,canon.object({decision='RELEASE',release=stop and 'STOP' or 'START',trigger=code,why=verdict.why,packages=verdict.packages,time=canon.float(now)}))
  end
  return true
end

-- backend (RN): on the reserve the proven reserve route is handed over to the next request (M.reserve_readopt). Python: pair_auto.readopt_running.
function M.readopt_running(env,state,request_row,revision,code)
  local verdict=M.readopt_class(env,state,code)
  if verdict.decision~='ADOPT' then
    -- HOLD (owner decision 07.11.2026): the record says why under the control lock; publish_failure then writes the same
    -- HELD code (no second write) and carries the class into the status. Start or Stop are the only ways out.
    env.run.lock(function()
      local ok,pending=pcall(M.read_state,env)
      if ok and next(pending)~=nil and pending.id==state.id and not M.TERMINAL[pending.phase] then
        pending.phase='HELD';pending.recovery_error=code;pending.outside_change=verdict;M.save(env,pending)
      end
    end,env.runtime)
    outside_change_log(verdict,nil)
    outside_notice(env,verdict)
    return false
  end
  -- RN (power-cut matrix 10.11.2026): on the reserve (a COMMITTED or HELD-ON-RESERVE journal of this session) the adoption hands
  -- the proven reserve route over to the next request, as the boot handover does
  local hok,handover=pcall(M.reserve_readopt,env,state)
  if not hok then handover=nil end
  local handed=env.run.lock(function()
    local current=M.intent(env)
    if ctl.revision_locked(env)~=revision or current.revision~=revision or current.mode~='on' or current.id~=request_row.id or not M.release_session(env,state,code,verdict,'automatic',handover) then return false end
    ctl.write_json(env.run,(M.paths(env)),canon.object({mode='on',revision=revision,time=fwall(env),id=ctl.uuid_hex(),request_source=getd(current,'request_source','unknown')}))
    return true
  end,env.runtime)
  if not handed then return false end
  outside_notice(env,verdict)  -- the ARMED status lasts seconds: the Telegram ring keeps the ADOPT for the next round
  T.publish(env,{state='ARMED',mode='continuous-pair',proof_scope=M.MODE,reason='PAIR-READOPTED',blockers=canon.array({}),outside_change=verdict})
  return true
end

------------------------------------------------------------------------------------------------------
-- begin / cleanup / revive (network side through env.net)
------------------------------------------------------------------------------------------------------
function M.preflight(env,settings)
  if settings.pair_auto_mode~=M.MODE or settings.terms_version~=require('terms') then value_error('PAIR-MODE-NOT-CONFIGURED') end
  if settings.native_session_loss~='1' then value_error('SESSION-LOSS-NOT-ACCEPTED') end
  local selection=env.backend.pair_preflight(settings)  -- platform pins, acceleration, assess(), choose(), pair_interfaces.selection
  T.bind_policy_context(env,selection)
  return selection
end

function M.begin(env,settings,request)
  M.fast_carry_release(env)  -- a12-9: a volatile early carry is undone first (begin's own apply rebuilds from the UCI anyway)
  local selection=M.preflight(env,settings)
  -- Owner 05.11.2026: a Start with an unaccepted key on the channel that carries the traffic afterwards (the source, or the
  -- reserve of a boot handover: T.carrying_unaccepted) takes nothing: no session, no guard, no ifup. A key on the other channel
  -- lets it go, the directional gate keeps the pair off that channel. The owner's Start and the boot resume alike; the refusal
  -- ends the request through M.fail_request. Python: pair_auto.begin.
  local pinned=T.carrying_unaccepted(env,selection)
  if pinned then refuse(pinned) end
  local n=net(env)
  local managed=env.backend.selection_interfaces(selection)
  local data=n.network()
  local selected={}
  local count=0
  for _,row in ipairs(data) do if managed[row['.name']] then selected[row['.name']]=row;count=count+1 end end
  local mcount=0;for _ in pairs(managed) do mcount=mcount+1 end
  if count~=mcount then value_error('PAIR-PROFILES-UNVERIFIED') end
  for name,row in pairs(selected) do
    if row.proto~=managed[name] or row.auto~='0' or (row.disabled~='0' and row.disabled~='1') then value_error('PAIR-PROFILES-UNVERIFIED') end
  end
  local flags=canon.object({});for name,row in pairs(selected) do flags[name]=row.disabled end
  -- variant D: a boot handover on the reserve is adopted only after a fresh check of everything (else the old path)
  local handover=nil
  local hok,hprior=pcall(M.read_state,env)
  if hok and M.has_handover(hprior) then
    local jok,value=pcall(T.journal_read,env)
    if jok and M.handover_matches(hprior,value) then
      local why={}
      local cok,kernel=pcall(M.adoptable,env,selection,value,hprior,why)
      if not cok then kernel=nil;why={'ERROR'} end
      if kernel==nil then
        -- RN (review a12-3 v032): a re-adoption that cannot be adopted now is no boot error and never turns Auto off
        if hprior.handover.readopt==true then value_error(M.readopt_failed(env,hprior)) end
        -- review a12-3 v055: retried only for what handover_check can also see (the live order, the kernel proof, the reserve
        -- health); an identity mismatch would loop for the window
        M.release_handover(env,hprior,why[1]=='ORDER' or why[1]=='PROOF' or why[1]=='ERROR');value_error('BOOT-RESERVE-UNVERIFIED')
      end
      handover={prior=hprior,value=value,kernel=kernel}
    end
  end
  -- the clients a boot cleanup kept up for this Start (M.boot_keep) stay owned, with their flags before the old session:
  -- a later Stop returns them exactly as the old cleanup would have. Everything else of the session is read fresh here.
  local adopted=canon.array({})
  local pok,prior=pcall(M.read_state,env)
  if pok and M.has_kept(prior) then
    for _,name in ipairs(prior.kept) do
      if selected[name] and selected[name].disabled=='0' then adopted[#adopted+1]=name;flags[name]=prior.kept_flags[name] end
    end
  end
  if type(n.pre_quiet)=='function' then n.pre_quiet(request.revision) end  -- a12-72d (A4; Python: pair_auto.quiet_before_acquire): a busy vendor worker is waited for before anything is acquired
  pcall(function() require('takeover_journal').window_start('session-starting') end)  -- a12-41: gated observation
  local state=canon.object({id=request.id,phase='STARTING',started=fwall(env),revision=request.revision,network_identity=n.identity(data,managed),
    interfaces=managed,protected=n.configs(managed),owned=adopted,before_flags=flags,process_bindings=getd(selection,'process_bindings',NULL),
    order=copy_list(handover and handover.prior.handover.order or selection.order),policy_hash=selection.hash})
  pcall(function() state.protected_static=canon.object({firewall=n.static_firewall_digest()}) end)
  state.policy_roles=P.proof(selection)
  M.save(env,state)
  -- K4 (formal model 03.11.2026): the full block releases itself after GUARD_RELEASE_SECONDS (90 s), but bringing
  -- both clients up takes up to ~170 s (quiet 20 + ifup -w + quiet 45 per role). The guard is therefore re-armed
  -- before every bounded step (each well below 90 s): never a moment without a guard while the clients start, and
  -- the kernel still releases the block 90 s after a lost process. A VPN-only guard already standing - the boot
  -- handover's held reserve (proven up), or the outside-change hold this Start ends (K9) - is kept VPN-only on the
  -- tunnels that are up, never downgraded to the self-releasing full block.
  local keep_vpn=handover~=nil or (M.outside_guard_mode()=='vpn' and env.backend.guard_exists())
  M.outside_guard_reset()
  local function hold_guard()
    -- P7-boot: an own carry of this boot on an up pair tunnel keeps the guard VPN-only (the full block dropped the carried LAN)
    if keep_vpn or M.own_vpn_guard(env) then
      local ok,devices=pcall(env.backend.devices)
      if ok and type(devices)=='table' and #devices>0 then env.backend.guard(devices);return end
    end
    env.backend.guard()
  end
  hold_guard()
  for index,role in ipairs({'source','target'}) do
    local interface=selection[role].interface
    M.require_running(env,request.revision)
    if index>1 then hold_guard() end
    n.quiet(20,request.revision)
    if selected[interface].disabled=='1' then
      state.owned[#state.owned+1]=interface;M.save(env,state)
      hold_guard()
      n.set_disabled(state,interface,'0',request.revision)
      n.ifup(interface,request.revision)
      hold_guard()
      n.quiet(45,request.revision)
    elseif n.client_down(interface) then
      if not index_of(state.owned,interface) then state.owned[#state.owned+1]=interface;M.save(env,state) end
      hold_guard()
      pcall(n.ifup,interface,request.revision)
      hold_guard()
      n.quiet(45,request.revision)
    end
  end
  state.phase='RUNNING';state.ran=true
  M.require_running(env,request.revision)
  env.backend.guard(env.backend.devices(),request.revision)
  M.save(env,state)
  if handover and handover.prior.handover.readopt==true then M.readopt_adopted(env,state,handover.value,handover.kernel)
  elseif handover then M.adopt_journal(env,state,handover.value,handover.kernel,request.revision) end
  return state
end

-- 01.11.2026: the boot recovery trace (durable.boot_step, only while the boot is young)
local function boot_step(env,step)
  local ok,now=pcall(env.run.clock)
  if ok then pcall(function() require('durable').boot_step(now,step) end) end
end

-- Owner decision 01.11.2026 (variant C, BOOT-RECOVERY-2026-11-01.ru.md; physical power cuts on beta1): the boot
-- cleanup stopped the pair's two healthy clients (ifdown + vendor quiet, ~20 s) only for the boot resume's Start to
-- bring them up again. Now, when the boot resume will press Start (the owner's marker, no newer Stop latch, the boot
-- resume not finished, uptime below BOOT_KEEP_UPTIME) and every owned client is up, the cleanup keeps them: the route
-- is restored and verified exactly as before (rollback / finish_committed, order_is), the session ends STOPPED and
-- records the kept clients with their flags before the session (kept, kept_flags, kept_at). The next Start's begin()
-- adopts them as owned and reads everything else fresh (preflight, identity, configs, the kernel attestation of the
-- running session), so no tunnel identity of the old session is reused. Without that Start within KEEP_SECONDS (or
-- after a Stop, a failed boot resume, the boot window) release_kept() releases them (Option A 07.11.2026: by the rule of an owner Stop, M.release_clients).
-- An owner Stop (stop_revision) and any client that is not up keep the old behaviour. Python: pair_auto.boot_keep.
M.BOOT_KEEP_UPTIME=900   -- boot_resume.UNTIL_UPTIME
M.KEEP_SECONDS=600
function M.has_kept(state) return canon.is_object(state) and state.phase=='STOPPED' and canon.is_array(state.kept) and #state.kept>0 end
-- pending, uptime, and the reason when not pending (the handover refusal log)
-- tx (03.11.2026, forward_resume.lua): this supervisor's recovery finished the switch tx on the reserve after a restart
-- without a boot; the monitor's restart resume (boot_resume token) presses Start for it, so neither the boot window
-- nor this boot's resume state applies - only the owner's marker and Stop latch, and the marker's KEEP_SECONDS.
-- (2.1.0-alpha7 fix, 03.11.2026: also a refused resume of tx - the restart Start comes all the same; the handover itself
-- still needs a finished one, see boot_handover)
-- restart (variant В, 08.11.2026, ROADMAP Lua item 5): this supervisor's own recovery after a restart without a boot (Auto
-- killed or restarted while idle, uptime past the boot window). The monitor's restart resume (boot_resume token) presses
-- Start for it exactly as for a forward-resumed tx, so the same rule applies: the owner's marker and Stop latch, and the
-- restart resume of this supervisor start not FAILED/SKIPPED.
local function resume_pending(env,tx,restart)
  local ok,now=pcall(env.run.clock)
  local forward=tx~=nil and ok and type(now)=='number' and require('forward_resume').restarted(env,tx)
  if not forward and restart==true and ok and type(now)=='number' and now>=M.BOOT_KEEP_UPTIME then forward=true end
  if not forward and (not ok or type(now)~='number' or now<0 or now>=M.BOOT_KEEP_UPTIME) then return false,now,'UPTIME' end
  local br=require('boot_resume')
  local wok,wanted,why=pcall(br.wanted,function(p) return env.run.fs.read(p) end,env.persist)
  if not wok then return false,now,'RESUME-MARKER-UNREADABLE' end
  if not wanted then return false,now,tostring(why or 'AUTO-RESUME-NOT-REQUESTED') end
  if forward then
    -- the restart resume of this supervisor start (its token) that failed or skipped ends the wait
    local row=ctl.read_json_safe(env.run,env.runtime..'/'..br.STATE,canon.object({}))
    local token=br.token(function(p) return env.run.fs.read(p) end,env.runtime)
    if token~=nil and canon.is_object(row) and row.supervisor==token and (row.state=='FAILED' or row.state=='SKIPPED') then
      return false,now,'RESUME-'..row.state
    end
    return true,now
  end
  local row=ctl.read_json_safe(env.run,env.runtime..'/'..br.STATE,canon.object({}))
  if canon.is_object(row) and (row.state=='FAILED' or row.state=='SKIPPED') then return false,now,'RESUME-'..row.state end
  return true,now
end
-- HOR-1a (power-cut matrix 10.11.2026): -> pending, uptime, why for the boot handover. The rule of resume_pending, and past the
-- boot window (uptime BOOT_KEEP_UPTIME) or after the hour (FAILED) also while the boot resume still presses Start: its RAM row
-- says trigger 'boot', WAITING or FAILED with a code that is not final, and the owner's marker is newer than the stop latch. A
-- supervisor-restart resume that failed ends it. Python: pair_auto.handover_pending.
function M.handover_pending(env,tx)
  local pending,now,why=resume_pending(env,tx)
  -- past the uptime window, or the resume row FAILED/SKIPPED (resume_pending's 'RESUME-' .. state); the row is checked below
  if pending or not (why=='UPTIME' or string.sub(tostring(why),1,7)=='RESUME-') then return pending,now,why end
  if type(now)~='number' or now~=now or now==math.huge or now<0 then return false,now,why end
  local br=require('boot_resume')
  local wok,wanted=pcall(br.wanted,function(p) return env.run.fs.read(p) end,env.persist)
  if not wok or not wanted then return false,now,why end
  local row=ctl.read_json_safe(env.run,env.runtime..'/'..br.STATE,canon.object({}))
  if canon.is_object(row) and row.trigger=='boot' and (row.state=='WAITING' or row.state=='FAILED') and br.RETRY[row.code]~=false then
    return true,now
  end
  return false,now,why
end
-- a handover still waits for the resume's Start: handover_pending and less than HANDOVER_KEEP s old
function M.handover_valid(env,handover)
  if not canon.is_object(handover) then return false end
  if handover.fallback==true then
    -- a12-70 (A70-HANG B): the fallback's handover waits for the owner's Start while its journal stays held on the reserve
    local ok,value=pcall(T.journal_read,env)
    return ok and canon.is_object(value) and value.tx==handover.tx and (value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE')
  end
  local pending,now=M.handover_pending(env,handover.tx)
  local at=num(handover.at)
  return pending and at~=nil and at<=now and now-at<M.HANDOVER_KEEP
end
-- tx: the journal's transaction; when this supervisor start ran its forward resume (forward_resume.restarted), the
-- restart Start replaces the boot window (MT3000 2.1.0-alpha7: a refused resume tore the healthy reserve down)
-- restart: the call comes from M.recover (variant В below)
function M.boot_keep(env,state,stop_revision,tx,restart)
  if stop_revision~=nil or not canon.is_array(state.owned) or #state.owned==0 or not resume_pending(env,tx,restart) then return false end
  local n=env.net
  for _,interface in ipairs(state.owned) do
    local ok,up=pcall(function() return n.interface_exists(interface) and not n.client_down(interface) end)
    if not (ok and up) then return false end
  end
  return true
end
-- Variant В (owner's vendor-wait plan 01.11.2026, VENDOR-SETTLING-2026-11-01.ru.md; ROADMAP Lua item 5; 08.11.2026): Auto
-- killed or restarted while idle (no switch in progress, uptime past the boot window). Before, the recovery stopped both
-- healthy clients (PAIR-CLEANUP, ifdown + vendor quiet ~20 s), the monitor's restart resume pressed Start, the new session
-- brought them up again and waited for the vendor to settle (VENDOR-SETTLING ~100-130 s on the MT3000 soaks). Now the
-- recovery pass of M.recover keeps them for the restart Start exactly like the boot cleanup (variant C, M.boot_keep): the
-- owner's marker, no newer Stop latch, every owned client up, the route restored and verified first. The session ends
-- STOPPED with kept/kept_flags/kept_at; the RAM marker RESTART_KEEP_FILE {session,at} ties that keep to this restart (a
-- power cut clears it, so the boot rules apply again). Without the Start within KEEP_SECONDS, after the owner's Stop or a
-- FAILED/SKIPPED restart resume, release_kept() releases them by the Option A rule. Only the recovery pass itself keeps: a
-- session that still waits for its primary proof after the restart (HELD) ends later by the Option A rule. Python:
-- pair_auto.RESTART_KEEP_FILE, pair_auto.restart_kept.
M.RESTART_KEEP_FILE='pair-restart-keep.json'
function M.restart_kept(env,state)
  if not canon.is_object(state) or type(state.id)~='string' or num(state.kept_at)==nil then return false end
  local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.RESTART_KEEP_FILE,canon.object({}))
  return canon.is_object(row) and row.session==state.id and num(row.at)==num(state.kept_at)
end
function M.kept_valid(env,state,tx)
  local pending,now=resume_pending(env,tx,M.restart_kept(env,state))
  local at=num(state.kept_at)
  return pending and at~=nil and at<=now and now-at<M.KEEP_SECONDS
end
-- release_kept(): the kept clients are released by the rule of an owner Stop (M.release_clients, Option A 07.11.2026): the
-- client carrying the traffic and the clients the owner had enabled stay up, only a non-carrying client the owner had
-- disabled is stopped and its flag restored. Before, every kept client was stopped as the old boot cleanup would have done.
-- The same for the clients kept after a restart (variant В, M.restart_kept).
function M.release_kept(env,state)
  local kept=M.release_clients(env,state,M.carrying_interface(env,state),state.kept,state.kept_flags)
  env.backend.unguard()
  state.kept=nil;state.kept_flags=nil;state.kept_at=nil;state.kept_tx=nil
  state.owned=canon.array({});state.clients_kept=kept;M.save(env,state)
  boot_step(env,'pair kept clients released')
end

-- Owner Option A (07.11.2026, MT3000 2.1.0-alpha10-1: a Stop from OBSERVING took both tunnels down after 21.8 s; with the
-- Kill Switch on and no direct WAN exit the LAN had no internet for about 6 minutes, until the next Start). A Stop turns the
-- automation off; it never leaves the LAN without a working VPN tunnel. Before, the cleanup stopped every owned client
-- (ifdown) and restored its flag - "as before the Start" - but the preparation sets auto=0, so before a Start the clients
-- are almost always down and that state was "both tunnels down". release_clients() decides per client, after the route
-- restore and with the same outside-change checks before any action:
--   * the client carrying the traffic (the role of the restored session order) is never stopped, also when the owner had
--     it disabled before the Start (its flag stays '0': PAIR-STOP-KEPT-CARRYING); a carrier that is not proven keeps
--     every client (an unknown route is carrying);
--   * a client the owner had enabled before the Start (flag '0') is left as it is;
--   * only a non-carrying client the owner had disabled (flag '1') is stopped and its flag restored - unless the carrying
--     client is not up while this one is: then it is the last working tunnel and stays (PAIR-STOP-KEPT-LAST-TUNNEL).
-- The caller clears owned (GL manages the tunnels from here) and records clients_kept for the STOPPED publication (with
-- vpn_up). After a power cut a kept client comes back only when the owner's pre-Auto autostart says so:
-- preparation_control.restore_autostart puts the saved `auto` value back after the owner's Stop. R4 (owner decision
-- 07.11.2026 "Stop = automation only", applied 08.11.2026): the recovery after a supervisor restart (M.recover) follows the
-- same rule - before, it stopped every owned client and restored its flag (ROADMAP Lua item 5). Only the cleanup of a failed
-- Start (phase STARTING) keeps the old full release: it returns the clients that Start brought up.
-- Python: pair_auto.release_clients, pair_auto.carrying_interface.
M.STOP_KEPT_CARRYING='PAIR-STOP-KEPT-CARRYING'
M.STOP_KEPT_LAST='PAIR-STOP-KEPT-LAST-TUNNEL'
local function stop_log(line) pcall(function() require('durable').log(line) end) end
-- the client that carries the LAN traffic once the live order is the session's own (after the cleanup's restore), or nil
-- when that is not proven (another live order, no policy roles, no single managed interface for the role's profile in the
-- inventory). Never raises.
function M.carrying_interface(env,state)
  local ok,name=pcall(function()
    local roles=state.policy_roles
    if not canon.is_object(roles) or not order_is(env,state.order,state.policy_hash) then return nil end
    local identifier=roles[P.role(roles,state.order)..'_id']
    local found={}
    for _,p in ipairs(env.backend.inventory().profiles) do if type(p)=='table' and p.id==identifier then found[#found+1]=p.interface end end
    if #found==1 and type(found[1])=='string' and M.state_interfaces(state)[found[1]] then return found[1] end
    return nil
  end)
  if ok then return name end
  return nil
end
local function client_up(env,interface)
  local ok,up=pcall(function() local n=env.net;return n.interface_exists(interface) and not n.client_down(interface) end)
  return ok and up==true
end
-- -> the clients left as they are (kept), in their order. clients/flags: the cleanup's owned clients with before_flags
-- (default), release_kept's kept clients with kept_flags.
function M.release_clients(env,state,carrying,clients,flags)
  local n=net(env)
  local managed=M.state_interfaces(state)
  clients=copy_list(clients or state.owned)
  flags=flags or state.before_flags
  local carrier_up=carrying~=nil and client_up(env,carrying)
  local kept={}
  for i=#clients,1,-1 do
    local interface=clients[i]
    -- never act after an external identity/configuration change (the firewall: the stock client edits it while up)
    if n.identity(n.network(),managed)~=state.network_identity then value_error('PAIR-EXTERNAL-NETWORK-CHANGE') end
    if n.changed(state,n.configs(managed),{firewall=true}) then value_error('PAIR-EXTERNAL-CONFIG-CHANGE') end
    if carrying==nil or interface==carrying then
      if flags[interface]=='1' then
        stop_log(M.STOP_KEPT_CARRYING..': '..interface..' stays up, it carries the traffic'..(carrying and '' or ' or the route is not proven')
          ..' (it was disabled before Auto; GL manages it now)')
      end
      table.insert(kept,1,interface)
    elseif flags[interface]~='1' then
      table.insert(kept,1,interface)  -- enabled by the owner before Auto: left as it is
    elseif not carrier_up and client_up(env,interface) then
      stop_log(M.STOP_KEPT_LAST..': '..interface..' stays up, the carrying '..tostring(carrying)..' is not up (it was disabled before Auto; GL manages it now)')
      table.insert(kept,1,interface)
    else
      boot_step(env,'pair cleanup ifdown '..interface)
      n.ifdown(interface)
      n.quiet(45)
      boot_step(env,'pair cleanup quiet '..interface)
      n.set_disabled(state,interface,'1')
      if n.interface_exists(interface) then value_error('PAIR-PROFILE-STOP-UNVERIFIED') end
    end
  end
  return canon.array(kept)
end
-- true when a client of the pair is up (the STOPPED publication; the page warns when none is); nil without a session
function M.vpn_up(env,state)
  if not canon.is_object(state) or next(state)==nil then return nil end
  local ok,managed=pcall(M.state_interfaces,state)
  if not ok then return nil end
  local names={};for name in pairs(managed) do names[#names+1]=name end;table.sort(names)
  for _,name in ipairs(names) do if client_up(env,name) then return true end end
  return false
end
function M.stopped_status(env,state,restored)
  local value={state='STOPPED',mode='continuous-pair',proof_scope=M.MODE,original_restored=restored,blockers=canon.array({})}
  if canon.is_object(state) and canon.is_array(state.clients_kept) then value.clients_kept=copy_list(state.clients_kept) end
  if canon.is_object(state) and state.storage_error==M.STORAGE_CODE then value.reason=M.STORAGE_CODE;value.blockers=canon.array({M.STORAGE_CODE}) end  -- F-155-4
  local up=M.vpn_up(env,state)
  if up~=nil then value.vpn_up=up end
  return value
end

-- Owner decision 01.11.2026 (variant D, BOOT-RECOVERY-2026-11-01.ru.md; physical power cuts on beta1): after a boot
-- with a completed switch on the reserve (journal COMMITTED or HELD-ON-RESERVE, current role target) the cleanup
-- waited ~60-130 s for the primary proof (primary_successes + primary_stable) before it could end the session, and
-- only then the boot resume's Start was accepted. Now, when the boot resume will press Start and the reserve route
-- is proven freshly (attest_policy verified with role target, the reserve healthy by a fresh probe, the live order
-- the journal's), the old session hands over: it ends STOPPED with handover={tx,order,policy_hash,at} (and its kept
-- clients, variant C), the guard stays VPN-only, the journal is untouched. Start accepts exactly this journal; the
-- new session's begin() checks everything again (preflight, the journal's policy identity, the live order, the
-- kernel proof role target, the reserve health) and then records the adoption in the journal (COMMITTED,
-- BOOT-RESERVE-ADOPTED, boot_adopted={session,time,from_phase,from_reason}, confirmed=now so min_dwell counts from
-- here, no manual request). From there the normal committed return policy (committed_recovery_decision:
-- recovery_ready = primary_successes + primary_stable, min_dwell) brings it back to the primary. Any failed check,
-- an owner Stop, no Start within KEEP_SECONDS, a failed boot resume: release_handover() and today's path (cleanup,
-- finish_committed, the primary-proof wait). Interrupted switches (ARMED/APPLYING/WAIT-CLIENT/RESTORING) never get
-- here: they roll back as before (03.11.2026: unless forward_resume.lua finished one after a restart without a boot;
-- that COMMITTED journal gets its own handover, see resume_pending). One handover per boot (RAM marker). Python:
-- pair_auto.boot_handover.
M.HANDOVER_FILE='pair-handover.json'
function M.has_handover(state) return canon.is_object(state) and state.phase=='STOPPED' and canon.is_object(state.handover) end
function M.handover_matches(state,value)
  return M.has_handover(state) and canon.is_object(value) and state.handover.tx==value.tx and (value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE')
end
-- the reserve route the old session left, freshly: kernel proof role target and a healthy reserve; the kernel or nil
-- the kernel proof that the live route is the reserve's (verified, role target), or nil; no health probe
local function route_on_reserve(env,selection)
  local kernel=env.backend.attest_policy(selection)
  if canon.is_object(kernel) and kernel.verified==true and kernel.role=='target' then return kernel end
  return nil
end
local function reserve_proven(env,value,selection)
  local kernel=env.backend.attest_policy(selection)
  if not canon.is_object(kernel) or kernel.verified~=true or kernel.role~='target' then return nil end
  if env.backend.health(value.target)~=true then return nil end
  return kernel
end
-- 01.11.2026 (MT3000 sysrq-b on beta3: no handover, no reason in the log): the checks run on every cleanup pass, each
-- refusal is logged once per reason (BOOT-RECOVERY-STEP: handover refused <reason>). The reserve health is the backend's live
-- probe (health(): live_probe or the lua_bridge probe, never the monitor samples). Only the reserve has to be up: the primary
-- may still be connecting (all owned clients are kept and adopted; begin() starts the ones that are down). RAM marker
-- HANDOVER_FILE: {state='waiting',first} -> {state='handed'}.
-- HOR-1a (PC power-cut matrix 10.11.2026, 285/285 cases "Auto on the reserve, primary dead"): the checks stopped after
-- HANDOVER_WAIT=60 s from the first one and the handover was refused for good, but after a real boot the reserve is usable
-- later (vendor settling up to 150 s and more, a late WAN, a reserve AUTH_FAILED for minutes): the journal stayed
-- HELD-ON-RESERVE, every resume Start was refused TRANSACTION-IN-PROGRESS for the hour and after it. Now the checks go on for
-- as long as the owner's resume still presses Start (M.handover_pending: the boot window, the boot resume's hour and its
-- 10-minute retries after it); an owner Stop, a SKIPPED or final resume end them. Python: pair_auto.boot_handover.
M.HANDOVER_KEEP=M.KEEP_SECONDS+120  -- a handover waits for one slow retry of the boot resume (boot_resume.SLOW_EVERY=600) and its slack
local handover_logged=nil
local function handover_refused(env,reason)
  if handover_logged~=reason then
    handover_logged=reason;boot_step(env,'handover refused '..reason)
    -- MT3000 P3 10.11.2026: the RAM marker keeps the last refusal reason and when it changed (the boot step log ends at 600 s of
    -- uptime, logread may be empty). One RAM write per new reason, never while handed. Python: pair_auto._handover_refused.
    pcall(function()
      local path=env.runtime..'/'..M.HANDOVER_FILE
      local marker=ctl.read_json_safe(env.run,path,canon.object({}))
      if canon.is_object(marker) and marker.state=='waiting' then
        local text=string.sub(tostring(reason),1,120);local at=canon.float(env.run.clock())
        marker.history=M.history_add(marker,text,at);marker.reason=text;marker.reason_at=at
        ctl.write_json(env.run,path,marker)
      end
    end)
  end
  return false
end
function M.handover_log_reset() handover_logged=nil end
-- a12-5 (MT3000 plug P3 on alpha12-4): a bounded HISTORY of the refusal reason changes [{reason, at (uptime s)}] in the RAM marker,
-- carried over every rewrite; diagnostic only (status.pair_handover). Bounded wait (owner rule 10.11.2026: the first WORKING
-- channel): a proven primary refuses the handover only for PRIMARY_GRACE s from the first check. Python: pair_auto.
M.HANDOVER_HISTORY=8
M.PRIMARY_GRACE=45
function M.history_add(marker,reason,at)
  local list={}
  if canon.is_object(marker) and canon.is_array(marker.history) then
    for _,item in ipairs(marker.history) do if canon.is_object(item) then list[#list+1]=item end end
  end
  if #list==0 or list[#list].reason~=reason then list[#list+1]=canon.object({reason=reason,at=at}) end
  while #list>M.HANDOVER_HISTORY do table.remove(list,1) end
  return canon.array(list)
end
local function handover_carry(marker,fields)
  local out=canon.object({})
  if canon.is_object(marker) then
    for _,key in ipairs({'reason','reason_at','history'}) do if marker[key]~=nil then out[key]=marker[key] end end
  end
  for key,item in pairs(fields) do out[key]=item end
  return out
end
function M.primary_grace_over(env)
  local ok,marker=pcall(ctl.read_json_safe,env.run,env.runtime..'/'..M.HANDOVER_FILE,canon.object({}))
  if not ok or not canon.is_object(marker) or marker.state~='waiting' then return false end
  local first=num(marker.first)
  local now=env.run.clock()
  return first~=nil and first<=now and now-first>=M.PRIMARY_GRACE
end
-- nil when the reserve route can be handed over, else the refusal reason; the kernel proof as the second value
function M.handover_check(env,state,value,context)
  local role=P.current_role(value)
  if role~='target' then return 'ROLE '..tostring(role) end
  if not same_list(context.session_order,state.order) then return 'SESSION-ORDER' end
  -- a primary already proven returns at once on today's path; the handover only replaces the wait for the proof.
  -- K2 (formal model 03.11.2026): "proven" with the flap-damping hold of the failover ledger, as the running tick
  -- (ledger_hold): a restart must not turn a flapping primary into a proven one. a12-22: the hold of cleanup_hold_fast (boot_hold:
  -- the damped hold, or primary_stable by this boot's unused fast return), so the refusal and the cleanup's return agree
  local settings=env.backend.policy().settings
  local hold=M.boot_hold(env,settings)
  if hold>M.recovery_normalized(settings).primary_stable then settings=merge(settings,{recovery_primary_stable=hold}) end
  -- HOR-1b (power-cut matrix 10.11.2026, 444 cases): under hold_reserve nothing returns from a working reserve - the cleanup
  -- holds it (pair_hold_reason pins it) and the Start was refused TRANSACTION-IN-PROGRESS for good. The policy keeps the
  -- reserve, so the handover adopts it also with a proven primary (a reserve proven failed is returned by the cleanup:
  -- M.cleanup_reason, the F-80 rescue). Under healthy_primary a proven primary still returns on today's path.
  -- a12-5: the proven primary wins only within PRIMARY_GRACE of the first check; after it the first working channel is kept
  if not M.keeps_reserve(M.recovery_normalized(settings)) and not M.primary_grace_over(env)  -- a12-38: keeps_reserve (was: hold_reserve)
    and env.backend.recovery_ready(value.source,settings)==true then return 'PRIMARY-PROVEN' end
  local lo,lh=env.backend.order()
  if not P.state_order_matches(state,value,lo,lh) then return 'ORDER' end
  local kernel=env.backend.attest_policy()
  if not canon.is_object(kernel) or kernel.verified~=true then
    -- a12-6: the failing check (attest_policy 'site') goes into the reason, so the RAM marker's history names it
    local site=canon.is_object(kernel) and type(kernel.site)=='string' and kernel.site~='' and kernel.site or nil
    return 'KERNEL '..tostring(canon.is_object(kernel) and kernel.code or 'UNVERIFIED')..(site and '@'..site or '')
  end
  if kernel.role~='target' then return 'KERNEL-ROLE '..tostring(kernel.role) end
  local health=env.backend.health(value.target)
  if health~=true then return 'RESERVE-HEALTH '..tostring(health==nil and 'UNKNOWN' or health) end
  return nil,kernel
end
-- a12-8 FAST BOOT core (owner 11.11.2026, setting boot_mode 'fast' default | 'same'): after a boot with a SETTLED journal (none /
-- ROLLED-BACK), the owner's Auto wanted (boot_resume.wanted: resume marker, no newer Stop latch) and boot_mode 'fast', the stock
-- route policy of the SAVED order is built at once (backend.boot_kernel_unrouted: MT3000, wholly unrouted kernel, vendor lock free;
-- backend.boot_rebuild: stock boot prefix + rtp2.sh) instead of waiting ~200 s for the resume session. GL's killswitch chains and the
-- per-tunnel blackhole routes keep the LAN VPN-only (a tunnel that is down drops, never WAN). No flash write of ours, no session, no
-- Start (Auto never starts silently); an owner Stop skips it; a power cut repeats it on the next boot. Python: pair_auto.boot_fast_carry.
M.BOOT_MODES={fast=true,same=true}
function M.boot_mode(settings)
  local value=canon.is_object(settings) and settings.boot_mode or nil
  if type(value)=='string' and M.BOOT_MODES[value] then return value end
  return 'fast'
end
function M.boot_fast_carry(env)
  -- a12-10: thin wrapper (the a12-8 rebuild is now early_carry's carry_build, under carry.lock): true when this call carried
  local ok,status=pcall(M.early_carry_once,env)
  return ok and (status=='CARRY' or status=='BOOT-CARRY-SAVED-FIRST')
end
-- a12-9 EARLY CARRY on the first proven tunnel (owner 11.11.2026 #2, #6) - Python: pair_auto.fast_carry_tick. ONE atomic volatile swap of
-- the two TUNNEL jumps (backend.carry_swap), only while no session runs (phase RUNNING/STARTING), boot_mode fast, Auto wanted, settled
-- journal, stock kernel graph of the saved order, saved-first tunnel not healthy and the other proven by a fresh backend.health. Back to
-- the saved order after FAST_CARRY_BACK s of stability, once. begin calls fast_carry_release first. RAM marker fast-carry.json.
M.FAST_CARRY_FILE='fast-carry.json'
M.FAST_CARRY_EVERY=5
M.FAST_CARRY_WINDOW=600
M.FAST_CARRY_BACK=60
local carry_checked=nil
function M.carry_reset() carry_checked=nil end
local function carry_log(env,text)
  pcall(function() require('takeover_journal').event('carry',{t=text}) end)  -- a12-41: gated observation
  boot_step(env,text)
  pcall(function() require('durable').log(text) end)
end
local function carry_code(err) return type(err)=='table' and err.code or tostring(err) end
function M.carry_boot_id(env)
  local raw=env.run.fs.read('/proc/sys/kernel/random/boot_id')
  local id=type(raw)=='string' and string.match(raw,'^%s*(.-)%s*$') or nil
  if not id or id=='' then error('NO-BOOT-ID',0) end
  return id
end
M.OWN_HANDOVER_WAIT=30  -- a12-13: seconds a boot handover waits for the own carry's hand-off to GL (Python: pair_auto.OWN_HANDOVER_WAIT)
function M.carry_marker(env)
  local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.FAST_CARRY_FILE,nil)
  if canon.is_object(row) and row.boot_id==M.carry_boot_id(env) then return row end
  return nil
end
-- a copy of the marker with fields set (NULL removes a field)
local function carry_row(marker,fields)
  local out=canon.object({})
  if canon.is_object(marker) then for key,item in pairs(marker) do out[key]=item end end
  for key,item in pairs(fields) do if item==NULL then out[key]=nil else out[key]=item end end
  return out
end
local function carry_store(env,row)
  row=carry_row(row,{boot_id=M.carry_boot_id(env),uptime=canon.float(env.run.clock())})
  ctl.write_json(env.run,env.runtime..'/'..M.FAST_CARRY_FILE,row)
  return row
end
M.carry_store=carry_store  -- a12-10: exposed for the early carry (and its test doubles)
function M.carry_gate(env,marker)
  if M.boot_mode(env.backend.policy().settings)~='fast' then return 'MODE' end
  local wok,wanted=pcall(require('boot_resume').wanted,function(p) return env.run.fs.read(p) end,env.persist)
  if not wok or wanted~=true then return 'BOOT-CARRY-NOT-WANTED' end
  local phase=T.journal_read(env).phase
  local held=canon.is_object(marker) and marker.early==true and (phase=='COMMITTED' or phase=='HELD-ON-RESERVE')
  if phase~=nil and phase~='ROLLED-BACK' and not held then return 'JOURNAL' end
  local state=M.read_state(env)
  if canon.is_object(state) and (state.phase=='RUNNING' or state.phase=='STARTING') then return 'SESSION' end
  return nil
end
function M.carry_first(env)
  local B=env.backend
  local vok,view=pcall(B.carry_view)
  if not vok then return 'BOOT-CARRY-NO-GRAPH' end
  local first,other=view.profiles[1],view.profiles[2]
  if view.kernel_first~=view.tunnels[1] then return 'BOOT-CARRY-KERNEL-ORDER' end
  if B.health(first)==true then
    carry_store(env,canon.object({carrier=first,primary=first,swapped=false,done=true}))
    M.boot_carry(env,canon.object({id=first,name=first}),'source')
    return 'BOOT-CARRY-SAVED-FIRST'
  end
  if B.health(other)~=true then return 'WAIT' end
  local current=M.carry_marker(env)
  if current~=nil and current.early==true then return 'EARLY' end  -- a12-10: early_carry decided; never swap again
  carry_store(env,canon.object({carrier=other,primary=first,swapped=true,used=true,done=false}))  -- intent first: a crash never allows a second swap
  local sok,serr=pcall(B.carry_swap,other)
  if not sok then boot_step(env,'fast boot: carry swap failed '..tostring(carry_code(serr)));return 'BOOT-CARRY-SWAP-FAILED' end
  M.boot_carry(env,canon.object({id=other,name=other}),'target')
  carry_log(env,'fast boot: carry on '..other)
  return 'CARRY'
end
function M.carry_back(env,marker,up)
  if marker.stay==true then return 'STAY' end  -- a12-11: the carry stays on the first working channel (P3: never off a working primary)
  local B=env.backend
  local vok,view=pcall(B.carry_view)
  if not vok then carry_store(env,carry_row(marker,{swapped=false,done=true,released='GRAPH'}));return 'BOOT-CARRY-GRAPH-GONE' end
  local primary=view.profiles[1]
  if marker.carrier~=view.profiles[2] or marker.primary~=primary then
    carry_store(env,carry_row(marker,{swapped=false,done=true,released='REBUILT'}));return 'REBUILT'
  end
  if view.kernel_first==view.tunnels[1] then
    carry_store(env,carry_row(marker,{swapped=false,done=true,released='SAVED'}));return 'UNDONE'
  end
  if B.health(primary)~=true then
    if marker.since~=nil then carry_store(env,carry_row(marker,{since=NULL,sample=canon.float(up)})) end
    return 'BOOT-CARRY-PRIMARY-WAIT'
  end
  local since,sample=num(marker.since),num(marker.sample)
  if since==nil or since>up or sample==nil or up-sample>M.FAST_CARRY_EVERY*6 then since=up end
  if up-since<M.FAST_CARRY_BACK then
    carry_store(env,carry_row(marker,{since=canon.float(since),sample=canon.float(up)}));return 'BOOT-CARRY-STABLE-WAIT'
  end
  if not pcall(B.carry_swap,primary) then return 'BOOT-CARRY-BACK-RETRY' end
  carry_store(env,carry_row(marker,{swapped=false,done=true,back=true,since=NULL}))
  carry_log(env,'fast boot: back to the saved order after 60 s')
  return 'BACK'
end
function M.carry_closed(env,marker,reason)
  if not (marker~=nil and marker.swapped==true) then
    if marker==nil and reason=='SESSION' then carry_store(env,canon.object({swapped=false,done=true,released='SESSION'})) end
    return reason
  end
  if reason=='SESSION' or reason=='JOURNAL' then
    carry_store(env,carry_row(marker,{swapped=false,done=true,released=reason}));return reason
  end
  local ok,err=pcall(env.backend.carry_swap,marker.primary)
  if not ok and carry_code(err)~='BOOT-CARRY-GRAPH' then return 'BOOT-CARRY-UNDO-RETRY' end
  carry_store(env,carry_row(marker,{swapped=false,done=true,released=reason}))
  return reason
end
function M.fast_carry_tick(env)
  pcall(M.wg_side,env)  -- a12-22: the WireGuard endpoint seed's backstop, refresh and Stop cleanup ('OFF' when switched off; pair_own.lua)
  local ok,result=pcall(function()
    local up=env.run.clock()
    local marker=M.carry_marker(env)
    if marker~=nil and marker.own==true then return M.own_tick(env) end  -- a12-11: the own carry (probe, hand-off, Stop) first
    if marker~=nil and marker.done==true then return 'DONE' end
    local active=marker~=nil and marker.swapped==true
    if not active and up>M.FAST_CARRY_WINDOW then return 'WINDOW' end
    if not active and marker~=nil and marker.early==true then return 'DONE' end  -- a12-10: early_carry decided; never swap again
    if carry_checked~=nil and up>=carry_checked and up-carry_checked<M.FAST_CARRY_EVERY then return 'RATE' end
    carry_checked=up
    local reason=M.carry_gate(env,marker)
    if reason~=nil then return M.carry_closed(env,marker,reason) end
    if active then return M.carry_back(env,marker,up) end
    if M.carry_busy(env) then return 'BOOT-CARRY-EARLY-WATCH' end  -- a12-10: the early watcher is at work, the health based fallback waits
    return M.carry_first(env)
  end)
  return ok and result or 'ERROR'
end
function M.fast_carry_release(env)
  M.carry_session_mark(env)  -- a12-10: a session of this boot begins - the early watcher stops (SESSION)
  if not M.own_session_release(env) then return false end  -- a12-11: the session owns the kernel; the own carry goes first
  local ok,result=pcall(function()
    local marker=M.carry_marker(env)
    if marker==nil or marker.swapped~=true then return true end
    local sok,serr=pcall(env.backend.carry_swap,marker.primary)
    if not sok and carry_code(serr)~='BOOT-CARRY-GRAPH' then return false end
    carry_store(env,carry_row(marker,{swapped=false,done=true,released='BEGIN'}))
    boot_step(env,'fast boot: carry undone before the session begins')
    return true
  end)
  return ok and result==true
end
-- a12-10 EARLY CARRY (owner rule 11.11.2026 09:45, overrides 'first PROVEN') - Python: pair_auto.early_carry. By default (boot_mode fast) the LAN
-- is carried at once by the first tunnel of the pair that netifd reports up (backend.tunnel_up) AND that passes ONE quick probe through itself
-- (backend.recheck(id,1)); no backend.health, no wait_quiet, no attestation. Watched from the netifd start by the hotplug script 61-homensai-carry
-- (auto.lua carry-watch; one watcher per boot under carry.lock) and once by the supervisor at its start (early_carry_once). The stock graph is
-- built first on a wholly unrouted kernel (backend.carry_build: recovery prefix + ONE rtp2.sh, never waits); GL's killswitch keeps it VPN-only.
-- The RAM marker is written BEFORE the swap. No Start, no session, no journal/UCI/flash write.
M.EARLY_PROBE_SECONDS=1
M.CARRY_LOCK_FILE='carry.lock'
M.EARLY_STOP={CARRY=true,['BOOT-CARRY-SAVED-FIRST']=true,DONE=true,CARRYING=true,['BOOT-CARRY-PLATFORM']=true,MODE=true,['BOOT-CARRY-NOT-WANTED']=true,SESSION=true,WINDOW=true}
local function early_log(env,text)
  pcall(boot_step,env,text)
  pcall(function() require('durable').log(text) end)
end
local function shell_quote(s) return [[']]..s..[[']] end
local function carry_pid(env)
  local ok,raw=pcall(env.run.fs.read,'/proc/self/stat')
  if ok and type(raw)=='string' then return string.match(raw,'^(%d+)') end
  return nil
end
local function carry_holder(env,path)
  local ok,raw=pcall(env.run.fs.read,path)
  if ok and type(raw)=='string' then return string.match(raw,'^%s*(%d+)') end
  return nil
end
function M.carry_alive(env,pid)
  local ok,raw=pcall(env.run.fs.read,'/proc/'..pid..'/cmdline')
  if not ok or type(raw)~='string' then return false end
  return string.find(raw,'auto.lua',1,true)~=nil or string.find(raw,'native_switch',1,true)~=nil
end
-- non-blocking RAM lock RUNTIME/carry.lock (Lua 5.1 has no flock: an atomic link(2) of a file holding our pid; a dead holder is replaced)
function M.carry_lock(env)
  local me=carry_pid(env)
  if not me then return nil end
  local path=env.runtime..'/'..M.CARRY_LOCK_FILE
  local tmp=path..'.'..me
  for _=1,2 do
    if not pcall(env.run.fs.write_atomic,tmp,me) then return nil end
    local rc=os.execute('ln '..shell_quote(tmp)..' '..shell_quote(path)..' >/dev/null 2>&1')
    pcall(os.remove,tmp)
    if rc==0 or rc==true then return path end
    local holder=carry_holder(env,path)
    if holder~=nil then
      if holder==me or M.carry_alive(env,holder) then return nil end
      pcall(os.remove,path)
    end
  end
  return nil
end
function M.carry_unlock(env,token)
  if token~=nil and carry_holder(env,token)==carry_pid(env) then pcall(os.remove,token) end
end
function M.carry_busy(env)
  local holder=carry_holder(env,env.runtime..'/'..M.CARRY_LOCK_FILE)
  return holder~=nil and holder~=carry_pid(env) and M.carry_alive(env,holder)
end
function M.carry_journal_phase(env)
  local ok,value=pcall(T.journal_read,env)
  if not ok or type(value)~='table' then return false,nil,nil end
  return true,value.phase,value
end
-- boot-B/P2 (owner decision 11.11.2026 18:41; plug data alpha12-10 P2a/P2b: power cut during APPLYING to the reserve, the boot rollback
-- waited KERNEL-POLICY-UNVERIFIED from ~101/107 s to ~160/168 s while the LAN had no internet): auto.recover writes this RAM mark
-- {boot_id, tx} right before it carries the LAN and starts the rollback. Only with it the own carry may act while the journal is in a
-- rollback phase, and only for that transaction of this boot (a live switch: another tx; a power cut: another boot_id).
-- Python: pair_auto.carry_rollback_mark / carry_rollback_live
M.ROLLBACK_PHASE={ARMED=true,APPLYING=true,['WAIT-CLIENT']=true,RESTORING=true}
M.CARRY_ROLLBACK_FILE='carry-rollback.json'
function M.carry_rollback_mark(env,journal)
  local ok,done=pcall(function()
    local tx=type(journal)=='table' and journal.tx or nil
    if type(tx)~='string' or tx=='' then return false end
    ctl.write_json(env.run,env.runtime..'/'..M.CARRY_ROLLBACK_FILE,canon.object({boot_id=M.carry_boot_id(env),tx=tx}))
    return true
  end)
  return ok and done==true
end
function M.carry_rollback_live(env,journal)
  local ok,live=pcall(function()
    if type(journal)~='table' or M.ROLLBACK_PHASE[journal.phase]~=true then return false end
    local tx=journal.tx
    if type(tx)~='string' or tx=='' then return false end
    local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.CARRY_ROLLBACK_FILE,nil)
    return canon.is_object(row) and row.tx==tx and row.boot_id==M.carry_boot_id(env)
  end)
  return ok and live==true
end
-- a12-50 (9561 class, plug -49 nt10-plugp23755): this boot's recovery rolled journal.tx back (ROLLED-BACK, the RAM rollback mark of
-- this boot and tx) while its own carry still carries the LAN: rollback_carry_table accepts our rule for the old session's cleanup.
-- Read-only, never raises. Python: pair_auto.carry_rollback_done
function M.carry_rollback_done(env,journal)
  local ok,done=pcall(function()
    if type(journal)~='table' or journal.phase~='ROLLED-BACK' then return false end
    local tx=journal.tx
    if type(tx)~='string' or tx=='' then return false end
    local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.CARRY_ROLLBACK_FILE,nil)
    return canon.is_object(row) and row.tx==tx and row.boot_id==M.carry_boot_id(env)
  end)
  return ok and done==true
end
-- a12-10 review: a persisted RUNNING/STARTING is a live session only when a session of THIS boot began (RAM mark written by
-- fast_carry_release, the first step of begin and of the boot handover). Python: pair_auto.carry_session_mark / carry_session_live
M.SESSION_MARK_FILE='carry-session.json'
function M.carry_session_mark(env)
  pcall(function() ctl.write_json(env.run,env.runtime..'/'..M.SESSION_MARK_FILE,canon.object({boot_id=M.carry_boot_id(env)})) end)
end
function M.carry_session_live(env)
  local ok,live=pcall(function()
    local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.SESSION_MARK_FILE,nil)
    return canon.is_object(row) and row.boot_id==M.carry_boot_id(env)
  end)
  return ok and live==true
end
-- a12-24 (plug alpha12-23 P3): the phase of the persisted pair session record (STARTING, RUNNING, STOPPING, STOPPED, HELD, FAILED) or
-- nil (none, unreadable). The session mark above says only that a session of this boot BEGAN (a refused boot handover writes it too);
-- own_step's SESSION-GL release waits for RUNNING. Review G1: RUNNING counts only when THIS boot wrote it (SESSION_RUN_FILE of this
-- boot and this record id); a record still RUNNING from the boot before the power cut reads STARTING (the resumed begin() is still
-- to come). Read-only, never raises. Python: pair_auto.carry_session_phase
function M.carry_session_phase(env)
  local ok,phase=pcall(function()
    local state=M.read_state(env)
    if type(state)=='table' and type(state.phase)=='string' then
      if state.phase=='RUNNING' then
        local row=ctl.read_json_safe(env.run,env.runtime..'/'..M.SESSION_RUN_FILE,nil)
        if not (type(row)=='table' and row.boot_id~=nil and row.boot_id==M.carry_boot_id(env) and row.id==state.id) then return 'STARTING' end
      end
      return state.phase
    end
    return nil
  end)
  if ok then return phase end
  return nil
end
function M.early_gate(env)
  local B=env.backend
  if B.carry_platform()~=true then return 'BOOT-CARRY-PLATFORM' end
  if env.run.clock()>M.FAST_CARRY_WINDOW then return 'WINDOW' end
  if M.boot_mode(B.policy().settings)~='fast' then return 'MODE' end
  local wok,wanted=pcall(require('boot_resume').wanted,function(p) return env.run.fs.read(p) end,env.persist)
  if not wok or wanted~=true then return 'BOOT-CARRY-NOT-WANTED' end
  local state=M.read_state(env)
  if canon.is_object(state) and (state.phase=='RUNNING' or state.phase=='STARTING') and M.carry_session_live(env) then return 'SESSION' end
  local marker=M.carry_marker(env)
  if marker~=nil then
    if marker.done==true then return 'DONE' end
    if marker.swapped==true then return 'CARRYING' end
  end
  local jok,phase=M.carry_journal_phase(env)
  if not jok or (phase~=nil and phase~='ROLLED-BACK' and phase~='COMMITTED' and phase~='HELD-ON-RESERVE') then return 'JOURNAL' end
  return nil
end
function M.early_carry(env,iface)
  local ok,result=pcall(function()
    local B=env.backend
    local reason=M.early_gate(env)
    if reason~=nil then return reason end
    local members=B.carry_pair()
    if iface~=nil then
      local known=false
      for _,m in ipairs(members) do if m.interface==iface then known=true end end
      if not known then return 'NOT-PAIR' end
    end
    local exists,any={},false
    for _,m in ipairs(members) do if B.tunnel_up(m)==true then exists[m.id]=true;any=true end end
    if not any then return 'WAIT' end
    local vok,view=pcall(B.carry_view)
    if not vok then
      local code=carry_code(view)
      if code~='BOOT-CARRY-GRAPH' then return code end
      local bok,built=pcall(B.carry_build)
      if not bok then
        code=carry_code(built)
        return code=='VENDOR-WORKER-BUSY' and 'BUSY' or code
      end
      if built~=true then return 'BOOT-CARRY-NO-GRAPH' end
      early_log(env,'fast boot: stock route policy built for the early carry')
      M.fast_boot_write(env,'waiting-vpn',nil)
      view=B.carry_view()
    end
    local profiles,tunnels=view.profiles,view.tunnels
    local saved=profiles[1]
    local marker=M.carry_marker(env)
    if marker~=nil and marker.carrier~=nil then
      for i=1,2 do if profiles[i]==marker.carrier and view.kernel_first==tunnels[i] then return 'CARRYING' end end
    end
    local picked=nil
    for i=1,2 do
      if exists[profiles[i]] and B.recheck(profiles[i],M.EARLY_PROBE_SECONDS)==true then picked=i;break end
    end
    if picked==nil then return 'WAIT' end
    local ident,tunnel=profiles[picked],tunnels[picked]
    local swapped=ident~=saved
    M.carry_store(env,canon.object({carrier=ident,primary=saved,swapped=swapped,used=true,done=not swapped,early=true}))  -- intent first
    local did=false
    if view.kernel_first~=tunnel then
      local sok,serr=pcall(B.carry_swap,ident)
      if not sok then
        local code=carry_code(serr)
        if code=='BOOT-CARRY-UNVERIFIED' then early_log(env,'fast boot: carry swap unverified');return 'BOOT-CARRY-SWAP-FAILED' end
        M.carry_store(env,canon.object({swapped=false,done=false}))  -- the swap did not happen: the next pass tries again
        return code=='VENDOR-WORKER-BUSY' and 'BUSY' or code
      end
      did=true
    end
    M.boot_carry(env,canon.object({id=ident,name=ident}),ident==saved and 'source' or 'target')
    M.fast_boot_write(env,'carrying',ident)
    early_log(env,'fast boot: carry on '..ident..' at '..tostring(math.floor(env.run.clock()))..' s (no proof)')
    return (ident==saved and not did) and 'BOOT-CARRY-SAVED-FIRST' or 'CARRY'
  end)
  if ok then return result end
  return type(result)=='table' and result.code or 'ERROR'
end
function M.early_carry_once(env)
  local token=M.carry_lock(env)
  if token==nil then return 'LOCKED' end
  local ok,status=pcall(M.own_then_early,env)
  M.carry_unlock(env,token)
  return ok and status or 'ERROR'
end
-- a12-21 (T_lan <= 70 s after power-on; plug: tunnel up ~70 s, carry ~73 s): between two passes the watcher waits CARRY_WAIT_SLICES
-- slices of CARRY_WAIT_SLICE s (~1 s, as before) and wakes at once when the ifup hotplug 61-homensai-carry left the RAM kick file
-- RUNTIME/carry.kick (written tmp + mv). The kick is consumed (removed); a missing or unremovable file is no kick. So the own carry is
-- placed within ~0.5 s of a tunnel's ifup, while the hotplug itself never waits. nap(seconds) is the real sleep (auto.lua: sys.sleep,
-- nixio.nanosleep); without one the old plain 'sleep 1'. Python: pair_auto.CARRY_KICK_FILE / carry_kicked / carry_wait
M.CARRY_KICK_FILE='carry.kick'
M.CARRY_WAIT_SLICE=0.25
M.CARRY_WAIT_SLICES=4
function M.carry_kicked(env)
  local ok,done=pcall(os.remove,env.runtime..'/'..M.CARRY_KICK_FILE)
  return ok and done==true
end
function M.carry_wait(env,nap)
  if type(nap)~='function' then os.execute('sleep 1');return 'SLEPT' end
  for _=1,M.CARRY_WAIT_SLICES do
    if M.carry_kicked(env) then return 'KICK' end
    nap(M.CARRY_WAIT_SLICE)
  end
  return 'SLEPT'
end
function M.carry_watch(env,iface,sleep)
  sleep=sleep or function() M.carry_wait(env,env.carry_nap) end
  local token=M.carry_lock(env)
  if token==nil then return 'LOCKED' end
  local status='ERROR'
  local ok=pcall(function()
    -- a12-14 A1 (owner 12.11.2026): the tunnels come up at the first WAN/wwan ifup (~55 s), not at our service start (~75-90 s).
    -- Python: pair_auto.carry_watch
    pcall(M.lab_boot_start,env,iface)  -- a12-48 H6/H7 (stand switches; defaults: nothing)
    if type(M.own_boot_start)=='function' then pcall(M.own_boot_start,env) end
    for _=1,M.FAST_CARRY_WINDOW+5 do
      status=M.own_then_early(env)
      if status=='BOOT-CARRY-NOT-WANTED' then M.stop_restore(env);M.stop_nudge(env) end
      if M.EARLY_STOP[status] or status=='HANDED' then return end
      sleep()
    end
    status='WINDOW'
  end)
  M.carry_unlock(env,token)
  return ok and status or 'ERROR'
end
-- a12-43 (plug -39/-40/-41 P4/P8: GL never rotated in a boot where the early stock reload PREP-STOCK-NETWORK-APPLIED ran at 54-69 s; it
-- ran only from the service's first pass, which starts behind rcS): under the owner's Stop the watcher (first WAN/wgclient ifup) also
-- runs the after-Stop restore once (backend.autostart_after_stop: no child unless a preparation record is left; every condition re-checked
-- under the control lock), so the restored autostart and its one stock reload come by the WAN ifup at the latest. Never raises.
-- Python: pair_auto.stop_restore
-- a12-48 H7 (lab.ntp_wait s, default 0 = no wait): the boot watcher waits before its first step until the wall clock stepped by at least
-- NTP_STEP s against the uptime or lab.ntp_wait s passed; H6 (lab.boot_hook lan): one line with the starting event. Python: lab_boot_start
M.NTP_STEP=2
M.NTP_POLL=0.5
function M.lab_boot_start(env,iface)
  local ok,res=pcall(function()
    if lab_get('boot_hook','wan')~='wan' then
      lab_action('boot_hook','boot watcher started by '..tostring(iface or '-')..' at '..string.format('%d',math.floor(env.run.clock()))..' s')
    end
    local limit=lab_get('ntp_wait',0)
    if type(limit)~='number' or limit<=0 then return 'OFF' end
    local nap=type(env.carry_nap)=='function' and env.carry_nap or function() os.execute('sleep 1') end
    local wall=type(env.run.wall)=='function' and env.run.wall or os.time
    local start=env.run.clock()
    local base=wall()-start
    for _=1,math.floor(limit/M.NTP_POLL)+2 do
      local up=env.run.clock()
      local step=(wall()-up)-base
      if math.abs(step)>=M.NTP_STEP then
        lab_action('ntp_wait','wall clock stepped '..string.format('%d',step)..' s at '..string.format('%d',math.floor(up))..' s after '
          ..string.format('%d',math.floor(up-start))..' s of wait; the boot watcher goes on')
        return 'STEP'
      end
      if up-start>=limit then break end
      nap(M.NTP_POLL)
    end
    lab_action('ntp_wait','no NTP step within '..string.format('%d',limit)..' s at '..string.format('%d',math.floor(env.run.clock()))
      ..' s; the boot watcher goes on')
    return 'TIMEOUT'
  end)
  if ok then return res end
  return 'OFF'
end
function M.stop_restore(env)
  if lab_get('prep_early',true)~=true then  -- a12-48 H8 (lab.prep_early 0): the restore from the service's first pass only (-42)
    pcall(function() lab_action('prep_early','the after-Stop restore is not run by the boot watcher at '
      ..string.format('%d',math.floor(env.run.clock()))..' s',0) end)
    return nil
  end
  local ok,res=pcall(function()
    local backend=env.backend
    if type(backend)=='table' and type(backend.autostart_after_stop)=='function' then return backend.autostart_after_stop() end
    return nil
  end)
  if ok then return res end
  return nil
end
-- a12-40 (owner 16.11.2026, P4.1 / VPN-FLT-046): under the owner's Stop the watcher observes GL's own WireGuard client and runs GL's
-- KEYPAIR-CREATED handler once when GL's event waits behind its kmwan hotplug (gl_nudge.lua). The gate is re-read every pass. nap(s)
-- = env.carry_nap (auto.lua: the real sleep), else the plain 'sleep'. Never raises. Python: pair_auto.stop_nudge
function M.stop_nudge(env)
  if lab_get('gl_nudge',true)~=true then  -- a12-48 H5 (lab.gl_nudge 0): no observation, no nudge (as -39)
    pcall(function() lab_action('gl_nudge','no gl_nudge watch under Stop at '..string.format('%d',math.floor(env.run.clock()))..' s',0) end)
    return 'OFF'
  end
  local ok,status=pcall(function()
    local nudge=require('gl_nudge')
    local nap=type(env.carry_nap)=='function' and env.carry_nap or nil
    return nudge.watch(env,function() return (M.own_gate(env))=='BOOT-CARRY-NOT-WANTED' end,function(text) early_log(env,text) end,
      function() return env.run.clock() end,nap)
  end)
  if ok then return status end
  return 'ERROR'
end
-- a12-11 own early carry at tunnel-up (logic in pair_own.lua, attached here; Python: pair_own.py via the pair_auto entry points)
require('pair_own').attach(M,{null=NULL,num=num,code=carry_code,log=early_log})
-- a12-22: the WireGuard endpoint seed logs like the early carry (boot step + system log). Python: wg_seed._log (pair_auto.carry_log)
require('wg_seed').log=early_log
-- a12-6, root cause of KERNEL-POLICY-UNVERIFIED (MT3000 plug P3, alpha12-5, 10.11.2026; read-only probes in the held window at
-- uptime 91/153/214 s): after a cold boot on the reserve the mangle table had NO route-policy graph (no VPN_PREROUTING_HOOK,
-- ROUTE_POLICY or TUNNELn chains): GL's rtp2.sh exits without /tmp/run/vpn-client-booted, and the stock vpn-client boot that
-- creates it is removed by our preparation (PREP-STOCK-VPN-BOOT). Held on the reserve nobody ran rtp2.sh, so the handover
-- attestation failed on every pass (and the LAN had no route) until the damped rollback ~560 s after the boot. The boot handover
-- now rebuilds the stock graph of the committed order ONCE per boot, only on an unrouted kernel (nothing to overwrite), the
-- journal on the reserve, the live order the journal's and the vendor lock free; the order is not changed, the VPN-only guard of
-- the held journal stays. Python: pair_auto.boot_rebuild_due / boot_rebuild.
M.BOOT_REBUILD_FIELD='rebuilt'
-- a12-19 (plug 12.11.2026 alpha12-18 P3: the one rebuild of the boot failed VENDOR-WORKER-BUSY at 118 s and was never tried again):
-- a try refused VENDOR-WORKER-BUSY (marker field rebuild_busy, written AFTER the refusal; a cut or any other error leaves it unset, so
-- as before nothing repeats) is tried again every BOOT_REBUILD_EVERY s, at most BOOT_REBUILD_TRIES tries in this boot, and only while
-- boot_rebuild_due still holds. Each try is recorded BEFORE the write (rebuilt = its uptime, rebuild_tries).
-- Python: pair_auto.BOOT_REBUILD_TRIES / boot_rebuild_open
M.BOOT_REBUILD_TRIES=3
M.BOOT_REBUILD_EVERY=10
-- a12-22 review D1: the busy retry window closes when no new try came within BOOT_REBUILD_EVERY + BOOT_REBUILD_GRACE s of the last one
-- (GL's own reload routed the kernel again, so boot_rebuild_due no longer fires). Python: pair_auto.BOOT_REBUILD_GRACE
M.BOOT_REBUILD_GRACE=10
-- a12-22 review D3: the recorded tries read leniently as a number; 1 when unreadable. Python: pair_auto._rebuild_tries
local function rebuild_tries(marker)
  local tries=num(marker.rebuild_tries)
  if tries==nil or tries~=tries or tries==math.huge or tries==-math.huge then return 1 end
  return tries
end
-- a12-19: the own carry stays through the whole boot handover and goes by own_step's session rule (SESSION-GL) after it; a KERNEL
-- refusal that still lasts OWN_HANDOVER_BOUND s from the carry start releases it (HANDOVER) - a12-20: only once GL's path is proven
-- for the LAN - so the next pass attests without it (the a12-13 no-deadlock rule). Python: pair_auto.OWN_HANDOVER_BOUND
M.OWN_HANDOVER_BOUND=120
function M.boot_rebuild_open(marker,now)
  if type(marker)~='table' then return false end
  local last=marker[M.BOOT_REBUILD_FIELD]
  if last==nil then return true end
  local tries=rebuild_tries(marker)
  last=num(last)
  -- a12-22 post-fix review: below the bound that closes the holds (boot_rebuild_left): 'closed' => no try. Python: boot_rebuild_open
  return marker.rebuild_busy==true and tries<M.BOOT_REBUILD_TRIES and last~=nil and type(now)=='number' and now-last>=M.BOOT_REBUILD_EVERY
    and now-last<M.BOOT_REBUILD_EVERY+M.BOOT_REBUILD_GRACE
end
-- a12-22 (plug alpha12-21 P3 10:55, a 12 s client gap: the carry followed GL onto the reserve at 100 s, SESSION-GL released it at
-- 108.5 s, GL's graph went and our rebuild was refused VENDOR-WORKER-BUSY at 115.5 s, the LAN without a route ~115-127 s): this boot's
-- rebuild may still come - never tried, or the last try refused VENDOR-WORKER-BUSY with tries left (the retry window, its spacing
-- aside). Read-only. Python: pair_auto.boot_rebuild_left
-- Review D1: with the uptime now, the window closes once no new try came within BOOT_REBUILD_EVERY + BOOT_REBUILD_GRACE s of the last.
function M.boot_rebuild_left(marker,now)
  if type(marker)~='table' then return false end
  local last=marker[M.BOOT_REBUILD_FIELD]
  if last==nil or last==NULL then return true end
  last=num(last)
  if type(now)=='number' and last~=nil and finite(last) and now-last>=M.BOOT_REBUILD_EVERY+M.BOOT_REBUILD_GRACE then return false end
  return marker.rebuild_busy==true and rebuild_tries(marker)<M.BOOT_REBUILD_TRIES
end
-- a12-19: the bounded fallback of an own carry kept through a refused handover. Never raises. Python: pair_auto._own_handover_bound
function M.own_handover_bound(env,reason)
  local ok,res=pcall(function()
    if string.sub(tostring(reason),1,6)~='KERNEL' then return false end
    local marker=M.carry_marker(env)
    if type(marker)~='table' or marker.own~=true then return false end
    local own_at=num(marker.own_at)
    local up=env.run.clock()
    local age=nil
    if own_at~=nil then age=up-own_at end
    if age~=nil and age>=0 and age<M.OWN_HANDOVER_BOUND then return false end
    -- a12-19 review: from the bound on, release once GL's graph really routes the LAN. a12-20 (owner 12.11.2026: no interruption
    -- once online): ONLY onto GL's path proven for the LAN (pair.own_release_to_gl; GL's other tunnel resets the carrier's flows);
    -- the a12-19 hard bound (a stock graph merely existing) is gone. No endless hold: the session mark of fast_carry_release lets
    -- own_step's OWN_SESSION_CEILING bound the carry. Python: pair_auto._own_handover_bound
    return M.own_release_to_gl(env,marker,'HANDOVER',true)==true
  end)
  return ok and res==true
end
function M.boot_rebuild_due(env,state,value,context)
  local ok,result=pcall(function()
    if context==nil or (value.phase~='COMMITTED' and value.phase~='HELD-ON-RESERVE') then return false end
    if P.current_role(value)~='target' or not same_list(context.session_order,state.order) then return false end
    local lo,lh=env.backend.order()
    if not P.state_order_matches(state,value,lo,lh) then return false end
    -- MT3000, unrouted kernel, vendor lock free (backend.boot_kernel_unrouted)
    return type(env.backend.boot_kernel_unrouted)=='function' and env.backend.boot_kernel_unrouted()==true
  end)
  return ok and result==true
end
function M.boot_handover(env,state,value,context,stop_revision)
  if stop_revision~=nil or context==nil or (value.phase~='COMMITTED' and value.phase~='HELD-ON-RESERVE') then return false end
  local path=env.runtime..'/'..M.HANDOVER_FILE
  local marker=ctl.read_json_safe(env.run,path,canon.object({}))
  if not canon.is_object(marker) then marker=canon.object({}) end
  -- one handover per boot; a switch this supervisor finished after a restart (forward_resume) gets its own one
  local forward=require('forward_resume').marked(env,value.tx)
  if forward and marker.tx~=value.tx then marker=canon.object({}) end
  if marker.state=='handed' then return false end
  local pending,now,why=M.handover_pending(env,forward and value.tx or nil)
  if not pending then return handover_refused(env,why) end
  -- a12-11: a carry kept on the working primary (stay) is never moved back by the handover. a12-19 (plug 12.11.2026 alpha12-18 P3):
  -- this refusal now comes before any change (after the own release it left the LAN without the carry and without a handover)
  local carried=nil
  pcall(function() carried=M.carry_marker(env) end)
  if type(carried)=='table' and carried.stay==true and carried.swapped==true then return handover_refused(env,'BOOT-CARRY-ON-PRIMARY') end
  local own=type(carried)=='table' and carried.own==true
  if own then
    -- a12-13: wait at most OWN_HANDOVER_WAIT s from the carry start for the own carry's hand-off to GL. a12-19 (plug 12.11.2026
    -- alpha12-18 P3: carry on at 70 s, released HANDOVER at 72 s, then the rebuild failed VENDOR-WORKER-BUSY and the LAN had no route
    -- for 41.5 s): the own carry is NOT released by the handover any more; it stays through the refusals, the rebuild and the check
    -- and goes by own_step's session rule once GL routes the LAN, with the bounded fallback own_handover_bound. The marker's own_at is
    -- a canon.float box after the JSON decode: unboxed as Python reads it. The VPN-only guard always stays.
    local own_at=num(carried.own_at)
    local up=env.run.clock()
    if type(own_at)=='number' and type(up)=='number' and up-own_at>=0 and up-own_at<M.OWN_HANDOVER_WAIT then
      return handover_refused(env,'BOOT-CARRY-OWN-WAIT')
    end
  end
  -- a12-10: the early carry's volatile swap is undone FIRST (as begin's fast_carry_release), so the attestation sees the committed
  -- order; its session mark makes the kernel proof accept exactly the own carry's rule (rollback_carry_table)
  if not M.fast_carry_release(env) then return handover_refused(env,'BOOT-CARRY-UNDO-RETRY') end
  local first=num(marker.first)
  if first==nil or first>now then
    first=now
    marker=handover_carry(marker,{state='waiting',first=canon.float(now),tx=forward and value.tx or NULL})
    ctl.write_json(env.run,path,marker)
  end
  -- a12-22: the own carry rides the saved primary - no reserve-first rebuild and no handover while its proof may still come
  -- (boot_primary_wait); the cleanup's finish_committed returns to it. The session mark above keeps the carry through that restore.
  if own and M.boot_primary_wait(env,state,value,context) then return handover_refused(env,M.BOOT_PRIMARY_WAIT) end
  local up=env.run.clock()
  if M.boot_rebuild_open(marker,up) and M.boot_rebuild_due(env,state,value,context) then
    -- recorded before the write (a cut or an error never repeats it in this boot); a12-19: only a VENDOR-WORKER-BUSY refusal is tried
    -- again (boot_rebuild_open), its mark written after the refusal
    local tries=marker.rebuild_tries
    if type(tries)~='number' then tries=(marker[M.BOOT_REBUILD_FIELD]==nil) and 0 or 1 end
    tries=tries+1
    local row=canon.object({});for key,item in pairs(marker) do row[key]=item end
    row.state='waiting';row.first=canon.float(first);row.tx=forward and value.tx or NULL;row[M.BOOT_REBUILD_FIELD]=canon.float(up)
    row.rebuild_tries=tries;row.rebuild_busy=nil
    marker=row;ctl.write_json(env.run,path,marker)
    local rok,rerr=pcall(env.backend.boot_rebuild)  -- recovery_prefix + apply (rtp2.sh), the committed order unchanged
    if rok then boot_step(env,'pair cleanup rebuilt the missing kernel route policy on the reserve')
    else
      local code=tostring(is_refused(rerr) and rerr.code or (type(rerr)=='table' and rerr.code) or rerr)
      if code=='VENDOR-WORKER-BUSY' then
        local busy=canon.object({});for key,item in pairs(marker) do busy[key]=item end
        busy.rebuild_busy=true;marker=busy;ctl.write_json(env.run,path,marker)
        boot_step(env,'pair cleanup kernel rebuild failed '..code..' (try '..tries..' of '..M.BOOT_REBUILD_TRIES..')')
      else boot_step(env,'pair cleanup kernel rebuild failed '..code) end
    end
  end
  local ok,reason=pcall(M.handover_check,env,state,value,context)
  if not ok then reason='ERROR '..tostring(is_refused(reason) and reason.code or reason) end
  if reason~=nil then
    -- a12-22: no HANDOVER release while a busy rebuild may still be tried (the a12-13 no-deadlock exit otherwise as before)
    local last=marker[M.BOOT_REBUILD_FIELD]
    local retry=last~=nil and last~=NULL and M.boot_rebuild_left(marker,up)
    if own and not retry and M.own_handover_bound(env,reason) then
      local reopen=canon.object({});for key,item in pairs(marker) do reopen[key]=item end
      reopen[M.BOOT_REBUILD_FIELD]=nil;reopen.rebuild_tries=nil;reopen.rebuild_busy=nil
      marker=reopen;ctl.write_json(env.run,path,marker)
    end
    return handover_refused(env,reason)
  end
  env.backend.guard(env.backend.devices())  -- VPN-only on the running tunnels, as the held journal had
  ctl.write_json(env.run,path,handover_carry(marker,{state='handed',first=canon.float(first),tx=value.tx,time=fwall(env)}))
  state.handover=canon.object({tx=value.tx,order=copy_list(state.order),policy_hash=state.policy_hash,at=canon.float(env.run.clock())})
  if #state.owned>0 then
    local flags=canon.object({});for _,interface in ipairs(state.owned) do flags[interface]=state.before_flags[interface] end
    state.kept=copy_list(state.owned);state.kept_flags=flags;state.kept_at=state.handover.at
  end
  state.phase='STOPPED';M.save(env,state)
  boot_step(env,'pair cleanup handover on the reserve '..value.tx)
  return true
end
-- boot_handover may still act on this journal (a read of its first gates)
local function handover_open(env,value)
  local marker=ctl.read_json_safe(env.run,env.runtime..'/'..M.HANDOVER_FILE,canon.object({}))
  if not canon.is_object(marker) then marker=canon.object({}) end
  local forward=require('forward_resume').marked(env,value.tx)
  if forward and marker.tx~=value.tx then marker=canon.object({}) end
  if marker.state=='handed' then return false end
  return (M.handover_pending(env,forward and value.tx or nil))
end
-- a12-22: -> pending, rebuilt at the uptime now (review D1: the busy retry window is bounded by it). pending: the journal held on the reserve (COMMITTED / HELD-ON-RESERVE, role target), its boot handover
-- still open (not handed, handover_pending) and boot_rebuild_left; own_step then neither releases (SESSION-GL) nor follows. rebuilt:
-- the uptime of this boot's last rebuild try or nil (the SESSION-GL hold restarts after it). Never raises; any doubt false, nil.
-- Python: pair_auto.boot_rebuild_pending
function M.boot_rebuild_pending(env,now)
  local ok,pending,rebuilt=pcall(function()
    local jok,phase,value=M.carry_journal_phase(env)
    if not jok or (phase~='COMMITTED' and phase~='HELD-ON-RESERVE') then return false,nil end
    if P.current_role(value)~='target' then return false,nil end
    local marker=ctl.read_json_safe(env.run,env.runtime..'/'..M.HANDOVER_FILE,canon.object({}))
    if not canon.is_object(marker) then marker=canon.object({}) end
    local forward=require('forward_resume').marked(env,value.tx)
    if forward and marker.tx~=value.tx then marker=canon.object({}) end
    local at=nil
    if finite(marker[M.BOOT_REBUILD_FIELD]) then at=num(marker[M.BOOT_REBUILD_FIELD]) end
    if marker.state=='handed' or not M.handover_pending(env,forward and value.tx or nil) then return false,at end
    return M.boot_rebuild_left(marker,now),at
  end)
  if not ok then return false,nil end
  return pending==true,rebuilt
end
-- T4 (trace conformance 04.11.2026, as finding 3 for the outside-change hold): a session HELD on a HELD-ON-RESERVE journal
-- that waits for its primary (a Stop on a dead primary, K8; also with an edit in the GL panel visible) wrote STOPPING, the
-- journal and HELD on every pass, about every 2 s for as long as the primary was down. Read-only: true when this pass would
-- change nothing (the cleanup then writes no file). Any doubt: false, the full cleanup. Python: pair_auto.reserve_waits.
function M.reserve_waits(env,state,value,context,stop_revision)
  if stop_revision~=nil or context==nil or state.phase~='HELD' or state.server_change~=nil or value.phase~='HELD-ON-RESERVE' then return false end
  local ok,result=pcall(function()
    local devices=env.backend.devices()
    if type(devices)~='table' or #devices==0 then return false end
    if handover_open(env,value) then
      -- a12-22: boot_handover marked the session and waits for the primary proof: quiet until the hold changes (the return)
      if M.carry_session_live(env) and M.boot_primary_wait(env,state,value,context) then handover_refused(env,M.BOOT_PRIMARY_WAIT)
      else
        -- a12-6: a held reserve whose stock graph is missing takes the full cleanup (boot_handover rebuilds it once per boot)
        local marker=ctl.read_json_safe(env.run,env.runtime..'/'..M.HANDOVER_FILE,canon.object({}))
        if canon.is_object(marker) and M.boot_rebuild_open(marker,env.run.clock()) and M.boot_rebuild_due(env,state,value,context) then return false end
        -- HOR-1a: the handover is retried for the whole resume window; a pass whose check refuses it (logged once per reason)
        -- and would write the same hold again stays quiet, a pass that can hand over takes the full cleanup
        local reason=M.handover_check(env,state,value,context)
        if reason==nil then return false end
        handover_refused(env,reason)
      end
    end
    -- a12-50: a pass where the bound would close the journal is a full pass (the quiet branch never calls finish_committed)
    if M.cleanup_bound_due(env,state,value,context,stop_revision,M.stop_quick(env,state,stop_revision))~=nil then return false end
    if M.recovery_fallback_due(env,value) then return false end  -- a12-70 (A70-HANG B): the bounded fallback takes a full pass
    return T.hold_unchanged(env,value,M.cleanup_reason(env,state,value,stop_revision),state.order,M.cleanup_hold(env,state,value,stop_revision),
      M.owner_stop(env,state,stop_revision) or M.cleanup_keeps_primary(env,state,value,stop_revision),M.stop_quick(env,state,stop_revision))
  end)
  return ok and result==true
end
-- back to today's path: the old session is HELD again and the next cleanup waits for the primary proof as before.
-- retry (HOR-1a, 10.11.2026): adoptable found the reserve route changed between the handover and the Start's begin (a
-- transient: the same checks passed a moment before): the RAM marker goes back to 'waiting', so a later cleanup pass may hand
-- over once more while the owner's resume still presses Start (paced by its backoff). An expired, stopped or otherwise refused
-- handover is not retried. Python: pair_auto.release_handover.
function M.release_handover(env,state,retry)
  local readopt=canon.is_object(state.handover) and state.handover.readopt==true
  state.handover=nil;state.kept=nil;state.kept_flags=nil;state.kept_at=nil;state.kept_tx=nil
  state.phase='HELD';M.save(env,state)
  if retry==true and not readopt then  -- a re-adoption's record never re-arms the boot handover marker (review a12-3 v032)
    local path=env.runtime..'/'..M.HANDOVER_FILE
    local marker=ctl.read_json_safe(env.run,path,canon.object({}))
    if canon.is_object(marker) and marker.state=='handed' then
      local first=num(marker.first)
      ctl.write_json(env.run,path,handover_carry(marker,{state='waiting',first=canon.float(first or env.run.clock()),tx=marker.tx==nil and NULL or marker.tx}))
    end
  end
  boot_step(env,'pair handover released')
end
-- begin(): the fresh checks of the adoption; the kernel proof or nil. why (a table) gets the class of a refusal: 'IDENTITY' (final),
-- 'ORDER' or 'PROOF' (what handover_check sees too; review a12-3 v055). Python: pair_auto.adoptable.
function M.adoptable(env,selection,value,prior,why)
  why=why or {}
  local function no(reason) why[#why+1]=reason;return nil end
  local ctx=P.metadata(value)
  if ctx==nil or selection.hash~=value.hash or selection.hash~=prior.handover.policy_hash then return no('IDENTITY') end
  if getd(selection.source,'id',nil)~=value.source or getd(selection.target,'id',nil)~=value.target then return no('IDENTITY') end
  if not same_list(ctx.session_order,prior.handover.order) or not same_set(selection.order,prior.handover.order) then return no('IDENTITY') end
  for key,item in pairs(P.proof(selection)) do if canon.encode(getd(ctx,key,NULL))~=canon.encode(item) then return no('IDENTITY') end end
  local lo,lh=env.backend.order()
  if not same_list(lo,P.current_order(value)) or lh~=value.hash or P.current_role(value)~='target' then return no('ORDER') end
  -- a re-adoption (RN) needs the reserve route only, a boot handover the reserve's health too.
  -- a12-7 (MT3000 plug P3 on alpha12-6): the Start's selection is preflight()'s (choose() without the live kernel bindings), so
  -- attest_policy(selection) always failed static-source-binding:None while handover_check verified: a handover/release loop for
  -- the whole resume window. The proof is the backend's own live attestation, tied to this selection. Python: pair_auto.adoptable.
  local kernel
  if prior.handover.readopt==true then kernel=route_on_reserve(env) else kernel=reserve_proven(env,value) end
  if kernel~=nil then
    local ph,pid=kernel.policy_hash,kernel.profile_id
    if (ph~=nil and ph~=NULL and ph~=selection.hash) or (pid~=nil and pid~=NULL and pid~=value.target) then kernel=nil end
  end
  if kernel==nil then no('PROOF') end
  return kernel
end
-- RN (review a12-3 v032): the reserve route of a re-adoption could not be adopted now. As before the re-adoption, the old session
-- is HELD with its readopt code and stays the session of the Auto request: the intent row goes back to the old id under the
-- control lock (Auto stays on, no fail_request, no boot code, the boot marker untouched); the next pass tries the re-adoption
-- again within the readopt budget (M.retry_readopt). -> the readopt code. Python: pair_auto.readopt_failed.
function M.readopt_failed(env,prior)
  local resolution=canon.is_object(prior.operator_resolution) and prior.operator_resolution or {}
  local code=M.READOPT_CODES[resolution.trigger] and resolution.trigger or 'PAIR-EXTERNAL-NETWORK-CHANGE'
  env.run.lock(function()
    local current=M.intent(env)
    if current.mode=='on' and current.id~=prior.id then
      ctl.write_json(env.run,(M.paths(env)),canon.object({mode='on',revision=current.revision,time=fwall(env),id=prior.id,request_source=getd(current,'request_source','unknown')}))
    end
    prior.handover=nil;prior.kept=nil;prior.kept_flags=nil;prior.kept_at=nil;prior.kept_tx=nil
    prior.phase='HELD';prior.recovery_error=code;M.save(env,prior)
  end,env.runtime)
  boot_step(env,'pair re-adoption on the reserve not adoptable now: HELD '..code)
  return code
end
-- a session M.readopt_failed put back (HELD with its readopt code after an automatic re-adoption, the journal still on the reserve)
-- is re-adopted again on the next outside-change pass; any other HELD record is not. Python: pair_auto.retry_readopt.
function M.retry_readopt(env,pending)
  local resolution=canon.is_object(pending.operator_resolution) and pending.operator_resolution or {}
  local phase=T.journal_read(env).phase
  return pending.phase=='HELD' and pending.ran==true and M.READOPT_CODES[pending.recovery_error]==true
    and resolution.reason=='AUTOMATIC-EXTERNAL-CHANGE-READOPT' and resolution.adopted_by=='automatic'
    and (phase=='COMMITTED' or phase=='HELD-ON-RESERVE')
end
-- RN (M.reserve_readopt): the journal stays as the switch left it (same control revision); only the session that carries it is
-- new. Python: pair_auto.begin.
function M.readopt_adopted(env,state,value,kernel)
  pcall(M.remember_selected,env,state,kernel)
  boot_step(env,'pair session re-adopted the reserve '..value.tx)
end
-- the new session's journal says where it started: on the reserve, adopted at this boot
function M.adopt_journal(env,state,value,kernel,revision)
  local now=fwall(env)
  value.boot_adopted=canon.object({session=state.id,time=now,from_phase=value.phase,from_reason=getd(value,'reason',NULL)})
  value.phase='COMMITTED';value.reason='BOOT-RESERVE-ADOPTED';value.confirmed=now;value.control_revision=revision
  value.manual_request_id=nil
  T.journal_write(env,value)
  pcall(M.remember_selected,env,state,kernel)
  T.publish(env,{state='COMMITTED',reason='BOOT-RESERVE-ADOPTED',source=value.source,target=value.target,mode='continuous-pair',proof_scope=M.MODE,
    readiness_verified=true,kernel_policy_verified=true,kernel_proof=kernel,original_restored=false,blockers=canon.array({})})
  boot_step(env,'pair session adopted the reserve '..value.tx)
end

-- RN (PC power-cut matrix 10.11.2026, 8 timelines): Auto runs on the reserve (a COMMITTED switch) and the GL firmware renumbers
-- the WireGuard peer (a new network identity, PAIR-EXTERNAL-NETWORK-CHANGE). On the primary the same change is re-adopted within
-- one pass (M.readopt_running: readopt_class ADOPT, release_session, a new request id, begin()); on the reserve release_session
-- refused any journal but none/ROLLED-BACK, so the session stayed HELD for good: no return to a healthy primary, and a LAN
-- without internet once the reserve died. Now the same adoption hands the reserve route over to the new request, by the
-- identity rules of the boot handover: the journal is this session's own (its session order and policy hash), the current
-- role is the reserve and the live order is the journal's, the kernel proof says role target and a fresh probe says the
-- reserve is healthy. The record ends STOPPED with handover={tx,order,policy_hash,at,readopt=true}; begin() checks everything
-- again (adoptable: the pair's ids, policy hash and roles, the live order, the kernel proof, the reserve health; the profiles
-- and their protocols) and keeps the VPN-only guard while the clients start. The journal is not rewritten: the switch, its
-- confirmation and min_dwell stay as they were, the normal return policy goes on. Any failed check: the old HELD path (the
-- owner's Start or Stop). -> the handover record or nil. Python: pair_auto.reserve_readopt.
function M.reserve_readopt(env,state)
  local value=T.journal_read(env)
  local context=P.metadata(value)
  if context==nil or (value.phase~='COMMITTED' and value.phase~='HELD-ON-RESERVE') then return nil end
  if not canon.is_array(state.order) or not same_list(context.session_order,state.order) or value.hash~=state.policy_hash then return nil end
  local lo,lh=env.backend.order()
  if P.current_role(value)~='target' or not same_list(lo,P.current_order(value)) or lh~=value.hash then return nil end
  -- final matrix 10.11.2026 (dsx-100-1, dsx-135-3): only the kernel proof of the reserve route, no health (the running session
  -- rescues a failed reserve to a healthy primary); Python: pair_auto.reserve_readopt
  if route_on_reserve(env)==nil then return nil end
  return canon.object({tx=value.tx,order=copy_list(state.order),policy_hash=state.policy_hash,at=canon.float(env.run.clock()),readopt=true})
end

-- Owner decision 10.11.2026 ("RESUMED only with traffic"; PC power-cut matrix, 2072 cases): the boot resume said RESUMED as soon
-- as the session record said RUNNING - on the simulator about 65 s after the boot while the WAN came up at 300 s. The supervisor
-- now proves the channel of its session once: in a pass whose kernel policy is verified (attest_policy, role source or target),
-- a health probe through the channel of that role (backend.health: DNS + HTTPS through the tunnel) that passes writes the RAM
-- record boot_resume.TRAFFIC {session,role,time}. Only while a resume waits for it (its RAM row: WAITING / CHANNEL_WAIT, or
-- FAILED / AUTO-RESUME-UNCONFIRMED after the hour), at most every TRAFFIC_PROBE_EVERY s, never again for the same session (a new
-- session, a re-adoption or a boot needs its own proof): no extra probe in normal operation, none of a dead channel beyond that
-- pace (BH-06). Observation-grade: never fails the pass. The boot resume says RESUMED only with this record for its session
-- (boot_resume.proof_level). Python: pair_auto.traffic_proof.
M.TRAFFIC_PROBE_EVERY=15
M.TRAFFIC_WAIT_CODES={['AUTO-RESUME-CHANNEL-WAIT']=true,['AUTO-RESUME-UNCONFIRMED']=true}
local traffic_probe={}
function M.traffic_proof(env,state,selection,kernel)
  local ok,proven=pcall(function()
    local br=require('boot_resume')
    local session=state.id
    local role=canon.is_object(kernel) and kernel.role or nil
    if type(session)~='string' or (role~='source' and role~='target') or kernel.verified~=true then return false end
    local path=env.runtime..'/'..br.TRAFFIC
    local row=ctl.read_json_safe(env.run,path,nil)
    local started=state.started
    if canon.is_object(row) and row.session==session and canon.number(row.started)~=nil and canon.number(row.started)==canon.number(started) then return true end
    local resume=ctl.read_json_safe(env.run,env.runtime..'/'..br.STATE,nil)
    if not (canon.is_object(resume) and (resume.state=='WAITING' or resume.state=='FAILED') and M.TRAFFIC_WAIT_CODES[resume.code]) then return false end
    local now=env.run.clock()
    local last=traffic_probe[session]
    if type(last)=='number' and now-last>=0 and now-last<M.TRAFFIC_PROBE_EVERY then return false end
    traffic_probe={};traffic_probe[session]=now
    if env.backend.health(selection[role].id)~=true then return false end
    ctl.write_json(env.run,path,canon.object({session=session,started=started==nil and NULL or started,role=role,time=fwall(env)}))
    M.boot_carry(env,selection[role],role)
    return true
  end)
  return ok and proven==true
end
-- a12-8 (owner answer 8, the Telegram boot message): the first channel this boot proved with traffic, once per boot (RAM, boot_id):
-- {profile,name,primary,uptime_proven,boot_id}. Written by the traffic proof of the resume. Never raises. Python: pair_auto.boot_carry.
M.BOOT_CARRY_FILE='boot-carry.json'
function M.boot_carry(env,profile,role)
  local ok,written=pcall(function()
    local raw=env.run.fs.read('/proc/sys/kernel/random/boot_id')
    local boot_id=type(raw)=='string' and string.match(raw,'^%s*(.-)%s*$') or nil
    if not boot_id or boot_id=='' then return false end
    local path=env.runtime..'/'..M.BOOT_CARRY_FILE
    local old=ctl.read_json_safe(env.run,path,nil)
    if canon.is_object(old) and old.boot_id==boot_id then return false end
    M.fast_boot_write(env,'carrying',profile.id)  -- a12-9: before boot-carry.json, so a cut between the two writes is repeated
    local name=profile.name;if type(name)~='string' or name=='' then name=profile.id end
    ctl.write_json(env.run,path,canon.object({profile=profile.id,name=tostring(name),primary=role=='source',
      uptime_proven=canon.float(env.run.clock()),boot_id=boot_id}))
    return true
  end)
  return ok and written==true
end

-- a12-9 (owner decision 5): the RAM file fast-boot.json {state 'waiting-vpn'|'carrying',since (uptime s),boot_id,carrier}: the page says
-- why there is no internet right after a power-on (status.fast_boot). A 'waiting-vpn' never overwrites the 'carrying' of the same boot.
-- Observation-grade: never raises. Python: pair_auto.fast_boot_write.
M.FAST_BOOT_FILE='fast-boot.json'
function M.fast_boot_write(env,state,carrier)
  local ok,written=pcall(function()
    if state~='waiting-vpn' and state~='carrying' then return false end
    local raw=env.run.fs.read('/proc/sys/kernel/random/boot_id')
    local boot_id=type(raw)=='string' and string.match(raw,'^%s*(.-)%s*$') or nil
    if not boot_id or boot_id=='' then return false end
    local path=env.runtime..'/'..M.FAST_BOOT_FILE
    if state=='waiting-vpn' then
      local old=ctl.read_json_safe(env.run,path,nil)
      if canon.is_object(old) and old.boot_id==boot_id and old.state=='carrying' then return false end
    end
    ctl.write_json(env.run,path,canon.object({state=state,since=canon.float(env.run.clock()),boot_id=boot_id,
      carrier=(type(carrier)=='string' and carrier~='') and carrier or NULL}))
    return true
  end)
  return ok and written==true
end

-- owner_stopped(state): a Stop (or a give-up) is newer than the last Start of this session - the stop latch
-- native-stop.json against the later of the owner's resume marker auto-resume.json (boot_resume.wanted's decision)
-- and the session's own start (state.started: a programmatic Start leaves no marker, an older latch is not its Stop).
-- A damaged latch is not a Stop (the guard of the outside-change hold is never dropped on a damaged file). Python:
-- pair_auto.owner_stopped.
function M.owner_stopped(env,state)
  local read=function(p) return env.run.fs.read(p) end
  local ok,text=pcall(read,env.persist..'/native-stop.json')
  if not ok or text==nil then return false end
  local dok,latch=pcall(canon.decode,text)
  local stopped=dok and canon.is_object(latch) and num(latch.requested) or nil
  if stopped==nil or not finite(stopped) then return false end
  local mok,mtext=pcall(read,env.persist..'/'..require('boot_resume').MARKER)
  local at=nil
  if mok and mtext~=nil then
    local mdok,marker=pcall(canon.decode,mtext)
    at=mdok and canon.is_object(marker) and marker.enabled==true and num(marker.time) or nil
    if at~=nil and not finite(at) then at=nil end
  end
  local started=canon.is_object(state) and num(state.started) or nil
  local own=started~=nil and finite(started) and (at==nil or started>at)
  if own then at=started end
  if at==nil or stopped<at then return at==nil end
  -- F-155-5 (fault matrix 09.11.2026): no RTC. A latch ahead of a stepped-back wall clock against the session's own start
  -- (a programmatic Start writes no marker; the owner's marker is stamped after such a latch, boot_resume.start_time)
  -- does not tell which came first. Every Stop and give-up rotates the control revision: the session's own revision still
  -- current means no Stop since its Start. A latch whose rotation failed, or no readable revision, stays a Stop. Python:
  -- pair_auto.owner_stopped.
  if own and stopped>env.run.wall() and latch.control_revision_failed~=true then
    local rok,rtext=pcall(read,env.runtime..'/auto-control-revision.json')
    local cok,current=false,nil
    if rok and rtext~=nil then cok,current=pcall(canon.decode,rtext) end
    local n=0
    if cok and canon.is_object(current) then for _ in pairs(current) do n=n+1 end end
    local revision=n==1 and current.revision or nil
    if type(revision)=='string' and #revision==32 and revision:find('^[a-f0-9]+$') and revision==state.revision then return false end
  end
  return true
end

-- K2 (formal model 03.11.2026): the cleanup of a committed/held reserve that no owner Stop asked for (a recovery
-- after a crash or a power cut, a released handover) returns to the primary only after the flap-damping hold of
-- the failover ledger, exactly as the running tick (ledger_hold, committed_recovery_decision): the restart must not
-- reset a hold that was doubled by a flapping primary. A failing reserve is left without the damped hold (as the
-- tick), and an owner Stop returns as before. nil = no damping. a12-22: inside BOOT_RETURN_WINDOW the boot fast return applies here
-- too (M.cleanup_hold_fast). Python: pair_auto.cleanup_hold.
-- Fix 09.11.2026 (MT3000 alpha11): the cleanup ends a session the owner stopped - the Stop request itself (stop_revision)
-- or a Stop latch newer than the last Start (M.owner_stopped: the tick's cleanup after the Stop, a restart, a power cut).
-- finish_committed then returns from the reserve under hold_reserve as under healthy_primary. Python: pair_auto.owner_stop.
function M.owner_stop(env,state,stop_revision)
  if stop_revision~=nil then return true end
  local ok,stopped=pcall(M.owner_stopped,env,state)
  return ok and stopped==true
end

-- a12-47 (owner decision 17.11.2026 «откат как Стоп + журнал», plug -45 P8 83610: a power cut 0.5 s after the owner's Stop on a held
-- reserve; after the boot our guard kept the LAN 117 s (69.5-186.7 s uptime): 84 s the reserve waited for primary_stable 120 s, then
-- the full LAN block of the restore for 33 s; GL's autostart came back only after it, at 189 s). stop_quick: the owner stopped this
-- session (owner_stop) and Auto is off (intent not 'on'; an unreadable intent is not off). Then the cleanup (a) returns from the
-- reserve at once with the short check of the rescue (transaction.finish_committed quick), (b) gives GL its autostart back first
-- (prep_before_rollback), (d) the restore keeps no full LAN block (rollback.rollback_guard). Python: pair_auto.stop_quick
function M.stop_quick(env,state,stop_revision)
  if not M.owner_stop(env,state,stop_revision) then return false end
  if lab_get('stop_quick',true)~=true then  -- a12-48 H9 (lab.stop_quick 0): the -46 cleanup of the owner's Stop (no quick return)
    lab_action('stop_quick','the owner Stop cleanup as -46 (no quick return, no prep before the rollback, the full restore block)',60)
    return false
  end
  local ok,row=pcall(M.intent,env)
  return ok and canon.is_object(row) and row.mode~='on'
end
-- (b) the after-Stop restore of the preparation BEFORE the return (backend.autostart_before_rollback: no child unless a preparation
-- record is left and a deciding file changed; every condition re-checked under the control lock). Never raises. Python: same name
function M.prep_before_rollback(env)
  local ok,res=pcall(function()
    local backend=env.backend
    if type(backend)=='table' and type(backend.autostart_before_rollback)=='function' then return backend.autostart_before_rollback() end
    return nil
  end)
  if ok then return res end
  return nil
end
-- (c) why a cleanup pass did not finish: PAIR-CLEANUP-WAIT <reason> on every change of the reason and at most every
-- CLEANUP_WAIT_EVERY s while it stays (the waiting passes run every tick). Never raises. Python: pair_auto.cleanup_wait
M.CLEANUP_WAIT_EVERY=30
local cleanup_wait_last={}
function M.cleanup_wait_reset() cleanup_wait_last={} end
function M.cleanup_wait(env,reason,value,quick)
  pcall(function()
    local text=string.format('%s (journal %s, owner Stop %s)',tostring(reason or 'UNKNOWN'),tostring(canon.is_object(value) and value.phase or 'none'),
      quick and 'yes' or 'no')
    local now=env.run.clock()
    if cleanup_wait_last.text==text and type(cleanup_wait_last.at)=='number' and now-cleanup_wait_last.at<M.CLEANUP_WAIT_EVERY then return end
    cleanup_wait_last={text=text,at=now}
    require('durable').log('PAIR-CLEANUP-WAIT: '..text)
  end)
end

-- a12-50 (plug -48 P1.1/P10.1; private/A1250-DESIGN-20261117.ru.md problem 1): the bounded wait of the boot cleanup for a reserve that
-- is not ready while the own carry keeps the LAN on the healthy primary for CLEANUP_RESERVE_BOUND s (the RAM carry marker's own_at).
-- Never after an owner Stop, never for another hold reason; a failed try waits CLEANUP_BOUND_EVERY s. Python: pair_auto.cleanup_bound_due
M.CLEANUP_RESERVE_BOUND=90
M.CLEANUP_BOUND_EVERY=60
M.cleanup_bound_last={}
-- a12-51 (-50 stand 18.11 02:18-02:23): PAIR-CLEANUP-BOUND-WAIT: <tag> names the condition that holds the bound back, per change of the
-- tag and at most every BOUND_WHY_EVERY s (an age under the bound stays silent). Log only, never raises. Python: pair_auto._bound_no
M.BOUND_WHY_EVERY=60
M.bound_why={}
function M.bound_no(env,tag,result)
  pcall(function()
    local now=env.run.clock()
    if M.bound_why.tag==tag and type(M.bound_why.at)=='number' and now-M.bound_why.at>=0 and now-M.bound_why.at<M.BOUND_WHY_EVERY then return end
    M.bound_why={tag=tag,at=now}
    require('durable').log('PAIR-CLEANUP-BOUND-WAIT: '..string.sub(tostring(tag),1,160))
  end)
  return result
end
-- a12-52 (-51 stand 18.11 05:05-05:16, P1.1 nt10-plugp13805): the own carry on the session target (the OpenVPN reserve) that GL's view
-- never calls connected. With the order the release writes routing to that target (role 'target'), CLEANUP_RESERVE_BOUND s of the carry
-- and the target's live probe healthy, the same bounded release closes the journal (CARRY-ON-TARGET); the normal rollback is not taken
-- (its proof of a target-role order needs the missing vendor view). -> age, carrier role ('source'|'target') or nil,nil. Never raises.
-- Python: pair_auto.cleanup_bound_check
function M.cleanup_bound_check(env,state,value,context,stop_revision,quick)
  local ok,age,on=pcall(function()
    if stop_revision~=nil or quick==true or context==nil then return nil end
    if type(state)~='table' or type(value)~='table' or state.server_change~=nil then return nil end
    if M.owner_stop(env,state,nil)~=false then return nil end
    if value.phase~='HELD-ON-RESERVE' or value.reason~='RESERVE-NOT-CONNECTED' then return nil end
    -- a12-51 (-50 stand 18.11, H2): no requirement on the session order's role (a session started on the primary keeps the primary's
    -- order, role 'source'); release_unready_reserve accepts only the journal's session or primary order. The live order may be either.
    local current=P.current_role(value)
    if current~='source' and current~='target' then return M.bound_no(env,'ROLE live='..tostring(current)) end
    local source,target=value.source,value.target
    local marker=M.carry_marker(env)
    local own=type(marker)=='table' and marker.own==true
    local carrier=nil
    if type(marker)=='table' then carrier=marker.carrier end
    local role=nil
    if own and type(source)=='string' and source~='' and carrier==source then role='source'
    elseif own and type(target)=='string' and target~='' and carrier==target then
      -- a12-52: the order the release writes routes to the carrier. a12-53 (X1 review 1.1b): reason RESERVE-NOT-CONNECTED (required
      -- above) is written by pair_hold_reason only for a restore order (state.order) of role target, so the role check here was always
      -- true; it now lives in the writer (rollback.release_unready_reserve, carrier 'target') as its own precondition
      role='target'
    end
    if role==nil then
      return M.bound_no(env,'CARRY own='..tostring(type(marker)=='table' and marker.own or nil)..' carrier='..tostring(carrier))
    end
    if M.carry_session_live(env)~=true then return M.bound_no(env,'NO-SESSION-MARK of this boot') end
    local up=env.run.clock();local own_at=num(marker.own_at)
    if type(up)~='number' or up~=up or up==math.huge or up==-math.huge then return nil end
    if type(own_at)~='number' or own_at~=own_at or own_at==math.huge or own_at<0 then return nil end
    local seconds=up-own_at
    if seconds<M.CLEANUP_RESERVE_BOUND then return nil end
    local last=M.cleanup_bound_last.at
    if type(last)=='number' and up-last>=0 and up-last<M.CLEANUP_BOUND_EVERY then return nil end
    return seconds,role
  end)
  if ok and type(age)=='number' and (on=='source' or on=='target') then return age,on end
  return nil,nil
end
-- the seconds of own carry (on the journal's source or, a12-52, on the session target) when every cheap condition holds (no probe),
-- else nil. Never raises. Python: pair_auto.cleanup_bound_age
function M.cleanup_bound_age(env,state,value,context,stop_revision,quick)
  local age=M.cleanup_bound_check(env,state,value,context,stop_revision,quick)
  return age
end
-- the age when the bound closes this held journal now (the carrier's live probe healthy: the primary a12-51, the session target a12-52;
-- the reserve not ready in GL's view; no unresolved writer), else nil.
-- Never raises. Python: pair_auto.cleanup_bound_due
M.bound_on={}
function M.cleanup_bound_due(env,state,value,context,stop_revision,quick)
  M.bound_on={}  -- a12-52: a role is only ever from the due answer right before the release
  -- a12-65 B1 safety net: no own carry because no pair tunnel was started - start the down ones once per boot
  -- a12-70 (A70-HANG B): also on the passes after the owner's Stop (quick) - its return needs the primary up
  if stop_revision==nil then M.cleanup_tunnel_start(env,state,value) end
  local age,on=M.cleanup_bound_check(env,state,value,context,stop_revision,quick)
  if age==nil then return nil end
  local ok,due=pcall(function()
    if type(env.backend.writer_unresolved)=='function' and env.backend.writer_unresolved()~=false then return M.bound_no(env,'WRITER',false) end
    local settings=env.backend.policy().settings
    -- a12-51 (-50 stand 18.11, H1): recovery_ready needs BOTH vendor groups SETTLED and fresh samples - false exactly while the reserve is
    -- not connected. The primary is proven by its live probe (health), as the own carry and boot_primary_wait trust it.
    -- a12-52: a carry on the session target is proven the same way on the target: never a release onto an unhealthy target.
    if on=='target' then
      if env.backend.health(value.target)~=true then return M.bound_no(env,'CARRY-ON-TARGET target not healthy',false) end
    elseif env.backend.health(value.source)~=true then return M.bound_no(env,'SOURCE-NOT-HEALTHY',false) end
    if env.backend.recovery_ready(value.target,settings)==true then return M.bound_no(env,'RESERVE-READY (the usual return)',false) end
    return true
  end)
  if ok and due==true then M.bound_on={role=on};return age end
  return nil
end
-- one try of the bound (paced from now); true when the journal was closed; a refusal propagates. a12-52: a carry on the session target
-- is named in the line (CARRY-ON-TARGET). Python: pair_auto.cleanup_bound_release
function M.cleanup_bound_release(env,state,value,age)
  local ok,up=pcall(env.run.clock)
  M.cleanup_bound_last={at=ok and up or nil}
  local on=M.bound_on.role;M.bound_on={}
  if on=='target' then return require('rollback').release_unready_reserve(env,value,state.order,age,'target')==true end
  return require('rollback').release_unready_reserve(env,value,state.order,age)==true
end

-- a12-65 B1 safety net (B-DIAG B1b): the boot cleanup holds a journal on the reserve (HELD-ON-RESERVE RESERVE-NOT-CONNECTED) while no
-- own carry exists (CARRY own=nil) and a pair tunnel is down: nobody else starts it (GL does not, the fast boot did not), so the wait
-- never ended. After CLEANUP_RESERVE_BOUND s of uptime the down pair tunnels are started ONCE per boot (backend.tunnel_start, no UCI,
-- the VPN-only guard follows the tunnels on every pass); the own carry and the bounded release then take their usual path. One line
-- PAIR-CLEANUP-TUNNEL-START. a12-70: also for SOURCE-NOT-VERIFIED and after an owner Stop (A70-HANG B). Never raises. Python: pair_auto.cleanup_tunnel_start
M.CLEANUP_TUNNEL_CODE='PAIR-CLEANUP-TUNNEL-START'
M.cleanup_tunnel_done=false
-- a12-66 (Nano -65 p5 X2): a start that raised (netifd failure / timeout) does not burn the once-per-boot safety net: up to
-- CLEANUP_TUNNEL_TRIES tries, CLEANUP_TUNNEL_SPACING s apart; a clean try (started or refused) is final as before
M.CLEANUP_TUNNEL_TRIES=3
M.CLEANUP_TUNNEL_SPACING=30
M.CLEANUP_TUNNEL_REASONS={['RESERVE-NOT-CONNECTED']=true,['SOURCE-NOT-VERIFIED']=true}  -- a12-70 (A70-HANG B)
M.cleanup_tunnel_tries=0
M.cleanup_tunnel_last=nil
function M.cleanup_tunnel_start(env,state,value)
  local ok,status=pcall(function()
    if M.cleanup_tunnel_done then return 'DONE' end
    local B=env.backend
    if type(B.carry_pair)~='function' or type(B.tunnel_start)~='function' or type(B.tunnel_up)~='function' then return 'NONE' end
    -- a12-70 (A70-HANG B): also the hold that waits for the primary (SOURCE-NOT-VERIFIED) and also after the owner's Stop - the Stop's
    -- return needs its primary up, and nobody else starts a pair tunnel under a held journal (MT3000 22.11 11:06-11:34, 28+ min)
    if type(value)~='table' or value.phase~='HELD-ON-RESERVE' or not M.CLEANUP_TUNNEL_REASONS[value.reason] then return 'JOURNAL' end
    local marker=M.carry_marker(env)
    if type(marker)=='table' and marker.own==true then return 'CARRY' end
    local up=env.run.clock()
    if type(up)~='number' or up~=up or up<M.CLEANUP_RESERVE_BOUND then return 'WAIT' end
    local members=B.carry_pair()
    if type(members)~='table' then return 'NONE' end
    local down={}
    for _,m in ipairs(members) do if B.tunnel_up(m)~=true then down[#down+1]=m end end
    if #down==0 then return 'UP' end
    if M.cleanup_tunnel_last~=nil and up-M.cleanup_tunnel_last<M.CLEANUP_TUNNEL_SPACING then return 'WAIT' end
    M.cleanup_tunnel_tries=M.cleanup_tunnel_tries+1;M.cleanup_tunnel_last=up
    local started,raised={},0
    for _,m in ipairs(down) do
      -- Nano round m3 X1: the whole member step (start + its id) is guarded, as the Python twin's try - the try bound always holds
      local sok,res=pcall(function() if B.tunnel_start(m)==true then return tostring(m.id) end;return false end)
      if not sok then raised=raised+1 elseif res then started[#started+1]=res end
    end
    -- once per boot (process memory: a restart without a boot may try once more); a raised start is tried again (bounded)
    if raised==0 or M.cleanup_tunnel_tries>=M.CLEANUP_TUNNEL_TRIES then M.cleanup_tunnel_done=true end
    require('durable').log(string.format('%s: the boot cleanup waits (journal HELD-ON-RESERVE %s) without an own carry; down pair tunnels started at %d s: %s%s',
      M.CLEANUP_TUNNEL_CODE,tostring(value.reason),math.floor(up),#started>0 and table.concat(started,', ') or 'none (start refused)',
      raised>0 and string.format(' (start error x%d, try %d of %d)',raised,M.cleanup_tunnel_tries,M.CLEANUP_TUNNEL_TRIES) or ''))
    if #started>0 then return 'STARTED' end
    return raised>0 and 'ERROR' or 'START-REFUSED'
  end)
  if ok then return status end
  return 'ERROR'
end

-- a12-70 (owner 22.11.2026 "zavisaniya ustranit v 70"; A70-HANG B): a cleanup hold on the reserve never lasts for ever. After
-- HOLD_FALLBACK_BOUND s of one held journal (this process, env.run.clock; a restart counts again, still bounded) every HOLD_FALLBACK_EVERY s:
-- the down pair tunnels get one more start (at most HOLD_FALLBACK_TUNNEL_TRIES per journal, no UCI), then rollback.hold_fallback closes the
-- journal on the first pair channel the kernel proves with a passing live probe (PAIR-RECOVERY-FALLBACK) and the session ends by the usual
-- cleanup. Nothing proven: nothing is written, the VPN-only guard stays, one line PAIR-RECOVERY-FALLBACK-NO-ROUTE (at once, then every
-- HOLD_FALLBACK_NO_ROUTE_EVERY s) and the try repeats. Never raises. Python: pair_auto.recovery_fallback_due / recovery_fallback
M.HOLD_FALLBACK_BOUND=240
M.HOLD_FALLBACK_EVERY=60
M.HOLD_FALLBACK_TUNNEL_TRIES=5
M.HOLD_FALLBACK_NO_ROUTE_EVERY=600
M.HOLD_FALLBACK_NO_ROUTE_CODE='PAIR-RECOVERY-FALLBACK-NO-ROUTE'
M.hold_fallback_track={tries=0}
function M.hold_fallback_reset(tx,since) M.hold_fallback_track={tx=tx,since=since,tries=0} end
function M.recovery_fallback_due(env,value)
  local ok,due=pcall(function()
    if type(value)~='table' or value.phase~='HELD-ON-RESERVE' then
      if M.hold_fallback_track.tx~=nil then M.hold_fallback_reset() end
      return false
    end
    local now=env.run.clock()
    if type(now)~='number' or now~=now or now==math.huge or now==-math.huge then return false end
    local t=M.hold_fallback_track
    if t.tx~=value.tx or type(t.since)~='number' or t.since>now then M.hold_fallback_reset(value.tx,now);t=M.hold_fallback_track end
    if now-t.since<M.HOLD_FALLBACK_BOUND then return false end
    return t.last==nil or t.last>now or now-t.last>=M.HOLD_FALLBACK_EVERY
  end)
  return ok and due==true
end
function M.recovery_fallback(env,state,value)
  local ok,res=pcall(function()
    local rb=require('rollback')
    local t=M.hold_fallback_track
    local now=env.run.clock()
    t.last=now
    local held=now-(type(t.since)=='number' and t.since or now)
    pcall(function()
      local B=env.backend
      if t.tries>=M.HOLD_FALLBACK_TUNNEL_TRIES or type(B.carry_pair)~='function' or type(B.tunnel_start)~='function' or type(B.tunnel_up)~='function' then return end
      local members=B.carry_pair()
      if type(members)~='table' then return end
      local down={}
      for _,m in ipairs(members) do if B.tunnel_up(m)~=true then down[#down+1]=m end end
      if #down==0 then return end
      t.tries=t.tries+1
      local started={}
      for _,m in ipairs(down) do
        local sok,res2=pcall(function() if B.tunnel_start(m)==true then return tostring(m.id) end;return false end)
        if sok and res2 then started[#started+1]=res2 end
      end
      require('durable').log(string.format('%s: down pair tunnels started again at %d s of the hold (try %d of %d): %s',
        rb.HOLD_FALLBACK_CODE,math.floor(held),t.tries,M.HOLD_FALLBACK_TUNNEL_TRIES,#started>0 and table.concat(started,', ') or 'none (start refused)'))
    end)
    local role,closed=rb.hold_fallback(env,value,state.order)
    if role~=nil then
      M.hold_fallback_reset()
      if closed then
        boot_step(env,string.format('%s: the session ends on the working %s %s after %d s of the held recovery',
          rb.HOLD_FALLBACK_CODE,role=='source' and 'primary' or 'reserve',tostring(value[role]),math.floor(held)))
        return 'closed'
      end
      if not M.fallback_handover(env,state,value) then
        boot_step(env,string.format('pair cleanup superseded by a hand-over (%s: the session record changed during the held recovery)',rb.HOLD_FALLBACK_CODE))
        return 'superseded'
      end
      boot_step(env,string.format('%s: the session hands the working reserve %s over after %d s of the held recovery (the next Start adopts it)',
        rb.HOLD_FALLBACK_CODE,tostring(value.target),math.floor(held)))
      return 'handed'
    end
    if t.said==nil or t.said>now or now-t.said>=M.HOLD_FALLBACK_NO_ROUTE_EVERY then
      t.said=now
      require('durable').log(string.format('%s: the held recovery (journal HELD-ON-RESERVE %s) did not finish in %d s and no pair channel is proven working (kernel + live probe); VPN-only guard kept, the try repeats every %d s',
        M.HOLD_FALLBACK_NO_ROUTE_CODE,tostring(value.reason),math.floor(held),M.HOLD_FALLBACK_EVERY))
    end
    return nil
  end)
  if ok then return res end
  return nil
end
-- a12-70: the session ends on the proven reserve as a boot handover ends it (STOPPED, handover {tx,order,policy_hash,at} with
-- fallback=true, kept clients, the VPN-only guard on the up tunnels); the journal stays held. handover_valid keeps a fallback handover
-- while that journal stays held (no resume window: the owner's later Start adopts it too). Python: pair_auto.fallback_handover
-- a12-70 NANO-A (hang 102bbace X1): written under the control lock after the record is read again (K11, as the STOPPING write of the
-- cleanup): the owner's Start may have handed this session over during the held recovery - then nothing is written. -> written
function M.fallback_handover(env,state,value)
  return env.run.lock(function()
    local now=M.read_state(env)
    if canon.is_object(now) and next(now)~=nil and (now.id~=state.id or (M.TERMINAL[now.phase] and not M.TERMINAL[state.phase])) then return false end
    pcall(function() env.backend.guard(env.backend.devices()) end)
    state.handover=canon.object({tx=value.tx,order=copy_list(state.order),policy_hash=state.policy_hash,at=canon.float(env.run.clock()),fallback=true})
    if canon.is_array(state.owned) and #state.owned>0 then
      local flags=canon.object({});for _,interface in ipairs(state.owned) do flags[interface]=state.before_flags[interface] end
      state.kept=copy_list(state.owned);state.kept_flags=flags;state.kept_at=state.handover.at
    end
    state.phase='STOPPED';M.save(env,state)
    return true
  end,env.runtime)==true
end
-- a12-70: the journal this session's fallback closed and the live order is its restored order. Pure, never raises.
-- Python: pair_auto.fallback_closed
function M.fallback_closed(value,context,live_order,live_hash)
  local ok,res=pcall(function()
    if context==nil or type(value)~='table' or value.phase~='ROLLED-BACK' or value.reason~=require('rollback').HOLD_FALLBACK_CODE then return false end
    local restored=value.restored_order
    return canon.is_array(restored) and same_list(live_order,restored) and live_hash==value.hash
  end)
  return ok and res==true
end

-- a12-65 B1: a COMMITTED journal of a CONFIRMED automatic return to the primary (written by alpha12-64 and older; -65 closes it in
-- attempt): its current role is the primary, so it is no reserve hold. Pure, never raises. Python: pair_auto.open_return
function M.open_return(value)
  if not canon.is_object(value) or value.phase~='COMMITTED' then return false end
  if not isnone(value.manual_request_id) or value.trial==true or value.activation_reapply==true or isnone(value.confirmed) then return false end
  local ok,ctx=pcall(P.metadata,value)
  if not ok or ctx==nil or ctx.destination_role~='source' then return false end
  local rok,role=pcall(P.current_role,value)
  return rok and role=='source'
end
-- a12-65 B1: the recovery closes such a journal (ROLLED-BACK, restored_order = its primary order) when the live order is exactly that
-- order (UCI survived the power cut); otherwise it is left to the cleanup as before. One line PAIR-RETURN-JOURNAL-CLOSED.
-- -> true when closed. Never raises. Python: pair_auto.settle_return_boot
M.RETURN_CLOSED_CODE='PAIR-RETURN-JOURNAL-CLOSED'
function M.settle_return_boot(env)
  local ok,done=pcall(function()
    local value=T.journal_read(env)
    if not M.open_return(value) then return false end
    if not order_is(env,value.after,value.hash) then
      pcall(function() require('durable').log(M.RETURN_CLOSED_CODE..': not closed - the live order is not the return order of '..tostring(value.tx)..'; left to the cleanup') end)
      return false
    end
    local closed=env.run.lock(function()
      local again=T.journal_read(env)
      if again.tx~=value.tx or not M.open_return(again) then return false end
      T.settle_return(again,getd(again,'reason','PRIMARY-STABLY-RECOVERED'));T.journal_write(env,again)
      return true
    end,env.runtime)
    if closed then
      pcall(function() require('durable').log(M.RETURN_CLOSED_CODE..': the confirmed return '..tostring(value.tx)..' to the primary '..tostring(value.source)
        ..' was still open (COMMITTED); closed ROLLED-BACK on the live primary order - a power cut there is a normal interruption, the fast boot starts the pair tunnels') end)
    end
    return closed==true
  end)
  return ok and done==true
end

-- a12-65 B1: the cleanup of a ROLLED-BACK journal whose restored order is the primary's (a confirmed return) while the session started
-- reserve-first: with the owner's Auto still wanted, a healthy primary and the boot rule that keeps the working primary (boot_keeps_primary,
-- a12-38) the session ends on the live primary order instead of a detour onto a reserve that is not connected yet (that restore refused
-- PAIR-RECOVERY-REQUIRED until the reserve was ready, then moved the LAN onto it, and the next session returned again). Read-only.
-- Python: pair_auto.cleanup_keeps_return
function M.cleanup_keeps_return(env,state,value,context,stop_revision,live_order,live_hash)
  local ok,result=pcall(function()
    if stop_revision~=nil or context==nil or type(value)~='table' or value.phase~='ROLLED-BACK' then return false end
    if M.owner_stop(env,state,nil)~=false then return false end
    local restored=value.restored_order
    if not canon.is_array(restored) or not same_list(restored,context.primary_order) or not same_list(live_order,restored) then return false end
    if live_hash~=value.hash or value.hash~=state.policy_hash then return false end
    if P.role(context,state.order)~='target' then return false end
    if not M.boot_keeps_primary(M.recovery_normalized(env.backend.policy().settings)) then return false end
    return env.backend.health(value.source)==true
  end)
  return ok and result==true
end

function M.cleanup_hold(env,state,value,stop_revision)
  return (M.cleanup_hold_fast(env,state,value,stop_revision))
end
-- a12-22 -> the hold of cleanup_hold, true when it is this boot's fast return, the damped hold: a damped hold of a healthy reserve
-- becomes nil (primary_stable) once per power-on inside BOOT_RETURN_WINDOW (M.boot_return_now); the cleanup spends it at the
-- verified return. The probe order is unchanged. Python: pair_auto.cleanup_hold_fast.
function M.cleanup_hold_fast(env,state,value,stop_revision)
  if stop_revision~=nil or M.owner_stopped(env,state) then return nil,false,nil end
  local settings=env.backend.policy().settings
  local damped=M.ledger_hold(env,settings,env.run.wall())
  if damped<=M.recovery_normalized(settings).primary_stable then return nil,false,damped end
  if env.backend.health(value.target)~=true then return nil,false,damped end
  if M.cleanup_keeps_primary(env,state,value,stop_revision) then return nil,false,damped end  -- a12-38: accept the working primary
  local _,fast=M.boot_return_now(env,damped,settings)
  if fast then return nil,true,damped end
  return damped,false,damped
end
-- HOR-1b (power-cut matrix 10.11.2026): the reason finish_committed gets from the cleanup. Under hold_reserve the cleanup of a
-- session nobody stopped held every return (pair_hold_reason pins it) - also from a reserve a fresh probe proves failed, while
-- a proven primary waited: nobody returned and the boot handover cannot adopt a failed reserve. That reserve is now returned as
-- the running tick returns it (owner decision 07.11.2026, F-80): the rescue reason RESCUE_REASON, to a primary proven ready
-- with rescue_stable, verified by the rollback; a primary not ready keeps the reserve under VPN-only. Under healthy_primary,
-- after an owner Stop or with a reserve that is not proven failed: 'PAIR-STOPPED' as before (no probe under healthy_primary).
-- Python: pair_auto.cleanup_reason.
function M.cleanup_reason(env,state,value,stop_revision)
  if stop_revision~=nil or M.owner_stopped(env,state) then return 'PAIR-STOPPED' end
  if not M.keeps_reserve(M.recovery_normalized(env.backend.policy().settings)) then return 'PAIR-STOPPED' end  -- a12-38: keeps_reserve
  return env.backend.health(value.target)==false and M.RESCUE_REASON or 'PAIR-STOPPED'
end

-- K9, owner decision 03.11.2026 (formal model): a session HELD by a change made outside the app (a readopt code;
-- the cleanup stops before its guard step) keeps the LAN behind the VPN-only guard until the owner presses Start
-- (pair_auto.release_for_start hands it over) or Stop. Before, a power cut dropped the guard (RAM) and the recovery
-- never put it back: the LAN went out through the GL configuration without the VPN. Only with a settled journal
-- (none or ROLLED-BACK; a held journal keeps its own guard rules). VPN-only on the tunnels that are up; with no
-- tunnel up the full block, re-armed every OUTSIDE_REARM s (it still releases itself 90 s after a lost process).
-- The owner's Stop (owner_stopped) releases the guard. Called after a failed recovery or cleanup of a session that
-- is not running; returns true when the session is such a hold. Python: pair_auto.outside_hold.
M.OUTSIDE_REARM=45
local outside_guard={}

-- Owner rule 07.11.2026 (T4-A, router/tests/T4A-NOTE.md): a session HELD by an outside change stays held until the owner
-- presses Stop and then Start; the Stop itself ends STOPPED. Before, the Stop only released the K9 guard (outside_hold)
-- and the record stayed HELD with its readopt code - since F-32 holds a foreign route_policy change instead of adopting
-- it, every Stop after such a change ended HELD. The record is retired exactly as the owner's Start retires it
-- (release_session: archived, owned=[] - a profile is never stopped after an outside change), under the control lock,
-- only while Auto is off and this session's Stop latch stands, with a settled journal. Python: pair_auto.end_hold_on_stop.
function M.end_hold_on_stop(env,state)
  return env.run.lock(function()
    local ok,current=pcall(M.read_state,env)
    if not ok or not canon.is_object(current) or current.id~=state.id or current.phase~='HELD' or not M.READOPT_CODES[current.recovery_error]
      or M.intent(env).mode=='on' or not M.owner_stopped(env,current) then return false end
    return M.release_session(env,current,current.recovery_error,nil,'owner-stop')
  end,env.runtime)
end
local orphan_seen=nil
function M.outside_guard_reset() outside_guard={};orphan_seen=nil end
function M.outside_guard_mode() return outside_guard.mode end
function M.outside_hold(env)
  local state=M.read_state(env)
  if not (canon.is_object(state) and state.phase=='HELD' and M.READOPT_CODES[state.recovery_error]) then return false end
  local phase=T.journal_read(env).phase
  if phase~=nil and phase~='ROLLED-BACK' then return false end
  local B=env.backend
  if M.owner_stopped(env,state) then
    outside_guard={}
    if B.guard_exists() then
      B.unguard()
      pcall(function() require('durable').log('PAIR-OUTSIDE-CHANGE-GUARD: released by the owner Stop') end)
    end
    if M.end_hold_on_stop(env,state) then  -- T4-A: the Stop ends STOPPED; the next Start begins a new session
      T.publish(env,{state='STOPPED',mode='continuous-pair',proof_scope=M.MODE,original_restored=false,blockers=canon.array({})})
    end
    return true
  end
  local ok,devices=pcall(B.devices)
  local list=nil
  if ok and type(devices)=='table' and #devices>0 then list=copy_list(devices);table.sort(list) end
  local now=env.run.clock()
  local exists=B.guard_exists()
  if list then
    local key=table.concat(list,' ')
    if not exists or outside_guard.mode~='vpn' or outside_guard.key~=key then
      B.guard(list);outside_guard={mode='vpn',key=key,at=now}
      pcall(function() require('durable').log('PAIR-OUTSIDE-CHANGE-GUARD: VPN-only '..key..' until Start or Stop') end)
    end
  elseif not exists or outside_guard.mode~='full' or now-outside_guard.at>=M.OUTSIDE_REARM then
    local first=outside_guard.mode~='full'
    B.guard();outside_guard={mode='full',at=now}
    if first then pcall(function() require('durable').log('PAIR-OUTSIDE-CHANGE-GUARD: no VPN tunnel up, LAN blocked until Start or Stop') end) end
  end
  return true
end

-- Review 04.11.2026 (finding 5): a session that owns no interface (its clients were already up when it started) had no
-- network/configuration check left in cleanup: a K9 hold with PAIR-EXTERNAL-NETWORK-/CONFIG-CHANGE ended STOPPED and
-- unguarded on the next pass, against the owner decision "the guard stays until Start or Stop". Until the owner's Stop
-- (or Start) the change is checked again exactly as for owned interfaces. Python: pair_auto.outside_recheck.
M.OUTSIDE_RECHECK_CODES={['PAIR-EXTERNAL-NETWORK-CHANGE']=true,['PAIR-EXTERNAL-CONFIG-CHANGE']=true}
function M.outside_recheck(env,state,stop_revision)
  return stop_revision==nil and canon.is_object(state) and state.phase=='HELD' and M.OUTSIDE_RECHECK_CODES[state.recovery_error]==true
    and not M.owner_stopped(env,state)
end

-- Review 04.11.2026 (finding 3): the refusal the cleanup of a session HELD by an outside change would raise before its
-- first action, found read-only - or nil (the full cleanup runs). Before, every pass of a stable hold wrote STOPPING and
-- then HELD again (publish_failure), about every 2 s for as long as the hold lasted: flash writes, and this supervisor's
-- after-stop key (backend.lua: it holds the state file's identity) started python3 on every pass. Python: held_unchanged.
function M.held_unchanged(env,state,value,context,stop_revision)
  if stop_revision~=nil or state.phase~='HELD' or not M.READOPT_CODES[state.recovery_error] or state.server_change~=nil then return nil end
  if value.phase~=nil and value.phase~='ROLLED-BACK' then return nil end
  if not order_is(env,state.order,state.policy_hash) then
    local lo,lh=env.backend.order()
    if context~=nil and P.state_order_matches(state,value,lo,lh) then return nil end  -- the cleanup rolls back
    return 'PAIR-EXTERNAL-POLICY-CHANGE'
  end
  if not ((canon.is_array(state.owned) and #state.owned>0) or M.outside_recheck(env,state)) then return nil end
  local n=net(env)
  local managed=M.state_interfaces(state)
  if n.identity(n.network(),managed)~=state.network_identity then return 'PAIR-EXTERNAL-NETWORK-CHANGE' end
  if n.changed(state,n.configs(managed),{firewall=true}) then return 'PAIR-EXTERNAL-CONFIG-CHANGE' end
  return nil
end

-- Review 04.11.2026 (finding 4): the owner's Start hands a session HELD by an outside change over (release_for_start:
-- STOPPED, owned=[]) and the next session's begin() takes the K9 VPN-only guard over. A Start refused after that
-- hand-over (agent.py: pair_auto.release_orphan_guard releases it then) or ended before its request left the guard with
-- no session: no internet on the LAN while it is routed via WAN, and the owner's Stop did not release it (the journal
-- path needs the restored order). This supervisor releases it after the owner's Stop (once per handed-over record).
-- Only that guard: a STOPPED handed-over record that owns nothing, no kept/handover clients, intent not 'on', journal
-- absent or ROLLED-BACK. Python: pair_auto.release_orphan_guard.
local function orphan_candidate(state)
  local resolution=canon.is_object(state) and state.operator_resolution or nil
  return canon.is_object(state) and state.phase=='STOPPED' and not (canon.is_array(state.owned) and #state.owned>0)
    and state.kept==nil and state.handover==nil
    and canon.is_object(resolution) and resolution.reason=='AUTOMATIC-EXTERNAL-CHANGE-READOPT'
end
function M.release_orphan_guard(env,state)
  if not orphan_candidate(state) then return false end
  local key=tostring(state.id)..'|'..tostring(num(state.operator_resolution.time))
  if orphan_seen==key then return false end  -- looked at once after the Stop: nothing installs this guard again
  if not M.owner_stopped(env,state) then return false end
  local B=env.backend
  local released=env.run.lock(function()
    local current=M.read_state(env)
    if not orphan_candidate(current) or M.intent(env).mode=='on' then return false end
    local phase=T.journal_read(env).phase
    if phase~=nil and phase~='ROLLED-BACK' then return false end
    if not B.guard_exists() then return false end
    B.unguard()
    return true
  end,env.runtime)
  orphan_seen=key
  if released then
    outside_guard={}
    pcall(function() require('durable').log('PAIR-OUTSIDE-CHANGE-GUARD: released, the handed-over session ended without a new one (owner Stop)') end)
  end
  return released
end

-- keep (Option A, 07.11.2026): the Stop path of the tick and the recovery after a supervisor restart (M.recover, R4
-- 08.11.2026) - the clients are released by M.release_clients (the LAN stays on a working tunnel). Without it (only the
-- cleanup of a failed Start) every owned client is stopped and its flag restored, as before. restart: the pass of M.recover
-- (variant В, M.restart_kept). Python: pair_auto.cleanup.
local function finish_stopped(env,state,stop_revision,fields)
  local function finish()
    env.backend.unguard()
    if fields then for k,v in pairs(fields) do state[k]=v end end
    state.phase='STOPPED';M.save(env,state)
  end
  if stop_revision==nil then finish()
  else
    env.run.lock(function()
      T.require_control_revision(env,stop_revision)
      local current=M.intent(env)
      if current.mode~='off' or current.revision~=stop_revision then refuse('CLIENT-STOP') end
      finish()
    end,env.runtime)
  end
end
function M.cleanup(env,state,stop_revision,keep,restart)
  local n=net(env)
  local managed=M.state_interfaces(state)
  T.bind_policy_context(env,state)
  if state.server_change~=nil then M.server_resume(env,state) end  -- a server change cut short: adopt this supervisor's own write
  local value=T.journal_read(env)
  M.stuck_sync(env,value)  -- a12-51: the stuck-hold age of a journal that left the hold goes
  local context=P.metadata(value)
  if context~=nil and (not same_list(context.session_order,state.order) or value.hash~=state.policy_hash) then
    -- T4 (trace conformance 04.11.2026): a finished journal of the policy before an outside change is no claim on this
    -- session (the Start after the change adopted the new policy): its Stop ended HELD instead of STOPPED until the next
    -- Start. Only a journal still in progress is one; the live order is checked below for both. Python: pair_auto.cleanup.
    if value.phase~=nil and value.phase~='ROLLED-BACK' then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
    context=nil
  end
  if context~=nil and stop_revision==nil and (value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE') then
    -- MT3000 P3 (10.11.2026): GL renumbered the reserve profile at the boot; the journal's reserve id is rebound first
    local rok,rebound=pcall(M.reserve_renumbered,env,state,value)
    if rok and rebound then value=T.journal_read(env);context=P.metadata(value) end
  end
  -- K11 (formal model 03.11.2026): the owner's Start hands a session HELD by an outside change over under the control
  -- lock (release_for_start / request -> release_session: archived, STOPPED). A cleanup pass that read the record
  -- before must not write its STOPPING over that hand-over (Start then refused PAIR-RECOVERY-REQUIRED and the session
  -- stayed HELD). The record is read again under the same lock: another session or a finished one (the hand-over's
  -- STOPPED) - this pass ends without a write.
  local quick=(value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE') and M.stop_quick(env,state,stop_revision)  -- a12-47
  local recheck=M.outside_recheck(env,state,stop_revision)  -- finding 5: read before the STOPPING write (phase HELD)
  local unchanged=M.held_unchanged(env,state,value,context,stop_revision)  -- finding 3
  local waiting=unchanged==nil and M.reserve_waits(env,state,value,context,stop_revision)  -- T4
  local ours=env.run.lock(function()
    local now=M.read_state(env)
    if canon.is_object(now) and next(now)~=nil and (now.id~=state.id or (M.TERMINAL[now.phase] and not M.TERMINAL[state.phase])) then return false end
    if unchanged==nil and not waiting then state.phase='STOPPING';M.save(env,state) end
    return true
  end,env.runtime)
  if not ours then boot_step(env,'pair cleanup superseded by a hand-over');return false end
  if unchanged~=nil then value_error(unchanged) end  -- the hold is unchanged: nothing written (publish_failure: same code)
  if waiting then
    env.backend.guard(env.backend.devices())  -- the guard follows the tunnels as on every pass; no file is written
    M.stuck_wait_mark(env,value)  -- a12-71: the wait is a state, not an event: a KPU seen this pass keeps the mark growing
    M.cleanup_wait(env,value.reason,value,quick)  -- a12-47 (c)
    return false
  end
  local phase=value.phase
  boot_step(env,'pair cleanup '..tostring(phase))
  local keeps_return=false  -- a12-65 B1 (M.cleanup_keeps_return)
  if phase=='ARMED' or phase=='APPLYING' or phase=='WAIT-CLIENT' or phase=='RESTORING' then
    if value.activation_reapply==true and same_list(value.before,value.after) and env.deps and env.deps.activation_finalize then
      env.deps.activation_finalize(env,state,value,true)
    else value_error('PAIR-RECOVERY-REQUIRED') end
  end
  if phase=='COMMITTED' or phase=='HELD-ON-RESERVE' then
    M.ensure_devices(env,state)  -- finish_committed/rollback end with guard(devices()): the pair's own tunnels first
    if M.boot_handover(env,state,value,context,stop_revision) then return true end
    -- a12-47 (b): GL's autostart comes back inside finish_committed(quick), right before the rollback (Nano review of -47: X4, not
    -- before ensure_devices; X1 medium, not on a pass that stays HELD)
    local finished
    local hold,fast,damped=M.cleanup_hold_fast(env,state,value,stop_revision)
    local owner_stop=M.owner_stop(env,state,stop_revision)  -- fix 09.11.2026: hold_reserve never keeps a stopped session
    -- a12-38: the working primary carry is accepted under hold_reserve too (the owner_stop flag only lifts the hold_reserve pin)
    local accept=not owner_stop and M.cleanup_keeps_primary(env,state,value,stop_revision)  -- not `keep`: the Option A parameter
    owner_stop=owner_stop or accept
    local reason=M.cleanup_reason(env,state,value,stop_revision)  -- HOR-1b: the F-80 rescue of a failed reserve
    if fast then
      -- a12-22: this boot's fast return as in the tick: 'returning' before (quiet: most passes only hold), 'spent' after the verified
      -- return, 'aborted' (usable again) on a vendor abort or a hold; an unknown error after the dispatch spends it
      local detail=string.format('cleanup hold primary_stable instead of %g s',damped)
      M.boot_return_mark(env,'returning',detail,true)
      local fok,fin
      if context~=nil then fok,fin=pcall(T.finish_committed,env,value,reason,state.order,hold,owner_stop,quick) else fok,fin=pcall(T.finish_committed,env,value,reason,nil,hold,owner_stop,quick) end
      if not fok then
        if is_refused(fin) and M.ABORT_REFUND_CODES[fin.code] then M.boot_return_mark(env,'aborted',fin.code) end
        if is_refused(fin) and fin.code=='KERNEL-POLICY-UNVERIFIED' then M.cleanup_kernel_refused(env);M.stuck_mark(env,value,fin.code) end  -- a12-49, a12-51
        error(fin,0)
      end
      finished=fin
      if finished then M.boot_return_mark(env,'spent',detail) else M.boot_return_mark(env,'aborted','HELD',true) end
    else
      local fok,fin
      if context~=nil then fok,fin=pcall(T.finish_committed,env,value,reason,state.order,hold,owner_stop,quick) else fok,fin=pcall(T.finish_committed,env,value,reason,nil,hold,owner_stop,quick) end
      if not fok then
        -- a12-49 (stand -45 17.11.2026): the held journal's rollback refused KERNEL-POLICY-UNVERIFIED on a kernel without GL's route
        -- policy: the paced, bounded no-switch stock rebuild (Python: pair_auto.cleanup); the refusal is raised as before
        if is_refused(fin) and fin.code=='KERNEL-POLICY-UNVERIFIED' then M.cleanup_kernel_refused(env);M.stuck_mark(env,value,fin.code) end  -- a12-51
        error(fin,0)
      end
      finished=fin
    end
    if finished then M.stuck_clear(env) end  -- a12-51
    if accept and finished then
      boot_step(env,M.BOOT_PRIMARY_KEPT..': the journal follows the own carry onto the working primary '..tostring(value.source)..' (verified restore, no reserve detour)')
    end
    if not finished then
      -- a12-50: bounded wait for a reserve that is not ready while the own carry keeps the LAN on the healthy primary
      local age=M.cleanup_bound_due(env,state,value,context,stop_revision,quick)
      if age~=nil then finished=M.cleanup_bound_release(env,state,value,age) end
    end
    if not finished and M.recovery_fallback_due(env,value) then
      -- a12-70 (A70-HANG B): the hold never lasts for ever - closed on a channel the kernel and a live probe prove
      local done=M.recovery_fallback(env,state,value)
      if done=='handed' then return true end
      if done=='superseded' then return false end  -- a12-70 NANO-A: the owner's Start took the record over
      if done=='closed' then finished=true;keeps_return=true end
    end
    if not finished then state.phase='HELD';M.save(env,state);M.cleanup_wait(env,value.reason,value,quick);return false end
  else
    local lo,lh=env.backend.order()
    if context~=nil and not order_is(env,state.order,state.policy_hash) and M.fallback_closed(value,context,lo,lh) then
      -- a12-70 (A70-HANG B): a later pass of a journal the fallback closed ends the session on that order as well
      keeps_return=true
      boot_step(env,require('rollback').HOLD_FALLBACK_CODE..': the session ends on the order of the fallback ('..tostring(value.recovery_fallback)..')')
    elseif context~=nil and not order_is(env,state.order,state.policy_hash) and M.cleanup_keeps_return(env,state,value,context,stop_revision,lo,lh) then
      -- a12-65 B1: no reserve detour after a confirmed return (the final session-order check below is replaced by the journal's order)
      keeps_return=true
      boot_step(env,M.BOOT_PRIMARY_KEPT..': the session ends on the working primary '..tostring(value.source)..' of the confirmed return (no reserve detour)')
    elseif context~=nil and P.state_order_matches(state,value,lo,lh) and not order_is(env,state.order,state.policy_hash) then
      M.ensure_devices(env,state)
      if env.backend.recovery_ready(value[P.role(context,state.order)],env.backend.policy().settings)~=true then value_error('PAIR-RECOVERY-REQUIRED') end
      local rok,rerr=pcall(require('rollback').rollback,env,value,'PAIR-STOPPED',state.order)
      if not rok then
        -- a12-50: the closed journal's restore of the session order (9561 class on -49) takes the same bounded path as a held one
        if is_refused(rerr) and rerr.code=='KERNEL-POLICY-UNVERIFIED' then M.cleanup_kernel_refused(env) end
        error(rerr,0)
      end
    end
  end
  if keeps_return then
    if not order_is(env,value.restored_order,value.hash) then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
  elseif not order_is(env,state.order,state.policy_hash) then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
  if M.boot_keep(env,state,stop_revision,value.tx,restart) then
    if n.identity(n.network(),managed)~=state.network_identity then value_error('PAIR-EXTERNAL-NETWORK-CHANGE') end
    if n.changed(state,n.configs(managed),{firewall=true}) then value_error('PAIR-EXTERNAL-CONFIG-CHANGE') end
    local flags=canon.object({});for _,interface in ipairs(state.owned) do flags[interface]=state.before_flags[interface] end
    -- the guard stays: the next session's begin() guards again, release_kept() removes it
    state.kept=copy_list(state.owned);state.kept_flags=flags;state.kept_at=canon.float(env.run.clock())
    if type(value.tx)=='string' and require('forward_resume').restarted(env,value.tx) then state.kept_tx=value.tx end
    local ok,mono=pcall(env.run.clock)
    if restart==true and ok and type(mono)=='number' and mono>=M.BOOT_KEEP_UPTIME then  -- variant В: kept for the restart Start
      ctl.write_json(env.run,env.runtime..'/'..M.RESTART_KEEP_FILE,canon.object({session=state.id,at=state.kept_at}))
    end
    state.phase='STOPPED';M.save(env,state)
    boot_step(env,'pair cleanup kept '..table.concat(state.kept,' '))
    return true
  end
  if recheck and #state.owned==0 then
    if n.identity(n.network(),managed)~=state.network_identity then value_error('PAIR-EXTERNAL-NETWORK-CHANGE') end
    if n.changed(state,n.configs(managed),{firewall=true}) then value_error('PAIR-EXTERNAL-CONFIG-CHANGE') end
  end
  if keep then
    -- Option A (07.11.2026): the Stop path of the tick keeps the LAN on a working tunnel (M.release_clients)
    local kept=M.release_clients(env,state,M.carrying_interface(env,state))
    finish_stopped(env,state,stop_revision,{owned=canon.array({}),clients_kept=kept})
    boot_step(env,'pair cleanup done, kept '..(#kept>0 and table.concat(kept,' ') or 'none'))
    return true
  end
  for i=#state.owned,1,-1 do
    local interface=state.owned[i]
    if n.identity(n.network(),managed)~=state.network_identity then value_error('PAIR-EXTERNAL-NETWORK-CHANGE') end
    if n.changed(state,n.configs(managed),{firewall=true}) then value_error('PAIR-EXTERNAL-CONFIG-CHANGE') end
    boot_step(env,'pair cleanup ifdown '..interface)
    n.ifdown(interface)
    n.quiet(45)
    boot_step(env,'pair cleanup quiet '..interface)
    n.set_disabled(state,interface,state.before_flags[interface])
    if n.interface_exists(interface) then value_error('PAIR-PROFILE-STOP-UNVERIFIED') end
  end
  finish_stopped(env,state,stop_revision)
  boot_step(env,'pair cleanup done')
  return true
end

-- R4 (owner decision 07.11.2026 "Stop = automation only", Option A; 08.11.2026): the recovery after a supervisor restart
-- ends the old session like the owner's Stop (keep: M.release_clients - the carrying tunnel and the tunnels the owner had
-- enabled stay up, only a non-carrying tunnel the owner had disabled goes down, never the last working one). Before, it
-- stopped every owned client: with the Kill Switch on and no direct WAN exit the LAN had no internet until the next Start.
-- restart: variant В (M.restart_kept) keeps the healthy clients for the monitor's restart Start. Python: pair_auto.recover.
function M.recover(env)
  local ok,err=pcall(function()
    M.fence_recovery(env)
    local state=M.read_state(env)
    pcall(function() M.stuck_sync(env,T.journal_read(env)) end)  -- a12-51: no stuck-hold record outlives its journal's hold
    if next(state)~=nil and not M.TERMINAL[state.phase] then
      if not M.cleanup(env,state,nil,true,true) then M.publish_failure(env,'PAIR-RECOVERY-REQUIRED');return false end
    end
    return true
  end)
  if not ok then M.publish_failure(env,err) end
  if not ok or err==false then pcall(M.outside_hold,env) end  -- K9: a session held by an outside change keeps its guard
  if not ok then return false end
  return err
end

function M.revive(env,state,revision,value,rows)
  local n=net(env)
  local phase=value.phase
  if not (phase==nil or phase=='ROLLED-BACK' or phase=='COMMITTED' or phase=='HELD-ON-RESERVE') then return false end
  if env.backend.speed_active and env.backend.speed_active() then return false end
  if env.backend.vendor_busy and env.backend.vendor_busy() then return false end
  local now=env.run.wall()
  local path=env.runtime..'/pair-revive.json'
  local ledger=ctl.read_json_safe(env.run,path,canon.object({}))
  if not canon.is_object(ledger) then ledger=canon.object({}) end
  local by_name={};for _,row in ipairs(rows) do by_name[row['.name']]=row end
  local names={};for name in pairs(M.state_interfaces(state)) do names[#names+1]=name end;table.sort(names)
  for _,interface in ipairs(names) do
    local events={}
    local raw=ledger[interface]
    if canon.is_array(raw) then for _,x in ipairs(raw) do local v=num(x);if v and finite(v) and 0<=now-v and now-v<900 then events[#events+1]=v end end end
    local row=by_name[interface] or {}
    if row.disabled=='0' and not (#events>0 and now-events[#events]<M.REVIVE_PAUSE) and #events<M.REVIVE_LIMIT and n.client_down(interface) then
      local list={};for i,x in ipairs(events) do list[i]=canon.float(x) end;list[#list+1]=canon.float(now)
      ledger[interface]=canon.array(list);ctl.write_json(env.run,path,ledger)
      if not index_of(state.owned,interface) then state.owned[#state.owned+1]=interface;M.save(env,state) end
      local ok=pcall(n.ifup,interface,revision)
      if not ok then return true end
      n.quiet(45,revision)
      env.backend.guard(env.backend.devices(),revision)
      return true
    end
  end
  return false
end

-- Power cut with a held/committed journal (MT3000 sysrq-b, 31.10.2026): after the boot the intent (RAM) is gone,
-- and the prepared router does not start the VPN clients by itself (the vendor autostart is off; the pair starts
-- them). The pair cleanup of a COMMITTED/HELD-ON-RESERVE journal ends with guard(devices()), which refuses an empty
-- device list (UNSAFE-GUARD-DEVICE): the journal stayed held forever and Start refused TRANSACTION-IN-PROGRESS.
-- ensure_devices() starts the pair's two configured clients (the interfaces of the pair state - `interfaces`,
-- not only `owned`: clients that were already up when the session began are not owned, alpha14 cut 31.10.2026)
-- when no tunnel device is up. The checks are begin()'s profile checks: each row exists with its protocol,
-- auto='0' and disabled='0' (a client the operator disabled is never touched), netifd reports it stopped, and the
-- profile definitions (wireguard / ovpnclient configs) are the session's. The whole-network identity and the other
-- protected configs (wireless, dhcp, DNS: the vendor rewrites some at boot, e.g. the repeater) are only logged:
-- they do not change which profile ifup starts. ifup is Stop-fenced by the current control revision, bounded by the
-- shared pair-revive.json budget, then a bounded wait for a device. No guard exists while it waits: the LAN is never
-- blocked by the wait. A client the session did not own stays up after the cleanup (as before the session); an
-- owned one is returned by the cleanup as before. Every skip is logged (PAIR-RECOVERY-REVIVE-SKIPPED, at most once
-- per reason per 5 min). Returns the device list, or nil (the caller goes on and fails with its own code, as
-- before). Never raises.
M.PROFILE_CONFIGS={wireguard=true,ovpnclient=true}
M.SKIP_LOG_EVERY=300
local skip_logged={}
-- busy_seen_step(track, busy, now, observe) -> track, row|nil. observe(scan) -> vendor_busy_seen's row. Monotonic time, counted
-- per mark: a new file or pid starts again. Without a file 'workers' stays once seen: each flip of the reason is a journal write.
function M.busy_seen_step(track,busy,now,observe)
  if not busy then return nil,nil end
  if track and now-track.seen>M.BUSY_SCAN_SECONDS then track=nil end
  track=track or {since=now}
  track.seen=now
  local scan=now-track.since>=M.BUSY_SEEN_SECONDS and (track.scanned==nil or now-track.scanned>=M.BUSY_SCAN_SECONDS)
  if scan then track.scanned=now end
  local ok,row=pcall(observe,scan)
  if not ok or type(row)~='table' or type(row.mark)~='string' or not M.BUSY_CODES[row.kind] then row={kind='unidentified',mark='no-file'} end
  if row.mark~=track.mark then
    track.mark=row.mark;track.mark_since=now;track.kind=row.kind;track.pid=row.pid;track.workers=nil;track.logged=nil
  elseif track.kind=='unidentified' or row.kind~='unidentified' then track.kind=row.kind end
  if scan then track.workers=row.workers;track.holders=row.holders end  -- a12-72d (A4): and what they are, by name
  if now-track.mark_since<M.BUSY_SEEN_SECONDS then return track,nil end
  return track,{kind=track.kind,pid=track.pid,workers=track.workers,seconds=math.floor(now-track.mark_since),holders=track.holders}
end
-- busy_fields(env, blockers, value): adds the code to a BLOCKED publication once a busy lasted. Never raises: only a status
-- text depends on it.
function M.busy_fields(env,blockers,value)
  pcall(function()
    local busy=false
    for _,code in ipairs(blockers) do if code=='VENDOR-WORKER-BUSY' then busy=true end end
    local track,row=M.busy_seen_step(env.busy_track,busy,env.run.clock(),function(scan) return env.backend.vendor_busy_seen(scan) end)
    env.busy_track=track
    if not row or not value then return end
    local code=M.BUSY_CODES[row.kind]
    value.reason=code;value.busy_seconds=row.seconds
    value.vendor_lock_pid=row.pid==nil and NULL or row.pid
    value.vendor_workers=row.workers==nil and NULL or row.workers
    if track.logged~=code then
      track.logged=code
      pcall(function() require('durable').log(code..': VENDOR-WORKER-BUSY for '..row.seconds..' s, lock pid '..tostring(row.pid)..
        ', vendor workers seen '..tostring(row.workers)..((type(row.holders)=='table' and #row.holders>0) and (' ('..table.concat(row.holders,', ')..')') or '')..
        '; observed only, Auto stays blocked, no lock touched') end)
    end
  end)
  return value
end

-- Verification gap (MT3000 cut 07.11.2026, alpha8: the owner's lamp showed BLOCKED without a reason for 2-3 s about 12 s
-- and 27 s after an own transition, then came back by itself). A pass whose diagnostic() answers only a short vendor or
-- observation wait (a GL worker holding its tunnel-switch/rtp lock - the lock study of 05.11.2026 measured such
-- only-this-blocker episodes at 2.3 s at most -, or the monitor's next write not there yet) ends before its attestation.
-- Right after a CONFIRMED pass of the same session that pass now keeps the last confirmed publication (state, reason,
-- roles) with verifying=true and the wait codes in verify_blockers; readiness_verified and kernel_policy_verified are
-- false (this pass verified nothing), and the channel path carries the earlier kernel proof with its ORIGINAL time
-- (never renewed). The gap lasts only while that proof is inside its 15 s validity (channel_path valid_for): after it,
-- for any other blocker, or after a BLOCKED/transition, BLOCKED is published exactly as before. No decision is taken
-- in a gap pass (it still ends there). Python twin: pair_auto.verify_gap.
M.VERIFY_GAP_SECONDS=15
-- a12-71 (B4, stand -70 22-23.11.2026 lane repair: the pair lamp flashed BLOCKED 4-30 s while an own lane apply restarted a lane tunnel and GL's
-- worker stayed busy longer than the 15 s of the proof): while the lane apply journal is pending, or ended less than LANE_GAP_AFTER s ago, the
-- gap lasts LANE_GAP_SECONDS. The pair's own kernel is not touched by a lane apply (the kernel proof of the pair stays true); the next pass
-- that is not busy attests again. Python: pair_auto.LANE_GAP_SECONDS / lane_gap_limit
M.LANE_GAP_SECONDS=60;M.LANE_GAP_AFTER=30
-- a12-71 (stand -71d P4, 23.11.2026: the pair lamp flashed BLOCKED 13-57 s with no apply pending: GL's own worker held its lock while a lane
-- was failing, and again right after the 60 s bound was raised): a lane that is being repaired - a dispatch of the monitor's status
-- (status.lanes.dispatches) that waits or acts on a failed lane - is a lane episode too; not 'wan' (the internet, not a lane), not 'healthy'.
-- Python: pair_auto.LANE_EPISODE_REASONS / lane_episode
M.LANE_EPISODE_REASONS={confirming=true,measuring=true,repair=true,['apply-pending']=true,backoff=true,dwell=true,['pair-busy']=true,
  ['vendor-busy']=true,budget=true,['no-server']=true,['no-spare']=true,account=true}
M.LANE_STATUS_FRESH=90  -- like the monitor status of channel_path (a pass paused by the speed gate writes nothing for a while)
local LANE_ACTIONS={server=true,protocol=true,['return']=true}
function M.lane_episode(status,now)
  local n=num(now)
  if not canon.is_object(status) or not finite(n) then return false end
  local t=num(status.time)
  if not finite(t) or n-t<-5 or n-t>M.LANE_STATUS_FRESH then return false end
  local lanes=status.lanes
  local rows=canon.is_object(lanes) and lanes.dispatches or nil
  if not canon.is_array(rows) then return false end
  for _,d in ipairs(rows) do
    if canon.is_object(d) and ((type(d.reason)=='string' and M.LANE_EPISODE_REASONS[d.reason]) or (d.execute==true and LANE_ACTIONS[d.action])) then return true end
  end
  return false
end
function M.lane_gap_limit(rec,now,status)
  local la=require('lane_apply')
  local n=type(now)=='number' and now or nil
  if n~=nil and M.lane_episode(status,n) then return M.LANE_GAP_SECONDS end
  if type(rec)~='table' or rec==NULL then return M.VERIFY_GAP_SECONDS end
  if la.pending(rec) then return M.LANE_GAP_SECONDS end
  local t=la.tnum(rec.time)
  if t~=nil and n~=nil and n-t>=0 and n-t<=M.LANE_GAP_AFTER then return M.LANE_GAP_SECONDS end
  return M.VERIFY_GAP_SECONDS
end
M.VERIFY_GAP_BLOCKERS={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['OBSERVATION-STALE']=true,
  ['PROFILE-IDENTITY-CHANGED']=true,['VENDOR-IDENTITY-UNKNOWN']=true,['RESERVE-NOT-CONNECTED']=true}
-- a12-71 pairret (Python: pair_auto.GAP_WAIT_BLOCKERS): the blockers that only WAIT for GL never hold a decision longer than gap_starve s
M.GAP_WAIT_BLOCKERS={['VENDOR-WORKER-BUSY']=true,['VENDOR-SETTLING']=true,['OBSERVATION-STALE']=true,['PROFILE-IDENTITY-CHANGED']=true,
  ['VENDOR-IDENTITY-UNKNOWN']=true,['RESERVE-NOT-CONNECTED']=true,['VENDOR-WORKER-QUIET-UNVERIFIED']=true}
-- IR-02 (integration review 07.11.2026): DEGRADED-ON-RESERVE is a confirmed publication too since the owner decisions of
-- 07.11 (a held pass on the pinned reserve, RESERVE-FAILED / RESERVE-HEALTH-UNKNOWN, carries the kernel proof); without it
-- a short wait right after that pass still fell through to BLOCKED without a reason. Python: pair_auto.VERIFY_GAP_STATES.
M.VERIFY_GAP_STATES={OBSERVING=true,COMMITTED=true,['DEGRADED-ON-RESERVE']=true}
M.VERIFY_GAP_KEEP={'state','reason','source','target','certified','external_lan_verified','vendor_identity','source_failures','reserve_healthy'}
-- verify_gap(previous, blockers, now, roles) -> the publication that keeps the confirmed state, or nil (publish BLOCKED).
-- previous: native-status.json as published; roles: the session's policy_roles (source_id/target_id).
function M.verify_gap(previous,blockers,now,roles,limit)
  if type(blockers)~='table' or blockers==NULL or #blockers==0 then return nil end
  for _,code in ipairs(blockers) do if not M.VERIFY_GAP_BLOCKERS[code] then return nil end end
  if not canon.is_object(previous) or not canon.is_object(roles) then return nil end
  if previous.mode~='continuous-pair' or not M.VERIFY_GAP_STATES[previous.state] then return nil end
  if type(previous.blockers)=='table' and previous.blockers~=NULL and #previous.blockers>0 then return nil end
  if type(previous.source)~='string' or previous.source==previous.target
     or previous.source~=roles.source_id or previous.target~=roles.target_id then return nil end
  local path=previous.channel_path
  local proof=previous.verifying==true and previous.gap_proof or nil
  local active,role,checked
  if canon.is_object(proof) then
    -- a12-71 (stand -71d P4; Python: pair_auto.verify_gap): the NEXT pass of a gap. The channel path of the kept publication is confirmed only
    -- while its proof is <= 15 s old (channel_path.from_kernel), so after the first 15 s it no longer says which channel carried: the proof
    -- the gap itself published (gap_proof, the ORIGINAL time, never renewed) carries the gap on up to its limit (the lane gap)
    if not canon.is_object(path) or path.transitioning==true or path.source_profile_id~=previous.source or path.target_profile_id~=previous.target then return nil end
    active=proof.profile_id
    role=(active==previous.source and proof.role=='source' and 'source') or (active==previous.target and proof.role=='target' and 'target') or nil
    checked=num(proof.time)
  else
    if not canon.is_object(path) or path.confirmed~=true or path.kernel_policy_verified~=true or path.transitioning==true
       or path.source_profile_id~=previous.source or path.target_profile_id~=previous.target then return nil end
    active=path.active_profile_id
    role=(active==previous.source and 'source') or (active==previous.target and 'target') or nil
    checked=num(path.checked_at)
  end
  local t=num(now)
  if not role or not finite(checked) or not finite(t) then return nil end
  local age=t-checked
  if age<0 or age>(num(limit) or M.VERIFY_GAP_SECONDS) then return nil end
  local value={mode='continuous-pair',proof_scope=M.MODE}
  for _,key in ipairs(M.VERIFY_GAP_KEEP) do if previous[key]~=nil then value[key]=previous[key] end end
  local since=num(previous.verifying_since)
  if previous.verifying~=true or not finite(since) or since>t or since<checked then since=t end
  local codes={};for i,code in ipairs(blockers) do codes[i]=code end
  value.blockers=canon.array({});value.verifying=true;value.verifying_since=canon.float(since);value.verify_blockers=canon.array(codes)
  value.readiness_verified=false;value.kernel_policy_verified=false
  value.kernel_proof=canon.object({verified=true,time=canon.float(checked),role=role,profile_id=active})
  value.gap_proof=canon.object({time=canon.float(checked),role=role,profile_id=active})
  return value,age
end
-- verify_gap_publish(env, state, blockers): publishes the kept state of a verification gap; false = publish BLOCKED.
-- Never raises (only the status text depends on it); the first pass of a gap leaves one log line naming the wait.
function M.verify_gap_publish(env,state,blockers)
  local ok,value,age,previous=pcall(function()
    local previous=ctl.read_json_safe(env.run,T.paths(env).state,canon.object({}))
    local limit=M.VERIFY_GAP_SECONDS
    pcall(function()
      local la=require('lane_apply')
      local rec,st=nil,nil
      pcall(function() rec=canon.decode(env.run.fs.read((env.persist or '')..'/'..la.JOURNAL) or 'null') end)
      pcall(function() st=canon.decode(env.run.fs.read(env.runtime..'/status.json') or 'null') end)  -- only the lane-episode reading is lost
      limit=M.lane_gap_limit(rec,env.run.wall(),st)
    end)
    local value,age=M.verify_gap(previous,blockers,env.run.wall(),canon.is_object(state) and state.policy_roles or nil,limit)
    return value,age,previous
  end)
  if not ok or value==nil then return false end
  M.busy_fields(env,blockers,nil)  -- the busy episode is still measured
  if not pcall(T.publish,env,value) then return false end
  if previous.verifying~=true then
    pcall(function() require('durable').log('PAIR-VERIFY-GAP: '..table.concat(blockers,',')..'; '..tostring(value.state)
      ..' kept on the kernel proof of '..string.format('%.1f',age)..' s ago (bounded '..M.VERIFY_GAP_SECONDS..' s, '..M.LANE_GAP_SECONDS..' s while a lane is repaired)') end)
  end
  return true
end

local function revive_log(env,line,key)
  if key then
    local now=env.run.clock()
    if skip_logged[key] and now-skip_logged[key]<M.SKIP_LOG_EVERY then return end
    skip_logged[key]=now
  end
  pcall(function() require('durable').log(line) end)
end
M.revive_log_reset=function() skip_logged={} end
function M.ensure_devices(env,state)
  local ok,devices=pcall(env.backend.devices)
  if ok and type(devices)=='table' and #devices>0 then return devices end
  if env.stop() or not canon.is_object(state) or next(state)==nil then return nil end
  local started={}
  local function skip(reason) revive_log(env,'PAIR-RECOVERY-REVIVE-SKIPPED: '..reason,reason) end
  local rok,rerr=pcall(function()
    local n=env.net
    if type(n)~='table' or not n.network or not n.client_down or not n.ifup then skip('NETWORK-SIDE-UNAVAILABLE');return end
    local managed=M.state_interfaces(state)
    local rows=n.network()
    if n.identity(rows,managed)~=state.network_identity then
      revive_log(env,'PAIR-RECOVERY-REVIVE: network identity differs from the session (profiles checked one by one)','identity')
    end
    local skipped={firewall=true}
    if canon.is_object(state.protected) then for name in pairs(state.protected) do if not M.PROFILE_CONFIGS[name] then skipped[name]=true end end end
    if n.changed(state,n.configs(managed),skipped) then skip('PAIR-EXTERNAL-CONFIG-CHANGE');return end
    local revision=ctl.current_revision(env)
    local now=env.run.wall()
    local path=env.runtime..'/pair-revive.json'
    local ledger=ctl.read_json_safe(env.run,path,canon.object({}))
    if not canon.is_object(ledger) then ledger=canon.object({}) end
    local by_name={};for _,row in ipairs(rows) do by_name[row['.name']]=row end
    local names={};for name in pairs(managed) do names[#names+1]=name end;table.sort(names)
    for _,interface in ipairs(names) do
      local events={}
      local raw=ledger[interface]
      if canon.is_array(raw) then for _,x in ipairs(raw) do local v=num(x);if v and finite(v) and 0<=now-v and now-v<900 then events[#events+1]=v end end end
      local row=by_name[interface]
      if not row or row.proto~=managed[interface] or row.auto~='0' or row.disabled~='0' then skip('PAIR-PROFILES-UNVERIFIED '..interface)
      elseif (#events>0 and now-events[#events]<M.REVIVE_PAUSE) or #events>=M.REVIVE_LIMIT then skip('REVIVE-BUDGET '..interface)
      elseif not n.client_down(interface) then skip('NOT-STOPPED '..interface)
      else
        local list={};for i,x in ipairs(events) do list[i]=canon.float(x) end;list[#list+1]=canon.float(now)
        ledger[interface]=canon.array(list);ctl.write_json(env.run,path,ledger)
        local iok,ierr=pcall(n.ifup,interface,revision)
        started[#started+1]=interface
        revive_log(env,'PAIR-RECOVERY-REVIVE: ifup '..interface..(iok and '' or (' failed '..tostring(is_refused(ierr) and ierr.code or ierr))))
      end
    end
  end)
  if not rok then revive_log(env,'PAIR-RECOVERY-REVIVE: '..tostring(is_refused(rerr) and rerr.code or rerr)) end
  if #started==0 then return nil end
  local deadline=env.run.clock()+M.DEVICE_WAIT
  while true do
    local dok,list=pcall(env.backend.devices)
    if dok and type(list)=='table' and #list>0 then return list end
    if env.stop() or env.run.clock()>=deadline then return nil end
    env.sleep(2)
  end
end

-- boot_devices(): ensure_devices() for the pair session a boot recovery finds (none or a terminal one: nil).
function M.boot_devices(env)
  local ok,state=pcall(M.read_state,env)
  -- K3 (formal model 03.11.2026): a session handed over on the reserve (STOPPED with handover) still owns its
  -- clients until the Start adopts them: after a power cut they are started for the VPN-only guard of the held reserve
  if not ok or not canon.is_object(state) or next(state)==nil or (M.TERMINAL[state.phase] and not M.has_handover(state)) then return nil end
  return M.ensure_devices(env,state)
end

------------------------------------------------------------------------------------------------------
-- tick
------------------------------------------------------------------------------------------------------
-- The diagnostic accepted a source that keeps being rebuilt only to leave it (diagnosis.resolve_pair).
function M.source_unstable(selection)
  local coordination=canon.is_object(selection) and selection.coordination or nil
  return canon.is_object(coordination) and coordination.code==require('diagnosis').SOURCE_UNSTABLE
end

-- Idle view (owner decision 08.11.2026, TODO-PERF 4.2/4.3): the two diagnostics of an idle pass may answer the route/rule
-- tables and the /proc walk from the idle view (backend.diagnostic_idle; at most 50 s old, refreshed on every netifd
-- event and own write). Whatever writes next runs a fresh diagnostic first: T.attempt (assert_selection, apply_steps),
-- the pre-write diagnostic b2 below, and the fresh repeat of reapply_missing_policy. view_reused() says whether the
-- idle diagnostic used the view; then a blocker found by the fresh one was hidden from this pass and is published as
-- this pass's blocker (M.publish_pass_blockers), exactly what a fresh idle diagnostic would have published.
-- Python: pair_auto.idle_diagnostic / view_reused.
-- MT3000 plug test P3 with 2.1.0-alpha12-3 (10.11.2026): GL renumbered the reserve profile at the boot (same interface, protocol,
-- vendor tunnel and route_policy rule, a new profile id); the journal still named the vanished id, the boot handover was refused
-- on every pass. The cleanup rebinds the journal's reserve id first, by the identity rules of reserve_rebound and the RN
-- re-adoption, under the control lock; the held session's policy_roles.target_id follows. Any doubt: nothing changes.
-- -> true when rebound. Python: pair_auto.reserve_renumbered.
function M.reserve_renumbered(env,state,value)
  local identity=require('identity')
  local ctx=P.metadata(value)
  local proofs=value.vendor_profiles
  local old=canon.is_object(proofs) and proofs.target or nil
  if ctx==nil or not canon.is_object(old) or old.id~=value.target or ctx.target_id~=value.target then return false end
  local _,selection=M.idle_diagnostic(env)
  if not canon.is_object(selection) or not canon.is_object(selection.target) or not canon.is_object(selection.source) then return false end
  local live=identity.profile_identity(selection.target)
  if live==nil or type(live.id)~='string' or live.id==value.target then return false end
  for _,key in ipairs({'protocol','interface','vendor_tunnel_id'}) do
    if live[key]~=old[key] or isnone(live[key]) or live[key]=='' then return false end
  end
  if selection.target_rule~=ctx.target_rule or selection.source.id~=value.source then return false end
  local old_id=value.target
  local done=env.run.lock(function()
    local current=T.journal_read(env)
    if current.tx~=value.tx or current.phase~=value.phase or current.target~=old_id then return false end
    current.target=live.id
    current.pair_transition=canon.decode(canon.encode(current.pair_transition));current.pair_transition.target_id=live.id
    current.vendor_profiles=canon.decode(canon.encode(current.vendor_profiles));current.vendor_profiles.target=live
    T.journal_write(env,current)
    if canon.is_object(state.policy_roles) and state.policy_roles.target_id==old_id then
      state.policy_roles=canon.decode(canon.encode(state.policy_roles));state.policy_roles.target_id=live.id;M.save(env,state)
    end
    return true
  end,env.runtime)
  if done then pcall(function() require('durable').log('BOOT-RECOVERY-STEP: pair reserve renumbered, journal reserve '..old_id..' -> '..live.id..' (same interface, protocol, tunnel and rule)') end) end
  return done==true
end
function M.idle_diagnostic(env)
  local idle=env.backend.diagnostic_idle
  if idle then return idle() end
  return env.backend.diagnostic()
end
function M.view_reused(env)
  local f=env.backend.view_reused
  return f~=nil and f()==true
end

-- publish_pass_blockers(): a pass whose diagnostic has blockers publishes ARMED (preparing: only waiting codes within 180 s
-- of the start) or BLOCKED and ends without a write. Python: pair_auto.publish_pass_blockers.
function M.publish_pass_blockers(env,state,blockers,selection)
  local age=env.run.wall()-num(state.started)
  local preparing=0<=age and age<=180
  local busy=false
  for _,x in ipairs(blockers) do
    if x=='VENDOR-WORKER-BUSY' then busy=true end
    if x~='VENDOR-SETTLING' and x~='OBSERVATION-STALE' and x~='PROFILE-IDENTITY-CHANGED' and x~='RESERVE-NOT-CONNECTED' then preparing=false end
  end
  if M.verify_gap_publish(env,state,blockers) then return true end  -- a short wait right after a confirmed pass
  local value={state=preparing and 'ARMED' or 'BLOCKED',mode='continuous-pair',proof_scope=M.MODE,reason=preparing and 'PAIR-WAITING-PROBES' or NULL,blockers=canon.array(blockers)}
  -- the page names the pair that waits; a manual switch still meets the same blocker in its transaction
  if busy and canon.is_object(selection) then value.source=selection.source.id;value.target=selection.target.id end
  T.publish(env,M.busy_fields(env,blockers,value))
  return true
end

-- alpha12-17 (MT3000 plug 12.11.2026 alpha12-15/16: HELD KERNEL-POLICY-UNVERIFIED for 4-9 min after a power cut although GL's graph
-- was complete): inside the boot window (BOOT_KEEP_UPTIME) a session HELD on that code takes a FRESH diagnostic at most every
-- HELD_REATTEST_EVERY s; the first pass whose unchanged attestation verifies on a settled journal resumes RUNNING. Read-only.
-- Python: pair_auto.held_reattest_due
M.HELD_REATTEST_EVERY=3
M.HELD_REATTEST_UPTIME=M.BOOT_KEEP_UPTIME
M.HELD_REATTEST_CODE='KERNEL-POLICY-UNVERIFIED'
M.held_reattest_last=nil  -- uptime of the last fresh re-attestation (process memory)
function M.held_reattest_reset() M.held_reattest_last=nil end
function M.held_reattest_due(env,state,value)
  if not (canon.is_object(state) and state.phase=='HELD' and state.ran==true and state.recovery_error==M.HELD_REATTEST_CODE) then return false end
  if type(value)~='table' then return false end
  local phase=value.phase
  if not (phase==nil or phase=='ROLLED-BACK' or phase=='COMMITTED' or phase=='HELD-ON-RESERVE') then return false end
  local ok,up=pcall(env.run.clock)
  up=ok and num(up) or nil
  if not up or not finite(up) or up<0 or up>=M.HELD_REATTEST_UPTIME then return false end
  return M.fresh_paced(up)
end
-- the one pacing of the fresh re-attestations (alpha12-17 HELD and the GL settle wait), one shared stamp. Python: pair_auto.fresh_paced
function M.fresh_paced(up)
  up=num(up)
  if not up or not finite(up) then return false end
  local last=M.held_reattest_last
  if type(last)=='number' and up-last>=0 and up-last<M.HELD_REATTEST_EVERY then return false end
  M.held_reattest_last=up
  return true
end

-- alpha12-17 GL settle (MT3000 plug 12.11.2026 alpha12-16 P1: the reapply attempt blacked the LAN out 17-22 s while GL built the same
-- graph by itself at ~146-165 s): in the boot window, with our own carry on in a session of this boot, a wholly missing graph is left
-- to GL: BLOCKED GL-SETTLING, no lease, no attempt, no ledger charge; the next paced pass re-attests freshly. Python: pair_auto.gl_settle_wait
-- alpha12-18 (plug alpha12-17 P1): GL never builds the graph alone (PREP-STOCK-VPN-BOOT). The first settling pass runs the
-- no-switch stock rebuild of the boot handover (backend.boot_rebuild), once per boot, only on an unrouted kernel. The RAM marker
-- GL_REBUILD_FILE {boot_id, at} is written before the rebuild. The bound is now 240 s. Python: pair_auto.gl_rebuild_once.
M.BOOT_GL_SETTLE_UPTIME=240
M.GL_SETTLING_CODE='GL-SETTLING'
M.GL_REBUILD_FILE='gl-rebuild.json'
M.gl_settle={}  -- process memory: wait (uptime of the first wait, logged once), done (settled logged)
function M.gl_settle_reset() M.gl_settle={} end
function M.gl_settle_wait(env,value)
  local ok,res=pcall(function()
    if type(value)~='table' then return false end
    local phase=value.phase
    if not (phase==nil or phase=='ROLLED-BACK' or phase=='COMMITTED' or phase=='HELD-ON-RESERVE') then return false end
    local up=num(env.run.clock())
    if not up or not finite(up) or up<0 or up>=M.BOOT_GL_SETTLE_UPTIME then return false end
    return M.own_active(env)==true and M.carry_session_live(env)==true
  end)
  return ok and res==true
end
function M.gl_settling_publish(env,selection)
  if M.gl_settle.wait==nil then
    local ok,up=pcall(env.run.clock)
    up=ok and num(up) or 0
    M.gl_settle.wait=up
    pcall(function() require('durable').log('PAIR-GL-SETTLING: waiting for GL to build its route policy (own carry on) at '
      ..string.format('%d',math.floor(up))..' s') end)
  end
  T.publish(env,{state='BLOCKED',reason=M.GL_SETTLING_CODE,blockers=canon.array({M.GL_SETTLING_CODE}),source=selection.source.id,
    target=selection.target.id,mode='continuous-pair',proof_scope=M.MODE,readiness_verified=false,kernel_policy_verified=false})
  return true
end

-- alpha12-18: the no-switch stock rebuild while GL-SETTLING, once per boot (marker before the write); true when rebuilt, never raises
function M.gl_rebuild_once(env)
  local B=env.backend
  if type(B.boot_kernel_unrouted)~='function' or type(B.boot_rebuild)~='function' then return false end
  local ok,up=pcall(function()
    local boot=M.carry_boot_id(env)
    local path=env.runtime..'/'..M.GL_REBUILD_FILE
    local row=ctl.read_json_safe(env.run,path,nil)
    if canon.is_object(row) and row.boot_id==boot then return nil end
    if B.boot_kernel_unrouted()~=true then return nil end
    local at=num(env.run.clock()) or 0
    ctl.write_json(env.run,path,canon.object({boot_id=boot,at=canon.float(at)}))
    return at
  end)
  if not ok or up==nil then return false end
  local rok,rerr=pcall(B.boot_rebuild)
  if not rok then
    local code=(type(rerr)=='table' and rerr.code) or rerr
    pcall(function() require('durable').log('PAIR-GL-REBUILD-FAILED: '..tostring(code)) end)
    return false
  end
  pcall(function() require('durable').log('PAIR-GL-REBUILT: stock route policy rebuilt without a switch (own carry on) at '
    ..string.format('%d',math.floor(up))..' s') end)
  return true
end

-- a12-48 H11 (lab.kpu_retry s, default 0 = as before): an unverified kernel policy that is not wholly missing is attested again every
-- second for up to lab.kpu_retry s before BLOCKED KERNEL-POLICY-UNVERIFIED (the pass waits, read-only). Never raises. Python: kpu_tolerate
function M.kpu_tolerate(env,selection,kernel)
  local ok,res=pcall(function()
    local limit=lab_get('kpu_retry',0)
    if type(limit)~='number' or limit<=0 or type(kernel)~='table' then return kernel end
    if kernel.verified==true or kernel.repairable_missing==true then return kernel end
    local nap=type(env.sleep)=='function' and env.sleep or function(s) os.execute('sleep '..tostring(s)) end
    local start=env.run.clock()
    local tries=0
    while tries<limit and env.run.clock()-start<limit do
      nap(1);tries=tries+1
      local again=env.backend.attest_policy(selection)
      if type(again)~='table' then break end
      kernel=again
      if kernel.verified==true then
        lab_action('kpu_retry','kernel policy verified after '..string.format('%d',math.floor(env.run.clock()-start))..' s ('
          ..string.format('%d',tries+1)..' attestations)')
        return kernel
      end
      if kernel.repairable_missing==true then break end
    end
    lab_action('kpu_retry','still KERNEL-POLICY-UNVERIFIED after '..string.format('%d',math.floor(env.run.clock()-start))..' s ('
      ..string.format('%d',tries+1)..' attestations, '..tostring(kernel.code or '-')..')',60)
    return kernel
  end)
  if ok and res~=nil then return res end
  return kernel
end

-- a12-49 (9561): the paced no-switch stock rebuild of GL's route-policy skeleton in a RUNNING session pass (see Python
-- pair_auto.skeleton_rebuild for the full rule). Process memory only; never raises. Python: pair_auto.skeleton_rebuild
M.SKELETON_SETTLE=20
M.SKELETON_REBUILD_EVERY=60
M.SKELETON_REBUILD_TRIES=3
M.skeleton={}
function M.skeleton_rebuild(env,why)
  why=why or 'session'
  local B=env.backend
  if type(B.boot_kernel_unrouted)~='function' or type(B.boot_rebuild)~='function' then return false end
  local S=M.skeleton
  local ok,up,tries=pcall(function()
    local now=num(env.run.clock())
    if now==nil or now~=now or now==math.huge or now==-math.huge then return nil end
    local boot=M.carry_boot_id(env)
    if S.boot~=boot then for k in pairs(S) do S[k]=nil end;S.boot=boot;S.tries=0 end
    if type(S.first)~='number' then S.first=now end
    if now-S.first<M.SKELETON_SETTLE then return nil end
    if S.tries>=M.SKELETON_REBUILD_TRIES or (type(S.last)=='number' and now-S.last>=0 and now-S.last<M.SKELETON_REBUILD_EVERY) then return nil end
    if B.boot_kernel_unrouted()~=true then return nil end
    S.last=now;S.tries=S.tries+1
    return now,S.tries
  end)
  if not ok or up==nil then return false end
  local rok,rerr=pcall(B.boot_rebuild)
  if not rok then
    local code=(type(rerr)=='table' and rerr.code) or rerr
    pcall(function() require('durable').log('PAIR-GL-SKELETON-REBUILD-FAILED: '..tostring(code)..' ('..why..', try '..tostring(tries)..' of '
      ..tostring(M.SKELETON_REBUILD_TRIES)..')') end)
    return false
  end
  pcall(function() require('durable').log('PAIR-GL-SKELETON-REBUILT: stock route policy rebuilt without a switch at '
    ..string.format('%d',math.floor(up))..' s ('..why..', try '..tostring(tries)..' of '..tostring(M.SKELETON_REBUILD_TRIES)..')') end)
  return true
end

-- a12-49 (9561): one log line per new site of a non-repairable KERNEL-POLICY-UNVERIFIED (process memory). Log only, never
-- raises. Python: pair_auto.kernel_site_log
M.kernel_site_last=nil
function M.kernel_site_log(kernel)
  local ok,written=pcall(function()
    local site=type(kernel)=='table' and kernel.site
    site=(type(site)=='string' and site~='') and string.sub(site,1,80) or '?'
    if site==M.kernel_site_last then return false end
    M.kernel_site_last=site
    require('durable').log('PAIR-KERNEL-UNVERIFIED: site '..site..' (not repairable)')
    return true
  end)
  return ok and written==true
end
-- a12-50 (9561 class on -49): a cleanup rollback refused KERNEL-POLICY-UNVERIFIED names its failing check once (a fresh attestation,
-- read-only) and takes the paced, bounded no-switch stock rebuild (skeleton_rebuild 'cleanup'). Never raises.
-- Python: pair_auto.cleanup_kernel_refused
function M.cleanup_kernel_refused(env)
  pcall(function() M.kernel_site_log(env.backend.attest_policy()) end)
  local ok,rebuilt=pcall(M.skeleton_rebuild,env,'cleanup')
  return ok and rebuilt==true
end
-- a12-51 (stand -45 17.11.2026: an hour HELD-ON-RESERVE, pair STOPPING/HELD KERNEL-POLICY-UNVERIFIED, the old prerm refused every
-- upgrade LIFECYCLE-STOP-AUTO-FIRST): the age of the stuck hold on flash for the package guard (lifecycle_guard.stuck_held).
-- PERSIST/pair-stuck-held.json {tx, code, boot_id, up0, last_up, prior} (whole seconds of uptime); at most one write per
-- STUCK_MARK_EVERY s (paced by the file); removed when the journal leaves the hold. Never raises.
-- Python: pair_auto.stuck_mark / stuck_sync / stuck_clear / stuck_next (tests/stuck_held_cases.json)
M.STUCK_FILE='pair-stuck-held.json'
M.STUCK_CODE='KERNEL-POLICY-UNVERIFIED'
M.STUCK_MARK_EVERY=60
M.STUCK_PHASES={['HELD-ON-RESERVE']=true,COMMITTED=true}  -- Nano X2: a COMMITTED journal's cleanup rollback is the same finish_committed
M.STUCK_KEYS={'tx','code','boot_id','up0','last_up','prior'}
function M.stuck_int(v) return type(v)=='number' and v==v and v>=0 and v%1==0 and v<9007199254740992 end
function M.stuck_valid(row)
  if not canon.is_object(row) then return false end
  local count=0
  for _ in pairs(row) do count=count+1 end
  if count~=#M.STUCK_KEYS then return false end
  for _,k in ipairs({'tx','code','boot_id'}) do if type(row[k])~='string' or row[k]=='' then return false end end
  for _,k in ipairs({'up0','last_up','prior'}) do if not M.stuck_int(row[k]) then return false end end
  return row.up0<=row.last_up
end
function M.stuck_next(row,tx,code,boot,up)
  local fresh=canon.object({tx=tx,code=code,boot_id=boot,up0=up,last_up=up,prior=0})
  if not M.stuck_valid(row) or row.tx~=tx or row.code~=code then return fresh end
  if row.boot_id~=boot then
    return canon.object({tx=tx,code=code,boot_id=boot,up0=up,last_up=up,prior=row.prior+row.last_up-row.up0})
  end
  if up<row.last_up then return fresh end  -- the same boot never runs back: a doubtful record starts afresh
  if up-row.last_up<M.STUCK_MARK_EVERY then return nil end
  return canon.object({tx=tx,code=code,boot_id=boot,up0=row.up0,last_up=up,prior=row.prior})
end
function M.stuck_read(env)
  local path=env.persist..'/'..M.STUCK_FILE
  local ok,text=pcall(env.run.fs.read,path)
  if not ok then return path,nil,true end
  if text==nil then return path,nil,false end
  local dok,row=pcall(canon.decode,text)
  return path,dok and row or nil,true
end
function M.stuck_mark(env,value,code)
  local ok,written=pcall(function()
    if code~=M.STUCK_CODE or type(value)~='table' or not M.STUCK_PHASES[value.phase] then return false end
    local tx=value.tx
    if type(tx)~='string' or tx=='' then return false end
    local up,boot=M.boot_clock(env)
    if up==nil then return false end
    local path,row=M.stuck_read(env)
    local nxt=M.stuck_next(row,tx,code,boot,math.floor(up))
    if nxt==nil then return false end
    ctl.write_json(env.run,path,nxt)
    if not M.stuck_valid(row) or row.tx~=tx or row.boot_id~=boot then
      pcall(require('durable').log,string.format('PAIR-STUCK-HELD: %s journal refused %s, stuck %d s marked',value.phase,code,nxt.prior+nxt.last_up-nxt.up0))
    end
    return true
  end)
  return ok and written==true
end
-- a12-71 (stand -69 -> -70 22.11.2026): the record of a cleanup pass that only WAITS (finish_committed not reached): the mark of
-- stuck_next when this very pass observed KERNEL-POLICY-UNVERIFIED on a held journal, else nil. Python: pair_auto.stuck_wait_next
-- (tests/stuck_held_cases.json wait_cases).
function M.stuck_wait_next(row,journal,kpu,boot,up)
  if kpu~=true or type(journal)~='table' or not M.STUCK_PHASES[journal.phase] then return nil end
  local tx=journal.tx
  if type(tx)~='string' or tx=='' then return nil end
  return M.stuck_next(row,tx,M.STUCK_CODE,boot,up)
end
function M.kpu_observed(env)
  local ok,proof=pcall(function() return env.backend.attest_policy() end)
  return ok and type(proof)=='table' and proof.verified==false and proof.code==M.STUCK_CODE
end
function M.stuck_wait_mark(env,value)
  local ok,written=pcall(function()
    if type(value)~='table' or not M.STUCK_PHASES[value.phase] then return false end
    local up,boot=M.boot_clock(env)
    if up==nil then return false end
    local _,row=M.stuck_read(env)
    if M.stuck_wait_next(row,value,true,boot,math.floor(up))==nil or not M.kpu_observed(env) then return false end
    return M.stuck_mark(env,value,M.STUCK_CODE)
  end)
  return ok and written==true
end
function M.stuck_clear(env)
  local ok,removed=pcall(function()
    local path,_,present=M.stuck_read(env)
    if not present then return false end
    ;(env.run.fs.remove or os.remove)(path)
    return true
  end)
  return ok and removed==true
end
function M.stuck_sync(env,value)
  local ok,removed=pcall(function()
    local _,row,present=M.stuck_read(env)
    if not present then return false end
    if type(value)=='table' and M.STUCK_PHASES[value.phase] and M.stuck_valid(row) and row.tx==value.tx then return false end
    return M.stuck_clear(env)
  end)
  return ok and removed==true
end
function M.reapply_missing_policy(env,state,settings,revision,value,observed,fresh)
  if isnone(state.policy_roles) then return false end
  local requested=M.intent(env)
  if requested.mode~='on' or requested.revision~=revision or requested.id~=state.id then refuse('CLIENT-STOP') end
  local reattest=not fresh and M.held_reattest_due(env,state,value)  -- alpha12-17: a fresh view for a HELD session in the boot window
  if reattest then fresh=true end
  local blockers,selection
  if fresh then blockers,selection=env.backend.diagnostic() else blockers,selection=M.idle_diagnostic(env) end
  local reused=not fresh and M.view_reused(env)
  if #blockers==1 and blockers[1]=='RESERVE-NOT-CONNECTED' and (value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE') then
    -- T3 (trace conformance 04.11.2026): the traffic is on a reserve whose client is gone. This blocker used to end the
    -- pass here, before the committed decision: no return while the primary was healthy, until the reserve came back.
    -- Nothing to repair without a selection; the outside-change check stays and the decision goes on.
    local lo,lh=env.backend.order()
    if not P.state_order_matches(state,value,lo,lh) then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
    return false
  end
  local committed_gap=(value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE')
  -- a12-71 pairret (Python: pair_auto.reapply_missing_policy): the idle session too, bounded by gap_starve s
  if #blockers>0 and M.gap_broken(env,settings,value,blockers,nil,(not committed_gap) and M.server_first_tried(env.run.wall())) then
    -- a12-71 (E3; pair_auto.reapply_missing_policy): the waiting blockers end where the live traffic verdict says the carrying reserve
    -- is dead, or after GAP_STARVE_SECONDS in all; the committed decision goes on (like RESERVE-NOT-CONNECTED above)
    local lo,lh=env.backend.order()
    if committed_gap and not P.state_order_matches(state,value,lo,lh) then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
    return false
  end
  if #blockers==0 then M.GAP_STARVE={} end
  if #blockers>0 or not selection then
    if M.verify_gap_publish(env,state,blockers) then return true end  -- a short wait right after a confirmed pass
    local identity=state.policy_roles
    local published={state='BLOCKED',mode='continuous-pair',proof_scope=M.MODE,source=identity.source_id,target=identity.target_id,
      blockers=canon.array(#blockers>0 and blockers or {'PAIR-POLICY-UNVERIFIED'}),readiness_verified=false,kernel_policy_verified=false}
    T.publish(env,M.busy_fields(env,blockers,published))
    return true
  end
  if state.selected_policy==nil then
    -- A Start does not begin with an unaccepted key on the carrying channel (M.begin; here: a key seen while it ran, which waits
    -- for the owner's word); a key on the other channel changes nothing. A session that already proved its route goes on
    -- working, only a move onto that channel is refused (T.key_unaccepted).
    local pinned=T.carrying_unaccepted(env,selection)
    if pinned then
      T.publish(env,{state='BLOCKED',mode='continuous-pair',proof_scope=M.MODE,source=selection.source.id,target=selection.target.id,
        blockers=canon.array({pinned}),readiness_verified=false,kernel_policy_verified=false})
      return true
    end
  end
  local lo,lh=env.backend.order()
  if canon.encode(P.proof(selection))~=canon.encode(state.policy_roles) or not P.state_order_matches(state,value,lo,lh) then
    -- a12-5 (simulator class reserve_renumbered): GL renumbered the reserve profile after the boot handover while the session runs
    -- on it: rebound by the identity rules of the boot cleanup (M.reserve_renumbered); the pass ends. Python: _running_rebind.
    if value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE' then
      local ok,rebound=pcall(M.reserve_renumbered,env,state,value)
      if ok and rebound==true then return true end
    end
    value_error('PAIR-EXTERNAL-POLICY-CHANGE')
  end
  local kernel=env.backend.attest_policy(selection)
  kernel=M.kpu_tolerate(env,selection,kernel)  -- a12-48 H11 (lab.kpu_retry, default 0: as before)
  if kernel.verified==true then
    M.skeleton.first=nil  -- a12-49: a later skeleton waits its own settle time
    M.remember_selected(env,state,kernel)
    if M.gl_settle.wait~=nil and not M.gl_settle.done then
      M.gl_settle.done=true
      pcall(function() require('durable').log('PAIR-GL-SETTLED: GL route policy verified at '..string.format('%d',math.floor(env.run.clock()))..' s') end)
    end
    if reattest and state.phase=='HELD' then
      M.resume_running(env,state)  -- alpha12-17: one flash write, nothing else
      pcall(function() require('durable').log('PAIR-HELD-REATTESTED: kernel policy verified ('..tostring(kernel.role)..') at '
        ..string.format('%d',math.floor(M.held_reattest_last))..' s uptime') end)
    end
    -- LAN DNS follows the verified active channel: repairs drift after a GL rebuild of dns_mark (fw3/vpn-client
    -- reload, boot). Observation-grade: never fails the pass.
    if (kernel.role=='source' or kernel.role=='target') and env.backend.dns_mark_follow then pcall(env.backend.dns_mark_follow) end
    -- a12-57 W3: a VPN-only guard of ours always allows the verified active profile (lane rules only; Python: pair_auto)
    if (kernel.role=='source' or kernel.role=='target') and env.backend.guard_repair then pcall(env.backend.guard_repair) end
    M.traffic_proof(env,state,selection,kernel)  -- owner decision 10.11.2026: RESUMED only with traffic
    if observed then observed.selection=selection;observed.kernel=kernel end
    return false
  end
  -- an unproven policy is decided on a fresh view only: the repair below writes, and the blockers of the pass must be the
  -- ones a fresh diagnostic sees (the same pass again, without the idle view)
  if kernel.repairable_missing==true and M.gl_settle_wait(env,value) then
    -- alpha12-17 GL settle: GL builds its own graph after the boot; the own carry keeps the LAN on the VPN meanwhile
    if reused and M.fresh_paced(env.run.clock()) then return M.reapply_missing_policy(env,state,settings,revision,value,observed,true) end
    M.gl_rebuild_once(env)  -- alpha12-18: GL never builds it alone; once per boot, no switch
    return M.gl_settling_publish(env,selection)
  end
  if reused then return M.reapply_missing_policy(env,state,settings,revision,value,observed,true) end
  if kernel.repairable_missing~=true then
    -- a12-49 (9561): GL's skeleton (no route chain, no LAN mark) gets the paced stock rebuild of the committed order
    if kernel.gl_skeleton==true and M.skeleton_rebuild(env) then return M.gl_settling_publish(env,selection) end
    M.kernel_site_log(kernel)  -- a12-49: the failing check of a held KERNEL-POLICY-UNVERIFIED is in the log
    T.publish(env,{state='BLOCKED',reason='KERNEL-POLICY-UNVERIFIED',blockers=canon.array({'KERNEL-POLICY-UNVERIFIED'}),source=selection.source.id,target=selection.target.id,mode='continuous-pair',proof_scope=M.MODE})
    return true
  end
  local destination=P.role(state.policy_roles,selection.order)
  -- Never rebuild the policy towards a source the vendor keeps rebuilding: the decision below leaves it.
  if destination=='source' and M.source_unstable(selection) then return false end
  if not isnone(state.manual_hold) and state.manual_hold~=destination then refuse('PAIR-MANUAL-HOLD-UNVERIFIED') end
  local recovery=M.recovery_normalized(settings);local now=env.run.wall()
  local events,allowed=M.budget(ledger_events(env,now),now,recovery.attempt_window*60,recovery.attempt_limit)
  if not allowed or (#events>0 and now-num(events[#events])<math.max(recovery.cooldown,recovery.min_dwell)) then
    T.publish(env,{state='BLOCKED',reason='KERNEL-POLICY-UNVERIFIED',blockers=canon.array({'KERNEL-POLICY-UNVERIFIED','PAIR-RATE-LIMIT'}),source=selection.source.id,target=selection.target.id,mode='continuous-pair',proof_scope=M.MODE})
    return true
  end
  -- a12-72c E12 (Python: pair_auto.reapply_missing_policy): a refunded repair leaves no charge, so its retry is paced by the aborts' own backoff
  if M.retry_wait(canon.array(M.abort_stamps(ledger_aborted(env),now)),events,now,recovery)>0 then
    T.publish(env,{state='BLOCKED',reason='KERNEL-POLICY-UNVERIFIED',blockers=canon.array({'KERNEL-POLICY-UNVERIFIED'}),source=selection.source.id,target=selection.target.id,mode='continuous-pair',proof_scope=M.MODE})
    return true
  end
  local until_=M.configure_lease(env,state)
  M.require_running(env,revision)
  local charged_at
  local aok,aerr=pcall(T.attempt,env,selection,until_,false,{control_revision=revision,pair_destination=destination,pair_session_order=state.order,pair_reapply=true,
    on_dispatch=function() charged_at=M.charge_attempt(env,settings,revision,nil,false) end})
  if not aok then
    -- a repair the child refused before it wrote anything (no rtp2.sh, no kernel write) is not charged
    if charged_at~=nil and is_refused(aerr) then
      local rok,refunded=pcall(M.refund_abort,env,charged_at,aerr.code,M.REAPPLY_REFUND_CODES)
      if rok and refunded==true then
        pcall(function() require('durable').log('PAIR-REPAIR-REFUNDED: the repair of the missing route policy was refused before any write ('..tostring(M.CODE_TAG[aerr.code] or aerr.code)
          ..'); the attempt is not counted towards PAIR-RATE-LIMIT VPN-PAIR-153 (005-001-153)') end)
      end
    end
    error(aerr,0)
  end
  M.resume_running(env,state)
  return true
end

-- BH-06 (bug hunt 07.11.2026): the hold_reserve rescue probe of a reserve the detector calls failed is a full live probe.
-- During a total outage the precondition holds on every tick, so the dead reserve was probed afresh each tick. One probe
-- result is kept per failure episode (this session, this reserve) for RESCUE_PROBE_INTERVAL monotonic seconds in the
-- supervisor's env (process memory); tick clears it when the precondition no longer holds. Twin: pair_auto.rescue_health.
M.RESCUE_PROBE_INTERVAL=60
function M.rescue_health(env,state,target)
  local okc,mono=pcall(env.run.clock)
  mono=okc and num(mono) or nil
  local row=env.rescue_probe
  if row and mono and row.session==state.id and row.target==target and mono-row.at>=0 and mono-row.at<M.RESCUE_PROBE_INTERVAL then
    return row.health
  end
  local health=env.backend.health(target)
  env.rescue_probe=mono and {session=state.id,target=target,at=mono,health=health} or nil
  return health
end

function M.tick(env,settings,revision)
  local request_row=canon.object({})
  local ok,result=pcall(function()
    request_row=M.intent(env)
    local state=M.read_state(env)
    local has_state=next(state)~=nil
    local running=request_row.mode=='on' and request_row.revision==revision
    M.lane_account_settle(env,settings,running)  -- a12-70 Fable F-M1: a held lane never outlives the session, the option or its pause
    -- F-155-4: an ending record kept in RAM goes back to flash once it is writable (pair_auto.tick)
    if not running and state.storage_error==M.STORAGE_CODE then pcall(M.save,env,state) end
    if not running and M.has_handover(state) then
      -- the journal stays as the old session left it until the Start: nothing else may finish it meanwhile
      if M.handover_valid(env,state.handover) then return true end  -- HOR-1a: the resume's Start may come for the whole resume window
      -- review a12-3 v033: expired while the resume still presses Start: a later pass may hand over again
      M.release_handover(env,state,(M.handover_pending(env,state.handover.tx))==true)
      return true
    end
    if not running and M.has_kept(state) then
      if M.kept_valid(env,state,state.kept_tx) then return false end  -- the boot (or restart) resume's Start is still coming
      M.release_kept(env,state)
      T.publish(env,M.stopped_status(env,state,true))
      return true
    end
    local relevant=running or (has_state and not M.TERMINAL[state.phase])
    if not relevant then
      if not running and has_state then pcall(M.release_orphan_guard,env,state) end  -- review 04.11.2026 (finding 4)
      return false
    end
    if not running then
      if has_state and not M.TERMINAL[state.phase] then if not M.cleanup(env,state,nil,true) then return true end end
      T.publish(env,M.stopped_status(env,state,(not has_state) or state.phase=='STOPPED'))
      return true
    end
    -- P5 (plug-cut tests 09.11.2026, MT3000 alpha12): a Start whose begin() failed with a TRANSIENT_START code after its STARTING
    -- write ended STOPPED (cleanup) while its request stays queued (on, the same id) for TRANSIENT_START_SECONDS: begin() again.
    -- Before, the same id skipped begin() and the tick ran on the ended record for ever (intent on, pair STOPPED, no traffic
    -- proof, boot resume RESUMED). Python: pair_auto.tick.
    if not has_state or state.id~=request_row.id or M.TERMINAL[state.phase] then
      if settings.pair_auto_mode~=M.MODE then value_error('PAIR-MODE-NOT-CONFIGURED') end
      if has_state and not M.TERMINAL[state.phase] then value_error('PAIR-RECOVERY-REQUIRED') end
      -- plan item 54: no new session while a package operation runs; the Start stays queued (pair_auto.tick)
      local maintenance=require('maintenance').blocker(function(path) return env.run.fs.read(path) end,env.persist,env.run.wall())
      if maintenance then
        T.publish(env,{state='ARMED',mode='continuous-pair',proof_scope=M.MODE,reason=maintenance,blockers=canon.array({maintenance})})
        return true
      end
      state=M.begin(env,settings,request_row)
    end
    T.bind_policy_context(env,state)
    if settings.pair_auto_mode~=M.MODE then value_error('PAIR-MODE-NOT-CONFIGURED') end
    local n=net(env)
    local managed=M.state_interfaces(state)
    local rows=n.network()
    local pending=state.server_change
    if canon.is_object(pending) and (pending.phase=='APPLYING' or n.identity(rows,managed)~=state.network_identity or n.changed(state,n.configs(managed))) then
      -- a change cut short in any phase (a crash, a rollback that raised after its uci writes): resolved before the checks
      M.server_resume(env,state,revision);managed=M.state_interfaces(state);rows=n.network()
    end
    if state.lane_change~=nil then
      -- lanes step 3b: a lane apply cut short in this process (the session records it before the first write)
      M.lane_resume(env,state);managed=M.state_interfaces(state);rows=n.network()
    end
    if n.identity(rows,managed)~=state.network_identity then value_error('PAIR-EXTERNAL-NETWORK-CHANGE') end
    if n.changed(state,n.configs(managed)) then value_error('PAIR-EXTERNAL-CONFIG-CHANGE') end
    local value=T.journal_read(env)
    local status=ctl.read_json(env.run,T.paths(env).status,canon.object({}))
    M.lane_verify_step(env,state,status,settings)  -- a12-65 (A7): a repair move checked without the lock; never takes the pass
    local manual=require('manual')
    if state.server_change~=nil then
      if M.server_pending(env,state,settings,revision) then return true end  -- this session's own server change (stages 2, 3)
      value=T.journal_read(env)  -- a finished change may have re-bound or completed the journal
    end
    if manual.consume(env,state,settings,revision) then return true end
    if M.server_start(env,state,settings,revision,value,true) then return true end  -- a12-65 (P7): a server change before a revive
    if M.revive(env,state,revision,value,rows) then return true end
    if manual.held_reserve(env,state,value,settings,status) then return true end
    if M.server_start(env,state,settings,revision,value) then return true end
    if M.lane_start(env,state,settings,revision,value) then return true end  -- lanes step 3b (option lanes '1' only)
    local observed={}
    if M.reapply_missing_policy(env,state,settings,revision,value,observed) then return true end
    local kernel=observed.kernel
    local applied_target=(value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE')
      or (value.activation_reapply==true and value.phase=='ROLLED-BACK' and value.trial_nonce==state.id and value.control_revision==state.revision and state.revision==revision)
    if applied_target and P.current_role(value)~='source' then
      local now=env.run.wall()
      -- a12-21: once per boot inside BOOT_RETURN_WINDOW the planned return waits primary_stable, not the damped hold
      local damped=M.ledger_hold(env,settings,now)
      local hold,boot_fast=M.boot_return_now(env,damped,settings)
      -- a12-38: priority_channel - the limit of attempt_limit switches per attempt_window (committed_recovery_decision)
      local room=true
      if M.priority_role(M.recovery_normalized(settings))~=nil then room=M.priority_room(env,settings,now) end
      local dead_reserve=M.reserve_dead(env,settings,value,now,getd(status,'samples',canon.array({})))  -- a12-71 (E3; F7; Nano p71c: no WAN outage, a fresh failed probe)
      local decision=T.committed_recovery_decision(env,value,settings,getd(status,'samples',canon.array({})),now,status,hold,room,dead_reserve==true)
      -- a12-71 (E2) + ovwalk (owner 23.11.2026, golden rule; stand -71 O1): the carrying reserve (COMMITTED after an automatic switch,
      -- HELD-ON-RESERVE) failed on its server - the servers of ITS channel are walked first, whether the primary is healthy (the return
      -- waits) or dead too (HOLD: the decision never leaves the reserve); the other protocol only when the channel has none left
      local walked,hold_reason=M.committed_reserve_walk(env,state,settings,revision,value,decision,dead_reserve==true,status,now)
      if walked then return true end
      if decision.action=='RESTORE-PRIMARY' then
        local context=P.metadata(value)
        local progress=value
        if kernel then progress=merge(value,{restore_before_order=copy_list(kernel.order),restore_before_verified=true}) end
        local fields=context and T.pair_event_fields(progress,{restoring=true,restore_order=context.primary_order}) or {}
        T.publish(env,merge(fields,{state='RESTORING',mode='continuous-pair',proof_scope=M.MODE,source=value.source,target=value.target,reason=decision.reason,blockers=canon.array({})}))
        local fast=boot_fast and decision.reason=='PRIMARY-STABLY-RECOVERED'  -- a rescue never waited the hold
        if fast then M.boot_return_mark(env,'returning','hold '..tostring(hold)..' s instead of '..tostring(damped)..' s') end
        local fok,finished=pcall(T.finish_committed,env,value,decision.reason)
        if not fok then
          if fast and is_refused(finished) and M.ABORT_REFUND_CODES[finished.code] then M.boot_return_mark(env,'aborted',finished.code) end  -- not spent
          error(finished,0)
        end
        if fast and not finished then M.boot_return_mark(env,'aborted','HELD') end  -- nothing switched: not spent
        if finished then
          M.ledger_return(env,env.run.wall())  -- a12-72e (E7; Python: pair_auto.tick): a failure after this return is a flap
          if M.priority_role(M.recovery_normalized(settings))~=nil then
            -- a12-42 (journal-return-not-charged): charged like pair_return's return (not a failover charge); never fails the finished return
            pcall(M.charge_attempt,env,settings,revision,false,false)
          end
          local final_kernel=context and env.backend.attest_policy() or NULL
          if context then
            if final_kernel.verified~=true or final_kernel.role~='source' or not same_list(final_kernel.order,context.primary_order) then refuse('ROLLBACK-UNVERIFIED') end
            M.remember_selected(env,state,final_kernel)
          end
          if fast then M.boot_return_mark(env,'spent') end
          M.resume_running(env,state)
          fields=context and T.pair_event_fields(value,{completed=true,outcome='restored',restoring=true}) or {}
          T.publish(env,merge(fields,{state='ROLLED-BACK',reason=decision.reason,source=value.source,target=value.target,
            original_restored=order_is(env,state.order,state.policy_hash),mode='continuous-pair',proof_scope=M.MODE,kernel_proof=final_kernel}))
          pcall(function() require('durable').log(require('channel_model').return_done_line(decision.reason,value.source,value.target)) end)  -- a12-72: code + numeric code per return (Python: pair_auto.tick)
        else
          T.publish(env,{state='DEGRADED-ON-RESERVE',reason=getd(value,'reason','SOURCE-NOT-VERIFIED'),source=value.source,target=value.target,mode='continuous-pair',proof_scope=M.MODE,original_restored=false,blockers=canon.array({})})
        end
        return true
      else
        if decision.rebind then pcall(M.reserve_rebound,env,revision) end  -- finding 7
        if decision.reason=='PAIR-RATE-LIMIT' then M.damped_note(env,settings,value,hold,now) end  -- a12-72e (E7): why the return waits longer
        M.resume_running(env,state)
        local verified=kernel~=nil and kernel.verified==true
        local reapply=value.activation_reapply==true
        T.publish(env,{state=decision.action=='OBSERVE' and (reapply and 'OBSERVING' or 'COMMITTED') or 'DEGRADED-ON-RESERVE',source=value.source,target=value.target,
          mode='continuous-pair',proof_scope=M.MODE,readiness_verified=verified,kernel_policy_verified=verified,kernel_proof=kernel or NULL,
          reason=(reapply and decision.action=='OBSERVE') and 'PAIR-WATCHING' or hold_reason or decision.reason,blockers=canon.array({})})
        return true
      end
    end
    local blockers,selection=M.idle_diagnostic(env)
    local reused=M.view_reused(env)
    if #blockers==0 then M.busy_fields(env,blockers,nil) end
    -- a12-72e (A4; Python: pair_auto.tick): the walk of the failed carrying primary does not wait for blockers that only wait for GL
    if #blockers>0 and M.early_walk(env,state,settings,revision,value,status,blockers,selection,kernel) then return true end
    if #blockers>0 and M.waived_blockers(env,settings,value,blockers,selection) then blockers={};reused=true end  -- a12-71 pairret: the waiting blockers end here (a fresh diagnostic that still meets them is published, never raised: Nano pairret D3)
    if #blockers>0 then return M.publish_pass_blockers(env,state,blockers,selection) end
    local lo,lh=env.backend.order()
    if not P.state_order_matches(state,value,lo,lh) then value_error('PAIR-EXTERNAL-POLICY-CHANGE') end
    M.resume_running(env,state)
    local now=env.run.wall()
    local recovery=M.recovery_normalized(settings)
    local age=M.valid_for(settings)
    local samples=getd(status,'samples',canon.array({}))
    -- An unstable source (no healthy observation for the whole bounded window, across its vendor rebuilds)
    -- is the failure evidence itself: its generation-scoped streak restarts on every rebuild.
    local unstable=M.source_unstable(selection)
    -- The owner's failure model (channel_model.lua: 'hmm' default, 'hmm-fast', or 'consecutive' = the streak).
    local CM=require('channel_model')
    local beat=CM.heartbeat_k(settings)~=nil and ctl.read_json_safe(env.run,env.runtime..'/'..CM.WAKE_NAME,canon.object({})) or nil
    -- a12-70: the monitor's data-plane row, read only with the owner's option dataplane_verdict (channel_model.plane_failed)
    local plane=CM.plane_on(settings) and ctl.read_json_safe(env.run,env.runtime..'/'..CM.PLANE_NAME,canon.object({})) or nil
    local rule=unstable and 'unstable' or CM.leave_rule(samples,selection.source.id,recovery.failures,now,age,settings,selection.source,env,selection.target.id,beat,plane)
    if rule=='dataplane' then M.flog_plane(env,selection,plane) end
    -- a12-70 §10: the switch is prepared while the data-plane verdict builds (M.plane_prepare_now), used by its decision
    local ready_fresh=nil
    if CM.plane_prepare(settings) then
      if rule=='dataplane' then ready_fresh=M.plane_prepared(env,state,selection,plane,now)
      elseif rule==nil then pcall(M.plane_prepare_now,env,state,selection,plane,now) end
    end
    local failed=rule~=nil
    local healthy=M.streak(samples,selection.target.id,recovery.successes,now,age,true,selection.target,env)
    local diagnosis=env.deps and env.deps.diagnose and env.deps.diagnose(status,selection.source.id,now,settings) or {}
    if unstable and diagnosis.suppress_switch then diagnosis=merge(diagnosis,{suppress_switch=false}) end
    local events=M.budget(ledger_events(env,now),now,recovery.attempt_window*60,recovery.attempt_limit)
    local dwell=#events==0 or now-num(events[#events])>=math.max(recovery.cooldown,recovery.min_dwell)
    -- a failover the vendor aborted is retried after its short backoff (M.retry_wait), not after the cooldown
    local retry_ready=M.retry_wait(ledger_aborted(env),events,now,recovery)<=0
    local since=num(getd(getd(state,'selected_policy',canon.object({})),'since',nil)) or now
    -- The one return rule (M.return_rule, Python recovery_settings.return_rule): a healthy reserve is left only after
    -- the damped stable window AND, in the HMM modes, channel_model.return_ready; a reserve that failed itself after the
    -- rescue stability min(primary_stable, rescue_stable) without the model gate; otherwise primary_stable.
    local on_reserve=kernel~=nil and kernel.role=='target' and isnone(state.manual_hold) and now-since>=recovery.min_dwell and dwell
    -- Owner decision 07.11.2026 (F-80), the path without an open journal (traffic on the reserve per selected_policy
    -- after a boot or an accepted manual selection): hold_reserve means "do not return from a WORKING reserve". A
    -- reserve the detector calls failed is probed once per RESCUE_PROBE_INTERVAL s of one failure episode (BH-06:
    -- rescue_health, backend.health); only a FRESH NEGATIVE probe opens the rescue
    -- rule (rescue_stable, no model gate, RESERVE-FAILED-PRIMARY-VERIFIED) through the same attempt, guards and
    -- cooldown as the planned return; an unknown probe holds (RESERVE-HEALTH-UNKNOWN), an alive probe observes.
    -- Twin: transaction.committed_recovery_decision (journal path), Python pair_auto.tick.
    -- a12-38 priority_channel (owner 16.11.2026 09:35): the owner's channel as soon as it is healthy (return_rule 'priority'), also
    -- from a working channel, at most attempt_limit switches per attempt_window (M.priority_room; then PRIORITY_LIMIT). Python twin.
    local priority=M.priority_role(recovery)
    local room=true
    if priority~=nil then room=M.priority_room(env,settings,now) end
    local planned_return=recovery.return_policy=='healthy_primary' or (priority=='source' and room)
    local reserve_health,held=nil,nil
    if on_reserve and not planned_return and not healthy
       and CM.channel_failed(samples,selection.target.id,recovery.failures,now,age,settings,selection.target,env) then
      reserve_health=M.rescue_health(env,state,selection.target.id)
      if reserve_health==false then held='RESERVE-FAILED'
      elseif reserve_health==nil then held='RESERVE-HEALTH-UNKNOWN' end
    else
      env.rescue_probe=nil  -- BH-06: the failure episode ended, the next one probes at once
    end
    local returning=on_reserve and (planned_return or reserve_health==false)
    if returning and reserve_health==false and not planned_return then
      -- a12-71 (E2): the carrying reserve failed on one server - its server is changed first, the rescue return waits
      local _,reserve_if=M.server_interfaces(state,settings)
      if M.server_first_guarded(diagnosis.suppress_switch,env,state,settings,revision,value,selection.target.id,reserve_if,now) then return true end
    elseif reserve_health~=false then local _,reserve_if=M.server_interfaces(state,settings);M.server_first_reset(reserve_if) end
    local ready_settings,model_gate,boot_fast,hold,damped=settings,false,false,nil,nil
    if returning then
      local reserve='unknown'
      if healthy then reserve='planned'
      elseif reserve_health==false or CM.channel_failed(samples,selection.target.id,recovery.failures,now,age,settings,selection.target,env) then reserve='failed' end
      if priority=='source' and reserve~='failed' then reserve='priority' end  -- a12-38
      if reserve=='planned' then
        -- a12-21: once per boot inside BOOT_RETURN_WINDOW the planned return waits primary_stable, not the damped hold
        damped=M.return_hold(M.failover_events(events,ledger_row(env),recovery.flap_window*60),now,recovery)
        hold,boot_fast=M.boot_return_now(env,damped,settings)
      end
      ready_settings,model_gate=M.return_rule(settings,reserve,hold)
    end
    if returning
       and (not model_gate or CM.return_ready(samples,selection.source.id,recovery.primary_successes,now,age,settings,selection.source,env))
       and not T.key_unaccepted(env,selection.source.id)
       and env.backend.recovery_ready(selection.source.id,ready_settings)==true then
      local until_=M.configure_lease(env,state)
      local b2,fresh=env.backend.diagnostic()
      if #b2>0 and reused then return M.publish_pass_blockers(env,state,b2,fresh) end  -- hidden by the idle view
      if #b2>0 then value_error('PAIR-READINESS-CHANGED') end
      local marked=false
      local aok,aerr=pcall(T.attempt,env,fresh,until_,false,{control_revision=revision,pair_destination='source',pair_return=true,pair_session_order=state.order,
        pair_rescue_check=type(ready_settings)=='table' and ready_settings.rescue_return==true,
        on_dispatch=function()
          M.charge_attempt(env,settings,revision,false,false)
          if boot_fast then  -- the return is under way: a cut or an unknown error from here on counts it spent
            marked=true;M.boot_return_mark(env,'returning','hold '..tostring(hold)..' s instead of '..tostring(damped)..' s')
          end
        end})
      if not aok then
        if marked and is_refused(aerr) and M.ABORT_REFUND_CODES[aerr.code] then M.boot_return_mark(env,'aborted',aerr.code) end  -- a vendor abort: not spent
        error(aerr,0)
      end
      if marked then M.boot_return_mark(env,'spent') end
      M.ledger_return(env,env.run.wall())  -- a12-72e (E7; Python: pair_auto.tick): a failure after this return is a flap
      return true
    end
    local order=getd(selection,'order',canon.array({}))
    local si,ti=index_of(order,selection.source_rule),index_of(order,selection.target_rule)
    local reserve_first=getd(selection,'direction','first')=='first' and si~=nil and ti~=nil and ti<si
    local verified=kernel~=nil and kernel.verified==true
    if failed and healthy and reserve_first then
      T.publish(env,{state='OBSERVING',mode='continuous-pair',readiness_verified=true,certified=false,proof_scope=M.MODE,external_lan_verified=false,
        source=selection.source.id,target=selection.target.id,reason='RESERVE-ALREADY-FIRST',blockers=canon.array({}),kernel_proof=kernel or NULL,kernel_policy_verified=verified})
      return true
    end
    -- a12-38: priority_channel with the reserve chosen - the move from a working primary onto the healthy reserve after the short
    -- check (recovery_ready over rescue_stable s); one switch like a failover, rule 'priority' (no late recheck of the primary)
    local on_primary=kernel~=nil and kernel.role=='source' and isnone(state.manual_hold) and now-since>=recovery.min_dwell
    local priority_move=priority=='target' and room and not failed and healthy and on_primary and dwell and retry_ready
      and not T.key_unaccepted(env,selection.target.id)
      and env.backend.recovery_ready(selection.target.id,M.rescue_settings(settings))==true
    if priority_move then rule,failed='priority',true end
    if not failed then local source_if=M.server_interfaces(state,settings);M.server_first_reset(source_if) end
    if failed and rule~='priority' and kernel~=nil and kernel.role=='source' and not returning then
      -- a12-71 (E1): the failed server of the carrying primary is changed first; the pair switch waits for it
      local source_if=M.server_interfaces(state,settings)
      if M.server_first_guarded(diagnosis.suppress_switch,env,state,settings,revision,value,selection.source.id,source_if,now) then return true end
    end
    -- Leaving a failed primary is never blocked by the attempt limit (flap damping slows the return instead).
    if failed and healthy and dwell and retry_ready and not diagnosis.suppress_switch then
      local pinned=T.key_unaccepted(env,selection.target.id)
      if pinned then
        -- the owner's option: the reserve is not trusted, the pair stays where it is until he accepts the key
        T.publish(env,{state='BLOCKED',mode='continuous-pair',proof_scope=M.MODE,reason=pinned,blockers=canon.array({pinned}),source=selection.source.id,
          target=selection.target.id,source_failures=failed,reserve_healthy=healthy,kernel_proof=kernel or NULL,kernel_policy_verified=verified})
        return true
      end
      -- late-switch recheck (see M.late_recheck); an unstable source is left on its instability as before
      local evidence,evidence_code=nil,nil
      if not unstable and rule~='priority' then
        local newest=M.newest_sample(samples,selection.source.id,selection.source,env)
        evidence=newest and num(newest.time) or nil
        evidence_code=newest and type(newest.code)=='string' and newest.code or nil
      end
      local function late_abort(how)
        T.publish(env,{state='OBSERVING',mode='continuous-pair',readiness_verified=true,certified=false,proof_scope=M.MODE,external_lan_verified=false,
          source=selection.source.id,target=selection.target.id,vendor_identity=getd(selection,'vendor_identity',NULL),kernel_proof=kernel or NULL,
          kernel_policy_verified=verified,source_failures=failed,reserve_healthy=healthy,reason=M.LATE_RECHECK_CODE,late_recheck=how,blockers=canon.array({})})
        return true
      end
      if evidence~=nil and M.same_evidence(M.late_aborts[selection.source.id],evidence) then return late_abort('same-evidence') end
      local beat_run=nil
      if rule=='heartbeat' and type(beat)=='table' and beat~=NULL then beat_run=num(beat.since) end
      if beat_run~=nil and M.late_aborts['beat:'..selection.source.id]==beat_run then return late_abort('same-run') end
      local pending=evidence~=nil and M.recheck_begin(env,selection,evidence_code,settings) or nil
      local pok,until_,b2,fresh=pcall(function()
        local lease=M.configure_lease(env,state)
        if ready_fresh then return lease,{},ready_fresh end  -- a12-70 §10: prepared; T.attempt asserts it against a new diagnostic
        local blockers2,selected=env.backend.diagnostic()
        return lease,blockers2,selected
      end)
      if not pok then
        if pending then M.recheck_finish(env,pending) end  -- its children and files end with it
        error(until_,0)
      end
      if #b2>0 then
        if pending then M.recheck_finish(env,pending) end
        if reused then return M.publish_pass_blockers(env,state,b2,fresh) end  -- hidden by the idle view
        value_error('PAIR-READINESS-CHANGED')
      end
      local prepared=env.run.wall()
      if evidence~=nil then
        local code,how=M.late_recheck(env,selection,evidence,evidence_code,pending)
        M.decision_timing(env,now,prepared,env.run.wall(),rule,pending~=nil,ready_fresh~=nil)
        if code then
          M.late_aborts[selection.source.id]=evidence
          if beat_run~=nil then M.late_aborts['beat:'..selection.source.id]=beat_run end
          return late_abort(how)
        end
      end
      M.late_aborts[selection.source.id]=nil;M.late_aborts['beat:'..selection.source.id]=nil
      -- the owner's hold ends only when the traffic really moves: a refuted decision leaves it (review 04.11.2026, finding 3)
      if not isnone(state.manual_hold) then state.manual_hold=nil;M.save(env,state) end
      local charged=nil
      local aok,aerr=pcall(T.attempt,env,fresh,until_,false,{probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,failure_model=CM.name(settings),failure_rule=rule,required_failures=recovery.failures,required_successes=recovery.successes}),
        control_revision=revision,pair_session_order=state.order,on_dispatch=function() charged=M.charge_attempt(env,settings,revision,false) end})
      if not aok then
        -- a vendor-aborted, rolled-back failover is not a switch (M.refund_abort); the error is still published
        if charged~=nil and is_refused(aerr) then pcall(M.refund_abort,env,charged,aerr.code) end  -- unproven: the charge stays
        error(aerr,0)
      end
    else
      local reason
      -- held: the pinned reserve failed (fresh probe false, the primary not yet rescue_stable) or its probe is unknown
      if held then reason=held
      elseif diagnosis.suppress_switch then reason=diagnosis.code
      elseif failed and healthy and not (dwell and retry_ready) then reason='PAIR-RATE-LIMIT'
      elseif state.manual_hold=='source' then reason='PAIR-MANUAL-HOLD-PRIMARY'
      elseif M.priority_paused(priority,room,on_reserve,on_primary,healthy) then reason=M.PRIORITY_LIMIT  -- a12-38
      else reason='PAIR-WATCHING' end
      T.publish(env,{state=held and 'DEGRADED-ON-RESERVE' or 'OBSERVING',mode='continuous-pair',readiness_verified=true,certified=false,proof_scope=M.MODE,external_lan_verified=false,
        source=selection.source.id,target=selection.target.id,vendor_identity=getd(selection,'vendor_identity',NULL),kernel_proof=kernel or NULL,
        kernel_policy_verified=verified,source_failures=failed,reserve_healthy=healthy,reason=reason,blockers=canon.array({})})
    end
    return true
  end)
  if ok then return result end
  local err=result
  -- a plain Lua error is a bug, not a recovery conflict; a failed flash write is a conflict (F-155-1: Python catches its OSError,
  -- the Lua supervisor died on every pass and procd restarted it every 5 s)
  if not is_refused(err) then
    if not M.storage_error(err) then error(err,0) end
    err=setmetatable({code=M.STORAGE_CODE},ctl.Refused)
  end
  local pok,pending=pcall(M.read_state,env)
  if not pok then pending=canon.object({}) end
  local code=err.code
  if M.READOPT_CODES[code] and request_row.mode=='on'
     and (pending.phase=='RUNNING' or (code==pending.recovery_error and select(2,pcall(M.retry_readopt,env,pending))==true)) then
    local rok,handed=pcall(M.readopt_running,env,pending,request_row,revision,code)
    if rok and handed then return true end
  end
  if code=='BOOT-RESERVE-UNVERIFIED' and request_row.mode=='on' then
    pcall(M.fail_request,env,request_row,revision,err)  -- the old session is HELD again; today's path follows
    M.publish_failure(env,err)
    return true
  end
  if pending.phase=='STARTING' then
    -- Plug-cut test 09.11.2026 (MT3000 alpha12): the boot resume's Start adopted the clients the boot cleanup kept up (the
    -- primary carried the traffic), the reserve's provider refused it (AUTH_FAILED loop) and the Start failed
    -- VENDOR-WORKER-QUIET-UNVERIFIED: the full release of a failed Start took BOTH tunnels down (no VPN on the LAN). A failed
    -- programmatic Start (the boot/restart resume of the owner's Auto) now releases its clients by the rule of an owner Stop
    -- (Option A, M.release_clients: the carrying tunnel stays up); the owner's own failed Start keeps the old full release.
    -- Python: pair_auto.tick.
    local keep=canon.is_object(request_row) and request_row.request_source=='programmatic'
    local cok=pcall(function() M.cleanup(env,pending,nil,keep);pending=M.read_state(env) end)
    if not cok then pending.phase='HELD';M.save(env,pending) end
  end
  local settled=pending.phase==nil or pending.phase=='STOPPED' or pending.phase=='FAILED'
  local age=env.run.wall()-(num(request_row.time) or 0)
  if M.TRANSIENT_START[code] and settled and request_row.mode=='on' and 0<=age and age<=M.TRANSIENT_START_SECONDS then
    T.publish(env,{state='ARMED',mode='continuous-pair',proof_scope=M.MODE,reason='PAIR-WAITING-VENDOR',blockers=canon.array({code})})
    return true
  end
  if (settled or (pending.phase=='HELD' and pending.ran~=true)) and request_row.mode=='on' then
    M.fail_request(env,request_row,revision,err)
    -- HOR-1a: the Start that met the handover failed (e.g. SERVER-KEY-UNACCEPTED): the old session is HELD again at once and
    -- today's path decides (a proven primary returns); before, the handover waited out the boot window and blocked that return.
    -- Not retried: the same refusal would come again. Python: pair_auto.tick.
    if M.has_handover(pending) then pcall(M.release_handover,env,pending,M.TRANSIENT_START[code]==true) end  -- review a12-3 v033
  end
  M.publish_failure(env,err)
  -- K9: not running (after a recovery, or the owner's Stop): the outside-change hold keeps or releases its guard
  if not (request_row.mode=='on' and request_row.revision==revision) then pcall(M.outside_hold,env) end
  return true
end

------------------------------------------------------------------------------------------------------
-- best server inside a channel, stages 2 and 3 (server_pick.lua; SERVER-PICK-DESIGN-2026-11-02.ru.md). Python: pair_auto.server_*
------------------------------------------------------------------------------------------------------
-- MT3000 02.11.2026: a server change of the idle reserve made outside the pair (uci route_policy + network,
-- ifdown/ifup) was an external change for this session - PAIR-READOPTED, a 7.1 s LAN stall on the WORKING channel,
-- HELD after three in 15 min. Now this supervisor makes the change itself, inside its control lock, and re-binds its
-- own session to it (network_identity, protected route_policy digest, order, policy_hash, policy_roles,
-- selected_policy and the journal): no external code, no readopt. The monitor job only measures and writes the
-- hand-off (server_pick.CHANGE). The record state.server_change (phase APPLYING -> CONNECTING -> SETTLING, role) keeps
-- the pair waiting (reason SERVER-CHANGING, no switch decision) at most CONNECT_WAIT s for the tunnel to pass the
-- pair's own health check (DNS + HTTPS through it), else the previous server comes back the same way; then at most
-- SETTLE_WAIT s for the monitor to observe the new profile.
-- Stage 2 (role 'target'): the idle reserve while the traffic is on the primary and the pair rests.
-- Stage 3 (role 'source'): the failed primary while the traffic is on the reserve after a completed automatic switch
-- (journal COMMITTED). The open journal is re-bound too, so the normal return rules bring the traffic back to the
-- primary on its new server (the return reads the journal's source id: streaks and the fresh check follow the new id).
-- The carrying reserve is never touched. Both tunnels are bound by tunnel id (plan_source_tunnel/plan_target_tunnel).
-- A crash or power cut inside a change (any phase): M.server_resume adopts the live from, or to once verified; an
-- unverified to is restored to from unless its tunnel carries (before auto.recover compares a COMMITTED journal with
-- the live order, in the cleanup and in tick before the external-change checks). env.server_io: tests.
local function server_io(env) return env.server_io or require('server_pick').router_io(env.runtime) end
local function server_enabled(settings) return canon.is_object(settings) and (settings.server_pick=='1' or settings.server_pick==true) end

-- source interface, reserve interface, the set of interfaces bound by their tunnel id (plan_source_tunnel and
-- plan_target_tunnel, alpha27): a tunnel chosen by its profile id would lose its binding with the new server's id
function M.server_interfaces(state,settings)
  local managed=M.state_interfaces(state)
  local anchored={}
  for _,role in ipairs({'source','target'}) do
    local anchor=canon.is_object(settings) and settings['plan_'..role..'_tunnel'] or nil
    local kind,name=nil,nil
    if type(anchor)=='string' then kind,name=string.match(anchor,'^([^:]*):([^:]*)$') end
    local protocol=({wgclient='wireguard',ovpnclient='openvpn'})[name and managed[name] or '']
    if protocol~=nil and kind==protocol then anchored[role]=name end
  end
  local names={};for name in pairs(managed) do names[#names+1]=name end;table.sort(names)
  local function other(x) for _,name in ipairs(names) do if name~=x then return name end end end
  local source,target=anchored.source,anchored.target
  if source==nil and target~=nil then source=other(target) end
  if target==nil and source~=nil then target=other(source) end
  if source==nil or source==target then return nil,nil,{} end
  local set={};for _,name in pairs(anchored) do set[name]=true end
  return source,target,set
end

local function server_tunnel(pending)
  return {tunnel_id=pending.tunnel_id,protocol=pending.protocol,section=pending.section,interface=pending.interface}
end

-- this supervisor's own server change adopted by the session (server_pick.rebind); error when the live change is
-- not only the changed tunnel's (the normal checks then see an external change). The journal is written first.
-- F-27 (pair_auto.server_network_delta_only): the live network may differ from the session's identity only in the
-- selected interface's `config` naming the recorded from/to server (this supervisor's own write); anything else is
-- somebody else's edit and is never absorbed into the baseline.
function M.server_network_delta_only(env,state,rows,managed,interface,protocol)
  local S=require('server_pick')
  local n=net(env)
  local identity=state.network_identity
  if n.identity(rows,managed)==identity then return true end
  local pending=state.server_change
  if not canon.is_object(pending) then return false end
  for _,side in ipairs({'from','to'}) do
    local server=pending[side]
    local config=canon.is_object(server) and S.network_config(protocol,server.group_id,server.profile_id) or nil
    if config~=nil then
      local trial=canon.decode(canon.encode(rows))
      for _,row in ipairs(trial) do if row['.name']==interface then row.config=config end end
      if n.identity(trial,managed)==identity then return true end
    end
  end
  return false
end

function M.server_rebind(env,state,interface,protocol,role)
  local S=require('server_pick')
  local n=net(env)
  local managed=M.state_interfaces(state)
  if n.forget then n.forget() end
  if env.backend.invalidate then env.backend.invalidate() end
  local rows=n.network()
  if not M.server_network_delta_only(env,state,rows,managed,interface,protocol) then error(S.FAILED,0) end
  local config=nil
  for _,row in ipairs(rows) do if row['.name']==interface then config=row.config end end
  local profile=type(config)=='string' and ((protocol=='openvpn' and 'openvpn:' or 'wireguard:')..config) or nil
  local order,hash=env.backend.order()
  local pending=state.server_change  -- a12-71: the change of the carrying tunnel (server_first)
  local updated,journal=S.rebind(state,T.journal_read(env),order,hash,profile,role or 'target',canon.is_object(pending) and pending.first==true)
  updated.network_identity=n.identity(rows,managed)
  if canon.is_object(updated.protected) then
    -- route_policy always; wireguard after GL's update_provider_config step (server_pick.PROVIDER_SCRIPT)
    local current=nil
    for _,name in ipairs({'route_policy','wireguard'}) do
      if updated.protected[name]~=nil and (name=='route_policy' or protocol=='wireguard') then
        current=current or n.configs(managed);updated.protected[name]=current[name]
      end
    end
  end
  if journal~=nil then T.journal_write(env,journal) end
  for k in pairs(state) do state[k]=nil end
  for k,v in pairs(updated) do state[k]=v end
  M.save(env,state)
end

-- one server change of an idle tunnel (stage 1's steps) under the control lock, the session re-bound before the lock
-- is released -> server_pick.PICKED, or FAILED (a failed step, or a change the session cannot explain).
-- revision nil: a resume outside a running Auto (boot, cleanup) - refused while any Auto intent is on
-- outcome (a table, optional) gets server_pick.run_plan's changed/committed/touched and rebound (the session re-bound)
function M.server_apply(env,state,revision,tunnel,target,io_,role,outcome)
  local S=require('server_pick')
  local plan=S.switch_plan(tunnel,target,true,true,false,false,1)
  local report=type(outcome)=='table' and outcome or {}
  report.changed=false;report.committed=false;report.touched=false;report.rebound=false
  if plan.code~=nil then return S.FAILED end
  return env.run.lock(function()
    local current=M.intent(env)
    if revision==nil then
      if current.mode=='on' then refuse('CLIENT-STOP') end
    elseif ctl.revision_locked(env)~=revision or current.mode~='on' or current.revision~=revision or current.id~=state.id then refuse('CLIENT-STOP') end
    -- F-27: the route_policy sections before the write; afterwards only the tunnel's own rule may differ, and only
    -- in the server fields the plan writes (server_pick.policy_delta_only)
    -- The record's policy_before (server_start, before the first write) is the baseline of the change AND of every
    -- rollback or resume restore of it: a foreign edit that landed meanwhile fails the rollback too (pair_auto twin).
    local policy=type(env.backend.policy)=='function' and env.backend.policy or nil
    local pending=canon.is_object(state) and state.server_change or nil
    local snapshot=canon.is_object(pending) and canon.is_array(pending.policy_before) and pending.policy_before or nil
    if snapshot==nil and policy then local pok,data=pcall(policy);snapshot=pok and canon.is_object(data) and data.sections or nil end
    local done=S.run_plan(plan,io_,true)
    report.changed=done.changed;report.committed=done.committed;report.touched=done.touched
    if policy then
      if env.backend.invalidate then env.backend.invalidate() end
      local pok,data=pcall(policy);local live=pok and canon.is_object(data) and data.sections or nil
      if snapshot==nil or live==nil or not S.policy_delta_only(snapshot,live,tunnel.section) then return S.FAILED end
    end
    local ok,err=pcall(M.server_rebind,env,state,tunnel.interface,tunnel.protocol,role)
    if not ok then
      if type(err)=='string' or (is_refused(err) and err.value_error) then return S.FAILED end
      error(err,0)
    end
    report.rebound=true
    return done.code
  end,env.runtime)
end

local function server_publish(env,state,kernel)
  local S=require('server_pick')
  local roles=canon.is_object(state.policy_roles) and state.policy_roles or canon.object({})
  local verified=canon.is_object(kernel) and kernel.verified==true
  T.publish(env,{state='OBSERVING',mode='continuous-pair',proof_scope=M.MODE,reason=S.CHANGING,source=getd(roles,'source_id',NULL),
    target=getd(roles,'target_id',NULL),readiness_verified=verified,kernel_policy_verified=verified,kernel_proof=kernel or NULL,blockers=canon.array({})})
end

-- a valid hand-off of the monitor job taken when the gate allows it; true: this pass changed a server.
-- a12-60: the hand-off file holds one row per failed tunnel; the rows are tried oldest first and the first one the gate
-- allows is executed (one change per pass). A refusal of a row (CARRYING, DEFERRED, WAITING, LIMIT) is an event, once
-- per tunnel and reason per S.NOTE_EVERY s - never silent.
-- a12-65 (P7; pair_auto.server_start): down_first - only the rows whose client netifd reports stopped (asked before revive)
-- ---- a12-71 (owner 22.11.2026 21:00, the internal design notes; Python: pair_auto.server_first_step) -------------------
-- the failed server of a carrying channel is changed first: the supervisor's own server change of the carrying tunnel (the gate is armed
-- with `first`), the pair switches only when it does not restore the channel within server_first_wait s, the channel has no live
-- server left, the WAN is down or the episode already used its one attempt. The record is process memory.
M.FIRST_MIN_CONNECT=5
-- a12-71 (owner 23.11.2026; pair_auto): no ceiling on the attempts of a walk: it ends when the channel's list has no candidate left (every failed
-- server, the first one included, is skipped for REJECT_HOLD s: S.reject count=false), so it never returns to one and never loops
M.SERVER_FIRST_STATE={}
-- review LOGIC-71 (F1-F6; Python: pair_auto): the limit covers the hand-off wait, the probe, the connect window and the rollback; a change
-- that does not fit is not begun (server_start_row), a refused or failed candidate ends the episode at once, a change that did not come up
-- is NOT rolled back (the old server is dead too, the pair switches). The key of the episode is the interface; a record older than
-- 2*wait or of another session is dropped.
function M.server_first_reset(ident)
  -- a12-72e: the distrust of older probe successes (M.FIRST_DISTRUST) ends with the episode
  if ident==nil then M.SERVER_FIRST_STATE={};M.FIRST_DISTRUST={} else M.SERVER_FIRST_STATE[ident]=nil;M.FIRST_DISTRUST[ident]=nil end
end
-- F4: a failure episode used its one attempt a moment ago (the pair is about to switch: the monitor's waiting blockers do not hold it)
function M.server_first_tried(now)
  for _,r in pairs(M.SERVER_FIRST_STATE) do
    local age=now-(r.seen or 0)
    -- a12-72d (A2; Python: pair_auto.server_first_tried): an episode that has BEGUN (the walk waits for its hand-off) is an episode too
    if (r.tried==true or r.logged=='waiting') and age>=0 and age<=2*(r.wait or 10) then return true end
  end
  return false
end
-- a12-72e (A2, stand -72d 24.11 S3 step 2: ten blocked WireGuard servers walked by blind changes, 40 s each, the kept record of a failed attempt
-- refusing the next one "server-change-pending": 364 s, the LAN dead 356 s; Python: pair_auto.FIRST_DISTRUST / kept_first / first_distrusted):
-- the kept record of a failed in-channel attempt no longer refuses the next attempt of the same walk; after a failed WireGuard change of a walk a
-- probe success older than that failure no longer lets a candidate skip its probe (process memory {interface: time})
M.FIRST_DISTRUST={}
function M.kept_first(pending,interface)
  return type(pending)=='table' and pending.first==true and pending.kept==true and pending.phase=='SETTLING'
    and type(interface)=='string' and pending.interface==interface
end
function M.first_distrusted(interface,last_ok)
  local stamp=M.FIRST_DISTRUST[interface]
  if type(stamp)~='number' then return false end
  return type(last_ok)~='number' or last_ok<=stamp
end
-- F2/F3 (a dry run of the gate; Python: pair_auto.server_first_refusal): why a change of `interface` is known to be refused beforehand
function M.server_first_refusal(env,state,settings,value,interface)
  local S=require('server_pick')
  local okk,kernel=pcall(env.backend.attest_policy)
  if not okk or not canon.is_object(kernel) then return nil end
  if state.server_change~=nil and not M.kept_first(state.server_change,interface) then return 'server-change-pending' end
  local source,reserve=M.server_interfaces(state,settings)
  local cok,current=pcall(P.current_role,value)
  if not cok then current=nil end
  local c={enabled=true,phase=state.phase,journal_phase=value.phase,journal_manual=not isnone(value.manual_request_id),journal_current_role=current,
    kernel_verified=kernel.verified==true,kernel_role=kernel.role,interface=interface,source_interface=source,target_interface=reserve,
    manual_hold=state.manual_hold,pending=false,anchored=true,busy=false,left=1,first=true}
  local code=S.gate(c)
  if code==S.DEFERRED then return S.defer_reason(c) end
  if code~=nil and code~=S.WAITING then return code end
  local roles=getd(state,'policy_roles',canon.object({}))
  if T.key_unaccepted(env,roles.source_id,roles.target_id) then return 'key-not-accepted' end
  return nil
end
-- F5: a WAN-class diagnosis (suppress_switch: the channel is not to blame) neither waits nor touches the tunnel
-- a12-71 ovwalk (stand -71 O1; Python: pair_auto.reserve_failed_hold): the committed decision HOLDS on a carrying reserve that FAILED
-- (RESERVE-FAILED: a fresh negative probe; RESERVE-HEALTH-UNKNOWN: the detector called it failed, the probe is unknown; the key reason of
-- an unaccepted primary) because the primary is not ready. RESERVE-IDENTITY-UNKNOWN says nothing about a failure: only the live data-plane
-- verdict (dead_reserve) does.
M.OVWALK_RETRY=60  -- s: an episode of a held reserve that ended LAPSED is begun again after this long (committed_reserve_walk)
function M.reserve_failed_hold(decision,dead_reserve,monitor_failed)
  if type(decision)~='table' or decision.action~='HOLD' then return false end
  if decision.reserve_healthy==false then return true end
  if decision.reason=='RESERVE-IDENTITY-UNKNOWN' then return dead_reserve==true or monitor_failed==true end
  return decision.reserve_healthy==nil or decision.reserve_healthy==NULL
end
-- a12-71 ovwalk (owner 23.11.2026, golden rule; Python: pair_auto.committed_reserve_walk): the failed server of the carrying reserve is changed
-- inside its channel whatever the primary does (the walk of server_first_step was entered only from the RESTORE-PRIMARY decision = a healthy
-- primary). -> done, reason: done = the pass ends; reason = the state reason to publish instead of the decision's: PAIR-NO-LIVE-SERVER when the
-- walk of the reserve's channel ended empty AND the primary's channel has no live server either (honest, nothing is repeated)
function M.committed_reserve_walk(env,state,settings,revision,value,decision,dead_reserve,status,now)
  local CM=require('channel_model')
  local S=require('server_pick')
  local source_if,reserve_if=M.server_interfaces(state,settings)
  local restore=decision.action=='RESTORE-PRIMARY'
  local mf=false
  if decision.action=='HOLD' and decision.reason=='RESERVE-IDENTITY-UNKNOWN' and dead_reserve~=true then
    local okm,res=pcall(S.monitor_failed,server_io(env),reserve_if,now)
    mf=okm and res==true
  end
  local held=M.reserve_failed_hold(decision,dead_reserve,mf)
  if not ((restore and decision.reason=='RESERVE-FAILED-PRIMARY-VERIFIED') or held) then
    if not restore then M.server_first_reset(reserve_if) end
    return false,nil
  end
  -- F5: a WAN-class diagnosis of the reserve never waits and never touches the tunnel
  local dok,diag=pcall(function() return env.deps and env.deps.diagnose and env.deps.diagnose(status,value.target,now,settings) or {} end)
  local suppressed=dok and type(diag)=='table' and diag.suppress_switch==true
  local rec=M.SERVER_FIRST_STATE[reserve_if]
  -- Nano D1: the reserve cannot give way (the primary is not ready), so an episode that ended LAPSED is begun again after OVWALK_RETRY s
  if held and type(rec)=='table' and rec.ow_lapsed~=nil and now-rec.ow_lapsed>=M.OVWALK_RETRY then M.server_first_reset(reserve_if);rec=nil end
  if M.server_first_guarded(suppressed,env,state,settings,revision,value,value.target,reserve_if,now,held) then
    rec=M.SERVER_FIRST_STATE[reserve_if]
    if type(rec)=='table' then rec.ow_lapsed=nil end
    return true,nil
  end
  rec=M.SERVER_FIRST_STATE[reserve_if]
  if held and type(rec)=='table' and rec.ended=='LAPSED' and rec.ow_lapsed==nil then rec.ow_lapsed=now end
  if not held or suppressed or type(rec)~='table' or rec.ended~='CHANNEL' then return false,nil end
  local io_=server_io(env)
  local okr,text=pcall(io_.read,io_.runtime..'/'..S.RESULT)
  if not okr or S.first_evidence(text,source_if,now)~='dead' then return false,nil end
  if rec.none_logged~=true then
    rec.none_logged=true
    pcall(function() require('durable').log(CM.NO_LIVE_CODE..': no live server in either channel ('..tostring(reserve_if)..': no live or unverified server left; '
      ..tostring(source_if)..': every other server measured dead); Auto stays on '..tostring(value.target)..' and does not change anything again until a server answers') end)
  end
  return false,CM.NO_LIVE_CODE
end
function M.server_first_guarded(suppressed,env,state,settings,revision,value,ident,interface,now,stays)
  if suppressed==true then return false end
  return M.server_first_step(env,state,settings,revision,value,ident,interface,now,stays)
end
function M.server_first_step(env,state,settings,revision,value,ident,interface,now,stays)
  -- owner 23.11.2026: FIRST ALL servers of the protocol, only then the other protocol (Python twin: pair_auto.server_first_step)
  local CM=require('channel_model')
  local S=require('server_pick')
  if not CM.server_first_on(settings) or not server_enabled(settings) or type(interface)~='string' or interface=='' then return false end
  local wait=CM.server_first_wait(settings);local total=CM.server_first_total(settings)
  local rec=M.SERVER_FIRST_STATE[interface]
  if rec~=nil and (rec.session~=state.id or now-rec.seen>2*wait) then rec=nil end  -- F6: another session / the old failure ended
  if rec==nil then rec={since=now,tried=false,session=state.id,attempts=0,progress=now};M.SERVER_FIRST_STATE[interface]=rec end
  rec.seen=now;rec.wait=wait;rec.ended=nil  -- ovwalk: 'ended' = the verdict of THIS pass only
  rec.passes=(rec.passes or 0)+1  -- a12-72c (E3): the lapse line says how many passes the walk had
  local io_=server_io(env)
  local okr,text=pcall(io_.read,io_.runtime..'/'..S.RESULT)
  local okw,wan=pcall(S.wan_ok,io_)
  if not okw then wan=nil end
  local okh,htext=pcall(io_.read,io_.runtime..'/'..S.CHANGE)
  local hand=S.hand_rows(okh and htext or nil)
  local okt,record=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..S.STATE) or '{}') end)
  if not okt or not canon.is_object(record) then record=canon.object({}) end
  -- a12-72d (A3; Python: pair_auto.server_first_step): a row of the monitor whose `from` is not the server the tunnel has NOW can never be claimed
  -- (stand -72c 24.11 S1 step 3: "hand-off in the file: yes" + "the hand-off row was not claimed" for 25 s, then the pair left for OpenVPN with live
  -- WireGuard servers). It is no hand-off: the walk builds its own from the last round and replaces the row
  local have_hand,stale=false,0
  for _,r in ipairs(hand) do
    if r.interface==interface then
      local taken=S.taken_for(record,r.tunnel_id)
      local stamp=type(r.time)~='boolean' and num(r.time) or nil
      if not (taken and finite(taken) and stamp and finite(stamp) and stamp<=taken) then
        if S.stale_row(io_,r,now) then stale=stale+1 else have_hand=true end
      end
    end
  end
  local round_time=nil
  local okd,decoded=pcall(function() return canon.decode(okr and text or 'null') end)
  if okd and canon.is_object(decoded) and type(decoded.time)~='boolean' then round_time=num(decoded.time) end
  local refusal=M.server_first_refusal(env,state,settings,value,interface)
  local evidence=S.first_evidence(okr and text or nil,interface,now)
  -- a12-72c (E3; Python: pair_auto.server_first_step): what this pass saw, in the lapse line
  -- a12-72d (A1, stand -72c 24.11): the router's Lua raises on string.format('%d', <fractional>) (round times and the clock are fractional): whole seconds by floor + %.0f
  local diag={'round '..((round_time~=nil and finite(round_time)) and string.format('%.0f s old',math.floor(now-round_time)) or 'missing'),
    'wan '..(wan==false and 'down' or wan and 'up' or 'unknown')}
  if stale>0 then diag[#diag+1]=string.format('%.0f',stale)..' stale hand-off row'..(stale==1 and '' or 's')..' ignored (its server is not the one the tunnel has now)' end
  if refusal==nil and not have_hand and wan~=false then
    -- the next candidate of the channel, built here from the last round: the walk does not wait for a new round of the monitor
    -- a12-72e (A5; Python: pair_auto.server_first_step): `since` - a server that failed in THIS episode is never taken again; an older failure is re-verified
    local nxt=S.first_next(io_,interface,now,CM.server_first_fresh(settings),S.order_name(settings.server_order),rec.since)
    diag[#diag+1]='first_next known '..(nxt.known and 'yes' or 'no')..', '..string.format('%.0f',nxt.candidates)..' candidates'..((nxt.recheck or 0)>0 and (' ('..string.format('%.0f',nxt.recheck)..' to re-verify)') or '')..', hand-off '..(nxt.hand~=nil and 'yes' or 'no')
    if nxt.refusal then refusal=nxt.refusal
    elseif nxt.hand~=nil then
      local okp,put=pcall(S.hand_put,io_,nxt.hand.tunnel_id,nxt.hand,now)
      have_hand=okp and put==true
      if not have_hand then diag[#diag+1]='hand-off not written' end
    elseif nxt.known then evidence='dead' end  -- no live or unverified server is left: the channel failed as a whole
  elseif refusal then diag[#diag+1]='refused beforehand: '..tostring(refusal) end
  local proof=have_hand or (round_time~=nil and finite(round_time) and round_time>=rec.since)
  local ctx={on=true,wan_ok=wan,evidence=evidence,elapsed=now-rec.since,proof=proof==true,refusal=refusal}
  if total>0 then ctx.wait=total end
  local verdict=CM.server_first_decide(ctx)
  local why={LAPSED=(proof and total>0 and now-rec.since>=total) and ('the total limit of '..total..' s is over') or ('no hand-off of the monitor within '..CM.FIRST_HANDOFF_WAIT..' s'),
    CHANNEL='no live or unverified server left in the channel',WAN='no uplink'}
  if refusal then why.LAPSED='the change is refused: '..tostring(refusal) end
  local outcome={}
  if verdict=='WAIT' then
    -- a12-71 pairret (Python: pair_auto.server_first_step): the window of ONE attempt counts from the moment the attempt begins
    local lag=env.run.wall()-now
    local deadline=now+wait+((lag>=0 and lag<=wait) and lag or 0)
    if total>0 then deadline=math.min(deadline,rec.since+total) end
    if M.server_start(env,state,settings,revision,value,false,interface,deadline,outcome) then
      rec.tried=true;rec.attempts=rec.attempts+1;rec.progress=now
      if rec.logged~='started' then
        rec.logged='started'
        pcall(function() require('durable').log(CM.SERVER_FIRST_LOG..': '..tostring(ident)..' failed on its server; the servers of the channel are tried first (one attempt up to '..wait..' s), the pair does not switch') end)
      end
      return true
    end
    if outcome.refusal then verdict='LAPSED';why.LAPSED='the change is refused: '..tostring(outcome.refusal)
    elseif outcome.lapsed then verdict='LAPSED';why.LAPSED='no time left for one attempt within '..wait..' s'
    elseif outcome.failed then
      -- this candidate did not answer a probe: the next one (the hand-off row is taken, first_next skips the rejected server)
      rec.attempts=rec.attempts+1;rec.progress=now
      return true
    end
  end
  if verdict=='WAIT' and now-rec.progress>=wait then
    verdict='LAPSED';why.LAPSED='no change could be started within '..wait..' s ('..rec.passes..' passes, hand-off in the file: '..(have_hand and 'yes' or 'no')..')'
  end
  if verdict=='WAIT' then
    if rec.logged==nil then
      rec.logged='waiting'
      pcall(function() require('durable').log(CM.SERVER_FIRST_LOG..': '..tostring(ident)..' failed on its server; waiting up to '..CM.FIRST_HANDOFF_WAIT..' s for a live server of the same channel before the pair switches') end)
    end
    local roles=getd(state,'policy_roles',canon.object({}))
    T.publish(env,{state='OBSERVING',mode='continuous-pair',proof_scope=M.MODE,reason=CM.SERVER_FIRST_CODE,blockers=canon.array({}),
      source=getd(roles,'source_id',NULL),target=getd(roles,'target_id',NULL)})
    return true
  end
  if verdict=='LAPSED' or verdict=='CHANNEL' or verdict=='WAN' then rec.ended=verdict end  -- ovwalk: what ended the walk (committed_reserve_walk names an empty channel)
  if (verdict=='LAPSED' or verdict=='CHANNEL' or verdict=='WAN') and rec.logged~='ended' then
    rec.logged='ended';rec.tried=true
    local saw=''
    if verdict=='LAPSED' then  -- a12-72c (E3; Python: pair_auto.server_first_step)
      if outcome.silent then diag[#diag+1]=outcome.silent end
      saw=' [saw: '..table.concat(diag,'; ')..']'
    end
    pcall(function() require('durable').log(CM.SERVER_FIRST_LOG..': '..tostring(ident)..' - '..(stays==true and 'the walk of the channel ends, the pair stays on it' or 'the pair switches')..' ('..why[verdict]..')'..saw) end)
  end
  return false
end

-- a12-71 (E3; Python: pair_auto.gap_broken): waiting blockers never starve a COMMITTED decision: the live data-plane verdict says the
-- carrying reserve is dead, or the run of such passes is GAP_STARVE_SECONDS old. One log line per run (PAIR-GAP-BROKEN).
-- a12-71 (E3; Nano review p71c; Python: pair_auto.reserve_dead): channel_model.plane_dead_target with the same two conditions as plane_failed:
-- no WAN outage (server_pick.wan_ok) and a fresh failed full probe of the reserve in the monitor's samples (given, else status.json)
function M.reserve_dead(env,settings,value,now,samples)
  local CM=require('channel_model')
  if not CM.plane_on(settings) or type(value)~='table' then return false end
  local ok,res=pcall(function()
    if samples==nil then
      local st=ctl.read_json_safe(env.run,env.runtime..'/status.json',canon.object({}))
      samples=canon.is_object(st) and getd(st,'samples',canon.array({})) or canon.array({})
    end
    local okw,wan=pcall(function() return require('server_pick').wan_ok(server_io(env)) end)
    if not okw then wan=nil end
    return CM.plane_dead_target(ctl.read_json_safe(env.run,env.runtime..'/'..CM.PLANE_NAME,canon.object({})),value.target,settings,now,value.source,
      samples,M.valid_for(settings),nil,env,wan)
  end)
  return ok and res==true
end
M.GAP_STARVE={}
-- a12-72e (A4, stand -72d 24.11 09:08 S1 step 1 a minute after a Start; Python: pair_auto.early_walk): with blockers that only WAIT for GL (the
-- reserve still connecting, GL's worker busy), a primary the kernel proves carrying and the owner's failure rule met for it, the walk of the
-- primary's channel runs at once (its own gate, probe and limits). true = the walk took the pass; false = the old path
function M.early_walk(env,state,settings,revision,value,status,blockers,selection,kernel)
  if type(blockers)~='table' or #blockers==0 then return false end
  for _,code in ipairs(blockers) do if not M.GAP_WAIT_BLOCKERS[code] then return false end end
  if type(kernel)~='table' or kernel.verified~=true or kernel.role~='source' or not isnone(state.manual_hold) then return false end
  if type(selection)~='table' or type(selection.source)~='table' or type(selection.target)~='table' then return false end
  local source_id=selection.source.id
  if type(source_id)~='string' or source_id=='' then return false end
  local CM=require('channel_model')
  local now=env.run.wall()
  local ok,rule,diagnosis,unstable=pcall(function()
    local recovery=M.recovery_normalized(settings)
    local samples=getd(status,'samples',canon.array({}))
    local u=M.source_unstable(selection)
    local beat=CM.heartbeat_k(settings)~=nil and ctl.read_json_safe(env.run,env.runtime..'/'..CM.WAKE_NAME,canon.object({})) or nil
    local plane=CM.plane_on(settings) and ctl.read_json_safe(env.run,env.runtime..'/'..CM.PLANE_NAME,canon.object({})) or nil
    local r=u and 'unstable' or CM.leave_rule(samples,source_id,recovery.failures,now,M.valid_for(settings),settings,selection.source,env,selection.target.id,beat,plane)
    if r==nil then return nil,nil,u end
    local d=env.deps and env.deps.diagnose and env.deps.diagnose(status,source_id,now,settings) or {}
    return r,d,u
  end)
  if not ok or rule==nil then return false end  -- not known: the old path decides
  local suppressed=type(diagnosis)=='table' and diagnosis.suppress_switch==true and not unstable
  local source_if=M.server_interfaces(state,settings)
  return M.server_first_guarded(suppressed,env,state,settings,revision,value,source_id,source_if,now)==true
end
-- a12-71 pairret (Python: pair_auto.waived_blockers): the blockers of an idle pass only WAIT for GL (GAP_WAIT_BLOCKERS) and have for gap_starve s (or a
-- failure episode used its attempt), and the diagnostic still built a complete selection: the pass decides on the monitor's data like any other
function M.waived_blockers(env,settings,value,blockers,selection)
  if type(selection)~='table' or isnone(selection.vendor_identity) or isnone(selection.coordination) then return false end
  return M.gap_broken(env,settings,value,blockers,nil,M.server_first_tried(env.run.wall()))
end
function M.gap_broken(env,settings,value,blockers,now,episode)
  local CM=require('channel_model')
  if #blockers==0 then M.GAP_STARVE={};return false end
  for _,code in ipairs(blockers) do if not M.GAP_WAIT_BLOCKERS[code] then M.GAP_STARVE={};return false end end
  now=now or env.run.wall()
  if M.GAP_STARVE.since==nil then M.GAP_STARVE.since=now end
  local dead=M.reserve_dead(env,settings,value,now)
  if not dead and episode~=true and now-M.GAP_STARVE.since<CM.gap_starve_seconds(settings) then return false end  -- F8: option gap_starve; F4: episode
  if M.GAP_STARVE.logged~=true then
    M.GAP_STARVE.logged=true
    pcall(function() require('durable').log(CM.GAP_STARVE_CODE..': '..table.concat(blockers,',')..'; the waiting blockers no longer hold the decision ('
      ..(dead and ('the data-plane verdict: the carrying reserve '..tostring(value.target)..' carries nothing') or (episode==true and 'the server change of this failure is over, the pair switches' or ('no change in '..CM.gap_starve_seconds(settings)..' s')))..')') end)
  end
  return true
end

function M.server_start(env,state,settings,revision,value,down_first,first,first_deadline,outcome,kernel)
  local S=require('server_pick')
  if not server_enabled(settings) then return false end
  local io_=server_io(env)
  local okr,text=pcall(io_.read,io_.runtime..'/'..S.CHANGE)
  local rows=S.hand_rows(okr and text or nil)
  if down_first then
    local n=net(env);local kept={}
    for _,r in ipairs(rows) do if type(r.interface)=='string' and n.client_down(r.interface) then kept[#kept+1]=r end end
    rows=kept
  end
  if first~=nil then  -- a12-71 (pair_auto.server_start): only the armed carrying tunnel
    local kept={}
    for _,r in ipairs(rows) do if r.interface==first then kept[#kept+1]=r end end
    rows=kept
  end
  if #rows==0 then return false end
  local now=env.run.wall()
  local okh,record=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..S.STATE) or '{}') end)
  if not okh or not canon.is_object(record) then record=canon.object({}) end
  local ctx={first=first,first_deadline=first_deadline,outcome=outcome,kernel=kernel}
  for i,row in ipairs(rows) do
    if i>1 then  -- Nano a12-67 o2 X2 (pair_auto.py): an owner Stop / new revision during the previous row's connect test ends the pass
      local cur=M.intent(env)
      if ctl.revision_locked(env)~=revision or cur.mode~='on' or cur.revision~=revision then return false end
    end
    if M.server_start_row(env,state,settings,revision,value,row,io_,record,now,ctx) then return true end
  end
  return false
end

-- a12-72c (E3; Python: pair_auto._silent): a hand-off row of the failure walk that ended without a change and without an event; the reason goes to the
-- lapse line (ctx.outcome.silent, the first one of the pass). Always false.
function M.silent(ctx,why)
  if type(ctx)=='table' and type(ctx.outcome)=='table' and ctx.first~=nil and ctx.outcome.silent==nil then ctx.outcome.silent=why end
  return false
end
function M.server_start_row(env,state,settings,revision,value,row,io_,record,now,ctx)
  local S=require('server_pick')
  local history=canon.is_object(record.changes) and record.changes or canon.object({})
  local taken=S.taken_for(record,row.tunnel_id)
  local stamp=canon.is_object(row) and type(row.time)~='boolean' and num(row.time) or nil
  if taken and finite(taken) and stamp and stamp<=taken then return M.silent(ctx,'hand-off already taken') end  -- taken once
  local claimed=S.claim(io_,row,now)
  if claimed==nil then return M.silent(ctx,'the hand-off row was not claimed (tunnel not found or not claimable)') end
  local tunnel=claimed.tunnel
  local source,reserve,anchors=M.server_interfaces(state,settings)
  if ctx.kernel==nil then ctx.kernel=env.backend.attest_policy() end
  local kernel=ctx.kernel
  local left=S.changes_left(history,tunnel.tunnel_id,now)
  local cok,current=pcall(P.current_role,value)  -- a12-65: the journal's current role (route evidence, not the phase name)
  if not cok then current=nil end
  local gate={enabled=true,phase=state.phase,journal_phase=value.phase,journal_manual=not isnone(value.manual_request_id),journal_current_role=current,
    kernel_verified=canon.is_object(kernel) and kernel.verified==true,kernel_role=canon.is_object(kernel) and kernel.role or nil,interface=tunnel.interface,
    source_interface=source,target_interface=reserve,manual_hold=state.manual_hold,
    -- a12-72e (A2; Python: pair_auto._server_start_row): the kept record of the walk's own failed attempt of this tunnel does not hold its next attempt
    pending=state.server_change~=nil and not (ctx.first~=nil and ctx.first==tunnel.interface and M.kept_first(state.server_change,tunnel.interface)),
    anchored=anchors[tunnel.interface]==true,
    busy=S.vendor_busy(tunnel.tunnel_id,io_),left=left,first=ctx.first~=nil and ctx.first==tunnel.interface,
    fail=S.failed_server(io_,tunnel.interface,now)}  -- a12-71 (LOGIC-71); fail: the hand-off answers a failed server (owner 23.11.2026): no hourly limit
  local code=S.gate(gate)
  local role=S.role_of(gate)
  local why=code==S.DEFERRED and S.defer_reason(gate) or nil
  if code==nil then
    -- a server change waits for the owner's word on a key of either channel (attest_policy used to refuse it as a blocker)
    local roles=getd(state,'policy_roles',canon.object({}))
    if T.key_unaccepted(env,roles.source_id,roles.target_id) then code=S.DEFERRED;why='key-not-accepted' end
  end
  if code==nil then
    -- stage 2: the live order is the session's; stage 3: the COMMITTED journal's, with the session's context
    local lo,lh=env.backend.order()
    -- a12-65: a COMMITTED return keeps the session order its own: the pair's session check decides
    -- a12-68 (OVPN-FAST-FIX F1; pair_auto.server_start_row): the reserve uses the primary's session check - at rest (no journal /
    -- ROLLED-BACK) the two pair rules may stand swapped (RESERVE-ALREADY-FIRST, the dead reserve lets the kernel fall through)
    local same_target
    if isnone(value.phase) or value.phase=='ROLLED-BACK' then same_target=P.rest_order_matches(state,value,lo,lh)==true
    else same_target=P.state_order_matches(state,value,lo,lh)==true end
    if role=='target' and not same_target then code=S.DEFERRED;why='order-differs-from-session (reserve change)' end
    -- a12-64 (F6a): an idle source at rest (no journal, the traffic held on the reserve) may stand with the two pair rules swapped
    if role=='source' then
      local rest=isnone(value.phase) or value.phase=='ROLLED-BACK'  -- a12-65 (P1): a closed journal at rest too
      local same
      if rest then same=P.rest_order_matches(state,value,lo,lh) else same=P.state_order_matches(state,value,lo,lh) end
      if not same then code=S.DEFERRED;why='order-differs-from-session (primary change)' end
    end
  end
  -- a12-70 (pair_auto.server_start_row): no new OpenVPN session while the account session limit is suspected
  if code==nil and tunnel.protocol=='openvpn' and S.account_blocked(io_,now)~=nil then code=S.DEFERRED;why='account-session-limit-suspected' end
  if code~=nil then
    if gate.first==true and type(ctx.outcome)=='table' and (code==S.DEFERRED or code==S.LIMIT) then ctx.outcome.refusal=why or code end  -- F2: nothing to wait for
    if S.EVENT_CODES[code] then S.event(io_,code,tunnel,now,nil,row.time)
    elseif S.NOTE_CODES[code] then S.note(io_,code,tunnel,now,row.time,why) end
    return false
  end
  local change=S.project_change(canon.object({time=now,from=row.from,to=row.to,from_ms=getd(row,'from_ms',NULL),to_ms=getd(row,'to_ms',NULL),
    from_location=getd(row,'from_location',NULL),to_location=getd(row,'to_location',NULL)}))
  if change==false then change=canon.object({time=now,from=row.from,to=row.to,from_ms=NULL,to_ms=NULL,from_location=NULL,to_location=NULL}) end
  local goal=claimed.target
  local target=canon.object({group_id=goal.group_id,profile_id=goal.profile_id,id=S.profile_id(tunnel.protocol,goal.group_id,goal.profile_id)})
  local previous=canon.object({group_id=claimed.previous.group_id,profile_id=claimed.previous.profile_id})
  local pending=canon.object({tunnel_id=tunnel.tunnel_id,protocol=tunnel.protocol,section=tunnel.section,interface=tunnel.interface,phase='APPLYING',role=role,
    from=previous,to=target,started=canon.float(now),deadline=canon.float(now+S.CONNECT_WAIT),request=row.time,change=change})
  local fail=gate.first==true or gate.fail==true  -- a12-71: this change answers a failed server (never counted, never exhausting)
  if fail then
    pending.fail=true
    -- the server that failed is not tried again in this walk (the 30 min skip of a failed server): the walk cannot loop back to it
    S.reject(io_,tunnel.tunnel_id,row.from,now,false)
  end
  if gate.first==true then  -- a12-71: the in-channel attempt is bounded by the owner's limit (server_first_wait), not by CONNECT_WAIT
    pending.first=true;pending.deadline=canon.float(math.max(now+M.FIRST_MIN_CONNECT,ctx.first_deadline or 0))
  end
  -- a12-66 (SRV-NOHS; pair_auto.server_start_row): a WireGuard candidate must answer a probe handshake first; no answer ->
  -- nothing written, the candidate rejected (the next pass picks another one), no pass held
  -- a12-67: OpenVPN gets a connect test; 'wait' (host tested < 60 s ago): no verdict, the row dropped without a rejection
  local probe_skip=false
  if gate.first==true then
    -- F1 (review LOGIC-71): the limit covers the probe, the connect window and the pair switch: a change that does not fit is not begun
    -- owner 23.11.2026 (pair_auto._server_start_row): a candidate with a FRESH success (server_first_fresh_s, default 300 s; the background check
    -- keeps it fresh) is changed to without a probe; OpenVPN has no session probe since a12-69 (its local pre-check always runs), the fresh
    -- success only shortens the time the limit must keep for it
    local fresh_known=require('server_health').fresh_ok(io_,tunnel.tunnel_id,row.to,now,require('channel_model').server_first_fresh(settings))==true
    -- a12-72e (A2; Python: pair_auto._server_start_row): a proof older than the last blind failure of this walk is stale: the candidate is probed
    if fresh_known and M.first_distrusted(tunnel.interface,require('server_health').last_ok(io_,tunnel.tunnel_id,row.to)) then fresh_known=false end
    probe_skip=tunnel.protocol=='wireguard' and fresh_known
    local need=M.FIRST_MIN_CONNECT+(fresh_known and 0 or S.probe_bound(tunnel.protocol))
    local left_s=(ctx.first_deadline or 0)-env.run.wall()
    if left_s<need then
      if type(ctx.outcome)=='table' then ctx.outcome.lapsed=true end
      S.record(io_,tunnel.tunnel_id,now,nil,false,row.time)  -- the hand-off is acted on once
      if io_.log then pcall(io_.log,require('channel_model').SERVER_FIRST_LOG..': tunnel '..tostring(tunnel.tunnel_id)..': '..string.format('%.1f',math.max(left_s,0))..' s left of the limit, a change needs '..need..' s: not begun, the pair switches') end
      return false
    end
  end
  local ob,obh=env.backend.order()
  local probe_t0=env.run.wall()
  -- a12-70 (pair_auto.server_start_row): no WireGuard probe session at the account budget limit
  local verdict,detail
  if tunnel.protocol=='wireguard' and (probe_skip or S.budget_full(S.budget_for(io_,tunnel.tunnel_id))) then
    verdict,detail=nil,''
    if io_.log and not probe_skip then pcall(io_.log,S.BUDGET_FULL..': tunnel '..tostring(tunnel.tunnel_id)..': '..S.TEXT[S.BUDGET_FULL]) end
    -- a12-71 (Nano a1270 X2; pair_auto.server_start_row): no probe session, no SRV-NOHS protection: only a server that answered a probe
    -- handshake lately may be changed to, else the change waits for a free session
    if not require('server_health').fresh_ok(io_,tunnel.tunnel_id,row.to,now) then
      S.note(io_,S.DEFERRED,tunnel,now,row.time,S.BUDGET_DEFER)
      return M.silent(ctx,'no probe session free and the server not proven ('..tostring(row.to)..')')
    end
  else verdict,detail=S.probe_full(io_,tunnel,target) end
  -- a12-70 (T4; pair_auto.server_start_row): a failed probe before the clock sync is no evidence
  -- a12-70 (Nano X1; pair_auto.server_start_row): no uplink -> the probe is no evidence
  if verdict~=nil and S.PROBE_NO_EVIDENCE[verdict] and not S.wan_ok(io_) then
    if io_.log then pcall(io_.log,'WAN-001: no uplink with the default route: the probe of tunnel '..tostring(tunnel.tunnel_id)..' is no evidence') end
    return M.silent(ctx,'no uplink: the probe is no evidence')
  end
  if verdict~=nil and S.PROBE_NO_EVIDENCE[verdict] and not S.clock_ok(io_) then
    S.event(io_,S.CLOCK_UNSYNCED,tunnel,now,change,row.time,S.probe_note(verdict,tunnel.protocol,detail))
    pcall(S.clock_hold,io_,tunnel.tunnel_id,row.to,now)  -- a12-71 (Nano ac50b097 X1): not re-probed for CLOCK_HOLD s
    return M.silent(ctx,'the clock is not synced: the probe is no evidence')
  end
  pcall(function() require('server_health').note_probe(io_,tunnel,row.to,verdict,now,detail) end)  -- a12-67 (dead servers + SRV-NOHS): the verdict is the evidence of the probed server, never raises
  if verdict=='wait' then return M.silent(ctx,'the host of '..tostring(row.to)..' was probed less than 60 s ago: no verdict yet') end
  if S.PROBE_REJECT[verdict] then
    S.event(io_,S.probe_code(verdict,tunnel.protocol),tunnel,now,change,row.time,S.probe_note(verdict,tunnel.protocol,detail))
    M.server_reject(io_,pending,now)
    if gate.first==true then  -- F1: the candidate is dead - the hand-off is taken, the episode ends, the pair switches at once
      if type(ctx.outcome)=='table' then ctx.outcome.failed=true end
      S.record(io_,tunnel.tunnel_id,now,nil,false,row.time)
    end
    return false
  end
  if verdict=='ok' and tunnel.protocol=='wireguard' then S.account_clear(io_) end  -- a12-71 (Nano a1270 X4): a probe session was accepted
  -- Nano a12-66 X2/X4 (pair_auto.py): the policy baseline below is taken AFTER the probe, and an owner Stop / new Auto
  -- revision that landed during it drops this row before anything is saved
  if verdict~=nil then
    local cur=M.intent(env)
    if ctl.revision_locked(env)~=revision or cur.mode~='on' or cur.revision~=revision then return false end
    -- Nano a12-66 r2 X1 (pair_auto.py): the GL switch lock and the live order are asked again too
    if S.vendor_busy(tunnel.tunnel_id,io_) then return false end
    local oa,oah=env.backend.order()
    if not same_list(oa,ob) or oah~=obh then return false end
    -- Nano a12-67 o2 D4 (pair_auto.py): the connect window starts after the probe
    local fresh=now+math.max(0,env.run.wall()-probe_t0);pending.started=canon.float(fresh);pending.deadline=canon.float(fresh+S.CONNECT_WAIT)
    if pending.first==true then pending.deadline=canon.float(math.max(fresh+M.FIRST_MIN_CONNECT,ctx.first_deadline or 0)) end
  end
  -- F-27: the route_policy sections before the first write, the baseline of the change and of its rollback/resume
  if type(env.backend.policy)=='function' then
    local pok,data=pcall(env.backend.policy)
    if pok and canon.is_object(data) and canon.is_array(data.sections) then pending.policy_before=canon.decode(canon.encode(data.sections)) end
  end
  state.server_change=pending;M.save(env,state)  -- before the first write: a crash in between is seen by M.server_resume
  S.record(io_,tunnel.tunnel_id,now,nil,not fail,row.time)  -- every change to a better server counts for the hourly limit (a failed server's replacement never); taken once
  local function with(fields) local out=canon.decode(canon.encode(pending));for k,v in pairs(fields) do out[k]=v end;return out end
  local first={}
  if M.server_apply(env,state,revision,tunnel,target,io_,role,first)==S.PICKED then
    state.server_change=with({phase='CONNECTING'})
  elseif first.changed==false then
    -- nothing was written (the first uci step failed): nothing to roll back, no change to wait for
    S.event(io_,S.FAILED,tunnel,now,change,row.time,S.NOT_CHANGED)
    state.server_change=nil;M.save(env,state)
    return false
  else
    local back={}
    local undone=M.server_apply(env,state,revision,tunnel,previous,io_,role,back)==S.PICKED
    S.event(io_,S.FAILED,tunnel,now,change,row.time,S.rollback_note(undone,first,back))
    M.server_reject(io_,pending,now)  -- a12-65 (P3)
    state.server_change=with({phase='SETTLING',deadline=canon.float(now+S.SETTLE_WAIT),rolled_back=true})
  end
  M.save(env,state)
  server_publish(env,state,kernel)
  return true
end

-- stage 3: once the monitor observes the new primary profile, the open COMMITTED journal records its vendor identity
-- (vendor_profiles.source, vendor_identity) the way the switch records it (pair_auto.server_settled); true: updated
-- Finding 7: a vendor rebuild of the reserve proven by committed_recovery_decision (rebind). The open journal records the
-- live generations and vendor_identity the way the switch records them, so forward_resume, channel_path and a later
-- rollback compare the live profiles. Both roles: the vendor rebuilds the primary as well (the incident did) and
-- vendor_identity covers both. Fresh diagnostic with no blocker, the same stable identity for both roles, under the
-- control lock against a Stop. settled: a manual primary hold, its journal may be ROLLED-BACK. True when the journal was
-- updated. Python: pair_auto.reserve_rebound.
function M.reserve_rebound(env,revision,settled)
  local identity=require('identity')
  local blockers,selection=env.backend.diagnostic()
  if #blockers>0 or not canon.is_object(selection) then return false end
  local live={source=identity.profile_identity(selection.source),target=identity.profile_identity(selection.target)}
  local vid=selection.vendor_identity
  if live.source==nil or live.target==nil or not ctl.hex(vid,64) then return false end
  local done=env.run.lock(function()
    T.require_control_revision(env,revision)
    local value=T.journal_read(env)
    local proofs=value.vendor_profiles
    local open=value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE' or (settled==true and value.phase=='ROLLED-BACK')
    if not open or not canon.is_object(proofs) then return false end
    local same=getd(value,'vendor_identity',nil)==vid
    for _,role in ipairs({'source','target'}) do
      local proof=getd(proofs,role,nil)
      if not canon.is_object(proof) then return false end
      for _,key in ipairs(T.RESERVE_STABLE) do if canon.encode(getd(live[role],key,NULL))~=canon.encode(getd(proof,key,NULL)) then return false end end
      same=same and canon.encode(live[role])==canon.encode(proof)
    end
    if same then return false end
    local updated=canon.decode(canon.encode(value))
    updated.vendor_profiles.source=live.source;updated.vendor_profiles.target=live.target;updated.vendor_identity=vid
    T.journal_write(env,updated)
    return true
  end,env.runtime)
  if done then pcall(function() require('durable').log('PAIR-RESERVE-REBOUND: the vendor rebuilt '..tostring(live.target.id)..'; the journal follows its new generation') end) end
  return done
end

function M.server_settled(env,selection)
  local identity=require('identity')
  local ok,value=pcall(T.journal_read,env)
  if not ok then return false end
  local proofs=value.vendor_profiles
  if value.phase~='COMMITTED' or not canon.is_object(proofs) or not canon.is_object(selection) then return false end
  local source=identity.profile_identity(selection.source)
  local target=identity.profile_identity(selection.target)
  if source==nil or source.id~=value.source or target==nil or canon.encode(target)~=canon.encode(getd(proofs,'target',NULL)) then return false end
  local vid=selection.vendor_identity
  if not ctl.hex(vid,64) then vid=getd(value,'vendor_identity',nil) end
  if canon.encode(getd(proofs,'source',NULL))==canon.encode(source) and getd(value,'vendor_identity',nil)==vid then return false end
  local updated=canon.decode(canon.encode(value))
  updated.vendor_profiles.source=source
  if vid~=nil then updated.vendor_identity=vid end
  T.journal_write(env,updated)
  return true
end

-- at a resume: true unless the kernel proves the traffic on the other tunnel (an unknown route is carrying)
local function server_carrying(env,pending)
  local ok,kernel=pcall(env.backend.attest_policy)
  local role=getd(pending,'role','target')
  return not (ok and canon.is_object(kernel) and kernel.verified==true and (kernel.role=='source' or kernel.role=='target') and kernel.role~=role)
end

-- a server change record a crash, a power cut or a rollback that raised left behind (any phase): the live server of
-- the tunnel (route_policy and network both) is adopted (M.server_rebind) when it is the recorded from, or to after its
-- CONNECTING check passed (verified). An unverified to is restored to from (M.server_apply, as a timeout rollback;
-- revision nil outside a running Auto) unless its tunnel now carries the traffic (then adopted and logged); a failed
-- restore adopts what is live. Anything else is left to the normal checks (an external change). The record is
-- removed either way. Never raises; true when re-bound.
function M.server_resume(env,state,revision)
  local S=require('server_pick')
  local pending=canon.is_object(state) and state.server_change or nil
  if pending==nil then return false end
  local adopted,note=nil,''
  pcall(function()
    local io_=server_io(env);local tunnel=server_tunnel(pending);local role=getd(pending,'role','target')
    local function live_side()
      local group,profile=S.live_server(io_,tunnel)
      local config=nil
      for _,row in ipairs(net(env).network()) do if row['.name']==tunnel.interface then config=row.config end end
      for _,side in ipairs({'to','from'}) do
        local server=pending[side]
        if canon.is_object(server) and group~=nil and group==server.group_id and profile==server.profile_id
           and config==S.network_config(tunnel.protocol,server.group_id,server.profile_id) then return side end
      end
      return nil
    end
    local side=live_side()
    if side=='to' and pending.verified~=true then
      if not canon.is_object(pending.from) or server_carrying(env,pending) then note=' (not verified; its tunnel carries the traffic)'
      else
        local ok,code=pcall(M.server_apply,env,state,revision,tunnel,pending.from,io_,role)
        if ok and code==S.PICKED then adopted,side,note='from',nil,' (the new one was not verified: restored)'
        else side,note=live_side(),' (the unverified new one could not be restored)' end
      end
    end
    if side~=nil then
      M.server_rebind(env,state,tunnel.interface,tunnel.protocol,role)
      adopted=side
    end
  end)
  pcall(function() state.server_change=nil;M.save(env,state) end)
  pcall(function() require('durable').log('SERVER-PICK-RESUMED: '..(adopted and ('adopted the recorded '..adopted..' server'..note) or ('not explainable; the normal checks decide'..note))) end)
  return adopted~=nil
end

-- the supervisor start (auto.recover, before it compares a COMMITTED journal with the live order)
function M.server_resume_boot(env)
  local ok,state=pcall(M.read_state,env)
  if not ok or not canon.is_object(state) or state.server_change==nil then return false end
  boot_step(env,'server change resume')
  return M.server_resume(env,state)
end

-- while this supervisor's own server change is pending: true = this pass waited (no other decision)
function M.server_pending(env,state,settings,revision)
  local S=require('server_pick')
  local pending=state.server_change
  if pending==nil then return false end
  local now=env.run.wall()
  if canon.is_object(pending) and pending.phase=='APPLYING' then
    M.server_resume(env,state,revision)  -- a crash inside the change (the supervisor restarted mid-way)
    return false
  end
  local started,deadline=canon.is_object(pending) and num(pending.started) or nil,canon.is_object(pending) and num(pending.deadline) or nil
  local role=canon.is_object(pending) and getd(pending,'role','target') or nil
  if not canon.is_object(pending) or (pending.phase~='CONNECTING' and pending.phase~='SETTLING') or type(pending.started)=='boolean' or type(pending.deadline)=='boolean'
     or not started or not finite(started) or not deadline or not finite(deadline) or not canon.is_object(pending.to) or not canon.is_object(pending.from)
     or (role~='source' and role~='target') then
    state.server_change=nil;M.save(env,state)  -- a damaged record: the normal checks decide
    return false
  end
  local io_=server_io(env);local tunnel=server_tunnel(pending)
  local within=started<=now and now<deadline
  local function with(fields) local out=canon.decode(canon.encode(pending));for k,v in pairs(fields) do out[k]=v end;return out end
  if pending.phase=='CONNECTING' then
    if env.backend.health(pending.to.id)==true then
      M.server_health_note(io_,pending,now,true)  -- a12-66 (dead servers): the new server works
      S.record(io_,pending.tunnel_id,now,getd(pending,'change',nil),false)
      S.event(io_,S.PICKED,tunnel,now,getd(pending,'change',nil),getd(pending,'request',nil))
      state.server_change=with({phase='SETTLING',deadline=canon.float(now+S.SETTLE_WAIT),verified=true});M.save(env,state)  -- a resume keeps to
    elseif not within and M.server_first_extend(env,state,pending,settings,io_,now) then
      -- a12-71 pairret (pair_auto.server_first_extend): the window of a connected in-channel attempt goes on once
    elseif not within or M.server_no_handshake(io_,pending,now) then
      -- a12-65 (P3; pair_auto.server_pending): a new WireGuard server without a handshake in WG_HANDSHAKE_WAIT s is rolled back at once
      local fast=within
      -- a12-69 (pair_auto.server_pending): an OpenVPN change says whether its tunnel came up (before the rollback restarts it)
      local up=nil
      if pending.protocol=='openvpn' then up=S.interface_up(io_,pending.interface)==true end
      local how=M.server_health_note(io_,pending,now,false,fast,up)  -- a12-66 (dead servers): how we know the new server failed
      -- F1/F4 (review LOGIC-71): a change of the carrying tunnel that did not come up is NOT rolled back: the old server is dead too, the pair switches
      local keep=pending.first==true
      -- a12-72e (A2; Python: pair_auto.server_pending): a failed WireGuard change of a failure walk makes every older probe success stale
      if keep and pending.protocol=='wireguard' and type(pending.interface)=='string' then M.FIRST_DISTRUST[pending.interface]=now end
      local undone=nil
      if not keep then undone=M.server_apply(env,state,revision,tunnel,pending.from,io_,role)==S.PICKED end
      -- a12-70 (pair_auto.server_pending): the ONE outcome event names what decided (clock, account, AUTH_FAILED pause, failure)
      local code=(type(how)=='table' and how.event) or (fast and S.NO_HANDSHAKE or S.FAILED)
      S.event(io_,code,tunnel,now,getd(pending,'change',nil),getd(pending,'request',nil),
        (keep and 'kept, the pair switches' or undone and 'rolled back' or 'rollback failed')..(fast and ('; no handshake within '..S.WG_HANDSHAKE_WAIT..' s') or '')..S.ovpn_change_note(up,(deadline or 0)-(started or 0))
        ..S.health_note(type(env.backend.last_health)=='table' and env.backend.last_health[pending.to.id] or nil)..((type(how)=='table' and how.note) or ''))
      M.server_reject(io_,pending,now,how)
      state.server_change=with({phase='SETTLING',deadline=canon.float(now+S.SETTLE_WAIT),rolled_back=not keep,kept=keep and true or nil});M.save(env,state)
    end
    server_publish(env,state)
    return true
  end
  local blockers,selection=env.backend.diagnostic()
  if #blockers==0 or not within then
    if #blockers==0 and role=='source' then pcall(M.server_settled,env,selection) end  -- observation-grade
    state.server_change=nil;M.save(env,state)
    return false
  end
  server_publish(env,state)
  -- a12-65 (P4; pair_auto.server_pending): SETTLING no longer freezes the pair; a verified stage-3 change at most SETTLE_FREEZE s
  if role=='source' and pending.verified==true and now<deadline-S.SETTLE_WAIT+M.SETTLE_FREEZE then return true end
  return false
end
M.SETTLE_FREEZE=30

-- a12-71 pairret (pair_auto.server_first_extend: the meaning): the window of an in-channel attempt of an OpenVPN tunnel whose interface IS up goes on
-- ONCE by S.FIRST_EXTEND s (never past the protective total limit; no second extension). true = extended
function M.server_first_extend(env,state,pending,settings,io_,now)
  local S=require('server_pick');local CM=require('channel_model')
  if pending.first~=true or pending.protocol~='openvpn' or pending.extended==true then return false end
  if S.interface_up(io_,pending.interface)~=true then return false end
  local until_=now+S.FIRST_EXTEND
  local total=CM.server_first_total(settings);local rec=M.SERVER_FIRST_STATE[pending.interface]
  if total>0 and type(rec)=='table' and type(rec.since)=='number' then until_=math.min(until_,rec.since+total) end
  if until_<=now then return false end
  local out=canon.decode(canon.encode(pending));out.extended=true;out.deadline=canon.float(until_)
  state.server_change=out;M.save(env,state)
  return true
end

-- a12-65 (P3; pair_auto.server_no_handshake / server_reject: the meaning)
function M.server_no_handshake(io_,pending,now)
  local S=require('server_pick')
  local started=canon.is_object(pending) and type(pending.started)~='boolean' and num(pending.started) or nil
  return pending.protocol=='wireguard' and started~=nil and now-started>=S.WG_HANDSHAKE_WAIT and not S.handshake_since(io_,pending.interface,started)
end
-- a12-66 (dead servers; pair_auto.server_health_note: the meaning): a change outcome as server health evidence
function M.server_health_note(io_,pending,now,ok,fast,up)
  local okc,out=pcall(function()
    local S,H=require('server_pick'),require('server_health')
    local change=canon.is_object(pending) and pending.change or nil
    local line=canon.is_object(change) and change.to or nil
    if ok then H.record_ok(io_,pending.tunnel_id,pending.protocol,line,now);S.auth_clear(io_,pending.tunnel_id,line);S.account_clear(io_);return nil end  -- a12-71 (Nano a1270 X4): a new session came up
    -- a12-70 (T4; pair_auto.server_health_note): a failed change before the clock sync is no evidence
    if not S.clock_ok(io_) then return {skip=true,event=S.CLOCK_UNSYNCED,note='; '..S.TEXT[S.CLOCK_UNSYNCED]} end
    if not S.wan_ok(io_) then return {skip=true,note='; no uplink with the default route: no evidence against the server'} end  -- a12-70 Nano X1
    local started=type(pending.started)~='boolean' and num(pending.started) or nil
    local shook=false
    if pending.protocol=='wireguard' and not fast and started~=nil then shook=S.handshake_since(io_,pending.interface,started)==true end
    -- a12-69 (pair_auto.server_health_note): an OpenVPN tunnel that came up connected - no «did not connect» evidence
    if pending.protocol=='openvpn' then if up==nil then up=S.interface_up(io_,pending.interface) end;shook=up==true end
    local failed={tunnel_id=pending.tunnel_id,protocol=pending.protocol,interface=pending.interface,line=line,
      wait=started~=nil and math.max(0,math.floor(now-started)) or nil}
    local code,detail=H.change_verdict(io_,failed,shook)
    local reason=''
    if (code==H.AUTH_FAILED or code==H.TLS_FAILED) and detail~='' and not string.find(detail,' s$') then reason='; reason: '..detail end
    if code==H.AUTH_FAILED then
      -- a12-70 (pair_auto.server_health_note): AUTH_FAILED like the NordVPN client, and two hosts = the account
      local near=S.budget_near(S.budget_for(io_,pending.tunnel_id))  -- a12-70: at / near the budget: the account
      local action,n,hosts=S.auth_failed(io_,pending.tunnel_id,line,H.published_host(io_,pending.tunnel_id,line),now,H.auth_k(io_),near)
      if action=='account' then
        return {skip=true,event=S.ACCOUNT_LIMIT,note=string.format('; AUTH_FAILED from %s within %d min; no server penalised, no new OpenVPN session for %d min%s',
          table.concat(hosts,', '),math.floor(S.ACCOUNT_WINDOW/60),math.floor(S.ACCOUNT_HOLD/60),reason)}
      end
      H.note_change_failed(io_,failed,now,shook,{code,detail})
      if action=='pause' then
        return {skip=true,event=S.AUTH_PAUSED,note=string.format('; AUTH_FAILED %d of %d in a row: the server is kept, retry after %d s%s',n,H.auth_k(io_),S.AUTH_PAUSE,reason)}
      end
      return {note=reason}
    end
    H.note_change_failed(io_,failed,now,shook,{code,detail})
    return {note=reason}
  end)
  if okc then return out end
  return nil
end
-- a12-70 (pair_auto.server_reject): no rejection after a change that is no evidence (how.skip)
function M.server_reject(io_,pending,now,how)
  if type(how)=='table' and how.skip==true then
    -- a12-71 (Nano ac50b097 X1; pair_auto.server_reject): before the clock sync the server is held CLOCK_HOLD s only
    if how.event=='SERVER-CHECK-CLOCK-UNSYNCED' then
      pcall(function()
        local S=require('server_pick')
        local change=canon.is_object(pending) and pending.change or nil
        S.clock_hold(io_,pending.tunnel_id,canon.is_object(change) and change.to or nil,now)
      end)
    end
    return
  end
  pcall(function()
    local S=require('server_pick')
    local change=canon.is_object(pending) and pending.change or nil
    local line=canon.is_object(change) and change.to or nil
    if S.reject(io_,pending.tunnel_id,line,now,pending.fail~=true) then S.event(io_,S.EXHAUSTED,server_tunnel(pending),now) end
  end)
end

-- ---- Lanes, mode 1 step 3b part 2 (docs/architecture/LANES-GL-2026-11-09.ru.md, owner 09.11.2026) ------------------
-- Twin of the same block of pair_auto.py (the meaning is documented there): the decision of the ONE extra lane the
-- owner chose runs INSIDE this supervisor's control lock with the pair session re-bound in the same lock (order and
-- policy hash through lane_apply.delta/rebind, protected fingerprints, network identity, a finished ROLLED-BACK pair
-- journal); only while the pair rests; lane_change in the session and the lane journal on flash before the first write;
-- verification through the lane's tunnel, rollback and lane_restore on any failure; lane_resume at the supervisor start
-- (auto.recover) and at the start of a pass. Option lanes off: lane_start answers false before any read.
-- env.lane_io: tests ({runtime, persist, exec, read, write}); env.lane_poll: seconds between verification checks.
M.LANE_JOURNAL='lane-journal.json'
local function lane_io(env)
  if env.lane_io then return env.lane_io end
  local io_=require('server_pick').router_io(env.runtime)
  io_.persist=env.persist
  return io_
end
local function lane_jio(io_)
  local out={};for k,v in pairs(io_) do out[k]=v end
  out.runtime=io_.persist
  return out
end
local function lane_log(line) pcall(function() require('durable').log(line) end) end

-- a12-65 (pair_auto.lane_settings): also with an empty lanes_auto while the dead-server repair is on (option
-- lane_server_repair, absent = on; native_policy.lua hands over '0' only when the owner switched it off)
function M.lane_settings(settings)
  if not canon.is_object(settings) or (settings.lanes~='1' and settings.lanes~=true) then return nil end
  local chosen=require('lane_dispatch').chosen({lanes_auto=settings.lanes_auto})  -- step 4: the lanes of option lanes_auto
  local repair=settings.lane_server_repair~='0' and settings.lane_server_repair~=false
  if #chosen==0 and not repair then return nil end
  local out={lanes=true,lanes_auto=table.concat(chosen,' ')}
  if not repair then out.lane_server_repair=false end
  return out
end

local function lane_journal(io_)
  local ok,value=pcall(function() return canon.decode(io_.read(io_.persist..'/'..M.LANE_JOURNAL) or 'null') end)
  if ok and canon.is_object(value) then return value end
  return nil
end
local function lane_save(io_,rec)
  local ok,wrote=pcall(io_.write,io_.persist..'/'..M.LANE_JOURNAL,canon.encode(rec))
  return ok and wrote==true
end
local function lane_text(io_)
  local ok,rc,out=pcall(io_.exec,{'uci','-q','-X','show','route_policy'},30)
  if ok and rc==0 and type(out)=='string' then return out end
  return nil
end

local function lane_lists(io_,text)
  if type(text)~='string' then return {} end
  local ok,lists=pcall(require('server_pick').read_lists,text,function(path)
    local okr,rc,out=pcall(io_.exec,{'cat',path},30)
    if okr and rc==0 and type(out)=='string' then return out end
    return nil
  end)
  return ok and lists or {}
end

local function lane_policy(env)
  if env.backend.invalidate then env.backend.invalidate() end
  local sections=env.backend.policy().sections
  local order,hash=env.backend.order()
  if #sections~=#order then value_error('PAIR-LANE-POLICY-UNREADABLE') end
  local pairs_=canon.array({})
  for i,s in ipairs(sections) do pairs_[i]=canon.array({s['.name'],order[i]}) end
  return pairs_,copy_list(order),hash,sections
end

local function lane_snapshot(env,state,interface)
  local n=net(env)
  if n.forget then n.forget() end
  local managed=M.state_interfaces(state)
  local pairs_,order,hash,sections=lane_policy(env)
  local rows=n.network()
  local row=nil
  if interface then for _,r in ipairs(rows) do if r['.name']==interface then row=r end end end
  local jok,value=pcall(T.journal_read,env)
  local session=canon.object({})
  for _,key in ipairs({'order','policy_hash','selected_policy','network_identity','protected'}) do
    local v=state[key];if v==nil then v=NULL end;session[key]=canon.decode(canon.encode(v))
  end
  return canon.object({policy=pairs_,order=order,hash=hash,sections=canon.decode(canon.encode(sections)),
    network_identity=n.identity(rows,managed),protected=n.configs(managed),firewall_static=n.static_firewall_digest(),
    row=row and canon.object({config=row.config==nil and NULL or row.config,disabled=row.disabled==nil and NULL or row.disabled}) or NULL,
    session=session,journal=(jok and canon.is_object(value) and value.phase=='ROLLED-BACK') and canon.decode(canon.encode(value)) or NULL})
end

-- a12-65 (pair_auto._lane_clean): for a repair move the order may be the one the pair's session check accepts (on the
-- reserve, or at rest with the two pair rules swapped: P.rest_order_matches)
local function lane_clean(env,state,before,value,repair)
  local n=net(env)
  local order
  if repair then order=P.rest_order_matches(state,canon.is_object(value) and value or canon.object({}),before.order,before.hash)==true
  else order=same_list(before.order,state.order) and before.hash==state.policy_hash end
  return order and before.network_identity==state.network_identity and not n.changed(state,before.protected)
end

-- auto_control.owner_waiting (Python writes the file before an owner request waits for the control lock; the Lua control
-- request falls back to agent.py when the lock is busy): the kind of a waiting owner request, or nil
M.OWNER_WAITING='owner-control-waiting.json';M.OWNER_WAITING_SECONDS=120
function M.owner_waiting(env)
  local ok,value=pcall(function() return canon.decode(env.run.fs.read(env.runtime..'/'..M.OWNER_WAITING) or 'null') end)
  if not ok or not canon.is_object(value) then return nil end
  local stamp=type(value.time)~='boolean' and canon.number(value.time) or nil
  local now=env.run.wall()
  if stamp==nil or stamp~=stamp or now-stamp< -5 or now-stamp>M.OWNER_WAITING_SECONDS then return nil end
  return type(value.kind)=='string' and value.kind~='' and value.kind or 'control'
end
local function lane_owner(env) local ok,kind=pcall(M.owner_waiting,env);return ok and kind~=nil end
local function lane_profile(verify)
  local S=require('server_pick')
  local id=canon.is_object(verify) and S.profile_id(verify.protocol,verify.group_id,verify.profile_id) or nil
  if id==NULL then return nil end
  return id
end
-- false only when the backend says its profile list has no such profile with an interface; nil: cannot tell
local function lane_known(env,id)
  if type(env.backend.profile_known)~='function' then return nil end
  local ok,known=pcall(env.backend.profile_known,id)
  if ok then return known end
  return nil
end
M.LANE_PROBE_SECONDS=4;M.LANE_SLICE=0.5
-- pair_auto._lane_verify: cooperative with the owner (one probe <= LANE_PROBE_SECONDS through backend.recheck, the
-- owner's waiting request looked at every LANE_SLICE s) -> true, or the reason (lane_apply.ABORTED / UNKNOWN / timeout)
local function lane_verify(env,verify)
  local A=require('lane_apply')
  local id=lane_profile(verify)
  if id==nil then return A.UNKNOWN end
  if lane_known(env,id)==false then return A.UNKNOWN end
  local poll=env.lane_poll or 5
  local deadline=env.run.clock()+A.VERIFY_SECONDS
  while true do
    if lane_owner(env) then return A.ABORTED end
    local left=deadline-env.run.clock()
    if left<=0 then return 'verification failed or timed out' end
    local good=nil
    if type(env.backend.recheck)=='function' then
      local ok,v=pcall(env.backend.recheck,id,math.max(1,math.min(M.LANE_PROBE_SECONDS,left)))
      if ok then good=v end
    end
    if good==nil then local ok,v=pcall(env.backend.health,id);if ok then good=v end end
    if lane_owner(env) then return A.ABORTED end
    if good==true then return true end
    local stop=math.min(deadline,env.run.clock()+poll)
    while env.run.clock()<stop do
      if lane_owner(env) then return A.ABORTED end
      env.sleep(math.min(M.LANE_SLICE,stop-env.run.clock()))
    end
  end
end

-- a12-59 (W5, pair_auto._lane_pair_intact): after a lane SERVER change only the lane's rule (server fields) and its own
-- network interface may differ from the snapshot; the pair's rules and managed interfaces stay. Never raises.
local function lane_pair_intact(env,state,plan,before)
  if plan.kind~='server' then return true end
  local ok,good=pcall(function()
    local S=require('server_pick')
    local n=net(env)
    if n.forget then n.forget() end
    local managed=M.state_interfaces(state)
    local _,_,_,sections=lane_policy(env)
    if not S.policy_delta_only(before.sections,sections,plan.lane[1]) then return false end
    local interface=plan.plan.backup.tunnel.interface
    if not canon.is_object(before.row) then return false end
    local trial=canon.decode(canon.encode(n.network()))
    for _,row in ipairs(trial) do
      if row['.name']==interface then
        for _,key in ipairs({'config','disabled'}) do
          local v=before.row[key];if v==NULL then row[key]=nil else row[key]=v end
        end
      end
    end
    return n.identity(trial,managed)==state.network_identity
  end)
  return ok and good==true
end

local function lane_rebind(env,state,plan,before,text_before,io_)
  local A=require('lane_apply')
  local S=require('server_pick')
  local n=net(env)
  if n.forget then n.forget() end
  local managed=M.state_interfaces(state)
  local pairs_,order,hash,sections=lane_policy(env)
  local d=A.delta(before.policy,pairs_,plan.lane,plan.kind)
  if d==nil then return false end
  if plan.kind=='server' then
    if not S.policy_delta_only(before.sections,sections,plan.lane[1]) then return false end
  elseif not A.filter_guard(text_before,lane_text(io_),plan.lane) then return false end
  local rows=n.network()
  local trial=canon.decode(canon.encode(rows))
  if plan.kind=='server' then
    local interface=plan.plan.backup.tunnel.interface
    if not canon.is_object(before.row) then return false end
    for _,row in ipairs(trial) do
      if row['.name']==interface then
        for _,key in ipairs({'config','disabled'}) do
          local v=before.row[key];if v==NULL then row[key]=nil else row[key]=v end
        end
      end
    end
  end
  if n.identity(trial,managed)~=state.network_identity then return false end
  local current=n.configs(managed)
  local protected=canon.object({});for k,v in pairs(state.protected) do protected[k]=v end
  local own=plan.kind=='server' and ({wireguard='wireguard',openvpn='ovpnclient'})[plan.verify.protocol] or nil
  for name,sha in pairs(state.protected) do
    if name=='route_policy' or name==own then protected[name]=current[name]
    elseif current[name]==sha then
    elseif name=='firewall' and n.static_firewall_digest()==before.firewall_static then protected[name]=current[name]
    else return false end
  end
  local value=T.journal_read(env)
  local ok,updated,journal=pcall(A.rebind,state,value,order,hash,d)
  if not ok then return false end
  updated.network_identity=n.identity(rows,managed);updated.protected=protected
  if journal~=nil then T.journal_write(env,journal) end
  for k in pairs(state) do state[k]=nil end
  for k,v in pairs(updated) do state[k]=v end
  M.save(env,state)
  if env.backend.invalidate then env.backend.invalidate() end
  local lo,lh=env.backend.order()
  return P.rest_order_matches(state,T.journal_read(env),lo,lh)==true  -- a12-65: covers state_order_matches and the rest on the reserve
end

-- after a rollback (or at a resume): the session follows the live router again (pair_auto.lane_restore). Never raises.
function M.lane_restore(env,state)
  local change=canon.is_object(state) and state.lane_change or nil
  if change==nil or change==NULL then return false end
  local restored=false
  pcall(function()
    local n=net(env)
    if n.forget then n.forget() end
    if env.backend.invalidate then env.backend.invalidate() end
    local before=change.before;local managed=M.state_interfaces(state)
    local lo,lh=env.backend.order()
    if same_list(lo,before.order) and lh==before.hash then
      local value=T.journal_read(env);local saved=before.journal
      if canon.is_object(saved) and value.phase=='ROLLED-BACK' and value.tx==saved.tx and canon.encode(value)~=canon.encode(saved) then
        T.journal_write(env,saved)
      end
      if n.identity(n.network(),managed)==before.network_identity then
        if not (same_list(lo,state.order) and lh==state.policy_hash) then
          for key,v in pairs(before.session) do
            if v==NULL then state[key]=nil else state[key]=canon.decode(canon.encode(v)) end
          end
        end
        local own=change.own
        if type(own)=='string' and canon.is_object(state.protected) and state.protected[own]~=nil then
          -- the rollback of a server move ran GL's provider step again: the lane tunnel's own config is our write
          state.protected[own]=n.configs(managed)[own]
        end
        restored=true
      end
    end
  end)
  pcall(function() state.lane_change=nil;M.save(env,state) end)
  return restored
end

-- the dispatcher's hand-off for the chosen extra lane, taken when the pair rests; true: this pass applied (or tried)
function M.lane_start(env,state,settings,revision,value)
  local A=require('lane_apply')
  local S=require('server_pick')
  local chosen=M.lane_settings(settings)
  if chosen==nil then return false end
  if lane_owner(env) then return false end  -- an owner control request waits for the lock: no new lane apply delays it
  local io_=lane_io(env)
  local previous=lane_journal(io_)
  -- a12-65: a failed repair move waits here for its reverse move (the pair at rest)
  if A.is_async(previous) then return M.lane_rollback_async(env,state,revision,value,previous,io_) end
  if A.pending(previous) then return false end
  local okr,row=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..A.REQUEST) or 'null') end)
  if not okr then row=nil end
  local now=env.run.wall()
  if not A.request_valid(row,now,chosen) then return false end
  if canon.is_object(previous) and A.tnum(previous.request)~=nil and A.tnum(previous.request)==A.tnum(row.time) then return false end  -- acted on once
  local memory=A.lane_memory(previous,row.lane_id)  -- step 4: this lane's memory (its record, or the record's map)
  if A.tnum(memory.retry_after)~=nil and now<A.tnum(memory.retry_after) then return false end  -- back-off
  local repair=A.is_repair(row)
  -- a12-65: a repair move also while the traffic is on the reserve (COMMITTED / HELD-ON-RESERVE); jumps and returns only at rest
  local rest=value.phase==nil or value.phase==NULL or value.phase=='ROLLED-BACK' or (repair and (value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE'))
  if state.phase~='RUNNING' or not rest or not isnone(state.manual_hold)
    or state.server_change~=nil or state.lane_change~=nil then return false end
  if repair and S.vendor_busy(row.tunnel_id,io_) then return false end  -- Nano F3: the GL switch holds its lock: wait
  local carrying=memory.carrying;if carrying==nil then carrying=NULL end
  local done,plan
  local acted=env.run.lock(function()
    local current=M.intent(env)
    if ctl.revision_locked(env)~=revision or current.mode~='on' or current.revision~=revision or current.id~=state.id then refuse('CLIENT-STOP') end
    local text=lane_text(io_)
    local pair=nil
    if repair then pair={};for name in pairs(M.state_interfaces(state)) do pair[#pair+1]=name end;table.sort(pair) end
    plan=A.plan_for(text,row,lane_lists(io_,text),pair)
    local after=carrying
    if plan.kind=='protocol' then after=2 elseif plan.kind=='return' then after=1 end
    local extra={request=row.time,times=A.times_after(previous,now),carrying=carrying,carrying_after=after,lanes=A.fold(previous)}
    if plan.code==NULL and plan.kind~='server' and lane_known(env,lane_profile(plan.verify))==false then plan.code=A.UNKNOWN end
    -- a12-66 (SRV-NOHS; pair_auto.py): the lane's new WireGuard server must answer a probe handshake first; no answer ->
    -- refused before any write, the server rejected (bounded: PROBE_WAIT s inside the control lock)
    if repair and plan.code==NULL and plan.kind=='server' then  -- a12-67: OpenVPN too (connect test <= 20 s)
      -- a12-71 (integration of CORE-71; pair_auto.py): with no uplink no probe can answer - it is not even started (a WireGuard
      -- probe has no 'wait' window: it would hold the control lock up to PROBE_WAIT s on every pass)
      if not S.wan_ok(io_) then
        lane_log('WAN-001: lane '..tostring(row.lane_id)..' tunnel '..tostring(row.tunnel_id)..': no uplink with the default route: the lane server is not probed')
        return false
      end
      -- a12-71 (owner 23.11.2026, golden rule; pair_auto.lane_start: the same): a WireGuard server that answered the background check of a
      -- round a moment ago (the dispatcher's `verified`) is applied WITHOUT a probe of its own - the verification after the move decides
      local verdict=nil
      if not (row.verified==true and plan.plan.backup.tunnel.protocol=='wireguard') then verdict=S.probe(io_,plan.plan.backup.tunnel,plan.plan.backup.to) end
      -- a12-71 (pair_auto.py; the gates of server_start_row): a probe that failed with no uplink or before the clock sync is no
      -- evidence: nothing recorded, nothing rejected, nothing refused - the lane move is asked again later
      if verdict~=nil and S.PROBE_NO_EVIDENCE[verdict] and not S.wan_ok(io_) then
        lane_log('WAN-001: lane '..tostring(row.lane_id)..' tunnel '..tostring(row.tunnel_id)..': no uplink with the default route: the probe of the lane server is no evidence')
        return false
      end
      if verdict~=nil and S.PROBE_NO_EVIDENCE[verdict] and not S.clock_ok(io_) then
        lane_log(S.CLOCK_UNSYNCED..': lane '..tostring(row.lane_id)..' tunnel '..tostring(row.tunnel_id)..': '..S.TEXT[S.CLOCK_UNSYNCED])
        pcall(S.clock_hold,io_,row.tunnel_id,row.to,now)  -- not asked again for CLOCK_HOLD s (rejected()): no probe on every pass
        return false
      end
      if verdict~=nil then pcall(function() require('server_health').note_probe(io_,plan.plan.backup.tunnel,row.to,verdict,now) end) end  -- a12-67 (dead servers): the evidence, never raises
      if verdict=='wait' then return false end
      if S.PROBE_REJECT[verdict] then plan.code=S.probe_code(verdict,plan.plan.backup.tunnel.protocol)
      elseif verdict~=nil and S.vendor_busy(row.tunnel_id,io_) then return false end  -- Nano a12-67 o2 D1: GL's switch started during the probe
    end
    if plan.code~=NULL then
      local rec=A.record(row.action,row.lane_id,{steps=canon.array({}),undo=canon.array({})},now,extra)
      rec.phase='REFUSED';rec.note=plan.code
      local pause=A.backoff(previous,row.lane_id,plan.code,now)
      if pause.backoff~=nil then rec.backoff=pause.backoff;rec.retry_after=pause.retry_after end
      lane_save(io_,rec)
      if repair then S.reject(io_,row.tunnel_id,row.to,now,false) end  -- a12-71: a failed lane's walk is no exhaustion; a12-65: the next pass picks another server, never a refusal loop
      lane_log('LANE-APPLY-REFUSED: lane '..tostring(row.lane_id)..' '..tostring(row.action)..': '..tostring(plan.code))
      return true
    end
    local interface=plan.kind=='server' and plan.plan.backup.tunnel.interface or nil
    local sok,before=pcall(lane_snapshot,env,state,interface)
    if not sok then return false end
    if not lane_clean(env,state,before,value,repair) then return false end
    local own=plan.kind=='server' and ({wireguard='wireguard',openvpn='ovpnclient'})[plan.verify.protocol] or NULL
    state.lane_change=canon.object({time=now,kind=plan.kind,lane=plan.lane,lane_id=row.lane_id,own=own,before=before})
    M.save(env,state)  -- before the first write: a crash in between is seen by lane_resume
    if repair then done=M.lane_repair_apply(env,state,plan,row,before,text,io_,now,extra);return 'repair' end
    local rec=A.record(plan.kind,row.lane_id,plan.plan,now,extra)
    local function verify()
      if not lane_pair_intact(env,state,plan,before) then return A.PAIR_DAMAGED end
      local checked=lane_verify(env,plan.verify)
      if checked~=true then return checked end
      local ok,good=pcall(lane_rebind,env,state,plan,before,text,io_)
      return ok and good==true
    end
    done=A.run(lane_jio(io_),rec,verify)
    if done.phase=='DONE' then state.lane_change=nil;M.save(env,state)
    else M.lane_restore(env,state) end
    local pause=A.backoff(previous,row.lane_id,done.note,now)
    if pause.backoff~=nil then done.backoff=pause.backoff;done.retry_after=pause.retry_after;lane_save(io_,done) end
    return 'applied'
  end,env.runtime)
  if acted=='repair' then
    local verifying=done.phase=='VERIFYING'
    lane_log((verifying and (require('lane_apply').REPAIR_OK..require('lane_apply').LOG_NUMERIC['LANE-SERVER-REPAIR']) or 'LANE-APPLY')..': lane '..tostring(row.lane_id)..' tunnel '..tostring(row.tunnel_id)..': '..tostring(row.from)..' -> '..tostring(row.to)
      ..(verifying and ' (checking through the tunnel)' or (': '..tostring(done.phase)..'; '..tostring(done.note))))
    return true
  end
  if acted=='applied' then
    lane_log('LANE-APPLY: lane '..tostring(row.lane_id)..' '..tostring(plan.kind)..': '..tostring(done.phase)..((type(done.note)=='string') and ('; '..done.note) or ''))
    -- free route (a12-19, lane_free.after_apply; pair_auto.lane_start: the same): the country change journaled with its
    -- server line, the check address once through the lane's tunnel outside the lock, LANE-COUNTRY-CHANGED in the log
    pcall(function()
      local kept,line=require('lane_free').after_apply(io_,done,row,plan and plan.verify or nil)
      if line~=nil then lane_save(io_,kept);lane_log(line) end
    end)
    return true
  end
  return acted==true
end

-- ---- a12-65 (pair_auto: the same block, the meaning): the dead-server repair verified WITHOUT holding the lock ------------
-- phase 1 in lane_start's lock (apply_async, pair intact, the session re-bound to the NEW server, the hourly limit counts),
-- phase 2 every pass without the lock (lane_verify_step), the reverse move in the lock only while the pair rests
-- (lane_rollback_async -> lane_reverse: re-bound to the CURRENT session and pair journal, never an old snapshot)
function M.lane_repair_apply(env,state,plan,row,before,text,io_,now,extra)
  local A=require('lane_apply')
  local S=require('server_pick')
  local jio=lane_jio(io_)
  local fields={};for k,v in pairs(extra) do fields[k]=v end
  fields.reason=A.REPAIR;fields.tunnel_id=row.tunnel_id;fields.interface=plan.verify.interface;fields.protocol=plan.verify.protocol
  fields.from=row.from;fields.to=row.to
  local rec=A.record('server',row.lane_id,plan.plan,now,fields)
  local done=A.apply_async(jio,rec,now,plan.verify.protocol=='wireguard')
  if done.phase~='VERIFYING' then
    M.lane_restore(env,state)
    -- a12-71 (stand -70 B4 wg: the interface was restarted on the dead host again and again): a move whose steps failed was undone with
    -- ifdown/ifup and nothing remembered it - the same server came back next pass. It counts in the hourly limit and the server is
    -- rejected, so the next pass takes the NEXT server of the channel (the golden rule: every server inside the channel, one by one)
    if done.phase~='PLANNED' then
      S.record(io_,row.tunnel_id,now,nil,false)
      if S.reject(io_,row.tunnel_id,row.to,now,false) then lane_log(A.REPAIR_EXHAUSTED..': lane '..tostring(row.lane_id)..' tunnel '..tostring(row.tunnel_id)..': three servers did not come up within an hour; replacements stop for 1 h') end
    end
    return done
  end
  S.record(io_,row.tunnel_id,now,nil,false)  -- Nano F4: every lane move counts in the shared hourly limit of the tunnel; a12-71: not the repair of a failed lane
  if not lane_pair_intact(env,state,plan,before) then
    done=A.rollback(jio,done,A.PAIR_DAMAGED);M.lane_restore(env,state);return done
  end
  local jok,saved=pcall(T.journal_read,env)
  local ok,good=pcall(lane_rebind,env,state,plan,before,text,io_)
  if not (ok and good==true) then
    pcall(function() if jok and canon.encode(T.journal_read(env))~=canon.encode(saved) then T.journal_write(env,saved) end end)
    done=A.rollback(jio,done,A.REBIND);M.lane_restore(env,state);return done
  end
  state.lane_change=nil;M.save(env,state)
  return done
end

-- a12-70 (pair_auto.lane_account_hold: the meaning): while ACCOUNT-SESSION-LIMIT-SUSPECTED holds, the GL OpenVPN client of a lane
-- whose own check failed is taken down (ifdown) until the account pause ends, then brought back (ifup); never a pair tunnel,
-- never the interface of a lane repair being verified or rolled back
M.ACCOUNT_HOLD_FILE='lane-account-hold.json';M.OVPN_HELD='OVPN-AUTH-CLIENT-HELD'
-- a12-70 Codex M8 (pair_auto.ACCOUNT_HOLD_TRIES / _hold_exec: the meaning): the record follows the confirmed rc 0, never the
-- attempt; failures are counted in the file key 'errors' {up={iface=n},down={iface=n}}, bounded by ACCOUNT_HOLD_TRIES
M.ACCOUNT_HOLD_TRIES=3
-- a12-71 OP-L1 (Opus review 22.11; pair_auto.ACCOUNT_HOLD_MAX / _hold_state: the meaning): ifdown/ifup are asynchronous netifd calls - a
-- command killed after HANDSHAKE_SECONDS (rc not 0) may have done its work. So a non-zero rc (or an exec error) is checked against the
-- interface (ubus network.interface.<iface> status): the state the command was for ('down' after ifdown, 'up' after ifup) confirms it
-- (the record follows the state, never the rc alone). A failed ifup does not drop the record while the interface is not seen up: after
-- ACCOUNT_HOLD_TRIES quick tries the next tries come every ACCOUNT_HOLD_RETRY_EVERY s (file key 'retry'), ACCOUNT_HOLD_MAX failures in all
-- drop it (logged).
M.ACCOUNT_HOLD_MAX=12
M.ACCOUNT_HOLD_RETRY_EVERY=300
-- 'up' | 'down' | nil (unknown: ubus failed, no "up" field)
function M.hold_state(io_,iface)
  local ok,rc,text=pcall(io_.exec,{'ubus','-t','3','call','network.interface.'..tostring(iface),'status'},require('server_pick').HANDSHAKE_SECONDS)
  if not ok or rc~=0 or type(text)~='string' or #text>65536 then return nil end
  if string.find(text,'"up"%s*:%s*true') then return 'up' end
  if string.find(text,'"up"%s*:%s*false') then return 'down' end
  return nil
end
local function hold_exec(io_,argv)
  local okx,rc=pcall(io_.exec,argv,require('server_pick').HANDSHAKE_SECONDS)
  if okx and rc==0 then return true,'0' end
  local text=okx and tostring(rc) or 'error'
  local want=argv[1]=='ifdown' and 'down' or 'up'
  if M.hold_state(io_,argv[2])==want then return true,text..'; the interface is '..want..' all the same' end
  return false,text
end
local function hold_retry_load(raw,iface_ok)
  local retry={}
  if type(raw.retry)=='table' then
    for k,v in pairs(raw.retry) do
      local n=canon.number(v)
      if iface_ok(k) and type(v)~='boolean' and type(n)=='number' then retry[k]=n end
    end
  end
  return retry
end
-- a failed ifup of a held lane: -> true when the record is dropped (ACCOUNT_HOLD_MAX failures), else the counters/pacing are updated
local function hold_up_failed(held,eup,retry,iface,now,rc,why)
  local n=(eup[iface] or 0)+1
  if n>=M.ACCOUNT_HOLD_MAX then
    held[iface]=nil;eup[iface]=nil;retry[iface]=nil
    lane_log(string.format('%s: lane interface %s: ifup failed %d times (rc %s%s) and the interface is not up, the hold record is dropped',M.OVPN_HELD,iface,n,rc,why))
    return true
  end
  eup[iface]=n
  if n>=M.ACCOUNT_HOLD_TRIES then retry[iface]=now+M.ACCOUNT_HOLD_RETRY_EVERY end
  lane_log(string.format('%s: lane interface %s: ifup failed (rc %s%s), attempt %d of %d, still held and not up%s',M.OVPN_HELD,iface,rc,why,n,M.ACCOUNT_HOLD_MAX,
    n>=M.ACCOUNT_HOLD_TRIES and string.format(': the next try in %d s',M.ACCOUNT_HOLD_RETRY_EVERY) or ': the next pass retries'))
  return false
end
local function hold_write(io_,path,held,errors,retry)
  local obj=canon.object({});for k,v in pairs(held) do obj[k]=v end
  local eo=canon.object({})
  for _,d in ipairs({'up','down'}) do
    if next(errors[d])~=nil then local m=canon.object({});for k,v in pairs(errors[d]) do if d=='down' or held[k] then m[k]=v end end;if next(m)~=nil then eo[d]=m end end
  end
  if next(eo)~=nil then obj.errors=eo end
  local ro=canon.object({});for k,v in pairs(retry) do if held[k] then ro[k]=v end end
  if next(ro)~=nil then obj.retry=ro end
  pcall(io_.write,path,canon.encode(obj))
end
function M.lane_account_hold(io_,status,settings,rec,now)
  local out={down={},up={}}
  pcall(function()
    local S,L=require('server_pick'),require('lanes')
    local path=io_.runtime..'/'..M.ACCOUNT_HOLD_FILE
    local okh,raw=pcall(function() return canon.decode(io_.read(path) or '{}') end)
    if not okh or type(raw)~='table' then raw={} end
    local function iface_ok(k) return type(k)=='string' and string.find(k,'^ovpnclient[0-9]+$')~=nil and #k<=14 end
    local held={}
    for k,v in pairs(raw) do
      if iface_ok(k) and type(v)~='boolean' and canon.number(v)~=nil then held[k]=canon.number(v) end
    end
    local errors={up={},down={}}
    local errs=type(raw.errors)=='table' and raw.errors or {}
    for _,d in ipairs({'up','down'}) do
      if type(errs[d])=='table' then
        for k,v in pairs(errs[d]) do
          local n=canon.number(v)
          if iface_ok(k) and type(v)~='boolean' and type(n)=='number' and n==math.floor(n) and n>0 then errors[d][k]=n end
        end
      end
    end
    local retry=hold_retry_load(raw,iface_ok)
    local untilx=S.account_blocked(io_,now)
    local pair={}
    for _,v in ipairs({settings and settings.plan_source_tunnel,settings and settings.plan_target_tunnel}) do
      if type(v)=='string' and string.find(v,':',1,true) then pair[string.match(v,'^[^:]*:(.*)$')]=true end
    end
    local busy=(type(rec)=='table' and (rec.phase=='VERIFYING' or rec.phase=='ROLLING-BACK')) and rec.interface or nil
    local changed=false
    for k in pairs(errors.up) do if held[k]==nil then errors.up[k]=nil;changed=true end end
    if untilx==nil and next(errors.down)~=nil then errors.down={};changed=true end  -- the pause ended
    local names={};for k in pairs(held) do names[#names+1]=k end;table.sort(names)
    for _,iface in ipairs(names) do
      if (untilx==nil or now>=held[iface] or pair[iface]) and (retry[iface]==nil or now>=retry[iface]) then
        local ok,rc=hold_exec(io_,{'ifup',iface})
        changed=true
        if ok then
          held[iface]=nil;errors.up[iface]=nil;retry[iface]=nil;out.up[#out.up+1]=iface
          lane_log(M.OVPN_HELD..': lane interface '..iface..' brought back up (ifup rc '..rc..'): the account pause ended')
        else
          hold_up_failed(held,errors.up,retry,iface,now,rc,'')
        end
      end
    end
    if untilx~=nil then
      local lc=canon.is_object(status) and status.lane_checks or nil
      for _,iface in ipairs(L.failed_lane_interfaces(lc)) do
        if string.find(iface,'^ovpnclient[0-9]+$') and not pair[iface] and iface~=busy and held[iface]==nil
          and (errors.down[iface] or 0)<M.ACCOUNT_HOLD_TRIES then
          local ok,rc=hold_exec(io_,{'ifdown',iface})
          changed=true
          if ok then
            held[iface]=untilx;errors.down[iface]=nil;out.down[#out.down+1]=iface
            lane_log(string.format('%s: lane interface %s taken down until %d (ifdown rc %s): %s holds, GL would retry the login about every 7 s; ifup after the pause',
              M.OVPN_HELD,iface,math.floor(untilx),rc,S.ACCOUNT_LIMIT))
          else
            local n=(errors.down[iface] or 0)+1;errors.down[iface]=n
            lane_log(string.format('%s: lane interface %s: ifdown failed (rc %s), attempt %d of %d, not held%s',M.OVPN_HELD,iface,rc,n,
              M.ACCOUNT_HOLD_TRIES,n>=M.ACCOUNT_HOLD_TRIES and ': no more attempts in this pause' or ': the next pass retries'))
          end
        end
      end
    end
    if changed then hold_write(io_,path,held,errors,retry) end
  end)
  return out
end
-- a12-70 Fable F-M1 (pair_auto.lane_account_release: the meaning): the ifup of a held lane came only from lane_verify_step of a
-- running session, so Auto Stop, the option lanes off or a pass cut short (BLOCKED, PAIR-EXTERNAL-*) left the GL client down until
-- a reboot. The hold now heals itself from every tick: all held lanes come back when Auto is not running or lanes are off, and
-- an expired record (until + ACCOUNT_HOLD_GRACE) comes back while Auto runs. Same rules as the hold (Codex M8): the record goes
-- only after a confirmed ifup rc 0; ACCOUNT_HOLD_TRIES failed ifup drop it (logged, bounded).
M.ACCOUNT_HOLD_GRACE=60
function M.lane_account_release(io_,now,all,why)
  local out={}
  pcall(function()
    local path=io_.runtime..'/'..M.ACCOUNT_HOLD_FILE
    local text=io_.read(path)
    if text==nil or text=='' then return end
    local okh,raw=pcall(canon.decode,text)
    if not okh or type(raw)~='table' then return end
    local function iface_ok(k) return type(k)=='string' and string.find(k,'^ovpnclient[0-9]+$')~=nil and #k<=14 end
    local held,names={},{}
    for k,v in pairs(raw) do
      if iface_ok(k) and type(v)~='boolean' and canon.number(v)~=nil then held[k]=canon.number(v);names[#names+1]=k end
    end
    if #names==0 then return end
    table.sort(names)
    local errs=type(raw.errors)=='table' and raw.errors or {}
    local up={}
    if type(errs.up)=='table' then
      for k,v in pairs(errs.up) do local n=canon.number(v);if iface_ok(k) and type(n)=='number' and n>0 then up[k]=math.floor(n) end end
    end
    local retry=hold_retry_load(raw,iface_ok)
    local changed=false
    for _,iface in ipairs(names) do
      if (all or now>=held[iface]+M.ACCOUNT_HOLD_GRACE) and (retry[iface]==nil or now>=retry[iface]) then
        local ok,rc=hold_exec(io_,{'ifup',iface})
        changed=true
        if ok then
          held[iface]=nil;up[iface]=nil;retry[iface]=nil;out[#out+1]=iface
          lane_log(string.format('%s: lane interface %s brought back up (ifup rc %s): %s',M.OVPN_HELD,iface,rc,why))
        else
          hold_up_failed(held,up,retry,iface,now,rc,', '..why)
        end
      end
    end
    if not changed then return end
    local down={}
    if type(errs.down)=='table' then
      for k,v in pairs(errs.down) do local n=canon.number(v);if iface_ok(k) and type(n)=='number' and n>0 then down[k]=math.floor(n) end end
    end
    hold_write(io_,path,held,{up=up,down=down},retry)
  end)
  return out
end
-- lane_account_settle(env, settings, running): from the top of every tick; cheap when there is no record (one RAM read)
function M.lane_account_settle(env,settings,running)
  local out={}
  pcall(function()
    local io_=lane_io(env)
    local lanes_on=M.lane_settings(settings)~=nil
    local why=(not running) and 'Auto is not running' or ((not lanes_on) and 'the lanes option is off' or 'the hold expired')
    out=M.lane_account_release(io_,env.run.wall(),(not running) or not lanes_on,why)
  end)
  return out
end
function M.lane_verify_step(env,state,status,settings)
  if M.lane_settings(settings)==nil then return false end  -- option lanes off: the lane io is never read
  pcall(function()
    local A=require('lane_apply')
    local S=require('server_pick')
    local io_=lane_io(env);local rec=lane_journal(io_)
    M.lane_account_hold(io_,status,settings,rec,env.run.wall())  -- a12-70: no GL login storm while the account is suspected
    if not A.is_async(rec) or rec.phase~='VERIFYING' then return end
    local now=env.run.wall()
    local rows={}
    if canon.is_object(status) then
      for _,key in ipairs({'lane_checks','profiles'}) do
        if canon.is_array(status[key]) then for _,r in ipairs(status[key]) do if canon.is_object(r) then rows[#rows+1]=r end end end
      end
    end
    local shook=nil
    if rec.protocol=='wireguard' then shook=S.handshake_since(io_,rec.interface,rec.changed_at) end
    local verdict=A.verify_verdict(rec,rows,shook,now)
    if verdict=='wait' then return end
    local done=A.verify_finish(rec,verdict,now)
    -- a12-66 (dead servers) + a12-70 (pair_auto.lane_verify_step: the meaning): the outcome through server_health_note, the
    -- rules of the pair's server change - the clock, the uplink, AUTH_FAILED pause / threshold and the account; then no rejection
    local at=type(rec.changed_at)~='boolean' and canon.number(rec.changed_at) or nil
    local pending=canon.object({tunnel_id=rec.tunnel_id,protocol=rec.protocol,interface=rec.interface,started=at,
      change=canon.object({from=rec.from,to=rec.to})})
    local up=nil
    if verdict~='ok' and rec.protocol=='openvpn' then up=S.interface_up(io_,rec.interface)==true end
    local how=M.server_health_note(io_,pending,now,verdict=='ok',false,up)
    if verdict~='ok' and not (type(how)=='table' and how.skip==true) and S.reject(io_,rec.tunnel_id,rec.to,now,not A.is_repair(rec)) then done.exhausted=true end
    if verdict~='ok' and A.is_repair(rec) then S.reject(io_,rec.tunnel_id,rec.from,now,false) end  -- a12-71: the failed origin is skipped too
    if verdict~='ok' and type(how)=='table' and how.event==S.CLOCK_UNSYNCED then S.clock_hold(io_,rec.tunnel_id,rec.to,now) end  -- a12-71 (Nano ac50b097 X1)
    lane_save(io_,done)
    local what=tostring(done.code)..(require('lane_apply').LOG_NUMERIC[done.code] or '')..': lane '..tostring(rec.lane_id)..' tunnel '..tostring(rec.tunnel_id)..': '..tostring(rec.from)..' -> '..tostring(rec.to)
    local note=type(how)=='table' and type(how.note)=='string' and how.note or ''
    lane_log(what..(verdict=='ok' and ' verified through the tunnel' or '; the previous server comes back when the pair rests'..note))
    if type(how)=='table' and type(how.event)=='string' then
      lane_log(how.event..': lane '..tostring(rec.lane_id)..' tunnel '..tostring(rec.tunnel_id)..': '..tostring(rec.from)..' -> '..tostring(rec.to)..note)
    end
    if done.exhausted==true then
      lane_log(A.REPAIR_EXHAUSTED..': lane '..tostring(rec.lane_id)..' tunnel '..tostring(rec.tunnel_id)..': three servers did not come up within an hour; replacements stop for 1 h')
    end
  end)
  return false
end

local function lane_reverse(env,state,rec,io_)
  local A=require('lane_apply')
  local jio=lane_jio(io_)
  local backup=canon.is_object(rec.backup) and rec.backup or canon.object({})
  local tunnel=canon.is_object(backup.tunnel) and backup.tunnel or canon.object({})
  local plan={kind='server',lane=canon.array({tunnel.section}),plan={backup=backup},verify={protocol=tunnel.protocol}}
  local before,clean=nil,false
  pcall(function()
    before=lane_snapshot(env,state,tunnel.interface)
    clean=canon.is_object(state) and lane_clean(env,state,before,T.journal_read(env),true)
  end)
  local note=type(rec.note)=='string' and rec.note or A.REPAIR_FAILED
  local done=A.rollback(jio,rec,note)
  if done.phase=='ROLLED-BACK' and clean then
    pcall(function()
      local saved=T.journal_read(env)
      local ok,good=pcall(lane_rebind,env,state,plan,before,nil,io_)
      if not (ok and good==true) then
        if canon.encode(T.journal_read(env))~=canon.encode(saved) then T.journal_write(env,saved) end
        lane_log('LANE-APPLY: lane '..tostring(rec.lane_id)..': the repair rollback put the router back; the pair checks the session itself')
      end
    end)
  end
  return done
end

function M.lane_rollback_async(env,state,revision,value,rec,io_)
  local A=require('lane_apply')
  local S=require('server_pick')
  if rec.phase~='ROLLING-BACK' then return false end  -- VERIFYING: lane_verify_step decides
  local now=env.run.wall()
  local held=value.phase==nil or value.phase==NULL or value.phase=='ROLLED-BACK' or value.phase=='COMMITTED' or value.phase=='HELD-ON-RESERVE'
  local rest=canon.is_object(state) and state.phase=='RUNNING' and held and isnone(state.manual_hold) and state.server_change==nil
    and state.lane_change==nil and not S.vendor_busy(rec.tunnel_id,io_)
  if not rest then
    local since=A.tnum(rec.rollback_since)
    if since~=nil and now-since>=A.REPAIR_WAIT and rec.wait_noted~=true then
      local kept=canon.decode(canon.encode(rec));kept.wait_noted=true;lane_save(io_,kept)
      lane_log(A.REPAIR_FAILED..': lane '..tostring(rec.lane_id)..': the rollback waits for the pair to rest ('..string.format('%d',now-since)..' s)')
    end
    return false
  end
  local done=env.run.lock(function()
    local current=M.intent(env)
    if ctl.revision_locked(env)~=revision or current.mode~='on' or current.revision~=revision or current.id~=state.id then refuse('CLIENT-STOP') end
    return lane_reverse(env,state,rec,io_)
  end,env.runtime)
  lane_log('LANE-APPLY: lane '..tostring(rec.lane_id)..' server: '..tostring(canon.is_object(done) and done.phase or nil)..'; '..tostring(canon.is_object(done) and done.note or nil))
  return true
end

-- an open lane record (a crash or a power cut inside an apply) is rolled back and the session follows the live router
-- (lane_restore); at the supervisor start and at the start of a pass. Never raises. true when it acted. a12-65: a repair
-- record the session already follows (no lane_change) is not rolled back here: VERIFYING becomes ROLLING-BACK and
-- lane_start reverses it with the session re-bound once the pair rests (Nano F7)
function M.lane_resume(env,state)
  local A=require('lane_apply')
  local acted=false
  pcall(function()
    local io_=lane_io(env);local rec=lane_journal(io_)
    if A.is_async(rec) and not (canon.is_object(state) and state.lane_change~=nil) then
      if rec.phase=='VERIFYING' then
        local kept=canon.decode(canon.encode(rec))
        kept.phase='ROLLING-BACK';kept.note='resumed after a restart';kept.code=A.REPAIR_FAILED;kept.rollback_since=canon.float(env.run.wall())
        lane_save(io_,kept)
        lane_log('LANE-APPLY-RESUMED: lane '..tostring(rec.lane_id)..' server: the repair under verification is rolled back when the pair rests')
        acted=true
      end
      rec=nil
    end
    if canon.is_object(rec) and (rec.phase=='PLANNED' or rec.phase=='APPLYING' or rec.phase=='VERIFYING' or rec.phase=='ROLLING-BACK') then
      local out=env.run.lock(function()
        local r=A.resume(lane_jio(io_),rec)
        if canon.is_object(r) and rec.phase=='PLANNED' then lane_save(io_,r) end
        return r
      end,env.runtime)
      lane_log('LANE-APPLY-RESUMED: lane '..tostring(rec.lane_id)..' '..tostring(rec.kind)..': '..tostring(canon.is_object(out) and out.phase or nil))
      acted=true
    end
  end)
  if canon.is_object(state) and state.lane_change~=nil then M.lane_restore(env,state);acted=true end
  return acted
end

-- the supervisor start (auto.recover, before it compares a pair journal with the live order)
function M.lane_resume_boot(env)
  local A=require('lane_apply')
  local ok,state=pcall(M.read_state,env)
  if not ok or not canon.is_object(state) then state=nil end
  local iok,io_=pcall(lane_io,env)
  if not iok then return false end
  local rec=lane_journal(io_)
  local open=canon.is_object(rec) and (rec.phase=='PLANNED' or rec.phase=='APPLYING' or rec.phase=='VERIFYING' or rec.phase=='ROLLING-BACK')
  if not open and not (state~=nil and state.lane_change~=nil) then return false end
  boot_step(env,'lane apply resume')
  return M.lane_resume(env,state)
end

return M
