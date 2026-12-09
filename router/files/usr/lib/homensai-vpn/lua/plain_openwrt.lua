-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_openwrt.lua: plain (stock) OpenWrt 21.02+ without GL.iNet firmware (ROADMAP "Still separate" item 7).
-- Python twin: plain_openwrt.py (the same rules, shared cases router/tests/plain_openwrt_cases.json).
-- Pure functions; the callers own every read and every command:
--   platform(read)            'gl' (an /etc/glversion with text), 'plain-openwrt' (an OpenWrt /etc/openwrt_release without
--                             it) or 'unknown'. Detected once per process by the caller; on 'gl' nothing here is used, so
--                             every GL.iNet path (wgclient/ovpnclient profiles, rtp2, kmwan, vpn-client) stays unchanged.
--   release(text)             DISTRIB_RELEASE of /etc/openwrt_release ('21.02.7', '23.05.5', 'SNAPSHOT') or nil
--   channels(network, openvpn, facts[, null])
--                             the VPN channels of a plain OpenWrt router, in the inventory profile shape:
--                             * WireGuard: every netifd interface with proto 'wireguard' (/etc/config/network); its peers
--                               are the sections of type 'wireguard_<interface>' (counted, never copied: no key, no
--                               endpoint, no allowed IPs leave this function);
--                             * OpenVPN: every client instance of /etc/config/openvpn (section type 'openvpn'); its netifd
--                               interface is the one whose device (22.03+) or ifname (21.02) is the instance's exact
--                               tun/tap device (option dev, or the 'dev' line of its config file: facts[instance].dev).
--                             network/openvpn: lists of UCI sections as uci:foreach gives them ('.name', '.type', options;
--                             a list option is a table). facts: {instance={dev=..., server=true|nil}} read by the caller.
--                             null: the JSON null of the caller (cjson.null; default false).
--   plan(row, action)         argv steps for 'up', 'down' or 'bring-up' of one channel row: WireGuard through netifd
--                             (ubus call network.interface.<name> up/down; bring-up = down, then up), OpenVPN through the
--                             openvpn init script (start/stop/restart <instance>; netifd follows the tun device by itself).
--                             No GL.iNet lock (rtp2, kmwan, vpn-client) is involved. nil, code when refused
--   run(body, env)            the page request under a lock, steps executed in order (plain_channel.lua)
--   request(body, platform, rows)
--                             checks one page request {profile, action}: the row and its steps, or a coded refusal
--   device_binding(device, answers, ifindex)
--                             the device-only probe binding of a plain OpenWrt tunnel (no fwmark rule exists there)
-- Codes: PLAIN-CHANNEL-ACTION, PLAIN-CHANNEL-REQUEST, PLAIN-CHANNEL-GL-FIRMWARE, PLAIN-CHANNEL-PLATFORM-UNKNOWN,
-- PLAIN-CHANNEL-UNKNOWN-PROFILE, PLAIN-CHANNEL-DISABLED, PLAIN-CHANNEL-NO-INTERFACE (docs/ERROR_CODES.md).
-- Notices on a row: PLAIN-WG-NO-PEER, PLAIN-OVPN-NO-INTERFACE.
local M={}

M.GL='gl'
M.PLAIN='plain-openwrt'
M.UNKNOWN='unknown'
M.ACTIONS={up=true,down=true,['bring-up']=true,remove=true}
M.IMPORT_DIR='/etc/openvpn'
M.OPENVPN_INIT='/etc/init.d/openvpn'
-- the stock OpenWrt openvpn package ships these disabled example instances; they are not the owner's channels
M.OPENVPN_SAMPLES={sample_server=true,sample_client=true,custom_config=true}
M.SCOPE='plain OpenWrt: channels from netifd WireGuard interfaces and OpenVPN instances; monitoring only, Auto is not offered'

local function word(value,limit)
  return type(value)=='string' and #value>=1 and #value<=(limit or 64) and value:match('^[A-Za-z0-9_.-]+$')~=nil
end
M.word=word

local function text(value)
  if type(value)=='table' then value=value[1] end
  if type(value)~='string' then return nil end
  return value
end

function M.platform(read)
  local glv=read('/etc/glversion')
  if type(glv)=='string' and glv:match('%S') then return M.GL end
  local release=read('/etc/openwrt_release')
  if type(release)~='string' then return M.UNKNOWN end
  for line in (release..'\n'):gmatch('([^\n]*)\n') do
    local id=line:match('^DISTRIB_ID=[\'"]?([^\'"]*)[\'"]?%s*$')
    if id then return id=='OpenWrt' and M.PLAIN or M.UNKNOWN end
  end
  return M.UNKNOWN
end

-- detected(): platform() of this router, read once per process (GL.iNet: 'gl', and every GL path stays as it was)
local detected_kind=nil
function M.detected()
  if detected_kind==nil then detected_kind=M.platform(function(path) return M.read_file(path,4096) end) end
  return detected_kind
end

function M.release(content)
  if type(content)~='string' then return nil end
  for line in (content..'\n'):gmatch('([^\n]*)\n') do
    local v=line:match("^DISTRIB_RELEASE='([^']*)'%s*$") or line:match('^DISTRIB_RELEASE="([^"]*)"%s*$') or line:match('^DISTRIB_RELEASE=(%S+)%s*$')
    if v then
      if #v>=1 and #v<=32 and v:match('^[A-Za-z0-9._+~-]+$') then return v end
      return nil
    end
  end
  return nil
end

local function admin_state(disabled)
  if disabled==nil or disabled=='0' then return 'enabled' end
  if disabled=='1' then return 'disabled' end
  return 'unknown'
end

local function devices_of(s)
  local out={}
  for _,key in ipairs({'device','ifname'}) do
    local v=s[key]
    if type(v)=='string' then for item in v:gmatch('%S+') do out[#out+1]=item end
    elseif type(v)=='table' then for _,item in ipairs(v) do if type(item)=='string' then out[#out+1]=item end end end
  end
  return out
end

-- an exact tun/tap device name: 'tun0', 'tap1', 'tun-office'; the bare 'tun'/'tap' asks the kernel for the next free number
local function exact_device(dev)
  return word(dev,15) and dev~='tun' and dev~='tap'
end

-- a12-5: the netifd section `name` is exactly the inert interface "Add a VPN channel" wrote for the OpenVPN instance
-- `name` (vpn_import: network.<name>=interface, proto none, device tun_<name>|tap_<name>) and nothing else: no other
-- option, the device the instance uses. Any other same-named section is somebody else's (a name collision): Remove
-- never deletes it. Python twin: plain_openwrt._own_interface.
local function own_interface(sec,name,dev)
  if type(sec)~='table' or sec['.type']~='interface' or sec['.name']~=name or sec.proto~='none' then return false end
  for key in pairs(sec) do
    if type(key)~='string' or (key:sub(1,1)~='.' and key~='proto' and key~='device') then return false end
  end
  return (dev=='tun_'..name or dev=='tap_'..name) and sec.device==dev
end

function M.channels(network,openvpn,facts,null)
  if null==nil then null=false end
  network=type(network)=='table' and network or {}
  openvpn=type(openvpn)=='table' and openvpn or {}
  facts=type(facts)=='table' and facts or {}
  local rows={}
  local peers={}
  for _,s in ipairs(network) do
    local kind=s['.type']
    local iface=type(kind)=='string' and kind:match('^wireguard_(.+)$')
    if iface then
      local entry=peers[iface] or {count=0,active=0,name=nil,sections={},ours=true}
      entry.count=entry.count+1
      -- item 159 F-15: "Add a VPN channel" names its peers <interface>_peer<k> and never routes AllowedIPs
      entry.sections[#entry.sections+1]=s['.name']
      if s['.name']~=iface..'_peer'..entry.count or s.route_allowed_ips~='0' then entry.ours=false end
      if s.disabled~='1' then
        entry.active=entry.active+1
        local d=text(s.description)
        if not entry.name and d and #d>0 then entry.name=d end
      end
      peers[iface]=entry
    end
  end
  -- netifd interfaces by device, for the OpenVPN mapping (WireGuard interfaces never carry an OpenVPN device)
  local by_device={}
  local by_name={}
  for _,s in ipairs(network) do
    if s['.type']=='interface' and s.proto~='wireguard' and word(s['.name']) then
      if by_name[s['.name']]==nil then by_name[s['.name']]=s end
      for _,dev in ipairs(devices_of(s)) do
        if by_device[dev]==nil then by_device[dev]=s['.name'] elseif by_device[dev]~=s['.name'] then by_device[dev]=false end
      end
    end
  end
  for _,s in ipairs(network) do
    local iface=s['.name']
    if s['.type']=='interface' and s.proto=='wireguard' and word(iface,15) then
      local p=peers[iface] or {count=0,active=0}
      local row={id='wireguard:'..iface,section=iface,protocol='wireguard',name=string.sub(p.name or iface,1,64),
        group_id='',profile_id=iface,vendor_profile_group_id=null,vendor_tunnel_id='wireguard:'..iface,interface=iface,
        administrative_state=admin_state(s.disabled),platform=M.PLAIN,source='netifd',peers=p.active}
      local imported=p.count>0 and p.ours==true
      for _,x in ipairs(p.sections or {}) do if not word(x) then imported=false end end
      row.imported=imported
      if imported then local list={};for i,x in ipairs(p.sections) do list[i]=x end;row.peer_sections=list end
      if p.active==0 then row.notice='PLAIN-WG-NO-PEER' end
      rows[#rows+1]=row
    end
  end
  for _,s in ipairs(openvpn) do
    local name=s['.name']
    local fact=type(facts[name])=='table' and facts[name] or {}
    local server=s.mode=='server' or s.server~=nil or s.server_bridge~=nil or fact.server==true
    local sample=M.OPENVPN_SAMPLES[name] and s.enabled~='1'
    if s['.type']=='openvpn' and word(name) and not server and not sample then
      local dev=text(s.dev) or fact.dev
      local iface=exact_device(dev) and by_device[dev] or nil
      if iface==false then iface=nil end
      local state=s.enabled=='1' and 'enabled' or (s.enabled==nil or s.enabled=='0') and 'disabled' or 'unknown'
      local row={id='openvpn:'..name,section=name,protocol='openvpn',name=name,group_id='',profile_id=name,
        vendor_profile_group_id=null,vendor_tunnel_id=iface and ('openvpn:'..iface) or null,interface=iface or null,
        administrative_state=state,platform=M.PLAIN,source='openvpn',imported=s.config==M.IMPORT_DIR..'/homensai_'..name..'.ovpn'}
      if not iface then row.notice='PLAIN-OVPN-NO-INTERFACE'
      elseif row.imported and iface==name and own_interface(by_name[name],name,dev) then row.own_interface=true end
      rows[#rows+1]=row
    end
  end
  return rows
end

function M.plan(row,action)
  if not M.ACTIONS[action] then return nil,'PLAIN-CHANNEL-ACTION' end
  if type(row)~='table' then return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE' end
  if action=='remove' then return M.remove_plan(row) end
  if row.administrative_state=='disabled' and action~='down' then return nil,'PLAIN-CHANNEL-DISABLED' end
  if row.protocol=='wireguard' then
    if not word(row.interface,15) then return nil,'PLAIN-CHANNEL-NO-INTERFACE' end
    local object='network.interface.'..row.interface
    local up={'ubus','call',object,'up'}
    local down={'ubus','call',object,'down'}
    if action=='up' then return {up} elseif action=='down' then return {down} end
    return {down,up}
  elseif row.protocol=='openvpn' then
    if not word(row.section) then return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE' end
    local verb=action=='up' and 'start' or action=='down' and 'stop' or 'restart'
    return {{M.OPENVPN_INIT,verb,row.section}}
  end
  return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE'
end

-- remove_plan(row) (item 159 F-15): only a channel "Add a VPN channel" created (row.imported); others are refused (the
-- page offers the button for imported channels only; LuCI removes the others). Python twin: plain_openwrt._remove_plan.
function M.remove_plan(row)
  if row.imported~=true then return nil,'PLAIN-CHANNEL-ACTION' end
  local reload={'ubus','call','network','reload'}
  if row.protocol=='wireguard' then
    local iface,sections=row.interface,row.peer_sections
    if not word(iface,15) or type(sections)~='table' then return nil,'PLAIN-CHANNEL-NO-INTERFACE' end
    for _,x in ipairs(sections) do if not word(x) then return nil,'PLAIN-CHANNEL-NO-INTERFACE' end end
    local steps={{'ubus','call','network.interface.'..iface,'down'}}
    for _,x in ipairs(sections) do steps[#steps+1]={'uci','delete','network.'..x} end
    steps[#steps+1]={'uci','delete','network.'..iface};steps[#steps+1]={'uci','commit','network'};steps[#steps+1]=reload
    return steps
  elseif row.protocol=='openvpn' then
    local name=row.section
    if not word(name,11) or not string.find(name,'^[A-Za-z][A-Za-z0-9_]*$') then return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE' end
    local steps={{M.OPENVPN_INIT,'stop',name},{'uci','delete','openvpn.'..name},{'uci','commit','openvpn'}}
    -- a12-5: network.<name> only when channels() proved it is the interface our import wrote (a same-named section of
    -- the owner's stays; the OpenVPN instance and our files are still removed)
    if row.own_interface==true and row.interface==name then steps[#steps+1]={'uci','delete','network.'..name};steps[#steps+1]={'uci','commit','network'} end
    steps[#steps+1]={'rm','-f',M.IMPORT_DIR..'/homensai_'..name..'.ovpn',M.IMPORT_DIR..'/homensai_'..name..'.auth'}
    steps[#steps+1]=reload
    return steps
  end
  return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE'
end

-- openvpn_facts(sections, read): the 'dev' line (and a server mode) of each instance's own config file under /etc/openvpn;
-- read(path, limit) -> text|nil. Nothing else of the file is looked at (it holds keys and passwords).
function M.openvpn_facts(sections,read)
  local facts={}
  for _,s in ipairs(type(sections)=='table' and sections or {}) do
    local path=text(s.config)
    local name=s['.name']
    if word(name) and path and #path<=109 and path:match('^/etc/openvpn/[A-Za-z0-9_.-]+$') then
      local content=read(path,65536)
      if type(content)=='string' then
        local fact={}
        for line in (content..'\n'):gmatch('([^\n]*)\n') do
          local dev=line:match('^%s*dev%s+(%S+)')
          if dev and fact.dev==nil then fact.dev=dev end
          if line:match('^%s*server%s') or line:match('^%s*server$') or line:match('^%s*server%-bridge') or line:match('^%s*mode%s+server') then fact.server=true end
        end
        facts[name]=fact
      end
    end
  end
  return facts
end

-- read_router(uci_cursor, read[, null]): platform, rows of this router (rows empty unless plain OpenWrt). The only reader
-- with I/O here; inventory.lua and plain_channel.lua share it.
function M.read_router(cursor,read,null)
  local kind=M.platform(function(path) return read(path,4096) end)
  if kind~=M.PLAIN then return kind,{} end
  local function sections(config)
    local out={}
    cursor:foreach(config,nil,function(s) out[#out+1]=s end)
    return out
  end
  local network,openvpn=sections('network'),sections('openvpn')
  return kind,M.channels(network,openvpn,M.openvpn_facts(openvpn,read),null)
end

function M.read_file(path,limit)
  local f=io.open(path,'r')
  if not f then return nil end
  local data=f:read(limit or 65536)
  f:close()
  return data
end

-- device_binding(device, answers, ifindex): the probe binding of a plain OpenWrt tunnel. GL.iNet marks each tunnel's
-- traffic (one fwmark rule per tunnel table); stock OpenWrt has no such rule, so the checks are bound to the device only
-- (SO_BINDTODEVICE; the Lua monitor never sets a mark anyway). answers: the decoded `ip -4 -j route get <target> oif
-- <device>` of every probe target; each must leave through that device. mark 0 = no mark; table '254' = main.
-- Auto never accepts such a binding (recovery.lua/pair checks mark > 0), so it is monitoring only.
function M.device_binding(device,answers,ifindex)
  if not word(device,15) then return {code='ROUTE-001'} end
  for _,answer in ipairs(type(answers)=='table' and answers or {}) do
    if type(answer)~='table' or #answer~=1 or type(answer[1])~='table' or answer[1].dev~=device then
      return {code='ROUTE-001',device=device}
    end
  end
  if type(answers)~='table' or #answers==0 then return {code='ROUTE-001',device=device} end
  if type(ifindex)~='number' or ifindex%1~=0 or ifindex<=0 then return {code='CHECK-001',device=device} end
  return {device=device,mark=0,table='254',ifindex=ifindex}
end

function M.request(body,platform,rows)
  if platform==M.GL then return nil,'PLAIN-CHANNEL-GL-FIRMWARE' end
  if platform~=M.PLAIN then return nil,'PLAIN-CHANNEL-PLATFORM-UNKNOWN' end
  if type(body)~='table' or type(body.profile)~='string' or type(body.action)~='string' then return nil,'PLAIN-CHANNEL-REQUEST' end
  if not M.ACTIONS[body.action] then return nil,'PLAIN-CHANNEL-ACTION' end
  if #body.profile>96 or not body.profile:match('^[A-Za-z0-9_.:-]+$') then return nil,'PLAIN-CHANNEL-REQUEST' end
  local found=nil
  for _,row in ipairs(type(rows)=='table' and rows or {}) do if row.id==body.profile then found=row end end
  if not found then return nil,'PLAIN-CHANNEL-UNKNOWN-PROFILE' end
  local steps,code=M.plan(found,body.action)
  if not steps then return nil,code end
  return {row=found,steps=steps}
end

-- run(body, env): one page request (plain_channel.lua; Python twin plain_openwrt.run). env: platform, rows,
-- execute(argv) -> exit code, lock() -> true|false, unlock(). The steps run in order under the lock; the first failing step
-- stops the rest. {done, code, profile, action, steps | failed}.
function M.run(body,env)
  local checked,code=M.request(body,env.platform,env.rows)
  if not checked then return {done=false,code=code} end
  if not env.lock() then return {done=false,code='PLAIN-CHANNEL-BUSY'} end
  local ok,result=pcall(function()
    for _,argv in ipairs(checked.steps) do
      local okx,rc=pcall(env.execute,argv)
      if not okx or rc~=0 then
        return {done=false,code='PLAIN-CHANNEL-COMMAND-FAILED',profile=body.profile,action=body.action,failed=argv[1]..' '..argv[#argv]}
      end
    end
    return {done=true,profile=body.profile,action=body.action,steps=#checked.steps}
  end)
  env.unlock()
  if not ok then return {done=false,code='PLAIN-CHANNEL-COMMAND-FAILED',profile=body.profile,action=body.action} end
  return result
end

-- Item 159 F-09 (VM OpenWrt 24.10.8): a WireGuard server that stopped answering and a live server without Internet both
-- showed VPN-003. WireGuard says which: no handshake for more than HANDSHAKE_STALE s (it re-handshakes every 2 minutes
-- while traffic flows; the probes always send) = the server does not answer -> the existing VPN-001; a fresh handshake keeps
-- VPN-003 (alive, passes nothing). Plain OpenWrt only. Python twin: plain_openwrt.py (wg_latest, mark_dead_peers).
M.HANDSHAKE_STALE=180
function M.wg_latest(text)
  if type(text)~='string' then return nil end
  local latest=nil
  for line in string.gmatch(text,'[^\n]+') do
    local _,stamp=string.match(line,'^%s*(%S+)%s+(%d+)%s*$')
    if stamp then local v=tonumber(stamp);if latest==nil or v>latest then latest=v end end
  end
  return latest
end
function M.wg_device_ok(device) return type(device)=='string' and string.find(device,'^[A-Za-z][A-Za-z0-9_.-]*$')~=nil and #device<=15 end
-- mark_dead_peers(rows, now, read): read(device) -> latest (unix time, 0 never) | nil. Returns the ids changed.
function M.mark_dead_peers(rows,now,read,null)
  local changed={}
  for _,row in ipairs(type(rows)=='table' and rows or {}) do
    if type(row)=='table' and row.protocol=='wireguard' and row.code=='VPN-003' then
      local device=type(row.device)=='string' and row.device or row.interface
      local latest=M.wg_device_ok(device) and read(device) or nil
      if latest~=nil then
        local age=latest~=0 and now-latest or nil
        if age==nil or age>M.HANDSHAKE_STALE then
          row.code='VPN-001';row.cause='wg-handshake-stale'
          if age==nil then row.handshake_age_s=null else row.handshake_age_s=math.floor(age+0.5) end
          changed[#changed+1]=row.id
        end
      end
    end
  end
  return changed
end

return M
