-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-11 OWN early carry: the volatile kernel pieces that carry the LAN by ONE pair tunnel before GL's route policy exists.
-- Python twin: own_carry.py (byte parity of payload / gl_table / own_tables / gl_ready / chain_present on the shared test cases).
--   ip -4 rule prio 5000 'iif br-lan lookup 5100'; table 5100 = 'default dev <tunnel>' + 'blackhole default metric 65535'
--   (a12-20: never a GL table - GL's rtp2.sh flushes and rebuilds those under the carry; the blackhole keeps the LAN fail-closed
--   when the kernel drops 'default dev <tunnel>' at a tunnel restart, never main/WAN)
--   filter HOMENSAI_CARRY_FWD at the top of FORWARD: br-lan -> tunnel ACCEPT + the conntrack return path
--   nat HOMENSAI_CARRY_NAT at the top of POSTROUTING: -o tunnel MASQUERADE
-- No '!fw3' comment, so fw3 reloads keep them. Never a route via the WAN (only 'dev <tunnel>' routes; the device is the tunnel's l3
-- device, never br-lan), nothing for IPv6 (GL's LAN IPv6 drop stays), nothing on flash: a power cut clears everything.
local M={}
M.LAN='br-lan'
M.PRIO='5000'
M.TABLE='5100'
M.FWD='HOMENSAI_CARRY_FWD'
M.NAT='HOMENSAI_CARRY_NAT'
-- a12-15 A3: LAN DNS through the carried tunnel while the own carry is on (Python: own_carry.DNS / DNS_SERVER)
M.DNS='HOMENSAI_CARRY_DNS'
M.DNS_SERVER='1.1.1.1'
M.RULES_FILE='own-carry.rules'
-- a12-20: our table only, with a fail-closed default; the end-to-end proof of GL's LAN path before the SESSION-GL release, the DNS
-- question bounded so it never holds the carry lock long (Python: own_carry.BLACKHOLE_METRIC / PROOF_DST / PROOF_NAME / DNS_PROOF_SECONDS)
M.BLACKHOLE_METRIC='65535'
M.PROOF_DST='1.1.1.1'
M.PROOF_NAME='one.one.one.one'
M.DNS_PROOF_SECONDS=3
M.EXEC_SECONDS=10  -- a12-41: every other command of exec, as Python's own_carry.execute
M.DNS_POLL_PROOF_SECONDS=1  -- a12-41 (Nano round 10 G2): one polled ask inside the carry lock (pair_own await_gl). Python: same name
-- a12-26 A (plug alpha12-23/-24, 84 boots: LAN DNS lost 18.8 % of the queries on the WireGuard carrier (35-38 % in the evening), 1.2 %
-- on OpenVPN, HTTPS through the same tunnel 0 %: one UDP question to 1.1.1.1, no cache, no retry): while the carry is on, LAN DNS goes
-- to OUR small caching dnsmasq (RAM only: conf + pid under the runtime directory) listening on the LAN address, port DNS_PORT, whose
-- upstreams are bound to the tunnel devices ('server=IP@dev', SO_BINDTODEVICE as dns_dual.lua: never the WAN). The carry's filter
-- chain HOMENSAI_CARRY_IN accepts the redirected port from br-lan. Started before the redirect points to it, restarted when its
-- configuration changes (the carrier moves, the other tunnel comes or goes, a device is re-created: its ifindex is in the file), stopped
-- after the redirect is removed. Fail-safe: no LAN address, no carrier ifindex or a failed start -> the redirect to DNS_SERVER:53 as
-- before and one line OWN-CARRY-DNS-CACHE-FAILED per configuration (not retried by this process until it changes).
-- Python: own_carry.IN / DNS_PORT / DNS_CACHE_* / dns_conf / cache_pid / cache_stop / cache_ensure
M.IN='HOMENSAI_CARRY_IN'
-- a12-48 (H4, stand switch lab.dns_cache_port, read when the module loads): default '5354'. Python: own_carry.DNS_PORT
local lab=require('lab_switch')
M.DNS_PORT=lab.text(lab.get('dns_cache_port'))
-- a12-48 (H4, lab.dns_cache_bin): 'dnsmasq' (default, as before) | 'link' | 'copy' (DNS_CACHE_BIN in dns_dir). Python: same names
M.DNS_CACHE_BIN='hv-dnscache'
M.DNS_CACHE_MODE=lab.get('dns_cache_bin')
M.DNS_CACHE_CONF='carry-dns.conf'
M.DNS_CACHE_SERVERS='carry-dns.servers'  -- a12-41 (d): the other tunnels' upstreams, re-read by SIGHUP (dnsmasq --servers-file)
-- a12-45 (router logread 'cannot read /var/run/homensai-vpn/carry-dns.servers: Permission denied'): dnsmasq drops root before it reads
-- the servers-file and the runtime directory is 0700 root, so the file lives in its own 0755 directory beside it (never a symlink), written
-- 0644 (only 'server=IP@dev' lines). An older directory is put right at the next write; the old file goes with the cache. Python: own_carry.DNS_DIR_*
M.DNS_DIR_SUFFIX='-dns'
M.DNS_CACHE_PID='carry-dns.pid'
M.DNS_CACHE_SIZE='1000'
M.DNS_CACHE_UPSTREAMS={'1.1.1.1','9.9.9.9'}
M.DNS_CACHE_OTHER='1.1.1.1'
M.DNS_CACHE_FAILED='OWN-CARRY-DNS-CACHE-FAILED'
M.DNS_CACHE_WAIT=10  -- x 0.1 s for the instance to appear or to exit
M.DNS_PROBE_NAME='homensai-carry-probe.test'  -- a12-27: answered by the cache itself (address=), no upstream needed
-- a12-33: the answer counter of the cache (filter OUTPUT, udp sport DNS_PORT out of br-lan); GL's dnsmasq pid files. Python: own_carry.OUT
M.OUT='HOMENSAI_CARRY_OUT'
-- a12-49 (plug -45 one-of-each 17.11.2026: a 3-6 s LAN DNS gap in every Auto boot, 2-4 s before GL's dnsmasq SIGTERM, while our DNAT,
-- IN and OUT counters kept growing): GL's dns_mark marks LAN DNS questions and raw 'pre_dns_deal_conn_zone' puts them in conntrack zone
-- 4096/40960, but only the answers of GL's own instances (sport 2153/4153) get that zone; our cache's answer stays in zone 0 and leaves
-- without the reverse NAT. While our DNS divert is in force, LAN udp DNS questions are pinned to zone 0 by the FIRST raw PREROUTING rule
-- (xt_CT: the first CT template wins). Python: own_carry.CTZ / zone_*
M.CTZ='HOMENSAI_CARRY_CTZ'
M.zone_memo=nil  -- the reason of the last refused raw write in this process (one log line per reason)
M.GL_DNSMASQ_RUN='/var/run/dnsmasq'
M.CLK_TCK=100
M.RUNTIME='/var/run/homensai-vpn'
M.PROC='/proc'
M.SYS_NET='/sys/class/net'
M.cache_memo=nil  -- the configuration whose start failed in this process (not retried until it changes)

function M.valid_dev(dev)
  return type(dev)=='string' and #dev>=1 and #dev<=15 and string.match(dev,'^[%w_%.%-]+$')~=nil and dev~=M.LAN
end
local function lines(text)
  local out={}
  if type(text)~='string' then return out end
  for line in string.gmatch(text,'[^\n]+') do out[#out+1]=(string.gsub(line,'%s+$','')) end
  return out
end
local function starts(s,prefix) return string.sub(s,1,#prefix)==prefix end
local function ends(s,suffix) return #s>=#suffix and string.sub(s,-#suffix)==suffix end
local function contains(list,item) for _,v in ipairs(list) do if v==item then return true end end;return false end
-- the GL table that holds 'default ... dev <dev>' (main/local print no numeric table; our own 5100 is excluded), or nil
function M.gl_table(routes,dev)
  if not M.valid_dev(dev) then return nil end
  for _,line in ipairs(lines(routes)) do
    if starts(line,'default ') and string.find(' '..line..' ',' dev '..dev..' ',1,true) then
      local t=string.match(line,' table (%d+)')
      if t~=nil and t~=M.TABLE and tonumber(t)>=1 and tonumber(t)<=32765 then return t end
    end
  end
  return nil
end
function M.own_tables(rules)
  local out={}
  for _,line in ipairs(lines(rules)) do
    local t=string.match(line,'^5000:%s+from all iif br%-lan lookup (%S+)$')
    if t~=nil then out[#out+1]=t end
  end
  return out
end
function M.chain_present(text,chain)
  for _,line in ipairs(lines(text)) do if starts(line,':'..chain..' ') then return true end end
  return false
end
-- a12-30: our jump is the FIRST rule of the hook. Python: _first
local function first_rule(text,hook,chain)
  local head='-A '..hook..' '
  for _,line in ipairs(lines(text)) do
    if starts(line,head) then return line=='-A '..hook..' -j '..chain end
  end
  return false
end
-- a12-30: the first rule of the hook for the log (printable, at most 160 characters) or '-'. Python: _head
local function head_rule(text,hook)
  local head='-A '..hook..' '
  for _,line in ipairs(lines(text)) do
    if starts(line,head) then return (string.gsub(line,'[^ -~]','?')):sub(1,160) end
  end
  return '-'
end
local function jumped(text,hook,chain)
  local want='-A '..hook..' -j '..chain
  for _,line in ipairs(lines(text)) do if line==want then return true end end
  return false
end
-- a12-49: our raw PREROUTING rule (LAN udp DNS questions in conntrack zone 0). Python: own_carry.zone_rule
function M.zone_rule()
  return '-A '..M.CTZ..' -i '..M.LAN..' -p udp -m udp --dport 53 -j CT --zone 0'
end
-- a12-49: ONE iptables-restore --noflush input for the raw table, our jump the FIRST rule of raw PREROUTING. Python: own_carry.zone_payload
function M.zone_payload(raw_text)
  local out={'*raw',':'..M.CTZ..' - [0:0]','-F '..M.CTZ,M.zone_rule()}
  if not jumped(raw_text,'PREROUTING',M.CTZ) then out[#out+1]='-I PREROUTING 1 -j '..M.CTZ
  elseif not first_rule(raw_text,'PREROUTING',M.CTZ) then out[#out+1]='-D PREROUTING -j '..M.CTZ;out[#out+1]='-I PREROUTING 1 -j '..M.CTZ end
  out[#out+1]='COMMIT'
  return table.concat(out,'\n')..'\n'
end
-- iptables-save prints zone 0 as a bare '-j CT' ('--zone 0' is accepted too); any other CT option is not ours. Python: _zone_line
local function zone_line(line)
  if not starts(line,'-A '..M.CTZ..' ') then return false end
  local text=line..' '
  for _,needle in ipairs({' -i '..M.LAN..' ',' -p udp ',' --dport 53 ',' -j CT '}) do
    if not string.find(text,needle,1,true) then return false end
  end
  local _,stop=string.find(text,' -j CT ',1,true)
  local rest={}
  for word in string.gmatch(string.sub(text,stop+1),'%S+') do rest[#rest+1]=word end
  return #rest==0 or (#rest==2 and rest[1]=='--zone' and rest[2]=='0')
end
-- a12-49: our zone-0 rule is in force (the jump FIRST in raw PREROUTING and the rule in our chain). Read-only. Python: zone_placed
function M.zone_placed(raw_text)
  if not first_rule(raw_text,'PREROUTING',M.CTZ) then return false end
  for _,line in ipairs(lines(raw_text)) do if zone_line(line) then return true end end
  return false
end
-- ONE iptables-restore --noflush input (filter + nat): the chains are declared (= flushed) and refilled; the jump only when missing
-- a12-26 A: cache_lan (the LAN address of our running DNS cache) -> the DNS redirect goes to cache_lan:DNS_PORT and HOMENSAI_CARRY_IN
-- accepts that port from br-lan; nil -> DNS_SERVER:53 as before (byte-identical)
local function dns_target(cache_lan)
  if cache_lan~=nil then return cache_lan..':'..M.DNS_PORT end
  return M.DNS_SERVER..':53'
end
-- a12-33: with the cache also HOMENSAI_CARRY_OUT (the answer counter, filter OUTPUT); dns==false (LAN DNS handed to the router's
-- resolver, dns_release) -> no DNS piece at all (the DNS, IN and OUT chains are left as they are). Python: own_carry.payload
-- a12-41 (a): the carrier first, then the other tunnels (valid, distinct) whose DNS questions the cache's chain accepts. Python: own_carry.exempt_devs
-- a12-46: our LAN DNS divert is in force: the jump is the FIRST nat PREROUTING rule and both rules point to the target.
-- Python: own_carry.dns_placed
function M.dns_placed(nat_text,cache_lan)
  if not jumped(nat_text,'PREROUTING',M.DNS) or not first_rule(nat_text,'PREROUTING',M.DNS) then return false end
  local n=lines(nat_text)
  for _,proto in ipairs({'udp','tcp'}) do
    local want={' -i '..M.LAN..' ',' -p '..proto..' ',' --dport 53 ',' --to-destination '..dns_target(cache_lan)..' '}
    local found=false
    for _,line in ipairs(n) do
      if starts(line,'-A '..M.DNS..' ') then
        local all=true
        for _,needle in ipairs(want) do if not string.find(line..' ',needle,1,true) then all=false;break end end
        if all then found=true;break end
      end
    end
    if not found then return false end
  end
  return true
end
-- a12-46 (router -45: the LAN DNS gap was exactly GL's dnsmasq downtime with our cache up): NAT is decided on the first packet of a
-- conntrack entry, so a LAN client that keeps its source port kept GL's REDIRECT entry. Whenever our divert is placed, re-pointed or
-- removed the UDP DNS entries (port 53, any address) are deleted. true when conntrack ran (0 or 1). Python: dns_flows_reset
function M.dns_flows_reset(x,lan)  -- a12-46 (Nano review of -46, X6): every UDP entry to port 53 (our DNAT takes any address); lan unused
  local rc=x({'conntrack','-D','-f','ipv4','-p','udp','--orig-port-dst','53'})
  return rc==0 or rc==1
end
function M.exempt_devs(dev,others)
  local out={dev}
  if type(others)=='table' then
    for _,o in ipairs(others) do if M.valid_dev(o) and not contains(out,o) then out[#out+1]=o end end
  end
  return out
end
function M.payload(dev,filter_text,nat_text,cache_lan,dns,others)
  if dns==nil then dns=true end
  local out={'*filter',':'..M.FWD..' - [0:0]','-F '..M.FWD,
    '-A '..M.FWD..' -i '..M.LAN..' -o '..dev..' -j ACCEPT',
    '-A '..M.FWD..' -i '..dev..' -o '..M.LAN..' -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT'}
  if not jumped(filter_text,'FORWARD',M.FWD) then out[#out+1]='-I FORWARD 1 -j '..M.FWD end
  if cache_lan~=nil and dns then
    out[#out+1]=':'..M.IN..' - [0:0]'
    out[#out+1]='-F '..M.IN
    for _,proto in ipairs({'udp','tcp'}) do out[#out+1]='-A '..M.IN..' -i '..M.LAN..' -p '..proto..' --dport '..M.DNS_PORT..' -j ACCEPT' end
    if not jumped(filter_text,'INPUT',M.IN) then out[#out+1]='-I INPUT 1 -j '..M.IN end
    out[#out+1]=':'..M.OUT..' - [0:0]'
    out[#out+1]='-F '..M.OUT
    out[#out+1]='-A '..M.OUT..' -o '..M.LAN..' -p udp -m udp --sport '..M.DNS_PORT..' -j RETURN'
    -- a12-41 (a): the cache's upstream questions (router-originated, bound to a tunnel device) are accepted at the head of filter OUTPUT
    for _,d in ipairs(M.exempt_devs(dev,others)) do
      for _,proto in ipairs({'udp','tcp'}) do out[#out+1]='-A '..M.OUT..' -o '..d..' -p '..proto..' -m '..proto..' --dport 53 -j ACCEPT' end
    end
    if not jumped(filter_text,'OUTPUT',M.OUT) then out[#out+1]='-I OUTPUT 1 -j '..M.OUT
    elseif not first_rule(filter_text,'OUTPUT',M.OUT) then out[#out+1]='-D OUTPUT -j '..M.OUT;out[#out+1]='-I OUTPUT 1 -j '..M.OUT end  -- a12-41 G1. Python: payload
  end
  out[#out+1]='COMMIT'
  out[#out+1]='*nat'
  out[#out+1]=':'..M.NAT..' - [0:0]'
  out[#out+1]='-F '..M.NAT
  out[#out+1]='-A '..M.NAT..' -o '..dev..' -j MASQUERADE'
  if not jumped(nat_text,'POSTROUTING',M.NAT) then out[#out+1]='-I POSTROUTING 1 -j '..M.NAT end
  if not dns then
    out[#out+1]='COMMIT'
    return table.concat(out,'\n')..'\n'
  end
  out[#out+1]=':'..M.DNS..' - [0:0]'
  out[#out+1]='-F '..M.DNS
  for _,proto in ipairs({'udp','tcp'}) do out[#out+1]='-A '..M.DNS..' -i '..M.LAN..' -p '..proto..' --dport 53 -j DNAT --to-destination '..dns_target(cache_lan) end
  if not jumped(nat_text,'PREROUTING',M.DNS) then out[#out+1]='-I PREROUTING 1 -j '..M.DNS
  elseif not first_rule(nat_text,'PREROUTING',M.DNS) then  -- a12-30: back to the top, atomically
    out[#out+1]='-D PREROUTING -j '..M.DNS
    out[#out+1]='-I PREROUTING 1 -j '..M.DNS
  end
  out[#out+1]='COMMIT'
  return table.concat(out,'\n')..'\n'
end
-- GL's own path for dev: its table has the default, a fwmark rule looks it up, fw3 forwards lan -> the zone of dev and masquerades it
function M.gl_ready(filter_text,nat_text,rules,routes,dev)
  if not M.valid_dev(dev) then return false,'GL-DEVICE' end
  local t=M.gl_table(routes,dev)
  if t==nil then return false,'GL-TABLE' end
  local rule=false
  for _,line in ipairs(lines(rules)) do
    if string.find(line,' fwmark ',1,true) and string.find(line..' ',' lookup '..t..' ',1,true) then rule=true end
  end
  if not rule then return false,'GL-RULE' end
  local filter,zones,forward=lines(filter_text),{},false
  for _,line in ipairs(filter) do
    if starts(line,'-A zone_lan_forward ') then
      local zone=string.match(line,' %-j (zone_[%w_]+_dest_ACCEPT)$')
      if zone then zones[zone]=true end
    end
  end
  for _,line in ipairs(filter) do
    for zone in pairs(zones) do
      if starts(line,'-A '..zone..' -o '..dev..' ') and ends(line,' -j ACCEPT') then forward=true end
    end
  end
  if not forward then return false,'GL-FORWARD' end
  local nat,posts,masq=lines(nat_text),{},false
  for _,line in ipairs(nat) do
    if starts(line,'-A POSTROUTING -o '..dev..' ') then
      local zone=string.match(line,' %-j (zone_[%w_]+_postrouting)$')
      if zone then posts[zone]=true end
    end
  end
  for _,line in ipairs(nat) do
    for zone in pairs(posts) do
      if starts(line,'-A '..zone..' ') and ends(line,' -j MASQUERADE') then masq=true end
    end
  end
  if not masq then return false,'GL-MASQ' end
  return true,nil
end
local function has(list,chain,needles)
  local head='-A '..chain..' '
  for _,line in ipairs(list) do
    if starts(line,head) then
      local all=true
      for _,needle in ipairs(needles) do if not string.find(line..' ',needle,1,true) then all=false;break end end
      if all then return true end
    end
  end
  return false
end
local function routes_dev(table_routes,dev)
  for _,line in ipairs(lines(table_routes)) do
    if starts(line,'default ') and string.find(' '..line..' ',' dev '..dev..' ',1,true) then return true end
  end
  return false
end
-- a12-20: every own piece for dev in place (rule 5000 -> 5100 only, default dev + blackhole default in 5100, FORWARD, MASQUERADE,
-- DNS redirect and their jumps) -> true,nil | false,<first missing piece>. Read-only. a12-26 A: cache_lan given -> the redirect must go
-- to cache_lan:DNS_PORT and HOMENSAI_CARRY_IN must accept that port (OWN-DNS-CACHE). Python: own_carry.intact
function M.intact(dev,filter_text,nat_text,rules,table_routes,cache_lan,dns,others)  -- a12-33: dns==false asks for no DNS piece
  if not M.valid_dev(dev) then return false,'OWN-DEVICE' end
  local tables=M.own_tables(rules)
  if #tables==0 then return false,'OWN-RULE' end
  for _,t in ipairs(tables) do if t~=M.TABLE then return false,'OWN-RULE' end end
  if not routes_dev(table_routes,dev) then return false,'OWN-ROUTE' end
  local hole=false
  for _,line in ipairs(lines(table_routes)) do if starts(line,'blackhole default') then hole=true end end
  if not hole then return false,'OWN-BLACKHOLE' end
  local f=lines(filter_text)
  if not jumped(filter_text,'FORWARD',M.FWD) or not has(f,M.FWD,{' -i '..M.LAN..' ',' -o '..dev..' ',' -j ACCEPT '})
    or not has(f,M.FWD,{' -i '..dev..' ',' -o '..M.LAN..' ',' RELATED,ESTABLISHED ',' -j ACCEPT '}) then return false,'OWN-FORWARD' end
  local n=lines(nat_text)
  if not jumped(nat_text,'POSTROUTING',M.NAT) or not has(n,M.NAT,{' -o '..dev..' ',' -j MASQUERADE '}) then return false,'OWN-NAT' end
  if dns==false then return true,nil end
  if not jumped(nat_text,'PREROUTING',M.DNS) then return false,'OWN-DNS' end
  -- a12-30: a rule of GL ahead of our jump makes the redirect dead while every piece is still present (plug alpha12-28/-29 P3)
  if not first_rule(nat_text,'PREROUTING',M.DNS) then return false,'OWN-DNS-ORDER' end
  for _,proto in ipairs({'udp','tcp'}) do
    if not has(n,M.DNS,{' -i '..M.LAN..' ',' -p '..proto..' ',' --dport 53 ',' --to-destination '..dns_target(cache_lan)..' '}) then return false,'OWN-DNS' end
  end
  if cache_lan~=nil then
    if not jumped(filter_text,'INPUT',M.IN) then return false,'OWN-DNS-CACHE' end
    for _,proto in ipairs({'udp','tcp'}) do
      if not has(f,M.IN,{' -i '..M.LAN..' ',' -p '..proto..' ',' --dport '..M.DNS_PORT..' ',' -j ACCEPT '}) then return false,'OWN-DNS-CACHE' end
    end
    -- a12-33: the answer counter
    if not jumped(filter_text,'OUTPUT',M.OUT) or not has(f,M.OUT,{' -o '..M.LAN..' ',' -p udp ',' --sport '..M.DNS_PORT..' '}) then return false,'OWN-DNS-CACHE' end
    -- a12-45 (Nano round 12 finding 1): our jump must be the FIRST rule of filter OUTPUT (a GL rule ahead defeats the exemption). Python: intact
    if not first_rule(filter_text,'OUTPUT',M.OUT) then return false,'OWN-DNS-CACHE' end
    -- a12-41 (a) / a12-45 (finding 2): the upstream exemption of EVERY up pair tunnel the cache asks through
    for _,d in ipairs(M.exempt_devs(dev,others)) do
      for _,proto in ipairs({'udp','tcp'}) do
        if not has(f,M.OUT,{' -o '..d..' ',' -p '..proto..' ',' --dport 53 ',' -j ACCEPT '}) then return false,'OWN-DNS-CACHE' end
      end
    end
  end
  return true,nil
end
-- the mark of GL's 'fwmark <m>[/<mask>] lookup <table>' rule, or nil. Python: own_carry.gl_mark
function M.gl_mark(rules,t)
  if type(t)~='string' or not string.match(t,'^%d+$') then return nil end
  for _,line in ipairs(lines(rules)) do
    local token=string.match(' '..line..' ',' fwmark (%S+) lookup '..t..' ')
    if token then
      local mark=string.match(token,'^(0x%x+)/0x%x+$') or string.match(token,'^(0x%x+)$')
      if mark then return mark end
    end
  end
  return nil
end
-- 'ip route get' answered a unicast route out of dev. Python: own_carry.route_proof
function M.route_proof(text,dev)
  if not M.valid_dev(dev) then return false end
  local first=lines(text)[1] or ''
  for _,bad in ipairs({'unreachable','blackhole','prohibit','throw'}) do if starts(first,bad) then return false end end
  return string.find(' '..first..' ',' dev '..dev..' ',1,true)~=nil
end
local function octets(a,b,c,d)
  if a==nil then return nil end
  for _,o in ipairs({a,b,c,d}) do if #o>3 or tonumber(o)>255 then return nil end end
  return a..'.'..b..'.'..c..'.'..d
end
-- the first IPv4 address of 'ip -4 -o addr show dev br-lan', or nil. Python: own_carry.lan_address
function M.lan_address(text)
  for _,line in ipairs(lines(text)) do
    local address=octets(string.match(' '..line,' inet (%d+)%.(%d+)%.(%d+)%.(%d+)/'))
    if address~=nil then return address end
  end
  return nil
end
-- busybox nslookup answered: an 'Address' line with an IPv4 after the 'Name:' line; the exit status is not used. Python: own_carry.dns_proof
function M.dns_proof(out)
  local named=false
  for _,line in ipairs(lines(out)) do
    if starts(line,'Name:') then named=true
    elseif named and starts(line,'Address') and octets(string.match(line,'(%d+)%.(%d+)%.(%d+)%.(%d+)'))~=nil then return true end
  end
  return false
end
local function quote(s)
  local q=string.gsub(tostring(s),"'",[['\'']])
  return "'"..q.."'"
end
-- argv -> rc, stdout (stderr dropped); never raises. a12-20: nslookup (the DNS proof) is bounded by DNS_PROOF_SECONDS through
-- busybox 'timeout' when the router has it (Python: subprocess timeout in own_carry.execute). a12-29: in the syntax the capability probe
-- found ('timeout N' or the old busybox 'timeout -t N'); before any probe the old 'command -v timeout' check decides
function M.exec(argv,proof_seconds)
  local parts={}
  for i,a in ipairs(argv) do parts[i]=quote(a) end
  local line=table.concat(parts,' ')
  if argv[1]=='nslookup' then line=require('capabilities').timeout_prefix(proof_seconds or M.DNS_PROOF_SECONDS,M.RUNTIME)..line
  else line=require('capabilities').timeout_prefix(M.EXEC_SECONDS,M.RUNTIME)..line end  -- a12-41 (Nano round 10 twins): as Python's 10 s
  local tjok,tj=pcall(require,'takeover_journal')  -- a12-41: gated observation (stamp nil = off)
  local tj_stamp=nil
  if tjok then local sok,stamp=pcall(tj.t0);if sok then tj_stamp=stamp end end
  local handle=io.popen(line..' 2>/dev/null; echo "__rc=$?"')
  if not handle then return 127,'' end
  local out=handle:read('*a') or ''
  handle:close()
  local rc=tonumber(string.match(out,'__rc=(%d+)%s*$')) or 127
  if tj_stamp then pcall(tj.cmd,argv,rc,tj_stamp) end
  out=string.gsub(out,'__rc=%d+%s*$','')
  return rc,out
end
local function save(x,name)
  local rc,out=x({'iptables-save','-t',name})
  if rc~=0 then return nil end
  return out or ''
end
local function rules_of(x)
  local _,out=x({'ip','-4','rule','show'})
  return out or ''
end
-- a12-26 A: the configuration of our DNS cache, or nil. lan: the LAN address; runtime: its directory; devs: {{dev=,ifindex=},...}, the
-- carrier first (DNS_CACHE_UPSTREAMS through it), then the other up pair tunnels (DNS_CACHE_OTHER through each). Only 'server=IP@dev'
-- upstreams (bound to the tunnel device, never the WAN), no resolv file, no hosts. The ifindex lines make a re-created device a new
-- configuration (a socket bound to the old device is dead). Python: own_carry.dns_conf
local function valid_runtime(runtime)
  return type(runtime)=='string' and #runtime<=96 and string.match(runtime,'^/[%w_%.%-/]+$')~=nil and not string.find(runtime,'..',1,true)
end
-- a12-45: the directory of the servers-file, readable by the dnsmasq that dropped root. Python: own_carry.dns_dir
function M.dns_dir(runtime)
  return (string.gsub(runtime,'/+$',''))..M.DNS_DIR_SUFFIX
end
-- a12-45: dns_dir(runtime) exists as a real directory (not a symlink) with mode 0755 (made or put right; chmod fails on a directory that
-- is not ours). -> its path | nil (the caller treats it as a failed write). Python: own_carry.dns_dir_ready
function M.dns_dir_ready(runtime)
  if not valid_runtime(runtime) then return nil end
  local path=M.dns_dir(runtime)
  local q="'"..path.."'"  -- valid_runtime: [%w_.-/] only
  local ok,a,b=pcall(os.execute,'[ ! -L '..q..' ] && { [ -d '..q..' ] || mkdir -m 0755 '..q..' 2>/dev/null; } && [ -d '..q..' ] && [ ! -L '..q..' ] && chmod 0755 '..q..' 2>/dev/null')
  if ok and (a==0 or a==true) then return path end
  return nil
end
local function valid_ifindex(i) return type(i)=='string' and string.match(i,'^[1-9]%d?%d?%d?%d?%d?%d?$')~=nil end
function M.dns_conf(lan,runtime,devs)
  if type(lan)~='string' or octets(string.match(lan,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$'))~=lan or not valid_runtime(runtime)
    or type(devs)~='table' or #devs==0 then return nil end
  for _,d in ipairs(devs) do if type(d)~='table' or not M.valid_dev(d.dev) or not valid_ifindex(d.ifindex) then return nil end end
  local out={'# HomenS.AI Auto VPN: LAN DNS cache of the own carry (RAM only; removed with the carry)'}
  out[#out+1]='# dev '..devs[1].dev..' ifindex '..devs[1].ifindex
  for _,line in ipairs({'port='..M.DNS_PORT,'listen-address='..lan,'bind-interfaces','no-resolv','no-hosts','cache-size='..M.DNS_CACHE_SIZE,
    'all-servers','pid-file='..runtime..'/'..M.DNS_CACHE_PID,'address=/'..M.DNS_PROBE_NAME..'/127.0.0.1',
    'servers-file='..M.dns_dir(runtime)..'/'..M.DNS_CACHE_SERVERS}) do out[#out+1]=line end
  if lab.get('dns_stale_cache')==true then out[#out+1]='use-stale-cache' end  -- a12-48 H1 (lab.dns_stale_cache, default off)
  for _,ip in ipairs(M.DNS_CACHE_UPSTREAMS) do out[#out+1]='server='..ip..'@'..devs[1].dev end
  return table.concat(out,'\n')..'\n'
end
-- a12-48 (H4): the start command of our cache; 'dnsmasq' = exactly the -47 command. Python: own_carry.cache_start_argv
function M.cache_start_argv(conf,runtime,mode)
  mode=mode or M.DNS_CACHE_MODE
  local bin=M.dns_dir(runtime)..'/'..M.DNS_CACHE_BIN
  if mode=='link' then
    return {'sh','-c','b=$(command -v dnsmasq) && ln -sfn "$b" "$2" && exec "$2" -C "$1" </dev/null >/dev/null 2>&1','sh',conf,bin}
  end
  if mode=='copy' then
    return {'sh','-c','b=$(command -v dnsmasq) && { cmp -s "$b" "$2" || { rm -f "$2" && cp "$b" "$2.tmp" && chmod 0755 "$2.tmp" && '
      ..'mv -f "$2.tmp" "$2"; }; } && exec "$2" -C "$1" </dev/null >/dev/null 2>&1','sh',conf,bin}
  end
  return {'sh','-c','exec dnsmasq -C "$1" </dev/null >/dev/null 2>&1','sh',conf}
end
-- a12-41 (d): the servers-file of our cache: the OTHER up pair tunnels. dnsmasq re-reads it on SIGHUP (no restart = no DNS gap). Python: own_carry.dns_servers
function M.dns_servers(devs)
  local out={'# HomenS.AI Auto VPN: other tunnels of the own carry DNS cache (re-read on SIGHUP)'}
  for i=2,#devs do out[#out+1]='# dev '..devs[i].dev..' ifindex '..devs[i].ifindex end
  for i=2,#devs do out[#out+1]='server='..M.DNS_CACHE_OTHER..'@'..devs[i].dev end
  return table.concat(out,'\n')..'\n'
end
-- a12-41 (d): SIGHUP is enough when the servers-file only gained or lost tunnels (same ifindex for every tunnel in both). Python: own_carry.hot_reloadable
function M.hot_reloadable(old_text,devs)
  if old_text==nil then return false end
  local old={}
  for _,l in ipairs(lines(old_text)) do
    local d,i=string.match(l,'^# dev (%S+) ifindex (%d+)$')
    if d then old[d]=i end
  end
  for i=2,#devs do
    if old[devs[i].dev]~=nil and old[devs[i].dev]~=devs[i].ifindex then return false end
  end
  return true
end
local function write_atomic(path,text,mode)
  local tmp=path..'.tmp'
  local f=io.open(tmp,'wb')
  local wrote=f~=nil and f:write(text)~=nil
  if f then f:close() end
  if wrote and mode~=nil then
    -- a12-45: exactly this mode whatever the umask (path: valid_runtime characters only). Python: _write_atomic(mode)
    local ok,a=pcall(os.execute,"chmod "..mode.." '"..tmp.."' 2>/dev/null")
    wrote=ok and (a==0 or a==true)
  end
  if not wrote or not os.rename(tmp,path) then os.remove(tmp);return false end
  return true
end
local function read_file(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local text=f:read('*a')
  f:close()
  return text
end
local function ifindex(dev)
  if not M.valid_dev(dev) then return nil end
  local text=read_file(M.SYS_NET..'/'..dev..'/ifindex')
  local i=text and string.match(text,'^%s*(%d+)%s*$') or nil
  if valid_ifindex(i) then return i end
  return nil
end
-- the pid of OUR running cache (its pid file, a live process whose command line names our configuration), or nil. Python: own_carry.cache_pid
function M.cache_pid(runtime)
  if not valid_runtime(runtime) then return nil end
  local text=read_file(runtime..'/'..M.DNS_CACHE_PID)
  local pid=text and string.match(text,'^%s*([1-9]%d*)%s*$') or nil
  if pid==nil or #pid>7 then return nil end
  local cmdline=read_file(M.PROC..'/'..pid..'/cmdline')
  if cmdline==nil or not string.find(cmdline,runtime..'/'..M.DNS_CACHE_CONF,1,true) then return nil end
  return pid
end
-- a12-29: the capability map of this system. The real executor probes once per boot (cached in the runtime directory); a test's fake
-- executor never runs a probe command, it reads the cache or gets the a12-28 assumptions. Python: own_carry._caps
function M.caps(x,runtime)
  local c=require('capabilities')
  if x==M.exec then return c.ensure(runtime,x) end
  return c.current(runtime)
end
local function settle(x,runtime,want)
  -- a busybox whose 'sleep 0.1' is not real waits in whole seconds (the same total wait, DNS_CACHE_WAIT x 0.1 s)
  local fine=M.caps(x,runtime).sleep_fractional~=false
  local rounds=M.DNS_CACHE_WAIT
  if not fine then rounds=math.max(1,math.ceil(M.DNS_CACHE_WAIT/10)) end
  for _=1,rounds do
    if (M.cache_pid(runtime)~=nil)==want then return true end
    x({'sleep',fine and '0.1' or '1'})
  end
  return (M.cache_pid(runtime)~=nil)==want
end
M.settle=settle  -- (tests)
-- our cache goes (SIGTERM, bounded wait), then its files. true when no instance of ours is left. Python: own_carry.cache_stop
function M.cache_stop(x,runtime)
  runtime=runtime or M.RUNTIME
  if not valid_runtime(runtime) then return true end
  local pid=M.cache_pid(runtime)
  if pid~=nil then
    x({'kill',pid})
    settle(x,runtime,false)
  end
  local gone=M.cache_pid(runtime)==nil
  if gone then
    os.remove(runtime..'/'..M.DNS_CACHE_CONF)
    os.remove(runtime..'/'..M.DNS_CACHE_PID)
    os.remove(M.dns_dir(runtime)..'/'..M.DNS_CACHE_SERVERS)
    os.remove(runtime..'/'..M.DNS_CACHE_SERVERS)  -- a12-45: the unreadable place of a12-41..44
    if M.DNS_CACHE_MODE~='dnsmasq' then os.remove(M.dns_dir(runtime)..'/'..M.DNS_CACHE_BIN) end  -- a12-48 H4
  end
  return gone
end
-- a12-27 finding 5: the DNS redirect back to DNS_SERVER:53 in ONE atomic iptables-restore (only when our DNS chain exists), so LAN DNS never
-- meets a closed :DNS_PORT while the serving instance is replaced. True when done or nothing to do. Python: own_carry._dns_fallback
local function dns_fallback(x,runtime)
  local _,nat=x({'iptables-save','-t','nat'})
  if not M.chain_present(nat,M.DNS) then return true end
  local lines={'*nat',':'..M.DNS..' - [0:0]','-F '..M.DNS}
  for _,proto in ipairs({'udp','tcp'}) do lines[#lines+1]='-A '..M.DNS..' -i '..M.LAN..' -p '..proto..' --dport 53 -j DNAT --to-destination '..dns_target(nil) end
  lines[#lines+1]='COMMIT'
  local path=tostring(runtime or '/tmp')..'/'..M.RULES_FILE
  local f=io.open(path,'w')
  if not f then return false end
  local wrote=f:write(table.concat(lines,'\n')..'\n')~=nil
  f:close()
  local rc=wrote and x({'iptables-restore','-w','--noflush',path}) or 1
  os.remove(path)
  return rc==0
end
-- our cache runs with the configuration for dev (+ the other up tunnels): kept when it already does, else (re)started. -> the LAN
-- address it listens on | nil (fail-safe: the caller redirects to DNS_SERVER:53; one OWN-CARRY-DNS-CACHE-FAILED line per configuration).
-- Python: own_carry.cache_ensure
function M.cache_ensure(dev,x,runtime,others)
  if not valid_runtime(runtime) or not M.valid_dev(dev) then return nil end
  local arc,addr=x({'ip','-4','-o','addr','show','dev',M.LAN})
  local lan=nil
  if arc==0 then lan=M.lan_address(addr) end
  local devs,seen={},{[dev]=true}
  local own=ifindex(dev)
  if own~=nil then devs[1]={dev=dev,ifindex=own} end
  if own~=nil and type(others)=='table' then
    for _,o in ipairs(others) do
      local i=nil
      if type(o)=='string' and not seen[o] then i=ifindex(o) end
      if i~=nil then seen[o]=true;devs[#devs+1]={dev=o,ifindex=i} end
    end
  end
  local text=nil
  if lan~=nil and own~=nil then text=M.dns_conf(lan,runtime,devs) end
  local servers=nil
  if text~=nil then servers=M.dns_servers(devs) end
  local key=text~=nil and (text..servers) or ('none '..dev..' '..tostring(lan))
  local conf=runtime..'/'..M.DNS_CACHE_CONF
  local sfile=M.dns_dir(runtime)..'/'..M.DNS_CACHE_SERVERS  -- a12-45: readable by the dnsmasq that dropped root
  if text~=nil and read_file(conf)==text and M.cache_pid(runtime)~=nil then
    local have=read_file(sfile)
    if have==servers then return lan end
    -- a12-41 (d): only the other tunnels changed: the servers-file is replaced atomically and dnsmasq re-reads it on SIGHUP (no restart, no DNS gap)
    if M.hot_reloadable(have,devs) and M.dns_dir_ready(runtime)~=nil and write_atomic(sfile,servers,'0644') then
      local tjok,tj=pcall(require,'takeover_journal')
      if tjok then pcall(tj.event,'dns',{step='cache_hup',others=#devs-1}) end
      local pid=M.cache_pid(runtime)  -- a12-41 (Nano round 10 G1): no HUP of a vanished instance; Python reads it once before
      if pid~=nil and x({'kill','-HUP',tostring(pid)})==0 then return lan end
    end
  end
  if M.cache_memo==key then return nil end
  local why
  local probe_argv=nil
  if lan~=nil then probe_argv=require('capabilities').nslookup_argv(M.caps(x,runtime),M.DNS_PORT,M.DNS_PROBE_NAME,lan) end
  if text==nil then
    if lan==nil then why='no LAN address' else why='no ifindex of '..dev end
  elseif probe_argv==nil then
    why='nslookup-port-unsupported'  -- a12-29: this busybox takes neither -p nor SERVER:PORT: no way to prove the cache
  elseif M.cache_pid(runtime)~=nil and not dns_fallback(x,runtime) then
    why='dns-fallback'  -- a12-41 (Nano round 9, P3 dns-fallback-unchecked): never kill the instance the redirect still points to. Python: cache_ensure
  else
    M.cache_stop(x,runtime)
    if not (M.dns_dir_ready(runtime)~=nil and write_atomic(sfile,servers,'0644') and write_atomic(conf,text)) then
      why='write'
    else
      local rc=x(M.cache_start_argv(conf,runtime))  -- a12-48 H4: exactly the -47 command by default
      if rc==0 and settle(x,runtime,true) then
        -- a12-27 finding 4: serviceable = it answers ONE question (its own address= line) on <lan>:DNS_PORT
        -- a12-28: the MT3000 busybox nslookup rejects SERVER:PORT ('Invalid NS server address'); its port option is -p N
        -- a12-29: the form comes from the capability map (-p preferred, SERVER:PORT only when that is the only one)
        local _,answer=x(probe_argv)
        if M.dns_proof(answer) then M.cache_memo=nil;return lan end
        why='probe failed'
      else
        why='start rc '..tostring(rc)
      end
      M.cache_stop(x,runtime)
    end
  end
  M.cache_memo=key
  x({'logger','-t','homensai-vpn',M.DNS_CACHE_FAILED..': '..why..'; LAN DNS to '..M.DNS_SERVER..' through '..dev})
  return nil
end
-- install (or move to dev). a12-20: ALWAYS through our table 5100 (default dev + the fail-closed blackhole default), never a GL
-- table. Read first: an intact carry writes nothing (pair_own calls it at every check as the repair). Chains first, then the routes,
-- then the rule; an old rule goes only after the new one exists. A repair of the carry on dev (not a first install, not a move) logs
-- 'OWN-CARRY-REWRITTEN: <first missing piece> on <dev>'. a12-26 A: cache (a table {others={devices}}, from the backend) -> our DNS
-- cache is made to run first (cache_ensure) and the redirect points to it; nil or a failed cache -> DNS_SERVER:53 as before.
-- Python: own_carry.install. -> table | nil,code
-- a12-33: dns==false (LAN DNS handed to the router's resolver by dns_release): neither the cache nor any DNS piece is made or asked for
local function zone_refused(x,why,dev)
  if M.zone_memo~=why then
    x({'logger','-t','homensai-vpn','OWN-CARRY-IPTABLES: raw DNS zone piece not placed ('..why..') on '..tostring(dev)..'; LAN DNS of the carry as before'})
  end
  M.zone_memo=why
  return false
end
-- a12-49: our zone-0 rule is in force (read first: nothing written when it is); a repair logs OWN-CARRY-REWRITTEN: OWN-DNS-ZONE.
-- true when placed. Never raises. Python: own_carry.zone_ensure
function M.zone_ensure(x,runtime,dev)
  local ok,res=pcall(function()
    local raw_text=save(x,'raw')
    if raw_text==nil then return zone_refused(x,'read',dev) end
    if M.zone_placed(raw_text) then return true end
    local repair=M.chain_present(raw_text,M.CTZ)
    local path=tostring(runtime or '/tmp')..'/'..M.RULES_FILE..'.raw'
    local handle=io.open(path,'w')
    if not handle then return zone_refused(x,'write',dev) end
    handle:write(M.zone_payload(raw_text))
    handle:close()
    local rc=x({'iptables-restore','-w','--noflush',path})
    os.remove(path)
    if rc~=0 then return zone_refused(x,'iptables-restore rc '..tostring(rc),dev) end
    local after=save(x,'raw')
    if after==nil or not M.zone_placed(after) then return zone_refused(x,'unverified',dev) end
    M.zone_memo=nil
    if repair then x({'logger','-t','homensai-vpn','OWN-CARRY-REWRITTEN: OWN-DNS-ZONE on '..tostring(dev)}) end
    return true
  end)
  return ok and res==true
end
-- a12-49: our raw jump and chain go. Never raises. Python: own_carry.zone_clear
function M.zone_clear(x)
  pcall(function()
    for _=1,4 do
      if x({'iptables','-w','5','-t','raw','-D','PREROUTING','-j',M.CTZ})~=0 then break end
    end
    x({'iptables','-w','5','-t','raw','-F',M.CTZ})
    x({'iptables','-w','5','-t','raw','-X',M.CTZ})
  end)
end
-- a12-49 (Nano review of -49, D1): a failed install leaves no pin without the divert (our DNS jump gone -> the pin would split GL's
-- REDIRECT from its zoned answers). Never raises. Python: own_carry._unpin_undiverted
local function unpin_undiverted(x,dns)
  if not dns then return end
  pcall(function()
    local nat_text=save(x,'nat')
    if nat_text==nil or not jumped(nat_text,'PREROUTING',M.DNS) then M.zone_clear(x) end
  end)
end
function M.install(dev,x,runtime,cache,dns)
  if not M.valid_dev(dev) then return nil,'OWN-CARRY-DEVICE' end
  if dns==nil then dns=true end
  local cache_lan=nil
  if type(cache)=='table' and dns then cache_lan=M.cache_ensure(dev,x,runtime,cache.others) end
  -- a12-49: the zone-0 pin goes in before (and stays with) the DNS divert; after the hand-over a left-over pin goes. Python: install
  if dns then M.zone_ensure(x,runtime,dev)
  elseif M.chain_present(save(x,'raw') or '',M.CTZ) then
    M.zone_clear(x)
    -- a12-49 (Nano review D4): a pin that survives its removal splits GL's own DNS - one line, the next pass tries again
    if M.chain_present(save(x,'raw') or '',M.CTZ) then zone_refused(x,'removal',dev) end
  end
  local filter_text,nat_text=save(x,'filter'),save(x,'nat')
  if filter_text==nil or nat_text==nil then unpin_undiverted(x,dns);return nil,'OWN-CARRY-READ' end
  local rules=rules_of(x)
  local trc,troutes=x({'ip','-4','route','show','table',M.TABLE})
  if trc~=0 then troutes='' end
  troutes=troutes or ''
  local others=type(cache)=='table' and cache.others or nil
  local whole,why=M.intact(dev,filter_text,nat_text,rules,troutes,cache_lan,dns,others)
  if whole then return M.TABLE,nil end
  local placed=dns and M.dns_placed(nat_text,cache_lan)
  local have=M.own_tables(rules)
  local repair=contains(have,M.TABLE) and (routes_dev(troutes,dev) or has(lines(nat_text),M.NAT,{' -o '..dev..' ',' -j MASQUERADE '}))
  local path=tostring(runtime or '/tmp')..'/'..M.RULES_FILE
  local handle=io.open(path,'w')
  if not handle then unpin_undiverted(x,dns);return nil,'OWN-CARRY-WRITE' end
  handle:write(M.payload(dev,filter_text,nat_text,cache_lan,dns,others))
  handle:close()
  local rc=x({'iptables-restore','-w','--noflush',path})
  os.remove(path)
  if rc~=0 then unpin_undiverted(x,dns);return nil,'OWN-CARRY-IPTABLES' end
  if x({'ip','-4','route','replace','default','dev',dev,'table',M.TABLE})~=0 then return nil,'OWN-CARRY-ROUTE' end
  if x({'ip','-4','route','replace','blackhole','default','metric',M.BLACKHOLE_METRIC,'table',M.TABLE})~=0 then return nil,'OWN-CARRY-ROUTE' end
  if not contains(have,M.TABLE) and x({'ip','-4','rule','add','prio',M.PRIO,'iif',M.LAN,'lookup',M.TABLE})~=0 then return nil,'OWN-CARRY-RULE' end
  for _,old in ipairs(have) do
    if old~=M.TABLE then x({'ip','-4','rule','del','prio',M.PRIO,'iif',M.LAN,'lookup',old}) end
  end
  if not contains(M.own_tables(rules_of(x)),M.TABLE) then return nil,'OWN-CARRY-UNVERIFIED' end
  if dns and not placed then pcall(M.dns_flows_reset,x,cache_lan) end  -- a12-46: placed / put back first / re-pointed
  if repair then
    x({'logger','-t','homensai-vpn','OWN-CARRY-REWRITTEN: '..tostring(why)..' on '..dev})
    if why=='OWN-DNS-ORDER' then x({'logger','-t','homensai-vpn','OWN-CARRY-DNS-AHEAD: first nat PREROUTING rule was: '..head_rule(nat_text,'PREROUTING')}) end
  end
  return M.TABLE,nil
end
-- every piece goes: the rule first (the LAN falls to GL's path / GL's blackhole 9920, never the WAN), then jumps, chains, table 5100.
-- a12-26 A: the DNS redirect before HOMENSAI_CARRY_IN, our DNS cache (runtime, default RUNTIME) only after both
function M.remove(x,runtime)
  for _,t in ipairs(M.own_tables(rules_of(x))) do x({'ip','-4','rule','del','prio',M.PRIO,'iif',M.LAN,'lookup',t}) end
  for _,spec in ipairs({{'filter',M.FWD,'FORWARD'},{'nat',M.NAT,'POSTROUTING'},{'nat',M.DNS,'PREROUTING'},{'raw',M.CTZ,'PREROUTING'},
      {'filter',M.IN,'INPUT'},{'filter',M.OUT,'OUTPUT'}}) do
    for _=1,4 do
      if x({'iptables','-w','5','-t',spec[1],'-D',spec[3],'-j',spec[2]})~=0 then break end
    end
    x({'iptables','-w','5','-t',spec[1],'-F',spec[2]})
    x({'iptables','-w','5','-t',spec[1],'-X',spec[2]})
  end
  x({'ip','-4','route','flush','table',M.TABLE})
  pcall(M.dns_flows_reset,x)  -- a12-46: before the cache stops
  M.cache_stop(x,runtime)
  M.cache_memo=nil
  M.zone_memo=nil  -- a12-49 (Nano review D3): a new carry logs its own refusals. Python: remove
  return M.present(x,runtime)==false
end
function M.present(x,runtime)
  if #M.own_tables(rules_of(x))>0 then return true end
  local _,f=x({'iptables-save','-t','filter'})
  local _,n=x({'iptables-save','-t','nat'})
  if M.chain_present(f,M.FWD) or M.chain_present(n,M.NAT) or M.chain_present(n,M.DNS) or M.chain_present(f,M.IN)
    or M.chain_present(f,M.OUT) then return true end
  local _,r=x({'iptables-save','-t','raw'})
  if M.chain_present(r,M.CTZ) then return true end  -- a12-49
  runtime=runtime or M.RUNTIME
  return valid_runtime(runtime) and (M.cache_pid(runtime)~=nil or read_file(runtime..'/'..M.DNS_CACHE_CONF)~=nil)
end
-- a12-33: the packet counters of `iptables-save -c`: {dnat=LAN udp questions redirected to our cache, answers=answers of the cache to
-- the LAN (HOMENSAI_CARRY_OUT)} or nil when either rule is missing. Read-only. Python: own_carry.dns_counters
function M.dns_counters(nat_text,filter_text)
  local found,count={},0
  local specs={{nat_text,'dnat',M.DNS,{' -i '..M.LAN..' ',' -p udp ',' --dport 53 ',':'..M.DNS_PORT..' '}},
    {filter_text,'answers',M.OUT,{' -o '..M.LAN..' ',' -p udp ',' --sport '..M.DNS_PORT..' '}}}
  for _,spec in ipairs(specs) do
    for _,line in ipairs(lines(spec[1])) do
      local packets,rule=string.match(line,'^%[(%d+):%d+%] (%-A .*)$')
      if packets and starts(rule,'-A '..spec[3]..' ') then
        local all=true
        for _,needle in ipairs(spec[4]) do if not string.find(rule..' ',needle,1,true) then all=false end end
        if all then found[spec[2]]=tonumber(packets);count=count+1;break end
      end
    end
  end
  if count==2 then return found end
  return nil
end
-- a12-33: (questions, answers) when the cache stalled between two samples {t,dnat,answers}: at least span s apart, at least `least` new
-- LAN questions and NOT ONE answer; else nil. A counter that went back is no evidence. Python: own_carry.dns_stalled
function M.dns_stalled(before,after,span,least)
  if type(before)~='table' or type(after)~='table' then return nil end
  local function n(v) return type(v)=='number' and v or (type(v)=='table' and tonumber(v.value)) or nil end
  local t0,t1,q0,q1,a0,a1=n(before.t),n(after.t),n(before.dnat),n(after.dnat),n(before.answers),n(after.answers)
  if not (t0 and t1 and q0 and q1 and a0 and a1) then return nil end
  local dt,dq,da=t1-t0,q1-q0,a1-a0
  if dt<span or dq<0 or da<0 then return nil end
  if dq>=least and da==0 then return dq,da end
  return nil
end
-- a12-33: the uptime (s) of the NEWEST start among GL's dnsmasq instances (pid files <run_dir>/dnsmasq.*.pid, field 22 of
-- /proc/<pid>/stat in CLK_TCK), or nil. Read-only. Python: own_carry.gl_dns_started
function M.gl_dns_started(run_dir,proc)
  run_dir=run_dir or M.GL_DNSMASQ_RUN;proc=proc or M.PROC
  local names={}
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.dir then
    local dok,iter=pcall(nfs.dir,run_dir)
    if dok and iter then for name in iter do names[#names+1]=name end end
  else
    if not string.match(run_dir,'^/[A-Za-z0-9_./-]+$') then return nil end
    local h=io.popen("ls -1A '"..run_dir.."' 2>/dev/null")
    if h then for name in h:lines() do names[#names+1]=name end;h:close() end
  end
  table.sort(names)
  local newest=nil
  for _,name in ipairs(names) do
    if string.match(name,'^dnsmasq%.[A-Za-z0-9_.%-]+%.pid$') then
      local text=read_file(run_dir..'/'..name)
      local pid=text and string.match(text,'^%s*([1-9]%d?%d?%d?%d?%d?%d?)%s*$') or nil
      local stat=pid and read_file(proc..'/'..pid..'/stat') or nil
      local close=stat and string.find(stat,'%)[^%)]*$') or nil
      if close then
        local fields={}
        for f in string.gmatch(string.sub(stat,close+2),'%S+') do fields[#fields+1]=f end
        if #fields>=20 and string.match(fields[20],'^%d+$') then
          local started=tonumber(fields[20])/M.CLK_TCK
          if newest==nil or started>newest then newest=started end
        end
      end
    end
  end
  return newest
end
-- a12-48 (H3, lab.dns_handback): how many of GL's dnsmasq instances run now (pid files whose process exists), or nil when the directory
-- cannot be listed. Read-only. Python: own_carry.gl_dns_live
function M.gl_dns_live(run_dir,proc)
  run_dir=run_dir or M.GL_DNSMASQ_RUN;proc=proc or M.PROC
  local names={}
  local listed=false
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.dir then
    local dok,iter=pcall(nfs.dir,run_dir)
    if dok and iter then listed=true;for name in iter do names[#names+1]=name end end
  else
    if not string.match(run_dir,'^/[A-Za-z0-9_./-]+$') then return nil end
    local h=io.popen("ls -1A '"..run_dir.."' 2>/dev/null && echo .listed")
    if h then for name in h:lines() do if name=='.listed' then listed=true else names[#names+1]=name end end;h:close() end
  end
  if not listed then return nil end
  table.sort(names)
  local live=0
  for _,name in ipairs(names) do
    if string.match(name,'^dnsmasq%.[A-Za-z0-9_.%-]+%.pid$') then
      local text=read_file(run_dir..'/'..name)
      local pid=text and string.match(text,'^%s*([1-9]%d?%d?%d?%d?%d?%d?)%s*$') or nil
      local stat=pid and read_file(proc..'/'..pid..'/stat') or nil
      if stat and string.find(stat,')',1,true) then live=live+1 end
    end
  end
  return live
end
-- a12-33: the router's LAN resolver (GL's dnsmasq) answers PROOF_NAME, bounded. Python: own_carry.gl_dns_proof
function M.gl_dns_proof(x)
  local arc,addr=x({'ip','-4','-o','addr','show','dev',M.LAN})
  local lan=nil
  if arc==0 then lan=M.lan_address(addr) end
  if lan==nil then return false end
  local _,answer=x({'nslookup',M.PROOF_NAME,lan})
  return M.dns_proof(answer)==true
end
-- a12-33: LAN DNS handed to the router's resolver while the carry itself stays: the redirect first (LAN DNS falls to GL's dispatcher),
-- then the accept and the answer counter, then the cache. true when no DNS piece of ours is left. Python: own_carry.dns_release
function M.dns_release(x,runtime)
  -- a12-49: the zone-0 pin goes right after the redirect (GL's REDIRECT to its instance needs GL's zone). Python: dns_release
  for _,spec in ipairs({{'nat',M.DNS,'PREROUTING'},{'raw',M.CTZ,'PREROUTING'},{'filter',M.IN,'INPUT'},{'filter',M.OUT,'OUTPUT'}}) do
    for _=1,4 do
      if x({'iptables','-w','5','-t',spec[1],'-D',spec[3],'-j',spec[2]})~=0 then break end
    end
    x({'iptables','-w','5','-t',spec[1],'-F',spec[2]})
    x({'iptables','-w','5','-t',spec[1],'-X',spec[2]})
  end
  pcall(M.dns_flows_reset,x)  -- a12-46: the LAN's entries follow the router's resolver at once
  M.cache_stop(x,runtime)
  M.cache_memo=nil
  M.zone_memo=nil  -- a12-49 (Nano review D3). Python: dns_release
  local _,n=x({'iptables-save','-t','nat'})
  local _,f=x({'iptables-save','-t','filter'})
  local _,r=x({'iptables-save','-t','raw'})
  return not (M.chain_present(n,M.DNS) or M.chain_present(f,M.IN) or M.chain_present(f,M.OUT) or M.chain_present(r,M.CTZ))
end
-- a12-33: a stalled cache with no proven router resolver: LAN DNS to DNS_SERVER:53 through the carrier, then our cache goes.
-- Python: own_carry.dns_server
function M.dns_server(x,runtime)
  if not dns_fallback(x,runtime) then return false end
  pcall(M.dns_flows_reset,x)  -- a12-46: re-pointed to DNS_SERVER before the cache stops
  M.cache_stop(x,runtime)
  return true
end
-- a12-20: GL's path for dev proven for the LAN, not only present: gl_ready + a packet with GL's mark routed out of dev + the
-- router's LAN resolver answering (bounded). Our rule 5000 / DNS redirect match only LAN packets. Python: own_carry.ready
function M.ready(dev,x)
  local _,f=x({'iptables-save','-t','filter'})
  local _,n=x({'iptables-save','-t','nat'})
  local rules=rules_of(x)
  local _,routes=x({'ip','-4','route','show','table','all'})
  local ok,code=M.gl_ready(f,n,rules,routes,dev)
  if not ok then return ok,code end
  local mark=M.gl_mark(rules,M.gl_table(routes,dev))
  if mark==nil then return false,'GL-MARK' end
  local grc,got=x({'ip','-4','route','get',M.PROOF_DST,'mark',mark})
  if grc~=0 or not M.route_proof(got,dev) then return false,'GL-ROUTE' end
  local arc,addr=x({'ip','-4','-o','addr','show','dev',M.LAN})
  local lan=nil
  if arc==0 then lan=M.lan_address(addr) end
  if lan==nil then return false,'GL-LAN' end
  local _,answer=x({'nslookup',M.PROOF_NAME,lan})
  if not M.dns_proof(answer) then return false,'GL-DNS' end
  return true,nil
end
return M
