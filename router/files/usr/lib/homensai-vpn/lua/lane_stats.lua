-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_stats.lua: lane statistics for the page "Многополосный режим" (owner spec "Статистика полос", 12.11.2026).
-- Lua twin of lane_stats.py (shared cases router/tests/lane_stats_cases.json). Pure logic, no I/O, never raises on
-- junk input. stats(view, history, now): view = status.lanes (lanes.view), history = the public history
-- (native_history public / history_public: events, detail_days, event_history_truncated).
-- Single source of readings: counts and whole-second sums of the given events, RTT samples by nearest rank.
-- Window [now - detail_days*86400, now]. An event belongs to a lane when one of its profile ids is a server of the
-- ladder; a reading's interface must be the lane's tunnel. Switches: counted_metrics 'committed'; reason country /
-- protocol / server / other. Route step after committed / rolled-back events; reserve_s while step >= 2, minutes
-- without VPN from BLOCKED spans; unknown step never counted. Failures by code family; informational codes skipped.
local canon=require('canon')

local M={}
local NULL=canon.null
M.SCHEMA=1;M.MAX_SWITCHES=20;M.DAY=86400;M.MAX_DAYS=30;M.MAX_LANE_ID=2^31
M.REASONS={'server','protocol','country','other'}
M.INFO_CODES={['OPERATOR-MANUAL']=true,['OPERATOR-RETURN']=true,['PRIMARY-STABLY-RECOVERED']=true,['TRIAL-PASSED']=true}
local STATES={up=true,down=true,idle=true,unknown=true}
local LIMIT=2^53

local function n0(v) if v==nil then return NULL end;return v end
local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function num(v)
  local x
  if type(v)=='number' then x=v elseif type(v)=='table' and v~=NULL and canon.is_float(v) then x=v.value end
  if type(x)~='number' or x~=x or x>=1e15 or x<=-1e15 then return nil end
  return x
end
local function int(v) if type(v)=='number' and v%1==0 and v>-LIMIT and v<LIMIT then return v end;return nil end
local function whole(v) local x=num(v);if x and x>0 then return math.floor(x) end;return 0 end
local function str(v) if type(v)=='string' then return v end;return nil end
local function text(v)
  if type(v)=='string' and #v>=1 and #v<=96 and not string.find(v,'[^A-Za-z0-9_:%.%-]') then return v end
  return nil
end
local function code(v)
  if type(v)=='string' and #v>=1 and #v<=96 and not string.find(v,'[^A-Z0-9_%-]') then return v end
  return nil
end
local function country(v) if type(v)=='string' and string.find(v,'^[A-Z][A-Z]$') then return v end;return nil end

-- the saved event-time HTTPS RTT reading (native_history.clean_transition_latency), or nil
local function sample(raw)
  raw=dict(raw)
  local profile,interface,delay,stamp=text(raw.profile),text(raw.interface),num(raw.rtt_ms),num(raw.time)
  if raw.metric~='https-rtt-ms' or profile==nil or interface==nil or delay==nil or stamp==nil then return nil end
  if delay<0 or delay>600000 then return nil end
  if stamp==0 then stamp=0 end  -- -0 and 0 are one time (Python compares them equal)
  return {profile=profile,interface=interface,rtt_ms=delay,time=stamp,generation=text(raw.generation) or ''}
end

local function event(raw,index)
  local stamp=num(raw.time)
  if stamp==nil then return nil end
  local state=code(raw.state)
  local codes={}
  for _,c in ipairs(list(raw.codes)) do if code(c) then codes[#codes+1]=c end end
  local source,target=text(raw.source),text(raw.target)
  local origin,destination=text(raw.from_profile_id),text(raw.destination_profile_id)
  local latency=sample(raw.latency)
  local web=dict(raw.website_response)
  local web_profile,web_interface=text(web.profile),text(web.interface)
  local ids={}
  for _,i in ipairs({source or false,target or false,origin or false,destination or false,latency and latency.profile or false,web_profile or false}) do
    if i then ids[#ids+1]=i end
  end
  local readings={}
  if latency then readings[latency.profile]=latency.interface end
  if web_profile and web_interface and readings[web_profile]==nil then readings[web_profile]=web_interface end
  local metrics={}
  for _,m in ipairs(list(raw.counted_metrics)) do if type(m)=='string' then metrics[m]=true end end
  if destination==nil then
    if state=='COMMITTED' then destination=target elseif state=='ROLLED-BACK' then destination=source end
  end
  if origin==nil and destination~=nil then
    if destination==target then origin=source elseif destination==source then origin=target end
  end
  return {index=index,time=stamp,sequence=int(raw.sequence),state=state,codes=codes,ids=ids,readings=readings,
    switch=metrics.committed==true,route=(metrics.committed==true or metrics.rollbacks==true),
    from=origin,to=destination,latency=latency}
end

local function ladder_of(lane)
  local out={}
  for _,p in ipairs(list(lane.protocols)) do
    if is_dict(p) then
      local position=int(p.position)
      if position and position>=1 then
        local servers={}
        for _,s in ipairs(list(p.servers)) do
          if is_dict(s) and text(s.profile_id) then
            servers[#servers+1]={profile_id=s.profile_id,country=country(s.country),current=s.current==true}
          end
        end
        local state='unknown'
        if type(p.state)=='string' and STATES[p.state] then state=p.state end
        out[#out+1]={position=position,protocol=text(p.protocol),tunnel_id=int(p.tunnel_id),interface=text(p.interface),
          state=state,servers=servers}
      end
    end
  end
  return out
end

-- (step, server) of the first ladder step holding the profile; a reading's interface must be that step's tunnel
local function resolve(ladder,ident,interface)
  if ident==nil then return nil end
  for _,p in ipairs(ladder) do
    if interface==nil or p.interface==interface then
      for _,s in ipairs(p.servers) do if s.profile_id==ident then return p,s end end
    end
  end
  return nil
end

local function holds(ladder,e)
  for _,i in ipairs(e.ids) do if resolve(ladder,i,e.readings[i]) then return true end end
  return false
end

local function percentile(sorted,share)
  local rank=math.floor((share*#sorted+99)/100)
  if rank<1 then rank=1 end
  return whole(sorted[rank])
end

local function card_of(lane,lane_id,events,now)
  local ladder=ladder_of(lane)
  local mine={}
  for _,e in ipairs(events) do if holds(ladder,e) then mine[#mine+1]=e end end
  local by_reason=canon.object({server=0,protocol=0,country=0,other=0})
  local switches,families={},canon.object({})
  local blocked,reserve,position=0,0,nil
  for k,e in ipairs(mine) do
    if e.route then
      local p=resolve(ladder,e.to,e.readings[e.to])
      position=p and p.position or nil
    end
    if e.switch then
      local fp,fs=resolve(ladder,e.from,e.readings[e.from])
      local tp,ts=resolve(ladder,e.to,e.readings[e.to])
      if fp or tp then
        local reason='other'
        if fp and tp then
          if fs.country and ts.country and fs.country~=ts.country then reason='country'
          elseif fp.position~=tp.position then reason='protocol'
          elseif e.from~=e.to then reason='server' end
        end
        by_reason[reason]=by_reason[reason]+1
        switches[#switches+1]=canon.object({time=whole(e.time),sequence=n0(e.sequence),from=n0(e.from),to=n0(e.to),
          from_position=n0(fp and fp.position or nil),to_position=n0(tp and tp.position or nil),
          from_country=n0(fs and fs.country or nil),to_country=n0(ts and ts.country or nil),reason=reason})
      end
    end
    local following=mine[k+1]
    local until_time=now
    if following then until_time=following.time end
    local span=whole(until_time-e.time)
    if e.state=='BLOCKED' then blocked=blocked+span
    elseif position and position>=2 then reserve=reserve+span end
    for _,c in ipairs(e.codes) do
      if not M.INFO_CODES[c] then
        local family=string.match(c,'^[^%-]*')
        if family and family~='' then families[family]=(families[family] or 0)+1 end
      end
    end
  end
  local seen,values={},{}
  for _,e in ipairs(events) do
    local s=e.latency
    if s and resolve(ladder,s.profile,s.interface) then
      local key=s.profile..'\n'..s.interface..'\n'..string.format('%.17g',s.time)..'\n'..s.generation
      if not seen[key] then seen[key]=true;values[#values+1]=s.rtt_ms end
    end
  end
  table.sort(values)
  local latency=canon.object({count=#values,p50_ms=NULL,p95_ms=NULL})
  if #values>0 then latency.p50_ms=percentile(values,50);latency.p95_ms=percentile(values,95) end
  local current,current_id=NULL,NULL
  for _,p in ipairs(ladder) do
    if p.state=='up' then
      for _,s in ipairs(p.servers) do
        if s.current then
          current=canon.object({profile_id=s.profile_id,position=p.position,protocol=n0(p.protocol),country=n0(s.country)})
          current_id=s.profile_id
          break
        end
      end
      break
    end
  end
  local last_event,last_time=NULL,NULL
  local le=mine[#mine]
  if le then
    local codes=canon.array({})
    for i,c in ipairs(le.codes) do codes[i]=c end
    last_time=whole(le.time)
    last_event=canon.object({time=last_time,sequence=n0(le.sequence),state=n0(le.state),codes=codes})
  end
  local rule=NULL
  if is_dict(lane.rule) then
    rule=canon.object({kind=n0(str(lane.rule.kind)),from_count=n0(int(lane.rule.from_count)),to_count=n0(int(lane.rule.to_count))})
  end
  local free=int(lane.free_route)
  if free~=0 and free~=1 and free~=2 then free=nil end
  local ladder_out=canon.array({})
  for i,p in ipairs(ladder) do
    local servers=canon.array({})
    for j,s in ipairs(p.servers) do servers[j]=canon.object({profile_id=s.profile_id,country=n0(s.country),current=s.current}) end
    ladder_out[i]=canon.object({position=p.position,protocol=n0(p.protocol),tunnel_id=n0(p.tunnel_id),state=p.state,servers=servers})
  end
  local recent=canon.array({})
  for i=math.max(1,#switches-M.MAX_SWITCHES+1),#switches do recent[#recent+1]=switches[i] end
  local card=canon.object({lane_id=lane_id,purpose=n0(str(lane.purpose)),character=n0(str(lane.character)),
    standard=lane.standard==true,mode=n0(str(lane.mode)),rule=rule,free_route=n0(free),lamp=n0(str(lane.lamp)),
    ladder=ladder_out,current=current,events=#mine,
    switches=canon.object({count=#switches,by_reason=by_reason,last=recent}),
    minutes_without_vpn=math.floor(blocked/60),reserve_s=reserve,latency=latency,failures=families,last_event=last_event})
  return card,current_id,last_time,#switches,math.floor(blocked/60)
end

-- the page's multi-lane statistics (see lane_stats.py); never raises, never invents a reading
function M.stats(view,history,now)
  view=dict(view);history=dict(history)
  now=num(now) or 0
  local days=int(history.detail_days)
  if days and (days<1 or days>M.MAX_DAYS) then days=nil end
  local low=nil
  if days then low=now-days*M.DAY end
  local events={}
  for index,raw in ipairs(list(history.events)) do
    if is_dict(raw) then
      local e=event(raw,index)
      if e and (low==nil or e.time>=low) and e.time<=now then events[#events+1]=e end
    end
  end
  table.sort(events,function(a,b)
    if a.time~=b.time then return a.time<b.time end
    local sa,sb=a.sequence or -1,b.sequence or -1
    if sa~=sb then return sa<sb end
    return a.index<b.index end)
  local summary,cards,taken=canon.array({}),canon.object({}),{}
  for _,lane in ipairs(list(view.lanes)) do
    if is_dict(lane) then
      local id=int(lane.lane_id)
      if id and id>0 and id<M.MAX_LANE_ID then
        local key=string.format('%d',id)
        if not taken[key] then
          taken[key]=true
          local card,current_id,last_time,count,minutes=card_of(lane,id,events,now)
          cards[key]=card
          summary[#summary+1]=canon.object({lane_id=id,purpose=card.purpose,character=card.character,lamp=card.lamp,
            current=current_id,last_event_time=last_time,switches=count,minutes_without_vpn=minutes})
        end
      end
    end
  end
  local window_from=NULL
  if low then window_from=whole(low) end
  return canon.object({schema=M.SCHEMA,time=whole(now),
    window=canon.object({days=n0(days),from=window_from,to=whole(now)}),
    events=#events,events_truncated=history.event_history_truncated==true,summary=summary,lanes=cards})
end

return M
