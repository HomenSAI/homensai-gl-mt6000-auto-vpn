-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_apply.lua: lanes step 3b, the apply engine of the ONE extra lane. Lua twin of lane_apply.py (shared cases
-- router/tests/lane_apply_cases.json; the owner decision of 09.11.2026 and the phases are documented there). Runs inside
-- the pair supervisor's lock; changes only the order of the two route_policy rules of one lane and the enable flag of
-- the rule it moves first (protocol jump / return) or the server of the carrying tunnel; never a filter, never another
-- rule. Backup in the journal before the first write; failure, failed verification, timeout, crash or power cut: rollback.
local canon=require('canon')
local sp=require('server_pick')
local M={}
local NULL=canon.null
M.JOURNAL='lane-journal.json'
M.APPLY={'/usr/bin/rtp2.sh'}
M.EXEC_SECONDS=30;M.VERIFY_SECONDS=60
M.PHASES={PLANNED=true,APPLYING=true,VERIFYING=true,DONE=true,['ROLLING-BACK']=true,['ROLLED-BACK']=true,FAILED=true,REFUSED=true}
M.FILTER={'from_type','from','to_type','to','to_manual','to_list_external'}

local function copy(v) return canon.decode(canon.encode(v)) end
local function section_ok(v) return type(v)=='string' and #v>=1 and #v<=64 and string.find(v,'^[%w_]+$')~=nil end
local function apply_step() return canon.array({M.APPLY[1]}) end
local function argv(t) return canon.array(t) end

function M.rule_order(text)
  local out,seen=canon.array({}),{}
  if type(text)~='string' then return out end
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local s=string.match(line,'^%s*(.-)%s*$')
    local name,kind=string.match(s,'^route_policy%.([%w_@%[%]%-]+)=([a-z_]+)$')
    if name and #name<=64 and #kind<=32 and not seen[name] then seen[name]=true;out[#out+1]=name end
  end
  return out
end

local function same(a,b) return canon.encode(a==nil and NULL or a)==canon.encode(b==nil and NULL or b) end
local function plain_list(v) if type(v)=='table' then local o=canon.array({});for i,x in ipairs(v) do o[i]=x end;return o end;return v end
-- L2: who the rule sends where; a rule on GL's per-tunnel list is identified by the list content digest (python twin: identity_of)
function M.identity_of(section,lists)
  section=type(section)=='table' and section or {}
  local digest=sp.targets_of(section,lists)
  if digest==nil then return M.filter_of(section) end
  local function opt(k) local v=section[k];if v==nil then v=NULL end;return canon.array({k,plain_list(v)}) end
  return canon.array({opt('from_type'),opt('from'),opt('to_type'),opt('to_manual'),canon.array({'targets',digest})})
end
function M.filter_of(section)
  section=type(section)=='table' and section or {}
  local out=canon.array({})
  for i,k in ipairs(M.FILTER) do local v=section[k];if v==nil then v=NULL end;out[i]=canon.array({k,plain_list(v)}) end
  return out
end
local function without_enabled(s) local o=canon.object({});for k,v in pairs(s or {}) do if k~='enabled' then o[k]=plain_list(v) end end;return o end
local function whole(s) local o=canon.object({});for k,v in pairs(s or {}) do o[k]=plain_list(v) end;return o end

function M.filter_guard(before_text,after_text,moved)
  local before=sp.parse_uci(before_text).route_policy or {}
  local after=sp.parse_uci(after_text).route_policy or {}
  local is_moved={};for _,n in ipairs(moved) do is_moved[n]=true end
  for name in pairs(before) do if after[name]==nil then return false end end
  for name in pairs(after) do if before[name]==nil then return false end end
  for name,s in pairs(before) do
    if not same(M.filter_of(s),M.filter_of(after[name])) then return false end
    if is_moved[name] then if not same(without_enabled(s),without_enabled(after[name])) then return false end
    elseif not same(whole(s),whole(after[name])) then return false end
  end
  local ob,oa={},{}
  for _,n in ipairs(M.rule_order(before_text)) do if not is_moved[n] then ob[#ob+1]=n end end
  for _,n in ipairs(M.rule_order(after_text)) do if not is_moved[n] then oa[#oa+1]=n end end
  return same(canon.array(ob),canon.array(oa))
end

function M.undo_jump(backup)
  local steps=canon.array({argv({'uci','reorder',string.format('route_policy.%s=%d',backup.second,backup.index)})})
  if backup.enabled==nil or backup.enabled==NULL then steps[#steps+1]=argv({'uci','-q','delete','route_policy.'..backup.second..'.enabled'})
  elseif backup.enabled~='1' then steps[#steps+1]=argv({'uci','set','route_policy.'..backup.second..'.enabled='..backup.enabled}) end
  steps[#steps+1]=argv({'uci','commit','route_policy'});steps[#steps+1]=apply_step()
  return steps
end

function M.jump_plan(text,first,second)
  local rules=sp.parse_uci(text).route_policy or {}
  local order=M.rule_order(text)
  local i1,i2
  for i,n in ipairs(order) do if n==first then i1=i-1 end;if n==second then i2=i-1 end end
  if not (section_ok(first) and section_ok(second)) or i1==nil or i2==nil or first==second then
    return canon.object({code='PAIR-LANE-RULE-MISSING',steps=canon.array({}),undo=canon.array({}),backup=NULL})
  end
  if i2<i1 then return canon.object({code='PAIR-LANE-RULE-ORDER',steps=canon.array({}),undo=canon.array({}),backup=NULL}) end
  local enabled=type(rules[second])=='table' and rules[second].enabled or nil
  if type(enabled)~='string' then enabled=nil end
  local backup=canon.object({order=order,first=first,second=second,index=i2,enabled=enabled==nil and NULL or enabled})
  local steps=canon.array({argv({'uci','reorder',string.format('route_policy.%s=%d',second,i1)})})
  if enabled~='1' then steps[#steps+1]=argv({'uci','set','route_policy.'..second..'.enabled=1'}) end
  steps[#steps+1]=argv({'uci','commit','route_policy'});steps[#steps+1]=apply_step()
  return canon.object({code=NULL,steps=steps,undo=M.undo_jump(backup),backup=backup})
end

function M.server_undo(tunnel,current)
  local plan=sp.switch_plan(tunnel,current,true,true,false,false)
  if plan.code==nil or plan.code==NULL then return plan.steps end
  return canon.array({})
end

function M.record(kind,lane_id,plan,now,extra)
  local out=canon.object({schema=1,kind=kind,lane_id=lane_id,phase='PLANNED',time=now,steps=plan.steps,undo=plan.undo,
    backup=plan.backup==nil and NULL or plan.backup,verified=false,note=NULL})
  for k,v in pairs(extra or {}) do out[k]=v end
  return out
end

local function with(rec,fields) local o=copy(rec);for k,v in pairs(fields) do o[k]=v end;return o end
local function save(io,rec)
  local ok,wrote=pcall(io.write,io.runtime..'/'..M.JOURNAL,canon.encode(rec))
  return ok and wrote==true
end
local function run_steps(io,steps)
  for _,a in ipairs(steps) do
    local ok,rc=pcall(io.exec,a,M.EXEC_SECONDS)
    local quiet=false;for _,x in ipairs(a) do if x=='-q' then quiet=true end end
    if not ok or rc==nil or (rc~=0 and not quiet) then return false end
  end
  return true
end

function M.rollback(io,rec,note)
  rec=with(rec,{phase='ROLLING-BACK',note=note})
  if not save(io,rec) then return with(rec,{phase='FAILED',note=note..'; journal write failed'}) end
  local ok=run_steps(io,rec.undo)
  rec=with(rec,{phase=ok and 'ROLLED-BACK' or 'FAILED',note=ok and note or note..'; rollback failed'})
  save(io,rec)
  return rec
end

function M.run(io,rec,verify)
  if rec.phase~='PLANNED' then return with(rec,{note='not planned'}) end
  rec=with(rec,{phase='APPLYING'})
  if not save(io,rec) then return with(rec,{phase='PLANNED',note='journal write failed, nothing changed'}) end
  if not run_steps(io,rec.steps) then return M.rollback(io,rec,'step failed') end
  rec=with(rec,{phase='VERIFYING'})
  if not save(io,rec) then return M.rollback(io,rec,'journal write failed') end
  local okv,good=pcall(verify)
  if not (okv and good==true) then
    -- verify() may name its reason (a catalogued PAIR-LANE-* code); the journal records it as the rollback note
    return M.rollback(io,rec,(okv and type(good)=='string' and good~='') and good or 'verification failed or timed out')
  end
  rec=with(rec,{phase='DONE',verified=true})
  save(io,rec)
  return rec
end

-- ---- a12-65 (lane_apply.py: the meaning): the repair move verified WITHOUT the supervisor's lock -------------------------
M.REPAIR='repair';M.VERIFY_SETTLE=5;M.REPAIR_WAIT=300;M.VERIFY_MAX=M.VERIFY_SECONDS+360  -- Nano X2: lane_apply.py VERIFY_MAX
M.REPAIR_OK='LANE-SERVER-REPAIR';M.LOG_NUMERIC={['LANE-SERVER-REPAIR']=' VPN-PAIR-375 (005-001-375)'};M.REPAIR_FAILED='LANE-SERVER-REPAIR-FAILED';M.REPAIR_EXHAUSTED='LANE-SERVER-REPAIR-EXHAUSTED'
local function tstamp(v) if type(v)=='boolean' then return nil end;local x=canon.number(v);if x and x==x and x<1e15 and x>-1e15 then return x end;return nil end
function M.is_async(rec)
  return type(rec)=='table' and rec~=NULL and rec.verify_async==true and (rec.phase=='VERIFYING' or rec.phase=='ROLLING-BACK')
end
function M.apply_async(io,rec,now,wireguard)
  if rec.phase~='PLANNED' then return with(rec,{note='not planned'}) end
  rec=with(rec,{phase='APPLYING'})
  if not save(io,rec) then return with(rec,{phase='PLANNED',note='journal write failed, nothing changed'}) end
  if not run_steps(io,rec.steps) then return M.rollback(io,rec,'step failed') end
  local t=tstamp(now) or 0
  rec=with(rec,{phase='VERIFYING',verify_async=true,changed_at=now,verify_deadline=t+M.VERIFY_SECONDS,
    handshake_deadline=wireguard and (t+sp.WG_HANDSHAKE_WAIT) or NULL})
  if not save(io,rec) then return M.rollback(io,rec,'journal write failed') end
  return rec
end
function M.verify_verdict(rec,rows,handshake,now)
  local changed,n=M.is_async(rec) and tstamp(rec.changed_at) or nil,tstamp(now)
  if not M.is_async(rec) or rec.phase~='VERIFYING' or changed==nil or n==nil then return 'wait' end
  local iface=rec.interface
  if type(rows)=='table' and rows~=NULL then
    for _,r in ipairs(rows) do
      local t=type(r)=='table' and r~=NULL and tstamp(r.time) or nil
      if t and r.interface==iface and t>changed+M.VERIFY_SETTLE and (r.code==nil or r.code==NULL or r.code=='') then return 'ok' end
    end
  end
  local limit=tstamp(rec.handshake_deadline)
  if rec.protocol=='wireguard' and handshake~=true and limit~=nil and n>=limit then return 'no-handshake' end
  -- Nano X2 (lane_apply.verify_verdict): a timeout needs a fresh failing row, else the hard limit VERIFY_MAX
  local fresh=false
  if type(rows)=='table' and rows~=NULL then
    for _,r in ipairs(rows) do
      local t=type(r)=='table' and r~=NULL and tstamp(r.time) or nil
      if t and r.interface==iface and t>changed+M.VERIFY_SETTLE then fresh=true end
    end
  end
  local deadline=tstamp(rec.verify_deadline)
  if deadline~=nil and n>=deadline and fresh then return 'timeout' end
  if n>=changed+M.VERIFY_MAX then return 'timeout' end
  return 'wait'
end
function M.verify_finish(rec,verdict,now)
  if verdict=='ok' then return with(rec,{phase='DONE',verified=true,verified_at=now,code=M.REPAIR_OK,note=NULL}) end
  if verdict=='no-handshake' or verdict=='timeout' then
    local note=verdict=='no-handshake' and sp.NO_HANDSHAKE or M.REPAIR_FAILED
    return with(rec,{phase='ROLLING-BACK',note=note,code=note,rollback_since=now})
  end
  return rec
end

function M.resume(io,rec)
  if type(rec)~='table' or rec==NULL or not M.PHASES[rec.phase] then return nil end
  if rec.phase=='PLANNED' then return with(rec,{phase='ROLLED-BACK',note='dropped before the first write'}) end
  if rec.phase=='APPLYING' or rec.phase=='VERIFYING' or rec.phase=='ROLLING-BACK' then return M.rollback(io,rec,'resumed after a restart') end
  return nil
end

function M.pending(rec)
  return type(rec)=='table' and rec~=NULL and (rec.phase=='PLANNED' or rec.phase=='APPLYING' or rec.phase=='VERIFYING'
    or rec.phase=='ROLLING-BACK' or rec.phase=='FAILED')
end

-- ---- step 3b part 2: the hand-off, the plan on the live rules and the pair session re-bind (owner 09.11.2026) ----
-- Twin of the same block of lane_apply.py (the meaning is documented there). The monitor hands an executable
-- dispatcher decision to the Auto supervisor (M.REQUEST, RAM); the supervisor acts on it once, inside its control lock,
-- while the pair rests, and re-binds its own session in the same lock. The journal lives on flash. Pure.
M.REQUEST='lane-request.json'
M.REQUEST_AGE=120
M.REBIND='PAIR-LANE-REBIND-FAILED'
M.KINDS={server=true,protocol=true,['return']=true}
M.TIMES_KEEP=10
M.CHECK_HOLD=3600  -- s a blocked check address keeps its country out of the free route (lane_free)
M.WINDOW=900
local RENAMED={'before','after','restored_order','restore_target_order','restore_before_order','restore_order_origin'}

local function is_int(v) return type(v)=='number' and v==v and v%1==0 and v<1e15 and v>-1e15 end
-- a time as JSON hands it over: canon.decode keeps a fractional number as a float wrapper (canon.number unwraps it)
local function tnum(v) if type(v)=='boolean' then return nil end;local x=canon.number(v);if x and x==x and x<1e15 and x>-1e15 then return x end;return nil end
local function stamp(v) return tnum(v)~=nil end
M.tnum=tnum
local function obj(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) end
local function arr(v) return type(v)=='table' and v~=NULL and (canon.is_array(v) or (next(v)==nil and not canon.is_object(v)) or v[1]~=nil) end
local function get(t,k) if obj(t) then local v=t[k];if v==NULL then return nil end;return v end;return nil end

function M.request(decision,now)
  if not obj(decision) or decision.execute~=true or not M.KINDS[decision.action] or not stamp(now) then return nil end
  local function n0(v) if v==nil then return NULL end;return v end
  local row=canon.object({time=now,lane_id=n0(get(decision,'lane_id')),action=decision.action,tunnel_id=n0(get(decision,'tunnel_id')),
    to_tunnel_id=n0(get(decision,'to_tunnel_id')),from=n0(get(decision,'from')),to=n0(get(decision,'to'))})
  -- free route (a12-19): the country change and the lane's check address travel with the hand-off (lane_free.after_apply)
  for _,key in ipairs({'country_change','free_route','check_url','purpose','verified'}) do  -- a12-71: verified = a fresh live WireGuard server, applied without a probe
    local v=get(decision,key);if v~=nil and v~=NULL then row[key]=v end
  end
  if get(decision,'reason')==M.REPAIR then row.reason=M.REPAIR end  -- a12-65: the dead-server repair
  return row
end

-- a12-65: a hand-off of the dead-server repair (a server move, reason 'repair')
function M.is_repair(row) return obj(row) and row.action=='server' and row.reason==M.REPAIR end

function M.request_valid(row,now,settings)
  settings=obj(settings) and settings or {}
  local ld=require('lane_dispatch')
  local chosen=ld.chosen(settings)  -- step 4: every lane of option lanes_auto
  local repair=M.is_repair(row) and ld.repair_on(settings)  -- a12-65: any lane while the repair is on (Nano F5)
  if settings.lanes~=true or (#chosen==0 and not repair) then return false end
  local t,n=tnum(get(row,'time')),tnum(now)
  if not obj(row) or t==nil or n==nil or n-t<0 or n-t>M.REQUEST_AGE then return false end
  local listed=repair
  if is_int(get(row,'lane_id')) then for _,x in ipairs(chosen) do if x==string.format('%d',row.lane_id) then listed=true end end
  else listed=false end
  if not listed or not M.KINDS[get(row,'action')] or not is_int(get(row,'tunnel_id')) then return false end
  if row.action=='server' then
    return sp.line_parts(get(row,'from'))~=nil and sp.line_parts(get(row,'to'))~=nil and row.from~=row.to
  end
  return is_int(get(row,'to_tunnel_id')) and row.to_tunnel_id~=row.tunnel_id
end

local function line(v)
  local g,i=sp.line_parts(v)
  if g==nil then return nil end
  return canon.object({group_id=g,profile_id=i})
end

function M.plan_for(text,row,lists,pair)
  local function refuse(code) return canon.object({code=code,kind=NULL,lane=canon.array({}),plan=NULL,verify=NULL}) end
  local rules=sp.parse_uci(type(text)=='string' and text or '')
  local byid={}
  for _,t in ipairs(sp.tunnels(rules)) do byid[t.tunnel_id]=t end
  local carrying=obj(row) and byid[get(row,'tunnel_id')] or nil
  if carrying==nil or carrying.interface==nil then return refuse('PAIR-LANE-RULE-MISSING') end
  if M.is_repair(row) then  -- a12-65: never a pair interface, an all-traffic rule or a rule without the kill switch
    local section=(rules.route_policy or {})[carrying.section]
    local rule=sp.rule_of(type(section)=='table' and section or nil,lists)
    local paired=false;for _,x in ipairs(type(pair)=='table' and pair or {}) do if x==carrying.interface then paired=true end end
    if paired or type(rule)~='table' or rule.kind=='all' or type(section)~='table' or section.killswitch~='1' then return refuse('PAIR-LANE-RULE-MISSING') end
  end
  if row.action=='server' then
    local previous,target=line(row.from),line(row.to)
    if previous==nil or target==nil or carrying.group_id~=previous.group_id or carrying.current_id~=previous.profile_id then return refuse('PAIR-LANE-STALE') end
    local plan=sp.switch_plan(carrying,target,true,true,false,false,1)
    local undo=M.server_undo(carrying,previous)
    if (plan.code~=nil and plan.code~=NULL) or #undo==0 then return refuse('PAIR-LANE-RULE-MISSING') end
    local tunnel=canon.object({tunnel_id=carrying.tunnel_id,section=carrying.section,protocol=carrying.protocol,interface=carrying.interface})
    local steps=canon.array({});for i,a in ipairs(plan.steps) do steps[i]=argv(a) end
    local back=canon.array({});for i,a in ipairs(undo) do back[i]=argv(a) end
    return canon.object({code=NULL,kind='server',lane=canon.array({carrying.section}),
      plan=canon.object({steps=steps,undo=back,backup=canon.object({tunnel=tunnel,from=previous,to=target})}),
      verify=canon.object({protocol=carrying.protocol,interface=carrying.interface,group_id=target.group_id,profile_id=target.profile_id})})
  end
  local other=byid[get(row,'to_tunnel_id')]
  if other==nil or other.interface==nil or other.group_id==nil or other.current_id==nil then return refuse('PAIR-LANE-RULE-MISSING') end
  local first,second=carrying.section,other.section
  local policy=rules.route_policy or {}
  if not same(M.identity_of(policy[first],lists),M.identity_of(policy[second],lists)) or type(policy[first])~='table' or type(policy[second])~='table'
    or policy[first].killswitch~='1' or policy[second].killswitch~='1' then return refuse('PAIR-LANE-NOT-ONE-LANE') end
  local plan=M.jump_plan(text,first,second)
  if plan.code~=NULL then return refuse(plan.code) end
  return canon.object({code=NULL,kind=row.action,lane=canon.array({first,second}),
    plan=canon.object({steps=plan.steps,undo=plan.undo,backup=plan.backup}),
    verify=canon.object({protocol=other.protocol,interface=other.interface,group_id=other.group_id,profile_id=other.current_id})})
end

function M.delta(before,after,lane,kind)
  local function pairs_ok(v)
    if not arr(v) then return false end
    for _,x in ipairs(v) do
      if not arr(x) or #x~=2 or type(x[1])~='string' or type(x[2])~='string' or x[1]=='' or x[2]=='' then return false end
    end
    return true
  end
  if not pairs_ok(before) or not pairs_ok(after) or #before~=#after or not arr(lane) or not M.KINDS[kind] then return nil end
  local nb,na,ib,ia,vb,va={},{},{},{},{},{}
  for i,x in ipairs(before) do if ib[x[1]] or vb[x[2]] then return nil end;nb[i]=x[1];ib[x[1]]=x[2];vb[x[2]]=true end
  for i,x in ipairs(after) do if ia[x[1]] or va[x[2]] then return nil end;na[i]=x[1];ia[x[1]]=x[2];va[x[2]]=true end
  for _,n in ipairs(nb) do if ia[n]==nil then return nil end end
  if #lane~=(kind=='server' and 1 or 2) then return nil end
  local inlane={}
  for _,n in ipairs(lane) do if ib[n]==nil or inlane[n] then return nil end;inlane[n]=true end
  for _,n in ipairs(nb) do if not inlane[n] and ib[n]~=ia[n] then return nil end end
  local expected={}
  if kind=='server' then for i,n in ipairs(nb) do expected[i]=n end
  else
    for _,n in ipairs(nb) do if n~=lane[2] then expected[#expected+1]=n end end
    for i,n in ipairs(expected) do if n==lane[1] then table.insert(expected,i,lane[2]);break end end
  end
  for i=1,#na do if na[i]~=expected[i] then return nil end end
  local map=canon.object({})
  for _,n in ipairs(lane) do if ib[n]~=ia[n] then map[ib[n]]=ia[n] end end
  local move=NULL
  if kind~='server' then move=canon.array({ia[lane[2]],ia[lane[1]]}) end
  return canon.object({map=map,move=move})
end

function M.transform(order,d)
  if not arr(order) or not obj(d) or not obj(d.map) then return nil end
  local out=canon.array({})
  for i,x in ipairs(order) do if type(x)~='string' then return nil end;local m=d.map[x];out[i]=type(m)=='string' and m or x end
  local move=d.move
  if move~=nil and move~=NULL then
    if not arr(move) or #move~=2 or move[1]==move[2] then return nil end
    local at={};for i,x in ipairs(out) do at[x]=i end
    if at[move[1]]==nil or at[move[2]]==nil then return nil end
    table.remove(out,at[move[1]])
    for i,x in ipairs(out) do if x==move[2] then table.insert(out,i,move[1]);break end end
  end
  local seen={};for _,x in ipairs(out) do if seen[x] then return nil end;seen[x]=true end
  return out
end

local function rebind_error() error(M.REBIND,0) end

function M.rebind(state,journal,live_order,live_hash,d)
  if not obj(state) or not obj(d) or type(live_hash)~='string' or not string.find(live_hash,'^[a-f0-9]+$') or #live_hash~=64 then rebind_error() end
  local roles=obj(state.policy_roles) and state.policy_roles or {}
  local pair={}
  for _,x in ipairs(arr(roles.generic_rules) and roles.generic_rules or {}) do pair[x]=true end
  if type(roles.source_rule)=='string' then pair[roles.source_rule]=true end
  if type(roles.target_rule)=='string' then pair[roles.target_rule]=true end
  local mapping=obj(d.map) and d.map or {}
  for k,v in pairs(mapping) do if pair[k] or pair[v] then rebind_error() end end
  if arr(d.move) then for _,x in ipairs(d.move) do if pair[x] then rebind_error() end end end
  local phase=obj(journal) and get(journal,'phase') or nil
  local server=d.move==nil or d.move==NULL
  if not arr(live_order) then rebind_error() end
  -- a12-65 (lane_apply.rebind: the meaning, Nano F1): a SERVER move is explained also on the reserve (COMMITTED /
  -- HELD-ON-RESERVE: the journal's after) or at rest with the two pair rules swapped; the session order is then its own renamed
  local held=phase=='COMMITTED' or phase=='HELD-ON-RESERVE'
  if phase~=nil and phase~='ROLLED-BACK' and not (server and held) then rebind_error() end
  local own=M.transform(state.order,d)
  local exact=own~=nil and same(own,live_order)
  if not exact then
    local expected=nil
    if server and held and arr(journal.after) then expected=journal.after
    elseif server and not held and arr(state.order) then
      local a,b=roles.source_rule,roles.target_rule
      local i,j
      for k,x in ipairs(state.order) do if x==a then i=k end;if x==b then j=k end end
      if a~=b and i~=nil and j~=nil then expected=copy(state.order);expected[i],expected[j]=expected[j],expected[i] end
    end
    if expected==nil or own==nil or not same(M.transform(expected,d),live_order) then rebind_error() end
  end
  local value=copy(state);local previous=value.policy_hash
  value.order=exact and copy(live_order) or own;value.policy_hash=live_hash
  local selected=value.selected_policy
  if obj(selected) and arr(selected.order) then
    local order=M.transform(selected.order,d)
    if order==nil then rebind_error() end
    selected.order=order;selected.hash=live_hash
  end
  if phase==nil then return value,nil end
  local renamed=copy(journal)
  local function follow(holder,key)
    if obj(holder) and arr(holder[key]) then
      local order=M.transform(holder[key],d)
      if order==nil then rebind_error() end
      holder[key]=order
    end
  end
  for _,key in ipairs(RENAMED) do follow(renamed,key) end
  for _,key in ipairs({'before','after'}) do follow(renamed.restore_order_step,key) end
  for _,key in ipairs({'session_order','primary_order'}) do follow(renamed.pair_transition,key) end
  if renamed.hash==previous then renamed.hash=live_hash end
  return value,renamed
end

M.ABORTED='PAIR-LANE-ABORTED-BY-OWNER'
M.UNKNOWN='PAIR-LANE-PROFILE-UNKNOWN'
M.BACKOFF_FIRST=300;M.BACKOFF_MAX=3600
M.VERIFY='verification failed or timed out'  -- a12-54: rolled back because the new route did not verify
M.PAIR_DAMAGED='PAIR-LANE-PAIR-DAMAGED'  -- a12-59 (W5): after a lane server change the pair's rule or interface differs: undone, the lane paused
local REFUSALS={['PAIR-LANE-RULE-MISSING']=true,['PAIR-LANE-RULE-ORDER']=true,['PAIR-LANE-STALE']=true,['PAIR-LANE-NOT-ONE-LANE']=true}
local function paused(note)
  if type(note)~='string' then return false end
  if note==M.UNKNOWN or note==M.VERIFY then return true end
  return note:sub(1,10)=='PAIR-LANE-' and note~=M.ABORTED and not REFUSALS[note]
end

-- step 4 (lane_apply.fold / lane_memory): the per-lane memory the next record carries, and one lane's memory
function M.fold(previous)
  previous=obj(previous) and previous or {}
  local out=canon.object({})
  if obj(previous.lanes) then
    for k,v in pairs(previous.lanes) do if type(k)=='string' and obj(v) then out[k]=canon.decode(canon.encode(v)) end end
  end
  if is_int(previous.lane_id) then
    local own=canon.object({})
    local c=previous[previous.phase=='DONE' and 'carrying_after' or 'carrying']
    if c==1 or c==2 then own.carrying=c end
    if tnum(previous.retry_after)~=nil then own.retry_after=previous.retry_after end
    if is_int(previous.backoff) and paused(previous.note) then own.backoff=previous.backoff;own.backoff_note=previous.note end
    out[string.format('%d',previous.lane_id)]=own
  end
  return out
end
function M.lane_memory(rec,lane_id)
  rec=obj(rec) and rec or {}
  if not is_int(lane_id) then return canon.object({}) end
  if rec.lane_id==lane_id then return M.fold(rec)[string.format('%d',lane_id)] or canon.object({}) end
  local entry=obj(rec.lanes) and rec.lanes[string.format('%d',lane_id)] or nil
  if obj(entry) then return entry end
  return canon.object({})
end

function M.backoff(previous,lane_id,note,now)
  local n=tnum(now)
  if not paused(note) or n==nil then return canon.object({}) end
  previous=obj(previous) and previous or {}
  local memory=M.lane_memory(previous,lane_id)
  local last=memory.backoff
  local was=memory.backoff_note;if was==nil then was=M.UNKNOWN end
  if was~=note then last=nil end
  local seconds=M.BACKOFF_FIRST
  if is_int(last) and last>0 then seconds=math.min(M.BACKOFF_MAX,2*last) end
  return canon.object({backoff=seconds,retry_after=n+seconds})
end

function M.journal_context(rec,lane_id,now)
  rec=obj(rec) and rec or {}
  local times=canon.array({})
  local n=tnum(now)
  if n and arr(rec.times) then
    for _,x in ipairs(rec.times) do local t=tnum(x);if t and n-t>=0 and n-t<M.WINDOW then times[#times+1]=x end end
  end
  local memory=M.lane_memory(rec,lane_id)  -- step 4: the lane's own record, or its entry in the record's map
  local carrying=NULL
  if memory.carrying==1 or memory.carrying==2 then carrying=memory.carrying end
  local retry=NULL
  if tnum(memory.retry_after)~=nil then retry=memory.retry_after end
  local out=canon.object({apply_pending=M.pending(rec)==true,lane_times=times,lane_carrying=carrying,lane_retry_after=retry})
  -- free route (a12-19): the country whose check address the lane's last apply found blocked, for CHECK_HOLD s
  local check=rec.lane_id==lane_id and rec.check or nil
  if obj(check) and check.state=='blocked' and type(check.country)=='string' and check.country~='' and tnum(rec.time)~=nil and n
     and n-tnum(rec.time)>=0 and n-tnum(rec.time)<M.CHECK_HOLD then out.lane_check_blocked=check.country end
  return out
end

function M.times_after(rec,now)
  rec=obj(rec) and rec or {}
  local kept={}
  local n=tnum(now)
  if n and arr(rec.times) then for _,x in ipairs(rec.times) do local t=tnum(x);if t and n-t>=0 and n-t<M.WINDOW then kept[#kept+1]=x end end end
  kept[#kept+1]=now
  local out=canon.array({})
  for i=math.max(1,#kept-M.TIMES_KEEP+1),#kept do out[#out+1]=kept[i] end
  return out
end

return M
