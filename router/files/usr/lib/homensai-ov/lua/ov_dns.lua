-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф2: the module's own DNS instance (K12). Python twin: py/ov_dns.py (the reference; read its
-- header: upstreams only through the pair tunnels with all-servers; a13-129: upstream lines in the conf = a restart on a new
-- tunnel set, lane domains in the servers-file = SIGHUP).
--   M.pair_devs(model) M.servers(model,defaults) M.servers_text(model,defaults) M.conf_text(port,servers_path)
local I=require('ov_import')
local M={}
local function by_id(items,i) for _,x in ipairs(items or {}) do if x.id==i then return x end end;return nil end
local function contains(l,v) for _,x in ipairs(l) do if x==v then return true end end;return false end
local function pair_ids(c)
  local members=c.members or {}
  if type(c.active)~='string' or contains(members,c.active) then return members end
  local out={}
  for _,id in ipairs(members) do out[#out+1]=id end
  out[#out+1]=c.active
  return out
end

-- a12-72e Ф6: + the LIVE device of every OpenVPN pair member (ovdev {tid=ovoN}, see py)
function M.pair_devs(model,ovdev)
  local out={}
  local ov=type(ovdev)=='table' and ovdev or {}
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' then
      for _,tid in ipairs(pair_ids(c)) do
        local t=by_id(model.tunnels,tid)
        if t and not contains(out,t.dev) then out[#out+1]=t.dev
        elseif t==nil and type(ov[tid])=='string' and not contains(out,ov[tid]) then out[#out+1]=ov[tid] end
      end
    end
  end
  return out
end

function M.servers(model,defaults)
  local out,bare={},false
  for _,c in ipairs(model.channels or {}) do
    if c.role=='pair' then
      for _,tid in ipairs(pair_ids(c)) do
        local t=by_id(model.tunnels,tid)
        local s=t and by_id(model.servers,t.active) or nil
        local i=s and by_id(model.identities,s.identity) or nil
        local own=false
        for _,ip in ipairs(i and type(i.dns)=='table' and i.dns or {}) do
          if I.ipv4(ip) then own=true end
          if I.ipv4(ip) and not contains(out,ip) then out[#out+1]=ip end
        end
        if tid==c.active and not contains(c.members or {},tid) and not own then bare=true end  -- a13-153: the reserve provider carries (see py)
      end
    end
  end
  if bare then
    for _,ip in ipairs(type(defaults)=='table' and defaults or {}) do if I.ipv4(ip) and not contains(out,ip) then out[#out+1]=ip end end
  end
  if #out==0 then
    for _,ip in ipairs(type(defaults)=='table' and defaults or {}) do if I.ipv4(ip) then out[#out+1]=ip end end
  end
  return out
end

M.CANARY='use-application-dns.net'  -- Firefox: NXDOMAIN here = do not switch DoH on by itself (W7)

-- Ф3: lane_domains go to the lane resolver on 127.0.0.1#lane_port (a change = this file + SIGHUP); with lanes the DoH
-- canary is answered NXDOMAIN (see py/ov_dns.servers_text)
function M.servers_text(model,defaults,lane_domains,lane_port,ovdev)
  local lines={}
  local ips=M.servers(model,defaults)
  for _,dev in ipairs(M.pair_devs(model,ovdev)) do
    for _,ip in ipairs(ips) do lines[#lines+1]=string.format('server=%s@%s',ip,dev) end
  end
  local doms={}
  for _,d in ipairs(type(lane_domains)=='table' and lane_domains or {}) do if type(d)=='string' then doms[#doms+1]=d end end
  table.sort(doms)
  if #doms>0 and type(lane_port)=='number' and lane_port==math.floor(lane_port) then
    for _,d in ipairs(doms) do lines[#lines+1]=string.format('server=/%s/127.0.0.1#%d',d,lane_port) end
    lines[#lines+1]='server=/'..M.CANARY..'/'
  end
  if #lines==0 then return '' end
  return table.concat(lines,'\n')..'\n'
end

M.LOCALHOST='address=/localhost/127.0.0.1\naddress=/localhost/::1\n'  -- a12-111 rc4: localhost answered locally (see py)
-- a13-129: servers_text -> {upstream lines server=<ip>@<dev>}, the rest (the servers-file text); see py split_upstream
function M.split_upstream(text)
  local up,rest={},{}
  for ln in string.gmatch(type(text)=='string' and text or '','[^\n]+') do
    if string.sub(ln,1,7)=='server=' and string.sub(ln,1,8)~='server=/' and string.find(ln,'@',1,true) then up[#up+1]=ln
    else rest[#rest+1]=ln end
  end
  return up,(#rest>0 and table.concat(rest,'\n')..'\n' or '')
end

function M.conf_text(port,servers_path,carry,upstream)  -- a12-107: carry; a13-129: upstream lines in the configuration (see py)
  local ifs={}
  for _,x in ipairs(type(carry)=='table' and carry or {}) do if type(x)=='string' then ifs[#ifs+1]='\ninterface='..x end end
  local up={}
  for _,x in ipairs(type(upstream)=='table' and upstream or {}) do
    if type(x)=='string' and string.sub(x,1,7)=='server=' and string.find(x,'@',1,true) then up[#up+1]=x..'\n' end
  end
  return string.format('# homensai-ov module DNS (Ф2, K12): upstreams only through the pair tunnels, never a lane\n'..
    'port=%d\ninterface=%s%s\nbind-dynamic\nno-resolv\nno-hosts\nno-poll\nall-servers\ncache-size=1000\n'..
    '%s%sservers-file=%s\n',math.floor(port),I.LAN,table.concat(ifs),M.LOCALHOST,table.concat(up),servers_path)
end

return M
