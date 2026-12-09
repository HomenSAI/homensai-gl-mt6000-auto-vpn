-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_owned.lua: Lua 5.1 twin of plain_owned.py (R31; shared cases router/tests/plain_owned_cases.json). Pure.
-- Plain Linux/OpenWrt mode (owner 09.11.2026): gate, owned probe binding, servers from the plain channels, the ladder
-- decision of a lane and the argv of one move. OFF by default; refused on GL.iNet firmware (the GL mode never loads it).
-- DEVELOPED, VERIFIED ONLY IN EMULATION; NOT TESTED ON A REAL ROUTER; TESTED ON A CUSTOMER'S REQUEST.
local canon=require('canon')
local PL=require('plain_lanes')
local H=PL._h
local NULL=canon.null
local A,O,is_dict,is_list,get,isint,istr,member=H.A,H.O,H.is_dict,H.is_list,H.get,H.isint,H.istr,H.member
local M={}
M.LABEL_EN="Developed, verified only in emulation; not tested on a real router; tested on a customer's request."
M.LABEL_RU='Разработано, проверено только в эмуляции, на реальном роутере не проверено; проверяется по запросу клиента.'
M.OFF='PLAIN-OWNED-OFF';M.GL_FIRMWARE='PLAIN-OWNED-GL-FIRMWARE';M.PLATFORM='PLAIN-OWNED-PLATFORM-UNKNOWN';M.IN_LANE='PLAIN-SERVER-IN-LANE'
local DOWN_PASSES={stable=3,normal=2,fast=1}
local UP_PASSES={normal=3,fast=1}
M.DOWN_PASSES=DOWN_PASSES;M.UP_PASSES=UP_PASSES

function M.gate(platform,settings)
  if platform=='gl' then return M.GL_FIRMWARE end
  if platform~='plain-openwrt' then return M.PLATFORM end
  if not is_dict(settings) or settings['plain_owned']~=true then return M.OFF end
  return nil
end

function M.owned_binding(device,answers,ifindex,k)
  local mark=PL.chan_mark(k)
  if mark==nil or not PL.is_ifname(device) or not isint(ifindex) or ifindex<1 then return nil end
  if not is_list(answers) or #answers==0 then return nil end
  for _,a in ipairs(answers) do if a~=device then return nil end end
  return O({kind='plain-owned',device=device,mark=mark,table=PL.chan_table(k),ifindex=ifindex})
end

function M.binding_accepted(binding)
  if not is_dict(binding) then return false end
  local mark=get(binding,'mark')
  if get(binding,'kind')~='plain-owned' then return isint(mark) and mark>0 end
  if not PL.chan_mark_ok(mark) then return false end
  local k=PL.chan_field(mark)
  local index=get(binding,'ifindex')
  return get(binding,'table')==PL.chan_table(k) and isint(index) and index>0
end

function M.server_in_lane(lanes,server_id)
  if not is_list(lanes) then return nil end
  for _,lane in ipairs(lanes) do
    local chain=nil;if is_dict(lane) then chain=get(lane,'chain') end
    for _,key in ipairs({'p1','p2'}) do
      local part=nil;if is_dict(chain) then part=get(chain,key) end
      if is_dict(part) and is_list(get(part,'servers')) and member(get(part,'servers'),server_id) then
        local id=get(lane,'lane_id');if id==nil then id=NULL end
        return O({code=M.IN_LANE,lane=id})
      end
    end
  end
  return nil
end

local function ucut(s,n)  -- the first n code points (Python s[:n])
  local count,i=0,1
  while i<=#s do
    local b=string.byte(s,i)
    if b<128 or b>=192 then count=count+1;if count>n then return string.sub(s,1,i-1) end end
    i=i+1
  end
  return s
end

function M.servers_from_rows(rows,network)
  local dev={}
  if is_list(network) then for _,s in ipairs(network) do
    if is_dict(s) and get(s,'.type')=='interface' and type(get(s,'.name'))=='string' and type(get(s,'device'))=='string' then dev[get(s,'.name')]=get(s,'device') end
  end end
  local out={}
  if is_list(rows) then for _,r in ipairs(rows) do
    if is_dict(r) and type(get(r,'id'))=='string' and get(r,'administrative_state')~='disabled' then
      local iface=get(r,'interface')
      if PL.is_ifname(iface) then
        local d=nil;local prot=get(r,'protocol')
        if prot=='wireguard' then d=iface elseif prot=='openvpn' then d=dev[iface] end
        if (prot=='wireguard' or prot=='openvpn') and PL.is_ifname(d) then
          local name=get(r,'name');if type(name)~='string' then name=iface end
          local rec=O({protocol=prot,iface=iface,device=d,name=ucut(name,64)})
          if prot=='openvpn' and PL.is_ifname(get(r,'section')) then rec.instance=get(r,'section') end
          out[get(r,'id')]=rec
        end
      end
    end
  end end
  return O(out)
end

local DOWN={['VPN-001']=true,['VPN-003']=true,['DNS-001']=true,['VPN-MTU']=true,['PROFILE-INACTIVE']=true}
function M.health(rows)
  local out={}
  if is_list(rows) then for _,r in ipairs(rows) do
    if is_dict(r) and type(get(r,'id'))=='string' then
      local c=get(r,'code')
      local st='unknown'
      if c==nil or c=='' or c==false then st='up' elseif type(c)=='string' and DOWN[c] then st='down' end
      out[get(r,'id')]=st
    end
  end end
  return O(out)
end
function M.ladder(p)
  local out={}
  for _,row in ipairs(p.chain) do for _,sid in ipairs(row.servers) do if not member(out,sid) then out[#out+1]=sid end end end
  return A(out)
end

function M.observe(memory,health,ids)
  if not is_dict(memory) then memory={} end
  local out={}
  for _,sid in ipairs(ids) do
    local old=memory[sid];if not is_dict(old) then old={} end
    local up=get(old,'up');if not isint(up) then up=0 end
    local down=get(old,'down');if not isint(down) then down=0 end
    local st=nil;if is_dict(health) then st=get(health,sid) end
    if st=='up' then up,down=up+1,0 elseif st=='down' then up,down=0,down+1 end
    out[sid]=O({up=up,down=down})
  end
  return O(out)
end

function M.pick(p,health,memory,current,stopped)
  local ids=M.ladder(p)
  local mem=M.observe(memory,health,ids)
  local cur=nil;if member(ids,current) then cur=current end
  local function dec(action,reason,to)
    if to==nil then to=NULL end
    return O({action=action,reason=reason,to=to,from=cur==nil and NULL or cur})
  end
  if stopped==true then return dec('hold','stopped'),mem end
  local alive={}
  for _,sid in ipairs(ids) do if mem[sid].up>=1 then alive[#alive+1]=sid end end
  if cur==nil then
    if #alive>0 then return dec('switch','start',alive[1]),mem end
    return dec('wait','no-server'),mem
  end
  if mem[cur].down>=DOWN_PASSES[p.character] then
    for _,sid in ipairs(alive) do if sid~=cur then return dec('switch','failover',sid),mem end end
    return dec('wait','all-down'),mem
  end
  local need=UP_PASSES[p.character]
  if need~=nil and mem[cur].down==0 then
    for _,sid in ipairs(ids) do
      if sid==cur then break end
      if mem[sid].up>=need then return dec('switch','return',sid),mem end
    end
  end
  return dec('stay','ok'),mem
end

function M.move_steps(p,server,v6)
  local dev=PL.server_dev(server);local iface=PL.server_iface(server)
  if dev==nil or iface==nil then return nil end
  local prot=get(server,'protocol');local up
  if prot=='wireguard' then up=A({A({'ubus','call','network.interface.'..iface,'up'})})
  elseif prot=='openvpn' and PL.is_ifname(get(server,'instance')) then up=A({A({'/etc/init.d/openvpn','start',get(server,'instance')})})
  elseif prot=='openvpn' then up=A({A({'ubus','call','network.interface.'..iface,'up'})})
  else return nil end
  local t=istr(p.table)
  local route={A({'ip','-4','route','replace','default','dev',dev,'table',t,'metric',istr(PL.RT_METRIC)})}
  if v6==true then route[#route+1]=A({'ip','-6','route','replace','default','dev',dev,'table',t,'metric',istr(PL.RT_METRIC)})
  else route[#route+1]=A({'ip','-6','route','del','default','table',t,'metric',istr(PL.RT_METRIC)}) end
  return O({up=up,route=A(route),persist=PL.default_steps(p,iface,v6==true)})
end

return M
