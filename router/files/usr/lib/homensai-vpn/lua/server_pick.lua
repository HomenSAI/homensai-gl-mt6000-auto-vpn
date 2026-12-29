-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- server_pick.lua: the best server inside a channel (2.1.0, docs/architecture/SERVER-PICK-DESIGN-2026-11-02.ru.md).
-- Lua port of server_pick.py - the same reading, ranking, file order, switch steps and published block (shared
-- cases: router/tests/server_pick_cases.json). Pure logic over an injected `io`; the monitor runs one round off its
-- event loop in a child (`lua server_pick.lua job <runtime>/server-pick-request.json`) at most every MEASURE_EVERY
-- seconds and right after a channel failure.
--
-- GL firmware facts (MT3000, GL 4.x, read 02.11.2026): every VPN tunnel is a route_policy rule (tunnel_id, via_type,
-- via, group_id, peer_id | client_id, profiles='/etc/vpn_profiles.d/profile<tunnel_id>'); the profiles file holds one
-- candidate per line, `[proto:]<group>_<id>`; /usr/bin/tunnel-switch.sh takes the NEXT line after the current one,
-- round robin, without looking at ping. So:
--   measure  OpenVPN: TCP connect time to the first reachable `remote` (ICMP is closed on some servers); WireGuard:
--            busybox ping of `end_point` (a name may move to another machine; ping resolves it); CR-10: a server
--            may drop ICMP, so the CURRENT peer whose ping fails is still alive while its interface shook hands less
--            than HANDSHAKE_FRESH s ago (`wg show <iface> latest-handshakes`; alive, latency unknown). From the router
--            itself through the WAN, without raising a tunnel: not LAN traffic, no leak rule applies;
--   order    the best live server goes right after the current line, so the firmware's own round robin takes it
--            next (no switch of ours); written atomically and only when the text changes;
--   switch   an IDLE (not carrying) failed tunnel gets the best server the way tunnel-switch.sh does it (uci +
--            ifdown/ifup of that interface only). Refused while the tunnel carries traffic, while the firmware's own
--            switch holds its lock, with Auto off or the owner switch `server_pick` off (default off until the router
--            check). Hysteresis: a working server is replaced only by one >= 20 % faster; <= CHANGES per hour per tunnel.
--   stage 2  (MT3000 02.11.2026: a change made outside the pair cost the working channel a 7 s LAN stall and a pair
--            readopt) the job never switches itself any more: it writes the hand-off CHANGE and the Auto supervisor
--            (lua/pair.lua / pair_auto.py) changes the idle reserve inside its own lock, re-binds its session
--            (rebind()), waits for the tunnel (CONNECT_WAIT), verifies it through the tunnel and rolls back on failure.
-- Every measurement and switch is gated by the owner switch; with it off the block lists the candidates only.
if arg and arg[0] and string.find(arg[0],'server_pick%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local canon=require('canon')

local M={}
local NULL=canon.null
M.PICKED='SERVER-PICKED';M.FAILED='SERVER-PICK-FAILED';M.WAITING='SERVER-PICK-WAITING-VENDOR'
M.LIMIT='SERVER-PICK-LIMIT';M.CARRYING='SERVER-PICK-CARRYING';M.OFF='SERVER-PICK-OFF'
M.REQUESTED='SERVER-PICK-REQUESTED';M.DEFERRED='SERVER-PICK-DEFERRED'
M.CHANGING='SERVER-CHANGING'  -- the Auto status reason while its own server change waits for the tunnel (stage 2)
-- a12-65 (server_pick.py: the meaning): a new WireGuard server without a handshake in WG_HANDSHAKE_WAIT s is rolled back at
-- once; a server that did not come up is not picked for REJECT_HOLD s; EXHAUST_COUNT of them within EXHAUST_WINDOW s stop
-- the tunnel's changes for EXHAUST_WINDOW s
M.NO_HANDSHAKE='WG-SERVER-NO-HANDSHAKE';M.EXHAUSTED='SERVER-PICK-EXHAUSTED'
-- a12-66 (SRV-NOHS; server_pick.py: the meaning): a WireGuard candidate that does not answer a probe handshake from a
-- temporary interface within PROBE_WAIT s is not changed to (nothing written) and is rejected like NO_HANDSHAKE
-- a12-70 (server_pick.py: the meaning): PROBE_WAIT 5 -> 12 s (3 initiations: 0, ~5.2, ~10.5 s); the first handshake ends the
-- probe at once; no handshake -> WG-SERVER-SILENT (no UDP packet from the server, nft counter) or WG-SERVER-LOADED (cookie
-- replies only); the old WG-SERVER-NO-ANSWER (5 s) is superseded and never emitted
M.SILENT='WG-SERVER-SILENT';M.LOADED='WG-SERVER-LOADED';M.PROBE_WAIT=12;M.PROBE_SECONDS=30;M.PROBE_LOCK_WAIT=15
-- a12-70 (server_pick.py: the meaning of each): clock trust (T4), AUTH_FAILED like the NordVPN client + account suspicion, tx/rx
M.CLOCK_UNSYNCED='SERVER-CHECK-CLOCK-UNSYNCED';M.CLOCK_FILE='ntp-synced';M.CLOCK_GRACE=600
M.CLOCK_HOLD=120  -- a12-71 (Nano ac50b097 X1; server_pick.CLOCK_HOLD: the meaning)
M.ACCOUNT_LIMIT='ACCOUNT-SESSION-LIMIT-SUSPECTED';M.AUTH_PAUSED='OVPN-AUTH-RETRY-PAUSED'
M.AUTH_K_DEFAULT=3;M.AUTH_K_MIN=1;M.AUTH_K_MAX=10;M.AUTH_PAUSE=120;M.AUTH_WINDOW=1800;M.ACCOUNT_WINDOW=600;M.ACCOUNT_HOLD=1800;M.AUTH_RECENT_MAX=16
M.ACCOUNT_RETRY=300  -- a12-70 NANO-A (Nano ac50b097 X4; owner X2 rate limit): server_pick.ACCOUNT_RETRY
M.BUDGET_FULL='ACCOUNT-SESSION-BUDGET-FULL';M.BUDGET_OTHER_DEFAULT=2;M.BUDGET_LIMIT_DEFAULT=10;M.BUDGET_MAX=50;M.BUDGET_NEAR=1
M.DATA_SILENT='TUNNEL-DATA-SILENT';M.TXRX_WINDOW=15;M.TXRX_STALE=300;M.TXRX_IDLE=32;M.TXRX_FILE='tunnel-txrx.json'
-- a12-67 (owner 21.11 ~22:05, server_pick.py: the meaning): OpenVPN candidates got a connect test of a temporary openvpn
-- instance; a12-69: a check without a session (the change is the test); a host that is the current server of another channel is refused for both protocols
M.WG_HOST_SHARED='WG-SERVER-HOST-SHARED';M.OVPN_AUTH_FAILED='OVPN-SERVER-AUTH-FAILED';M.OVPN_TLS_FAILED='OVPN-SERVER-TLS-FAILED'
M.OVPN_NO_CONNECT='OVPN-SERVER-NO-CONNECT';M.OVPN_HOST_SHARED='OVPN-SERVER-HOST-SHARED'
M.OVPN_PROBE_WAIT=20;M.OVPN_PROBE_SECONDS=10;M.OVPN_PROBE_EVERY=60
M.PROBE_REJECT={['silent']=true,['loaded']=true,['neighbour']=true,['auth-failed']=true,['tls-error']=true}
-- a12-71 (server_pick.PROBE_NO_EVIDENCE / BUDGET_DEFER): the verdicts that are no evidence while the uplink is down or the clock is not synced;
-- the reason a WireGuard change waits at the account budget limit without a fresh probe 'ok' of that server
M.PROBE_NO_EVIDENCE={['silent']=true,['loaded']=true,['auth-failed']=true,['tls-error']=true,['no-answer']=true}
M.BUDGET_DEFER='account-budget-full-no-fresh-probe'
M.WG_HANDSHAKE_WAIT=20;M.REJECT_HOLD=1800;M.EXHAUST_COUNT=3;M.EXHAUST_WINDOW=3600
M.CODES={[M.PICKED]=true,[M.FAILED]=true,[M.WAITING]=true,[M.LIMIT]=true,[M.CARRYING]=true,[M.OFF]=true,[M.REQUESTED]=true,[M.DEFERRED]=true}
M.EVENT_CODES={[M.PICKED]=true,[M.FAILED]=true,[M.WAITING]=true,[M.LIMIT]=true}
-- a12-60: the supervisor's refusals of a hand-off (CARRYING, DEFERRED) are shown too, once per tunnel and reason per NOTE_EVERY s
M.NOTE_CODES={[M.CARRYING]=true,[M.DEFERRED]=true}
M.OUTCOME_CODES={[M.PICKED]=true,[M.FAILED]=true,[M.WAITING]=true,[M.LIMIT]=true,[M.CARRYING]=true,[M.DEFERRED]=true,[M.NO_HANDSHAKE]=true,[M.EXHAUSTED]=true,[M.SILENT]=true,[M.LOADED]=true,[M.CLOCK_UNSYNCED]=true,[M.ACCOUNT_LIMIT]=true,[M.AUTH_PAUSED]=true,[M.DATA_SILENT]=true,[M.BUDGET_FULL]=true,[M.WG_HOST_SHARED]=true,[M.OVPN_AUTH_FAILED]=true,[M.OVPN_TLS_FAILED]=true,[M.OVPN_NO_CONNECT]=true,[M.OVPN_HOST_SHARED]=true}
M.NOTE_EVERY=600;M.NOTE_KEEP=86400
M.MEASURE_EVERY=600;M.RETRY_CARRYING=20;M.RETRY_AGAIN=60;M.CHANGES=4;M.WINDOW=3600
M.TCP_TIMEOUT=1.5;M.TCP_ATTEMPTS=4;M.TCP_SAMPLES=3
M.PING={'ping','-c','3','-W','1','-w','5'};M.PING_SECONDS=8;M.EXEC_SECONDS=20
M.HANDSHAKE_FRESH=180;M.HANDSHAKE_SECONDS=5  -- CR-10: the 3 minutes of plain_openwrt HANDSHAKE_STALE; one `wg show` bound
M.MAX_TUNNELS=8;M.MAX_CANDIDATES=32;M.MAX_MEASURED=12;M.MAX_ENDPOINTS=8;M.MAX_TEXT=262144
M.RESULT='server-pick.json';M.STATE='server-pick-state.json';M.REQUEST='server-pick-request.json'
M.CHANGE='server-pick-change.json'  -- the monitor job's hand-off to the Auto supervisor (stage 2)
M.EVENT='server-pick-event.json'    -- the supervisor's last outcome, read by both monitors as history events
M.REQUEST_AGE=900;M.CONNECT_WAIT=60;M.SETTLE_WAIT=90
M.LOCKS={'/var/run/tunnel-switch-tid-%d.lock','/var/run/tunnel-switch-network-switch.lock'}
M.TEXT={[M.PICKED]='server of the channel changed',[M.FAILED]='server change of the channel failed',
  [M.WAITING]='the firmware is switching this channel itself; waiting',[M.LIMIT]='server change limit reached (4 per hour)',
  [M.CARRYING]='the channel carries traffic; its server is never changed',[M.OFF]='server pick is off',
  [M.REQUESTED]='server change handed to Auto',[M.DEFERRED]='Auto is not ready for a server change; waiting',
  [M.NO_HANDSHAKE]='the new WireGuard server did not answer (no handshake in 20 s); the previous one is back',
  [M.EXHAUSTED]='three different servers of the channel did not come up within an hour; its server changes stop for 1 h',
  [M.SILENT]='the new WireGuard server sent no packet to a test handshake (12 s); the tunnel was not touched',
  [M.LOADED]='the new WireGuard server answered a test handshake with cookie replies only (under load, 12 s); the tunnel was not touched',
  [M.CLOCK_UNSYNCED]='a failed server check before the clock sync is no evidence; the check repeats after the sync',
  [M.ACCOUNT_LIMIT]='AUTH_FAILED from two different hosts: login limited by the account or the login rate (session limit or rate limit); no server is penalised, no new OpenVPN session at once, stepped retry 5/10/20/30 min',
  [M.AUTH_PAUSED]='AUTH_FAILED below the threshold in a row: the server is kept, retry after a pause',
  [M.DATA_SILENT]='the tunnel sends but receives nothing for 15 s: its current server is dead',
  [M.BUDGET_FULL]='the VPN account has no free session: no test session is opened, the change replaces the old session',
  [M.OVPN_AUTH_FAILED]='the new OpenVPN server refused the login (AUTH_FAILED) after the change; the previous server is back',
  [M.OVPN_TLS_FAILED]='the new OpenVPN server failed the TLS handshake after the change; the previous server is back',
  [M.OVPN_NO_CONNECT]='the new OpenVPN server did not connect within 60 s after the change; the previous server is back',
  [M.WG_HOST_SHARED]='the new WireGuard server is the current server of another tunnel (one key, one server); the tunnel was not touched',
  [M.OVPN_HOST_SHARED]='the new OpenVPN server is the current server of another channel; the tunnel was not touched'}
local IFACE={openvpn='^ovpnclient[0-9]+$',wireguard='^wgclient[0-9]+$'}

local function none(v) return v==nil or v==NULL end
local function n0(v) if v==nil then return NULL end;return v end
local function is_list(v) return canon.is_array(v) end
local function is_dict(v) return canon.is_object(v) end
local function sized(s,low,high) return type(s)=='string' and #s>=low and #s<=high end
local function digits(v) if sized(v,1,9) and string.find(v,'^[0-9]+$') then return v end;return nil end
M.digits=digits
local function iface_ok(protocol,v) return IFACE[protocol]~=nil and sized(v,1,14) and string.find(v,IFACE[protocol])~=nil and #string.match(v,'[0-9]+$')<=4 end
local function strip(s) return (string.match(s,'^[ \t\r]*(.-)[ \t\r]*$')) end
local function lines_of(text)
  local out={};local start=1
  while true do
    local i=string.find(text,'\n',start,true)
    if not i then out[#out+1]=string.sub(text,start);return out end
    out[#out+1]=string.sub(text,start,i-1);start=i+1
  end
end
-- `[proto:]<group>_<id>` (Python _LINE): group, id or nil
local function line_parts(s)
  if type(s)~='string' then return nil end
  local proto,g,i=string.match(s,'^([a-z]+):([0-9]+)_([0-9]+)$')
  if proto then if #proto>16 then return nil end else g,i=string.match(s,'^([0-9]+)_([0-9]+)$') end
  if not g or #g>9 or #i>9 then return nil end
  return g,i
end
M.line_parts=line_parts
local function location(v)
  if not sized(v,1,64) or string.find(v,'[%z\1-\31\127]') or not canon.valid_utf8(v) or string.find(v,'\239\191\189',1,true) then return NULL end
  return v
end
M.location=location

-- milliseconds as a whole number (the same rounding in Python), nil when not a sane reading
function M.whole_ms(v)
  if canon.is_float(v) then v=canon.number(v) end
  if type(v)~='number' or v~=v or v<0 or v>60000 then return nil end
  return math.floor(v+0.5)
end

-- the value part of a `uci show` line -> list of strings ('a' 'b', 'it'\''s', bare words), nil when broken
function M.uci_values(raw)
  local out,token,i,n={},nil,1,#raw
  while i<=n do
    local c=string.sub(raw,i,i)
    if c=="'" then
      local e=string.find(raw,"'",i+1,true)
      if not e then return nil end
      token=(token or '')..string.sub(raw,i+1,e-1);i=e+1
    elseif string.sub(raw,i,i+1)=="\\'" then token=(token or '').."'";i=i+2
    elseif c==' ' or c=='\t' then
      if token then out[#out+1]=token;token=nil end
      i=i+1
    else token=(token or '')..c;i=i+1 end
  end
  if token then out[#out+1]=token end
  return out
end

-- `uci show` text (several configs) -> {config={section={['.type']=type, option=str | {str...}}}}
function M.parse_uci(text)
  local out={}
  if type(text)~='string' or #text>M.MAX_TEXT then return out end
  for _,line in ipairs(lines_of(text)) do
    local eq=string.find(line,'=',1,true)
    if eq then
      local key,raw=string.sub(line,1,eq-1),string.sub(line,eq+1)
      local parts={};for p in string.gmatch(key..'.','([^.]*)%.') do parts[#parts+1]=p end
      if #parts>=2 and #parts<=3 and sized(parts[1],1,32) and string.find(parts[1],'^[a-z_]+$') and sized(parts[2],1,64)
         and string.find(parts[2],'^[%w_@%[%]%-]+$') then
        local values=M.uci_values(raw)
        if values and #values>0 then
          out[parts[1]]=out[parts[1]] or {}
          local section=out[parts[1]][parts[2]] or {}
          out[parts[1]][parts[2]]=section
          if #parts==2 then section['.type']=values[1]
          elseif sized(parts[3],1,64) and string.find(parts[3],'^[%w_]+$') then section[parts[3]]=#values==1 and values[1] or values end
        end
      end
    end
  end
  return out
end

-- chains: kernel.parse_mangle(); the marks (numbers) of the TUNNEL<id>_ROUTE_POLICY jumps of ROUTE_POLICY, in order; nil when unreadable
function M.jump_marks(chains,fields)
  if type(chains)~='table' or type(chains.ROUTE_POLICY)~='table' then return nil end
  local out={}
  for _,tokens in ipairs(chains.ROUTE_POLICY) do
    local ok,entry=pcall(fields,tokens)
    if not ok then return nil end
    local target=entry['-j']
    if type(target)=='string' and string.find(target,'^TUNNEL[0-9]+_ROUTE_POLICY$') then
      local mark=nil
      for _,rule in ipairs(chains[target] or {}) do
        local fok,set=pcall(fields,rule)
        if not fok then return nil end
        if set['-j']=='MARK' and type(set['--set-xmark'])=='string' then
          local v=string.match(set['--set-xmark'],'^([0-9]+)/[0-9]+$')
          mark=v and tonumber(v) or nil
          break
        end
      end
      out[#out+1]=mark or false
    end
  end
  return out
end

function M.parse_mark(v)
  if type(v)~='string' then return nil end
  local hex=string.match(v,'^0[xX]([0-9a-fA-F]+)$')
  if not hex or #hex>8 then return nil end
  return tonumber(hex,16)
end

-- route_policy rules with a tunnel id, a protocol and a profiles file, by tunnel id
function M.tunnels(uci)
  local rows={}
  for name,s in pairs(uci.route_policy or {}) do
    local protocol,tunnel,path=s.via_type,digits(s.tunnel_id),s.profiles
    if IFACE[protocol] and tunnel and sized(path,1,64) and string.find(path,'^/etc/vpn_profiles%.d/profile[0-9]+$') and #string.match(path,'[0-9]+$')<=9 then
      rows[#rows+1]={section=name,tunnel_id=tonumber(tunnel),protocol=protocol,interface=iface_ok(protocol,s.via) and s.via or nil,
        -- review F-47 (06.11.2026): OpenVPN reads client_id only, WireGuard peer_id only (server_pick.py): an OpenVPN
        -- rule without client_id never borrows a peer_id
        group_id=digits(s.group_id),current_id=digits(protocol=='openvpn' and s.client_id or protocol~='openvpn' and s.peer_id or nil),profiles=path,mark=M.parse_mark(s.mark)}
    end
  end
  table.sort(rows,function(a,b) if a.tunnel_id~=b.tunnel_id then return a.tunnel_id<b.tunnel_id end;return a.section<b.section end)
  local out={};for i=1,math.min(#rows,M.MAX_TUNNELS) do out[i]=rows[i] end
  return out
end

-- candidate lines of a profiles file -> {{profile, group_id, profile_id}}; blank, # and foreign lines skipped
function M.parse_profiles(text)
  local out,seen={},{}
  if type(text)~='string' or #text>M.MAX_TEXT then return out end
  for _,line in ipairs(lines_of(text)) do
    local s=strip(line)
    local g,i=line_parts(s)
    if g and not seen[s] then
      seen[s]=true;out[#out+1]={profile=s,group_id=g,profile_id=i}
      if #out>=M.MAX_CANDIDATES then break end
    end
  end
  return out
end

function M.hostname(v)
  if not sized(v,3,253) then return false end
  local parts=0
  for label in string.gmatch(v..'.','([^.]*)%.') do
    if not (#label>=1 and #label<=63 and string.find(label,'^[%w][%w%-]*$')) then return false end
    parts=parts+1
  end
  return parts>=2 and parts<=7
end

-- `network.interface dump` rows -> the device of the up non-VPN interface with the lowest-metric default route
function M.pick_uplink(rows)
  local best_metric,best
  for _,row in ipairs(is_list(rows) and rows or {}) do
    local name,device=is_dict(row) and row.interface,is_dict(row) and row.l3_device
    local skip=type(name)~='string' or string.find(name,'^wgclient') or string.find(name,'^ovpnclient') or string.find(name,'^wgserver')
      or string.find(name,'^ovpnserver') or string.find(name,'^lan') or string.find(name,'^loopback')
    if not skip and row.up==true and sized(device,1,15) and string.find(device,'^[%w_.%-]+$') then
      for _,route in ipairs(is_list(row.route) and row.route or {}) do
        if is_dict(route) and route.target=='0.0.0.0' and route.mask==0 then
          local metric=type(route.metric)=='number' and route.metric or 0
          if best_metric==nil or metric<best_metric then best_metric,best=metric,device end
        end
      end
    end
  end
  return best
end

-- (host, port) of 'host:port' / 'host port' / '[v6]:port', or nil. a12-13 CR-08 (review 10.11.2026): a WireGuard end_point
-- with an IPv6 literal '[2001:db8::1]:51820' was never usable. Python: server_pick._endpoint.
function M.endpoint_parts(v)
  if type(v)~='string' then return nil end
  local host,port=string.match(v,'^([%w][%w%.%-]*)[: ]([0-9]+)$')
  if host and #host>253 then host=nil end
  if not host then
    host,port=string.match(v,'^%[([%x%.:]+)%]:([0-9]+)$')
    if host and (#host<2 or #host>45 or select(2,string.gsub(host,':',''))<2) then host=nil end
  end
  if not host or #port>5 then return nil end
  local n=tonumber(port)
  if n<1 or n>65535 then return nil end
  return host,n
end

function M.endpoints(protocol,section)
  local raw=type(section)=='table' and section[protocol=='openvpn' and 'remote' or 'end_point'] or nil
  local list=type(raw)=='string' and {raw} or (type(raw)=='table' and raw or {})
  local out={}
  for _,v in ipairs(list) do
    local host,port=M.endpoint_parts(v)
    if host and #out<M.MAX_ENDPOINTS then out[#out+1]={host=host,port=port} end
  end
  -- Provider peers (NordVPN via GL) keep no end_point in uci; their name is the server host name (MT3000, 02.11.2026).
  local name=protocol=='wireguard' and #out==0 and type(section)=='table' and section.name or nil
  if M.hostname(name) then out[1]={host=name,port=51820} end
  return out
end

-- the tunnel's candidates with their server data: profile, config name, location, endpoints, current
local function filled(v)
  if type(v)=='string' then return string.find(v,'[^ \t]')~=nil end
  if type(v)=='table' then for _,x in ipairs(v) do if filled(x) then return true end end end
  return false
end

-- a candidate this supervisor may change to (server_pick.switchable: the reasons). OpenVPN: yes. WireGuard: a host:port
-- end_point, public_key and allowed_ips on the peer, private_key and an address on the peer or its group_<group_id>
function M.switchable(protocol,section,uci)
  if protocol=='openvpn' then return true end
  if type(section)~='table' then return false end
  local raw=section.end_point
  local list=type(raw)=='string' and {raw} or (type(raw)=='table' and raw or {})
  local ok=false
  for _,v in ipairs(list) do
    if M.endpoint_parts(v) then ok=true end
  end
  if not ok then return false end
  local gid=digits(section.group_id)
  local group=gid and type(uci)=='table' and type(uci.wireguard)=='table' and uci.wireguard['group_'..gid] or nil
  if type(group)~='table' then group={} end
  local function either(key) return filled(section[key]) or filled(group[key]) end
  return filled(section.public_key) and filled(section.allowed_ips) and either('private_key') and (either('address_v4') or either('address_v6'))
end

function M.candidates(tunnel,profiles_text,uci)
  local rows={}
  for _,e in ipairs(M.parse_profiles(profiles_text)) do
    local config,section
    if tunnel.protocol=='openvpn' then config=e.group_id..'_'..e.profile_id;section=(uci.ovpnclient or {})[config]
    else config='peer_'..e.profile_id;section=(uci.wireguard or {})[config] end
    rows[#rows+1]={profile=e.profile,group_id=e.group_id,profile_id=e.profile_id,config=config,
      location=type(section)=='table' and location(section.location) or NULL,endpoints=M.endpoints(tunnel.protocol,section),
      switchable=M.switchable(tunnel.protocol,section,uci),
      current=e.profile_id==tunnel.current_id and (tunnel.group_id==nil or e.group_id==tunnel.group_id)}
  end
  return rows
end

------------------------------------------------------------------------------------------------------
-- lanes discovery (docs/architecture/LANES-GL-2026-11-09.ru.md, step 1 "only watch": read, never write). Python
-- twin: server_pick.py rule_of/provider/project_rule (shared cases server_pick_cases.json, lanes_cases.json).
------------------------------------------------------------------------------------------------------
M.RULE_KINDS={all=true,targets=true,devices=true,vlan=true,mixed=true}
local function provider_ok(v) return sized(v,1,32) and string.find(v,'^[%w][%w ._()+%-]*$')~=nil end
-- one route_policy selector option -> its sorted non-blank strings (a single value or a list)
local function selector(v)
  local list=type(v)=='string' and {v} or (type(v)=='table' and v~=NULL and v or {})
  local out={}
  for _,x in ipairs(list) do if type(x)=='string' and string.find(x,'[^ \t]') then out[#out+1]=x end end
  table.sort(out)
  return out
end
-- djb2 of the bytes modulo 2^32 as 8 hex digits (two halves: no %x of a number >= 2^31 on a 32-bit long)
function M.djb2(text)
  local h=5381
  for i=1,#text do h=(h*33+string.byte(text,i))%4294967296 end
  return string.format('%04x%04x',math.floor(h/65536),h%65536)
end
-- L2: GL's per-tunnel target list (twin of server_pick.py list_path/list_digest/read_lists/targets_of)
M.LIST_MAX_LINES=100000
local function single(v)
  if type(v)=='table' and v~=NULL and #v==1 then v=v[1] end
  return type(v)=='string' and string.match(v,'^[ \t]*(.-)[ \t]*$') or nil
end
function M.list_path(section)
  if type(section)~='table' or section==NULL then return nil end
  local path=single(section.to_list_external)
  local name=path and string.match(path,'^/etc/domain_mac_list/(dst_net%d+)$')
  if name and #name-7<=12 and single(section.to)==name then return path end
  return nil
end
function M.list_digest(text)
  if type(text)~='string' then return nil end
  local seen,rows={},{}
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    line=string.match(line,'^[ \t\r]*(.-)[ \t\r]*$')
    if line~='' and not seen[line] then seen[line]=true;rows[#rows+1]=line end
  end
  if #rows==0 or #rows>M.LIST_MAX_LINES then return nil end
  table.sort(rows)
  return M.djb2('L:'..table.concat(rows,'\n')),#rows
end
function M.read_lists(uci_or_text,read)
  local rules=type(uci_or_text)=='string' and M.parse_uci(uci_or_text) or uci_or_text
  local policy=type(rules)=='table' and rules.route_policy or nil
  local out={}
  if type(policy)=='table' then
    for _,section in pairs(policy) do
      local path=M.list_path(section)
      if path and out[path]==nil then
        local ok,text=pcall(read,path)
        if ok and type(text)=='string' then out[path]=text end
      end
    end
  end
  return out
end
function M.targets_of(section,lists)
  local path=M.list_path(section)
  if path and type(lists)=='table' then return M.list_digest(lists[path]) end
  return nil
end
-- what the tunnel's route_policy rule sends into it (server_pick.rule_of: the reasons); selectors never published
function M.rule_of(section,lists)
  if type(section)~='table' or section==NULL then return NULL end
  local function text(key) local v=section[key];return type(v)=='string' and string.match(v,'^[ \t]*(.-)[ \t]*$') or '' end
  local from_type,to_type=text('from_type'),text('to_type')
  local froms=selector(section.from)
  local parts={selector(section.to),selector(section.to_manual),selector(section.to_list_external)}
  local tos=#parts[1]+#parts[2]+#parts[3]
  local has_from=#froms>0 or from_type~=''
  local has_to=tos>0 or to_type~=''
  local kind
  if not has_from and not has_to then kind='all'
  elseif has_from and has_to then kind='mixed'
  elseif has_to then kind='targets'
  elseif string.find(from_type,'[Vv][Ll][Aa][Nn]') or from_type=='interface' or from_type=='network' then kind='vlan'
  else kind='devices' end
  local digest,count=M.targets_of(section,lists)
  if digest then parts={{'list:'..digest},{},{}};tos=count end
  local signed=table.concat({from_type,table.concat(froms,','),to_type,table.concat(parts[1],','),table.concat(parts[2],','),table.concat(parts[3],',')},'|')
  local out=canon.object({kind=kind,from_count=#froms,to_count=tos,signature=M.djb2(signed),
    enabled=section.enabled=='1',killswitch=section.killswitch=='1'})
  if M.list_path(section)~=nil then out.list=digest and 'ok' or 'unreadable' end  -- L2: GL's per-tunnel list read or not
  if digest then out.targets=digest;out.from_key=M.djb2(table.concat({from_type,table.concat(froms,',')},'|')) end  -- a12-54 D5
  return out
end
M.LIST_STATES={ok=true,unreadable=true}
-- route_policy section names in `uci show` order (GL's priority order); python twin: route_order
function M.route_order(text)
  local out,seen={},{}
  for _,line in ipairs(lines_of(type(text)=='string' and text or '')) do
    local name,kind=string.match(string.match(line,'^%s*(.-)%s*$'),'^route_policy%.([%w_@%[%]%-]+)=([a-z_]+)$')
    -- a12-54 (Nano D3): only the VPN rules (type 'rule') take a slot
    if name and kind=='rule' and #name<=64 and not seen[name] then seen[name]=true;out[#out+1]=name end
  end
  return out
end
-- a rule on GL's per-tunnel list also tells its place in GL's order (the lane audit: neighbours)
function M.with_slot(rule,section,order)
  if is_dict(rule) and rule.list~=nil then
    for i,name in ipairs(order) do if name==section then rule.slot=i;break end end
  end
  return rule
end
-- the GL group name of the tunnel's servers (wireguard|ovpnclient group_<id>.group_name), or nil
function M.provider(uci,protocol,group_id)
  if type(uci)~='table' or not digits(group_id) then return nil end
  local config=uci[protocol=='wireguard' and 'wireguard' or 'ovpnclient']
  local section=type(config)=='table' and config['group_'..group_id] or nil
  local name=type(section)=='table' and section.group_name or nil
  if provider_ok(name) then return name end
  return nil
end
-- a published rule checked field by field, or null (absent in a block of an older version, or malformed)
function M.project_rule(rule)
  if not is_dict(rule) or type(rule.kind)~='string' or not M.RULE_KINDS[rule.kind] then return NULL end
  if not (type(rule.signature)=='string' and #rule.signature==8 and string.find(rule.signature,'^[0-9a-f]+$')) then return NULL end
  for _,k in ipairs({'from_count','to_count'}) do
    local v=rule[k]
    if type(v)~='number' or v%1~=0 or v<0 or v>100000 then return NULL end
  end
  if type(rule.enabled)~='boolean' or type(rule.killswitch)~='boolean' then return NULL end
  local out=canon.object({kind=rule.kind,from_count=rule.from_count,to_count=rule.to_count,signature=rule.signature,
    enabled=rule.enabled,killswitch=rule.killswitch})
  if type(rule.list)=='string' and M.LIST_STATES[rule.list] then out.list=rule.list end
  for _,k in ipairs({'targets','from_key'}) do
    if type(rule[k])=='string' and #rule[k]==8 and string.find(rule[k],'^[0-9a-f]+$') then out[k]=rule[k] end
  end
  local slot=rule.slot
  if type(slot)=='number' and slot%1==0 and slot>=1 and slot<=100000 then out.slot=slot end
  return out
end

local function quad(s)
  local a,b,c,d=string.match(s,'^([0-9]+)%.([0-9]+)%.([0-9]+)%.([0-9]+)$')
  return a~=nil and #a<=3 and #b<=3 and #c<=3 and #d<=3
end
local function decimal(s) local w,f=string.match(s,'^([0-9]+)%.?([0-9]*)$');return w~=nil and #w<=6 and #f<=6 and not (string.find(s,'%.$')) end
-- busybox/iputils ping output -> {address, avg_ms} (avg nil when nothing came back)
function M.parse_ping(text)
  local out={}
  if type(text)~='string' or #text>65536 then return out end
  for _,line in ipairs(lines_of(text)) do
    local ip=string.match(line,'^PING [^ ]+ %(([0-9.]+)%)')
    if ip and quad(ip) and out.address==nil then out.address=ip end
    local min,avg=string.match(line,'= ([0-9.]+)/([0-9.]+)/')
    if min and decimal(min) and decimal(avg) and (string.find(line,'round-trip',1,true) or string.find(line,'rtt',1,true)) then out.avg_ms=M.whole_ms(tonumber(avg)) end
  end
  return out
end

-- CR-10: `wg show <iface> latest-handshakes` text (`<public key>TAB<unix time>` per peer, 0 = never) -> true when the
-- newest handshake is younger than HANDSHAKE_FRESH s; a clock a little behind it (an NTP step) still counts
function M.handshake_fresh(text,now)
  if type(text)~='string' or #text>65536 or type(now)~='number' then return false end
  local latest=0
  for _,line in ipairs(lines_of(text)) do
    local key,epoch=string.match(string.gsub(line,'\r$',''),'^([^%s]+)\t([0-9]+)$')
    if key and #key<=64 and #epoch<=12 then local v=tonumber(epoch);if v>latest then latest=v end end
  end
  local age=now-latest
  return latest>0 and age>-M.HANDSHAKE_FRESH and age<M.HANDSHAKE_FRESH
end

-- CR-10: true when the WireGuard interface's peer shook hands within HANDSHAKE_FRESH s; false on any doubt
function M.handshake_alive(io_,interface,now)
  if not iface_ok('wireguard',interface) then return false end
  local ok,rc,text=pcall(io_.exec,{'wg','show',interface,'latest-handshakes'},M.HANDSHAKE_SECONDS)
  return ok and rc==0 and M.handshake_fresh(text,now)
end

-- a12-65 (P3; server_pick.handshake_after): the newest handshake is at or after the whole second of `since` (a change's time)
function M.handshake_after(text,since)
  local s=type(since)~='boolean' and canon.number(since) or nil
  if type(text)~='string' or #text>65536 or s==nil or s~=s or s==math.huge or s==-math.huge then return false end
  local latest=0
  for _,line in ipairs(lines_of(text)) do
    local key,epoch=string.match(string.gsub(line,'\r$',''),'^([^%s]+)\t([0-9]+)$')
    if key and #key<=64 and #epoch<=12 then local v=tonumber(epoch);if v>latest then latest=v end end
  end
  return latest>0 and latest>=math.floor(s)
end
function M.handshake_since(io_,interface,since)
  if not iface_ok('wireguard',interface) then return false end
  local ok,rc,text=pcall(io_.exec,{'wg','show',interface,'latest-handshakes'},M.HANDSHAKE_SECONDS)
  return ok and rc==0 and M.handshake_after(text,since)
end

-- a12-62: true when the OpenVPN interface is up (netifd `ubus call network.interface.<iface> status` says "up": true); false on any doubt
function M.interface_up(io_,interface)
  if not iface_ok('openvpn',interface) then return false end
  local ok,rc,text=pcall(io_.exec,{'ubus','-t','3','call','network.interface.'..interface,'status'},M.HANDSHAKE_SECONDS)
  return ok and rc==0 and type(text)=='string' and #text<=65536 and string.find(text,'"up"%s*:%s*true')~=nil
end

function M.ping_argv(host,device)
  local argv={};for i,v in ipairs(M.PING) do argv[i]=v end
  if device then argv[#argv+1]='-I';argv[#argv+1]=device end
  argv[#argv+1]=host
  return argv
end

-- -> {alive, latency_ms, address}; OpenVPN the fastest of TCP_SAMPLES connects (at most TCP_ATTEMPTS tries), WireGuard one
-- ping run. One connect varied 59-191 ms on the MT3000 (02.11.2026), too noisy for a 20 % margin. CR-10: the CURRENT
-- WireGuard server whose ping fails is alive (latency unknown, no samples) while its `interface` has a fresh handshake.
local function measure_raw(protocol,eps,io,device)
  if protocol=='openvpn' then
    local best,host,samples=nil,nil,{}
    for attempt=0,M.TCP_ATTEMPTS-1 do
      local ep=eps[attempt%#eps+1]
      local ok,ms=pcall(io.tcp,ep.host,ep.port,M.TCP_TIMEOUT,device)
      ms=ok and M.whole_ms(ms) or nil
      if ms then
        samples[#samples+1]=ms
        if best==nil or ms<best then best,host=ms,ep.host end
        if #samples>=M.TCP_SAMPLES then break end
      end
    end
    if best then return {alive=true,latency_ms=best,address=host,samples=samples} end
    return {alive=false,samples={}}
  end
  local ok,_,text=pcall(io.exec,M.ping_argv(eps[1].host,device),M.PING_SECONDS)
  local parsed=M.parse_ping(ok and text or nil)
  return {alive=parsed.avg_ms~=nil,latency_ms=parsed.avg_ms,address=parsed.address,samples={parsed.avg_ms}}
end

-- a12-62: the raw reading (ping / TCP) is cached by server in `cache` (one measurement per server per round, whatever the tunnels);
-- the verdict on the CURRENT server of a tunnel is applied AFTER the lookup, per interface: WireGuard alive only with a fresh
-- handshake (CR-10: ping fail + fresh handshake = alive, latency unknown), OpenVPN only while its interface is up
-- a12-65 (P6): `failed` - the check through this tunnel failed - no CR-10: a current WireGuard server whose ping fails is dead
function M.measure(protocol,row,io,device,interface,now,cache,failed)
  local eps=row.endpoints
  if #eps==0 then return {alive=false,samples={}} end
  local own=row.current==true and now~=nil
  if own and protocol=='openvpn' and not M.interface_up(io,interface) then return {alive=false,samples={}} end
  -- a12-70 (server_pick.measure: the meaning): an «up» OpenVPN tunnel whose check failed and that sends without receiving >= 15 s
  if own and protocol=='openvpn' and failed==true and M.txrx_state(io,interface,true)=='broken' then return {alive=false,samples={},data_silent=true} end
  local parts={protocol}  -- a13-137 C11: the FULL ordered endpoint list (see py measure)
  for _,ep in ipairs(eps) do parts[#parts+1]=tostring(ep.host)..':'..tostring(ep.port) end
  local key=table.concat(parts,'|')
  local raw=cache and cache[key] or nil
  if raw==nil then raw=measure_raw(protocol,eps,io,device);if cache then cache[key]=raw end end
  if own and protocol=='wireguard' then
    -- a12-70 (whitepaper §6.5; server_pick.measure): the tx/rx signal replaces «handshake younger than 180 s» by the wall clock
    local state=M.txrx_state(io,interface,failed==true)
    if state=='broken' then return {alive=false,latency_ms=nil,address=raw.address,samples={},data_silent=true} end
    if state~='alive' then
      local shook
      if M.clock_ok(io) then shook=M.handshake_alive(io,interface,now) else shook=M.handshake_ever(io,interface) end
      if not shook then return {alive=false,latency_ms=nil,address=raw.address,samples={}} end
    end
    if raw.latency_ms==nil then
      if failed==true then return {alive=false,latency_ms=nil,address=raw.address,samples={}} end
      return {alive=true,latency_ms=nil,address=raw.address,samples={}}
    end
  end
  return raw
end

-- a12-70 (server_pick.handshake_ever / txrx_verdict / txrx_read / txrx_state: the meaning; shared cases 'txrx')
function M.handshake_ever(io_,interface)
  if not iface_ok('wireguard',interface) then return false end
  local ok,rc,text=pcall(io_.exec,{'wg','show',interface,'latest-handshakes'},M.HANDSHAKE_SECONDS)
  return ok and rc==0 and M.handshake_after(text,1)
end
local function sample_ok(s)
  if type(s)~='table' or s==NULL then return false end
  for _,k in ipairs({'rx','tx','t'}) do local v=s[k];if type(v)~='number' or v~=v or v<0 or v==math.huge then return false end end
  return true
end
function M.txrx_verdict(before,after)
  if not sample_ok(before) or not sample_ok(after) then return 'unknown' end
  local dt=after.t-before.t
  if dt<M.TXRX_WINDOW or after.rx<before.rx or after.tx<before.tx then return 'unknown' end
  if after.rx>before.rx then return 'alive' end
  if after.tx-before.tx>M.TXRX_IDLE*(math.floor(dt/10)+2) then return 'broken' end
  return 'unknown'
end
function M.txrx_read(io_,interface)
  if not (iface_ok('wireguard',interface) or iface_ok('openvpn',interface)) then return nil end
  local ok,out=pcall(function()
    local s={}
    for _,k in ipairs({'rx','tx'}) do
      local text=io_.read('/sys/class/net/'..interface..'/statistics/'..k..'_bytes')
      local d=type(text)=='string' and string.match(text,'^%s*([0-9]+)%s*$') or nil
      if d==nil or #d>18 then return nil end
      s[k]=tonumber(d)
    end
    local c=io_.clock()
    if type(c)~='number' then return nil end
    s.t=c
    return s
  end)
  if ok then return out end
  return nil
end
function M.txrx_state(io_,interface,wait)
  local now=M.txrx_read(io_,interface)
  if now==nil then return 'unknown' end
  local path=io_.runtime..'/'..M.TXRX_FILE
  local okm,memory=pcall(function() return canon.decode(io_.read(path) or '{}') end)
  if not okm or not is_dict(memory) then memory=canon.object() end
  local before=memory[interface]
  local verdict='unknown'
  if is_dict(before) and type(before.t)=='number' and now.t-before.t>=M.TXRX_WINDOW and now.t-before.t<=M.TXRX_STALE then
    verdict=M.txrx_verdict(before,now)
  elseif wait and type(io_.sleep)=='function' then
    pcall(io_.sleep,M.TXRX_WINDOW)
    local later=M.txrx_read(io_,interface)
    if later~=nil then verdict=M.txrx_verdict(now,later);now=later end
  end
  local keep=canon.object()
  for k,v in pairs(memory) do
    if type(k)=='string' and is_dict(v) and type(v.t)=='number' and now.t-v.t>=0 and now.t-v.t<=M.TXRX_STALE then keep[k]=v end
  end
  keep[interface]=canon.object({rx=now.rx,tx=now.tx,t=now.t})
  pcall(io_.write,path,canon.encode(keep))
  return verdict
end

-- live first, then by latency, then the file order (stable); not measured rows (alive nil) after dead ones
function M.rank(rows)
  local keyed={}
  for i,row in ipairs(rows) do keyed[i]={row=row,a=row.alive==true and 0 or (row.alive==false and 1 or 2),l=row.latency_ms or 60001,i=i} end
  table.sort(keyed,function(x,y) if x.a~=y.a then return x.a<y.a end;if x.l~=y.l then return x.l<y.l end;return x.i<y.i end)
  local out={};for i,k in ipairs(keyed) do out[i]=k.row end
  return out
end

-- the candidate to change to, or nil: the best live one when the current one is dead or unknown, otherwise only
-- when it is >= 20 % faster (best*5 <= current*4: whole numbers, the same in Python)
-- a12-65 (P5; server_pick.host_of): the host a server answers on - endpoint_ip, else the measured address, else its first
-- endpoint host (job rows) or the published endpoint; nil unknown
function M.host_of(row)
  if type(row)~='table' or row==NULL then return nil end
  for _,key in ipairs({'endpoint_ip','address'}) do if type(row[key])=='string' and row[key]~='' then return row[key] end end
  local eps=row.endpoints
  if type(eps)=='table' and type(eps[1])=='table' and type(eps[1].host)=='string' and eps[1].host~='' then return eps[1].host end
  if type(row.endpoint)=='string' and row.endpoint~='' then return row.endpoint end
  return nil
end

-- a12-68 (OVPN-FAST-FIX F3; server_pick.hosts_of): every host a row may answer on - endpoint_ip, the measured address, the published
-- endpoint and every endpoint host of its profile (an OpenVPN profile may list several remotes) - as a set
function M.hosts_of(row)
  local out={}
  if type(row)~='table' or row==NULL then return out end
  local function add(h) if type(h)=='string' and h~='' then out[h]=true end end
  add(row.endpoint_ip);add(row.address);add(row.endpoint)
  if type(row.endpoints)=='table' then for _,e in ipairs(row.endpoints) do if type(e)=='table' then add(e.host) end end end
  return out
end
-- a12-69 (server_pick.reject_hosts: the meaning): a non-current row sharing a host with a rejected non-current row is rejected too
function M.reject_hosts(rows)
  local bad={}
  for _,row in ipairs(rows) do if row.rejected==true and not row.current then for h in pairs(M.hosts_of(row)) do bad[h]=true end end end
  local n=0
  for _,row in ipairs(rows) do
    if row.rejected~=true and not row.current then
      for h in pairs(M.hosts_of(row)) do if bad[h] then row.rejected=true;n=n+1;break end end
    end
  end
  return n
end
-- a12-68 (F3; server_pick.pair_hosts): {interface = hosts_of(current server)} of the pair's tunnels (pair: a set of interfaces),
-- from the configuration (the profile and the last round's place), whether the tunnel is up or not
function M.pair_hosts(io,uci,pair,old_rows)
  local out={}
  for _,tunnel in ipairs(M.tunnels(uci)) do
    if tunnel.interface~=nil and pair[tunnel.interface] then
      local okp,profiles=pcall(io.read,tunnel.profiles)
      local rows=M.candidates(tunnel,okp and profiles or nil,uci)
      require('server_place').carry(rows,(old_rows or {})[tunnel.tunnel_id])
      for _,row in ipairs(rows) do if row.current then out[tunnel.interface]=M.hosts_of(row);break end end
    end
  end
  return out
end
M.PAIR_SAME_HOST='PAIR-SAME-HOST'

-- a12-65 (P3/P5): a rejected row is never chosen; with a dead or unknown current server a live server on ANOTHER host first
-- a12-68 (F3): a row on the host of the other pair tunnel's current server (same_host, any protocol) is never chosen either
function M.decide(ranked,avoid)
  local best,current
  local live={};local usable={}
  for _,row in ipairs(ranked) do
    if row.alive==true and row.switchable~=false and row.rejected~=true then
      usable[#usable+1]=row
      if row.same_host~=true then live[#live+1]=row;if best==nil then best=row end end
    end
    if current==nil and row.current then current=row end
  end
  -- a12-71 (Nano core-pick X1; server_pick.decide): same_host is the last reserve while the current server is dead or unknown
  if best==nil and (current==nil or current.alive~=true) then
    local home=M.host_of(current)
    for _,row in ipairs(usable) do
      if row~=current and (home==nil or M.host_of(row)~=home) then return row end
    end
    return nil
  end
  if best==nil or best==current then return nil end
  if current==nil or current.alive~=true then
    local home=M.host_of(current)
    local skip={};local any_avoid=false
    for _,h in ipairs(type(avoid)=='table' and avoid or {}) do skip[h]=true;any_avoid=true end
    if home~=nil or any_avoid then
      for _,row in ipairs(live) do
        local h=M.host_of(row)
        if row~=current and h~=home and not (h~=nil and skip[h]) and (h~=nil or home==nil) then return row end
      end
      if home~=nil then
        for _,row in ipairs(live) do
          local h=M.host_of(row)
          if row~=current and h~=nil and h~=home then return row end
        end
      end
    end
    return best
  end
  if current.latency_ms==nil or current.latency_ms==NULL then return nil end  -- CR-10: alive by its handshake only
  if best.latency_ms*5<=current.latency_ms*4 then return best end
  return nil
end

-- the profiles file text with the best live non-current candidate right after the current line (the firmware's
-- round robin then takes it next); the other lines keep their order. Unchanged text when nothing is to move.
function M.plan_profiles_order(text,current,ranked)
  if type(text)~='string' then return text end
  local target
  for _,row in ipairs(ranked) do if row.alive==true and row.profile~=current then target=row.profile;break end end
  if target==nil or current==nil then return text end
  local lines=lines_of(text)
  local order,at,to,nat,nto={},nil,nil,0,0
  for i,line in ipairs(lines) do
    local s=strip(line)
    if line_parts(s) then
      order[#order+1]=i
      if s==current then at=i;nat=nat+1 end
      if s==target then to=i;nto=nto+1 end
    end
  end
  if nat~=1 or nto~=1 then return text end
  for k,i in ipairs(order) do if i==at and order[k%#order+1]==to then return text end end
  local moved=lines[to]
  local rest={};for i,line in ipairs(lines) do if i~=to then rest[#rest+1]=line end end
  local place=to<at and at or at+1  -- 1-based: insert at this index of rest
  table.insert(rest,place,moved)
  return table.concat(rest,'\n')
end

function M.changes_left(history,tunnel_id,now)
  local list=is_dict(history) and history[tostring(tunnel_id)] or nil
  local times=canon.array({})
  if is_list(list) then
    for _,t in ipairs(list) do
      local x=type(t)~='boolean' and canon.number(t) or nil
      if x and x>now-M.WINDOW and x<=now+5 then times[#times+1]=t end
    end
  end
  return M.CHANGES-#times,times
end

-- the firmware's own tunnel-switch.sh holds its lock (a live pid inside one of its lock files)
function M.vendor_busy(tunnel_id,io)
  for _,pattern in ipairs(M.LOCKS) do
    local path=string.find(pattern,'%d',1,true) and string.format(pattern,tunnel_id) or pattern
    local ok,text=pcall(io.read,path)
    local pid=ok and type(text)=='string' and digits(string.match(text,'^%s*(.-)%s*$')) or nil
    if pid and tonumber(pid)>1 then
      local aok,alive=pcall(io.alive,tonumber(pid))
      if not aok or alive then return true end
    end
  end
  return false
end

-- Stage 3 (WireGuard): tunnel-switch.sh switch_tunnel() calls update_provider_config <group> <peer> <iface> after
-- `uci commit network` and before ifdown/ifup; mirrored exactly, its result ignored like the script ignores it
-- (server_pick.PROVIDER_SCRIPT: the reasons and what is not mirrored). The same bytes as the Python constant. No
-- single quote in it: sys.exec refuses an argument with one (MT3000 02.11.2026 23:36: the step raised, see Python).
-- a12-59 (W5): the no-instance providers are called only when ONE WireGuard rule holds the group (see server_pick.py PROVIDER_SCRIPT)
M.PROVIDER_SCRIPT=[[n=$(uci -q get wireguard.group_$1.group_name);case "$n" in Hideme|ExpressVPN) [ -n "$3" ] && ubus call gl-session call "{\"module\":\"wg_client\",\"func\":\"update_provider_config\",\"params\":{\"group_id\":$1,\"peer_id\":$2,\"instance\":\"$3\",\"update_all\":false}}";; PIA|IPVanish|NordVPN|PureVPN|XVPN) k=0;for s in $(uci -q show route_policy|sed -n "s/^route_policy\.\([^.=]*\)\.group_id=.$1.$/\1/p");do [ "$(uci -q get route_policy.$s.via_type)" = wireguard ] && k=$((k+1));done;[ "$k" -gt 1 ] || ubus call gl-session call "{\"module\":\"wg_client\",\"func\":\"update_provider_config\",\"params\":{\"group_id\":$1,\"peer_id\":$2,\"update_all\":false}}";; esac;exit 0]]

-- a12-66 (SRV-NOHS, server_pick.py PROBE_SCRIPT: the reasons): a probe handshake to the candidate's peer from a temporary
-- WireGuard interface hvp<N>, built from the same uci data GL's wgclient.sh uses; exit 0 answered, 1 no handshake in 5 s,
-- 6 the host is the current server of another WireGuard tunnel, 7 killed (the interface removed by its trap), other: could not probe. The same bytes as the Python constant.
-- Codex 22.11 (server_pick.py PROBE_SCRIPT: the reasons): one flock per hvp<N> before the first `ip link del`; $4 the wait (s); busy -> 15 'wait'
M.PROBE_SCRIPT=[[p=$1;i=$2;w=$3;case "$w" in [1-9]|[1-5][0-9]|60);;*) w=12;;esac;d=hvp${i#wgclient};g=$(uci -q get wireguard.$p.group_id);k=$(uci -q get wireguard.$p.private_key);[ -n "$k" ] || k=$(uci -q get wireguard.group_$g.private_key);u=$(uci -q get wireguard.$p.public_key);e=$(uci -q get wireguard.$p.end_point_ip);[ -n "$e" ] || e=$(uci -q get wireguard.$p.end_point);[ -n "$k" ] && [ -n "$u" ] && [ -n "$e" ] || exit 3;h=${e%:*};o=${e##*:};echo "$h" | grep -qE "^(25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])(\.(25[0-5]|2[0-4][0-9]|1?[0-9]?[0-9])){3}$" || exit 14;case "$o" in ""|*[!0-9]*) exit 14;;esac;wg show all endpoints 2>/dev/null | while read -r n x y;do if [ "$n" != "$i" ] && [ "$n" != "$d" ] && [ "${y%:*}" = "$h" ];then exit 6;fi;done || exit 6;for f in /tmp/run/ovpn_resolved_ip/*;do [ -f "$f" ] && [ "$(cat $f 2>/dev/null)" = "$h" ] && exit 6;done;case "$4" in [0-9]|1[0-9]) l=$4;;*) l=0;;esac;if command -v flock >/dev/null 2>&1;then exec 9>>/tmp/.$d.lock || exit 15;j=0;while ! flock -xn 9;do [ $j -ge $l ] && exit 15;j=$((j+1));sleep 1;done;fi;t=hvp$$;trap "ip link del $d 2>/dev/null;nft delete table inet $t 2>/dev/null" EXIT;trap "exit 7" TERM INT;ip link del $d 2>/dev/null;ip link add $d type wireguard || exit 4;f=/tmp/.hvp$$;(umask 077;echo "$k" >$f);wg set $d fwmark 0x8000 private-key $f peer "$u" endpoint "$h:$o" persistent-keepalive 1;r=$?;rm -f $f;[ $r = 0 ] || exit 5;m=0;nft add table inet $t 2>/dev/null && nft add chain inet $t c "{ type filter hook input priority -150; }" && nft add rule inet $t c ip saddr $h udp sport $o udp length 72 counter && nft add rule inet $t c ip saddr $h udp sport $o udp length 100 counter && nft add rule inet $t c ip saddr $h udp sport $o counter && m=1;ip link set $d up || exit 4;s=$(cut -d. -f1 /proc/uptime);v=1;y=0;while :;do wg show $d latest-handshakes | while read -r x z;do [ "${z:-0}" != 0 ] && exit 9;done;[ $? = 9 ] && { v=0;break;};e=$(($(cut -d. -f1 /proc/uptime)-s));[ $e -ge $w ] && break;if [ $m = 1 ] && [ $y = 0 ] && [ $e -ge 6 ];then y=1;[ "$(nft list table inet $t 2>/dev/null | sed -n "/length/!s/.*counter packets \([0-9]*\).*/\1/p")" = 0 ] && break;fi;sleep 0.2 2>/dev/null || sleep 1;done;c=-;a=-;b=-;if [ $m = 1 ];then q=$(nft list table inet $t 2>/dev/null);c=$(echo "$q" | sed -n "s/.*udp length 72 counter packets \([0-9]*\).*/\1/p");b=$(echo "$q" | sed -n "s/.*udp length 100 counter packets \([0-9]*\).*/\1/p");a=$(echo "$q" | sed -n "/length/!s/.*counter packets \([0-9]*\).*/\1/p");fi;echo "hvp w=$w cookie=${c:--} reply=${b:--} all=${a:--} s=$(($(cut -d. -f1 /proc/uptime)-s))";[ $v = 0 ] && exit 0;[ "$a" = 0 ] && exit 12;[ -n "$c" ] && [ "$c" != - ] && [ "$c" -gt 0 ] && [ "${b:-0}" = 0 ] && exit 13;exit 1]]

-- a12-67 -> a12-69 (server_pick.py OVPN_PROBE_SCRIPT: the reasons): the OpenVPN pre-switch check WITHOUT a session (the a12-67
-- connect test opened one to the candidate host 1-3 s before the real tunnel did: MT3000 22.11, -68). The same bytes as the
-- Python constant (level-1 long brackets kept).
M.OVPN_PROBE_SCRIPT=[=[umask 077;c=$1;i=$2;p=$(uci -q get ovpnclient.$c.path);[ -f "$p" ] || exit 3;h=$(sed -n -E "s/^[[:space:]]*remote[[:space:]]+([^[:space:]]+).*/\1/p" "$p" | head -n 1);[ -n "$h" ] || exit 3;for f in /tmp/run/ovpn_resolved_ip/* /tmp/run/wg_resolved_ip/*;do [ -f "$f" ] || continue;[ "${f##*/}" = "$i" ] && continue;[ "$(cat $f 2>/dev/null)" = "$h" ] && exit 6;done;g=${c%_*};t=$(date +%s);for f in /tmp/ovpnclient/*_state;do [ -f "$f" ] || continue;n=${f##*/};n=${n%_state};[ "$n" = "$i" ] && continue;case "$(uci -q get network.$n.config)" in ${g}_*);;*) continue;;esac;[ "$(cat $f 2>/dev/null)" = connecting ] && [ $((t-$(date -r $f +%s 2>/dev/null || echo 0))) -lt 30 ] && exit 8;done;wg show all endpoints 2>/dev/null | while read -r n x y;do if [ "${y%:*}" = "$h" ];then exit 6;fi;done || exit 6;r=/tmp/homensai-vpn-probe;mkdir -p $r;n=$(date +%s);l=$(cat $r/$h 2>/dev/null);[ -n "$l" ] && [ $((n-l)) -ge 0 ] && [ $((n-l)) -lt 60 ] && exit 8;echo $n > $r/$h;exit 0]=]

-- -> argv of the probe of a target (WireGuard: handshake; OpenVPN: connect test), or nil (names that fail the checks)
-- Codex 22.11 (server_pick.lock_wait_of): the seconds a WireGuard probe waits for hvp<N> (nil -> PROBE_LOCK_WAIT, Auto; 0 the check)
function M.lock_wait_of(opts)
  local w=type(opts)=='table' and tonumber(opts.lock_wait) or nil
  if w==nil then return M.PROBE_LOCK_WAIT end
  return math.max(0,math.min(19,math.floor(w)))
end
function M.probe_step(tunnel,target,opts)
  if type(tunnel)~='table' then return nil end
  local iface,group,profile=tunnel.interface,target and target.group_id,target and target.profile_id
  if tunnel.protocol=='wireguard' then
    if not (iface_ok('wireguard',iface) and digits(profile)) then return nil end
    return {'sh','-c',M.PROBE_SCRIPT,'wg_probe','peer_'..profile,iface,string.format('%d',M.PROBE_WAIT),string.format('%d',M.lock_wait_of(opts))}
  elseif tunnel.protocol=='openvpn' then
    if not (iface_ok('openvpn',iface) and digits(group) and digits(profile)) then return nil end
    return {'sh','-c',M.OVPN_PROBE_SCRIPT,'ovpn_probe',group..'_'..profile,iface}
  end
  return nil
end

-- -> 'ok' | 'no-answer' | 'neighbour' | 'auth-failed' | 'tls-error' | 'wait' (this host was tested < OVPN_PROBE_EVERY s ago)
-- | nil (the probe could not run: the change goes on as before, with its check after it)
-- a12-70 (server_pick.py _PROBE_RC / probe_detail / probe_full): 1 and 12 'silent', 13 'loaded' (cookie only), 14 a host name: no verdict
local PROBE_RC={[0]='ok',[1]='silent',[12]='silent',[13]='loaded',[6]='neighbour',[8]='wait',[10]='auth-failed',[11]='tls-error',[15]='wait'}  -- 15: hvp<N> busy (Codex 22.11)
function M.probe_detail(text)
  if type(text)~='string' or #text>4096 then return '' end
  local w,c,r,a,s=string.match(text,'hvp w=([0-9]+) cookie=([0-9-]+) reply=([0-9-]+) all=([0-9-]+) s=([0-9]+)')
  if w==nil or #w>2 or #s>3 then return '' end
  local function cnt(x) return x=='-' or (string.find(x,'^[0-9]+$')~=nil and #x<=6) end
  if not (cnt(c) and cnt(r) and cnt(a)) then return '' end
  if c=='-' or r=='-' or a=='-' then return 'no counter in '..s..' s' end
  return 'cookie '..c..', reply '..r..', all '..a..' in '..s..' s'
end
function M.probe_full(io,tunnel,target,opts)
  local step=M.probe_step(tunnel,target,opts)
  if step==nil then return nil,'' end
  local ok,rc,out=pcall(io.exec,step,tunnel.protocol=='openvpn' and M.OVPN_PROBE_SECONDS or M.PROBE_SECONDS+M.lock_wait_of(opts))
  if not ok or type(rc)~='number' then return nil,'' end
  return PROBE_RC[rc],(tunnel.protocol=='wireguard' and M.probe_detail(out) or '')
end
function M.probe(io,tunnel,target,opts) return (M.probe_full(io,tunnel,target,opts)) end
function M.probe_code(verdict,protocol)
  if verdict=='neighbour' then return protocol=='openvpn' and M.OVPN_HOST_SHARED or M.WG_HOST_SHARED end
  if verdict=='auth-failed' then return M.OVPN_AUTH_FAILED end
  if verdict=='tls-error' then return M.OVPN_TLS_FAILED end
  if verdict=='loaded' then return M.LOADED end
  return protocol=='openvpn' and M.OVPN_NO_CONNECT or M.SILENT
end
function M.probe_note(verdict,protocol,detail)
  if verdict=='neighbour' then return M.NOT_CHANGED..'; the server is the current server of another channel (one key, one server)' end
  if verdict=='auth-failed' then return M.NOT_CHANGED..'; AUTH_FAILED in a test connection' end
  if verdict=='tls-error' then return M.NOT_CHANGED..'; TLS error in a test connection' end
  if protocol=='openvpn' then return M.NOT_CHANGED..'; no completed test connection in '..M.OVPN_PROBE_WAIT..' s' end
  local tail=(type(detail)=='string' and detail~='') and ('; '..detail) or ''
  if verdict=='loaded' then return M.NOT_CHANGED..'; cookie replies only, no handshake in '..M.PROBE_WAIT..' s from a test interface (server under load)'..tail end
  return M.NOT_CHANGED..'; no handshake in '..M.PROBE_WAIT..' s from a test interface'..tail
end
-- a12-70 (server_pick.clock_trusted / clock_ok: the meaning)
function M.clock_trusted(synced,uptime)
  if synced==true then return true end
  if type(uptime)~='number' or uptime~=uptime then return true end
  return uptime>=M.CLOCK_GRACE
end
-- a12-70 (Nano ac50b097 X1; server_pick.wan_ok: the meaning)
function M.wan_ok(io_)
  if type(io_)~='table' or type(io_.wan)~='function' then return true end
  local ok,dev=pcall(io_.wan)
  if not ok then return true end
  return dev~=nil and dev~=NULL
end
function M.clock_ok(io_)
  local oks,synced=pcall(function() return io_.read(io_.runtime..'/'..M.CLOCK_FILE)~=nil end)
  local oku,uptime=pcall(function() if type(io_.clock)=='function' then return io_.clock() end;return nil end)
  return M.clock_trusted(oks and synced==true,oku and uptime or nil)
end

-- -> {code=nil | refusal, steps={argv...}}: tunnel-switch.sh's own writes for one idle interface
-- a12-71 (owner 23.11.2026; Python twin: switch_plan): fail=true - the change answers a FAILED server: the hourly limit does not apply to it
function M.switch_plan(tunnel,target,enabled,auto_on,carrying,busy,left,fail)
  if left==nil then left=M.CHANGES end
  local function refuse(code) return {code=code,steps={}} end
  if enabled~=true or auto_on~=true then return refuse(M.OFF) end
  if carrying~=false then return refuse(M.CARRYING) end
  if busy then return refuse(M.WAITING) end
  if left<=0 and fail~=true then return refuse(M.LIMIT) end
  local section,iface=tunnel.section,tunnel.interface
  local group,profile=target and target.group_id,target and target.profile_id
  if not (sized(section,1,32) and string.find(section,'^[%w_]+$') and iface_ok(tunnel.protocol,iface) and digits(group) and digits(profile)) then
    return refuse(M.FAILED)
  end
  local rule='route_policy.'..section
  local own,other,config
  if tunnel.protocol=='openvpn' then own,other,config='client_id','peer_id',group..'_'..profile
  else own,other,config='peer_id','client_id','peer_'..profile end
  local steps={{'uci','set',rule..'.'..own..'='..profile},{'uci','-q','delete',rule..'.'..other},
    {'uci','set',rule..'.group_id='..group},{'uci','set','network.'..iface..'.config='..config},
    {'uci','set','network.'..iface..'.disabled=0'},{'uci','commit','route_policy'},{'uci','commit','network'}}
  if tunnel.protocol=='wireguard' then steps[#steps+1]={'sh','-c',M.PROVIDER_SCRIPT,'update_provider_config',group,profile,iface} end
  steps[#steps+1]={'ifdown',iface};steps[#steps+1]={'ifup',iface}
  return {code=nil,steps=steps}
end

-- runs the steps of a switch_plan -> {code, changed, committed, touched} (server_pick.run_plan: the meaning); only
-- behind the owner switch: refuses (OFF) unless enabled is exactly true
function M.run_plan(plan,io,enabled)
  local out={code=nil,changed=false,committed=false,touched=false}
  if enabled~=true then out.code=M.OFF;return out end
  if plan.code~=nil or #plan.steps==0 then out.code=plan.code or M.FAILED;return out end
  for _,argv in ipairs(plan.steps) do
    if argv[1]=='ifdown' or argv[1]=='ifup' then out.touched=true end
    local ok,rc=pcall(io.exec,argv,M.EXEC_SECONDS)
    if not ok then rc=nil end
    local quiet=false;for _,a in ipairs(argv) do if a=='-q' then quiet=true end end
    if rc==nil or (rc~=0 and not quiet) then  -- `uci -q delete` of an absent option is not a failure
      if argv[1]~='uci' then out.changed=true end
      out.code=M.FAILED;return out
    end
    out.changed=true
    if #argv==3 and argv[1]=='uci' and argv[2]=='commit' and argv[3]=='network' then out.committed=true end
  end
  out.code=M.PICKED
  return out
end

function M.execute(plan,io,enabled) return M.run_plan(plan,io,enabled).code end

M.NOT_CHANGED='not changed'

-- the log note of a failed change that wrote something and was rolled back (server_pick.rollback_note)
function M.rollback_note(undone,first,back)
  if undone==true then return 'rolled back' end
  if type(first)=='table' and first.touched==false and type(back)=='table' and back.committed==true and back.rebound==true then
    return 'rolled back (the tunnel was not restarted)'
  end
  return 'rollback failed'
end
-- a12-69 (server_pick.ovpn_change_note: the meaning): whether the tunnel of a timed out OpenVPN change came up
M.FIRST_EXTEND=25  -- a12-71 pairret (Python: server_pick.FIRST_EXTEND): s a connected in-channel OpenVPN attempt may go on once past its window
function M.ovpn_change_note(up,window)
  -- a12-71 pairret: the window really given (an in-channel attempt has server_first_wait, not CONNECT_WAIT)
  local w=(type(window)=='number' and window==window and window>0 and window<=3600) and math.floor(window+0.5) or M.CONNECT_WAIT
  if up==true then return '; the tunnel connected, but DNS/HTTPS did not pass through it within '..w..' s' end
  if up==false then return '; the tunnel did not connect within '..w..' s' end
  return ''
end
-- a12-69 (server_pick.health_note: the meaning): the last answer of the pair's check of the new server as a log note tail
function M.health_note(last)
  if type(last)~='table' or last==NULL then return '' end
  local code,https=last.code,last.https
  if not (type(code)=='string' and #code>0 and #code<=40 and not string.find(code,'[%c\128-\255]')) then code='no code' end
  if not (type(https)=='number' and https%1==0 and https>=0 and https<=9) then https=0 end
  return string.format('; last check %s, DNS %s, HTTPS %d',code,last.dns_ok==true and 'ok' or 'failed',https)
end

------------------------------------------------------------------------------------------------------
-- stage 2: the Auto supervisor's side (lua/pair.lua / pair_auto.py)
------------------------------------------------------------------------------------------------------
-- the pair profile id of a server line (inventory.lua): openvpn:<group>_<id>, wireguard:peer_<id>
function M.profile_id(protocol,group,profile)
  if not digits(group) or not digits(profile) or IFACE[protocol]==nil then return nil end
  if protocol=='openvpn' then return 'openvpn:'..group..'_'..profile end
  return 'wireguard:peer_'..profile
end

local function finite(v) local x=type(v)~='boolean' and canon.number(v) or nil;return x~=nil and x==x and x~=math.huge and x~=-math.huge,x end

-- a hand-off of the monitor job that the supervisor may act on: complete, consistent and at most REQUEST_AGE old
function M.request_valid(row,now)
  if not is_dict(row) then return false end
  local ok,t=finite(row.time);local okn,n=finite(now)
  if not ok or not okn or n-t<0 or n-t>M.REQUEST_AGE then return false end
  local protocol,iface,section,tunnel=row.protocol,row.interface,row.section,row.tunnel_id
  if not iface_ok(protocol,iface) then return false end
  if not (sized(section,1,32) and string.find(section,'^[%w_]+$')) or type(tunnel)~='number' or tunnel%1~=0 then return false end
  if not digits(row.group_id) or not digits(row.profile_id) then return false end
  if not line_parts(row.from) or not line_parts(row.to) then return false end
  local g,i=line_parts(row.to)
  return g==row.group_id and i==row.profile_id and row.from~=row.to
end

-- the live tunnel of a valid hand-off: {tunnel, target, previous} or nil (stale: its server or rule moved).
-- Read again from uci here: the supervisor never trusts the RAM file for what it writes.
function M.claim(io,row,now)
  if not M.request_valid(row,now) then return nil end
  local ok,rc,out=pcall(io.exec,{'uci','-q','-X','show','route_policy'},M.EXEC_SECONDS)
  if not ok or rc~=0 or type(out)~='string' then return nil end
  return M.claim_text(out,row)
end

-- a12-72d (A3; Python: server_pick.stale_row): true only when the live route_policy IS read and the row can no longer be claimed (its `from` is not
-- the server the tunnel has now, the tunnel/rule moved, the row is invalid or too old). Such a row is no hand-off: the walk builds its own from the
-- last round (first_next) and replaces it. An unreadable uci is not known: false (the row counts as before).
function M.stale_row(io,row,now)
  local ok,rc,out=pcall(io.exec,{'uci','-q','-X','show','route_policy'},M.EXEC_SECONDS)
  if not ok or rc~=0 or type(out)~='string' then return false end
  local okt,t=finite(is_dict(row) and row.time or nil);local okn,n=finite(now)
  if okt and okn then now=math.max(n,t) end  -- a row the monitor wrote after the pass took `now` is no future row
  return not M.request_valid(row,now) or M.claim_text(out,row)==nil
end

-- claim() on the text of `uci show route_policy` (the row is valid)
function M.claim_text(out,row)
  for _,tunnel in ipairs(M.tunnels(M.parse_uci(out))) do
    if tunnel.tunnel_id==row.tunnel_id and tunnel.section==row.section and tunnel.protocol==row.protocol and tunnel.interface==row.interface then
      local group,current=tunnel.group_id,tunnel.current_id
      local g,i=line_parts(row.from)
      if group==nil or current==nil or g~=group or i~=current then return nil end
      return {tunnel=tunnel,target={group_id=row.group_id,profile_id=row.profile_id},previous={group_id=group,profile_id=current}}
    end
  end
  return nil
end

-- network.<iface>.config of a server (tunnel-switch.sh build_config_name): <group>_<id> for OpenVPN, peer_<id>
function M.network_config(protocol,group,profile)
  if not digits(group) or not digits(profile) or IFACE[protocol]==nil then return nil end
  if protocol=='openvpn' then return group..'_'..profile end
  return 'peer_'..profile
end

-- group_id, profile_id the route_policy rule of this tunnel names now, or nil (server_pick.live_server)
function M.live_server(io,tunnel)
  local ok,rc,out=pcall(io.exec,{'uci','-q','-X','show','route_policy'},M.EXEC_SECONDS)
  if not ok or rc~=0 or type(out)~='string' or type(tunnel)~='table' then return nil end
  for _,row in ipairs(M.tunnels(M.parse_uci(out))) do
    if row.tunnel_id==tunnel.tunnel_id and row.section==tunnel.section and row.protocol==tunnel.protocol and row.interface==tunnel.interface then
      if row.group_id~=nil and row.current_id~=nil then return row.group_id,row.current_id end
      return nil
    end
  end
  return nil
end

-- the supervisor's refusal of one hand-off, or nil (server_pick.gate): never the carrying tunnel; stage 2 the idle
-- reserve while the kernel proves the traffic on the primary and the pair rests, stage 3 the failed primary while the
-- kernel proves the traffic on the reserve after a COMMITTED automatic switch; never during a transition, a manual hold
-- or another pending change, and only a tunnel bound by its tunnel id. The role it changes: role_of(c).
function M.gate(c)
  if c.enabled~=true then return M.OFF end
  local role=nil
  if c.kernel_verified==true and (c.kernel_role=='source' or c.kernel_role=='target') then role=c.kernel_role end
  -- a12-71 (server_pick.gate): c.first arms the change of the CARRYING tunnel itself (the supervisor's own failed-server decision)
  local first=c.first==true
  if role==nil or (c.interface==c[role..'_interface'] and not first) then return M.CARRYING end  -- an unknown route is carrying (stage 1)
  if c.phase~='RUNNING' or M.role_of(c)==nil or (not none(c.manual_hold) and not first) or c.pending==true or c.anchored~=true then return M.DEFERRED end
  if c.busy==true then return M.WAITING end
  local left=c.left
  -- a12-71 (owner 23.11.2026): a change that answers a FAILED server (c.first: the pair's walk; c.fail: a hand-off of a failed server) has no hourly limit
  if c.first~=true and c.fail~=true and (type(left)~='number' or left%1~=0 or left<=0) then return M.LIMIT end
  return nil
end

-- the pair role of the requested idle tunnel the gate may change, or nil (server_pick.role_of)
function M.role_of(c)
  if c.kernel_verified~=true then return nil end
  -- a12-71 (server_pick.role_of): the CARRYING tunnel, armed (first): its own role; the traffic stays on it
  if c.first==true and (c.kernel_role=='source' or c.kernel_role=='target') and c.interface==c[c.kernel_role..'_interface'] then
    local carrier,phase=c.kernel_role,c.journal_phase
    if none(phase) or phase=='ROLLED-BACK' then return carrier end
    local cur=c.journal_current_role;if cur==NULL then cur=nil end
    -- F3: a manual journal too. a12-71 held-reserve (owner 23.11.2026, golden rule): the owner's hold (HELD-ON-RESERVE) keeps the channel,
    -- not the server: the failed server of the held channel is changed inside it; Python: role_of
    if carrier=='target' and (phase=='COMMITTED' or phase=='HELD-ON-RESERVE') and (cur==nil or cur=='target') then return 'target' end
    return nil
  end
  -- a12-65 (server_pick.role_of): the route evidence decides - the kernel's proof AND the journal's current role
  local current=c.journal_current_role;if current==NULL then current=nil end
  if c.kernel_role=='source' and c.interface==c.target_interface and (none(c.journal_phase) or c.journal_phase=='ROLLED-BACK'
     or (c.journal_phase=='COMMITTED' and current=='source' and c.journal_manual~=true)) then return 'target' end
  if c.kernel_role=='target' and c.interface==c.source_interface
     and ((c.journal_phase=='COMMITTED' and c.journal_manual~=true and (current==nil or current=='target')) or none(c.journal_phase) or c.journal_phase=='ROLLED-BACK') then return 'source' end
  -- a12-63 (F5): an IDLE source while the traffic is on the reserve without any switch journal (hold_reserve after a Stop/Start); Python: role_of
  -- a12-65 (P1): the same rest with the previous transaction's journal closed ROLLED-BACK
  return nil
end

-- a12-64 (F6a): which check of the gate made DEFERRED (the stand shows why); Python: defer_reason
function M.defer_reason(c)
  if c.phase~='RUNNING' then return 'session-not-running' end
  -- a12-65 (P2): the reserve after a return to the primary while the journal still says COMMITTED (B1 closes it)
  if M.role_of(c)==nil and c.kernel_verified==true and c.kernel_role=='source' and c.interface==c.target_interface
     and c.journal_phase=='COMMITTED' then
    if none(c.journal_current_role) then return 'journal-open-after-return' end
    return 'journal-role-differs (journal '..tostring(c.journal_current_role)..')'
  end
  if M.role_of(c)==nil then return 'role-not-allowed (journal '..(none(c.journal_phase) and 'none' or tostring(c.journal_phase))..')' end
  if not none(c.manual_hold) then return 'manual-hold' end
  if c.pending==true then return 'server-change-pending' end
  if c.anchored~=true then return 'tunnel-not-bound-by-id' end
  return 'gate'
end

local function copy(value) return canon.decode(canon.encode(value)) end
local function sorted(list) local out={};for i,x in ipairs(list) do out[i]=x end;table.sort(out);return canon.array(out) end
local function same_strings(a,b)
  if not is_list(a) or not is_list(b) or #a~=#b then return false end
  for i=1,#a do if a[i]~=b[i] then return false end end
  return true
end
local RENAMED={'before','after','restored_order','restore_target_order','restore_before_order','restore_order_origin'}
M.SERVER_FIELDS={client_id=true,peer_id=true,group_id=true}  -- the route_policy fields of one rule a switch_plan writes
-- F-27 (server_pick.policy_delta_only): the route_policy sections after this supervisor's own server change differ
-- from the ones before it only in the rule `section`, and there only in SERVER_FIELDS; every other section and option
-- is identical, in the same order. A foreign edit made meanwhile is never adopted as our own.
function M.policy_delta_only(before,after,section)
  if not is_list(before) or not is_list(after) or #before~=#after or type(section)~='string' then return false end
  local function without_server_fields(s)
    local out={}
    for k,v in pairs(s) do if not M.SERVER_FIELDS[k] then out[k]=v end end
    return canon.object(out)
  end
  for i=1,#before do
    local old,new=before[i],after[i]
    if not is_dict(old) or not is_dict(new) then return false end
    if old['.name']~=new['.name'] then return false end
    if canon.encode(old)~=canon.encode(new) then
      if old['.name']~=section then return false end
      if canon.encode(without_server_fields(old))~=canon.encode(without_server_fields(new)) then return false end
    end
  end
  return true
end
-- the session after its own server change of one idle tunnel: state, journal or nil (server_pick.rebind; see there).
-- role 'target' (stage 2) compares the live order with the session order and renames a finished ROLLED-BACK journal;
-- role 'source' (stage 3) compares it with the session order with the pair rules swapped (the COMMITTED journal's
-- after) and re-binds that open journal (orders, pair context, source id, vendor_profiles.source.id, hash) so that the
-- session check holds; a journal already re-bound is accepted. error(FAILED) for anything but that one rule moving.
function M.rebind(state,journal,order,hash,profile,role,carrying)
  role=role or 'target'
  local function fail() error(M.FAILED,0) end
  local old=is_dict(state) and state.order or nil
  local roles=is_dict(state) and state.policy_roles or nil
  if (role~='source' and role~='target') or not is_list(old) or not is_list(order) or #old~=#order or not is_dict(roles) or type(profile)~='string'
     or not (type(hash)=='string' and #hash==64 and string.find(hash,'^[a-f0-9]+$')) then fail() end
  local seen={}
  for i=1,#order do
    if type(old[i])~='string' or type(order[i])~='string' or seen[order[i]] then fail() end
    seen[order[i]]=true
  end
  local expected={};for i,x in ipairs(old) do expected[i]=x end
  -- a12-63 F5: idle source, no journal; a12-65 P1: or a closed ROLLED-BACK one (renamed below like stage 2's)
  local rest=role=='source' and (not is_dict(journal) or none(journal.phase) or journal.phase=='ROLLED-BACK')
  -- a12-65 (server_pick.rebind): the idle reserve while a COMMITTED journal puts the traffic on the primary (a return)
  -- a12-71: also the carrying reserve (server_first); held-reserve: the owner's hold (HELD-ON-RESERVE, destination target) the same way
  local back=role=='target' and is_dict(journal) and is_dict(journal.pair_transition)
    and ((journal.phase=='COMMITTED' and (journal.pair_transition.destination_role=='source' or (carrying==true and journal.pair_transition.destination_role=='target')))
      or (journal.phase=='HELD-ON-RESERVE' and carrying==true and journal.pair_transition.destination_role=='target'))
  if back then
    local after,context=journal.after,journal.pair_transition
    if not is_list(after) or #after~=#old or not is_dict(context) or (journal.target~=roles.target_id and journal.target~=profile)
       or (context.target_id~=roles.target_id and context.target_id~=profile) then fail() end
    local have={};for _,x in ipairs(old) do have[x]=true end
    for _,x in ipairs(after) do if not have[x] then fail() end end
    expected={};for i,x in ipairs(after) do expected[i]=x end
  end
  if rest then
    -- the live order may stand with the two pair rules swapped (the reserve rule first); the reserve rule's id does not change here
    local a,b,live
    for i,x in ipairs(old) do if x==roles.source_rule then a=i end;if x==roles.target_rule then b=i end end
    for i,x in ipairs(order) do if x==roles.target_rule then live=i end end
    if roles.source_rule~=roles.target_rule and a~=nil and b~=nil and live~=nil and old[live]~=roles.target_rule then expected[a],expected[b]=expected[b],expected[a] end
  end
  -- a12-68 (OVPN-FAST-FIX F1; server_pick.rebind): the idle reserve at rest may stand with the two pair rules swapped (the gate
  -- accepts it by rest_order_matches); the source rule's id does not change here, the session order keeps its layout
  if role=='target' and not back and (not is_dict(journal) or none(journal.phase) or journal.phase=='ROLLED-BACK') then
    local a,b,live
    for i,x in ipairs(old) do if x==roles.source_rule then a=i end;if x==roles.target_rule then b=i end end
    for i,x in ipairs(order) do if x==roles.source_rule then live=i end end
    if roles.source_rule~=roles.target_rule and a~=nil and b~=nil and live~=nil and old[live]~=roles.source_rule then expected[a],expected[b]=expected[b],expected[a] end
  end
  if role=='source' and not rest then
    local context=is_dict(journal) and journal.pair_transition or nil
    local a,b,live
    for i,x in ipairs(old) do if x==roles.source_rule then a=i end;if x==roles.target_rule then b=i end end
    for i,x in ipairs(order) do if x==roles.target_rule then live=i end end
    if not is_dict(context) or journal.phase~='COMMITTED' or a==nil or b==nil or live==nil
       or (journal.source~=roles.source_id and journal.source~=profile) or (context.source_id~=roles.source_id and context.source_id~=profile) then fail() end
    -- the two pair rules stand live as the reserve rule (its id does not change in stage 3) says: the session order is
    -- the order at Start and may already be the reserve-first one (MT3000 02.11.2026, OpenVPN primary: the
    -- always-swapped expectation refused a correct change - SERVER-PICK-FAILED, rollback failed)
    if old[live]~=roles.target_rule then expected[a],expected[b]=expected[b],expected[a] end
  end
  local moved={}
  for i=1,#expected do if expected[i]~=order[i] then moved[#moved+1]=i end end
  if #moved>1 or (#moved==1 and expected[moved[1]]~=roles[role..'_rule']) then fail() end
  local names={};for _,i in ipairs(moved) do names[expected[i]]=order[i] end
  local function name(x) local v=names[x];if v==nil then return x end;return v end
  local function rename(values) local out={};for i,x in ipairs(values) do out[i]=name(x) end;return canon.array(out) end
  local value=copy(state);local previous_hash=value.policy_hash
  value.order=rename(old);value.policy_hash=hash
  local r=copy(roles)
  r[role..'_rule']=name(roles[role..'_rule']);r.generic_rules=sorted(rename(is_list(roles.generic_rules) and roles.generic_rules or {}));r[role..'_id']=profile
  value.policy_roles=r
  if is_dict(value.selected_policy) and is_list(value.selected_policy.order) then
    value.selected_policy.order=rename(value.selected_policy.order);value.selected_policy.hash=hash
  end
  -- a12-71 held-reserve: the owner's manual selection (the hold) follows the renamed rule and the new server id of the changed role
  local chosen=value.manual_selection
  if is_dict(chosen) and is_list(chosen.order) then
    chosen.order=rename(chosen.order);chosen.hash=hash
    if is_dict(chosen.profiles) and is_dict(chosen.profiles[role]) then chosen.profiles[role].id=profile end
  end
  local want='ROLLED-BACK'
  if (role=='source' and not rest) or (back and journal.phase=='COMMITTED') then want='COMMITTED' elseif back then want='HELD-ON-RESERVE' end
  if not is_dict(journal) or journal.phase~=want then return value,nil end
  local renamed=copy(journal)
  for _,key in ipairs(RENAMED) do
    if is_list(renamed[key]) then renamed[key]=rename(renamed[key]) end
  end
  local step=renamed.restore_order_step
  if is_dict(step) then for _,key in ipairs({'before','after'}) do if is_list(step[key]) then step[key]=rename(step[key]) end end end
  local context=renamed.pair_transition
  if is_dict(context) then
    for _,key in ipairs({'source_rule','target_rule'}) do if type(context[key])=='string' then context[key]=name(context[key]) end end
    if is_list(context.generic_rules) then context.generic_rules=sorted(rename(context.generic_rules)) end
    for _,key in ipairs({'session_order','primary_order'}) do if is_list(context[key]) then context[key]=rename(context[key]) end end
  end
  if renamed.hash==previous_hash then renamed.hash=hash end
  if back then
    context.target_id=profile;renamed.target=profile
    local proofs=renamed.vendor_profiles
    if is_dict(proofs) and is_dict(proofs.target) then proofs.target.id=profile end
    if not same_strings(renamed.after,order) or renamed.hash~=hash or not same_strings(context.session_order,value.order) then fail() end
    for key,item in pairs(r) do if canon.encode(context[key]==nil and NULL or context[key])~=canon.encode(item) then fail() end end
  end
  if role=='source' and not rest then
    context.source_id=profile;renamed.source=profile
    local proofs=renamed.vendor_profiles
    if is_dict(proofs) and is_dict(proofs.source) then proofs.source.id=profile end
    if not same_strings(renamed.after,order) or renamed.hash~=hash or not same_strings(context.session_order,value.order) then fail() end
    for key,item in pairs(r) do if canon.encode(context[key]==nil and NULL or context[key])~=canon.encode(item) then fail() end end
  end
  return value,renamed
end

-- the supervisor's change of one tunnel: counted in the rate-limit history (count), shown (change), and the time of
-- the hand-off it took (taken: a hand-off is acted on once, also after a rollback) (STATE)
function M.record(io,tunnel_id,now,change,count,taken)
  if count==nil then count=true end
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local history=is_dict(state.changes) and state.changes or canon.object()
  local last=is_dict(state.last) and state.last or canon.object()
  local _,times=M.changes_left(history,tunnel_id,now)
  if count then times[#times+1]=now end
  history[tostring(tunnel_id)]=times
  if change~=nil then last[tostring(tunnel_id)]=change end
  local value=canon.object({changes=history,last=last})
  -- a12-60: the taken hand-off is remembered PER TUNNEL (taken_by); the old single stamp is only carried on, never advanced
  local taken_by=is_dict(state.taken_by) and state.taken_by or canon.object()
  if taken~=nil then taken_by[tostring(tunnel_id)]=taken end
  if next(taken_by)~=nil then value.taken_by=taken_by end
  if finite(state.taken) then value.taken=state.taken end
  if is_dict(state.noted) then value.noted=state.noted end
  -- a12-65: the memory of servers that did not come up (M.reject)
  for _,key in ipairs({'rejected','exhausted','nocount','auth','account'}) do if is_dict(state[key]) and next(state[key])~=nil then value[key]=state[key] end end
  if is_list(state.auth_recent) and #state.auth_recent>0 then value.auth_recent=state.auth_recent end  -- a12-70
  local ok,wrote=pcall(io.write,io.runtime..'/'..M.STATE,canon.encode(value))
  return ok and wrote==true
end

-- a12-65 (server_pick.rejections / rejected / exhausted / reject: the meaning): the memory of servers that did not come up
-- after a change - not picked for REJECT_HOLD s; EXHAUST_COUNT different ones of a tunnel within EXHAUST_WINDOW s stop its
-- changes for EXHAUST_WINDOW s
function M.rejections(state,now)
  local out=canon.object()
  local raw=is_dict(state) and is_dict(state.rejected) and state.rejected or {}
  for k,v in pairs(raw) do
    local x=type(v)~='boolean' and canon.number(v) or nil
    if type(k)=='string' and x~=nil and x==x and now-M.EXHAUST_WINDOW<x and x<=now+5 then out[k]=v end
  end
  return out
end
-- a12-71 (Nano ac50b097 X1; server_pick.clock_holds / clock_hold: the meaning)
function M.clock_holds(state,now)
  local out=canon.object()
  local raw=is_dict(state) and is_dict(state.clock_hold) and state.clock_hold or {}
  for k,v in pairs(raw) do
    local x=type(v)~='boolean' and canon.number(v) or nil
    if type(k)=='string' and x~=nil and x==x and now-M.CLOCK_HOLD<x and x<=now+5 then out[k]=v end
  end
  return out
end
function M.clock_hold(io,tunnel_id,profile,now)
  if type(tunnel_id)~='number' or tunnel_id%1~=0 or type(profile)~='string' or not line_parts(profile) or not finite(now) then return false end
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local rows=M.clock_holds(state,now)
  rows[string.format('%d',tunnel_id)..':'..profile]=canon.float(now)
  state.clock_hold=rows
  local ok,wrote=pcall(io.write,io.runtime..'/'..M.STATE,canon.encode(state))
  return ok and wrote~=false
end
function M.rejected(state,tunnel_id,now)
  local prefix=tostring(tunnel_id)..':'
  local out,seen={},{}
  for k,v in pairs(M.rejections(state,now)) do
    if string.sub(k,1,#prefix)==prefix and now-canon.number(v)<M.REJECT_HOLD then local p=string.sub(k,#prefix+1);if not seen[p] then seen[p]=true;out[#out+1]=p end end
  end
  -- a12-70: an AUTH_FAILED below the threshold pauses the server AUTH_PAUSE s
  for k,v in pairs(M.auth_rows(state,now)) do
    if string.sub(k,1,#prefix)==prefix and now-canon.number(v.t)<M.AUTH_PAUSE then local p=string.sub(k,#prefix+1);if not seen[p] then seen[p]=true;out[#out+1]=p end end
  end
  -- a12-71: a check failed before the clock sync holds the candidate CLOCK_HOLD s
  for k in pairs(M.clock_holds(state,now)) do
    if string.sub(k,1,#prefix)==prefix then local p=string.sub(k,#prefix+1);if not seen[p] then seen[p]=true;out[#out+1]=p end end
  end
  table.sort(out)
  return canon.array(out)
end
-- a12-72e (A5; Python: server_pick.hold_of): the owner's server_first_fresh of a round request (whole seconds 120..900), else nil
function M.hold_of(v)
  if type(v)=='string' and string.find(v,'^[0-9][0-9]?[0-9]?[0-9]?$') then v=tonumber(v) end
  if type(v)~='number' or v%1~=0 or v<120 or v>900 then return nil end
  return v
end
-- a12-72e (A5, stand -72d 24.11 S5; Python: server_pick.rejected_walk): what a FAILURE walk does not take now - a failed change younger than
-- `hold` s (server_first_fresh) or made inside the current failure episode (at or after `since`), an AUTH_FAILED pause, a clock hold.
-- An older failure is no exclusion: the server is unverified again and the walk re-verifies it (a probe before the change)
function M.rejected_walk(state,tunnel_id,now,hold,since)
  if type(hold)~='number' then hold=M.REJECT_HOLD end
  local s=(type(since)=='number' and since==since) and since or nil
  local prefix=tostring(tunnel_id)..':'
  local out,seen={},{}
  local function add(k) local p=string.sub(k,#prefix+1);if not seen[p] then seen[p]=true;out[#out+1]=p end end
  for k,v in pairs(M.rejections(state,now)) do
    local t=canon.number(v)
    -- Nano a72e D2 (Python: rejected_walk): a failure of THIS episode holds as long as the episode, also past REJECT_HOLD
    if string.sub(k,1,#prefix)==prefix and ((now-t<hold and now-t<M.REJECT_HOLD) or (s~=nil and t>=s)) then add(k) end
  end
  for k,v in pairs(M.auth_rows(state,now)) do
    if string.sub(k,1,#prefix)==prefix and now-canon.number(v.t)<M.AUTH_PAUSE then add(k) end
  end
  for k in pairs(M.clock_holds(state,now)) do
    if string.sub(k,1,#prefix)==prefix then add(k) end
  end
  table.sort(out)
  return canon.array(out)
end

-- a12-70 (server_pick.auth_k / _auth_rows / account_until / auth_decide / auth_failed / auth_clear / account_view /
-- account_sessions: the meaning; shared cases 'auth')
function M.auth_k(v)
  if type(v)=='string' and string.find(v,'^[0-9][0-9]?$') then v=tonumber(v) end
  if type(v)~='number' or v%1~=0 or v<M.AUTH_K_MIN or v>M.AUTH_K_MAX then return M.AUTH_K_DEFAULT end
  return v
end
function M.auth_rows(state,now)
  local out=canon.object()
  local raw=is_dict(state) and is_dict(state.auth) and state.auth or {}
  for k,v in pairs(raw) do
    if type(k)=='string' and is_dict(v) and type(v.n)=='number' and v.n%1==0 and v.n>=1 and v.n<=M.AUTH_K_MAX and finite(v.t) then
      local t=canon.number(v.t)
      if now-t>=0 and now-t<M.AUTH_WINDOW then out[k]=canon.object({n=v.n,t=v.t}) end
    end
  end
  return out
end
function M.account_until(state,now)
  local a=is_dict(state) and state.account or nil
  if not is_dict(a) or not finite(a['until']) or not finite(a.since) then return nil end
  local u,s=canon.number(a['until']),canon.number(a.since)
  if s<=now+5 and now<u then return u end
  return nil
end
function M.auth_decide(state,tunnel_id,profile,host,now,k,near)
  k=M.auth_k(k)
  local key=string.format('%d',tunnel_id)..':'..profile
  local where=(type(host)=='string' and host~='') and host or profile
  local recent=canon.array({})
  for _,r in ipairs(is_list(state.auth_recent) and state.auth_recent or {}) do
    if is_dict(r) and finite(r.t) and now-canon.number(r.t)>=0 and now-canon.number(r.t)<M.ACCOUNT_WINDOW and type(r.host)=='string' then
      recent[#recent+1]=canon.object({t=r.t,host=r.host})
    end
  end
  recent[#recent+1]=canon.object({t=canon.float(now),host=where})
  local keep=canon.array({});for i=math.max(1,#recent-M.AUTH_RECENT_MAX+1),#recent do keep[#keep+1]=recent[i] end
  state.auth_recent=keep
  local set,hosts={},{}
  for _,r in ipairs(keep) do if not set[r.host] then set[r.host]=true;hosts[#hosts+1]=r.host end end
  table.sort(hosts)
  local rows=M.auth_rows(state,now)
  if #hosts>=2 or near==true then  -- a12-70: at / near the session budget: the account
    local was=M.account_until(state,now)
    local list=canon.array({});for i=1,math.min(#hosts,8) do list[i]=hosts[i] end
    local events=was~=nil and state.account.events or 0
    if math.type and math.type(events)=='float' then events=math.floor(events) end
    if type(events)~='number' or events~=math.floor(events) or events<0 or events>=100 then events=1 end
    state.account=canon.object({since=was~=nil and state.account.since or canon.float(now),['until']=canon.float(now+M.ACCOUNT_HOLD),hosts=list,
      last=canon.float(now),events=events+1})
    state.auth=rows
    return 'account',0,canon.array(hosts)
  end
  local n=(rows[key] and rows[key].n or 0)+1
  if n>=k then rows[key]=nil;state.auth=rows;return 'reject',n,canon.array(hosts) end
  rows[key]=canon.object({n=n,t=canon.float(now)});state.auth=rows
  return 'pause',n,canon.array(hosts)
end
function M.auth_failed(io_,tunnel_id,profile,host,now,k,near)
  if type(tunnel_id)~='number' or tunnel_id%1~=0 or type(profile)~='string' or not line_parts(profile) or not finite(now) then return 'reject',0,canon.array({}) end
  local okstate,state=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local action,n,hosts=M.auth_decide(state,tunnel_id,profile,host,now,k,near)
  local ok=pcall(io_.write,io_.runtime..'/'..M.STATE,canon.encode(state))
  if not ok then return 'reject',0,canon.array({}) end
  return action,n,hosts
end
function M.auth_clear(io_,tunnel_id,profile)
  pcall(function()
    local state=canon.decode(io_.read(io_.runtime..'/'..M.STATE) or '{}')
    local key=tostring(tunnel_id)..':'..tostring(profile)
    if is_dict(state) and is_dict(state.auth) and state.auth[key]~=nil then state.auth[key]=nil;io_.write(io_.runtime..'/'..M.STATE,canon.encode(state)) end
  end)
end
function M.account_view(state,now)
  local u=is_dict(state) and M.account_until(state,now) or nil
  if u==nil then return nil end
  local a=state.account
  local hosts=canon.array({})
  for _,h in ipairs(is_list(a.hosts) and a.hosts or {}) do if type(h)=='string' and #hosts<8 then hosts[#hosts+1]=h end end
  return canon.object({code=M.ACCOUNT_LIMIT,since=a.since,['until']=a['until'],hosts=hosts})
end
-- a12-70 (server_pick.budget_of / with_budget / budget_for / budget_full / budget_near: the meaning)
function M.budget_of(v,default)
  if type(v)=='string' and string.find(v,'^[0-9][0-9]?$') then v=tonumber(v) end
  if type(v)~='number' or v%1~=0 or v<0 or v>M.BUDGET_MAX then return default end
  return v
end
function M.with_budget(accounts,other,limit)
  local o=M.budget_of(other,M.BUDGET_OTHER_DEFAULT);local l=math.max(1,M.budget_of(limit,M.BUDGET_LIMIT_DEFAULT))
  for _,a in ipairs(accounts) do a.other=o;a.used=a.sessions+o;a.limit=l end
  return accounts
end
function M.budget_for(io_,tunnel_id)
  local ok,out=pcall(function()
    local value=canon.decode(io_.read(io_.runtime..'/'..M.RESULT) or 'null')
    if not is_dict(value) then return nil end
    for _,row in ipairs(is_list(value.tunnels) and value.tunnels or {}) do
      if is_dict(row) and row.tunnel_id==tunnel_id then
        local account=(type(row.provider)=='string' and row.provider~='') and string.lower(row.provider) or nil
        for _,a in ipairs(is_list(value.accounts) and value.accounts or {}) do
          if is_dict(a) and type(a.used)=='number' and type(a.limit)=='number' then
            if a.account==account or (account==nil and type(a.account)=='string' and string.sub(a.account,1,#tostring(row.protocol)+1)==tostring(row.protocol)..':') then return a end
          end
        end
      end
    end
    return nil
  end)
  if ok then return out end
  return nil
end
function M.budget_full(budget,extra)
  extra=extra or 1
  return type(budget)=='table' and type(budget.used)=='number' and type(budget.limit)=='number' and budget.used+extra>budget.limit
end
function M.budget_near(budget)
  return type(budget)=='table' and type(budget.used)=='number' and type(budget.limit)=='number' and budget.used>=budget.limit-M.BUDGET_NEAR
end

function M.account_sessions(uci,tunnels_)
  local rows,names={},{}
  local rules=type(uci)=='table' and type(uci.route_policy)=='table' and uci.route_policy or {}
  for _,t in ipairs(tunnels_) do
    local rule=rules[t.section]
    if not (type(rule)=='table' and rule.enabled=='0') then
      local name=M.provider(uci,t.protocol,t.group_id)
      local account=name and string.lower(name) or (t.protocol..':'..(t.group_id or '?'))
      if rows[account]==nil then rows[account]=canon.object({account=account,wireguard=0,openvpn=0,sessions=0});names[#names+1]=account end
      local row=rows[account];row[t.protocol]=row[t.protocol]+1;row.sessions=row.sessions+1
    end
  end
  table.sort(names)
  local out=canon.array({});for i,n in ipairs(names) do out[i]=rows[n] end
  return out
end

-- a12-70 (server_pick.account_blocked / account_text: the meaning; shared cases 'account_text')
-- a12-70 NANO-A (server_pick.account_retry_until): the bounded hold of a new OpenVPN session after an account refusal, or nil
function M.account_retry_until(state,now)
  local u=M.account_until(state,now)
  if u==nil then return nil end
  local a=state.account
  local last=finite(a.last) and canon.number(a.last) or canon.number(a.since)
  local ev=canon.number(a.events)
  if type(ev)~='number' or ev~=math.floor(ev) or ev<1 then ev=1 end
  local t=math.min(u,last+math.min(M.ACCOUNT_HOLD,M.ACCOUNT_RETRY*2^(math.min(ev,8)-1)))
  if now<t then return t end
  return nil
end
function M.account_blocked(io_,now)
  local ok,state=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..M.STATE) or '{}') end)
  if not ok or not is_dict(state) then return nil end
  return M.account_retry_until(state,now)
end
-- a12-71 (Nano a1270 X4; server_pick.account_clear): a manual switch of the owner, an answered WireGuard probe handshake or a server change
-- that came up ends the suspicion (and the two-host AUTH_FAILED memory); the per-server in-a-row counts stay. true when something was dropped
function M.account_clear(io_)
  local ok,state=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..M.STATE) or '{}') end)
  if not ok or not is_dict(state) then return false end
  if state.account==nil and state.auth_recent==nil then return false end
  state.account=nil;state.auth_recent=nil
  local okw,wrote=pcall(io_.write,io_.runtime..'/'..M.STATE,canon.encode(state))
  return okw and wrote~=false
end
function M.account_text(limit,accounts,lang,code_line)
  local function block(l)
    local ru=l=='ru'
    local head=type(code_line)=='function' and code_line(M.ACCOUNT_LIMIT,l) or ('VPN-SRV-066 (005-010-066) '..M.ACCOUNT_LIMIT)
    local hs={}
    for _,h in ipairs(type(limit)=='table' and type(limit.hosts)=='table' and limit.hosts or {}) do if type(h)=='string' then hs[#hs+1]=h end end
    local hosts=#hs>0 and table.concat(hs,', ') or '?'
    local lines={head,
      ru and ('AUTH_FAILED от разных хостов OpenVPN за 10 мин: '..hosts..'. Похоже, аккаунт VPN занят сессиями других ваших устройств.')
        or ('AUTH_FAILED from different OpenVPN hosts within 10 min: '..hosts..'. The VPN account looks busy with sessions of your other devices.'),
      ru and 'Серверы не наказываются; Auto не открывает новых сессий OpenVPN сразу и повторяет ступенчато: через 5, 10, 20, затем 30 мин после последнего отказа (смены сервера OpenVPN ждут).'
        or 'No server is penalised; Auto opens no new OpenVPN session at once and retries stepwise: 5, 10, 20, then 30 min after the last refusal (OpenVPN server changes wait).'}
    for _,a in ipairs(type(accounts)=='table' and accounts or {}) do
      if type(a)=='table' and type(a.account)=='string' then
        lines[#lines+1]=string.format(ru and 'Наших сессий аккаунта %s: %d (WireGuard %d, OpenVPN %d).' or 'Our sessions of account %s: %d (WireGuard %d, OpenVPN %d).',
          a.account,a.sessions or 0,a.wireguard or 0,a.openvpn or 0)
      end
    end
    lines[#lines+1]=ru and 'Отключите VPN на других устройствах этого аккаунта или проверьте лимит устройств у поставщика.'
      or 'Disconnect the VPN on other devices of this account or check the device limit at the provider.'
    return table.concat(lines,'\n')
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
function M.exhausted(state,tunnel_id,now)
  local raw=is_dict(state) and is_dict(state.exhausted) and state.exhausted or {}
  local v=raw[tostring(tunnel_id)]
  local x=type(v)~='boolean' and canon.number(v) or nil
  if x~=nil and x==x and now-M.EXHAUST_WINDOW<x and x<=now+5 then return x+M.EXHAUST_WINDOW end
  return nil
end
-- a12-71 (owner 23.11.2026; Python twin: reject): count=false - the server failed in the walk that answers a failed server: skipped for REJECT_HOLD s,
-- but not counted towards the exhaustion
function M.reject(io,tunnel_id,profile,now,count)
  if count==nil then count=true end
  if type(tunnel_id)~='number' or tunnel_id%1~=0 or type(profile)~='string' or not line_parts(profile) or not finite(now) then return false end
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local rows=M.rejections(state,now)
  local key=string.format('%d',tunnel_id)
  rows[key..':'..profile]=canon.float(now)
  local free=canon.object()
  if is_dict(state.nocount) then for k,v in pairs(state.nocount) do if rows[k]~=nil then free[k]=v end end end
  if count then free[key..':'..profile]=nil else free[key..':'..profile]=canon.float(now) end
  local stop=canon.object()
  local raw=is_dict(state.exhausted) and state.exhausted or {}
  for k,v in pairs(raw) do
    local x=type(v)~='boolean' and canon.number(v) or nil
    if type(k)=='string' and x~=nil and x==x and now-M.EXHAUST_WINDOW<x and x<=now+5 then stop[k]=v end
  end
  local counted=0
  for k in pairs(rows) do if string.sub(k,1,#key+1)==key..':' and free[k]==nil then counted=counted+1 end end
  local newly=count and M.exhausted(state,tunnel_id,now)==nil and counted>=M.EXHAUST_COUNT
  if newly then stop[key]=canon.float(now) end
  state.rejected=rows
  if next(free)~=nil then state.nocount=free else state.nocount=nil end
  if next(stop)~=nil then state.exhausted=stop else state.exhausted=nil end
  local ok=pcall(io.write,io.runtime..'/'..M.STATE,canon.encode(state))
  if not ok then return false end
  return newly
end

-- the time of the hand-off this tunnel's change took last (per tunnel; the old single stamp when there is no per-tunnel one), or nil
function M.taken_for(state,tunnel_id)
  if not is_dict(state) then return nil end
  local by=is_dict(state.taken_by) and state.taken_by[tostring(tunnel_id)] or nil
  if by~=nil and type(by)~='boolean' and finite(by) then return canon.number(by) end
  if type(state.taken)~='boolean' and finite(state.taken) then return canon.number(state.taken) end
  return nil
end

-- a12-60: the monitor job's hand-offs: ONE file, a row per failed tunnel ({rows={["<tunnel_id>"]=row}}; the old single row
-- is still read). Returns the rows (dicts with a numeric tunnel_id), oldest first.
-- a12-71 (server_pick.first_evidence): 'dead' when the last round measured every other server of the channel and none is alive, else 'alive'
function M.first_evidence(text,interface,now,max_age)
  max_age=max_age or 2*M.MEASURE_EVERY
  local ok,value=pcall(function() return canon.decode(text or 'null') end)
  local vt=ok and is_dict(value) and type(value.time)~='boolean' and canon.number(value.time) or nil
  if vt==nil or vt~=vt then return 'alive' end
  local age=now-vt
  if age<0 or age>max_age then return 'alive' end
  for _,row in ipairs(is_list(value.tunnels) and value.tunnels or {}) do
    if is_dict(row) and row.interface==interface then
      local others,measured,alive=0,0,false
      for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do
        if is_dict(c) and c.profile~=row.current then
          others=others+1
          -- F2 (review LOGIC-71): a neighbour the monitor itself excluded (rejected, the host of the other pair tunnel) is measured as dead
          local reading=c.alive
          if c.rejected==true or c.same_host==true then reading=false end
          if not none(reading) then measured=measured+1;if reading==true then alive=true end end
        end
      end
      if measured>0 and not alive and measured==others then return 'dead' end
      return 'alive'
    end
  end
  return 'alive'
end

function M.probe_bound(protocol)  -- F1 (review LOGIC-71): the longest the probe of a candidate takes (a dead one takes it whole), s
  if protocol=='openvpn' then return M.OVPN_PROBE_SECONDS end  -- a12-69: the pre-check is local, its bound is the exec limit (owner 23.11: 25 s limit)
  return M.PROBE_WAIT
end

-- owner 23.11.2026 (second decision: first ALL servers of the protocol, then the other protocol; Python twin: first_next): the next candidate
-- of the failed carrying channel, built by the supervisor from the last published round. -> {known,hand,refusal,candidates}
-- a12-71 (owner 23.11.2026; Python twin: failed_server): the last published round says the current server of `interface` is not known alive
-- Nano review 71b (MEDIUM): the round must be as young as first_next asks (2*MEASURE_EVERY, not in the future), else false: an old
-- server-pick.json is no evidence of a failure and must not lift the hourly limit of a change for quality. A round published after the pass
-- took `now` is no "future" (FAILED_ROUND_SLACK s: the probes of earlier rows of a pass take up to PROBE_WAIT each), a clock step back is
M.FAILED_ROUND_SLACK=120
function M.failed_server(io,interface,now)
  local ok,value=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.RESULT) or 'null') end)
  if not ok or not is_dict(value) then return false end
  local vt=type(value.time)~='boolean' and canon.number(value.time) or nil
  if vt==nil or vt~=vt or type(now)~='number' or now~=now then return false end
  if not (now-vt>=-M.FAILED_ROUND_SLACK and now-vt<=2*M.MEASURE_EVERY) then return false end
  local row=nil
  for _,r in ipairs(is_list(value.tunnels) and value.tunnels or {}) do if is_dict(r) and r.interface==interface then row=r;break end end
  if row==nil then return false end
  for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do
    if is_dict(c) and c.profile==row.current then return c.alive~=true end
  end
  return true
end

-- a12-72c E5 (Python: proven_first): WireGuard candidates without a recent handshake/probe answer go after the proven ones (each group keeps its order)
function M.proven_first(rows)
  local out={}
  for _,r in ipairs(rows) do if r.proven==true then out[#out+1]=r end end
  for _,r in ipairs(rows) do if r.proven~=true then out[#out+1]=r end end
  return out
end
function M.first_next(io,interface,now,fresh,order,since)
  local out={known=false,hand=nil,refusal=nil,candidates=0,recheck=0}
  fresh=fresh or 900  -- Python's default
  local ok,value=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.RESULT) or 'null') end)
  local vt=ok and is_dict(value) and canon.number(value.time) or nil
  if vt==nil or not (now-vt>=0 and now-vt<=2*M.MEASURE_EVERY) then return out end
  local row=nil
  for _,r in ipairs(is_list(value.tunnels) and value.tunnels or {}) do if is_dict(r) and r.interface==interface then row=r;break end end
  if row==nil or type(row.tunnel_id)~='number' or (row.protocol~='wireguard' and row.protocol~='openvpn') then return out end
  local oke,rc,text=pcall(io.exec,{'uci','-q','-X','show','route_policy'},M.EXEC_SECONDS)
  if not oke or rc~=0 or type(text)~='string' then return out end
  local live=nil
  for _,t in ipairs(M.tunnels(M.parse_uci(text))) do if t.tunnel_id==row.tunnel_id and t.interface==interface then live=t;break end end
  if live==nil or live.group_id==nil or live.current_id==nil then return out end
  out.known=true
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local history=is_dict(state.changes) and state.changes or canon.object()
  -- a12-71 (owner 23.11.2026, golden rule): the walk through the servers of a FAILED channel has no hourly limit and no exhaustion stop
  -- (those belong to the change to a better server only); it ends when no candidate is left. refusal stays in the result (always nil)
  -- a12-72e (A5; Python: first_next): the 30 min skip of a failed server holds a failure walk only for `fresh` s or inside this episode
  local skip={};for _,p in ipairs(M.rejected_walk(state,live.tunnel_id,now,fresh,since)) do skip[p]=true end
  -- `expired`: the servers whose skip the state shows and the walk no longer honours (re-verified)
  local expired={};for _,p in ipairs(M.rejected(state,live.tunnel_id,now)) do if not skip[p] then expired[p]=true end end
  local old_round=now-vt>=fresh  -- a dead reading of a round this old is no exclusion of a failure walk
  local server_health=require('server_health')
  local cur,rows,cut=nil,{},nil
  for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do
    if is_dict(c) and type(c.profile)=='string' then
      local proto,g,i=string.match(c.profile,'^([a-z]+):(%d+)_(%d+)$')
      if proto==nil then g,i=string.match(c.profile,'^(%d+)_(%d+)$') end
      if g~=nil then
        if g==live.group_id and i==live.current_id then cur=c.profile;cut=#rows
        elseif not (c.same_host==true or c.switchable==false or skip[c.profile]
                    or server_health.fresh_fail(io,live.tunnel_id,c.profile,now,fresh)) then
          -- the round's own exclusion flag was written with the 30 min skip: re-verified only when the state shows that skip expired for the
          -- walk; a flag the state does not explain (unread state, the host of a rejected server) still excludes
          local recheck,keep=expired[c.profile]==true,true
          if c.rejected==true and not recheck then keep=false end
          if keep and c.alive==false then if old_round then recheck=true else keep=false end end
          if keep then
            -- a12-72c E5 (Python: first_next / proven_first): a WireGuard server that answered a probe handshake lately is proven; the others go last
            rows[#rows+1]={profile=c.profile,alive=(c.alive==true and not recheck) and true or nil,latency_ms=(not recheck) and canon.number(c.latency_ms) or nil,
              group_id=g,profile_id=i,recheck=recheck,
              proven=(not recheck) and live.protocol=='wireguard' and server_health.fresh_ok(io,live.tunnel_id,c.profile,now,fresh)==true}
          end
        end
      end
    end
  end
  out.candidates=#rows
  for _,r in ipairs(rows) do if r.recheck then out.recheck=out.recheck+1 end end
  if #rows==0 then return out end
  -- server_order (owner 23.11.2026 15:42; Python: first_next): 'list' the first one AFTER the current server in the order of GL's list, wrapping
  local ordered=M.rank(rows)
  if order=='list' and cut~=nil then
    ordered={};for k=cut+1,#rows do ordered[#ordered+1]=rows[k] end;for k=1,cut do ordered[#ordered+1]=rows[k] end
  end
  ordered=M.proven_first(ordered)
  local best=nil  -- a12-72e: the re-verified ones last
  for _,r in ipairs(ordered) do if not r.recheck then best=r;break end end
  if best==nil then best=ordered[1] end
  out.hand=canon.object({time=now,tunnel_id=live.tunnel_id,protocol=live.protocol,interface=interface,section=live.section,
    from=cur or (live.group_id..'_'..live.current_id),to=best.profile,group_id=best.group_id,profile_id=best.profile_id,
    from_ms=NULL,to_ms=best.latency_ms==nil and NULL or best.latency_ms,from_location=NULL,to_location=NULL})
  return out
end
-- a12-71 ovwalk (Python: server_pick.monitor_failed): the monitor itself says the carrying tunnel `interface` failed on its server - an untaken fresh
-- hand-off row of that interface, or a fresh round that marks the current server data-silent (TUNNEL-DATA-SILENT)
function M.monitor_failed(io,interface,now)
  local okh,htext=pcall(io.read,io.runtime..'/'..M.CHANGE)
  local okt,record=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okt or not is_dict(record) then record={} end
  for _,r in ipairs(M.hand_rows(okh and htext or nil)) do
    local t=type(r.time)=='number' and r.time or nil
    if r.interface==interface and t and t==t and now-t>=0 and now-t<=M.REQUEST_AGE then
      local taken=M.taken_for(record,r.tunnel_id)
      if not (taken and t<=taken) then return true end
    end
  end
  local okr,text=pcall(io.read,io.runtime..'/'..M.RESULT)
  local ok,value=pcall(function() return canon.decode(okr and text or 'null') end)
  local vt=ok and is_dict(value) and type(value.time)~='boolean' and canon.number(value.time) or nil
  if vt==nil or vt~=vt or now-vt<0 or now-vt>2*M.MEASURE_EVERY then return false end
  for _,row in ipairs(is_list(value.tunnels) and value.tunnels or {}) do
    if is_dict(row) and row.interface==interface then
      local silent=row.data_silent
      if not (is_dict(silent) and not none(row.current) and silent.profile==row.current) then return false end
      -- Nano ovwalk4 X1: a round taken BEFORE the last change of this tunnel's server speaks about the old server
      local tid=type(row.tunnel_id)~='boolean' and canon.number(row.tunnel_id) or nil
      local lastrow=is_dict(record.last) and tid and record.last[tostring(tid)] or nil
      local changed=is_dict(lastrow) and type(lastrow.time)~='boolean' and finite(lastrow.time) and canon.number(lastrow.time) or nil
      return not (changed and changed>vt)
    end
  end
  return false
end

-- server_order 'list' (the failure walk of a pair tunnel; the current server is dead or unknown): the live candidate AFTER the current server in
-- the order of GL's own list (rows = the candidates in file order), wrapping round at the end; the exclusions and host preferences of decide().
-- Python: decide_list
function M.decide_list(rows,avoid)
  local at=nil
  for i,r in ipairs(rows) do if r.current then at=i;break end end
  local walk={}
  if at~=nil then
    for i=at+1,#rows do walk[#walk+1]=rows[i] end
    for i=1,at-1 do walk[#walk+1]=rows[i] end
  else for i,r in ipairs(rows) do walk[i]=r end end
  local usable,live={},{}
  for _,r in ipairs(walk) do
    if r.alive==true and r.switchable~=false and r.rejected~=true then
      usable[#usable+1]=r
      if r.same_host~=true then live[#live+1]=r end
    end
  end
  local home=at~=nil and M.host_of(rows[at]) or nil
  local av={};for _,h in ipairs(avoid or {}) do av[h]=true end
  local function pick(pred) for _,r in ipairs(live) do if pred(r) then return r end end;return nil end
  local function h(r) return M.host_of(r) end
  return pick(function(r) return not av[h(r) or ''] and h(r)~=home and (h(r)~=nil or home==nil) end)
    or pick(function(r) return h(r)~=nil and h(r)~=home end)
    or live[1] or usable[1]
end

function M.hand_rows(text)
  local ok,value=pcall(function() return canon.decode(text or 'null') end)
  if not ok or not is_dict(value) then return {} end
  local list={}
  if is_dict(value.rows) then
    for _,row in pairs(value.rows) do if is_dict(row) and type(row.tunnel_id)=='number' then list[#list+1]=row end end
  elseif type(value.tunnel_id)=='number' then list[1]=value end
  table.sort(list,function(a,b)
    local ta,tb=type(a.time)=='number' and a.time or 0,type(b.time)=='number' and b.time or 0
    if ta~=tb then return ta<tb end
    return a.tunnel_id<b.tunnel_id
  end)
  return list
end

-- read-merge-write of one tunnel's row (hand=nil drops it); rows older than REQUEST_AGE go; true when the file is as wanted
function M.hand_put(io,tunnel_id,hand,now)
  local okr,text=pcall(io.read,io.runtime..'/'..M.CHANGE)
  if not okr then return false end  -- a12-61: an unreadable file may still hold other tunnels' rows: never overwritten or dropped, retried
  local rows=canon.object()
  for _,row in ipairs(M.hand_rows(okr and text or nil)) do
    local t=type(row.time)=='number' and row.time or nil
    if t and now-t<=M.REQUEST_AGE and row.tunnel_id~=tunnel_id then rows[tostring(row.tunnel_id)]=row end
  end
  if hand~=nil then rows[tostring(tunnel_id)]=hand end
  local out=canon.encode(canon.object({rows=rows}))
  local okold=okr and type(text)=='string' and text==out
  if okold then return true end
  if hand==nil and not (type(text)=='string' and text~='') then return true end
  local okw,wrote=pcall(io.write,io.runtime..'/'..M.CHANGE,out)
  return okw and wrote==true
end

-- a refusal shown as an event, once per tunnel and reason per NOTE_EVERY s (state.noted); true when it was published
function M.note(io,code,tunnel,now,request,reason)
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local noted=is_dict(state.noted) and state.noted or canon.object()
  local key=tostring(tunnel.tunnel_id)..':'..code..((reason~=nil and reason~='') and (':'..tostring(reason)) or '')
  -- a12-64 (F6b): a stamp read back from the file is a canon float table (the time has a fraction), not a Lua number: the old
  -- type(...)=='number' tests never held, so every supervisor pass (~3 s) published the refusal and dropped the whole record
  local before=canon.number(noted[key])
  if before~=nil and now>=before and now-before<M.NOTE_EVERY then return false end
  for k,v in pairs(noted) do local x=canon.number(v);if x==nil or now-x>M.NOTE_KEEP then noted[k]=nil end end
  noted[key]=canon.float(now)
  state.noted=noted
  pcall(io.write,io.runtime..'/'..M.STATE,canon.encode(state))
  return M.event(io,code,tunnel,now,nil,nil,reason)  -- no request: the rate limit above is the dedupe
end

-- one outcome of the supervisor: the history event file (EVENT, both monitors read it) and the system log line;
-- the same refusal of the same hand-off is published once
function M.event(io,code,tunnel,now,change,request,note)
  local okp,previous=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.EVENT) or 'null') end)
  if not okp then previous=nil end
  local rows=is_dict(previous) and previous.tunnels or nil
  if request~=nil and is_dict(previous) and previous.request==request and is_list(rows) and #rows==1 and is_dict(rows[1]) and rows[1].code==code then
    return false
  end
  local value=canon.object({time=now,request=n0(request),tunnels=canon.array({canon.object({tunnel_id=tunnel.tunnel_id,code=code})})})
  pcall(io.write,io.runtime..'/'..M.EVENT,canon.encode(value))
  if io.log then
    pcall(function() io.log(M.log_line(code,tunnel,change,change and M.published_rows(io,tunnel) or nil)..(note and ('; '..note) or '')) end)
  end
  return true
end

-- the candidates of this tunnel in the last published block (RESULT, with the place fields of server_place), or nil
function M.published_rows(io,tunnel)
  local ok,value=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.RESULT) or 'null') end)
  if not ok or not is_dict(value) or not is_list(value.tunnels) then return nil end
  for _,row in ipairs(value.tunnels) do
    if is_dict(row) and row.tunnel_id==tunnel.tunnel_id and is_list(row.candidates) then return row.candidates end
  end
  return nil
end

local function public_row(row)
  local eps=row.endpoints
  local out=canon.object({profile=row.profile,location=row.location,latency_ms=n0(row.latency_ms),alive=n0(row.alive),
    endpoint=(type(eps)=='table' and eps[1]) and eps[1].host or NULL})
  -- server display standard (server_place.lua): country, city, real IP and the source of the place
  for _,key in ipairs(require('server_place').FIELDS) do out[key]=n0(row[key]) end
  if row.switchable==false then out.switchable=false end  -- a12-65: the lane repair never picks a peer without its data
  if row.rejected==true then out.rejected=true end  -- a12-71 (F2): the monitor's own exclusions are published
  if row.same_host==true then out.same_host=true end
  return out
end

------------------------------------------------------------------------------------------------------
-- the Bayesian pick (owner setting server_pick_model 'bayes'; 'simple' = the 20 % rule above). Python twin:
-- server_pick.py (the same arithmetic, order and fixed-point file; shared cases server_pick_bayes_cases.json). Per
-- server: Normal-Inverse-Gamma posterior of log RTT on every sample, Beta availability, evidence decaying with
-- HALF_LIFE; a working server is replaced only when P(candidate faster by >= MARGIN) >= 0.95 (z >= Z_CHANGE); a
-- deterministic UCB bandit picks which servers a round measures (the current one, unknown, stale and plausible best).
------------------------------------------------------------------------------------------------------
M.MODEL='server-pick-model.json'
M.HALF_LIFE=3600;M.PRIOR_A=2;M.PRIOR_B_E4=1600;M.MARGIN_PCT=0;M.Z_CHANGE_E3=1645;M.Z_PLAUSIBLE_E3=2000
M.STALE=3600;M.AVAILABLE_PCT=80;M.MODEL_MAX=64;M.MODEL_AGE=604800
local LN2=0.6931471805599453
local MODEL_LIMITS={2147483647,100000000,200000,1000000000,100000000,100000000,1}  -- t, n*1000, mu*1e4, SS*1e4, ok*1000, bad*1000, alive

-- the owner setting server_pick_model: 'bayes' or 'simple' (anything else is the simple rule)
function M.model_name(v) if v=='bayes' then return 'bayes' end;return 'simple' end
-- the owner setting server_order (23.11.2026, 15:42): 'list' - after a failed server the next one of GL's own list, wrapping round at the end;
-- anything else is 'fastest' (DEFAULT): the next live server with the lowest latency. Python: order_name; lane_dispatch.server_order is the same
-- reading for the lanes.
function M.order_name(v) if v=='list' then return 'list' end;return 'fastest' end
local function q(v,scale) return math.floor(v*scale+0.5) end
function M.model_key(tunnel_id,profile) return string.format('%d',tunnel_id)..':'..profile end
local function model_key_ok(k)
  if type(k)~='string' then return false end
  local tid,rest=string.match(k,'^([0-9]+):(.+)$')
  return tid~=nil and #tid<=9 and line_parts(rest)~=nil
end

-- a stored entry [t, n*1000, mu*1e4, SS*1e4, ok*1000, bad*1000, alive] checked, else nil
function M.model_entry(raw)
  if not is_list(raw) or #raw~=7 then return nil end
  for i=1,7 do
    local v=raw[i]
    if type(v)~='number' or v~=v or v%1~=0 or v<0 or v>MODEL_LIMITS[i] then return nil end
  end
  return raw
end

-- {key=entry} of the MODEL file; broken entries (and a broken file) are left out
function M.model_read(io_)
  local ok,value=pcall(function() return canon.decode(io_.read(io_.runtime..'/'..M.MODEL) or '{}') end)
  local rows=ok and is_dict(value) and value.servers or nil
  local out={}
  if is_dict(rows) then
    for k,raw in pairs(rows) do
      local entry=M.model_entry(raw)
      if model_key_ok(k) and entry then out[k]=entry end
    end
  end
  return out
end

-- the MODEL file text: entries not older than MODEL_AGE, at most MODEL_MAX (the newest; ties by key)
function M.model_text(model,now)
  local keys={}
  for k,e in pairs(model) do if now-e[1]<=M.MODEL_AGE then keys[#keys+1]=k end end
  table.sort(keys,function(a,b) if model[a][1]~=model[b][1] then return model[a][1]>model[b][1] end;return canon.key_less(a,b) end)
  local servers=canon.object()
  for i=1,math.min(#keys,M.MODEL_MAX) do
    local e=model[keys[i]];local copy=canon.array({});for j=1,7 do copy[j]=e[j] end
    servers[keys[i]]=copy
  end
  return canon.encode(canon.object({servers=servers,version=1}))
end

-- the decayed evidence of an entry at `now`, or nil
function M.model_state(entry,now)
  if entry==nil then return nil end
  local f=math.exp(-math.max(0,now-entry[1])*LN2/M.HALF_LIFE)
  return {t=entry[1],n=entry[2]/1000*f,mu=entry[3]/10000,ss=entry[4]/10000*f,ok=entry[5]/1000*f,bad=entry[6]/1000*f,alive=entry[7]==1}
end

-- the entry after one round: samples (ms) of a server that answered, or nil/{} for one that did not; CR-10: alive_only
-- true with no samples (a WireGuard server alive by its handshake) counts as answered without a latency
function M.model_update(entry,now,samples,alive_only)
  local s=M.model_state(entry,now) or {n=0,mu=0,ss=0,ok=0,bad=0}
  local n,mu,ss,ok,bad,alive=s.n,s.mu,s.ss,s.ok,s.bad,0
  local xs={}
  for _,x in ipairs(samples or {}) do xs[#xs+1]=math.log(math.max(1,canon.number(x))) end
  if #xs>0 then
    local k,total=#xs,0.0
    for _,x in ipairs(xs) do total=total+x end
    local mean,inner=total/k,0.0
    for _,x in ipairs(xs) do inner=inner+(x-mean)*(x-mean) end
    local m,d=n+k,mean-mu
    mu=mu+k*d/m;ss=ss+inner+n*k*d*d/m;n=m;ok=ok+1;alive=1
  elseif alive_only==true then ok=ok+1;alive=1
  else bad=bad+1 end
  return canon.array({math.floor(now),math.min(q(n,1000),100000000),math.min(math.max(q(mu,10000),0),200000),math.min(q(ss,10000),1000000000),
    math.min(q(ok,1000),100000000),math.min(q(bad,1000),100000000),alive})
end

-- mu and the variance of mu of a decayed state, nil with less than one sample of evidence
function M.posterior(state)
  if state==nil or state.n<1 then return nil end
  local n=state.n
  return {state.mu,(M.PRIOR_B_E4/10000+state.ss/2)/(n*(M.PRIOR_A+n/2-1))}
end

-- Beta(ok+1, bad+1) mean, percent
function M.availability(state)
  if state==nil then return 50 end
  return 100*(state.ok+1)/(state.ok+state.bad+2)
end

M.ROUND_MAX=2147483647

-- which rows (index -> true) the bounded probing may touch in round `round_` (R3-07, server_pick.py probe_window):
-- all of them with at most MAX_MEASURED candidates; otherwise always the current server plus MAX_MEASURED-1 of the
-- others, a window that moves by its own size every round. Round 0 is the old prefix when the current one is inside it.
function M.probe_window(rows,round_)
  round_=round_ or 0
  local n,window=#rows,{}
  if n<=M.MAX_MEASURED then for i=1,n do window[i]=true end;return window end
  local cur=nil
  for i,row in ipairs(rows) do if row.current==true then cur=i;break end end
  local others={}
  for i=1,n do if i~=cur then others[#others+1]=i end end
  local k=M.MAX_MEASURED-(cur and 1 or 0)
  local start=(round_*k)%#others
  for i=1,n do window[i]=false end
  if cur then window[cur]=true end
  for j=0,k-1 do window[others[((start+j)%#others)+1]]=true end
  return window
end

-- the round number of this job from the previous published block (its `round`), 0 without a sane one
function M.next_round(previous)
  if not is_dict(previous) then return 0 end
  local v=previous.round
  if type(v)=='boolean' or canon.is_float(v) then return 0 end
  local x=canon.number(v)
  if x==nil or x%1~=0 or x<0 or x>=M.ROUND_MAX then return 0 end
  return x+1
end

-- which rows this round measures (index -> true): inside probe_window, the current one, unknown and stale ones, and
-- the plausible best
function M.probe_plan(rows,states,now,round_)
  local z=M.Z_PLAUSIBLE_E3/1000
  local posts,upper={},nil
  local window=M.probe_window(rows,round_)
  for i=1,#rows do
    posts[i]=M.posterior(states[i])
    if posts[i] and states[i].alive then
      local u=posts[i][1]+z*math.sqrt(posts[i][2])
      if upper==nil or u<upper then upper=u end
    end
  end
  local plan={}
  for i,row in ipairs(rows) do
    local p,s=posts[i],states[i]
    plan[i]=window[i]==true and (row.current==true or p==nil or now-s.t>=M.STALE or upper==nil or p[1]-z*math.sqrt(p[2])<=upper)
  end
  return plan
end

-- the candidate to change to, or nil (server_pick.py decide_bayes)
function M.decide_bayes(rows,states)
  local current,cp,eligible=nil,nil,{}
  for i,row in ipairs(rows) do
    local p=M.posterior(states[i])
    if row.current then current,cp=row,p
    elseif row.alive==true and row.switchable~=false and p then eligible[#eligible+1]={row=row,p=p,s=states[i]} end
  end
  if #eligible==0 then return nil end
  if current~=nil and current.alive==true and cp==nil then return nil end  -- CR-10: alive without a latency: kept
  if current==nil or current.alive~=true then
    local best=nil
    for _,e in ipairs(eligible) do if best==nil or e.p[1]<best.p[1] then best=e end end
    return best.row
  end
  local margin=-math.log(1-M.MARGIN_PCT/100)
  local best=nil
  for _,e in ipairs(eligible) do
    if M.availability(e.s)>=M.AVAILABLE_PCT then
      local z=(cp[1]-e.p[1]-margin)/math.sqrt(cp[2]+e.p[2])
      if z>=M.Z_CHANGE_E3/1000 and (best==nil or e.p[1]<best.p[1]) then best=e end
    end
  end
  return best and best.row or nil
end

-- measure the rows the bandit picks (all of them when the current server does not answer), update the model in
-- place, give every row its published reading -> target or nil, the number of measured servers
function M.bayes_round(tunnel,rows,model,io_,device,now,round_,failed)
  local keys,states={},{}
  for i,row in ipairs(rows) do keys[i]=M.model_key(tunnel.tunnel_id,row.profile);states[i]=M.model_state(model[keys[i]],now) end
  local plan,window=M.probe_plan(rows,states,now,round_),M.probe_window(rows,round_)
  local measured,count={},0
  local function run(i)
    local m=M.measure(tunnel.protocol,rows[i],io_,device,tunnel.interface,now,nil,failed)  -- a12-65 (Nano D3): P6 in the Bayesian round too
    rows[i].alive,rows[i].latency_ms,rows[i].address=m.alive,m.latency_ms,m.address
    model[keys[i]]=M.model_update(model[keys[i]],now,m.alive and m.samples or nil,m.alive)
    states[i]=M.model_state(model[keys[i]],now);measured[i]=true;count=count+1
  end
  local dead=false
  for i,row in ipairs(rows) do
    if plan[i] then run(i);if row.current and row.alive~=true then dead=true end
    else row.alive,row.latency_ms,row.address=nil,nil,nil end
  end
  if dead then for i=1,#rows do if window[i] and not measured[i] then run(i) end end end
  local target=M.decide_bayes(rows,states)
  for i,row in ipairs(rows) do
    local p=M.posterior(states[i])
    if not measured[i] and states[i]~=nil then row.alive=states[i].alive end
    if row.alive==true and p then row.latency_ms=M.whole_ms(math.exp(p[1])) end
  end
  return target,count
end

-- a server the published block knows (rows: its candidates) is named by the standard line (server_place.text,
-- owner standard 12.11.2026); server_pick.py log_line: the same
-- a12-71 pairret: the numeric code of a failed change in its log line (Python: server_pick.LOG_NUMERIC)
M.LOG_NUMERIC={[M.FAILED]=' VPN-SRV-017 (005-010-017)',[M.PICKED]=' VPN-SRV-022 (005-010-022)',[M.NO_HANDSHAKE]=' VPN-SRV-050 (005-010-050)'}  -- a12-72c (E11)

function M.log_line(code,tunnel,change,rows)
  local line=string.format('%s%s: %s (tunnel %d %s)',code,M.LOG_NUMERIC[code] or '',M.TEXT[code],tunnel.tunnel_id,tunnel.protocol)
  if change then
    local function name(l,p)
      if type(p)=='string' and type(rows)=='table' then
        for _,c in ipairs(rows) do
          if is_dict(c) and c.profile==p then
            local place=require('server_place')
            return place.text(place.places(),c,'en',tunnel.protocol)
          end
        end
      end
      if not none(l) then return l end;if not none(p) then return p end;return '?' end
    local function ms(v) if none(v) then return '?' end;return tostring(canon.number(v)) end
    line=line..': '..name(change.from_location,change.from)..' -> '..name(change.to_location,change.to)..', '..ms(change.from_ms)..' -> '..ms(change.to_ms)..' ms'
  end
  return line
end

-- a12-60 (MT3000 19.11.2026: the carrying source of the pair was handed off as not carrying): with lanes the FIRST jump of
-- ROUTE_POLICY belongs to a lane (a target-list rule) and its mark is not the mark of the channel that carries the
-- everything-rule traffic. The carrying mark is the first jump that belongs to a rule of kind 'all'; nothing found -> nil
-- (unknown is carrying). Without io.active_marks (old io) the single mark of io.active_mark is used as before.
function M.active_of(io,uci,lists)
  if type(io.active_marks)=='function' then
    local ok,marks=pcall(io.active_marks)
    if not ok or type(marks)~='table' then return nil end
    local alls={}
    for _,t in ipairs(M.tunnels(uci)) do
      local rule=M.rule_of(type(uci.route_policy)=='table' and uci.route_policy[t.section] or nil,lists)
      if t.mark~=nil and is_dict(rule) and rule.kind=='all' then alls[t.mark]=true end
    end
    for _,m in ipairs(marks) do if type(m)=='number' and alls[m] then return m end end
    return nil
  end
  local oka,mark=pcall(io.active_mark)
  if oka and mark~=NULL then return mark end
  return nil
end

-- a12-65 (server_pick.failed_hosts): the hosts of the current servers of the tunnels whose interface is in `failed` (a set)
function M.failed_hosts(io,uci,failed,old_rows)
  local seen,out={},{}
  for _,tunnel in ipairs(M.tunnels(uci)) do
    if tunnel.interface~=nil and failed[tunnel.interface] then
      local okp,profiles=pcall(io.read,tunnel.profiles)
      local rows=M.candidates(tunnel,okp and profiles or nil,uci)
      require('server_place').carry(rows,(old_rows or {})[tunnel.tunnel_id])
      local cur=nil;for _,row in ipairs(rows) do if row.current then cur=row;break end end
      local h=M.host_of(cur)
      if h~=nil and not seen[h] then seen[h]=true;out[#out+1]=h end
    end
  end
  table.sort(out)
  return out
end

-- one round: read, (measure, order, switch when enabled), write the published block; returns it.
-- request: {enabled=bool, auto_on=bool, failed={interface...}, model='simple'|'bayes' (absent: simple)}; the Bayesian
-- model (bayes_round) only changes which servers are measured, the published readings and the choice of the target
-- ---- a12-71 (owner 23.11.2026 ~01:20; Python twin: server_pick.warm_job, shared cases router/tests/server_warm_cases.json): the background
-- check of the candidates. Every `every` s the best WARM_MAX alive candidates of every carrying (pair) WireGuard channel get the probe
-- handshake of a server change; a success is recorded in server_health, so server_health.fresh_ok lets the change that follows skip
-- the probe. Only successes are recorded. OpenVPN is not probed (a12-69: a connect test opens a session of the account). Account budget:
-- fewer than WARM_SPARE free sessions, a suspected account block, no WAN, no synced clock, a failing channel: no probe.
M.WARM_MAX=2;M.WARM_SPARE=2;M.WARM_ROUND_AGE=2*M.MEASURE_EVERY;M.WARM_STAMP='server-warm.json'
function M.warm_targets(published,tunnel,rows,state,now)
  local pub={}
  if is_dict(published) and is_list(published.tunnels) then
    for _,t in ipairs(published.tunnels) do
      if is_dict(t) and t.tunnel_id==tunnel.tunnel_id and is_list(t.candidates) then
        pub={};for _,c in ipairs(t.candidates) do if is_dict(c) then pub[c.profile]=c end end
      end
    end
  end
  local skip={}
  if is_dict(state) then for _,p in ipairs(M.rejected(state,tunnel.tunnel_id,now)) do skip[p]=true end end
  local live={}
  for _,row in ipairs(rows) do
    local c=pub[row.profile]
    if not (row.current or c==nil or c.alive~=true or c.rejected==true or c.same_host==true or skip[row.profile] or row.switchable==false or c.switchable==false) then
      local copy={};for k,v in pairs(row) do copy[k]=v end
      copy.alive=true;copy.latency_ms=canon.number(c.latency_ms)
      live[#live+1]=copy
    end
  end
  local ranked=M.rank(live)
  local out={};for i=1,math.min(M.WARM_MAX,#ranked) do out[i]=ranked[i] end
  return out
end
-- a12-71 (Nano review M3; Python twin: warm_note): the background check writes server-health.json under the supervisor's control lock (io.lock(fn));
-- no lock in the io (a lab): as before; the lock not obtained in time: the evidence is dropped, the next pace asks again
function M.warm_note(io,tunnel,profile,verdict,now)
  local server_health=require('server_health')
  if io.lock==nil then return pcall(server_health.note_probe,io,tunnel,profile,verdict,now) end
  return pcall(io.lock,function() return server_health.note_probe(io,tunnel,profile,verdict,now) end)
end

function M.warm_job(io,request,now)
  local server_health=require('server_health')
  request=is_dict(request) and request or canon.object()
  local out=canon.object({time=now,probed=canon.array({}),skip=NULL})
  local pair={}
  if is_list(request.pair) then for _,x in ipairs(request.pair) do if type(x)=='string' then pair[x]=true end end end
  local every=(type(request.every)=='number' and request.every>0 and request.every%1==0) and request.every or 240
  local skip=nil
  if request.warm~=true or request.enabled~=true or next(pair)==nil then skip='off'
  elseif is_list(request.failed) and #request.failed>0 then skip='failing'
  elseif not M.wan_ok(io) then skip='wan'
  elseif not M.clock_ok(io) then skip='clock'
  elseif M.account_blocked(io,now)~=nil then skip='account-blocked' end
  local published
  if skip==nil then
    local okp,value=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.RESULT) or 'null') end)
    published=okp and value or nil
    local stamp=is_dict(published) and canon.number(published.time) or nil
    if type(stamp)~='number' or stamp~=stamp or not (now-stamp>=0 and now-stamp<=M.WARM_ROUND_AGE) then skip='no-fresh-round' end
  end
  if skip==nil then
    local parts={}
    for _,config in ipairs({'route_policy','ovpnclient','wireguard'}) do
      local ok,rc,got=pcall(io.exec,{'uci','-q','-X','show',config},M.EXEC_SECONDS)
      if ok and rc==0 and type(got)=='string' then parts[#parts+1]=got..'\n' end
    end
    local uci=M.parse_uci(table.concat(parts))
    local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
    if not okstate or not is_dict(state) then state=canon.object() end
    for _,tunnel in ipairs(M.tunnels(uci)) do
      if pair[tunnel.interface] and tunnel.protocol=='wireguard' then
        if M.budget_full(M.budget_for(io,tunnel.tunnel_id),M.WARM_SPARE) then
          out.probed[#out.probed+1]=canon.object({tunnel_id=tunnel.tunnel_id,skip='budget'})
        else
          local okp,profiles=pcall(io.read,tunnel.profiles)
          if not okp then profiles=nil end
          for _,row in ipairs(M.warm_targets(published,tunnel,M.candidates(tunnel,profiles,uci),state,now)) do
            if not server_health.fresh_ok(io,tunnel.tunnel_id,row.profile,now,every) then
              if not M.wan_ok(io) then break end
              local verdict=M.probe_full(io,tunnel,{group_id=row.group_id,profile_id=row.profile_id},{lock_wait=0})  -- lock_wait 0: busy -> 'wait', never waits
              if verdict=='ok' or ((verdict=='silent' or verdict=='loaded') and M.wan_ok(io) and M.clock_ok(io)) then M.warm_note(io,tunnel,row.profile,verdict,now) end  -- a failure counts like a change's probe
              out.probed[#out.probed+1]=canon.object({tunnel_id=tunnel.tunnel_id,profile=row.profile,verdict=verdict==nil and NULL or verdict})
            end
          end
        end
      end
    end
  end
  if skip~=nil then out.skip=skip end
  pcall(io.write,io.runtime..'/'..M.WARM_STAMP,canon.encode(out))
  return out
end
function M.job(io,request,now)
  request=is_dict(request) and request or canon.object()
  if request.warm_only==true then return M.warm_job(io,request,now) end  -- the background check of the candidates, no round
  local enabled,auto_on=request.enabled==true,request.auto_on==true
  local bayes=enabled and M.model_name(request.model)=='bayes'
  local model=bayes and M.model_read(io) or nil
  local failed={}
  if is_list(request.failed) then for _,x in ipairs(request.failed) do if type(x)=='string' then failed[x]=true end end end
  -- a12-65 (server_pick.job: the meaning): 'measure' = failed lane tunnels measured even with the owner switch off (never a
  -- hand-off, never a reordered profiles file); 'pair' = when given, only these tunnels may get a hand-off
  local extra,any_extra={},false
  if is_list(request.measure) then for _,x in ipairs(request.measure) do if type(x)=='string' then extra[x]=true;any_extra=true end end end
  local pair=nil
  if is_list(request.pair) then pair={};for _,x in ipairs(request.pair) do if type(x)=='string' then pair[x]=true end end end
  local parts={}
  for _,config in ipairs({'route_policy','ovpnclient','wireguard'}) do
    local ok,rc,out=pcall(io.exec,{'uci','-q','-X','show',config},M.EXEC_SECONDS)
    if ok and rc==0 and type(out)=='string' then parts[#parts+1]=out..'\n' end
  end
  local uci=M.parse_uci(table.concat(parts))
  local order=M.route_order(table.concat(parts))
  local lists=M.read_lists(uci,io.read)  -- L2: GL's per-tunnel target lists
  local okstate,state=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.STATE) or '{}') end)
  if not okstate or not is_dict(state) then state=canon.object() end
  local history=is_dict(state.changes) and state.changes or canon.object()
  local last=is_dict(state.last) and state.last or canon.object()
  local device=nil
  if (enabled or any_extra) and io.wan then device=io.wan() end
  local active,active_read=nil,false
  local okprev,previous=pcall(function() return canon.decode(io.read(io.runtime..'/'..M.RESULT) or '{}') end)
  local round_=M.next_round(okprev and previous or nil)  -- R3-07: the probe window of a long list moves every round
  local result=canon.object({time=now,round=round_,enabled=enabled,tunnels=canon.array({})})
  local measured={}  -- lanes step 3: one measurement per server per round (server_pick.py: the same)
  local place=require('server_place')
  local old_rows={}
  if okprev and is_dict(previous) and is_list(previous.tunnels) then
    for _,row in ipairs(previous.tunnels) do if is_dict(row) and type(row.tunnel_id)=='number' then old_rows[row.tunnel_id]=row.candidates end end
  end
  -- a12-70 (TXRX for lanes; server_pick.job): the current server the last round found sending without receiving, per tunnel
  local old_silent={}
  if okprev and is_dict(previous) and is_list(previous.tunnels) then
    for _,row in ipairs(previous.tunnels) do
      if is_dict(row) and type(row.tunnel_id)=='number' and is_dict(row.data_silent) then old_silent[row.tunnel_id]=row.data_silent.profile end
    end
  end
  local bad_ifaces={};for k in pairs(failed) do bad_ifaces[k]=true end;for k in pairs(extra) do bad_ifaces[k]=true end
  local avoid=M.failed_hosts(io,uci,bad_ifaces,old_rows)  -- a12-65: the hosts of the failed tunnels' current servers, any protocol
  -- a12-68 (OVPN-FAST-FIX F3; server_pick.job: the meaning): the other pair tunnel's current host is never a target, and two pair
  -- tunnels on one host are a published risk (pair_risk, PAIR-SAME-HOST)
  local partner_hosts,risk={},nil
  if pair then
    local ph=M.pair_hosts(io,uci,pair,old_rows)
    local names={};for k in pairs(ph) do names[#names+1]=k end;table.sort(names)
    for _,a in ipairs(names) do
      local set={};for _,b in ipairs(names) do if b~=a then for h in pairs(ph[b]) do set[h]=true end end end
      partner_hosts[a]=set
    end
    for i=1,#names do for j=i+1,#names do
      local shared={};for h in pairs(ph[names[i]]) do if ph[names[j]][h] then shared[#shared+1]=h end end
      if #shared>0 and risk==nil then
        table.sort(shared);risk=canon.object({code=M.PAIR_SAME_HOST,interfaces=canon.array({names[i],names[j]}),hosts=canon.array(shared)})
      end
    end end
  end
  local kept={}
  for _,tunnel in ipairs(M.tunnels(uci)) do
    local okp,profiles=pcall(io.read,tunnel.profiles)
    if not okp then profiles=nil end
    local rows=M.candidates(tunnel,profiles,uci)
    place.carry(rows,old_rows[tunnel.tunnel_id])  -- the last round's place until this round's is known
    local current=nil
    for _,row in ipairs(rows) do if row.current then current=row.profile;break end end
    local code,ordered,target=nil,false,nil
    local full=tunnel.interface~=nil and extra[tunnel.interface]==true  -- a12-65: a failed lane tunnel
    -- a12-70: the last round's data-silent current server keeps the tunnel failed and fully measured until it changes
    if current~=nil and old_silent[tunnel.tunnel_id]==current then full=true end
    local silent=false
    local bad=full or (tunnel.interface~=nil and failed[tunnel.interface]==true)  -- P6: its check through the tunnel failed
    -- a12-72e (A5/E7; Python: server_pick.job): for a FAILED tunnel the skip of a failed server lasts the owner's server_first_fresh s (request fresh)
    local hold=(tunnel.interface~=nil and failed[tunnel.interface]==true) and M.hold_of(request.fresh) or nil
    local skip={};for _,p in ipairs(hold==nil and M.rejected(state,tunnel.tunnel_id,now) or M.rejected_walk(state,tunnel.tunnel_id,now,hold)) do skip[p]=true end
    for _,row in ipairs(rows) do if skip[row.profile] then row.rejected=true end end
    M.reject_hosts(rows)  -- a12-69: a rejected server's host is not tried again under another profile
    if bayes and not full then target=M.bayes_round(tunnel,rows,model,io,device,now,round_,bad)
    else
      local window=M.probe_window(rows,round_)
      for index,row in ipairs(rows) do
        if (enabled or full) and window[index] then
          -- lanes step 3: one measurement per server per round (the raw reading is shared, the current-server verdict is per tunnel)
          local m=M.measure(tunnel.protocol,row,io,device,tunnel.interface,now,measured,bad)
          row.alive,row.latency_ms,row.address=m.alive,m.latency_ms,m.address
          -- a12-70 (TXRX; server_pick.job): the current server found dead by the data-plane signal
          if m.data_silent==true and row.current then silent=true end
          if m.data_silent==true and row.current and io.log then pcall(io.log,M.DATA_SILENT..': tunnel '..tostring(tunnel.tunnel_id)..' '..tostring(tunnel.interface)..': '..M.TEXT[M.DATA_SILENT]) end
        else row.alive,row.latency_ms,row.address=nil,nil,nil end
      end
    end
    local ranked=M.rank(rows)
    local best=nil
    for _,row in ipairs(ranked) do if row.alive==true then best=row.profile;break end end
    -- owner 23.11.2026 15:42, setting server_order (server_pick.py: the meaning): with 'list' GL's own list is the walk order and is never re-sorted
    -- by latency; with 'fastest' (default) the sort stays as it was
    if enabled and type(profiles)=='string' and M.order_name(request.server_order)~='list' then
      local planned=M.plan_profiles_order(profiles,current,ranked)
      if planned~=profiles then
        local okw,wrote=pcall(io.write,tunnel.profiles,planned)
        ordered=okw and wrote==true
      end
    end
    local partner=tunnel.interface~=nil and partner_hosts[tunnel.interface] or nil
    if partner then  -- a12-68 (F3): after the measurement (the measured address counts too)
      for _,row in ipairs(rows) do
        if not row.current then for h in pairs(M.hosts_of(row)) do if partner[h] then row.same_host=true end end end
      end
    end
    if not bayes or full then target=M.decide(ranked,avoid) end
    -- server_order 'list': a dead or unknown current server is followed by the next live server of GL's list (decide() above would take the fastest)
    if M.order_name(request.server_order)=='list' then
      local cur_alive=false
      for _,row in ipairs(rows) do if row.current and row.alive==true then cur_alive=true end end
      if not cur_alive then target=M.decide_list(rows,avoid) end
    end
    -- the Bayesian choice too (a12-65, a12-68); a12-71: decide() itself returns a same_host row only as the last reserve
    if target~=nil and (target.rejected==true or (target.same_host==true and bayes and not full)) then target=nil end
    local key=tostring(tunnel.tunnel_id)
    -- a12-71 (owner 23.11.2026; Python twin: job): fail - the channel failed and its current server is not known alive: the change answers a
    -- FAILED server (walk through the list, as GL does), never stopped by the hourly limit or the exhaustion; with the current server alive both stay
    local fail=false
    if tunnel.interface~=nil and failed[tunnel.interface] then
      fail=true
      for _,row in ipairs(rows) do if row.current and row.alive==true then fail=false end end
    end
    if enabled and target~=nil and tunnel.interface~=nil and failed[tunnel.interface] and (pair==nil or pair[tunnel.interface])
       and (fail or M.exhausted(state,tunnel.tunnel_id,now)==nil) then
      if not active_read then
        active_read=true
        active=M.active_of(io,uci,lists)
      end
      local carrying=active==nil or tunnel.mark==nil or tunnel.mark==active
      -- a12-71 (server_pick.job): server_first writes the hand-off of a failed CARRYING pair tunnel too; the supervisor's gate decides
      if request.server_first==true and pair~=nil and pair[tunnel.interface] then carrying=false end
      local left,times=M.changes_left(history,tunnel.tunnel_id,now)
      local plan=M.switch_plan(tunnel,target,enabled,auto_on,carrying,M.vendor_busy(tunnel.tunnel_id,io),left,fail)
      code=plan.code
      if code==nil then
        -- Stage 2: only the Auto supervisor changes a server (inside its lock, without a pair readopt).
        local old=nil
        for _,row in ipairs(rows) do if row.current then old=row;break end end
        local hand=canon.object({time=now,tunnel_id=tunnel.tunnel_id,protocol=tunnel.protocol,interface=tunnel.interface,section=tunnel.section,
          from=n0(current),to=target.profile,group_id=target.group_id,profile_id=target.profile_id,from_ms=old and n0(old.latency_ms) or NULL,
          to_ms=n0(target.latency_ms),from_location=old and old.location or NULL,to_location=target.location})
        -- a12-60: one row per tunnel (read-merge-write): the last failed tunnel never overwrites another one's request
        local okw,wrote=pcall(M.hand_put,io,tunnel.tunnel_id,hand,now)
        code=(okw and wrote==true) and M.REQUESTED or M.FAILED
      end
      if code~=M.REQUESTED then pcall(M.hand_put,io,tunnel.tunnel_id,nil,now) end  -- no request for this tunnel (carrying, limit, ...)
      if M.EVENT_CODES[code] and io.log then pcall(io.log,M.log_line(code,tunnel,nil)) end
    end
    local candidates=canon.array({})
    for i,row in ipairs(rows) do candidates[i]=public_row(row) end
    result.tunnels[#result.tunnels+1]=canon.object({tunnel_id=tunnel.tunnel_id,protocol=tunnel.protocol,interface=n0(tunnel.interface),
      current=n0(current),best=n0(best),ordered=ordered,code=n0(code),last_change=n0(last[key]),candidates=candidates,
      -- lanes discovery (read only): the rule of this tunnel and the GL group name of its servers
      rule=M.with_slot(M.rule_of(type(uci.route_policy)=='table' and uci.route_policy[tunnel.section] or nil,lists),tunnel.section,order),
      provider=n0(M.provider(uci,tunnel.protocol,tunnel.group_id or (rows[1] and rows[1].group_id) or nil))})
    -- a12-65 (D4; Nano X1; server_pick.py: the meaning): this lane tunnel was measured in this round
    if full then result.tunnels[#result.tunnels].measured_at=now end
    -- a12-70: the published data-plane verdict on the current server (lane_dispatch.decide_repair: a failed lane)
    if silent and current~=nil then result.tunnels[#result.tunnels].data_silent=canon.object({profile=current,time=now}) end
    kept[#kept+1]=rows
  end
  if bayes then pcall(function() io.write(io.runtime..'/'..M.MODEL,M.model_text(model,now)) end) end
  -- a12-70 (owner 22.11; server_pick.job): our own sessions per VPN account, the account block while its limit is suspected
  result.accounts=M.with_budget(M.account_sessions(uci,M.tunnels(uci)),request.account_other,request.account_limit)
  local view=M.account_view(state,now)
  if view~=nil then result.account_limit=view end
  if risk~=nil then
    result.pair_risk=risk
    local was=okprev and is_dict(previous) and previous.pair_risk or nil
    if io.log and canon.encode(was or NULL)~=canon.encode(risk) then
      pcall(io.log,M.PAIR_SAME_HOST..': both tunnels of the pair ('..table.concat(risk.interfaces,', ')..') use servers on one host ('
        ..table.concat(risk.hosts,', ')..'): an outage or block of that host takes both channels down at once; the next server change avoids it')
    end
  end
  local first=canon.encode(result)
  pcall(io.write,io.runtime..'/'..M.RESULT,first)
  -- Server display standard (server_place.lua): resolve the hosts, place them (host name, GL location, registry with
  -- the owner switch on), then publish again. After the first write: a slow resolver never delays the round's block.
  pcall(function()
    local all={};for _,rows in ipairs(kept) do for _,row in ipairs(rows) do all[#all+1]=row end end
    place.enrich(all,io,request,now)
    for i,rows in ipairs(kept) do
      local list=canon.array({});for j,row in ipairs(rows) do list[j]=public_row(row) end
      result.tunnels[i].candidates=list
    end
    local second=canon.encode(result)
    if second~=first then io.write(io.runtime..'/'..M.RESULT,second) end
  end)
  return result
end

------------------------------------------------------------------------------------------------------
-- the monitor's side
------------------------------------------------------------------------------------------------------
-- interfaces of channels whose last check failed (not inactive, not skipped by the check limit), sorted
function M.failed_interfaces(profiles)
  local out,seen=canon.array({}),{}
  if type(profiles)~='table' then return out end
  for _,row in ipairs(profiles) do
    if is_dict(row) or (type(row)=='table' and not is_list(row)) then
      local code,iface=row.code,row.interface
      -- a12-61: an idle channel whose failure model already says failed counts too (MT3000 19.11.2026: the idle WireGuard
      -- source had no check code for minutes while its handshake was 0)
      local model=row.failure_model
      local model_failed=(type(model)=='table' and model.failed==true) and not (code=='PROFILE-INACTIVE' or code=='CHECK-LIMIT')
      if (type(code)=='string' and code~='PROFILE-INACTIVE' and code~='CHECK-LIMIT' or model_failed) and type(iface)=='string' and not seen[iface] then
        seen[iface]=true;out[#out+1]=iface
      end
    end
  end
  table.sort(out)
  return out
end

-- a new round is due: never ran, MEASURE_EVERY seconds passed, or a channel failed that was not failed before
-- {failed,retried}: previous_failed without the channels the last round skipped because they still carried the
-- traffic, once RETRY_CARRYING s passed, and at most once per failure (retried; the caller drops a channel from it when
-- the channel recovers). a12-62: any failed channel the last round did not hand off (code other than REQUESTED) counts, not only
-- a carrying one. The round a failure starts often runs before Auto moved the traffic to the reserve (MT3000
-- 02.11.2026, SERVER-PICK-CARRYING and no server change); a channel that keeps carrying is looked at again every RETRY_AGAIN s (a12-61)
function M.carrying_retry(picked,previous_failed,retried,last_start,clock)
  local failed,done={},{}
  for _,x in ipairs(previous_failed or {}) do failed[#failed+1]=x end
  for _,x in ipairs(retried or {}) do done[#done+1]=x end
  if last_start==nil or last_start==NULL or clock-last_start<M.RETRY_CARRYING or type(picked)~='table' or type(picked.tunnels)~='table' then
    return {failed=failed,retried=done}
  end
  local skipped,was,keep={},{},{}
  for _,row in ipairs(picked.tunnels) do if type(row)=='table' and row.code~=M.REQUESTED and type(row.interface)=='string' then skipped[row.interface]=true end end
  for _,x in ipairs(done) do was[x]=true end
  -- a12-61: a channel that keeps carrying is looked at again every RETRY_AGAIN s (the carrying tunnel changes with a Stop/Start or a
  -- switch; the verdict of an old round must never stop the rounds of a failed idle tunnel for good)
  for _,x in ipairs(failed) do
    if skipped[x] and not was[x] then done[#done+1]=x
    elseif skipped[x] and clock-last_start>=M.RETRY_AGAIN then -- a fresh round; x stays in retried
    else keep[#keep+1]=x end
  end
  return {failed=keep,retried=done}
end

function M.due(last_start,previous_failed,failed,clock)
  if last_start==nil or last_start==NULL or clock-last_start>=M.MEASURE_EVERY then return true end
  local before={};for _,x in ipairs(previous_failed or {}) do before[x]=true end
  for _,x in ipairs(failed) do if not before[x] then return true end end
  return false
end

local function stamp_ok(v) local x=canon.number(v);return type(v)~='boolean' and x~=nil and x==x and x~=math.huge and x~=-math.huge end
local function ms_ok(v) if none(v) then return true end;local x=canon.number(v);return type(v)~='boolean' and x~=nil and M.whole_ms(x)==x end
local function line_or_null(v) if type(v)=='string' and line_parts(v) then return v end;return NULL end

-- a last_change record checked field by field: NULL (none yet), false (malformed) or the copy
function M.project_change(change)
  if none(change) then return NULL end
  if not is_dict(change) or not stamp_ok(change.time) then return false end
  local out=canon.object({time=change.time})
  for _,k in ipairs({'from','to'}) do
    local v=change[k]
    if not none(v) and not (type(v)=='string' and line_parts(v)) then return false end
    out[k]=n0(v)
  end
  for _,k in ipairs({'from_ms','to_ms'}) do
    if not ms_ok(change[k]) then return false end
    out[k]=n0(change[k])
  end
  out.from_location=location(change.from_location);out.to_location=location(change.to_location)
  return out
end

-- the checked copy of server-pick.json for the status (both monitors), or nil
function M.project(value)
  if not is_dict(value) or type(value.enabled)~='boolean' or not is_list(value.tunnels) then return nil end
  if not stamp_ok(value.time) or canon.number(value.time)<0 then return nil end
  local tunnels=canon.array({})
  for t=1,math.min(#value.tunnels,M.MAX_TUNNELS) do
    local row=value.tunnels[t]
    if not is_dict(row) or not IFACE[row.protocol] or not is_list(row.candidates) then return nil end
    local list=canon.array({})
    for i=1,math.min(#row.candidates,M.MAX_CANDIDATES) do
      local c=row.candidates[i]
      if not is_dict(c) or not (type(c.profile)=='string' and line_parts(c.profile)) then return nil end
      if not ms_ok(c.latency_ms) or not (none(c.alive) or type(c.alive)=='boolean') then return nil end
      local host=c.endpoint
      list[i]=canon.object({profile=c.profile,location=location(c.location),latency_ms=n0(c.latency_ms),alive=n0(c.alive),
        endpoint=(sized(host,1,253) and string.find(host,'^[%w][%w%.%-]*$')) and host or NULL})
      for key,value in pairs(require('server_place').project_fields(c)) do list[i][key]=value end
      if c.switchable==false then list[i].switchable=false end  -- a12-65
    end
    local change=M.project_change(row.last_change)
    if change==false then return nil end
    local id=row.tunnel_id
    tunnels[t]=canon.object({tunnel_id=(type(id)=='number' and id%1==0) and id or NULL,protocol=row.protocol,
      interface=iface_ok(row.protocol,row.interface) and row.interface or NULL,current=line_or_null(row.current),best=line_or_null(row.best),
      ordered=row.ordered==true,code=M.CODES[row.code] and row.code or NULL,last_change=change,candidates=list,
      rule=M.project_rule(row.rule),provider=provider_ok(row.provider) and row.provider or NULL})
    -- a12-65 (D4): only when the job measured every server of the tunnel
    if stamp_ok(row.measured_at) and canon.number(row.measured_at)>=0 then tunnels[t].measured_at=row.measured_at end
    -- a12-70: TUNNEL-DATA-SILENT on the current server in this round (server_pick.project)
    local silent=row.data_silent
    if is_dict(silent) and type(silent.profile)=='string' and line_parts(silent.profile) and stamp_ok(silent.time) and canon.number(silent.time)>=0 then
      tunnels[t].data_silent=canon.object({profile=silent.profile,time=silent.time})
    end
  end
  local out=canon.object({time=value.time,enabled=value.enabled,tunnels=tunnels})
  -- a12-68 (OVPN-FAST-FIX F3): the pair's two tunnels on one host, shown in the status (only a well-formed row)
  local risk=value.pair_risk
  if is_dict(risk) and risk.code==M.PAIR_SAME_HOST and is_list(risk.interfaces) and #risk.interfaces==2 and is_list(risk.hosts)
     and #risk.hosts>=1 and #risk.hosts<=8 then
    local good=true
    for _,x in ipairs(risk.interfaces) do if not (iface_ok('wireguard',x) or iface_ok('openvpn',x)) then good=false end end
    for _,h in ipairs(risk.hosts) do if not (sized(h,1,253) and string.find(h,'^[%w][%w%.%-:]*$')) then good=false end end
    if good then out.pair_risk=canon.object({code=risk.code,interfaces=canon.array({risk.interfaces[1],risk.interfaces[2]}),hosts=copy(risk.hosts)}) end
  end
  -- a12-70 (server_pick.project): the sessions per account and the suspected account session limit (only well-formed rows)
  if is_list(value.accounts) then
    local good=canon.array({})
    for i=1,math.min(#value.accounts,M.MAX_TUNNELS) do
      local a=value.accounts[i]
      if is_dict(a) and type(a.account)=='string' and #a.account<=41 and string.find(a.account,'^[a-z0-9][a-z0-9 ._()+:?%-]*$') then
        local fine=true
        for _,k in ipairs({'wireguard','openvpn','sessions'}) do local x=a[k];if type(x)~='number' or x%1~=0 or x<0 or x>M.MAX_TUNNELS then fine=false end end
        if fine then
          local row=canon.object({account=a.account,wireguard=a.wireguard,openvpn=a.openvpn,sessions=a.sessions})
          local b=true
          for _,k in ipairs({'other','used','limit'}) do local x=a[k];if type(x)~='number' or x%1~=0 or x<0 or x>M.BUDGET_MAX+M.MAX_TUNNELS then b=false end end
          if b then row.other=a.other;row.used=a.used;row.limit=a.limit end  -- a12-70: the session budget
          good[#good+1]=row
        end
      end
    end
    out.accounts=good
  end
  local limit=value.account_limit
  if is_dict(limit) and limit.code==M.ACCOUNT_LIMIT and stamp_ok(limit.since) and stamp_ok(limit['until']) and is_list(limit.hosts) and #limit.hosts<=8 then
    local good=true
    for _,h in ipairs(limit.hosts) do if not (sized(h,1,253) and string.find(h,'^[%w][%w%.%-:]*$')) then good=false end end
    if good then out.account_limit=canon.object({code=M.ACCOUNT_LIMIT,since=limit.since,['until']=limit['until'],hosts=copy(limit.hosts)}) end
  end
  return out
end

-- history events of a finished round newer than `seen` (one per tunnel with an event code)
function M.events(result,seen,codes)
  codes=codes or M.EVENT_CODES
  local out=canon.array({})
  if not is_dict(result) or not stamp_ok(result.time) then return out end
  if seen~=nil and seen~=NULL and canon.number(result.time)<=canon.number(seen) then return out end
  for _,row in ipairs(is_list(result.tunnels) and result.tunnels or {}) do
    if is_dict(row) and codes[row.code] then
      out[#out+1]=canon.object({time=result.time,code=row.code,tunnel_id=n0(row.tunnel_id)})
    end
  end
  return out
end

------------------------------------------------------------------------------------------------------
-- the router's io (Lua runtime) and the child entry
------------------------------------------------------------------------------------------------------
function M.router_io(runtime)
  local sys=require('sys')
  local okn,nixio=pcall(require,'nixio')
  if not (okn and type(nixio)=='table') then nixio=nil end
  local io_={runtime=runtime or sys.RUNTIME,lock=function(fn) return require('control').lock(fn) end}
  function io_.read(path)
    local f=io.open(path,'rb');if not f then return nil end
    local text=f:read(M.MAX_TEXT);f:close();return text or ''
  end
  -- durable leaves its files 0600; the firmware's own profiles file keeps the usual 0644 (the same as agent.py writes it)
  function io_.write(path,text)
    local ok=pcall(sys.write_atomic,path,text)
    if ok and string.find(path,'^/etc/vpn_profiles%.d/') then sys.exec({'chmod','644',path},{timeout=5}) end
    return ok
  end
  function io_.exec(argv,seconds) return sys.exec(argv,{timeout=seconds}) end
  -- non-blocking connect, then poll for writability within the timeout; SO_ERROR tells the result. Timed with the
  -- microsecond wall clock: sys.clock (/proc/uptime) has 10 ms steps, too coarse for a 20 ms connect.
  function io_.tcp(host,port,timeout,device)
    if not (nixio and nixio.socket and nixio.poll) then return nil end
    local sock=nixio.socket('inet','stream')
    if not sock then return nil end
    local ok,ms=pcall(function()
      if device then assert(sock:setopt('socket','bindtodevice',device)) end
      assert(sock:setblocking(false))
      local started=sys.wall()
      local done,code=sock:connect(host,port)
      if not done then
        local inprogress=(nixio.const and nixio.const.EINPROGRESS) or 115
        if code~=inprogress then return nil end
        local count=nixio.poll({{fd=sock,events=nixio.poll_flags('out')}},math.floor(timeout*1000))
        if type(count)~='number' or count<1 or sock:getopt('socket','error')~=0 then return nil end
      end
      return (sys.wall()-started)*1000
    end)
    pcall(function() sock:close() end)
    return ok and ms or nil
  end
  function io_.alive(pid) return sys.exists('/proc/'..string.format('%d',pid)) end
  -- the uplink that holds the default route: wan, or wwan when the router is a Wi-Fi repeater (MT3000, 02.11.2026)
  function io_.wan()
    local rc,out=sys.exec({'ubus','call','network.interface','dump'},{timeout=5})
    local ok,data=pcall(canon.decode,rc==0 and out or '')
    return M.pick_uplink(ok and is_dict(data) and data.interface or nil)
  end
  function io_.active_mark()
    local kernel=require('kernel')
    local rc,out=sys.exec({'iptables-save','-t','mangle'},{timeout=10})
    if rc~=0 then return nil end
    return M.parse_mark(require('dns_mark').active_from_chains(kernel.parse_mangle(kernel.snapshot(out)),kernel.fields))
  end
  -- a12-60: the marks of every TUNNEL<id>_ROUTE_POLICY jump of ROUTE_POLICY in the kernel's order (first = the live choice)
  function io_.active_marks()
    local kernel=require('kernel')
    local rc,out=sys.exec({'iptables-save','-t','mangle'},{timeout=10})
    if rc~=0 then return nil end
    return M.jump_marks(kernel.parse_mangle(kernel.snapshot(out)),kernel.fields)
  end
  function io_.log(line) sys.exec({'logger','-t','homensai-vpn',line},{timeout=5}) end
  -- the router's resolver (getaddrinfo, the same path as the measurement's ping and connect): IPv4 first, else IPv6
  function io_.resolve(host)
    if not (nixio and nixio.getaddrinfo) then return {} end
    for _,family in ipairs({'inet','inet6'}) do
      local ok,found=pcall(nixio.getaddrinfo,host,family)
      local out,seen={},{}
      if ok and type(found)=='table' then
        for _,item in ipairs(found) do
          local a=type(item)=='table' and item.address or nil
          if type(a)=='string' and not seen[a] then seen[a]=true;out[#out+1]=a end
        end
      end
      if #out>0 then return out end
    end
    return {}
  end
  function io_.clock() return sys.clock() end
  function io_.sleep(seconds) sys.sleep(seconds) end  -- a12-70: the tx/rx window (txrx_state)
  return io_
end

-- `lua server_pick.lua job <runtime>/server-pick-request.json`: one round of the monitor, in a child process
function M.main(argv)
  local sys=require('sys')
  if argv[1]~='job' or argv[2]~=sys.RUNTIME..'/'..M.REQUEST then return 2 end
  local io_=M.router_io(sys.RUNTIME)
  local ok,request=pcall(function() return canon.decode(io_.read(argv[2]) or 'null') end)
  M.job(io_,ok and request or nil,sys.wall())
  return 0
end

if arg and arg[0] and string.find(arg[0],'server_pick%.lua$') and arg[1] then os.exit(M.main(arg)) end

return M
