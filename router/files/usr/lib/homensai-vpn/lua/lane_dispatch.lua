-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_dispatch.lua: Lanes, mode 1 step 3 - the shared dispatcher for ONE extra lane beside the pair. Lua twin of
-- lane_dispatch.py (shared cases router/tests/lane_dispatch_cases.json; the reasons and the order of the checks are
-- documented there). Pure logic, no I/O. Step 3b part 2 (owner 09.11.2026): an action that passed every guard is
-- executable (execute true); the monitor hands it to the Auto supervisor (lane_apply.REQUEST), which applies it inside
-- its control lock with the pair session re-bound, verifies the lane and rolls back on failure. A jump or a return
-- changes only the order and the enable flag of the two rules of the lane (needs_rule_order). Lanes off: nothing runs.
local canon=require('canon')
local M={}
local NULL=canon.null
M.BUDGET=3;M.WINDOW=900;M.RETURN_STABLE=300;M.WAN_FRESH=120
M.PAIR_BUSY={ARMED=true,APPLYING=true,['WAIT-CLIENT']=true,RESTORING=true}
-- step 4: Auto for all lanes, characters (lane_dispatch.py: the meaning)
M.MAX_LANES=8
M.CHARACTERS={stable={return_stable=900,confirm=2,faster=false,same_country=true,priority=0},
  normal={return_stable=300,confirm=1,faster=false,same_country=false,priority=1},
  fast={return_stable=120,confirm=1,faster=true,same_country=false,priority=2}}

local function words(v)
  local out={}
  if type(v)~='string' then return out end
  for w in string.gmatch((string.gsub(v,',',' ')),'%S+') do out[#out+1]=w end
  return out
end
function M.chosen(settings)
  local out,seen={},{}
  for _,w in ipairs(words(type(settings)=='table' and settings.lanes_auto or nil)) do
    if #w<=9 and string.find(w,'^[0-9]+$') and not seen[w] then seen[w]=true;out[#out+1]=w end
  end
  local cut={};for i=1,math.min(#out,M.MAX_LANES) do cut[i]=out[i] end
  return cut
end
function M.character(settings,lane_id)
  for _,w in ipairs(words(type(settings)=='table' and settings.lanes_character or nil)) do
    local lid,name=string.match(w,'^([^:]*):(.*)$')
    if lid==tostring(lane_id) and M.CHARACTERS[name] then return name end
  end
  return 'normal'
end
function M.country(location)
  if type(location)~='string' then return nil end
  local head=string.match(location,'^([^,]*)') or ''
  head=string.match(head,'^[ \t]*(.-)[ \t]*$')
  head=string.gsub(head,'%u',string.lower)
  if head=='' then return nil end
  return head
end

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function num(v)
  local x=type(v)~='boolean' and canon.number(v) or nil
  if x==nil or x~=x or x>=1e15 or x<=-1e15 then return nil end
  return x
end
local function floor(v) local x=num(v);if x==nil then return nil end;return math.floor(x) end
local function n0(v) if v==nil then return NULL end;return v end

function M.budget_used(times,now)
  local n=0
  for _,t in ipairs(list(times)) do local x=num(t);if x and now-x>=0 and now-x<M.WINDOW then n=n+1 end end
  return n
end

local function result(action,reason,lane_id,extra)
  local out=canon.object({action=action,reason=reason,lane_id=n0(lane_id),tunnel_id=NULL,from=NULL,to=NULL,to_tunnel_id=NULL,
    needs_rule_order=false,execute=false,queued=NULL})
  for k,v in pairs(extra or {}) do out[k]=v end
  return out
end
local function answering(p)
  for _,s in ipairs(list(p.servers)) do if is_dict(s) and s.alive==true then return true end end
  return false
end

-- the dispatcher's view of the pass from the status alone (lane_dispatch.context: the same)
function M.context(status,vendor_busy)
  status=is_dict(status) and status or {}
  local native=is_dict(status.native_failover) and status.native_failover or {}
  local history=is_dict(status.native_history) and status.native_history or {}
  local times=canon.array({})
  for _,e in ipairs(list(history.events)) do if is_dict(e) and num(e.time)~=nil then times[#times+1]=e.time end end
  local wan=nil
  for _,e in ipairs(list(status.events)) do
    if is_dict(e) and type(e.code)=='string' and string.sub(e.code,1,4)=='WAN-' and num(e.time)~=nil then
      if wan==nil or num(e.time)>num(wan) then wan=e.time end
    end
  end
  return canon.object({pair_state=type(native.state)=='string' and native.state or NULL,vendor_busy=vendor_busy==true,
    switch_times=times,wan_event=n0(wan)})
end

-- the decision for one chosen lane (lane_id; nil: the first of lanes_auto) and the dispatcher memory
-- {lane_id, carrying, p1_up_since, down_passes} for the next pass
function M.decide(view,settings,ctx,now,memory,lane_id_arg)
  settings=is_dict(settings) and settings or {};ctx=is_dict(ctx) and ctx or {};memory=is_dict(memory) and memory or {}
  now=num(now) or 0
  -- a12-58 (W4): the budget counts lane applies only (all lanes, the lane journal); pair transitions (switch_times) do not
  local used=M.budget_used(ctx.lane_times,now)
  local budget=canon.object({used=used,limit=M.BUDGET,window=M.WINDOW})
  local ids=M.chosen(settings)
  local chosen=lane_id_arg~=nil and tostring(lane_id_arg) or (ids[1] or '')
  local listed=false;for _,x in ipairs(ids) do if x==chosen then listed=true end end
  local name=listed and M.character(settings,chosen) or nil
  local rules=M.CHARACTERS[name or 'normal']
  local function done(r,keep)
    r.budget=budget;r.time=n0(floor(now));r.character=n0(name)
    return r,keep or canon.object({lane_id=NULL,carrying=NULL,p1_up_since=NULL,down_passes=NULL})
  end
  if settings.lanes~=true or chosen=='' or not listed then return done(result('none','off')) end
  local lanes=is_dict(view) and list(view.lanes) or {}
  local lane=nil
  for _,l in ipairs(lanes) do if is_dict(l) and tostring(l.lane_id)==chosen then lane=l;break end end
  local lane_id=tonumber(chosen)
  if lane==nil then return done(result('none','not-found',lane_id)) end
  if lane.standard==true then return done(result('none','standard',lane_id)) end
  local protocols={}
  for _,p in ipairs(list(lane.protocols)) do if is_dict(p) then protocols[#protocols+1]=p end end
  if #protocols==0 then return done(result('none','not-found',lane_id)) end
  for _,p in ipairs(protocols) do if p.killswitch~=true then return done(result('none','no-killswitch',lane_id)) end end
  local first,other=protocols[1],protocols[2]
  local mine=memory.lane_id==lane_id
  -- after a verified jump or return the lane journal names the carrying protocol (the live rule order)
  local known=(ctx.lane_carrying==1 or ctx.lane_carrying==2) and ctx.lane_carrying or nil
  local on_second
  if known~=nil then on_second=other~=nil and known==2
  else on_second=other~=nil and ((mine and memory.carrying==2) or (first.state=='idle' and other.state=='up')) end
  local carrying=on_second and other or first
  local since=nil
  if mine and not (memory.p1_up_since==nil or memory.p1_up_since==NULL) then since=memory.p1_up_since end
  if first.state=='up' then if since==nil then since=floor(now) end else since=nil end
  local passes=0
  if mine and type(memory.down_passes)=='number' then passes=memory.down_passes end
  if carrying.state=='down' then passes=math.min(passes+1,99) else passes=0 end
  local keep=canon.object({lane_id=lane_id,carrying=on_second and 2 or 1,p1_up_since=n0(since),down_passes=passes})
  local every_down,anything=#lanes>0,false
  for _,l in ipairs(lanes) do
    if not (is_dict(l) and l.lamp=='r') then every_down=false end
    if is_dict(l) then for _,p in ipairs(list(l.protocols)) do if is_dict(p) and answering(p) then anything=true end end end
  end
  local wan_at=num(ctx.wan_event)
  if (every_down and not anything) or (wan_at~=nil and now-wan_at>=0 and now-wan_at<=M.WAN_FRESH) then return done(result('wait','wan',lane_id),keep) end
  local advice={}
  for _,a in ipairs(list(lane.advice)) do if is_dict(a) then advice[#advice+1]=a end end
  local function current(p)
    if not is_dict(p) then return nil end
    for _,s in ipairs(list(p.servers)) do if is_dict(s) and s.current==true then return s end end
    return nil
  end
  -- a12-65: a server that did not come up after a change is not chosen again (ctx repair: server_pick.rejected)
  local skip={}
  do
    local rep=is_dict(ctx.repair) and ctx.repair[tostring(carrying.tunnel_id)] or nil
    if is_dict(rep) then for _,x in ipairs(list(rep.rejected)) do if type(x)=='string' then skip[x]=true end end end
  end
  local function same_country_target(p)
    local cur=current(p);local home=cur and M.country(cur.location) or nil
    if home==nil then return nil end
    for _,s in ipairs(list(p.servers)) do
      if is_dict(s) and s.current~=true and s.alive==true and M.country(s.location)==home and not skip[s.profile] then return s end
    end
    return nil
  end
  local lf=require('lane_free')
  local frs=lf.free_settings(settings,lane_id)
  local free_open=frs.free_route>=1  -- a Stable lane stores a level only after the owner's confirmation
  local function want()
    if carrying==other and first.state=='up' and since~=nil and floor(now)-since>=rules.return_stable then
      return result('return','return',lane_id,{tunnel_id=n0(other.tunnel_id),to_tunnel_id=n0(first.tunnel_id),needs_rule_order=true})
    end
    if carrying.state~='down' then
      if rules.faster then
        for _,a in ipairs(advice) do
          if a.level=='server' and a.reason=='faster' and a.tunnel_id==carrying.tunnel_id and not (type(a.to)=='string' and skip[a.to]) then  -- Nano D5
            return result('server','faster',lane_id,{tunnel_id=n0(carrying.tunnel_id),from=n0(a.from),to=n0(a.to)})
          end
        end
      end
      return result('none','healthy',lane_id,{tunnel_id=n0(carrying.tunnel_id)})
    end
    if passes<rules.confirm then return result('wait','confirming',lane_id,{tunnel_id=n0(carrying.tunnel_id)}) end
    if rules.same_country then
      local target=same_country_target(carrying)
      if target~=nil then
        return result('server','server',lane_id,{tunnel_id=n0(carrying.tunnel_id),from=n0(current(carrying).profile),to=n0(target.profile)})
      end
    else
      for _,a in ipairs(advice) do
        if a.level=='server' and a.tunnel_id==carrying.tunnel_id and not (type(a.to)=='string' and skip[a.to]) then
          return result('server','server',lane_id,{tunnel_id=n0(carrying.tunnel_id),from=n0(a.from),to=n0(a.to)})
        end
      end
    end
    if carrying==first then
      for _,a in ipairs(advice) do
        if a.level=='protocol' and a.tunnel_id==carrying.tunnel_id then
          if rules.same_country and not free_open then  -- owner 12.11.2026: a confirmed free route lifts the country rule
            local to=nil;for _,p in ipairs(protocols) do if p.tunnel_id==a.to_tunnel_id then to=p end end
            local x,y=current(first),current(to)
            local cx=x and M.country(x.location) or nil
            if cx==nil or y==nil or cx~=M.country(y.location) then return result('wait','country',lane_id,{tunnel_id=n0(carrying.tunnel_id)}) end
          end
          return result('protocol','protocol',lane_id,{tunnel_id=n0(first.tunnel_id),to_tunnel_id=n0(a.to_tunnel_id),needs_rule_order=true})
        end
      end
    end
    return result('wait','blocked',lane_id,{tunnel_id=n0(carrying.tunnel_id)})
  end
  local r=want()
  -- free route (a12-19, lane_free.lua; lane_dispatch.py: the same): 'blocked' or a Stable 'country' becomes a server move
  -- inside the carrying tunnel when the lane holds free_route >= 1
  if r.reason=='blocked' or r.reason=='country' then
    local move=nil
    if free_open then move=lf.free_move(lane,lanes,frs,carrying,now,type(ctx.lane_check_blocked)=='string' and ctx.lane_check_blocked or nil) end
    if move~=nil then
      r=result('server','free-route',lane_id,{tunnel_id=n0(carrying.tunnel_id),from=move.from,to=move.to,country_change=move.country_change,
        free_route=move.free_route,check_url=frs.check_url,purpose=frs.purpose})
    end
  end
  -- a12-70 (Nano f632590d X2; lane_dispatch.py): a server move inside an OpenVPN tunnel waits out ACCOUNT-SESSION-LIMIT-SUSPECTED
  if r.action=='server' then
    local reps=is_dict(ctx.repair) and ctx.repair[tostring(r.tunnel_id)] or nil
    local hold=is_dict(reps) and num(reps.account_until) or nil
    if hold~=nil and now<hold then return done(result('wait','account',lane_id,{tunnel_id=n0(r.tunnel_id),queued='server',['until']=hold}),keep) end
  end
  if r.action=='server' or r.action=='protocol' or r.action=='return' then
    -- one apply at a time (the pair supervisor or the GL switch is applying), then the shared budget
    if ctx.apply_pending==true then return done(result('wait','apply-pending',lane_id,{queued=r.action}),keep) end
    local retry=num(ctx.lane_retry_after)
    if retry~=nil and now<retry then return done(result('wait','backoff',lane_id,{queued=r.action}),keep) end
    if M.PAIR_BUSY[ctx.pair_state] then return done(result('wait','pair-busy',lane_id,{queued=r.action}),keep) end
    if ctx.vendor_busy==true then return done(result('wait','vendor-busy',lane_id,{queued=r.action}),keep) end
    if used>=M.BUDGET then return done(result('wait','budget',lane_id,{queued=r.action}),keep) end
    r.execute=true
  end
  return done(r,keep)
end

-- a12-65 (owner 21.11.2026; lane_dispatch.py: the meaning of D1-D5, the target and the guards): the dead-server repair of
-- a lane - option lane_server_repair, absent = on - only with option lanes on, independent of lanes_auto and server_pick
M.REPAIR_CONFIRM=2;M.REPAIR_MIN_DOWN=20;M.REPAIR_DWELL=120;M.REPAIR_RECOVER=60
M.DATA_SILENT_FRESH=300  -- a12-70: s a TUNNEL-DATA-SILENT verdict of the round on the lane's current server counts (lane_dispatch.py)
-- a12-71 (owner 23.11.2026, the golden rule: first every server INSIDE the channel, only then another channel/protocol;
-- lane_dispatch.py: the meaning): VERIFIED_FRESH s - a server that answered the background check of a round this young is applied
-- without a probe of its own; CODE_NO_LIVE / CODE_EXHAUSTED - the honest codes of an empty channel; CHANNEL_EMPTY - the waits that
-- open the second stage (another protocol of the lane, only when the lane's own rules allow it)
M.VERIFIED_FRESH=180
M.CODE_NO_LIVE='SERVER-DEAD-NO-ALTERNATIVE';M.CODE_EXHAUSTED='LANE-SERVER-REPAIR-EXHAUSTED';M.CODE_STALE='LANE-AUTO-NOT-FOUND'
M.CHANNEL_EMPTY={['no-server']=true,['no-spare']=true,exhausted=true,limit=true}
function M.repair_on(settings)
  return is_dict(settings) and settings.lanes==true and settings.lane_server_repair~=false and settings.lane_server_repair~='0'
end

-- per tunnel (key: the tunnel id as text): measured_at of the server block, left / last_change / rejected / exhausted_until
-- of the server change memory (lane_dispatch.repair_context)
function M.repair_context(picked,state,now)
  local sp=require('server_pick')
  local out=canon.object({});now=num(now) or 0
  state=is_dict(state) and state or {}
  local history=is_dict(state.changes) and state.changes or canon.object({})
  for _,t in ipairs(is_dict(picked) and list(picked.tunnels) or {}) do
    local tid=is_dict(t) and t.tunnel_id or nil
    if type(tid)=='number' and tid%1==0 then
      local left,times=sp.changes_left(history,tid,now)
      local last,lastv=nil,nil
      for _,x in ipairs(times) do local v=num(x);if v~=nil and (last==nil or v>last) then last,lastv=v,x end end
      out[string.format('%d',tid)]=canon.object({measured_at=n0(num(t.measured_at) and t.measured_at or nil),left=left,last_change=n0(lastv),
        rejected=sp.rejected(state,tid,now),exhausted_until=n0(sp.exhausted(state,tid,now))})
      -- a12-71 (owner 23.11.2026, golden rule): GL's own list of this tunnel in file order (lane_dispatch.py: repair_context 'list')
      local names=canon.array({})
      for _,c in ipairs(list(t.candidates)) do if is_dict(c) and type(c.profile)=='string' then names[#names+1]=c.profile end end
      if #names>0 then out[string.format('%d',tid)].list=names end
      -- a12-70 (lane_dispatch.py): while ACCOUNT-SESSION-LIMIT-SUSPECTED holds an OpenVPN lane's repair waits it out
      local hold=t.protocol=='openvpn' and sp.account_until(state,now) or nil
      if hold~=nil then out[string.format('%d',tid)].account_until=hold end
      -- a12-71: the time of the newest failed move of this tunnel (a rejection): a failed move does not start the dwell of the next try
      local prefix=string.format('%d',tid)..':'
      local failed=nil
      for k,v in pairs(sp.rejections(state,now)) do
        local x=type(v)~='boolean' and canon.number(v) or nil
        if string.sub(k,1,#prefix)==prefix and x~=nil and (failed==nil or x>failed) then failed=x end
      end
      if failed~=nil then out[string.format('%d',tid)].rejected_at=failed end
      local silent=t.data_silent  -- a12-70: the round found the current server sending without receiving (TUNNEL-DATA-SILENT)
      if is_dict(silent) and type(silent.profile)=='string' and num(silent.time)~=nil then
        out[string.format('%d',tid)].data_silent=canon.object({profile=silent.profile,time=num(silent.time)})
      end
    end
  end
  return out
end

-- The owner's setting server_order: 'list' (the next server of GL's own list after the failed one, wrapping) or 'fastest' (DEFAULT: the next live
-- server with the lowest latency). Everything else is 'fastest'. Python: lane_dispatch.server_order; server_pick.order_name is the same reading.
function M.server_order(settings) return (type(settings)=='table' and settings.server_order=='list') and 'list' or 'fastest' end
M.NO_LIVE_NUMERIC='VPN-SRV-059, 005-010-059'
M.NO_LIVE_TEXT={['no-server']='every other server of the channel list is dead, rejected, or on the host of a failed channel',
  ['no-spare']='the channel list holds no other server'}
-- a12-71 (stand -71d P4: SERVER-DEAD-NO-ALTERNATIVE was only in status.lanes.dispatches[].code, never in the log): ONE log line per lane
-- episode of an empty channel - lines, seen': seen = {lane id text: true} of the lanes that carried the code on the previous pass; a lane that
-- keeps the code logs nothing again, a lane that lost it and gets it again is a new episode. Python: lane_dispatch.no_live_lines.
function M.no_live_lines(decisions,seen)
  seen=is_dict(seen) and seen or {}
  local lines,now={},canon.object({})
  for _,d in ipairs(list(decisions)) do
    if is_dict(d) and d.code==M.CODE_NO_LIVE and type(d.lane_id)=='number' and d.lane_id%1==0 then
      local key=string.format('%d',d.lane_id)
      now[key]=true
      if not seen[key] then
        lines[#lines+1]=string.format('%s (%s): lane %s tunnel %s: no live server is left in the channel (%s); the lane waits and looks again',
          M.CODE_NO_LIVE,M.NO_LIVE_NUMERIC,key,type(d.tunnel_id)=='number' and string.format('%d',d.tunnel_id) or 'None',
          M.NO_LIVE_TEXT[d.reason] or M.NO_LIVE_TEXT['no-server'])
      end
    end
  end
  return lines,now
end

local function host_of(s) return require('server_pick').host_of(s) end

-- a12-72 (lane_dispatch.py decide_repair: the meaning): standby=true decides the lane member that does NOT carry the lane, with its own memory
-- ('repair:<lane id>:standby') and the same rules; the decision names member 'standby'
function M.decide_repair(view,settings,ctx,now,memory,lane_id_arg,standby)
  settings=is_dict(settings) and settings or {};ctx=is_dict(ctx) and ctx or {};memory=is_dict(memory) and memory or {}
  now=num(now) or 0
  local used=M.budget_used(ctx.lane_times,now)
  local budget=canon.object({used=used,limit=M.BUDGET,window=M.WINDOW})
  local chosen=lane_id_arg~=nil and tostring(lane_id_arg) or ''
  if not (#chosen>=1 and #chosen<=9 and string.find(chosen,'^[0-9]+$')) then chosen='' end
  local name=M.character(settings,chosen)
  local function blank() return canon.object({lane_id=NULL,down_since=NULL,down_passes=NULL,up_since=NULL,recovered_at=NULL}) end
  local function done(r,keep)
    r.budget=budget;r.time=n0(floor(now));r.character=name
    if standby==true then r.member='standby' end
    return r,keep or blank()
  end
  if not M.repair_on(settings) or chosen=='' then return done(result('none','repair-off',chosen~='' and tonumber(chosen) or nil)) end
  local lanes=is_dict(view) and list(view.lanes) or {}
  local lane=nil
  for _,l in ipairs(lanes) do if is_dict(l) and tostring(l.lane_id)==chosen then lane=l;break end end
  local lid=tonumber(chosen)
  if lane==nil then return done(result('none','not-found',lid)) end
  local protocols={}
  for _,p in ipairs(list(lane.protocols)) do if is_dict(p) then protocols[#protocols+1]=p end end
  local rule=is_dict(lane.rule) and lane.rule or {}
  local paired=false;for _,p in ipairs(protocols) do if not (p.role==nil or p.role==NULL) then paired=true end end
  if lane.standard==true or rule.kind=='all' or paired then return done(result('none','standard',lid)) end
  if #protocols==0 then return done(result('none','not-found',lid)) end
  for _,p in ipairs(protocols) do if p.killswitch~=true then return done(result('none','no-killswitch',lid)) end end
  local first,other=protocols[1],protocols[2]
  local known=(ctx.lane_carrying==1 or ctx.lane_carrying==2) and ctx.lane_carrying or nil
  local on_second
  -- Nano D4 (lane_dispatch.decide_repair): protocol 1 idle and protocol 2 up OR down -> protocol 2 carries
  if known~=nil then on_second=other~=nil and known==2 else on_second=other~=nil and first.state=='idle' and (other.state=='up' or other.state=='down') end
  local carrying=on_second and other or first
  if standby==true then
    -- a12-72: the member the lane does NOT run on (a lane of one protocol has none)
    carrying=on_second and first or other
    if carrying==nil then return done(result('none','healthy',lid)) end
  end
  local mine=memory.lane_id==lid
  local state=carrying.state
  -- a12-70 (lane_dispatch.py: the meaning): TUNNEL-DATA-SILENT of the round on the carrying tunnel's CURRENT server is a failed lane
  local reps=is_dict(ctx.repair) and ctx.repair[tostring(carrying.tunnel_id)] or nil
  local silent=is_dict(reps) and is_dict(reps.data_silent) and reps.data_silent or {}
  local mark=carrying.current
  for _,s in ipairs(list(carrying.servers)) do if is_dict(s) and s.current==true then mark=s.profile;break end end
  local stime=num(silent.time)
  local quiet=state~='down' and type(mark)=='string' and silent.profile==mark and stime~=nil and now-stime>=0 and now-stime<=M.DATA_SILENT_FRESH
  if quiet then state='down' end
  local function q_(t) if quiet then t.signal=require('server_pick').DATA_SILENT end;return t end
  local recovered=mine and num(memory.recovered_at) or nil
  local since,passes,up
  if state=='down' then
    local before=mine and num(memory.down_since) or nil
    local was=mine and num(memory.up_since) or nil
    if before==nil and was~=nil and floor(now)-was>=M.REPAIR_RECOVER then recovered=floor(now) end
    since=before~=nil and before or floor(now)
    local p0=(mine and type(memory.down_passes)=='number' and memory.down_passes%1==0) and memory.down_passes or 0
    passes=math.min(p0+1,99);up=nil
  else
    since=nil;passes=0
    if state=='up' then up=(mine and num(memory.up_since)~=nil) and num(memory.up_since) or floor(now) else up=nil end
  end
  local keep=canon.object({lane_id=lid,down_since=n0(since),down_passes=passes,up_since=n0(up),recovered_at=n0(recovered)})
  local tid=carrying.tunnel_id
  if state~='down' then return done(result('none','healthy',lid,{tunnel_id=n0(tid)}),keep) end
  local every_down,anything=#lanes>0,false
  local pair=nil
  for _,l in ipairs(lanes) do
    if not (is_dict(l) and l.lamp=='r') then every_down=false end
    if is_dict(l) then
      for _,p in ipairs(list(l.protocols)) do if is_dict(p) and answering(p) then anything=true end end
      if pair==nil and l.standard==true then pair=l end
    end
  end
  local pair_seen,pair_downs,pair_ups=false,false,false
  if pair~=nil then
    for _,p in ipairs(list(pair.protocols)) do
      if is_dict(p) then pair_seen=true;if p.state=='down' then pair_downs=true end;if p.state=='up' then pair_ups=true end end
    end
  end
  local wan_at=num(ctx.wan_event)
  if (every_down and not anything) or (wan_at~=nil and now-wan_at>=0 and now-wan_at<=M.WAN_FRESH) or (pair_seen and pair_downs and not pair_ups) then
    return done(result('wait','wan',lid,{tunnel_id=n0(tid)}),keep)
  end
  if passes<M.REPAIR_CONFIRM or floor(now)-since<M.REPAIR_MIN_DOWN then return done(result('wait','confirming',lid,q_({tunnel_id=n0(tid)})),keep) end
  local rep=is_dict(ctx.repair) and ctx.repair[tostring(tid)] or nil
  rep=is_dict(rep) and rep or {}
  -- a12-70 (lane_dispatch.py): the account is suspected busy - the OpenVPN lane waits for the account pause, no server is tried
  local hold=num(rep.account_until)
  if hold~=nil and now<hold then return done(result('wait','account',lid,q_({tunnel_id=n0(tid),['until']=hold})),keep) end
  local measured=num(rep.measured_at)
  -- a12-71 (stand -70 B4 ovpn: the lane was never asked): TUNNEL-DATA-SILENT is found by the very round that measures the lane's
  -- servers (the same time), so that round can never be later than the failure it opened (`since` = the pass that read it): the
  -- repair waited for a SECOND round, longer than a block of 105 s. The round of the verdict is the measurement.
  local round_ok=measured~=nil and (measured>=since or (quiet and stime~=nil and measured>=stime))
  if not round_ok then return done(result('wait','measuring',lid,{tunnel_id=n0(tid)}),keep) end
  -- a12-71 (owner 23.11.2026, golden rule; Python twin: decide_repair): the repair of a failed lane walks through every server of the channel - the
  -- exhaustion (exhausted_until) and the hourly limit (left) do not stop it; both belong to the change to a better server only
  local servers={}
  for _,s in ipairs(list(carrying.servers)) do if is_dict(s) then servers[#servers+1]=s end end
  local cur=nil;for _,s in ipairs(servers) do if s.current==true then cur=s;break end end
  local home=cur and M.country(cur.location) or nil
  local host=host_of(cur)
  local skip={};for _,x in ipairs(list(rep.rejected)) do if type(x)=='string' then skip[x]=true end end
  -- A-DESIGN §7.7: the hosts of the current servers of every failed protocol of the view are never a target
  local dead={}
  for _,l in ipairs(lanes) do
    if is_dict(l) then
      for _,p in ipairs(list(l.protocols)) do
        if is_dict(p) and p.state=='down' then
          for _,s in ipairs(list(p.servers)) do if is_dict(s) and s.current==true then local h=host_of(s);if h~=nil then dead[h]=true end;break end end
        end
      end
    end
  end
  -- a12-71 (owner 23.11.2026, golden rule; stand -71d P4 WG-1 skipped GL's No.2; Python twin: decide_repair): EVERY server of the lane's channel
  -- in the order of GL's own list (No.1, No.2, No.3 ... the file of the tunnel's profiles, `list` of repair_context): the server AFTER the failed
  -- one first, wrapping round the end of the list; the latency order of the view (rank) never jumps over an earlier entry. A fresh live server
  -- (answered the background check of a round <= VERIFIED_FRESH s ago) is applied without a probe, an unchecked one (alive unknown) is probed by
  -- the apply: the liveness only decides whether a probe is needed, never the order. A known-dead one (alive false), a rejected one and a host
  -- of a failed channel are skipped.
  -- The owner's setting server_order (23.11.2026, 15:42): 'fastest' (default) - the view's own order: live servers first, by latency, then the
  -- unchecked ones; 'list' - GL's own list, the server after the failed one, wrapping (stand -71d P4 WG-1: fastest took No.3 before No.2).
  local function eligible(s)
    local h=host_of(s)
    return s.current~=true and s.alive~=false and s.switchable~=false and not (type(s.profile)=='string' and skip[s.profile])
       and (host==nil or h==nil or h~=host) and not (h~=nil and dead[h])
  end
  local function first_of(list)  -- the owner's country first; a Stable lane never leaves it
    if home~=nil then for _,s in ipairs(list) do if M.country(s.location)==home then return s end end end
    if name~='stable' then return list[1] end
    return nil
  end
  local goal
  if M.server_order(settings)=='list' then
    local pos={};local count=0
    for _,x in ipairs(list(rep.list)) do if type(x)=='string' and pos[x]==nil then pos[x]=count;count=count+1 end end
    local keyed={}
    for i,s in ipairs(servers) do keyed[#keyed+1]={s=s,k=(type(s.profile)=='string' and pos[s.profile]) or (count+i),i=i} end
    table.sort(keyed,function(a,b) if a.k~=b.k then return a.k<b.k end;return a.i<b.i end)
    local here=nil;for i,x in ipairs(keyed) do if x.s.current==true then here=i;break end end
    local walk={}
    if here~=nil then
      for i=here+1,#keyed do walk[#walk+1]=keyed[i].s end
      for i=1,here-1 do walk[#walk+1]=keyed[i].s end
    else for _,x in ipairs(keyed) do walk[#walk+1]=x.s end end
    local items={}
    for _,s in ipairs(walk) do if eligible(s) then items[#items+1]=s end end
    goal=first_of(items)
  else
    local live,unchecked={},{}
    for _,s in ipairs(servers) do if eligible(s) then if s.alive==true then live[#live+1]=s else unchecked[#unchecked+1]=s end end end
    goal=first_of(live) or first_of(unchecked)
  end
  -- WireGuard only: an OpenVPN move has no probe session at all (Help, a12-69: one session per host per ~60 s), its light checks stay.
  -- a12-72 (lane_dispatch.py: the meaning): the `alive` of a WireGuard CANDIDATE is a ping, never a handshake - it never skips the probe; only a
  -- row with a real handshake proof (`proven` true) is applied without one
  local verified=goal~=nil and goal.proven==true and carrying.protocol=='wireguard' and measured~=nil and now-measured>=0 and now-measured<=M.VERIFIED_FRESH
  local origin=cur and cur.profile or carrying.current
  if goal==nil or type(origin)~='string' then
    local spare=false;for _,s in ipairs(servers) do if s.current~=true then spare=true end end
    return done(result('wait',spare and 'no-server' or 'no-spare',lid,{tunnel_id=n0(tid),code=M.CODE_NO_LIVE}),keep)
  end
  local r=result('server','repair',lid,q_({tunnel_id=n0(tid),from=origin,to=n0(goal.profile),verified=verified}))
  local q={queued='server',tunnel_id=n0(tid)}
  if ctx.apply_pending==true then return done(result('wait','apply-pending',lid,q),keep) end
  local retry=num(ctx.lane_retry_after)
  if retry~=nil and now<retry then return done(result('wait','backoff',lid,q),keep) end
  if M.PAIR_BUSY[ctx.pair_state] then return done(result('wait','pair-busy',lid,q),keep) end
  if ctx.vendor_busy==true then return done(result('wait','vendor-busy',lid,q),keep) end
  local last=num(rep.last_change)
  -- a12-71: the dwell protects a move that worked; a move that failed (rejected after it) is followed by the next server at once
  local failed=num(rep.rejected_at)
  if last~=nil and now-last>=0 and now-last<M.REPAIR_DWELL and not (failed~=nil and failed>=last) then return done(result('wait','dwell',lid,q),keep) end
  if used>=M.BUDGET then return done(result('wait','budget',lid,q),keep) end
  r.execute=true
  return done(r,keep)
end

-- every lane of lanes_auto decided, then ONE apply at a time by priority (lane_dispatch.decide_all: the meaning); a12-65:
-- with the repair on every other non-standard lane gets decide_repair (memory 'repair:<lane id>'), a chosen lane whose own
-- rules end in 'blocked'/'country' takes its repair move instead
function M.decide_all(view,settings,ctx,now,memories,contexts)
  local ids=M.chosen(settings)
  memories=is_dict(memories) and memories or {};contexts=is_dict(contexts) and contexts or {}
  ctx=is_dict(ctx) and ctx or {}
  local out,keep=canon.array({}),canon.object({})
  local index={}
  local since={}
  for i,lid in ipairs(ids) do
    index[lid]=i
    local localctx={};for k,v in pairs(ctx) do localctx[k]=v end
    if is_dict(contexts[lid]) then for k,v in pairs(contexts[lid]) do localctx[k]=v end end
    local d,m=M.decide(view,settings,localctx,now,memories[lid],lid)
    out[#out+1]=d;keep[lid]=m
  end
  if M.repair_on(settings) then
    for _,lane in ipairs(is_dict(view) and list(view.lanes) or {}) do
      if is_dict(lane) and lane.standard~=true and type(lane.lane_id)=='number' and lane.lane_id%1==0 then
        local lid=string.format('%d',lane.lane_id)
        local localctx={};for k,v in pairs(ctx) do localctx[k]=v end
        if is_dict(contexts[lid]) then for k,v in pairs(contexts[lid]) do localctx[k]=v end end
        local d,m=M.decide_repair(view,settings,localctx,now,memories['repair:'..lid],lid)
        keep['repair:'..lid]=m;since[lid]=num(m.down_since)
        -- a12-72 (lane_dispatch.py: the meaning): the carrying member is healthy - the member that does NOT carry the lane is looked at too
        if d.reason=='healthy' then
          local sd,sm=M.decide_repair(view,settings,localctx,now,memories['repair:'..lid..':standby'],lid,true)
          if num(sm.down_since)~=nil or (type(sm.down_passes)=='number' and sm.down_passes>0) then keep['repair:'..lid..':standby']=sm end  -- kept only while it fails
          local r=sd.reason
          if not (r=='healthy' or r=='wan' or r=='standard' or r=='repair-off' or r=='no-killswitch' or r=='not-found') then
            d=sd;since[lid]=num(sm.down_since)
          end
        end
        if index[lid]~=nil then
          local at=index[lid]
          local own=out[at]
          if (own.reason=='blocked' or own.reason=='country') and d.action=='server' then out[at]=d
          elseif own.reason=='blocked' and M.CHANNEL_EMPTY[d.reason] then out[at]=d  -- a12-71: the honest reason (no live server in the channel)
          elseif M.server_order(settings)=='list' and own.action=='server' and own.reason=='server'
                  and not (d.reason=='wan' or d.reason=='repair-off' or d.reason=='standard' or d.reason=='no-killswitch' or d.reason=='not-found' or d.reason=='healthy') then
            -- a12-71 laneorder (owner 23.11.2026 15:42, server_order 'list'; lane_dispatch.py: the meaning): a FAILED server of a lanes_auto lane is
            -- replaced like any lane's: the next server of GL's list after the failed one (decide_repair), not the latency advice of the lane's own
            -- rules; the waits of the repair (measuring round, confirming, dwell, queue) and an empty channel are the honest answer too (Nano X3)
            out[at]=d
          elseif own.reason=='healthy' and d.action=='server' and d.signal==require('server_pick').DATA_SILENT then
            out[at]=d  -- a12-70 TUNNEL-DATA-SILENT: the own rules know nothing of it, the lane sends into a black hole (Nano laneorder X4)
          elseif own.reason=='healthy' and d.member=='standby' then
            out[at]=d  -- a12-72: the own rules look at the carrying member only; the standby member of the lane failed (its repair or its honest wait)
          elseif own.action=='protocol' and (d.action=='server' or (d.action=='wait' and not M.CHANNEL_EMPTY[d.reason]
                  and d.reason~='wan' and d.reason~='repair-off' and d.reason~='standard' and d.reason~='no-killswitch' and d.reason~='not-found')) then
            -- a12-71 (owner 23.11.2026, golden rule): another protocol only after EVERY server of this channel was tried
            out[at]=d
          end
        else out[#out+1]=d end
      end
    end
  end
  local order={};for i,d in ipairs(out) do order[tostring(d.lane_id)]=i end
  local ready={}
  for i,d in ipairs(out) do if d.execute==true then ready[#ready+1]={d=d,i=i} end end
  table.sort(ready,function(a,b)
    local pa,pb=M.CHARACTERS[a.d.character].priority,M.CHARACTERS[b.d.character].priority
    if pa~=pb then return pa<pb end
    local la,lb=tostring(a.d.lane_id),tostring(b.d.lane_id)
    local ca,cb=index[la]~=nil and 0 or 1,index[lb]~=nil and 0 or 1
    if ca~=cb then return ca<cb end
    local sa=index[la]~=nil and index[la] or (since[la] or 0)
    local sb=index[lb]~=nil and index[lb] or (since[lb] or 0)
    if sa~=sb then return sa<sb end
    return order[la]<order[lb]
  end)
  for k=2,#ready do
    local d=ready[k].d
    local q=result('wait','lane-queued',d.lane_id,{queued=d.action,tunnel_id=d.tunnel_id})
    q.budget=d.budget;q.time=d.time;q.character=d.character
    out[ready[k].i]=q
  end
  -- a12-71: a lanes_auto id that is no lane any more (GL renumbered it, the lane was deleted) is named honestly (LANE-AUTO-NOT-FOUND) and
  -- never takes the main decision: the primary is the executable one, else the first decision of a lane that exists
  local present={}
  for _,l in ipairs(is_dict(view) and list(view.lanes) or {}) do if is_dict(l) then present[tostring(l.lane_id)]=true end end
  local stale=canon.array({})
  for _,lid in ipairs(ids) do
    if not present[lid] then
      stale[#stale+1]=lid
      local at=index[lid];out[at].code=M.CODE_STALE;out[at].stale=true
    end
  end
  local primary
  if #ready>0 then primary=ready[1].d
  else
    for _,d in ipairs(out) do if d.stale~=true then primary=d;break end end
    if primary==nil then primary=out[1] end
    if primary==nil then primary=(M.decide(view,settings,ctx,now,nil)) end
  end
  local res=canon.object({decisions=out,primary=primary})
  if #stale>0 then res.stale=stale end
  -- free route level 2 (a12-19): the donor DECISION for the chosen lanes with free_route 2, never applied here
  local borrowed=require('lane_free').borrow(view,settings,now)
  if borrowed~=nil then res.borrow=borrowed end
  return res,keep
end

return M
