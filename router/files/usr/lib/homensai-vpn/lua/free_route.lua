-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- free_route.lua: lanes "free route" option, level 1 "any country", the DECISION only (owner spec 12.11.2026).
-- Lua twin of free_route.py (shared cases router/tests/free_route_cases.json). Pure logic, no I/O, no writes:
-- plan(lane,measured,settings,now) orders the servers the lane's own tunnels may take; the Auto supervisor applies
-- (server_pick hand-off and gate: Auto off / owner's Stop refuses). Never a WAN row, never another protocol, the GL
-- rule filter is never touched, at most MAX_ROWS rows deduplicated by profile id.
-- Level 0 (free_route 0, or a 'stable' lane without stable_confirmed): own chain as today (lane country protocol 1,
-- protocol 2, then the chain's other countries). Level 1: once every own server is proven dead (unknown is not dead)
-- the other servers of the lane's protocols follow: alive, latency, failures, profile id. Level 2 = level 1 here.
-- country_change: the first alive row lies in another known country than the lane's.
local canon=require('canon')

local M={}
local NULL=canon.null
M.OFF='FREE-ROUTE-OFF';M.STABLE_LOCKED='FREE-ROUTE-STABLE-LOCKED';M.ANY_COUNTRY='FREE-ROUTE-ANY-COUNTRY'
M.L2_PENDING='FREE-ROUTE-L2-PENDING';M.NO_LANE='FREE-ROUTE-NO-LANE'
M.REASONS={M.OFF,M.STABLE_LOCKED,M.ANY_COUNTRY,M.L2_PENDING,M.NO_LANE}
M.PROTOCOLS={'wireguard','openvpn'}
M.CHARACTERS={stable=true,normal=true,fast=true}
M.MAX_ROWS=32          -- server_pick.MAX_CANDIDATES
M.MAX_INPUT=256        -- rows read from one input list
M.LATENCY_MAX=60000;M.UNKNOWN_MS=60001;M.FAILURES_MAX=1e9;M.TUNNEL_MAX=999999999
M.MEASURE_STALE=1800;M.MEASURE_AHEAD=60
M.ROW_KEYS={'profile_id','profile','protocol','tunnel_id','country','alive','latency_ms','failures','current','source'}
local KNOWN={wireguard=true,openvpn=true}

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
-- review 12.11.2026: JSON floats decoded by canon arrive boxed (canon.float); unbox them like the Python twin reads 1.0 as 1
local function unbox(v) if type(v)=='table' and v~=NULL and canon.is_float(v) then return v.value end;return v end
local function num(v) v=unbox(v);if type(v)=='number' and v==v and v>-1e15 and v<1e15 then return v end;return nil end
local function whole(v,high) v=unbox(v);if type(v)=='number' and v>=0 and v<=high and v%1==0 then return v end;return nil end
local function present(v) return v~=nil and v~=NULL end

-- upper-case ISO2 of a country field, '' when unknown
function M.iso2(v) if type(v)=='string' and v:match('^[A-Za-z][A-Za-z]$') then return string.upper(v) end;return '' end

-- group and id of a profile line [proto:]<group>_<id> (server_pick _LINE), or nil
local function line_parts(s)
  if type(s)~='string' then return nil end
  local rest=s
  local prefix,tail=s:match('^([a-z]+):(.*)$')
  if prefix then
    if #prefix>16 then return nil end
    rest=tail
  end
  local g,i=rest:match('^(%d+)_(%d+)$')
  if not g or #g>9 or #i>9 then return nil end
  return g,i
end

-- the pair profile id of a server row: its own profile_id when it fits the protocol, else derived from its profile line
function M.profile_id(protocol,server)
  if type(protocol)~='string' or not KNOWN[protocol] or not is_dict(server) then return nil end
  local pid=server.profile_id
  if type(pid)=='string' then
    if protocol=='openvpn' then
      local g,i=pid:match('^openvpn:(%d+)_(%d+)$')
      if g and #g<=9 and #i<=9 then return pid end
    else
      local i=pid:match('^wireguard:peer_(%d+)$')
      if i and #i<=9 then return pid end
    end
    return nil
  end
  local g,i=line_parts(server.profile)
  if not g then return nil end
  if protocol=='openvpn' then return 'openvpn:'..g..'_'..i end
  return 'wireguard:peer_'..i
end

-- free_route of the settings (else of the lane): 0, 1 or 2 (UCI strings too); anything else 0
function M.requested_level(settings,lane)
  local v=settings.free_route
  if not present(v) then v=lane.free_route end
  if type(v)=='string' then
    if v=='0' or v=='1' or v=='2' then return tonumber(v) end
    return 0
  end
  v=unbox(v)
  if type(v)=='number' and (v==0 or v==1 or v==2) then return v end
  return 0
end

-- absent = 'normal' (the lanes.view default); an unknown value is 'stable' (fail closed)
function M.character(settings,lane)
  local v=settings.character
  if not present(v) then v=lane.character end
  if not present(v) then return 'normal' end
  if type(v)=='string' and M.CHARACTERS[v] then return v end
  return 'stable'
end

function M.confirmed(settings) local v=settings.stable_confirmed;return v==true or v=='1' end

-- alive true/false/nil, latency, failures of one reading row (CR-10: handshake_alive = alive without latency)
function M.reading(row,clock)
  if not is_dict(row) then return nil,nil,0 end
  if present(row.time) then
    local t=num(row.time)
    if not t or not clock or clock-t< -M.MEASURE_AHEAD or clock-t>M.MEASURE_STALE then return nil,nil,0 end
  end
  local failures=whole(row.failures,M.FAILURES_MAX) or 0
  local alive=nil
  if row.alive==true or row.handshake_alive==true then alive=true elseif row.alive==false then alive=false end
  local latency=nil
  if alive==true then latency=whole(row.latency_ms,M.LATENCY_MAX) end
  return alive,latency,failures
end

local function readings_of(measured)
  local out={}
  if is_dict(measured) then
    for k,v in pairs(measured) do if type(k)=='string' and is_dict(v) then out[k]=v end end
  else
    for i,row in ipairs(list(measured)) do
      if i>M.MAX_INPUT then break end
      if is_dict(row) and type(row.profile_id)=='string' and out[row.profile_id]==nil then out[row.profile_id]=row end
    end
  end
  return out
end

local function make_row(pid,protocol,tunnel,server,readings,clock,source,index)
  local m=readings[pid]
  local alive,latency,failures=M.reading(m or server,clock)
  local line=server.profile
  if not line_parts(line) then line=nil end
  return {profile_id=pid,profile=line,protocol=protocol,tunnel_id=tunnel,country=M.iso2(server.country),alive=alive,
    latency_ms=latency,failures=failures,current=server.current==true,source=source,index=index}
end

local function collect_chain(lane,readings,clock)
  local positions,tunnels,chain,seen,count={},{},{},{},0
  for n,p in ipairs(list(lane.protocols)) do
    if n>M.MAX_INPUT then break end
    local name=is_dict(p) and p.protocol or nil
    if type(name)=='string' and KNOWN[name] then
      local tunnel=whole(p.tunnel_id,M.TUNNEL_MAX)
      if positions[name]==nil then positions[name]=count;count=count+1;tunnels[name]=tunnel or false end
      for i,s in ipairs(list(p.servers)) do
        if i>M.MAX_INPUT then break end
        local pid=M.profile_id(name,s)
        if pid and not seen[pid] then
          seen[pid]=true;chain[#chain+1]=make_row(pid,name,tunnel,s,readings,clock,'chain',#chain)
        end
      end
    end
  end
  return positions,tunnels,chain,seen
end

local function collect_pool(lane,positions,tunnels,seen,readings,clock)
  local raw,pairs_,out=lane.pool,{},{}
  if is_dict(raw) then
    for _,name in ipairs(M.PROTOCOLS) do
      for i,row in ipairs(list(raw[name])) do
        if i>M.MAX_INPUT then break end
        if is_dict(row) and (not present(row.protocol) or row.protocol==name) then pairs_[#pairs_+1]={name,row} end
      end
    end
  else
    for i,row in ipairs(list(raw)) do
      if i>M.MAX_INPUT then break end
      if is_dict(row) then pairs_[#pairs_+1]={row.protocol,row} end
    end
  end
  for _,item in ipairs(pairs_) do
    local name,row=item[1],item[2]
    if type(name)=='string' and positions[name]~=nil then  -- never another protocol, never 'wan'
      local pid=M.profile_id(name,row)
      if pid and not seen[pid] then
        local tunnel=tunnels[name];if tunnel==false then tunnel=nil end
        seen[pid]=true;out[#out+1]=make_row(pid,name,tunnel,row,readings,clock,'pool',#out)
      end
    end
  end
  return out
end

-- settings.country, lane.country, else the most frequent known chain country (ties: first seen); '' when none
function M.lane_country(settings,lane,chain)
  for _,v in ipairs({settings.country or false,lane.country or false}) do
    local c=M.iso2(v)
    if c~='' then return c end
  end
  local counts,first={},{}
  for _,r in ipairs(chain) do
    local c=r.country
    if c~='' then
      if not counts[c] then counts[c]=0;first[#first+1]=c end
      counts[c]=counts[c]+1
    end
  end
  local best=''
  for _,c in ipairs(first) do if best=='' or counts[c]>counts[best] then best=c end end
  return best
end

local function state(a) if a==true then return 0 elseif a==nil then return 1 end;return 2 end
local function before(a,b) for i=1,#a do if a[i]~=b[i] then return a[i]<b[i] end end;return false end
local function sort_by(rows,keyf)
  for _,r in ipairs(rows) do r.key=keyf(r) end
  table.sort(rows,function(x,y) return before(x.key,y.key) end)
end
local function opt(v) if v==nil then return NULL end;return v end

local function public(r)
  return canon.object({profile_id=r.profile_id,profile=opt(r.profile),protocol=r.protocol,tunnel_id=opt(r.tunnel_id),
    country=r.country,alive=opt(r.alive),latency_ms=opt(r.latency_ms),failures=r.failures,current=r.current,source=r.source})
end

local function result(level,rows,reason,change)
  local order=canon.array({})
  for i,r in ipairs(rows) do order[i]=public(r) end
  return canon.object({level=level,order=order,reason=reason,country_change=change or NULL})
end

-- {level 0|1, order [rows], reason, country_change NULL|{from,to}} (never raises on junk input)
function M.plan(lane,measured,settings,now)
  if not is_dict(lane) then return result(0,{},M.NO_LANE,nil) end
  settings=dict(settings)
  local want=M.requested_level(settings,lane)
  local level,reason
  if want==0 then level,reason=0,M.OFF
  elseif M.character(settings,lane)=='stable' and not M.confirmed(settings) then level,reason=0,M.STABLE_LOCKED
  else level=1;reason=(want==1) and M.ANY_COUNTRY or M.L2_PENDING end
  local readings,clock=readings_of(measured),num(now)
  local positions,tunnels,chain,seen=collect_chain(lane,readings,clock)
  local country=M.lane_country(settings,lane,chain)
  local own,rest={},{}
  for _,r in ipairs(chain) do
    if country=='' or r.country=='' or r.country==country then own[#own+1]=r else rest[#rest+1]=r end
  end
  local function chain_key(r)
    return {positions[r.protocol],state(r.alive),r.current and 0 or 1,r.latency_ms or M.UNKNOWN_MS,r.failures,r.index}
  end
  sort_by(own,chain_key);sort_by(rest,chain_key)
  local exhausted=true
  for _,r in ipairs(own) do if r.alive~=false then exhausted=false end end
  local order={}
  local function append(rows) for _,r in ipairs(rows) do order[#order+1]=r end end
  append(own)
  if level==1 and exhausted then
    local extra={}
    for _,r in ipairs(rest) do extra[#extra+1]=r end
    for _,r in ipairs(collect_pool(lane,positions,tunnels,seen,readings,clock)) do extra[#extra+1]=r end
    sort_by(extra,function(r) return {state(r.alive),r.latency_ms or M.UNKNOWN_MS,r.failures,r.profile_id} end)
    append(extra)
  else append(rest) end
  local capped,first={},nil
  for i=1,math.min(#order,M.MAX_ROWS) do
    capped[i]=order[i]
    if not first and order[i].alive==true then first=order[i] end
  end
  local change=nil
  if first and country~='' and first.country~='' and first.country~=country then
    change=canon.object({from=country,to=first.country})
  end
  return result(level,capped,reason,change)
end

return M
