-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lanes.lua: Lanes, mode 1 "GL auto-built ladders", step 1 "only watch" (docs/architecture/LANES-GL-2026-11-09.ru.md).
-- Lua twin of lanes.py - the same proposal and ladder statistics (shared cases router/tests/lanes_cases.json). Pure
-- logic, no I/O and no writes of any kind: the monitor calls view() once per pass with what the pass already has and
-- publishes status.lanes (read-only, the existing status RPC). Single source of readings: tunnels, rules, servers,
-- providers, addresses and latency from the server_pick block; channel state from the monitor rows (the
-- accounting.track_activity rule); per server time and failures from accounting activity; reserve / no-VPN time of the
-- standard lane from reliability.route_history; switches from native_history weekly; server changes and the last
-- event from status.events. Lane -> protocol -> server; the same rule signature = one lane; WireGuard protocol 1,
-- OpenVPN protocol 2, the pair's own order in its lane; lane id = tunnel_id of protocol 1; servers by server_pick.rank.
-- The pair's lane is managed by the pair ('pair'), the others only shown ('observe'); switching is always false here.
local canon=require('canon')
local sp=require('server_pick')

local M={}
local NULL=canon.null
M.PLACE_KEYS={'endpoint_ip','endpoint_more','country','city','place','endpoint_live'}
M.SCHEMA=1;M.STEP=2;M.MAX_LANES=8;M.FRESH=90;M.ROUTE_DAY=86400;M.WEEK_DAYS=7
M.DOWN_CODES={['VPN-001']=true,['VPN-003']=true,['DNS-001']=true,['VPN-MTU']=true}
local KIND_ORDER={all=0,targets=1,devices=2,vlan=3,mixed=4}
local PROTOCOL_ORDER={wireguard=1,openvpn=2}
local ROUTE_KINDS={'source','target','switching','down','blocked','off','unknown'}

local function n0(v) if v==nil then return NULL end;return v end
local function none(v) return v==nil or v==NULL end
local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function num(v)
  local x=type(v)~='boolean' and canon.number(v) or nil
  if x==nil or x~=x or x>=1e15 or x<=-1e15 then return nil end
  return x
end
local function int(v) return type(v)=='number' and v%1==0 and v==v and v~=math.huge and v~=-math.huge and v or nil end
local function whole(v) local x=num(v);if x and x>0 then return math.floor(x) end;return 0 end
function M.permille(part,total) if total<=0 then return NULL end;return math.floor((part*1000+math.floor(total/2))/total) end
local permille=M.permille

-- up / down / idle / unknown of one monitor check row (accounting.track_activity), unknown when older than FRESH
function M.channel_state(row,now)
  if not is_dict(row) then return 'unknown' end
  local stamp=num(row.time)
  if stamp==nil or not (now-stamp>=0 and now-stamp<=M.FRESH) then return 'unknown' end
  if type(row.interface)~='string' or row.interface=='' then return 'idle' end
  local code=row.code
  if code==nil or code==NULL or code=='' or code==false then return 'up' end
  if M.DOWN_CODES[code] then return 'down' end
  return 'unknown'
end

-- whole seconds up/down/unknown and failures/connections of one server over its stored days (sorted, per day)
function M.server_activity(activity,identifier)
  local out=canon.object({up_s=0,down_s=0,unknown_s=0,failures=0,connections=0})
  local days=dict(dict(dict(activity)[identifier]).days)
  local keys={};for k in pairs(days) do if type(k)=='string' then keys[#keys+1]=k end end
  table.sort(keys)
  for _,day in ipairs(keys) do
    local row=dict(days[day])
    out.up_s=out.up_s+whole(row.up);out.down_s=out.down_s+whole(row.down);out.unknown_s=out.unknown_s+whole(row.unknown)
    out.failures=out.failures+whole(row.failures);out.connections=out.connections+whole(row.connections)
  end
  out.availability_pm=permille(out.up_s,out.up_s+out.down_s)
  return out
end

-- whole seconds per route kind of the last 24 h (reliability.route_history), the number of 'down' episodes, seen
function M.route_seconds(reliability,now)
  local out={};for _,k in ipairs(ROUTE_KINDS) do out[k]=0 end
  local episodes,seen=0,false
  for _,row in ipairs(list(dict(dict(reliability).route_history).segments)) do
    if is_dict(row) and type(row.kind)=='string' and out[row.kind]~=nil then
      local start,finish=num(row.start),num(row['end'])
      if start~=nil and finish~=nil and finish>=start and finish>=now-M.ROUTE_DAY then
        seen=true
        out[row.kind]=out[row.kind]+whole(finish-math.max(start,now-M.ROUTE_DAY))
        if row.kind=='down' then episodes=episodes+1 end
      end
    end
  end
  return out,episodes,seen
end

local function profile_id(protocol,line)
  local g,i=sp.line_parts(line)
  if not g then return nil end
  return sp.profile_id(protocol,g,i)
end

-- the auto-built ladders (a PROPOSAL: the operator confirms in a later step), or nil without the server block
function M.proposal(picked,settings)
  if not is_dict(picked) or type(picked.tunnels)~="table" or picked.tunnels==NULL or canon.is_object(picked.tunnels) or canon.is_float(picked.tunnels) then return nil end
  settings=dict(settings)
  local anchors={}
  for _,role in ipairs({'source','target'}) do
    local v=settings['plan_'..role..'_tunnel']
    if type(v)=='string' and v~='' then anchors[v]=role end
  end
  local groups,order={},{}
  for _,t in ipairs(list(picked.tunnels)) do
    if is_dict(t) and PROTOCOL_ORDER[t.protocol] and int(t.tunnel_id) then
      local rule=is_dict(t.rule) and t.rule or nil
      local key=rule and ('rule:'..tostring(rule.signature)) or ('tunnel:'..string.format('%d',t.tunnel_id))
      if not groups[key] then groups[key]={};order[#order+1]=key end
      groups[key][#groups[key]+1]=t
    end
  end
  local function role(t) if type(t.interface)=='string' then return anchors[t.protocol..':'..t.interface] end;return nil end
  local lanes={}
  for group,key in ipairs(order) do
    local keyed={}
    for index,t in ipairs(groups[key]) do
      local r=role(t)
      keyed[#keyed+1]={t=t,r=(r=='source' and 0) or (r=='target' and 1) or 2,p=PROTOCOL_ORDER[t.protocol],id=t.tunnel_id,i=index}
    end
    table.sort(keyed,function(a,b)
      if a.r~=b.r then return a.r<b.r end;if a.p~=b.p then return a.p<b.p end
      if a.id~=b.id then return a.id<b.id end;return a.i<b.i end)
    local protocols,standard,kinds=canon.array({}),false,{}
    for position,k in ipairs(keyed) do
      local t=k.t
      if role(t) then standard=true end
      kinds[t.protocol]=true
      local plain={}
      for _,c in ipairs(list(t.candidates)) do
        if is_dict(c) then
          local alive=nil;if c.alive==true or c.alive==false then alive=c.alive end
          plain[#plain+1]={c=c,alive=alive,latency_ms=num(c.latency_ms)}
        end
      end
      local servers=canon.array({})
      for index,row in ipairs(sp.rank(plain)) do
        local c=row.c
        servers[index]=canon.object({order=index,profile=n0(c.profile),profile_id=n0(profile_id(t.protocol,c.profile)),
          location=n0(c.location),endpoint=n0(c.endpoint),latency_ms=n0(c.latency_ms),alive=n0(c.alive),current=c.profile==t.current})
        -- server display standard (server_place.lua): the place fields of the published candidate, as they are
        for _,key in ipairs(M.PLACE_KEYS) do servers[index][key]=n0(c[key]) end
        if c.switchable==false then servers[index].switchable=false end  -- a12-65: a peer without its data is never a repair target
      end
      local rule=is_dict(t.rule) and t.rule or nil
      local rule_enabled,killswitch=NULL,NULL
      if rule then rule_enabled,killswitch=rule.enabled,rule.killswitch end
      protocols[position]=canon.object({position=position,protocol=t.protocol,tunnel_id=t.tunnel_id,interface=n0(t.interface),
        role=n0(role(t)),current=n0(t.current),provider=n0(t.provider),rule_enabled=n0(rule_enabled),killswitch=n0(killswitch),servers=servers})
    end
    local first=keyed[1].t
    local rule=is_dict(first.rule) and first.rule or nil
    local distinct=0;for _ in pairs(kinds) do distinct=distinct+1 end
    lanes[#lanes+1]={group=group,lane=canon.object({lane_id=first.tunnel_id,standard=standard,mode=standard and 'pair' or 'observe',
      rule=rule and canon.object({kind=rule.kind,from_count=rule.from_count,to_count=rule.to_count,signature=rule.signature,list=rule.list,slot=rule.slot,targets=rule.targets,from_key=rule.from_key}) or NULL,
      purpose=NULL,character='normal',swappable=distinct>=2,protocols=protocols})}
  end
  local any=false
  for _,x in ipairs(lanes) do if x.lane.standard then any=true end end
  if not any then
    -- no pair chosen yet: the first all-traffic lane is the standard one (today's pair once chosen)
    for _,x in ipairs(lanes) do
      if is_dict(x.lane.rule) and x.lane.rule.kind=='all' then x.lane.standard=true;x.lane.mode='pair';break end
    end
  end
  table.sort(lanes,function(a,b)
    local sa,sb=a.lane.standard and 0 or 1,b.lane.standard and 0 or 1
    if sa~=sb then return sa<sb end
    local ka=KIND_ORDER[is_dict(a.lane.rule) and a.lane.rule.kind or '']or 9
    local kb=KIND_ORDER[is_dict(b.lane.rule) and b.lane.rule.kind or '']or 9
    if ka~=kb then return ka<kb end
    if a.lane.lane_id~=b.lane.lane_id then return a.lane.lane_id<b.lane.lane_id end
    return a.group<b.group end)
  local out=canon.array({})
  for i=1,math.min(#lanes,M.MAX_LANES) do out[i]=lanes[i].lane end
  return out
end

-- step 2 "only advise" (lanes.advise in Python: the reasons): server_pick.decide per protocol, protocol 1 blocked or
-- failing while another protocol works, every protocol down = most likely the internet. Shown, never done.
M.ADVICE_KEYS={'level','reason','position','protocol','tunnel_id','from','to','to_location','from_ms','to_ms',
  'to_position','to_protocol','to_tunnel_id','dead'}
local function item(level,reason,fields)
  local out=canon.object({})
  for _,k in ipairs(M.ADVICE_KEYS) do out[k]=NULL end
  for k,v in pairs(fields or {}) do out[k]=v end
  out.level,out.reason=level,reason
  return out
end
local function answering(p) for _,s in ipairs(p.servers) do if s.alive==true then return true end end;return false end
function M.advise(lane)
  local out=canon.array({})
  local protocols=lane.protocols
  for _,p in ipairs(protocols) do
    local target=sp.decide(p.servers)
    if target~=nil then
      local current=nil
      for _,s in ipairs(p.servers) do if s.current==true then current=s;break end end
      local reason=(current==nil and 'no-current') or (current.alive==false and 'current-dead') or (current.alive~=true and 'current-unmeasured') or 'faster'
      out[#out+1]=item('server',reason,{position=p.position,protocol=p.protocol,tunnel_id=p.tunnel_id,
        from=current and current.profile or NULL,to=target.profile,to_location=n0(target.location),
        from_ms=current and n0(current.latency_ms) or NULL,to_ms=n0(target.latency_ms)})
    end
  end
  if #protocols>=2 then
    local first=protocols[1]
    local to=nil
    for i=2,#protocols do local p=protocols[i];if to==nil and (p.state=='up' or answering(p)) then to=p end end
    if first.state=='down' and to and not answering(first) then
      local dead=0;for _,s in ipairs(first.servers) do if s.alive==false then dead=dead+1 end end
      out[#out+1]=item('protocol',dead>=2 and 'protocol-blocked' or 'protocol-failing',{position=first.position,protocol=first.protocol,
        tunnel_id=first.tunnel_id,to_position=to.position,to_protocol=to.protocol,to_tunnel_id=to.tunnel_id,dead=dead})
    end
  end
  if #protocols>0 then
    local all=true
    for _,p in ipairs(protocols) do if p.state~='down' or answering(p) then all=false end end
    if all then out[#out+1]=item('lane','all-down') end
  end
  return out
end

M.CHECK_LIMIT=4  -- lane interfaces checked per pass

-- a12-57 (W2; Python twin lanes.check_targets): the interfaces of the enabled lane protocols that no monitor row covers
-- (the pair has its rows), for the monitor's own check - the same probe as the pair rows. Only with option lanes on.
-- a12-65 (A-DESIGN §4.1; lanes.failed_lane_interfaces: the meaning): the interfaces of the lane check rows whose code is a
-- down code (DOWN_CODES), sorted and unique; CHECK-LIMIT, an empty code or anything else is not a failure
function M.failed_lane_interfaces(lane_checks)
  local out,seen={},{}
  for _,row in ipairs(list(lane_checks)) do
    if is_dict(row) and type(row.interface)=='string' and row.interface~='' and M.DOWN_CODES[row.code] and not seen[row.interface] then
      seen[row.interface]=true;out[#out+1]=row.interface
    end
  end
  table.sort(out)
  return canon.array(out)
end

function M.check_targets(picked,settings,rows)
  if dict(settings).lanes~=true or not is_dict(picked) then return canon.array({}) end
  local have={}
  for _,r in ipairs(list(rows)) do if is_dict(r) and type(r.interface)=='string' then have[r.interface]=true end end
  local out=canon.array({})
  for _,t in ipairs(list(picked.tunnels)) do
    if is_dict(t) and PROTOCOL_ORDER[t.protocol] then
      local iface,rule=t.interface,t.rule
      if type(iface)=='string' and #iface>=1 and #iface<=15 and iface:find('^[A-Za-z0-9_.-]+$') and not have[iface]
         and not (is_dict(rule) and rule.enabled==false) then
        out[#out+1]=iface;have[iface]=true
        if #out>=M.CHECK_LIMIT then break end
      end
    end
  end
  return out
end

-- The published lane check row: only what channel_state reads (and the number for the page); no route or exit data.
function M.check_row(interface,result)
  result=dict(result)
  local row=canon.object({interface=interface,time=n0(result.time),code=n0(result.code)})
  if not none(result.rtt_ms) then row.rtt_ms=result.rtt_ms end
  return row
end

-- status.lanes: the proposal with each step's state and the ladder statistics, or nil (no server block yet)
function M.view(picked,settings,status,now)
  local lanes=M.proposal(picked,settings)
  if lanes==nil then return nil end
  status=dict(status);settings=dict(settings)
  now=num(now) or 0
  local rows={}
  for _,row in ipairs(list(status.profiles)) do
    if is_dict(row) and type(row.interface)=='string' and rows[row.interface]==nil then rows[row.interface]=row end
  end
  -- a12-57 (W2): the own check rows of the lane protocols that have no pair row (status.lane_checks, only with option lanes)
  for _,row in ipairs(list(status.lane_checks)) do
    if is_dict(row) and type(row.interface)=='string' and rows[row.interface]==nil then rows[row.interface]=row end
  end
  local accounting=dict(status.accounting);local activity=dict(accounting.activity)
  local seconds,down_episodes,routed=M.route_seconds(accounting.reliability,now)
  local history=dict(status.native_history);local weekly=is_dict(history.weekly) and history.weekly or nil
  local events={}
  for _,e in ipairs(list(status.events)) do if is_dict(e) and num(e.time)~=nil and type(e.code)=='string' then events[#events+1]=e end end
  local picks,internet={},0
  for _,e in ipairs(events) do
    if e.code==sp.PICKED and int(e.tunnel_id) then picks[e.tunnel_id]=(picks[e.tunnel_id] or 0)+1 end
    if string.sub(e.code,1,4)=='WAN-' then internet=internet+1 end
  end
  for _,lane in ipairs(lanes) do
    local ids,tunnels,states={},{},{}
    local up,down,changes,failures=0,0,0,0
    for _,p in ipairs(lane.protocols) do
      tunnels[p.tunnel_id]=true
      local totals={up_s=0,down_s=0,unknown_s=0,failures=0}
      for _,s in ipairs(p.servers) do
        if type(s.profile_id)=='string' then
          ids[s.profile_id]=true
          s.stats=M.server_activity(activity,s.profile_id)
          for k in pairs(totals) do totals[k]=totals[k]+s.stats[k] end
        else s.stats=NULL end
      end
      p.state=type(p.interface)=='string' and M.channel_state(rows[p.interface],now) or 'unknown'
      if p.rule_enabled==false then p.state='idle' end
      states[#states+1]=p.state
      p.stats=canon.object({up_s=totals.up_s,down_s=totals.down_s,unknown_s=totals.unknown_s,failures=totals.failures,
        availability_pm=permille(totals.up_s,totals.up_s+totals.down_s),server_changes=picks[p.tunnel_id] or 0})
      up=up+totals.up_s;down=down+totals.down_s;changes=changes+p.stats.server_changes;failures=failures+totals.failures
    end
    local quiet,has_up,all_bad=true,false,true
    for _,s in ipairs(states) do
      if s~='idle' and s~='unknown' then quiet=false end
      if s=='up' then has_up=true end
      if s~='down' and s~='idle' then all_bad=false end
    end
    if #states==0 or quiet then lane.lamp='n' elseif states[1]=='up' then lane.lamp='g' elseif has_up then lane.lamp='y'
    elseif all_bad then lane.lamp='r' else lane.lamp='y' end
    local stats=canon.object({availability_pm=permille(up,up+down),server_changes=changes,
      errors=canon.object({server=failures,protocol=NULL,lane=NULL}),switches=NULL,minutes_without_vpn=NULL,minutes_on_reserve=NULL})
    if lane.standard then
      if weekly then
        stats.switches=canon.object({server=whole(weekly.server_switches)+whole(weekly.channel_switches),
          protocol=whole(weekly.protocol_switches),days=M.WEEK_DAYS})
        stats.errors.protocol=stats.switches.protocol
      end
      if routed then
        stats.minutes_without_vpn=math.floor((seconds.down+seconds.blocked)/60)
        stats.minutes_on_reserve=math.floor(seconds.target/60)
        stats.errors.lane=down_episodes
      end
    end
    lane.stats=stats
    local last=nil
    for _,e in ipairs(events) do
      if (type(e.profile)=='string' and ids[e.profile]) or (int(e.tunnel_id) and tunnels[e.tunnel_id]) then
        if last==nil or whole(e.time)>=last.time then last=canon.object({time=whole(e.time),code=e.code}) end
      end
    end
    lane.last_event=n0(last)
    lane.advice=M.advise(lane)
  end
  local observed=0
  local advice=0
  for _,lane in ipairs(lanes) do if not lane.standard then observed=observed+1 end;advice=advice+#lane.advice end
  local days=whole(settings.history_days)
  return canon.object({schema=M.SCHEMA,step=M.STEP,time=whole(now),enabled=settings.lanes==true,switching=false,
    observed=observed,internet_events=internet,advice=advice,
    windows=canon.object({activity_days=days>0 and days or NULL,route_hours=24,switch_days=M.WEEK_DAYS}),lanes=lanes})
end

return M
