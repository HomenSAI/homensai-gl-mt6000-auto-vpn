-- a12-9 carry_policy: pure helpers of the early carry (no I/O). Lua twin of the two-jump part of fast_policy.plan: read the two enabled VPN
-- rules of /etc/config/route_policy, find exactly the two adjacent TUNNELn_ROUTE_POLICY jumps in mangle ROUTE_POLICY, build the payload of
-- ONE atomic iptables-restore --noflush that swaps them. Anything unexpected returns nil (the caller refuses; never a guess).
local M={}

local JUMP='^%-A ROUTE_POLICY %-m addrtype ! %-%-dst%-type LOCAL %-j TUNNEL(%d+)_ROUTE_POLICY$'

local function lines(text)
  local out={}
  for line in (text..'\n'):gmatch('([^\n]*)\n') do out[#out+1]=line end
  return out
end

-- the tunnel ids of the enabled VPN rules in file order; nil unless exactly two distinct ones (the router's own process rule gl_process_vpn is not one)
function M.rules(text,skip)
  if type(text)~='string' then return nil end
  local sections,current={},nil
  for _,line in ipairs(lines(text)) do
    local kind,name=line:match([[^%s*config%s+(%S+)%s*["']?([^"']*)["']?%s*$]])
    if kind then
      current={kind=kind,name=name};sections[#sections+1]=current
    elseif current then
      local key,value=line:match([[^%s*option%s+(%S+)%s+["']?([^"']*)["']?%s*$]])
      if key then current[key]=value end
    end
  end
  local out={}
  for _,section in ipairs(sections) do
    if section.kind=='rule' and section.name~='gl_process_vpn' and section.tunnel_id~=nil and section.enabled~='0'
       and not (skip and skip[section.tunnel_id]) then  -- skip (a12-56 O1): the lane rules above the pair
      if not section.tunnel_id:match('^%d+$') or #section.tunnel_id>8 then return nil end
      out[#out+1]=section.tunnel_id
    end
  end
  if #out~=2 or out[1]==out[2] then return nil end
  return out
end

-- route (the -A ROUTE_POLICY lines) and jumps ({index,id} x2, adjacent, ids = the two tunnels) or nil
function M.jumps(mangle,tunnels,skip)
  if type(mangle)~='string' or type(tunnels)~='table' then return nil end
  local route,jumps={},{}
  for _,line in ipairs(lines(mangle)) do
    if line:sub(1,16)=='-A ROUTE_POLICY ' then
      route[#route+1]=line
      local target=line:match('.* %-j (.*)$')
      if target and target:find('_ROUTE_POLICY',1,true) then
        local id=line:match(JUMP)
        if not (id and skip and skip[id]) then  -- a lane jump above the pair stays where it is (a12-56 O1)
          if not id or #id>8 then return nil end
          jumps[#jumps+1]={index=#route,id=id}
        end
      end
    end
  end
  if #jumps~=2 or jumps[2].index~=jumps[1].index+1 then return nil end
  local a,b,x,y=jumps[1].id,jumps[2].id,tunnels[1],tunnels[2]
  if not ((a==x and b==y) or (a==y and b==x)) then return nil end
  return route,jumps
end

-- the tunnel id of the first jump in the kernel, or nil when the graph is not the stock two-jump graph
function M.kernel_first(mangle,tunnels,skip)
  local route,jumps=M.jumps(mangle,tunnels,skip)
  if not route then return nil end
  return jumps[1].id
end

-- {payload,changed,old_first,old_mark} for the order want ({first,second}) or nil
function M.plan(mangle,want,skip)
  local route,jumps=M.jumps(mangle,want,skip)
  if not route then return nil end
  local by={[jumps[1].id]=route[jumps[1].index],[jumps[2].id]=route[jumps[2].index]}
  local new={}
  for i,line in ipairs(route) do new[i]=line end
  new[jumps[1].index]=by[want[1]];new[jumps[2].index]=by[want[2]]
  local changed=false
  for i=1,#route do if new[i]~=route[i] then changed=true end end
  local old_mark=nil
  for _,line in ipairs(lines(mangle)) do
    local id,mark=line:match('^%-A TUNNEL(%d+)_ROUTE_POLICY .* %-j MARK %-%-set%-xmark (0x%x+)/0xf000$')
    if id==jumps[1].id then old_mark=mark end
  end
  if not old_mark then return nil end
  return {payload='*mangle\n:ROUTE_POLICY - [0:0]\n'..table.concat(new,'\n')..'\nCOMMIT\n',changed=changed,old_first=jumps[1].id,old_mark=old_mark}
end

return M
