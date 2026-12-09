-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- free_route_borrow.lua: lanes "free route" level 2 "any tunnel", the DONOR CHOICE only (owner spec 12.11.2026).
-- Lua twin of free_route_borrow.py (shared cases router/tests/free_route_borrow_cases.json). Pure logic, no I/O,
-- no writes. borrow(lanes,health,settings,now) proposes at most one change a round, and a return comes first:
--   return  RETURN-OFF > DONOR-LOST > RETURN-OWN (own ladder alive >= return_hold s);
--   borrow  a free_route 2 lane whose own ladder (free_route.plan, pool included) is wholly proven dead borrows the
--           tunnel of a healthy donor. The donor's current server is alive; it is not borrowing and not lending; a
--           'stable' donor must not be in trouble. Donors are ranked by same country, then latency, then lane id.
-- Never when every lane is dead (FREE-ROUTE-ALL-DOWN = the internet). Never WAN, never the GL rule filter.
-- lane_apply applies the change behind the Auto gate, so the owner's Stop wins.
local canon=require('canon')
local fr=require('free_route')

local M={}
local NULL=canon.null
M.BORROWED='LANE-ROUTE-BORROWED';M.ALL_DOWN='FREE-ROUTE-ALL-DOWN';M.NO_DONOR='FREE-ROUTE-NO-DONOR'
M.WAIT='FREE-ROUTE-BORROW-WAIT';M.STABLE_LOCKED=fr.STABLE_LOCKED
M.RETURN_OFF='FREE-ROUTE-RETURN-OFF';M.DONOR_LOST='FREE-ROUTE-DONOR-LOST';M.RETURN_OWN='FREE-ROUTE-RETURN-OWN'
M.BLOCK_CODES={M.STABLE_LOCKED,M.ALL_DOWN,M.NO_DONOR,M.WAIT}
M.RETURN_CODES={M.RETURN_OFF,M.DONOR_LOST,M.RETURN_OWN}
local RETURN_RANK={[M.RETURN_OFF]=1,[M.DONOR_LOST]=2,[M.RETURN_OWN]=3}
M.RETURN_HOLD=120;M.RETURN_HOLD_MAX=86400;M.MAX_LANES=16
local MAX_INPUT,TUNNEL_MAX,UNKNOWN_MS=fr.MAX_INPUT,fr.TUNNEL_MAX,fr.UNKNOWN_MS
local KNOWN={wireguard=true,openvpn=true}

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
-- JSON floats decoded by canon arrive boxed (canon.float); unbox them the way the Python twin reads 1.0 as 1
local function unbox(v) if type(v)=='table' and v~=NULL and canon.is_float(v) then return v.value end;return v end
local function num(v) v=unbox(v);if type(v)=='number' and v==v and v>-1e15 and v<1e15 then return v end;return nil end
local function whole(v,high) v=unbox(v);if type(v)=='number' and v>=0 and v<=high and v%1==0 then return v end;return nil end
local function before(a,b) for i=1,#a do if a[i]~=b[i] then return a[i]<b[i] end end;return false end

-- settings.return_hold in whole seconds 0..RETURN_HOLD_MAX (a UCI digit string too), else RETURN_HOLD
function M.return_hold(settings)
  local v=dict(settings).return_hold
  if type(v)=='string' then
    if v:match('^%d+$') and #v<=5 and tonumber(v)<=M.RETURN_HOLD_MAX then return tonumber(v) end
    return M.RETURN_HOLD
  end
  local held=whole(v,M.RETURN_HOLD_MAX)
  if held==nil then return M.RETURN_HOLD end
  return held
end

-- settings.lanes['<id>'] (UCI lanes.<id>), else {}
function M.lane_settings(settings,ident)
  local row=dict(dict(settings).lanes)[tostring(ident)]
  if is_dict(row) then return row end;return {}
end

local function lanes_of(raw)
  if is_dict(raw) then raw=raw.lanes end
  local out,seen={},{}
  for i,lane in ipairs(list(raw)) do
    if i>M.MAX_LANES then break end
    local ident=nil
    if is_dict(lane) then ident=whole(lane.lane_id,TUNNEL_MAX) end
    if ident~=nil and not seen[ident] then seen[ident]=true;out[#out+1]={ident,lane} end
  end
  return out
end

local function health_of(health)
  local rows={}
  for i,row in ipairs(list(dict(health).rows)) do
    if i>MAX_INPUT then break end
    if is_dict(row) then
      local ident=whole(row.lane,TUNNEL_MAX)
      if ident~=nil and rows[ident]==nil then
        local donor=whole(row.borrowing,TUNNEL_MAX)
        if donor==ident then donor=nil end  -- borrowing from itself is junk
        local tunnel=nil
        if donor~=nil then tunnel=whole(row.tunnel,TUNNEL_MAX) end
        rows[ident]={borrowing=donor,tunnel=tunnel,alive_since=num(row.alive_since)}
      end
    end
  end
  return rows
end

local function readings_of(measured)
  local out={}
  if is_dict(measured) then
    for k,v in pairs(measured) do if type(k)=='string' and is_dict(v) then out[k]=v end end
  else
    for i,row in ipairs(list(measured)) do
      if i>MAX_INPUT then break end
      if is_dict(row) and type(row.profile_id)=='string' and out[row.profile_id]==nil then out[row.profile_id]=row end
    end
  end
  return out
end

-- the lane's tunnels in lane order: {tunnel, alive, latency, country} by the reading of each one's current server
function M.tunnels(lane,readings,clock)
  local out={}
  for n,p in ipairs(list(dict(lane).protocols)) do
    if n>MAX_INPUT then break end
    local name=nil
    if is_dict(p) then name=p.protocol end
    if type(name)=='string' and KNOWN[name] then
      local tunnel=whole(p.tunnel_id,TUNNEL_MAX)
      if tunnel~=nil then  -- never a tunnel without an id (never 'wan')
        local entry={tunnel=tunnel,alive=false,latency=nil,country=''}
        for i,s in ipairs(list(p.servers)) do
          if i>MAX_INPUT then break end
          if is_dict(s) and s.current==true then
            local pid=fr.profile_id(name,s)
            if pid then
              local alive,latency=fr.reading(readings[pid] or s,clock)
              entry.alive=(alive==true);entry.latency=latency;entry.country=fr.iso2(s.country)
              break
            end
          end
        end
        out[#out+1]=entry
      end
    end
  end
  return out
end

local function chain_countries(lane)
  local rows,seen={},{}
  for n,p in ipairs(list(lane.protocols)) do
    if n>MAX_INPUT then break end
    local name=nil
    if is_dict(p) then name=p.protocol end
    if type(name)=='string' and KNOWN[name] then
      for i,s in ipairs(list(p.servers)) do
        if i>MAX_INPUT then break end
        local pid=fr.profile_id(name,s)
        if pid and not seen[pid] then seen[pid]=true;rows[#rows+1]={country=fr.iso2(s.country)} end
      end
    end
  end
  return rows
end

-- 'alive' (an alive row), 'dead' (rows, all proven dead) or 'unknown' of a free_route.plan order
function M.ladder_state(order)
  local n,dead=0,true
  for _,r in ipairs(list(order)) do
    if is_dict(r) then
      n=n+1
      if r.alive==true then return 'alive' end
      if r.alive~=false then dead=false end
    end
  end
  if n>0 and dead then return 'dead' end
  return 'unknown'
end

-- the tunnel entry a lane can lend (only the given tunnel when one is given); a 'stable' lane in trouble never lends
function M.donor_tunnel(entries,stable,tunnel)
  if #entries==0 then return nil end
  if stable and not entries[1].alive then return nil end
  for _,e in ipairs(entries) do
    if e.alive and (tunnel==nil or e.tunnel==tunnel) then return e end
  end
  return nil
end

local function find_donor(item,items,lender)
  local own={}
  for _,e in ipairs(item.entries) do own[e.tunnel]=true end
  local best=nil
  for _,other in ipairs(items) do
    if other.id~=item.id and other.row.borrowing==nil and lender[other.id]==nil then
      local e=M.donor_tunnel(other.entries,other.stable,nil)
      if e and not own[e.tunnel] then
        local same=1
        if item.country~='' and e.country==item.country then same=0 end
        local key={same,e.latency or UNKNOWN_MS,other.id}
        if not best or before(key,best.key) then best={key=key,donor=other,entry=e} end
      end
    end
  end
  return best
end

-- {borrow NULL|{lane,donor,donor_tunnel,reason}, return NULL|lane id, return_reason NULL|code, blocked [{lane,code}]}
function M.borrow(lanes,health,settings,now)
  settings=dict(settings);health=dict(health)
  local hold,clock=M.return_hold(settings),num(now)
  local measured=health.measured
  local readings,rows=readings_of(measured),health_of(health)
  local items,by_id={},{}
  for _,pair in ipairs(lanes_of(lanes)) do
    local ident,lane=pair[1],pair[2]
    local own=M.lane_settings(settings,ident)
    local planned=fr.plan(lane,measured,own,now)
    local item={id=ident,want=fr.requested_level(own,lane),plan=planned,state=M.ladder_state(planned.order),
      stable=fr.character(own,lane)=='stable',country=fr.lane_country(own,lane,chain_countries(lane)),
      entries=M.tunnels(lane,readings,clock),row=rows[ident] or {}}
    items[#items+1]=item;by_id[ident]=item
  end
  local ids,lender={},{}
  for ident in pairs(rows) do ids[#ids+1]=ident end
  table.sort(ids)
  for _,ident in ipairs(ids) do
    local d=rows[ident].borrowing
    if d~=nil and lender[d]==nil then lender[d]=ident end
  end
  local back=nil
  for _,item in ipairs(items) do
    local d=item.row.borrowing
    if d~=nil then
      local code=nil
      if item.want~=2 or item.plan.level~=1 then code=M.RETURN_OFF
      else
        local donor=by_id[d]
        local healthy=donor~=nil and lender[d]==item.id and donor.row.borrowing==nil
          and M.donor_tunnel(donor.entries,donor.stable,item.row.tunnel)~=nil
        local since=item.row.alive_since
        if not healthy then code=M.DONOR_LOST
        elseif item.state=='alive' and clock and since and clock-since>=hold then code=M.RETURN_OWN end
      end
      if code then
        local rank=RETURN_RANK[code]
        if not back or rank<back.rank or (rank==back.rank and item.id<back.id) then back={rank=rank,id=item.id,code=code} end
      end
    end
  end
  local with_rows,all_down=0,true
  for _,item in ipairs(items) do
    if #item.plan.order>0 then
      with_rows=with_rows+1
      if item.state~='dead' then all_down=false end
    end
  end
  all_down=all_down and with_rows>0
  local candidates={}
  for _,item in ipairs(items) do
    if item.row.borrowing==nil and item.want==2 and item.state=='dead' then candidates[#candidates+1]=item end
  end
  table.sort(candidates,function(a,b) return a.id<b.id end)
  local borrowed,blocked=nil,canon.array({})
  for _,item in ipairs(candidates) do
    local code=nil
    if item.plan.reason==M.STABLE_LOCKED then code=M.STABLE_LOCKED
    elseif all_down then code=M.ALL_DOWN
    else
      local found=find_donor(item,items,lender)
      if not found then code=M.NO_DONOR
      elseif borrowed==nil and back==nil then
        borrowed=canon.object({lane=item.id,donor=found.donor.id,donor_tunnel=found.entry.tunnel,reason=M.BORROWED})
      else code=M.WAIT end
    end
    if code then blocked[#blocked+1]=canon.object({lane=item.id,code=code}) end
  end
  local back_id,back_code=NULL,NULL
  if back then back_id,back_code=back.id,back.code end
  return canon.object({borrow=borrowed or NULL,['return']=back_id,return_reason=back_code,blocked=blocked})
end

return M
