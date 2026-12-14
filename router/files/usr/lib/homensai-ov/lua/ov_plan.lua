-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module: desired state -> EXACT command plan (argv lists; nothing is executed here). Python twin: py/ov_plan.py
-- (the reference: read its header for the step order and the lessons behind it; same steps, same argv, same texts).
--   M.build(desired,observed) -> {code,steps,texts}      M.after(desired) -> observed record after a full apply
--   M.check_secrets(plan,secrets) -> nil | 'VPN-OWN-019'
--   M.gl_backup(network_sections,links,up)  M.gl_off_steps(backup)  M.gl_restore_steps(backup,observed)
local codes=require('ov_codes')
local S=require('ov_stops')
local I=require('ov_import')
local K=require('ov_kernel')
local Lanes=require('ov_lanes')
local M={}

M.NFT_TABLE='homensai_ov'
M.HANDSHAKE_WAIT=S.val('handshake_wait')  -- stage A (T2/R2): the fast window; the dead verdict needs DEAD_WAIT s (see py/ov_plan)
M.DEAD_WAIT=S.val('dead_wait')
M.KEEPALIVE_PROOF=25
M.RT_PROTO='199'
M.MARK_MASK='0x00ff0000'
M.GL_ROUTE_WAIT=S.val('restore_rollback')  -- a12-72e FIX: the hard deadline for ONE GL client up (was 30 s for every client; see py/ov_plan.GL_ROUTE_WAIT)
M.GL_ROUTE_ALL=S.val('gl_route_all')  -- every client up = ready at once; after this one client that was up at the copy is enough (VPN-OWN-162)
M.BLACKHOLE_METRIC='65535'
M.LANE_KEEP_MASK='0xff00ffff'

local function C(key) return codes.code(key) end
local function contains(list,v) for _,x in ipairs(list or {}) do if x==v then return true end end;return false end
local function cat(a,b) local o={};for _,x in ipairs(a) do o[#o+1]=x end;for _,x in ipairs(b) do o[#o+1]=x end;return o end
local function q(name) return '"'..name..'"' end
local function devset(owned) local o={};for i,d in ipairs(owned) do o[i]=q(d) end;return '{ '..table.concat(o,', ')..' }' end

-- stage A: candidate endpoints (T3) and tunnel addresses with their devices (anti-spoof R9/№12) - see py/ov_plan._ext
function M.ext(peers,links)
  local hosts,seen,spoof,ips={},{},{},{}
  for _,p in ipairs(peers or {}) do
    if I.ipv4(p.host)~=nil and type(p.port)=='number' then
      local k=p.host..':'..p.port
      if not seen[k] then seen[k]=true;hosts[#hosts+1]={p.host,p.port} end
    end
  end
  table.sort(hosts,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end;return a[2]<b[2] end)
  for _,l in ipairs(links or {}) do
    for _,a in ipairs(l.address or {}) do
      local ip=string.match(a,'^([^/]+)')
      if ip and I.ipv4(ip)~=nil then
        if spoof[ip]==nil then spoof[ip]={};ips[#ips+1]=ip end
        if not contains(spoof[ip],l.dev) then spoof[ip][#spoof[ip]+1]=l.dev end
      end
    end
  end
  table.sort(ips)
  local sp={}
  for i,ip in ipairs(ips) do table.sort(spoof[ip]);sp[i]={ip,spoof[ip]} end
  return {hosts=hosts,spoof=sp}
end

-- a72c B7: the firewall backend (python twin: the block "the firewall backend" of py/ov_plan). GL 4.11.0 has nft WITHOUT nat chains and
-- fib: the CANONICAL text stays the identity of the state; under the iptables backend fw_nft_text(text) is the nft side (no nat
-- chains, fib replaced), ipt_text(text) the nat part (own chains HV_OV_POST / HV_OV_DNS), IPT_HOOKS / IPT_REMOVE the jumps.
M.IPT_DNS='HV_OV_DNS'
M.IPT_POST='HV_OV_POST'
-- a72d O1/O2 (py twin: the comment above IPT_FWD): HV_OV_FWD (filter FORWARD) accepts LAN <-> our tunnels, HV_OV_RAW (raw PREROUTING)
-- accepts the LAN DNS before GL's ct-zone rule. FORWARD hook: directly before GL's last `reject` rule (GL's block lists stay in front).
M.IPT_FWD='HV_OV_FWD'
M.IPT_RAW='HV_OV_RAW'
-- a12-107 (critic 107 HIGH-2): HV_OV_IN (filter INPUT, position 1) accepts the redirected DNS of a carried network at the resolver's port
-- (see py IPT_IN)
M.IPT_IN='HV_OV_IN'
local IPT_CHAINS={{'nat',M.IPT_DNS},{'nat',M.IPT_POST},{'filter',M.IPT_FWD},{'raw',M.IPT_RAW},{'filter',M.IPT_IN}}
local IPT_FN='f() { iptables -w 5 -t "$1" -C "$2" -j "$3" 2>/dev/null || iptables -w 5 -t "$1" -I "$2" 1 -j "$3"; }; '..
  'g() { iptables -w 5 -C FORWARD -j '..M.IPT_FWD..' 2>/dev/null && return 0; o=$(iptables -w 5 -S FORWARD); '..
  'r=$(echo "$o" | grep -n -- "-j reject$" | tail -n 1 | cut -d: -f1); '..
  'if [ -n "$r" ] && [ "$r" -gt 1 ]; then iptables -w 5 -I FORWARD $((r-1)) -j '..M.IPT_FWD..' || iptables -w 5 -I FORWARD 1 -j '..M.IPT_FWD..
  '; else iptables -w 5 -I FORWARD 1 -j '..M.IPT_FWD..'; fi; }; '
M.IPT_HOOKS={'sh','-c',IPT_FN..'f nat PREROUTING '..M.IPT_DNS..' && f nat POSTROUTING '..M.IPT_POST..' && g && f raw PREROUTING '..M.IPT_RAW..
  ' && f filter INPUT '..M.IPT_IN}
local function ipt_rm(t,h,c)
  return 'i=0; while [ $i -lt 8 ] && iptables -w 5 -t '..t..' -D '..h..' -j '..c..' 2>/dev/null; do i=$((i+1)); done'
end
local ipt_unhook={ipt_rm('nat','PREROUTING',M.IPT_DNS),ipt_rm('nat','POSTROUTING',M.IPT_POST),ipt_rm('filter','FORWARD',M.IPT_FWD),ipt_rm('raw','PREROUTING',M.IPT_RAW),
  ipt_rm('filter','INPUT',M.IPT_IN)}
local ipt_del={}
do
  local f,g={},{}
  for _,tc in ipairs(IPT_CHAINS) do
    f[#f+1]='iptables -w 5 -t '..tc[1]..' -F '..tc[2]..' 2>/dev/null; iptables -w 5 -t '..tc[1]..' -X '..tc[2]..' 2>/dev/null'
    g[#g+1]='! iptables -w 5 -t '..tc[1]..' -S '..tc[2]..' >/dev/null 2>&1'
  end
  ipt_del={table.concat(f,'; '),table.concat(g,' && ')}
end
local all_rm={};for _,x in ipairs(ipt_unhook) do all_rm[#all_rm+1]=x end;for _,x in ipairs(ipt_del) do all_rm[#all_rm+1]=x end
M.IPT_REMOVE={'sh','-c',table.concat(all_rm,'; ')}
M.IPT_RESTORE={'iptables-restore','-w','5','--noflush'}
-- the same removal in two steps (a teardown that CAN give everything back, Nano a72c p2 X1; see py)
M.IPT_UNHOOK={'sh','-c',table.concat(ipt_unhook,'; ')..'; true'}
M.IPT_DELETE={'sh','-c',table.concat(ipt_del,'; ')}

function M.fw_nft_text(text)
  local out={}
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local skip=false
    if string.find(line,'^add chain inet homensai_ov postrouting%f[%W]') or string.find(line,'^add chain inet homensai_ov dstnat%f[%W]')
      or string.find(line,'^flush chain inet homensai_ov postrouting%f[%W]') or string.find(line,'^flush chain inet homensai_ov dstnat%f[%W]')
      or string.find(line,'^add rule inet homensai_ov postrouting ',1) or string.find(line,'^add rule inet homensai_ov dstnat ',1) then
      skip=true
    end
    if not skip then
      if string.sub(line,1,#'add rule inet homensai_ov outfilter fib saddr type local udp sport ')=='add rule inet homensai_ov outfilter fib saddr type local udp sport ' then
        local a,b=string.find(line,' fib saddr type local udp sport ',1,true)
        line=string.sub(line,1,a-1)..' meta iif 0 udp sport '..string.sub(line,b+1)
      end
      local pre,devs,post=string.match(line,'^(add rule inet homensai_ov raw ip daddr [0-9.]+ iifname != { )([^}]*)( }) fib saddr type != local counter drop comment "hv_ov_spoof"$')
      if pre then line=pre..devs..', "lo"'..post..' counter drop comment "hv_ov_spoof"' end
      out[#out+1]=line
    end
  end
  -- the text ends with a newline: the split above leaves one empty last element, join() puts the newline back
  return table.concat(out,'\n')
end

function M.ipt_text(text)
  local mt=K.nft_meta_text(text)
  if mt==nil then return nil end
  local lines={'*nat',':'..M.IPT_POST..' - [0:0]',':'..M.IPT_DNS..' - [0:0]','-F '..M.IPT_POST,'-F '..M.IPT_DNS}
  for _,dev in ipairs(mt.masq) do lines[#lines+1]='-A '..M.IPT_POST..' -o '..dev..' -j MASQUERADE' end
  local cd=mt.carry_dns or {}
  if mt.dns then
    for i=0,#cd do  -- a12-107: + the carried networks (see py)
      local x=i==0 and I.LAN or cd[i]
      for _,proto in ipairs({'udp','tcp'}) do
        lines[#lines+1]=string.format('-A %s -i %s -p %s -m %s --dport 53 -j REDIRECT --to-ports %d',M.IPT_DNS,x,proto,proto,mt.dns)
      end
    end
  end
  lines[#lines+1]='COMMIT';lines[#lines+1]='*filter';lines[#lines+1]=':'..M.IPT_FWD..' - [0:0]';lines[#lines+1]=':'..M.IPT_IN..' - [0:0]'
  lines[#lines+1]='-F '..M.IPT_FWD;lines[#lines+1]='-F '..M.IPT_IN
  local fdevs,fseen={},{}
  for _,dev in ipairs(mt.owned) do if not fseen[dev] then fseen[dev]=true;fdevs[#fdevs+1]=dev end end
  for _,dev in ipairs(mt['local'] or {}) do if not fseen[dev] then fseen[dev]=true;fdevs[#fdevs+1]=dev end end  -- hv_ov_local: the LAN-side devices the LAN may reach directly
  table.sort(fdevs)
  for _,dev in ipairs(fdevs) do
    lines[#lines+1]=string.format('-A %s -i %s -o %s -j ACCEPT',M.IPT_FWD,I.LAN,dev)
    lines[#lines+1]=string.format('-A %s -i %s -o %s -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT',M.IPT_FWD,dev,I.LAN)
  end
  do  -- a12-107: a carried network reaches our tunnels only (see py)
    local od,os_={},{}
    for _,dev in ipairs(mt.owned) do if not os_[dev] then os_[dev]=true;od[#od+1]=dev end end
    table.sort(od)
    for _,x in ipairs(mt.carry or {}) do
      for _,dev in ipairs(od) do
        lines[#lines+1]=string.format('-A %s -i %s -o %s -j ACCEPT',M.IPT_FWD,x,dev)
        lines[#lines+1]=string.format('-A %s -i %s -o %s -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT',M.IPT_FWD,dev,x)
      end
    end
  end
  if mt.dns then  -- a12-107 (critic 107 HIGH-2): the redirected DNS of a carried network is accepted at the resolver's port (see py)
    for _,x in ipairs(cd) do
      for _,proto in ipairs({'udp','tcp'}) do
        lines[#lines+1]=string.format('-A %s -i %s -p %s -m %s --dport %d -j ACCEPT',M.IPT_IN,x,proto,proto,mt.dns)
      end
    end
  end
  lines[#lines+1]='COMMIT';lines[#lines+1]='*raw';lines[#lines+1]=':'..M.IPT_RAW..' - [0:0]';lines[#lines+1]='-F '..M.IPT_RAW
  if mt.dns then
    for i=0,#cd do
      lines[#lines+1]=string.format('-A %s -i %s -p udp -m udp --dport 53 -j ACCEPT',M.IPT_RAW,i==0 and I.LAN or cd[i])
    end
  end
  lines[#lines+1]='COMMIT'
  return table.concat(lines,'\n')..'\n'
end

-- Ф2: loc = LAN-side devices reachable directly ("hv_ov_local"), dns = port of the module DNS instance (every LAN DNS
-- query is redirected to it); the dstnat chain always exists (see py/ov_plan.nft_text). Stage A: ext = M.ext(...): the
-- raw chain (anti-spoof + endpoint counters), the pbr guard on the lane marks, the MSS clamp
-- a12-85 R1 (BOOT-DNS-84): the DNS deny by the ORIGINAL destination port (conntrack), independent of the NAT order (see py deny_orig_rule)
M.CARRY='hv_ov_carry'  -- a12-107 (see py CARRY)
M.DENY53O,M.DENY6O='hv_ov_dns53o','hv_ov_dns6o'
M.LANEDNS_IN='hv_ov_lanedns_in'  -- a12-97 SEC-01: the lane resolver's ports accept answers only from our tunnels (see py)
function M.deny_orig_rule(t,dl,dns,v4,proto)
  local src='"lo"'
  if #dl>0 then local o={'"lo"'};for _,d in ipairs(dl) do o[#o+1]=q(d) end;src='{ '..table.concat(o,', ')..' }' end
  return string.format('add rule %s input iifname != %s %smeta l4proto %s ct direction original ct original proto-dst { 53, 853 } %scounter drop comment "%s"',
    t,src,v4 and '' or 'meta nfproto ipv6 ',proto,(v4 and dns) and string.format('%s dport != %d ',proto,dns) or '',v4 and M.DENY53O or M.DENY6O)
end

function M.nft_text(owned,lanes,loc,dns,ext,direct,deny,noct,carry)  -- a12-83 R82-02: deny; a12-86: noct; a12-107: carry (see py)
  ext=type(ext)=='table' and ext or {}
  local cl={}
  for _,x in ipairs(type(carry)=='table' and carry or {}) do if type(x)=='string' then cl[#cl+1]=x end end
  -- A81-02: the networks the owner left to GL (direct) and the all-network guard hv_ov_out (see py/ov_plan.nft_text)
  local dl={}
  for _,x in ipairs(type(direct)=='table' and direct or {}) do if type(x)=='string' then dl[#dl+1]=x end end
  local exempt=''
  local exempt6=''  -- a12-83 R82-08: the IPv6 drop leaves a «direct» network alone both ways (see py)
  if #dl>0 then
    local o={};for i,d in ipairs(dl) do o[i]=q(d) end
    exempt='iifname != { '..table.concat(o,', ')..' } '
    exempt6=exempt..'oifname != { '..table.concat(o,', ')..' } '
  end
  local t='inet '..M.NFT_TABLE
  local lines={'add table '..t}
  local sports={}
  for _,l in ipairs(lanes) do
    lines[#lines+1]=string.format('add set %s lane_%s { type ipv4_addr; flags timeout; }',t,l.set)
    lines[#lines+1]=string.format('add set %s lane_%s_n { type ipv4_addr; flags interval; }',t,l.set)  -- Ф3: list networks
    if l.sport then sports[#sports+1]=l end
  end
  lines[#lines+1]=string.format('add chain %s forward { type filter hook forward priority -5; policy accept; }',t)
  lines[#lines+1]=string.format('add chain %s prerouting { type filter hook prerouting priority -150; policy accept; }',t)
  lines[#lines+1]=string.format('add chain %s postrouting { type nat hook postrouting priority 100; policy accept; }',t)
  lines[#lines+1]=string.format('add chain %s dstnat { type nat hook prerouting priority -100; policy accept; }',t)
  do  -- Ф3: the lane resolver's upstream queries, marked into the lane; the chains always exist (Nano F3 p4-X1)
    lines[#lines+1]=string.format('add chain %s output { type route hook output priority -150; policy accept; }',t)
    -- Ф3: the leak check sits at POSTROUTING (at OUTPUT the device is the one before the re-route; see py)
    lines[#lines+1]=string.format('add chain %s outfilter { type filter hook postrouting priority 0; policy accept; }',t)
  end
  lines[#lines+1]=string.format('add chain %s raw { type filter hook prerouting priority -300; policy accept; }',t)
  -- A81-01: the deny UNDER the DNS redirect (see py/ov_plan.nft_text)
  lines[#lines+1]=string.format('add chain %s input { type filter hook input priority 0; policy accept; }',t)
  lines[#lines+1]=string.format('flush chain %s forward',t)
  lines[#lines+1]=string.format('flush chain %s prerouting',t)
  lines[#lines+1]=string.format('flush chain %s postrouting',t)
  lines[#lines+1]=string.format('flush chain %s dstnat',t)
  do
    lines[#lines+1]=string.format('flush chain %s output',t)
    lines[#lines+1]=string.format('flush chain %s outfilter',t)
  end
  lines[#lines+1]=string.format('flush chain %s raw',t)
  lines[#lines+1]=string.format('flush chain %s input',t)
  for _,proto in ipairs({'udp','tcp'}) do
    local src='"lo"'
    if #dl>0 then local o={'"lo"'};for _,d in ipairs(dl) do o[#o+1]=q(d) end;src='{ '..table.concat(o,', ')..' }' end
    lines[#lines+1]=string.format('add rule %s input iifname != %s %s%s dport 53 counter drop comment "%s"',t,src,
      (dns or deny) and '' or 'meta nfproto ipv6 ',proto,(dns or deny) and 'hv_ov_dns53' or 'hv_ov_dns6')
  end
  if dns or deny then  -- F84-12: GL's AdGuard Home port denied like :53 with the module DNS on (see py)
    for _,proto in ipairs({'udp','tcp'}) do
      local src='"lo"'
      if #dl>0 then local o={'"lo"'};for _,d in ipairs(dl) do o[#o+1]=q(d) end;src='{ '..table.concat(o,', ')..' }' end
      lines[#lines+1]=string.format('add rule %s input iifname != %s %s dport %d counter drop comment "%s"',t,src,proto,3053,'hv_ov_dns_adg')
    end
  end
  for _,proto in ipairs(noct and {} or {'udp','tcp'}) do  -- one rule per protocol: the MT3000's nft 0.9.6 (see py deny_orig_rule); a12-86: noct
    lines[#lines+1]=M.deny_orig_rule(t,dl,dns,(dns or deny) and true or false,proto)
  end
  -- owner decision 21.11 ~17:20: IPv6 from the LAN never reaches the internet in our mode (first rule, counted)
  -- owner 26.11 (16): ALL forwarded IPv6, from every network of the router (see py)
  lines[#lines+1]=string.format('add rule %s forward %smeta nfproto ipv6 counter drop comment "hv_ov_leak6"',t,exempt6)
  if #owned>0 then  -- stage A (R10): TCP MSS of a SYN into our tunnels follows the route MTU
    lines[#lines+1]=string.format('add rule %s forward oifname %s tcp flags syn tcp option maxseg size set rt mtu comment "hv_ov_mss"',
      t,devset(owned))
  end
  if type(loc)=='table' and #loc>0 then
    local o={};for i,d in ipairs(loc) do o[i]=q(d) end
    lines[#lines+1]=string.format('add rule %s forward iifname "%s" oifname { %s } accept comment "hv_ov_local"',t,I.LAN,
      table.concat(o,', '))
  end
  if #owned>0 then
    lines[#lines+1]=string.format('add rule %s forward iifname "%s" oifname %s accept',t,I.LAN,devset(owned))
  end
  lines[#lines+1]=string.format('add rule %s forward iifname "%s" counter drop comment "hv_ov_leak"',t,I.LAN)
  if #owned>0 then  -- a12-107: a carried LAN-side network into our tunnels (see py)
    for _,x in ipairs(cl) do
      lines[#lines+1]=string.format('add rule %s forward iifname "%s" oifname %s accept comment "%s"',t,x,devset(owned),M.CARRY)
    end
  end
  do
    local ok,seen={q(I.LAN)},{[I.LAN]=true}
    for _,grp in ipairs({owned,type(loc)=='table' and loc or {},dl,cl}) do
      for _,d in ipairs(grp) do if not seen[d] then seen[d]=true;ok[#ok+1]=q(d) end end  -- a12-83 R82-10: one device once (see py)
    end
    lines[#lines+1]=string.format('add rule %s forward %soifname != { %s } counter drop comment "hv_ov_out"',t,exempt,table.concat(ok,', '))
  end
  -- Ф3 (N4): a LAN / local / private address never gets a lane mark, whatever a list or a DNS answer says
  local pv={}
  for i,x in ipairs(Lanes.PRIVATE) do pv[i]=x[1]..'/'..x[2] end
  local priv='{ '..table.concat(pv,', ')..' }'
  for _,l in ipairs(lanes) do
    for _,suffix in ipairs({'','_n'}) do
      for i=0,#cl do  -- a12-107: br-lan, then every carried network (see py)
        local x=i==0 and I.LAN or cl[i]
        lines[#lines+1]=string.format('add rule %s prerouting iifname "%s" meta mark & %s == 0 ip daddr != %s ip daddr @lane_%s%s meta mark set meta mark & %s | %s',
          t,x,M.MARK_MASK,priv,l.set,suffix,M.LANE_KEEP_MASK,l.mark)
      end
    end
  end
  for _,l in ipairs(sports) do
    lines[#lines+1]=string.format('add rule %s output udp sport %d meta mark set meta mark & %s | %s',t,l.sport,M.LANE_KEEP_MASK,l.mark)
  end
  if #sports>0 then  -- the resolver's lane query that would leave through anything but our tunnels is dropped (counted)
    local ps={};for i,l in ipairs(sports) do ps[i]=tostring(l.sport) end
    local od={};for i,d in ipairs(owned) do od[i]=q(d) end
    local ods=table.concat(od,', ');if ods=='' then ods='"ovw0"' end
    lines[#lines+1]=string.format('add rule %s outfilter fib saddr type local udp sport { %s } oifname != { %s } counter drop comment "hv_ov_leak_lanedns"',
      t,table.concat(ps,', '),ods)
    -- a12-97 SEC-01: an «answer» to the resolver's lane ports that does not come out of our tunnels is dropped (see py)
    lines[#lines+1]=string.format('add rule %s input iifname != { %s } udp dport { %s } counter drop comment "%s"',
      t,ods,table.concat(ps,', '),M.LANEDNS_IN)
  end
  if #owned>0 then lines[#lines+1]=string.format('add rule %s postrouting oifname %s masquerade',t,devset(owned)) end
  if dns then
    for i=0,#cl do  -- a12-107: + the carried networks (see py)
      local x=i==0 and I.LAN or cl[i]
      for _,proto in ipairs({'udp','tcp'}) do
        lines[#lines+1]=string.format('add rule %s dstnat iifname "%s" %s dport 53 counter redirect to :%d',t,x,proto,dns)
      end
    end
  end
  for _,x in ipairs(ext.spoof or {}) do
    local o={};for i,d in ipairs(x[2]) do o[i]=q(d) end
    lines[#lines+1]=string.format('add rule %s raw ip daddr %s iifname != { %s } fib saddr type != local counter drop comment "hv_ov_spoof"',
      t,x[1],table.concat(o,', '))
  end
  for _,hp in ipairs(ext.hosts or {}) do
    local h,port=hp[1],hp[2]
    -- the WireGuard message type byte makes the length exact (2 = response, 3 = cookie; see py/ov_plan.nft_text)
    lines[#lines+1]=string.format('add rule %s raw ip saddr %s udp sport %d udp length 72 @th,64,8 3 counter comment "hv_ov_hs72 %s"',
      t,h,port,h)
    lines[#lines+1]=string.format('add rule %s raw ip saddr %s udp sport %d udp length 100 @th,64,8 2 counter comment "hv_ov_hs100 %s"',
      t,h,port,h)
    lines[#lines+1]=string.format('add rule %s raw ip saddr %s udp sport %d @th,64,8 != { 2, 3 } counter comment "hv_ov_hsx %s"',
      t,h,port,h)
  end
  return table.concat(lines,'\n')..'\n'
end

local function rule_spec(r)
  if r.suppress~=nil then return {'iif',r.iif,'lookup',tostring(r.table),'suppress_prefixlength',tostring(r.suppress)} end
  if r.iif~=nil then return {'iif',r.iif,'lookup',tostring(r.table)} end
  return {'fwmark',r.mark..'/'..r.mask,'lookup',tostring(r.table)}
end
-- a12-105 (Nano -104 HIGH): a blind removal of our ip rules names the whole rule (priority + selector + table), never the priority
-- alone - a foreign rule at the same priority is never touched (see py ov_plan.rule_del / suppress_rule_del / channel_rule_del)
function M.rule_del(r)
  local a={'ip','rule','del','priority',tostring(r.prio)}
  for _,x in ipairs(rule_spec(r)) do a[#a+1]=x end
  return a
end
function M.suppress_rule_del() return M.rule_del({prio=I.SUPPRESS_PRIO,iif=I.LAN,table='main',suppress=0}) end
function M.channel_rule_del(c)
  if c.role=='pair' then return M.rule_del({prio=c.prio,table=c.table,iif=I.LAN}) end
  if type(c.mark)=='string' and c.mark~='' then return M.rule_del({prio=c.prio,table=c.table,mark=c.mark,mask=I.MARK_MASK}) end
  return {'ip','rule','del','priority',tostring(c.prio),'lookup',tostring(c.table)}
end
local function same_rule(a,b)
  if a.prio~=b.prio then return false end
  local x,y=rule_spec(a),rule_spec(b)
  if #x~=#y then return false end
  for i=1,#x do if x[i]~=y[i] then return false end end
  return true
end

-- a13-137 C3, owner 13.12: a tunnel device of ours (ovwN / ovoN) keeps its route in a blackhole-only table (see py _tunnel_dev)
local function tunnel_dev(d)
  return type(d)=='string' and (string.find(d,'^ovw%d$') or string.find(d,'^ovw%d%d$') or string.find(d,'^ovo%d$')
    or string.find(d,'^ovo%d%d$'))~=nil
end

-- A81-04: the routing kill switch objects of an applied (or wanted) state a kernel read does not show (see py routing_missing);
-- a13-137 C1: + route:<table> (live = the alive OpenVPN devices the caller knows)
function M.routing_missing(desired,observed,live)
  local d=type(desired)=='table' and desired or {}
  local o=type(observed)=='table' and observed or {}
  local have={}
  for _,x in ipairs(o.rules or {}) do if type(x)=='table' then have[#have+1]=x end end
  local holes={}
  for _,t in ipairs(o.blackholes or {}) do holes[tostring(t)]=true end
  local out,seen={},{}
  for _,r in ipairs(d.rules or {}) do
    local n='rule:'..tostring(r.prio)
    local ok=false
    for _,x in ipairs(have) do if same_rule(r,x) then ok=true;break end end
    if not seen[n] and not ok then seen[n]=true;out[#out+1]=n end
  end
  local tables={}
  for _,r in ipairs(d.routes or {}) do tables[#tables+1]=r.table end
  for _,h in ipairs(d.holes or {}) do tables[#tables+1]=h end
  for _,t in ipairs(tables) do
    local n='hole:'..tostring(t)
    if not seen[n] and not holes[tostring(t)] then seen[n]=true;out[#out+1]=n end
  end
  -- a13-137 C1/C3: the working routes (see py routing_missing): judged only for a device that exists (a link of the read or `live`)
  local alive={}
  for _,x in ipairs(o.links or {}) do if type(x)=='table' and type(x.dev)=='string' then alive[x.dev]=true end end
  for _,x in ipairs(type(live)=='table' and live or {}) do if type(x)=='string' then alive[x]=true end end
  local routes={}
  for _,x in ipairs(o.routes or {}) do if type(x)=='table' then routes[#routes+1]=x end end
  local rtab={}
  for _,r in ipairs(d.routes or {}) do rtab[tostring(r.table)]=true end
  for _,r in ipairs(d.routes or {}) do
    local n='route:'..tostring(r.table)
    if not seen[n] and type(r.dev)=='string' and alive[r.dev] then
      local has,other=false,false
      for _,x in ipairs(routes) do
        if x.table==r.table then if x.dev==r.dev then has=true else other=true end end
      end
      if not has or other then seen[n]=true;out[#out+1]=n end
    end
  end
  for _,h in ipairs(d.holes or {}) do
    local n='route:'..tostring(h)
    if not rtab[tostring(h)] and not seen[n] then
      for _,x in ipairs(routes) do if x.table==h and not tunnel_dev(x.dev) then seen[n]=true;out[#out+1]=n;break end end
    end
  end
  table.sort(out)
  return out
end

local function cmd(argv,stdin,undo,undo_stdin)
  local s={kind='cmd',argv=argv,stdin=stdin}
  -- no undo = absent (Python: None); the undo of `ip rule del` is not idempotent (blind=false); a cleanup `ip link del` is
  -- irreversible (a rollback stops there) - see py/ov_plan._cmd
  if undo~=nil then
    s.undo={argv=undo,stdin=undo_stdin}
    if argv[1]=='ip' and argv[2]=='rule' and argv[3]=='del' then s.undo.blind=false end
  elseif argv[1]=='ip' and argv[2]=='link' and argv[3]=='del' then s.irreversible=true end
  return s
end

-- stage A (T1): never keepalive 0 on our peers
local function ka(v) if type(v)=='number' and v>=1 and v==math.floor(v) then return v end;return M.KEEPALIVE_PROOF end

local function peer_add(dev,p)
  local argv={'wg','set',dev,'peer',p.pub}
  if p.psk then argv=cat(argv,{'preshared-key','/dev/stdin'}) end
  -- a kernel peer may show no endpoint; stage A (T8): only an IPv4 literal reaches `wg set`
  if I.ipv4(p.host)~=nil and p.port~=nil then argv=cat(argv,{'endpoint',string.format('%s:%d',p.host,p.port)}) end
  argv=cat(argv,{'persistent-keepalive',tostring(ka(p.keepalive))})
  return argv,p.psk and ('psk:'..p.server) or nil
end

local function list(v) if type(v)=='table' then return v end;return {} end
local function empty_obs(o)
  o=type(o)=='table' and o or {}
  return {links=list(o.links),peers=list(o.peers),routes=list(o.routes),blackholes=list(o.blackholes),rules=list(o.rules),
    nft=type(o.nft)=='string' and o.nft or nil,nft_present=o.nft_present==true,nft_broken=o.nft_broken==true}
end

-- fail_closed=true while the mode is on and GL's client is off (Nano D1): the nft table creation has no undo, so no
-- rollback can open LAN -> WAN; only a teardown after GL is back removes it
function M.build(d,observed,fail_closed)
  local o=empty_obs(observed)
  local steps,texts={},{}
  local function add(phase,step) step.phase=phase;steps[#steps+1]=step end
  -- d.closed (Ф1, ov_exec.closed): the kill-switch-only state - no links/routes/rules but the nft table stays
  local teardown=#d.links==0 and #d.rules==0 and not d.closed
  local obs_devs={}
  for i,l in ipairs(o.links) do obs_devs[i]=l.dev end
  -- a72c B7: the nat part through iptables - decided by the state we build (a teardown: by what the kernel shows)
  local ipt
  if teardown then ipt=type(observed)=='table' and observed.ipt_present==true else ipt=d.fw=='ipt' end
  if o.nft~=nil then
    texts['nft:old']=o.nft
    if ipt then texts['nftx:old']=M.fw_nft_text(o.nft);texts['ipt:old']=M.ipt_text(o.nft) end
  end
  -- 1 kill switch first
  local NFTDEL={'nft','delete','table','inet',M.NFT_TABLE}
  if teardown then
    if o.nft~=nil then add('killswitch',cmd(NFTDEL,nil,{'nft','-f','/dev/stdin'},ipt and 'nftx:old' or 'nft:old'))
    elseif o.nft_present then add('killswitch',cmd(NFTDEL)) end  -- Ф1: our table, unknown text: remove, nothing to give back
    if ipt and o.nft~=nil then  -- the rules this backend added go too; a rollback gives them back (text known)
      add('killswitch',cmd(cat(M.IPT_UNHOOK,{}),nil,cat(M.IPT_HOOKS,{})))
      add('killswitch',cmd(cat(M.IPT_DELETE,{}),nil,cat(M.IPT_RESTORE,{}),'ipt:old'))
    elseif ipt then add('killswitch',cmd(cat(M.IPT_REMOVE,{}))) end  -- the text is unknown: nothing to give back
  else
    local union={}
    for _,x in ipairs(d.owned) do union[#union+1]=x end
    for _,x in ipairs(obs_devs) do if not contains(d.owned,x) then union[#union+1]=x end end
    -- stage A: the union counts the endpoints of the new AND the old peers and guards the new and the old addresses
    texts['nft:union']=M.nft_text(union,d.lanes,d['local'],d.dns,M.ext(cat(d.peers,o.peers),cat(d.links,o.links)),d.direct,d.deny53==true,d.noct==true,d.carry)
    if ipt then texts['nftx:union']=M.fw_nft_text(texts['nft:union']);texts['ipt:union']=M.ipt_text(texts['nft:union']) end
    local st='union'
    if o.nft_broken then  -- a13-137 F1 (review C1): the broken table is removed and written anew in ONE atomic nft -f (see py)
      local pre='add table inet '..M.NFT_TABLE..'\ndelete table inet '..M.NFT_TABLE..'\n'
      st='rearm'
      texts['nft:rearm']=pre..texts['nft:union']
      if ipt then texts['nftx:rearm']=pre..texts['nftx:union'];texts['ipt:rearm']=texts['ipt:union'] end
    end
    if texts['nft:union']~=o.nft then
      if ipt then M.ipt_steps(add,o,st,fail_closed)
      elseif o.nft==nil then add('killswitch',cmd({'nft','-f','/dev/stdin'},'nft:'..st,(not fail_closed) and NFTDEL or nil))
      else add('killswitch',cmd({'nft','-f','/dev/stdin'},'nft:union',{'nft','-f','/dev/stdin'},'nft:old')) end
    end
  end
  -- 2 links
  local late_addr,key_change={},{}
  for _,l in ipairs(d.links) do
    local dev=l.dev
    local ol
    for _,x in ipairs(o.links) do if x.dev==dev then ol=x;break end end
    if ol==nil then
      add('links',cmd({'ip','link','add','dev',dev,'type','wireguard'},nil,{'ip','link','del','dev',dev}))
      add('links',cmd({'wg','set',dev,'private-key','/dev/stdin'},'key:'..l.identity))
      for _,a in ipairs(l.address) do add('links',cmd({'ip','address','add',a,'dev',dev})) end
      add('links',cmd({'ip','link','set','dev',dev,'mtu',tostring(l.mtu),'up'}))
    else
      if ol.up==false then  -- Ф1: read from the kernel (a process killed between `link add` and `up`)
        add('links',cmd({'ip','link','set','dev',dev,'up'},nil,{'ip','link','set','dev',dev,'down'}))
      end
      if ol.identity~=l.identity then  -- identity nil = the kernel shows no/unknown key: nothing to give back
        key_change[dev]=cmd({'wg','set',dev,'private-key','/dev/stdin'},'key:'..l.identity,
          ol.identity and {'wg','set',dev,'private-key','/dev/stdin'} or nil,ol.identity and ('key:'..ol.identity) or nil)
      end
      for _,a in ipairs(l.address) do
        if not contains(ol.address,a) then
          add('links',cmd({'ip','address','add',a,'dev',dev},nil,{'ip','address','del',a,'dev',dev}))
        end
      end
      for _,a in ipairs(ol.address) do if not contains(l.address,a) then late_addr[#late_addr+1]={dev,a} end end
      if ol.mtu~=l.mtu then
        add('links',cmd({'ip','link','set','dev',dev,'mtu',tostring(l.mtu)},nil,{'ip','link','set','dev',dev,'mtu',tostring(ol.mtu)}))
      end
    end
  end
  -- 3 peers
  for _,p in ipairs(d.peers) do
    local dev=p.dev
    local cur,old
    for _,x in ipairs(o.peers) do
      if x.dev==dev then
        if x.pub==p.pub and cur==nil then cur=x end
        if x.allowed and x.pub~=p.pub and old==nil then old=x end
      end
    end
    local back=old and {'wg','set',dev,'peer',old.pub,'allowed-ips','0.0.0.0/0'} or nil
    -- fresh: the peer is created by this plan - its handshake counts from 0 (it may complete before the wait starts)
    local wait={kind='wait',wait='handshake',dev=dev,peer=p.pub,seconds=M.HANDSHAKE_WAIT,dead=M.DEAD_WAIT,host=p.host,
      required=p.carrier==true,fresh=true}
    if cur~=nil and (cur.host~=p.host or not cur.allowed) then
      -- stage A (T7/T5): another address of the same key, or a peer that exists but does not carry = remove + add
      -- (only a NEW handshake proves it; see py/ov_plan.build)
      if key_change[dev] then add('peers',key_change[dev]);key_change[dev]=nil end
      local old_argv,old_stdin=peer_add(dev,cur)
      if cur.allowed then old_argv=cat(old_argv,{'allowed-ips','0.0.0.0/0'}) end
      add('peers',cmd({'wg','set',dev,'peer',p.pub,'remove'},nil,old_argv,old_stdin))
      cur=nil
    end
    if cur==nil then
      -- identity change: the key FIRST, so the new peer's first handshake already uses it (see py/ov_plan.build)
      if key_change[dev] then add('peers',key_change[dev]);key_change[dev]=nil end
      local argv,stdin=peer_add(dev,p)
      add('peers',cmd(argv,stdin,{'wg','set',dev,'peer',p.pub,'remove'}))
      add('peers',wait)
      add('peers',cmd({'wg','set',dev,'peer',p.pub,'allowed-ips','0.0.0.0/0'},nil,back))
    else
      if cur.port~=p.port or ka(cur.keepalive)~=ka(p.keepalive) then  -- the same host: an endpoint edit (T7)
        add('peers',cmd({'wg','set',dev,'peer',p.pub,'endpoint',string.format('%s:%d',p.host,p.port),
          'persistent-keepalive',tostring(ka(p.keepalive))},nil,{'wg','set',dev,'peer',p.pub,'endpoint',
          string.format('%s:%d',cur.host,cur.port),'persistent-keepalive',tostring(ka(cur.keepalive))}))
      end
    end
  end
  for _,p in ipairs(d.peers) do
    if key_change[p.dev] then add('peers',key_change[p.dev]);key_change[p.dev]=nil end
  end
  -- 4 routes
  local B=M.BLACKHOLE_METRIC
  -- d.holes (Ф1 closed state, Nano F1-X1): tables that keep ONLY their blackhole (routing kill switch stays)
  local route_tables={}
  for i,r in ipairs(d.routes) do route_tables[i]=r.table end
  local holes={}
  for _,h in ipairs(d.holes or {}) do if not contains(route_tables,h) then holes[#holes+1]=h end end
  local moved={}  -- a13-137 C1: table -> the device of the route `ip route replace` moves in place (see py)
  for _,h in ipairs(holes) do
    if not contains(o.blackholes,h) then
      local t=tostring(h)
      add('routes',cmd({'ip','route','replace','blackhole','default','metric',B,'table',t,'proto',M.RT_PROTO},nil,
        {'ip','route','del','blackhole','default','metric',B,'table',t}))
    end
  end
  for _,r in ipairs(d.routes) do
    local t=tostring(r.table)
    if not contains(o.blackholes,r.table) then
      add('routes',cmd({'ip','route','replace','blackhole','default','metric',B,'table',t,'proto',M.RT_PROTO},nil,
        {'ip','route','del','blackhole','default','metric',B,'table',t}))
    end
    local orr  -- a13-137 C1: the route on the wanted device when the table has one (see py)
    for _,x in ipairs(o.routes) do if x.table==r.table and x.dev==r.dev then orr=x;break end end
    if orr==nil then for _,x in ipairs(o.routes) do if x.table==r.table then orr=x;break end end end
    if orr~=nil and orr.dev~=r.dev then moved[r.table]=orr.dev end
    if orr==nil then
      add('routes',cmd({'ip','route','replace','default','dev',r.dev,'table',t,'proto',M.RT_PROTO},nil,
        {'ip','route','del','default','dev',r.dev,'table',t}))
    elseif orr.dev~=r.dev then
      local target
      for _,p in ipairs(d.peers) do if p.dev==r.dev then target=p;break end end
      if target then  -- Nano D3: never move a channel onto a tunnel without a live session (stage A: grown or ready)
        add('routes',{kind='wait',wait='handshake',dev=r.dev,peer=target.pub,seconds=M.HANDSHAKE_WAIT,dead=M.DEAD_WAIT,
          host=target.host,required=true})
      end
      add('routes',cmd({'ip','route','replace','default','dev',r.dev,'table',t,'proto',M.RT_PROTO},nil,
        {'ip','route','replace','default','dev',orr.dev,'table',t,'proto',M.RT_PROTO}))
      -- Ф2, owner decision 21.11 #10: delete ONLY the conntrack entries of the old tunnel's NAT address (an address the
      -- new tunnel has not), only when the old tunnel carries no other channel; never a flush (see py/ov_plan.build)
      local old_l,new_l
      for _,x in ipairs(o.links) do if x.dev==orr.dev then old_l=x;break end end
      if old_l==nil and type(d.ovpn_addr)=='table' and type(d.ovpn_addr[orr.dev])=='table' then
        -- stage Б: the pair returns from OpenVPN to WG - the ovoN address is the old NAT address (see py/ov_plan.build)
        old_l={dev=orr.dev,address=d.ovpn_addr[orr.dev]}
      end
      for _,x in ipairs(d.links) do if x.dev==r.dev then new_l=x;break end end
      local still=false
      for _,x in ipairs(d.routes) do if x.dev==orr.dev then still=true end end
      -- Ф3 kernel-lab finding: a lane tunnel of the same account has the SAME address - never delete an address another
      -- carrying tunnel still has (see py/ov_plan.build)
      local carry={}
      for _,x in ipairs(d.links) do
        if x.dev~=r.dev then for _,y in ipairs(d.routes) do if y.dev==x.dev then carry[#carry+1]=x;break end end end
      end
      local function carried(a)
        for _,x in ipairs(carry) do if contains(x.address,a) then return true end end
        return false
      end
      if d.conntrack and old_l~=nil and not still then
        for _,a in ipairs(old_l.address) do
          if (new_l==nil or not contains(new_l.address,a)) and not carried(a) then
            local st=cmd({'conntrack','-D','-f','ipv4','--reply-dst',string.match(a,'^([^/]+)')})
            st.ok_rc={0,1}
            add('routes',st)
          end
        end
      end
    end
  end
  -- 5 rules
  for _,r in ipairs(d.rules) do
    local have=false
    for _,x in ipairs(o.rules) do if same_rule(r,x) then have=true end end
    if not have then
      local spec=rule_spec(r)
      add('rules',cmd(cat({'ip','rule','add','priority',tostring(r.prio)},spec),nil,cat({'ip','rule','del','priority',tostring(r.prio)},spec)))
    end
  end
  -- 6 cleanup
  local kept={}
  for _,x in ipairs(o.rules) do
    local keep=false
    for _,r in ipairs(d.rules) do if same_rule(x,r) then keep=true end end
    if keep then  -- a13-137 C13: a second instance of a wanted rule goes, no undo (see py)
      local dup=false
      for _,y in ipairs(kept) do if same_rule(x,y) then dup=true end end
      if dup then add('cleanup',cmd(M.rule_del(x)))
      else kept[#kept+1]=x end
    else
      local spec=rule_spec(x)
      add('cleanup',cmd(cat({'ip','rule','del','priority',tostring(x.prio)},spec),nil,cat({'ip','rule','add','priority',tostring(x.prio)},spec)))
    end
  end
  local want_devs={}
  for i,l in ipairs(d.links) do want_devs[i]=l.dev end
  for _,x in ipairs(o.peers) do
    if contains(want_devs,x.dev) then
      local wanted=false
      for _,p in ipairs(d.peers) do if p.dev==x.dev and p.pub==x.pub then wanted=true end end
      if not wanted then
        local argv,stdin=peer_add(x.dev,x)
        add('cleanup',cmd({'wg','set',x.dev,'peer',x.pub,'remove'},nil,argv,stdin))
      end
    end
  end
  for _,da in ipairs(late_addr) do
    add('cleanup',cmd({'ip','address','del',da[2],'dev',da[1]},nil,{'ip','address','add',da[2],'dev',da[1]}))
  end
  local want_tables={}
  for i,r in ipairs(d.routes) do want_tables[i]=r.table end
  for _,h in ipairs(holes) do want_tables[#want_tables+1]=h end
  for _,x in ipairs(o.routes) do
    local t=tostring(x.table)
    local want
    for _,r in ipairs(d.routes) do if r.table==x.table then want=r;break end end
    if want==nil and contains(want_tables,x.table) and tunnel_dev(x.dev) then  -- C3, owner 13.12: kept (see py _tunnel_dev)
    elseif want==nil then  -- a gone table / C3: a blackhole-only table loses a route on a device that is not ours (see py)
      add('cleanup',cmd({'ip','route','del','default','dev',x.dev,'table',t},nil,
        {'ip','route','replace','default','dev',x.dev,'table',t,'proto',M.RT_PROTO}))
    elseif x.dev~=want.dev and moved[x.table]~=x.dev then  -- a13-137 C1: a contradicting route (see py)
      local st=cmd({'ip','route','del','default','dev',x.dev,'table',t})
      st.ok_rc={0,2}
      add('cleanup',st)
    end
  end
  for _,b in ipairs(o.blackholes) do
    if not contains(want_tables,b) then
      local t=tostring(b)
      add('cleanup',cmd({'ip','route','del','blackhole','default','metric',B,'table',t},nil,
        {'ip','route','replace','blackhole','default','metric',B,'table',t,'proto',M.RT_PROTO}))
    end
  end
  for _,x in ipairs(o.links) do
    if not contains(want_devs,x.dev) then add('cleanup',cmd({'ip','link','del','dev',x.dev})) end
  end
  -- 7 exact kill switch
  if not teardown then
    texts['nft:final']=M.nft_text(d.owned,d.lanes,d['local'],d.dns,M.ext(d.peers,d.links),d.direct,d.deny53==true,d.noct==true,d.carry)
    if ipt then texts['nftx:final']=M.fw_nft_text(texts['nft:final']);texts['ipt:final']=M.ipt_text(texts['nft:final']) end
    if texts['nft:final']~=texts['nft:union'] then
      if ipt then M.ipt_steps(add,{nft=texts['nft:union']},'final',false)
      else add('killswitch',cmd({'nft','-f','/dev/stdin'},'nft:final',{'nft','-f','/dev/stdin'},'nft:union')) end
    end
  end
  for i,s in ipairs(steps) do s.n=i end
  return {code=#steps>0 and C('OWN-PLAN-READY') or C('OWN-PLAN-NOOP'),steps=steps,texts=texts}
end

-- a72c B7: the kill switch text of one stage (union | final) under the iptables backend = the nft part, the nat part (one atomic
-- table commit) and its two jumps; the undo of each step gives back what `o` (the state before this stage) had (py: _ipt_steps)
function M.ipt_steps(add,o,which,fail_closed)
  local had=o.nft~=nil
  local old_n,old_i
  if which=='union' then old_n,old_i='nftx:old','ipt:old' else old_n,old_i='nftx:union','ipt:union' end
  local undo,undo_in
  if not had then
    if not fail_closed then undo={'nft','delete','table','inet',M.NFT_TABLE} end
  else undo,undo_in={'nft','-f','/dev/stdin'},old_n end
  add('killswitch',cmd({'nft','-f','/dev/stdin'},'nftx:'..which,undo,undo_in))
  if had then add('killswitch',cmd(cat(M.IPT_RESTORE,{}),'ipt:'..which,cat(M.IPT_RESTORE,{}),old_i))
  else add('killswitch',cmd(cat(M.IPT_RESTORE,{}),'ipt:'..which,cat(M.IPT_REMOVE,{}))) end
  add('killswitch',cmd(cat(M.IPT_HOOKS,{}),nil,(not had) and cat(M.IPT_REMOVE,{}) or nil))
end

-- a12-98 (review ARCH-96 AR-20): the kill switch of the applied state again WITHOUT a kernel read (see py rearm_steps)
function M.rearm_steps(d,rebuild)  -- a13-137 R11: rebuild = remove + write anew atomically (see py)
  if type(d)~='table' or type(d.owned)~='table' then return {} end
  local tables,seen={},{}
  local function addt(t) if type(t)=='number' and not seen[t] then seen[t]=true;tables[#tables+1]=t end end
  for _,r in ipairs(d.routes or {}) do if type(r)=='table' then addt(r.table) end end
  for _,h in ipairs(d.holes or {}) do addt(h) end
  local out={}
  for _,t in ipairs(tables) do
    out[#out+1]={argv={'ip','route','replace','blackhole','default','metric',M.BLACKHOLE_METRIC,'table',string.format('%d',t),'proto',M.RT_PROTO}}
  end
  local text=M.nft_text(d.owned,d.lanes or {},d['local'],d.dns,M.ext(d.peers,d.links),d.direct,d.deny53==true,d.noct==true,d.carry)
  local pre=rebuild and ('add table inet '..M.NFT_TABLE..'\ndelete table inet '..M.NFT_TABLE..'\n') or ''
  if d.fw=='ipt' then
    local r,h={},{}
    for i,x in ipairs(M.IPT_RESTORE) do r[i]=x end
    for i,x in ipairs(M.IPT_HOOKS) do h[i]=x end
    out[#out+1]={argv={'nft','-f','/dev/stdin'},stdin=pre..M.fw_nft_text(text)}
    out[#out+1]={argv=r,stdin=M.ipt_text(text)}
    out[#out+1]={argv=h}
  else
    out[#out+1]={argv={'nft','-f','/dev/stdin'},stdin=pre..text}
  end
  return out
end

function M.after(d)
  if #d.links==0 and #d.rules==0 then
    local o=empty_obs(nil)
    if d.closed then
      o.nft=M.nft_text(d.owned,d.lanes,d['local'],d.dns,nil,d.direct,d.deny53==true,d.noct==true,d.carry)
      if d.fw=='ipt' then o.ipt_present=true end
    end
    return o
  end
  local links,peers,routes,bh,rules={},{},{},{},{}
  for i,l in ipairs(d.links) do
    local a={};for k,x in ipairs(l.address) do a[k]=x end
    links[i]={dev=l.dev,identity=l.identity,address=a,mtu=l.mtu}
  end
  for i,p in ipairs(d.peers) do
    local c={};for k,v in pairs(p) do c[k]=v end;c.allowed=true;peers[i]=c
  end
  for i,r in ipairs(d.routes) do routes[i]={table=r.table,dev=r.dev};bh[i]=r.table end
  for _,h in ipairs(d.holes or {}) do if not contains(bh,h) then bh[#bh+1]=h end end
  for i,r in ipairs(d.rules) do local c={};for k,v in pairs(r) do c[k]=v end;rules[i]=c end
  local out={links=links,peers=peers,routes=routes,blackholes=bh,rules=rules,
    nft=M.nft_text(d.owned,d.lanes,d['local'],d.dns,M.ext(d.peers,d.links),d.direct,d.deny53==true,d.noct==true,d.carry)}
  if d.fw=='ipt' then out.ipt_present=true end
  return out
end

-- Ф2 (N8): restart of a stuck tunnel without ifdown/ifup = the same peer removed and set again on the same interface
-- (see py/ov_plan.restart_steps)
function M.restart_steps(peer,seconds)
  local dev=peer.dev
  local argv,stdin=peer_add(dev,peer)
  local full=cat(argv,{'allowed-ips','0.0.0.0/0'})
  local steps={cmd({'wg','set',dev,'peer',peer.pub,'remove'},nil,full,stdin),cmd(full,stdin),
    {kind='wait',wait='handshake',dev=dev,peer=peer.pub,seconds=seconds,dead=M.DEAD_WAIT,host=peer.host,required=false,
      fresh=true}}
  for i,s in ipairs(steps) do s.phase='restart';s.n=i end
  return {code=C('OWN-TUNNEL-RESTART'),steps=steps,texts={}}
end

-- a12-102: the kernel read has no link dev (unread = unknown -> false; see py/ov_plan.dev_gone)
function M.dev_gone(observed,dev)
  if type(observed)~='table' or type(observed.links)~='table' then return false end
  for _,l in ipairs(observed.links) do if type(l)=='table' and l.dev==dev then return false end end
  return true
end

-- a12-102 (stand -101 c3: «No such device»): a restart whose device is gone = the full build (see py/ov_plan.restart_plan)
function M.restart_plan(peer,seconds,desired,observed,fail_closed)
  if fail_closed==nil then fail_closed=true end
  if type(desired)=='table' and M.dev_gone(observed,peer.dev) then
    local plan=M.build(desired,observed,fail_closed)
    plan.code=C('OWN-TUNNEL-REBUILD')
    plan.rebuild=true
    return plan
  end
  return M.restart_steps(peer,seconds)
end

-- owner 23.11: the background check's throw-away interface (see py/ov_plan.warm_steps)
M.WARM_DEV='ovwp1'
function M.warm_steps(dev,server)
  local p={dev=dev,server=server.id,pub=server.pub,host=server.host,port=server.port,keepalive=server.keepalive,psk=server.psk}
  local argv,stdin=peer_add(dev,p)
  local steps={cmd({'ip','link','add','dev',dev,'type','wireguard'},nil,{'ip','link','del','dev',dev}),
    cmd({'wg','set',dev,'private-key','/dev/stdin'},'key:'..server.identity),
    cmd(cat(argv,{'allowed-ips','0.0.0.0/0'}),stdin),
    cmd({'ip','link','set','dev',dev,'up'},nil,{'ip','link','set','dev',dev,'down'})}
  for i,s in ipairs(steps) do s.phase='warm';s.n=i end
  return {code=C('OWN-WARM-OK'),steps=steps,texts={}}
end
function M.warm_down(dev) return {'ip','link','del','dev',dev} end
M.TEST_DEV='ovwp2'  -- a12-110: the continuous test's throw-away interface (see py)
-- a12-110 (owner 30.11 ~16:30): one throw-away interface with a peer for every server of the test batch (see py test_steps)
function M.test_steps(dev,servers)
  local steps={cmd({'ip','link','add','dev',dev,'type','wireguard'},nil,{'ip','link','del','dev',dev}),
    cmd({'wg','set',dev,'private-key','/dev/stdin'},'key:'..servers[1].identity)}
  for i,server in ipairs(servers) do
    local p={dev=dev,server=server.id,pub=server.pub,host=server.host,port=server.port,keepalive=server.keepalive,psk=server.psk}
    local argv,stdin=peer_add(dev,p)
    steps[#steps+1]=cmd(cat(argv,{'allowed-ips',i==1 and '0.0.0.0/0' or ('192.0.2.'..(i-1)..'/32')}),stdin)
  end
  steps[#steps+1]=cmd({'ip','link','set','dev',dev,'up'},nil,{'ip','link','set','dev',dev,'down'})
  for i,s in ipairs(steps) do s.phase='test';s.n=i end
  return {code=C('OWN-TEST-START'),steps=steps,texts={}}
end

function M.check_secrets(plan,secrets)
  local values={}
  for _,v in pairs(secrets or {}) do if type(v)=='string' and v~='' then values[#values+1]=v end end
  local function hit(s) for _,v in ipairs(values) do if string.find(s,v,1,true) then return true end end;return false end
  for _,s in ipairs(plan.steps) do
    for _,a in ipairs(s.argv or {}) do if hit(a) then return C('OWN-SECRET-IN-ARGV') end end
    if type(s.undo)=='table' then for _,a in ipairs(s.undo.argv) do if hit(a) then return C('OWN-SECRET-IN-ARGV') end end end
  end
  for _,t in pairs(plan.texts) do if hit(t) then return C('OWN-SECRET-IN-ARGV') end end
  return nil
end

-- GL hand-off -------------------------------------------------------------------------------------------------------
-- owner 23.11 (stage V part A): GL's failover hotplug is moved out while the mode is on (see py/ov_plan)
M.GL_HOTPLUG='/etc/hotplug.d/iface/99-vpn-client-tunnel-switch'
M.GL_NEUTRAL='/etc/homensai-ov/gl-neutral/99-vpn-client-tunnel-switch'
-- a12-107: GL's file (firmware lower layer) is never renamed: copied (synced), then unlinked (see py/ov_plan _HP_OFF: UBIFS RENAME_WHITEOUT)
local function fsync(path) return '{ sync -f '..path..' 2>/dev/null || sync; }' end  -- critic 107 L-2 (see py _fsync)
local HP_OFF='mkdir -p /etc/homensai-ov/gl-neutral && if [ -e '..M.GL_HOTPLUG..' ]; then cp -p '..M.GL_HOTPLUG..' '..M.GL_NEUTRAL..'.new && '..
  fsync(M.GL_NEUTRAL..'.new')..' && mv -f '..M.GL_NEUTRAL..'.new '..M.GL_NEUTRAL..' && '..fsync(M.GL_NEUTRAL)..' && rm -f '..M.GL_HOTPLUG..
  ' && '..fsync((string.gsub(M.GL_HOTPLUG,'/[^/]*$','')))..'; fi'
local HP_ON='if [ -e '..M.GL_NEUTRAL..' ]; then mv '..M.GL_NEUTRAL..' '..M.GL_HOTPLUG..' && '..fsync(M.GL_HOTPLUG)..'; fi'
M.HP_OFF,M.HP_ON=HP_OFF,HP_ON  -- a12-107: the twins' texts are compared by the tests

-- a12-72e, owner 24.11 08:20: GL's route-policy runtime is taken over by GL's own switch (see py/ov_plan, RTP_OFF / rtp_on)
M.GL_BOOTED='/tmp/run/vpn-client-booted'
M.GL_RTP='/usr/bin/rtp2.sh'
local function rtp_set(v) return 'uci set route_policy.global.enabled='..v..' && uci commit route_policy || exit 1; ' end  -- no quote: shq refuses a ' in argv
-- Nano a72e p1 X1: a failing rtp2.sh fails the step (see py/ov_plan.RTP_OFF)
-- a12-97 (A1): every route_policy `enabled` at '0' before rtp2.sh is pinned to '0' again after it (GL's setup_instance_via.lua set the
-- global switch back to '1' after a return to GL; see py/ov_plan _RP_ZERO / _RP_PIN)
local RP_ZERO=[[z=$(uci -q -X show route_policy 2>/dev/null | sed -n "s/^\(route_policy[.][A-Za-z0-9_]*[.]enabled\)=.0.$/\1/p"); ]]
local RP_PIN='for k in route_policy.global.enabled $z; do uci set $k=0 || exit 1; done; uci commit route_policy || exit 1; '
M.RTP_OFF=rtp_set('0')..'if [ -f '..M.GL_BOOTED..' ]; then '..RP_ZERO..M.GL_RTP..' not_reload_network || exit 1; '..RP_PIN..'fi; rm -f '..M.GL_BOOTED
-- F80-2: GL's cleaner again when the marker may be gone already (see py/ov_plan.RTP_OFF_AGAIN)
M.RTP_OFF_AGAIN=rtp_set('0')..'if [ -x '..M.GL_RTP..' ]; then mkdir -p /tmp/run && touch '..M.GL_BOOTED..' || exit 1; '..RP_ZERO..
  M.GL_RTP..' not_reload_network || exit 1; '..RP_PIN..'fi; rm -f '..M.GL_BOOTED
local BOOT_MARK='mkdir -p /tmp/resolv.conf.d /tmp/hosts.vpn && touch '..M.GL_BOOTED
function M.rtp_on(booted,run)
  local tail='true'
  if booted then tail=BOOT_MARK..(run and (' && '..M.GL_RTP..' not_reload_network') or '') end
  return rtp_set('1')..tail
end
M.TAKE_ITEMS={'hotplug','links','auto','clients','rules','rtp','marker','netrules','iprules','hooks','fwrule','cron','services','leftovers'}  -- a12-84: the last five = FULL_ITEMS (see py)
-- -73 indep: every GL VPN rule that is on goes off too (see py/ov_plan RULE_SEC / rules_text / rules_on / gl_rules)
local function rule_sec_ok(n)
  if type(n)~='string' then return false end
  local d=n:match('^@rule%[(%d+)%]$')
  if d then return #d<=3 end
  return #n>=1 and #n<=40 and string.find(n,'^[A-Za-z0-9_]+$')~=nil
end
M.rule_sec_ok=rule_sec_ok
function M.rules_text(names,value)
  local o={}
  for _,n in ipairs(names or {}) do if rule_sec_ok(n) then o[#o+1]="set route_policy."..n..".enabled='"..value.."'\n" end end
  return table.concat(o)..'commit route_policy\n'
end
function M.rules_on(sections)
  local out={}
  for _,s in ipairs(sections or {}) do
    local n=(s['.type']=='rule' and s.enabled=='1') and s['.name'] or nil
    local d=type(n)=='string' and string.match(n,'^anon_rule_(%d+)$') or nil
    if d and #d<=3 then n='@rule['..tonumber(d)..']' end  -- GL's anonymous rule back to the uci form (see py rules_on)
    if rule_sec_ok(n) then out[#out+1]=n end
  end
  table.sort(out)
  return out
end
-- Nano indep p3 X3: {rule: its GL client} of the rules on now; the return checks it (see py rules_via / rules_on_script)
local function client_ok(v) return I.wg_client(v) or I.ovpn_client(v) end
function M.rules_via(sections)
  local out={}
  for _,s in ipairs(sections or {}) do
    local n=(s['.type']=='rule' and s.enabled=='1') and s['.name'] or nil
    local v=s.via
    if type(n)=='string' and type(v)=='string' and client_ok(v) then
      local d=string.match(n,'^anon_rule_(%d+)$')
      if d and #d<=3 then n='@rule['..tonumber(d)..']' end
      if rule_sec_ok(n) then out[n]=v end
    end
  end
  return out
end
-- F80-1: the GL clients that carry the LAN's main traffic, the carriers of a copy, the step «GL's way for the LAN is built» of the return and
-- its answer (see py/ov_plan rules_lan / gl_carriers / gl_path_step / gl_path_read)
function M.rules_lan(sections)
  local out={}
  for _,s in ipairs(sections or {}) do
    local v=(s['.type']=='rule' and s.enabled=='1') and s.via or nil
    if type(v)=='string' and client_ok(v) and I.rule_shape(s)=='pair' and not contains(out,v) then out[#out+1]=v end
  end
  table.sort(out)
  return out
end
function M.gl_carriers(b)
  local v=type(b)=='table' and b.lan or nil
  if type(v)~='table' or #v==0 then
    v={}
    if type(b)=='table' and type(b.rules_via)=='table' then for _,x in pairs(b.rules_via) do v[#v+1]=x end end
  end
  local out={}
  for _,i in ipairs(v) do if type(i)=='string' and client_ok(i) and not contains(out,i) then out[#out+1]=i end end
  table.sort(out)
  return out
end
M.GL_PATH_WAIT=80
M.GL_PATH_HOLD=3
local GL_PATH=
  [[u() { cut -d. -f1 /proc/uptime; }; ]]..
  [[c() { t=$(ip -4 route show table all 2>/dev/null | sed -n "s/^default .*dev $1 .*table \([0-9][0-9]*\).*/\1/p" | head -n 1); ]]..
  [=[[ -n "$t" ] || { echo table; return; }; ]=]..
  [[m=$(ip -4 rule show 2>/dev/null | sed -n "s/^.*fwmark \(0x[0-9a-f]*\)\/0x[0-9a-f]* lookup $t *$/\1/p" | head -n 1); ]]..
  [=[[ -n "$m" ] || { echo rule; return; }; ]=]..
  [=[p=; fw=; if command -v iptables >/dev/null 2>&1; then fw=nat; p=$(iptables -w 5 -t nat -S POSTROUTING 2>/dev/null) || fw=fwfail; fi; ]=]..
  [[case "$p" in *zone_*) ]]..
  [[case "$p" in *"-o $1 "*) ;; *) echo nat; return;; esac; ]]..
  [[iptables -w 5 -S 2>/dev/null | grep -q -e "_dest_ACCEPT -o $1 .*-j ACCEPT" || { echo forward; return; }; ]]..
  [[iptables -w 5 -t mangle -S 2>/dev/null | grep -q -e "_ROUTE_POLICY .*--set-xmark $m/" || { echo mark; return; };; ]]..
  [=[*) if command -v nft >/dev/null 2>&1; then n=$(nft list table inet fw4 2>/dev/null) || { echo fwfail; return; }; ]=]..
  [=[echo "$n" | grep -q "\"$1\"" || { echo nat; return; }; elif [ -n "$fw" ]; then echo $fw; return; fi;; esac; }; ]=]..
  [[b=$(u); k=0; r=0; while :; do @HOOK@miss=; late=; ]]..
  [[for i in @IFS@; do x=$(c $i); [ -z "$x" ] || { miss="$miss,$i:$x"; [ "$x" != table ] || late="$late,$i"; }; done; ]]..
  [=[[ ! -e /tmp/run/rtp2.lock ] || miss="$miss,rtp2"; ]=]..
  [[ps w 2>/dev/null | grep -q -e "[f]w3 " -e "[r]tp2[.]sh i" && miss="$miss,firewall"; ]]..
  [[if [ -z "$miss" ]; then k=$((k+1)); else k=0; fi; s=$(($(u)-b)); ]]..
  [=[[ $k -ge @HOLD@ ] && { r=1; break; }; [ $s -ge @WAIT@ ] && break; sleep 1; done; ]=]..
  [[echo "ready=$r seconds=$s late=${late#,} miss=${miss#,}" >"@FILE@"; [ -x ]]..M.GL_RTP..[[ ]; exit 0]]
local function put(s,k,v) return (string.gsub(s,'@'..k..'@',function() return v end)) end
function M.gl_path_step(b,observed,path_file)
  local ifs=M.gl_carriers(b)
  if M.gl_rtp(b)==nil or #ifs==0 or type(path_file)~='string' or not string.find(path_file,'^[A-Za-z0-9_./-]+$') then return nil end
  local hook=''
  if type(observed)=='table' and observed.ipt_present==true then
    hook='(iptables -w 5 -t nat -S '..M.IPT_POST..' && { '..M.IPT_HOOKS[3]..'; }) >/dev/null 2>&1; '
  end
  local text=put(put(put(GL_PATH,'HOOK',hook),'IFS',table.concat(ifs,' ')),'HOLD',tostring(M.GL_PATH_HOLD))
  local st=cmd({'sh','-c',put(put(text,'WAIT',tostring(M.GL_PATH_WAIT)),'FILE',path_file)})
  st.ok_rc={0,127}  -- a wait cut by the command deadline never fails the return
  return st
end
function M.gl_path_read(text)
  local r,s,late,miss=string.match(type(text)=='string' and text or '','^ready=([01]) seconds=(%d+) late=([a-z0-9,]*) miss=([a-z0-9,:]*)%s*$')
  if not r or #s>6 then return nil end
  local l={}
  for x in string.gmatch(late,'[^,]+') do l[#l+1]=x end
  return {ready=(r=='1'),seconds=tonumber(s),late=l,miss=miss}
end
-- owner 26.11 (14): the confirmation of GL's VPN that ends the hold of the module's block (see py _GL_HOLD / gl_hold_cmd)
local GL_HOLD=string.sub(GL_PATH,1,(string.find(GL_PATH,'b=$(u); k=0;',1,true))-1)..
  [[r=; miss=; for i in @IFS@; do x=$(c $i); if [ -z "$x" ]; then for a in @TARGETS@; do ]]..
  [=[if ping -c 1 -W 1 -I $i $a >/dev/null 2>&1; then r=$i; break; fi; done; [ -n "$r" ] && break; x=probe; fi; ]=]..
  [[miss="$miss,$i:$x"; done; echo "ready=${r:--} miss=${miss#,}"; exit 0]]
local function ipv4(a)
  if type(a)~='string' then return false end
  local p={string.match(a,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')}
  if #p~=4 then return false end
  for _,x in ipairs(p) do if #x>3 or tonumber(x)>255 or (#x>1 and string.sub(x,1,1)=='0') then return false end end
  return true
end
function M.gl_hold_devs(b,names)
  local set,out={},{}
  local function add(i) if type(i)=='string' and client_ok(i) and not set[i] then set[i]=true;out[#out+1]=i end end
  if M.gl_backup_ok(b) then
    for _,i in ipairs(M.gl_carriers(b)) do add(i) end
    for _,i in ipairs(b.up or {}) do add(i) end
    for _,i in ipairs(M.gl_auto_clients(b)) do add(i) end
  end
  if #out==0 then for _,i in ipairs(names or {}) do add(i) end end
  table.sort(out)
  return out
end
-- a12-83 R82-03: why holding our block until GL's VPN would wait for nothing -> 'none' | 'off' | nil (see py gl_hold_none)
function M.gl_hold_none(b,names)
  if type(names)~='table' then return nil end
  local any=false
  for _,n in ipairs(names) do if type(n)=='string' and client_ok(n) then any=true end end
  if not any then return 'none' end
  if M.gl_backup_ok(b) and #M.gl_hold_devs(b,{})==0 then return 'off' end
  return nil
end
function M.gl_hold_cmd(devs,targets)
  local ifs,tg={},{}
  for _,i in ipairs(devs or {}) do if type(i)=='string' and client_ok(i) then ifs[#ifs+1]=i end end
  for _,a in ipairs(targets or {}) do if ipv4(a) and #tg<2 then tg[#tg+1]=a end end
  if #ifs==0 or #tg==0 then return nil end
  return {'sh','-c',put(put(GL_HOLD,'IFS',table.concat(ifs,' ')),'TARGETS',table.concat(tg,' '))}
end
function M.gl_hold_budget(devs,targets)  -- Nano n82mode X3: the check's own deadline (see py)
  local n,m=0,0
  for _,i in ipairs(devs or {}) do if type(i)=='string' and client_ok(i) then n=n+1 end end
  for _,a in ipairs(targets or {}) do if ipv4(a) and m<2 then m=m+1 end end
  return 5+2*n*m
end
function M.gl_hold_read(text)
  local r,miss=string.match(type(text)=='string' and text or '','^ready=([a-z0-9-]+) miss=([a-z0-9,:]*)%s*$')
  if not r or #r>20 then return nil end
  return {ready=(r~='-') and r or nil,miss=miss}
end
function M.rules_on_script(names,via)
  local o={}
  for _,n in ipairs(names or {}) do
    local v=(via or {})[n]
    if rule_sec_ok(n) and type(v)=='string' and client_ok(v) then
      o[#o+1]='[ "$(uci -q get "route_policy.'..n..'.via")" = "'..v..'" ] && uci set "route_policy.'..n..'.enabled=1"; '
    end
  end
  return table.concat(o)..'uci commit route_policy'
end

function M.gl_rules(b)
  local r=type(b)=='table' and b.rules or nil
  if type(r)~='table' then return nil end
  local out={}
  for _,n in ipairs(r) do if rule_sec_ok(n) then out[#out+1]=n end end
  return out
end

function M.gl_rtp(b)
  local r=type(b)=='table' and b.rtp or nil
  if type(r)=='table' and r.enabled=='1' and type(r.booted)=='boolean' then return r end
  return nil
end

function M.gl_backup(network_sections,links,up,hotplug,rtp,rules,via,init,lan,full)
  local clients,names={},{}
  for _,s in ipairs(network_sections or {}) do
    local name=s['.name']
    if s['.type']=='interface' and type(name)=='string' and (s.proto=='wgclient' or s.proto=='ovpnclient')
        and (I.wg_client(name) or I.ovpn_client(name)) then
      local auto=s.auto
      clients[#clients+1]={iface=name,auto=(auto=='0' or auto=='1') and auto or nil}
    end
  end
  table.sort(clients,function(a,b) return a.iface<b.iface end)
  for i,c in ipairs(clients) do names[i]=c.iface end
  local l,u={},{}
  for _,x in ipairs(links or {}) do
    if type(x)=='string' and string.find(x,'^[SK]%d%dvpn%-client$') then l[#l+1]=x end
  end
  for _,x in ipairs(up or {}) do if contains(names,x) then u[#u+1]=x end end
  table.sort(l);table.sort(u)
  local b={schema=1,clients=clients,links=l,up=u,hotplug=(hotplug==true)}
  if type(rtp)=='table' and rtp.enabled=='1' then b.rtp={enabled='1',booted=(rtp.booted==true)} end
  if init==false then b.init=false;b.links={} end  -- -73 indep: GL's VPN service script is gone (see py)
  if type(rules)=='table' then  -- -73 indep: the GL VPN rules on now (see py gl_backup)
    local r={}
    for _,n in ipairs(rules) do if rule_sec_ok(n) then r[#r+1]=n end end
    table.sort(r)
    b.rules=r
    if type(via)=='table' then  -- Nano indep p3 X3: the client of every taken rule
      local rv={}
      for _,n in ipairs(r) do if type(via[n])=='string' then rv[n]=via[n] end end
      b.rules_via=rv
    end
    if type(lan)=='table' and #lan>0 then  -- F80-1: the clients that carry the LAN (see py)
      local lv={};for k,x in ipairs(lan) do lv[k]=x end
      table.sort(lv)
      b.lan=lv
    end
  end
  if full==true then b.full=true end  -- a12-84: the rest of GL's VPN family is taken too (see py)
  return b
end

function M.gl_backup_ok(b)
  return type(b)=='table' and b.schema==1 and type(b.clients)=='table' and type(b.links)=='table' and type(b.up)=='table'
end

-- A81-08: the copy of the EMERGENCY return to GL (the owner's button, no copy reads: VPN-OWN-225) - see py gl_backup_emergency
function M.gl_backup_emergency(init)
  local b={schema=1,clients={},links=init and {'S95vpn-client'} or {},up={},hotplug=true,rules={},emergency=true}
  if not init then b.init=false end
  return b
end

local function uci_off(b)
  local o={}
  for _,c in ipairs(b.clients) do o[#o+1]=string.format("set network.%s.auto='0'\n",c.iface) end
  return table.concat(o)..'commit network\n'
end
local function uci_on(b)
  local o={}
  for _,c in ipairs(b.clients) do
    if c.auto==nil then o[#o+1]=string.format('delete network.%s.auto\n',c.iface)
    else o[#o+1]=string.format("set network.%s.auto='%s'\n",c.iface,c.auto) end
  end
  return table.concat(o)..'commit network\n'
end

-- a12-73 stand (24.11 23:40): GL's VPN rules of uci network (novpn_to_main 6000, vpn_leak_block 9910, vpn_block_*_leak 9920,
-- main_static_net 800) go to the module's neutral file and come back exactly at the return (see py NETRULES_OFF / NETRULES_ON)
M.NETRULES_OFF=[[f=/etc/homensai-ov/gl-neutral/network-rules
mkdir -p /etc/homensai-ov/gl-neutral
uci -q show network | grep -E '^network\.(novpn_to_main|vpn_leak_block|vpn_block_[A-Za-z0-9_]+_leak|main_static_net)[.=]' > "$f.now"
touch "$f" || exit 1
for s in $(sed -n 's/^network\.\([A-Za-z0-9_]*\)=rule$/\1/p' "$f.now"); do
  grep -q "^network\.$s=" "$f" || grep -E "^network\.$s[.=]" "$f.now" >> "$f" || exit 1
  uci -q delete "network.$s"
done
rm -f "$f.now"
uci commit network
]]
function M.netrule_sec(n)  -- = the grep of NETRULES_OFF (see py NETRULE_SEC)
  return type(n)=='string' and (n=='novpn_to_main' or n=='vpn_leak_block' or n=='main_static_net' or string.match(n,'^vpn_block_[%w_]+_leak$')~=nil)
end
M.NETRULES_HEAL=M.NETRULES_OFF..'ubus call network reload\n'  -- Nano a73-netrules X1: the healer (see py)
M.NETRULES_ON=[[f=/etc/homensai-ov/gl-neutral/network-rules
if [ -s "$f" ]; then
  sed 's/^/set /' "$f" | uci batch && uci commit network && rm -f "$f" && ubus call network reload || exit 1
fi
rm -f "$f"
]]

-- a12-84 (owner 26.11 18:12, THE MAIN GOAL): GL's VPN off COMPLETELY - the rest of GL's VPN family: its iptables hooks, its fw3 VPN rules,
-- its mptun cron line, the init links of its VPN-family services, the DNS leftovers of its clients (see py ov_plan FULL_LIB: the texts are
-- the same bytes; the state before lies in the neutral folder on flash, the return gives back what the records say)
M.FULL_ITEMS={'hooks','fwrule','cron','services','leftovers'}
M.FULL_NO_BACKOFF={'hooks','fwrule','cron','leftovers'}
M.FULL_TAKE={'hooks','fwrule','cron','services'}  -- a12-86 Nano n86left X1: the leftovers are the healer's only (see py)
M.FULL_READ_TIMEOUT=15  -- F84-01: the family is bounded inside the daemon's tick (see py)
M.FULL_ITEM_TIMEOUT=20
function M.gl_heal_batch(due)  -- F84-01: services alone first, else the cheap items together (see py)
  if contains(due or {},'services') then return {'services'} end
  local cheap={}
  for _,i in ipairs(M.FULL_NO_BACKOFF) do if contains(due or {},i) then cheap[#cheap+1]=i end end
  return cheap
end
M.GL_FULL_DIR='/etc/homensai-ov/gl-neutral'
M.FULL_RECORDS={hooks={'ipt-hooks'},fwrule={'fw-rules','ipt-fw'},cron={'cron/.taken'},services={'services'}}
M.FULL_RECORD_NAMES={'ipt-hooks','fw-rules','ipt-fw','cron/.taken','services'}
-- nanohigh H29: a record of what was taken from GL is synced before and after its rename (rec_put, see py FULL_LIB)
M.FULL_LIB=[==[R=${HV_ROOT:-}
G=$R/etc/homensai-ov/gl-neutral
T=$R/tmp/hv-gl-full.$$
r=0
NH=0; NF=0; NC=0; NL=; NS=; NK=; NX=0; NB=0
FWRE='explict_vpn_drop_wan_leaked|[A-Za-z0-9_]+_drop_leaked_(adg)?dns'
FWK="--comment \"!fw3: ($FWRE)\""
HOOKRE=' -A (PREROUTING|INPUT|OUTPUT|POSTROUTING|FORWARD) (.* )?-j (VPN_PREROUTING_HOOK|LOCAL_POLICY|POST_ROUTE_POLICY|ROUTE_POLICY|policy_output|policy_redirect|pre_dns_deal_conn_zone|out_dns_deal_conn_zone)$| -A POSTROUTING .*-m mark ! --mark 0x0/0xf000 .*-j TCPMSS --clamp-mss-to-pmtu$'
BODYRE=' -A (POST_ROUTE_POLICY|vpn_in_new_mark|TUNNEL[0-9]+_ROUTE_POLICY|policy_redirect|pre_dns_deal_conn_zone|out_dns_deal_conn_zone) | -A ROUTE_POLICY (.* )?-j TUNNEL[0-9]+_ROUTE_POLICY$'
SVC='openvpn openvpn_init_tap_s2s gl_s2s tor zerotier tailscale mptun'
REMOTE='tailscale zerotier'
CRON='aw_arp_scan'
CRONRE='get_arp_scan_ret'
CE=$R/etc/gl_crontabs/crontabs.d
CT=$R/tmp/gl_crontabs
fw4() { [ -e "$R/sbin/fw4" ]; }
fw_busy() { pgrep -x fw3 >/dev/null 2>&1; }
rec_put() {
  { sync -f "$1.new" 2>/dev/null || sync; } && mv "$1.new" "$1" && { sync -f "$1" 2>/dev/null || sync; }
}
rec_add() {
  { [ ! -e "$1" ] || cat "$1"; printf '%s\n' "$2"; } >"$1.new" && rec_put "$1" || r=1
}
ipt_scan() {
  if [ ! -e "$T" ]; then
    for c in iptables ip6tables; do
      command -v $c >/dev/null 2>&1 || continue
      for t in mangle nat raw filter; do
        $c -w 2 -t $t -S 2>/dev/null | awk -v c=$c -v t=$t '/^-A /{n[$2]++; print c " " t " " n[$2] " " $0}'
      done
    done >"$T"
  fi
  grep -E -- "$1" "$T"
}
ipt_off() {
  ipt_scan "$2" >"$T.cur"
  if [ ! -e "$1" ]; then cp "$T.cur" "$1.new" && rec_put "$1" || r=1
  elif [ -n "$3" ]; then
    while read -r c t i x; do cut -d' ' -f1,2,4- "$1" | grep -qxF -e "$c $t $x" || rec_add "$1" "$c $t $i $x"; done <"$T.cur"
  fi
  n=0
  while read -r c t i x; do
    n=$((n + 1))
    eval "$c -w 5 -t $t -D ${x#-A }" 2>/dev/null || r=1
  done <"$T.cur"
  rm -f "$T.cur"
}
body_idle() {
  grep -qE '"mode": *"(on|enabling)"' "$R/etc/homensai-ov/mode.json" 2>/dev/null || return 1
  [ ! -e "$R/tmp/run/vpn-client-booted" ] || return 1
  rm -f "$T"
  [ -z "$(ipt_scan "$HOOKRE")" ]
}
body_off() {
  NB=0
  body_idle || return 0
  ipt_scan "$BODYRE" >"$T.body"
  fl=
  while read -r c t i x; do
    ch=${x#-A }; ch=${ch%% *}
    case "$ch" in ''|*[!A-Za-z0-9_-]*) continue ;; esac
    NB=$((NB + 1))
    if [ "$ch" = ROUTE_POLICY ]; then
      eval "$c -w 5 -t $t -D ${x#-A }" 2>/dev/null || r=1
      continue
    fi
    case " $fl " in *" $c:$t:$ch "*) continue ;; esac
    fl="$fl $c:$t:$ch"
    $c -w 5 -t $t -F "$ch" 2>/dev/null || r=1
  done <"$T.body"
  rm -f "$T.body" "$T"
}
ipt_on() {
  [ -e "$1" ] || return 0
  b=0
  : >"$T.skip"
  while read -r c t i x; do
    case "$c" in iptables|ip6tables) ;; *) continue ;; esac
    case "$t" in mangle|nat|raw|filter) ;; *) continue ;; esac
    case "$i" in ''|*[!0-9]*) continue ;; esac
    command -v $c >/dev/null 2>&1 || continue
    ch=${x#-A }; ch=${ch%% *}; s=${x#-A $ch}
    case "$ch" in ''|*[!A-Za-z0-9_-]*) continue ;; esac
    eval "$c -w 5 -t $t -C $ch $s" 2>/dev/null && continue
    j=$(printf '%s\n' "$x" | sed -n 's/.* -j \([A-Za-z0-9_]*\).*/\1/p')
    case "$j" in ''|ACCEPT|DROP|REJECT|RETURN|MARK|CONNMARK|TCPMSS|REDIRECT|DNAT|SNAT|MASQUERADE|LOG|CT|NOTRACK) ;;
      *) if ! $c -w 5 -t $t -S "$j" >/dev/null 2>&1; then echo "$c $t $ch" >>"$T.skip"; continue; fi ;; esac
    k=$(grep -c -x -F -e "$c $t $ch" "$T.skip")
    i=$((i - k)); [ "$i" -ge 1 ] || i=1
    n=$($c -w 5 -t $t -S $ch 2>/dev/null | grep -c '^-A ')
    [ "$i" -le $((n + 1)) ] || i=$((n + 1))
    eval "$c -w 5 -t $t -I $ch $i $s" 2>/dev/null || b=1
  done <"$1"
  rm -f "$T.skip"
  [ "$b" = 1 ] && r=1 || rm -f "$1"
}
fw_secs() {
  uci -q show firewall 2>/dev/null | sed -n 's/^firewall\.\([A-Za-z0-9_]*\)=rule$/\1/p' | grep -E "^($FWRE)\$"
}
fw_off() {
  f=$G/fw-rules
  s0=$(fw_secs)
  for s in $s0; do
    grep -q "^$s " "$f" 2>/dev/null && continue
    v=$(uci -q get "firewall.$s.enabled") || v=-
    rec_add "$f" "$s ${v:--}"
  done
  ch=
  for s in $s0; do
    [ "$(uci -q get "firewall.$s.enabled")" = 0 ] && continue
    NF=$((NF + 1))
    uci set "firewall.$s.enabled=0" && ch=1 || r=1
  done
  [ -z "$ch" ] || uci commit firewall || r=1
  ipt_off "$G/ipt-fw" "$FWK" merge
  NF=$((NF + n))
}
fw_on() {
  f=$G/fw-rules
  [ -e "$f" ] || return 0
  ch=
  while read -r s v; do
    case "$s" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    case "$v" in 0|1|-) ;; *) continue ;; esac
    uci -q get "firewall.$s" >/dev/null 2>&1 || continue
    if [ "$v" = - ]; then uci -q delete "firewall.$s.enabled"; else uci set "firewall.$s.enabled=$v" || r=1; fi
    ch=1
  done <"$f"
  if [ -n "$ch" ] && ! uci commit firewall; then r=1; return 0; fi
  rm -f "$f"
}
cron_off() {
  d=$G/cron
  [ -d "$d" ] || mkdir -p "$d" || { r=1; return 0; }
  first=
  if [ ! -e "$d/.taken" ]; then first=1; touch "$d/.taken" || { r=1; return 0; }; fi
  for m in $CRON; do
    p=$CT/crontabs.d/$m
    [ -e "$p" ] || continue
    NC=$((NC + 1))
    if [ -e "$d/tmp.$m" ]; then rm -f "$p" || r=1; else mv "$p" "$d/tmp.$m" || r=1; fi
  done
  if [ -f "$CT/root" ] && grep -q -e "$CRONRE" "$CT/root"; then
    NC=$((NC + 1))
    if [ -n "$first" ]; then grep -e "$CRONRE" "$CT/root" >"$d/root.lines.new" && mv "$d/root.lines.new" "$d/root.lines" || r=1; fi
    grep -v -e "$CRONRE" "$CT/root" >"$CT/root.hv"
    mv "$CT/root.hv" "$CT/root" || r=1
  fi
}
cron_on() {
  d=$G/cron
  [ -d "$d" ] || return 0
  b=0
  for m in $CRON; do
    if [ -e "$d/etc.$m" ]; then
      mkdir -p "$CE"
      if [ -e "$CE/$m" ]; then rm -f "$d/etc.$m"; else mv "$d/etc.$m" "$CE/$m" && { sync -f "$CE/$m" 2>/dev/null || sync; } || b=1; fi
    fi
    if [ -e "$d/tmp.$m" ]; then
      if [ -d "$CT/crontabs.d" ] && [ ! -e "$CT/crontabs.d/$m" ]; then mv "$d/tmp.$m" "$CT/crontabs.d/$m" || b=1; else rm -f "$d/tmp.$m"; fi
    fi
  done
  if [ -s "$d/root.lines" ] && [ -d "$CT" ]; then
    {
      [ ! -f "$CT/root" ] || cat "$CT/root"
      while IFS= read -r l; do grep -qxF -e "$l" "$CT/root" 2>/dev/null || printf '%s\n' "$l"; done <"$d/root.lines"
    } >"$CT/root.hv" && mv "$CT/root.hv" "$CT/root" || b=1
  fi
  [ "$b" = 1 ] && r=1 || rm -rf "$d"
}
svc_running() {
  ubus call service list "{\"name\":\"$1\"}" 2>/dev/null | grep -q '"running": *true'
}
svc_links() {
  ls "$R/etc/rc.d" 2>/dev/null | grep -E "^[SK][0-9]{1,3}$1\$"
}
svc_kept() {
  case " $REMOTE " in *" $1 "*) uci -q show "$1" 2>/dev/null | grep -qE "^$1\.[^.=]+\.enabled?='?1'?\$" ;; *) return 1 ;; esac
}
svc_stop() {
  if [ "$1" = openvpn ]; then
    ubus call service delete "{\"name\":\"openvpn\"}" >/dev/null 2>&1
  else
    "$R/etc/init.d/$1" stop </dev/null >/dev/null 2>&1
  fi
}
svc_off() {
  f=$G/services
  [ -e "$f" ] || : >"$f" || { r=1; return 0; }
  for s in $SVC; do
    if svc_kept "$s"; then NK="$NK$s,"; continue; fi
    if [ -e "$R/etc/init.d/$s" ] && svc_running "$s"; then
      [ "${strict:-0}" = 1 ] || grep -qx "run $s" "$f" || rec_add "$f" "run $s"
      svc_stop "$s"
      ! svc_running "$s" || r=1
      NS="$NS$s,"
    fi
    for l in $(svc_links "$s"); do
      grep -qx "link $l" "$f" || rec_add "$f" "link $l"
      rm -f "$R/etc/rc.d/$l" || r=1
      NL="$NL$l,"
    done
  done
}
svc_on() {
  f=$G/services
  [ -e "$f" ] || return 0
  b=0
  while read -r k v; do
    case "$v" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    s=$(echo "$v" | sed 's/^[SK][0-9]*//')
    [ "$k" = link ] && [ "$s" != "$v" ] && [ -e "$R/etc/init.d/$s" ] || continue
    [ -e "$R/etc/rc.d/$v" ] || ln -s "../init.d/$s" "$R/etc/rc.d/$v" || b=1
  done <"$f"
  while read -r k v; do
    case "$v" in ''|*[!A-Za-z0-9_]*) continue ;; esac
    [ "$k" = run ] && [ -e "$R/etc/init.d/$v" ] || continue
    svc_running "$v" || "$R/etc/init.d/$v" start </dev/null >/dev/null 2>&1 || b=1
  done <"$f"
  [ "$b" = 1 ] && r=1 || rm -f "$f"
}
dns_confs() {
  for q in $(pidof dnsmasq 2>/dev/null); do
    tr '\0' '\n' <"$R/proc/$q/cmdline" 2>/dev/null |
      awk 'p { print; p = 0 } /^-C$/ { p = 1 } /^--conf-file=/ { sub(/^--conf-file=/, ""); print }'
  done
}
left_ok() {
  grep -qE '"mode": *"on"' "$R/etc/homensai-ov/mode.json" 2>/dev/null || return 1
  m=${1##*/}; m=${m#dnsmasq.d.}; m=${m#resolv.conf.}; m=${m#dnsmasq.conf.}
  case "$m" in wgclient[0-9]*|ovpnclient[0-9]*) ;; *) return 1 ;; esac
  case "$m" in *[!a-z0-9]*) return 1 ;; esac
  [ -n "$(find "$1" -maxdepth 0 -mmin +5 2>/dev/null)" ] || return 1
  if uci -q get "network.$m" >/dev/null 2>&1; then [ "$(uci -q get "network.$m.auto")" = 0 ] || return 1; fi
  [ ! -e "$R/sys/class/net/$m" ] || return 1
  [ "$(ubus call "network.interface.$m" status 2>/dev/null | jsonfilter -e @.up 2>/dev/null)" != true ] || return 1
  for c in $(dns_confs); do
    [ "$c" != "${1#$R}" ] || return 1
    ! grep -qsF -e "${1#$R}" "$R$c" || return 1
  done
  return 0
}
left_list() {
  for p in "$R"/tmp/dnsmasq.d.* "$R"/tmp/resolv.conf.d/resolv.conf.* "$R"/var/etc/dnsmasq.conf.*; do
    [ -e "$p" ] && left_ok "$p" && echo "$p"
  done
}
left_off() {
  for p in $(left_list); do
    left_ok "$p" || continue
    NX=$((NX + 1)); rm -rf "$p" || r=1
  done
}
]==]
M.FULL_OFF_MAIN=[==[rm -f "$T"
mkdir -p "$G" "$R/tmp" || exit 1
k=0
while fw_busy && [ $k -lt 10 ]; do sleep 1; k=$((k + 1)); done
for it in $items; do
  case "$it" in
    hooks) if fw4; then NH=unread; else ipt_off "$G/ipt-hooks" "$HOOKRE"; NH=$n; body_off; NH=$((NH + NB)); fi ;;
    fwrule) fw_off ;;
    cron) cron_off ;;
    services) svc_off ;;
    leftovers) left_off ;;
  esac
done
rm -f "$T"
NL=${NL%,}; NS=${NS%,}; NK=${NK%,}
echo "hooks=$NH fwrule=$NF cron=$NC links=${NL:--} stopped=${NS:--} kept=${NK:--} leftovers=$NX"
[ "$strict" = 1 ] || exit 0
exit $r
]==]
M.FULL_ON_MAIN=[==[rm -f "$T"
for it in $items; do
  case "$it" in
    services) svc_on ;;
    fwrule) fw_on; ipt_on "$G/ipt-fw" ;;
    cron) cron_on ;;
    hooks) ipt_on "$G/ipt-hooks" ;;
  esac
done
rm -f "$T"
left=
for k in ipt-hooks fw-rules ipt-fw cron/.taken services; do [ ! -e "$G/$k" ] || left="$left$k,"; done
left=${left%,}
echo "left=${left:--}"
exit 0
]==]
M.FULL_READ=M.FULL_LIB..[==[rm -f "$T"
if fw_busy; then echo busy; exit 0; fi
if fw4; then echo "N hooks"; else
  ipt_scan "$HOOKRE" | sed 's/^/H /'
  if body_idle; then ipt_scan "$BODYRE" | sed 's/^/B /'; fi
fi
ipt_scan "$FWK" | sed 's/^/F /'
for s in $(fw_secs); do [ "$(uci -q get "firewall.$s.enabled")" = 0 ] || echo "U $s"; done
for m in $CRON; do
  [ ! -e "$CT/crontabs.d/$m" ] || echo "C tmp.$m"
done
! grep -q -e "$CRONRE" "$CT/root" 2>/dev/null || echo "C root"
for s in $SVC; do
  if svc_kept "$s"; then echo "K $s"; continue; fi
  svc_links "$s" | sed 's/^/L /'
  [ ! -e "$R/etc/init.d/$s" ] || ! svc_running "$s" || echo "R $s"
done
left_list | sed 's/^/X /'
rm -f "$T"
echo E
]==]
local FULL_KIND={H='hooks',B='hooks',F='fwrule',U='fwrule',C='cron',L='services',R='services',X='leftovers'}
local function count(v) return (type(v)=='number' and v==math.floor(v)) and v or 0 end
function M.gl_full(b) return type(b)=='table' and b.full==true end
local function full_items(items)
  local o={}
  for _,i in ipairs(M.FULL_ITEMS) do if contains(items or {},i) then o[#o+1]=i end end
  return table.concat(o,' ')
end
function M.full_off_text(items,strict)  -- see py full_off_text
  return 'items="'..full_items(items)..'"\nstrict='..(strict and '1' or '0')..'\n'..M.FULL_LIB..M.FULL_OFF_MAIN
end
function M.full_on_text(items)  -- see py full_on_text
  return 'items="'..full_items(items or M.FULL_ITEMS)..'"\n'..M.FULL_LIB..M.FULL_ON_MAIN
end
function M.full_facts(text)  -- see py full_facts
  local lines,done={},false
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    lines[#lines+1]=line
    if line=='E' then done=true end
  end
  if not done then return nil end
  local out={}
  for _,i in ipairs(M.FULL_ITEMS) do out[i]=0 end
  local kept,unread={},{}
  for _,line in ipairs(lines) do
    local k=string.sub(line,2,2)==' ' and FULL_KIND[string.sub(line,1,1)] or nil
    if k then out[k]=out[k]+1
    elseif line=='K tailscale' or line=='K zerotier' then kept[#kept+1]=string.sub(line,3) end  -- F84-03 (see py)
  end
  for _,line in ipairs(lines) do if line=='N hooks' then out.hooks=nil;unread={'hooks'} end end  -- F84-08: fw4, not read (see py)
  table.sort(kept)
  out.kept,out.unread=kept,unread
  return out
end
local function last_match(text,fn)
  local lines={}
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do lines[#lines+1]=line end
  for k=#lines,1,-1 do
    local v=fn((string.gsub(lines[k],'^%s*(.-)%s*$','%1')))
    if v~=nil then return v end
  end
  return nil
end
function M.full_summary(text)  -- see py full_summary
  return last_match(text,function(l)
    local h,f,c,ln,st,kp,lo=string.match(l,
      '^hooks=(%w+) fwrule=(%d+) cron=(%d+) links=([%w_,%-]+) stopped=([%w_,%-]+) kept=([%w_,%-]+) leftovers=(%d+)$')
    if h==nil or (h~='unread' and (#h>6 or string.find(h,'%D'))) or #f>6 or #c>6 or #lo>6 or #ln>400 or #st>200 or #kp>200 then return nil end
    return {{'hooks',h=='unread' and h or tonumber(h)},{'fwrule',tonumber(f)},{'cron',tonumber(c)},{'links',ln},{'stopped',st},
      {'kept',kp},{'leftovers',tonumber(lo)}}
  end)
end
function M.full_left(text)  -- see py full_left
  return last_match(text,function(l)
    local v=string.match(l,'^left=([%w_.,/%-]+)$')
    if v==nil or #v>200 then return nil end
    local out={}
    if v~='-' then for x in string.gmatch(v,'[^,]+') do out[#out+1]=x end end
    return out
  end)
end

function M.gl_off_steps(b,again)  -- again (F80-2): after a return to GL that rolled back (see py)
  if not M.gl_backup_ok(b) then return {code=C('OWN-GL-BACKUP-BAD'),steps={},texts={}} end
  local steps={}
  if b.hotplug~=false then steps[#steps+1]=cmd({'sh','-c',HP_OFF},nil,{'sh','-c',HP_ON}) end  -- Nano a72-5 X3: a copy without the key too (idempotent)
  steps[#steps+1]=cmd({'uci','batch'},'uci:off',{'uci','batch'},'uci:on')
  if #b.links>0 then steps[#steps+1]=cmd({'/etc/init.d/vpn-client','disable'},nil,{'/etc/init.d/vpn-client','enable'}) end
  if b.init~=false then steps[#steps+1]=cmd({'/etc/init.d/vpn-client','stop'},nil,{'/etc/init.d/vpn-client','start'}) end
  for _,i in ipairs(b.up) do
    steps[#steps+1]=cmd({'ubus','call','network.interface.'..i,'down'},nil,{'ubus','call','network.interface.'..i,'up'})
  end
  for _,i in ipairs(again and M.gl_auto_clients(b) or {}) do
    local s=cmd({'ubus','call','network.interface.'..i,'down'}); s.ok_rc={0,4}; steps[#steps+1]=s
  end
  local texts={['uci:off']=uci_off(b),['uci:on']=uci_on(b)}
  local rl=M.gl_rules(b)
  if rl and #rl>0 then  -- -73 indep: every GL VPN rule that is on goes off (see py)
    texts['uci:rules-off'],texts['uci:rules-on']=M.rules_text(rl,'0'),M.rules_text(rl,'1')
    steps[#steps+1]=cmd({'uci','batch'},'uci:rules-off',{'uci','batch'},'uci:rules-on')
  end
  local r=M.gl_rtp(b)  -- a12-72e: last - GL's route policy goes by its own switch (the undo rebuilds it)
  if r~=nil then steps[#steps+1]=cmd({'sh','-c',again and M.RTP_OFF_AGAIN or M.RTP_OFF},nil,{'sh','-c',M.rtp_on(r.booted,true)}) end
  if rl~=nil or r~=nil then  -- a12-73 stand: GL's VPN rules in uci network go too (see py)
    texts['sh:netrules-off'],texts['sh:netrules-on']=M.NETRULES_OFF,M.NETRULES_ON
    steps[#steps+1]=cmd({'sh','-s'},'sh:netrules-off',{'sh','-s'},'sh:netrules-on')
  end
  -- -73 indep (stage V -72e: GL's ip rules 800/6000/9910/9920 and 12-13 dnsmasq survived): the kernel follows GL's config (see py)
  if rl~=nil or r~=nil then steps[#steps+1]=cmd({'ubus','call','network','reload'}) end
  for i,s in ipairs(steps) do s.phase='gl-off';s.n=i end
  return {code=C('OWN-PLAN-READY'),steps=steps,texts=texts}
end

-- Fable F-M2: the GL clients that GL brings up by itself after the return (uci auto not '0'), copy order, not up
function M.gl_auto_clients(b)
  local up,out={},{}
  for _,i in ipairs(b.up) do up[i]=true end
  for _,c in ipairs(b.clients) do if c.auto~='0' and not up[c.iface] then out[#out+1]=c.iface end end
  return out
end

-- a12-73 stand: the return starts a GL OpenVPN client -> our OpenVPN processes stop first (see py gl_ovpn_returns)
function M.gl_ovpn_returns(b)
  for _,i in ipairs(b.up) do if I.ovpn_client(i) then return true end end
  for _,i in ipairs(M.gl_auto_clients(b)) do if I.ovpn_client(i) then return true end end
  return false
end

-- a12-97 (C1): the hosts GL's running OpenVPN clients use, read right before the hand-off stops them (see py GL_OVPN_READ / gl_ovpn_hosts)
M.GL_OVPN_READ=[==[R=${HV_ROOT:-}
for p in $(pidof openvpn 2>/dev/null); do
  a=$(tr '\0' '\n' <"$R/proc/$p/cmdline" 2>/dev/null) || continue
  d=$(printf '%s\n' "$a" | awk 'p { print; exit } $0 == "--dev" { p = 1 }')
  case "$d" in ovpnclient[1-9]*) ;; *) continue ;; esac
  case "$d" in *[!a-z0-9]*) continue ;; esac
  echo "D $d"
  printf '%s\n' "$a" | awk 'p { print "R " $0; p = 0; next } $0 == "--remote" { p = 1 }'
  c=$(printf '%s\n' "$a" | awk 'p { print; exit } $0 == "--config" { p = 1 }')
  s=$(uci -q get "network.$d.config")
  u=
  [ -z "$s" ] || u=$(uci -q get "ovpnclient.$s.path")
  for f in "$c" "$u"; do
    case "$f" in /etc/openvpn/*|/var/etc/*|/tmp/*) ;; *) continue ;; esac
    case "$f" in *..*) continue ;; esac
    [ -f "$R$f" ] || continue
    sed -n 's/^[[:space:]]*remote[[:space:]][[:space:]]*\([^[:space:]#;]*\).*/R \1/p' "$R$f" | head -n 64
  done
done
echo E
]==]
M.GL_HOSTS_MAX=64
-- a12-104 (stand -103 toggle82): the GL OpenVPN processes after the hand-off - waited for, killed after GL_GONE_WAIT s (see py GL_OVPN_PIDS)
M.GL_OVPN_PIDS=[==[R=${HV_ROOT:-}
for p in $(pidof openvpn 2>/dev/null); do
  a=$(tr "\0" "\n" <"$R/proc/$p/cmdline" 2>/dev/null) || continue
  d=$(printf "%s\n" "$a" | awk "p { print; exit } \$0 == \"--dev\" { p = 1 }")
  case "$d" in ovpnclient[1-9]*) ;; *) continue ;; esac
  case "$d" in *[!a-z0-9]*) continue ;; esac
  echo "P $p $d"
  [ "$1" != kill ] || kill -9 "$p" 2>/dev/null
done
echo E
]==]
M.GL_GONE_WAIT=12
M.GL_GONE_POLL=0.5
function M.gl_ovpn_pids(text)  -- -> {pids, devs} (sorted, each once) or nil (the read did not complete), see py
  local lines,done={},false
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    lines[#lines+1]=line
    if line=='E' then done=true end
  end
  if not done then return nil end
  local pids,devs,seen={},{},{}
  for _,line in ipairs(lines) do
    local p,d=string.match(line,'^P ([1-9]%d*) (%S+)$')
    if p and #p<=7 and I.ovpn_client(d) then
      if not seen['P'..p] then seen['P'..p]=true;pids[#pids+1]=p end
      if not seen['D'..d] then seen['D'..d]=true;devs[#devs+1]=d end
    end
  end
  table.sort(pids,function(a,b) return tonumber(a)<tonumber(b) end);table.sort(devs)
  return {pids=pids,devs=devs}
end
local function gl_host_ok(h)
  return type(h)=='string' and #h>=1 and #h<=253 and string.find(h,'^[A-Za-z0-9.-]+$')~=nil
    and string.find(string.sub(h,1,1),'^[A-Za-z0-9]$')~=nil and string.find(string.sub(h,-1),'^[A-Za-z0-9]$')~=nil
end
M.gl_host_ok=gl_host_ok
function M.gl_ovpn_hosts(text)  -- -> {devs, hosts} (sorted, each once) or nil (the read did not complete)
  local lines,done={},false
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    lines[#lines+1]=line
    if line=='E' then done=true end
  end
  if not done then return nil end
  local devs,hosts,seen={},{},{}
  for _,line in ipairs(lines) do
    local k=string.sub(line,1,2)
    local v=(string.gsub(string.sub(line,3),'^%s*(.-)%s*$','%1'))
    if k=='D ' and I.ovpn_client(v) and not seen['D'..v] then seen['D'..v]=true;devs[#devs+1]=v
    elseif k=='R ' and gl_host_ok(v) and not seen['R'..v] and #hosts<M.GL_HOSTS_MAX then seen['R'..v]=true;hosts[#hosts+1]=v end
  end
  table.sort(devs);table.sort(hosts)
  return {devs=devs,hosts=hosts}
end

-- a12-106 (stand -105 R1 / D1g): the route wait of an interrupted return is left out when the hold confirms GL's VPN and no link of ours
-- exists (see py gl_hold_nowait)
function M.gl_hold_nowait(observed,interrupted,keep)
  local links=type(observed)=='table' and observed.links or nil
  return interrupted==true and keep~=nil and type(links)=='table' and #links==0
end
-- a12-106 (stand -105 E1): GL exactly as the copy recorded it - the hand-off took nothing (see py gl_untouched)
M.GL_UNTOUCHED_MARKS={'gl-neutral/99-vpn-client-tunnel-switch','gl-neutral/network-rules'}
local function auto_v(v) if v=='0' or v=='1' then return v end return nil end
function M.gl_untouched(b,facts,marks,records)
  if not M.gl_backup_ok(b) or b.emergency==true or (type(marks)=='table' and #marks>0) or (type(records)=='table' and #records>0) then
    return false
  end
  local f=type(facts)=='table' and facts or {}
  if type(f.auto)~='table' or type(f.links)~='table' or type(f.names)~='table' then return false end
  if b.hotplug==true and f.hotplug~=true then return false end
  if #b.links>0 then
    local a,c={},{}
    for i,x in ipairs(f.links) do a[i]=x end
    for i,x in ipairs(b.links) do c[i]=x end
    table.sort(a);table.sort(c)
    if #a~=#c then return false end
    for i=1,#a do if a[i]~=c[i] then return false end end
  end
  for _,c in ipairs(b.clients) do
    if not contains(f.names,c.iface) or auto_v(f.auto[c.iface])~=auto_v(c.auto) then return false end
  end
  local rl=M.gl_rules(b)
  if rl and #rl>0 then
    if type(f.rules_on)~='table' then return false end
    for _,n in ipairs(rl) do if not contains(f.rules_on,n) then return false end end
  end
  if M.gl_rtp(b)~=nil and f.rp~='1' then return false end
  return true
end
-- a12-107 (critic 107 HIGH-1): the items of GL that may still be taken by the module ({} = GL is whole: the RAM-only end of a return on a
-- read-only flash may lift the block) (see py gl_ro_taken)
function M.gl_ro_taken(b,facts,marks,records,glvpn)
  local ok=M.gl_backup_ok(b)
  if ok and M.gl_untouched(b,facts,marks,records) then return {} end
  local f=type(facts)=='table' and facts or {}
  local out={}
  if type(records)=='table' and #records>0 then out[#out+1]='records' end
  if type(marks)=='table' and #marks>0 then out[#out+1]='marks' end
  if ok then  -- the marker of GL's boot is RAM: not a flash item
    local g={}
    for k,v in pairs(f) do g[k]=v end
    g.full_records=nil
    for _,i in ipairs(M.gl_diff(b,g)) do if i~='marker' then out[#out+1]=i end end
  elseif glvpn==true and f.hotplug~=true then
    out[#out+1]='hotplug'
  end
  return out
end
function M.gl_untouched_steps(b,observed,keep)
  if not M.gl_backup_ok(b) then return {code=C('OWN-GL-BACKUP-BAD'),steps={},texts={}} end
  local steps,texts={},{}
  if keep==nil then
    local ifaces={};for k,x in ipairs(b.up) do ifaces[k]=x end
    steps[1]={kind='wait',wait='gl-route',seconds=M.GL_ROUTE_WAIT,all=M.GL_ROUTE_ALL,ifaces=ifaces,any_of=M.gl_auto_clients(b),
      late_default=true,phase='gl-restore'}
  end
  local tear=M.build(keep or {links={},peers={},routes={},rules={},owned={},lanes={}},observed)
  for k,v in pairs(tear.texts) do texts[k]=v end
  for _,s in ipairs(tear.steps) do steps[#steps+1]=s end
  for i,s in ipairs(steps) do s.n=i end
  return {code=C('OWN-GL-RESTORE'),steps=steps,texts=texts}
end
-- a12-107 ret (stand -106 toggle82 14:47: step 10 = the gl-route wait ran out, the owner's return rolled back into the own mode): with the
-- hold the steps of GL's readiness carry GL_SLOW_HOLD - the executor lets them pass into the hold (VPN-OWN-460), see py GL_SLOW_HOLD
M.GL_SLOW_HOLD='hold'
function M.gl_restore_steps(b,observed,interrupted,path_file,keep,names)  -- a12-98 G-01: names (see py)
  if not M.gl_backup_ok(b) then return {code=C('OWN-GL-BACKUP-BAD'),steps={},texts={}} end
  local steps={}
  steps[#steps+1]=cmd({'uci','batch'},'uci:on')
  if M.gl_full(b) then steps[#steps+1]=cmd({'sh','-s'},'sh:fwrules-on') end  -- a12-98 G-05: GL's fw3 VPN rules on in uci before any reload of GL
  local rl=M.gl_rules(b)
  local via=type(b.rules_via)=='table' and b.rules_via or nil
  if rl and #rl>0 and via~=nil then steps[#steps+1]=cmd({'sh','-c',M.rules_on_script(rl,via)})  -- Nano indep p3 X3 (see py)
  elseif rl and #rl>0 then steps[#steps+1]=cmd({'uci','batch'},'uci:rules-on') end  -- -73 indep: the rules that were on (see py)
  local r=M.gl_rtp(b)  -- a12-72e: the option and the marker back BEFORE `vpn-client start` (= rtp2.sh)
  if r~=nil then steps[#steps+1]=cmd({'sh','-c',M.rtp_on(r.booted,false)},nil,{'sh','-c',M.RTP_OFF}) end
  if rl~=nil or r~=nil then steps[#steps+1]=cmd({'sh','-s'},'sh:netrules-on') end  -- a12-73 stand: GL's uci network VPN rules back
  if #b.links>0 then steps[#steps+1]=cmd({'/etc/init.d/vpn-client','enable'}) end
  local hold=keep~=nil  -- a12-107 ret: GL's slow readiness belongs to the hold (see py GL_SLOW_HOLD)
  if b.init~=false then
    local s=cmd({'/etc/init.d/vpn-client','start'})
    if hold then s[M.GL_SLOW_HOLD]=true end
    steps[#steps+1]=s
  end
  local known=(type(names)=='table' and #names>0) and names or nil
  for _,i in ipairs(b.up) do  -- a12-73 stand: a client netifd no longer knows (ubus rc 4 Not found) never blocks the return
    local s=cmd({'ubus','call','network.interface.'..i,'up'})
    if known and contains(known,i) then s.ok_rc={0} else s.ok_rc={0,4} end  -- a12-98 G-01: rc 4 of a client uci knows fails (see py)
    if hold then s[M.GL_SLOW_HOLD]=true end
    steps[#steps+1]=s
  end
  local ifaces={};for k,x in ipairs(b.up) do ifaces[k]=x end  -- Ф1: the clients to see up
  -- Fable F-M2: none was up -> one of the clients GL starts by itself; none = no proven GL VPN route, kill switch stays
  -- a12-106: no route wait when nothing of ours carries and the hold confirms GL's VPN (see py gl_hold_nowait)
  if not M.gl_hold_nowait(observed,interrupted,keep) then
    steps[#steps+1]={kind='wait',wait='gl-route',seconds=M.GL_ROUTE_WAIT,all=M.GL_ROUTE_ALL,ifaces=ifaces,
      any_of=M.gl_auto_clients(b)}
    if hold then steps[#steps][M.GL_SLOW_HOLD]=true end  -- a12-107 ret: the wait running out goes on into the hold
  end
  -- Opus 22.11 OP-H1: nothing GL could bring up = the default route proves the original state; interrupted (found after a
  -- power cut / by the watchdog): the default route is accepted at the end in any case (see py/ov_plan)
  if interrupted then
    if steps[#steps].wait=='gl-route' then steps[#steps].late_default=true end
  else  -- F80-1: make before break (an interrupted return has no carrier of ours to keep the LAN on)
    steps[#steps+1]=M.gl_path_step(b,observed,path_file)
  end
  -- a12-72e FIX: GL's ifdown failover trigger back AFTER the wait, before our tunnels go (see py/ov_plan.gl_restore_steps)
  if b.hotplug~=false then steps[#steps+1]=cmd({'sh','-c',HP_ON},nil,{'sh','-c',HP_OFF}) end
  for _,s in ipairs(steps) do s.phase='gl-restore' end
  local texts={['uci:on']=uci_on(b)}
  if M.gl_full(b) then texts['sh:fwrules-on']=M.FW_UCI_ON end
  if rl and #rl>0 and via==nil then texts['uci:rules-on']=M.rules_text(rl,'1') end
  if rl~=nil or r~=nil then texts['sh:netrules-on']=M.NETRULES_ON end
  local tear=M.build(keep or {links={},peers={},routes={},rules={},owned={},lanes={}},observed)  -- owner 26.11 (14): keep (see py)
  for k,v in pairs(tear.texts) do texts[k]=v end
  for _,s in ipairs(tear.steps) do steps[#steps+1]=s end
  for i,s in ipairs(steps) do s.n=i end
  return {code=C('OWN-GL-RESTORE'),steps=steps,texts=texts}
end
-- a12-72e: taken items, the drift the healer takes again, the observer's view, the check «GL before == after» (see py/ov_plan)
function M.gl_taken(b)
  local out={}
  if b.hotplug==true then out[#out+1]='hotplug' end
  if #b.clients>0 then out[#out+1]='auto' end
  if #b.links>0 then out[#out+1]='links' end
  if #b.up>0 then out[#out+1]='clients' end
  local rl=M.gl_rules(b)
  if rl and #rl>0 then out[#out+1]='rules' end
  if M.gl_rtp(b)~=nil then out[#out+1]='rtp';out[#out+1]='marker' end
  if rl~=nil or M.gl_rtp(b)~=nil then out[#out+1]='netrules' end  -- a12-73 stand: GL's uci network VPN rules (see py)
  if M.gl_full(b) then for _,i in ipairs(M.FULL_ITEMS) do out[#out+1]=i end end  -- a12-84: the rest of GL's VPN family
  return out
end

function M.gl_drift(b,facts)
  local f=type(facts)=='table' and facts or {}
  local r=M.gl_rtp(b)
  local out={}
  if b.hotplug~=false and f.hotplug==true then out[#out+1]='hotplug' end
  if type(f.links)=='table' and #f.links>0 then out[#out+1]='links' end
  -- -73 indep (owner 24.11 18:45): a GL VPN client that starts by itself again or is up (see py gl_drift)
  if #b.clients>0 and type(f.auto)=='table' and type(f.names)=='table' then  -- names: the GL clients that exist now (see py)
    local back=false
    for _,c in ipairs(b.clients) do if contains(f.names,c.iface) and f.auto[c.iface]~='0' then back=true end end
    if back then out[#out+1]='auto' end
  end
  if type(f.up)=='table' then
    local any=false
    for _,i in ipairs(f.up) do if I.wg_client(i) or I.ovpn_client(i) then any=true end end
    if any then out[#out+1]='clients' end
  end
  if M.gl_rules(b)~=nil and type(f.rules_on)=='table' and #f.rules_on>0 then out[#out+1]='rules' end  -- -73 indep
  if r~=nil and f.rp=='1' then out[#out+1]='rtp'
  elseif r~=nil and f.booted==true then out[#out+1]='marker' end
  if (M.gl_rules(b)~=nil or r~=nil) and type(f.netrules)=='table' and #f.netrules>0 then out[#out+1]='netrules' end  -- Nano a73-netrules X1
  if (M.gl_rules(b)~=nil or r~=nil) and type(f.iprules)=='table' then  -- F80-2: GL's client rules left in the kernel
    local any=false
    for _,x in ipairs(f.iprules) do if M.left_rule(x) then any=true end end
    if any then out[#out+1]='iprules' end
  end
  if M.gl_full(b) and type(f.full)=='table' then  -- a12-84: a piece of GL's VPN family is back (see py)
    for _,i in ipairs(M.FULL_ITEMS) do if count(f.full[i])>0 then out[#out+1]=i end end
  end
  return out
end

-- F80-2: GL's client ip rules (fwmark -> its table) left by a rolled-back return (see py/ov_plan gl_client_tables / gl_rules_left)
function M.left_rule(x)
  if type(x)~='string' then return false end
  local m=string.match(x,'^0x([0-9a-f]+) [1-4]%d%d%d$')
  return m~=nil and #m<=8
end
function M.gl_client_tables(sections)
  local out={}
  for _,s in ipairs(sections or {}) do
    local t=s.ip4table
    if (s.proto=='wgclient' or s.proto=='ovpnclient') and client_ok(s['.name']) and type(t)=='string' and string.find(t,'^[1-4]%d%d%d$')
        and not contains(out,t) then out[#out+1]=t end
  end
  table.sort(out)
  return out
end
function M.gl_rules_left(text,tables)
  local out={}
  for line in string.gmatch(type(text)=='string' and text or '','[^\n]+') do
    local m,t=string.match(line,'^6000:%s+from all fwmark (0x[0-9a-f]+)/0xf000 lookup (%d%d%d%d)%s*$')
    if m and #m<=10 and contains(tables or {},t) and not contains(out,m..' '..t) then out[#out+1]=m..' '..t end
  end
  table.sort(out)
  return out
end

M.HEAL_MAX=S.val('heal_backoff')
M.HEAL_EARLY=0.5  -- a12-93: an item due within 0.5 s counts as due (see py)
-- Nano a72e p2 X3: the healer's back-off per item (see py/ov_plan.gl_heal_wait)
function M.gl_heal_wait(n,every,cfg,item)  -- a12-73: the rule heal_backoff (off = every check, see py); a12-84: item
  if contains(M.FULL_NO_BACKOFF,item) or not S.active('heal_backoff',cfg) then return every end
  return math.min(M.HEAL_MAX,every*(2^math.min(n,5)))
end

function M.gl_heal_steps(drift)
  local cmds={hotplug={'sh','-c',HP_OFF},links={'/etc/init.d/vpn-client','disable'},rtp={'sh','-c',M.RTP_OFF},
    rules={'uci','batch'},  -- -73 indep: stdin = rules_text(facts rules_on, '0') (ov_main gl_heal)
    auto={'uci','batch'},clients={'sh','-c','true'},  -- -73 indep: the real commands - gl_heal_cmd
    iprules={'sh','-c','true'},  -- F80-2: the real command - gl_heal_cmd
    netrules={'sh','-s'},  -- Nano a73-netrules X1: stdin = NETRULES_HEAL (gl_heal_cmd)
    marker={'sh','-c',M.RTP_OFF}}  -- the marker came back: GL's cleanup again with the option 0 (idempotent)
  for _,i in ipairs(M.FULL_ITEMS) do cmds[i]={'sh','-s'} end  -- a12-84: stdin = full_off_text({item},true) (gl_heal_cmd)
  local out={}
  for _,i in ipairs(M.TAKE_ITEMS) do if contains(drift,i) then out[#out+1]=cmds[i] end end
  return out
end

-- -73 indep: the command that takes `item` again -> argv, stdin (see py gl_heal_cmd)
function M.gl_heal_cmd(item,b,facts)
  local f=type(facts)=='table' and facts or {}
  if item=='rules' then return {'uci','batch'},M.rules_text(f.rules_on,'0') end
  if item=='netrules' then return {'sh','-s'},M.NETRULES_HEAL end
  if contains(M.FULL_ITEMS,item) then return {'sh','-s'},M.full_off_text({item},true) end  -- a12-84
  if item=='auto' then
    local names=type(f.names)=='table' and f.names or {}
    local o={}
    for _,c in ipairs(b.clients) do if contains(names,c.iface) then o[#o+1]="set network."..c.iface..".auto='0'\n" end end
    return {'uci','batch'},table.concat(o)..'commit network\n'
  end
  if item=='clients' then
    local o={}
    for _,i in ipairs(f.up or {}) do  -- F79-4, F80-2 (see py)
      if I.wg_client(i) or I.ovpn_client(i) then
        o[#o+1]='ubus call network.interface.'..i..' down; d=/sys/class/net/'..i..'; if [ -e $d ]; then '..
          'if grep -q -e DEVTYPE=wireguard -e DEVTYPE=amneziawg -e DEVTYPE=ovpn $d/uevent || [ -e $d/tun_flags ]; then ip link del dev '..i..'; fi; fi; '..
          '[ ! -e $d ] || r=1; '
      end
    end
    return {'sh','-c',#o>0 and ('r=0; '..table.concat(o)..'exit $r') or 'true'},nil
  end
  if item=='iprules' then  -- F80-2 (see py)
    local refs,dels={},{}
    for _,x in ipairs(type(f.iprules)=='table' and f.iprules or {}) do
      if M.left_rule(x) then
        local m,tb=string.match(x,'^(%S+) (%S+)$')
        refs[#refs+1]='-e "[.]lookup=.'..tb..'.$"'
        dels[#dels+1]='i=0; while [ $i -lt 4 ] && ip -4 rule del priority 6000 fwmark '..m..'/0xf000 lookup '..tb..' 2>/dev/null; do i=$((i+1)); done; '..
          'ip -4 rule show | grep -q -e "fwmark '..m..'/0xf000 lookup '..tb..' *$" && r=1; '
      end
    end
    if #refs==0 then return {'sh','-c','true'},nil end
    return {'sh','-c','r=0; if uci -q show network | grep -q '..table.concat(refs,' ')..'; then ( '..M.RTP_OFF_AGAIN..'; ubus call network reload ) || r=1; fi; '..
      table.concat(dels)..'exit $r'},nil
  end
  return M.gl_heal_steps({item})[1],nil
end

-- a12-72e FIX Н6: does GL still show OUR hand-off (an unfinished return)? only then an old copy is kept (see py/ov_plan)
function M.gl_backup_unfinished(b,facts)
  local f=type(facts)=='table' and facts or {}
  if f.neutral==true then return true end
  if type(f.auto)~='table' and type(f.links)~='table' and f.rp==nil then
    return true  -- Nano fix72e2 p2 X2: nothing readable = unknown: the old copy stays
  end
  if type(f.auto)=='table' then  -- Nano fix72e2 p2 X1: EVERY client of the copy with autostart is '0' now (our uci:off)
    local on,all=0,true
    for _,c in ipairs(b.clients) do
      if c.auto~='0' then on=on+1;if f.auto[c.iface]~='0' then all=false end end
    end
    if on>0 and all then return true end
  end
  if #b.links>0 and type(f.links)=='table' and #f.links==0 then return true end
  local r=M.gl_rtp(b)  -- RTP_OFF sets the option '0' AND removes the marker; the owner's GL switch leaves the marker
  return r~=nil and f.rp=='0' and (not r.booted or f.booted==false)
end

function M.gl_take_state(b,facts)
  local f=type(facts)=='table' and facts or {}
  local r=M.gl_rtp(b)
  local function st(taken,val)
    if not taken then return '-' end
    if val==nil then return '?' end
    return val and 'gl' or 'off'
  end
  local links=nil
  if type(f.links)=='table' then links=#f.links>0 end
  local rp=nil
  if f.rp~=nil then rp=(f.rp=='1') end
  local out={hotplug=st(b.hotplug==true,f.hotplug),links=st(#b.links>0,links),rtp=st(r~=nil,rp),marker=st(r~=nil,f.booted)}
  if M.gl_rules(b)~=nil then  -- -73 indep (see py)
    local on=nil
    if type(f.rules_on)=='table' then on=#f.rules_on>0 end
    out.rules=st(true,on)
  end
  if (M.gl_rules(b)~=nil or r~=nil) and f.netrules~=nil then  -- a12-73 stand: GL's uci network VPN rules back (see py; only when read)
    local nr=nil
    if type(f.netrules)=='table' then nr=#f.netrules>0 end
    out.netrules=st(true,nr)
  end
  if M.gl_full(b) and f.full~=nil then  -- a12-84: shown only when the family was read (see py)
    for _,i in ipairs(M.FULL_ITEMS) do
      local v=nil
      if type(f.full)=='table' and f.full[i]~=nil then v=count(f.full[i])>0 end  -- F84-08: unread = '?'
      out[i]=st(true,v)
    end
  end
  return out
end

function M.gl_diff(b,facts)
  local f=type(facts)=='table' and facts or {}
  local out={}
  local auto=f.auto
  local bad=type(auto)~='table'
  if not bad then for _,c in ipairs(b.clients) do if auto[c.iface]~=c.auto then bad=true end end end
  if bad then out[#out+1]='auto' end
  local lbad=type(f.links)~='table' or #f.links~=#b.links
  if not lbad then
    local l={};for k,x in ipairs(f.links) do l[k]=x end
    table.sort(l)
    for k,x in ipairs(b.links) do if l[k]~=x then lbad=true end end
  end
  if lbad then out[#out+1]='links' end
  if type(b.hotplug)=='boolean' and f.hotplug~=b.hotplug then out[#out+1]='hotplug' end
  local rl=M.gl_rules(b)
  if rl~=nil then  -- -73 indep: exactly the GL VPN rules that were on are on again
    local same=type(f.rules_on)=='table' and #f.rules_on==#rl
    if same then
      local a={};for k,x in ipairs(f.rules_on) do a[k]=x end
      table.sort(a)
      for k,x in ipairs(rl) do if a[k]~=x then same=false end end
    end
    if not same then out[#out+1]='rules' end
  end
  local r=M.gl_rtp(b)
  if r~=nil and f.rp~='1' then out[#out+1]='rtp' end
  if r~=nil and f.booted~=r.booted then out[#out+1]='marker' end
  if M.gl_full(b) and type(f.full_records)=='table' then  -- a12-84: a record of the family still on flash (see py)
    for _,i in ipairs(M.FULL_ITEMS) do
      local hit=false
      for _,n in ipairs(M.FULL_RECORDS[i] or {}) do if contains(f.full_records,n) then hit=true end end
      if hit then out[#out+1]=i end
    end
  end
  return out
end

-- a12-98 G-06 / G-05 / G-02 / G-01 / G-04 (see py ov_plan: FW_UCI_ON, gl_raise_text, net_dump_names, GL_SNAP_READ, gl_snap_read, gl_snap_diff)
M.FW_UCI_ON=M.FULL_LIB..'rm -f "$T"\nfw_on\nrm -f "$T"\nexit 0\n'
M.GL_RAISE_TIMEOUT=60
local RAISE_MAIN=[==[r=0; n=0
[ ! -x /etc/init.d/vpn-client ] || /etc/init.d/vpn-client start </dev/null >/dev/null 2>&1 || r=1
for d in $devs; do
  uci -q get "network.$d" >/dev/null 2>&1 || continue
  if ubus call "network.interface.$d" status 2>/dev/null | grep -q '"up": *true'; then
    ubus call "network.interface.$d" down >/dev/null 2>&1
    sleep 1
  fi
  ubus call "network.interface.$d" up >/dev/null 2>&1 || r=1
  n=$((n + 1))
done
echo "raise=$n fail=$r"
exit $r
]==]
-- a12-103: the raise of the watch after the return skips a client GL has disabled (see py _RAISE_ENABLED)
local RAISE_SKIP='  uci -q get "network.$d" >/dev/null 2>&1 || continue\n'
local RAISE_ENABLED
do
  local _,j=string.find(RAISE_MAIN,RAISE_SKIP,1,true)
  RAISE_ENABLED=string.sub(RAISE_MAIN,1,j)..'  [ "$(uci -q get "network.$d.disabled")" != 1 ] || continue\n'..string.sub(RAISE_MAIN,j+1)
end
function M.gl_raise_text(devs,enabled)
  local ok={}
  for _,d in ipairs(type(devs)=='table' and devs or {}) do if type(d)=='string' and client_ok(d) then ok[#ok+1]=d end end
  return 'devs="'..table.concat(ok,' ')..'"\n'..(enabled==true and RAISE_ENABLED or RAISE_MAIN)
end
-- a12-101 G-02 (stand -99): the raise never restarts a GL client that makes progress (read py ov_plan HOLD_STAGE .. gl_raise_step)
M.HOLD_STAGE={table=1,rule=2,nat=3,fwfail=3,forward=4,mark=5,probe=6}
M.HOLD_STAGE_FAR=3
M.GL_RAISE_EVERY=120
M.GL_RAISE_FIRST=180
M.GL_RAISE_LATE=300
-- a12-106: the iptables fallback of the init's guard - its mark and the lift text (see py GUARD_IPT_LIFT)
M.GUARD_IPT_MARK='guard-ipt'
M.GUARD_IPT_LIFT=[[for t in iptables ip6tables; do while $t -w -D INPUT -j hv_ov_guard 2>/dev/null; do :; done; while $t -w -D FORWARD -j hv_ov_guard_fwd 2>/dev/null; do :; done; for c in hv_ov_guard hv_ov_guard_fwd; do $t -w -F $c 2>/dev/null; $t -w -X $c 2>/dev/null; done; done; for t in iptables ip6tables; do for c in hv_ov_guard hv_ov_guard_fwd; do $t -w -n -L $c >/dev/null 2>&1 && exit 1; done; done; exit 0]]
M.GL_LAN_RAISE_FIRST=30  -- a12-106: the watch after a return (see py)
M.GL_LAN_RAISE_QUIET=60
local function raise_num(v,default) if type(v)=='number' and v>=0 then return v end return default end
function M.gl_hold_stages(miss)
  local out={}
  if type(miss)~='string' then return out end
  for part in string.gmatch(miss,'[^,]+') do
    local dev,what=string.match(part,'^([^:]*):(.*)$')
    if dev and M.HOLD_STAGE[what] and client_ok(dev) then out[dev]=M.HOLD_STAGE[what] end
  end
  return out
end
function M.gl_raise_step(st,devs,miss,now,first,quiet)  -- a12-106: first / quiet = the watch's values (see py)
  st=type(st)=='table' and st or {}
  local function num(v) return type(v)=='number' and v<=now end
  local n=st.n
  if not (type(n)=='number' and n==math.floor(n) and n>=0) then n=0 end
  local t0,at,old=st.t0,st.at,st.prog
  if not num(t0) then
    if st.t0==nil and num(at) then t0=at  -- a record of -98 .. -100 ({at, n}) (see py)
    else t0,at,old=now,now,nil end  -- the first check of this boot, or a clock of another boot
  end
  if not num(at) or at<t0 then at=t0 end
  old=type(old)=='table' and old or {}
  local stages=M.gl_hold_stages(miss)
  local prog,any={},false
  for _,d in ipairs(type(devs)=='table' and devs or {}) do
    if type(d)=='string' and client_ok(d) then
      local p=old[d]
      local r0,t=nil,nil
      if type(p)=='table' then r0,t=p.r,p.t end
      local known=type(r0)=='number' and r0==math.floor(r0) and num(t)
      local r=stages[d]
      if r==nil then
        if known then prog[d]={r=r0,t=t};any=true end
      else
        if not known or r>r0 then t=now end
        prog[d]={r=r,t=t};any=true
      end
    end
  end
  local busy,far=false,false
  local win,late=raise_num(quiet,M.GL_RAISE_EVERY),raise_num(quiet,M.GL_RAISE_LATE)
  for _,p in pairs(prog) do
    if now-p.t<win then busy=true end
    if n==0 and p.r>=M.HOLD_STAGE_FAR and now-p.t<late then far=true end
  end
  local gap=now-at>=M.GL_RAISE_EVERY or (n==0 and raise_num(quiet,nil)~=nil)  -- a12-106: the watch's first raise needs no gap after t0
  local due=(any or (type(devs)=='table' and #devs>0)) and now-t0>=raise_num(first,M.GL_RAISE_FIRST) and gap and not busy and not far
  return {t0=t0,at=at,n=n,prog=prog},due
end
local okjson,cjson=pcall(require,'cjson')
function M.net_dump_names(text)
  if type(text)~='string' or not string.find(text,'%S') or not okjson then return nil end
  local okd,x=pcall(cjson.decode,text)
  if not okd or type(x)~='table' or type(x.interface)~='table' then return nil end
  local out,seen={},{}
  for _,i in ipairs(x.interface) do
    if type(i)=='table' and type(i.interface)=='string' and not seen[i.interface] then seen[i.interface]=true;out[#out+1]=i.interface end
  end
  table.sort(out)
  return out
end
M.GL_SNAP_READ=M.FULL_LIB..[==[rm -f "$T"
ip -4 rule show 2>/dev/null | sed 's/^/I /'
ipt_scan "$FWK" | sed -n 's/.*--comment "!fw3: \([A-Za-z0-9_]*\)".*/F \1/p' | sort -u
! grep -q -e "$CRONRE" "$CT/root" 2>/dev/null || echo C
for s in $SVC; do [ ! -e "$R/etc/init.d/$s" ] || ! svc_running "$s" || echo "S $s"; done
for c in $(dns_confs); do echo "D ${c##*/}"; done
rm -f "$T"
echo E
]==]
M.GL_SNAP_TIMEOUT=15
local function snap_rule(v)  -- '<prio>: ... lookup <table> ...' -> the table (see py _SNAP_RULE)
  local p,rest=string.match(v,'^(%d+): (.*)$')
  if not p or #p>5 then return nil end
  return string.match(' '..rest..' ','.* lookup (%d%d%d%d) ')
end
local function word(v,n) return #v>=1 and #v<=n and not string.find(v,'[^A-Za-z0-9_]') end
function M.gl_snap_read(text,tables)
  local lines,done={},false
  for line in string.gmatch(type(text)=='string' and text or '','[^\n]+') do lines[#lines+1]=line;if line=='E' then done=true end end
  if not done then return nil end
  local tabs={}
  if type(tables)=='table' then for _,v in pairs(tables) do if type(v)=='string' then tabs[v]=true end end end
  local out={iprules={},fw={},cron=false,svc={},dns={}}
  for _,line in ipairs(lines) do
    local k=string.sub(line,1,2)
    local v=string.gsub(string.gsub(string.sub(line,3),'%s+',' '),'^ ','')
    v=string.gsub(v,' $','')
    if k=='I ' then
      local t=snap_rule(v)
      if t and tabs[t] and not contains(out.iprules,v) then out.iprules[#out.iprules+1]=v end
    elseif k=='F ' then
      if word(v,64) and not contains(out.fw,v) then out.fw[#out.fw+1]=v end
    elseif line=='C' then out.cron=true
    elseif k=='S ' then
      if word(v,40) and not contains(out.svc,v) then out.svc[#out.svc+1]=v end
    elseif k=='D ' then
      local c=string.match(v,'^dnsmasq%.conf%.(.+)$')
      if c and client_ok(c) and not contains(out.dns,c) then out.dns[#out.dns+1]=c end
    end
  end
  for _,key in ipairs({'iprules','fw','svc','dns'}) do table.sort(out[key]) end
  return out
end
local function strs(x,k)
  local v=x[k]
  if type(v)~='table' then return nil end
  local o={}
  for _,i in ipairs(v) do if type(i)=='string' then o[#o+1]=i end end
  return o
end
local function same_set(a,b)
  local x,y={},{}
  for i,v in ipairs(a) do x[i]=v end
  for i,v in ipairs(b) do y[i]=v end
  table.sort(x);table.sort(y)
  if #x~=#y then return false end
  for i=1,#x do if x[i]~=y[i] then return false end end
  return true
end
function M.gl_snap_diff(before,after,deep)
  if type(before)~='table' or type(after)~='table' then return {} end
  local out={}
  local bn,an=strs(before,'netrules'),strs(after,'netrules')
  if bn and an and not same_set(bn,an) then out[#out+1]='netrules' end
  local bf,af=strs(before,'fw'),strs(after,'fw')
  if bf and af then
    for _,i in ipairs(bf) do if not contains(af,i) then out[#out+1]='fwkernel';break end end
  end
  if before.cron==true and after.cron==false then out[#out+1]='cronram' end
  local bs,as=strs(before,'svc'),strs(after,'svc')
  if bs and as and not same_set(bs,as) then out[#out+1]='svcrun' end
  local up=strs(after,'up')
  if deep and up and #up>0 then
    local tabs=type(after.tables)=='table' and after.tables or {}
    local want={}
    for _,c in ipairs(up) do if type(tabs[c])=='string' then want[#want+1]=tabs[c] end end
    local bi,ai=strs(before,'iprules'),strs(after,'iprules')
    if bi and ai then
      for _,r in ipairs(bi) do
        local t=snap_rule(r)
        if t and contains(want,t) and not contains(ai,r) then out[#out+1]='iprules';break end
      end
    end
    local bd,ad=strs(before,'dns'),strs(after,'dns')
    if bd and ad then
      for _,c in ipairs(bd) do if contains(up,c) and not contains(ad,c) then out[#out+1]='dnsmasq';break end end
    end
  end
  return out
end
-- a12-98 G-06: the family records a finished return left go aside (see py RECORDS_STALE_SH / records_moved)
M.RECORDS_STALE_SH='g=$1; d=$2; shift 2; rm -rf "$d" && mkdir -p "$d" || exit 1; m=; '..
  'for n in "$@"; do [ ! -e "$g/$n" ] || { mv "$g/$n" "$d/" && m="$m$n,"; }; done; echo "moved=${m%,}"'
function M.records_moved(text)
  local lines={}
  for line in string.gmatch(type(text)=='string' and text or '','[^\n]+') do lines[#lines+1]=line end
  for i=#lines,1,-1 do
    local v=string.gsub(string.gsub(lines[i],'^%s+',''),'%s+$','')
    local m=string.match(v,'^moved=([A-Za-z0-9_.,%-]*)$')
    if m and #m<=200 then
      local o={}
      for x in string.gmatch(m,'[^,]+') do o[#o+1]=x end
      return o
    end
  end
  return {}
end
-- a12-100 (stand -99): the background kick of a new WireGuard peer's handshake after a server change of a member that does not carry
-- (see py ov_plan WG_KICK_LOOP / wg_kick_argv). a12-104 (stand -102 bridge on): NO single quote in the text - it is an argv of `sh -c`,
-- and ov_exec refuses an argument with a quote (the daemon crashed at every kick: «ov_exec: unsafe command argument», crash loop -> GL)
M.WG_KICK_LOOP=[==[n=0; sleep 6; while :; do wg show "$1" peers 2>/dev/null | grep -qxF -e "$2" || exit 0; wg show "$1" latest-handshakes 2>/dev/null | awk -v k="$2" "\$1==k && \$2>0 {f=1} END {exit !f}" && exit 0; wg set "$1" peer "$2" persistent-keepalive 0; wg set "$1" peer "$2" persistent-keepalive "$3"; n=$((n+1)); [ "$n" -lt 7 ] || exit 0; sleep 20; done]==]
M.WG_KICK_SH='( '..M.WG_KICK_LOOP..' ) </dev/null >/dev/null 2>&1 &'
function M.wg_kick_argv(dev,pub,keepalive)
  if type(dev)~='string' or not string.match(dev,'^ovw%d%d?$') or type(pub)~='string' or #pub~=44 or not string.match(pub,'^[A-Za-z0-9+/]+=$') then
    return nil
  end
  return {'sh','-c',M.WG_KICK_SH,'sh',dev,pub,tostring(ka(keepalive))}
end
function M.gl_client_table_map(sections)  -- {GL VPN client: its routing table} (see py)
  local out={}
  for _,s in ipairs(sections or {}) do
    local n,t=s['.name'],s.ip4table
    if (s.proto=='wgclient' or s.proto=='ovpnclient') and client_ok(n) and type(t)=='string' and string.find(t,'^[1-4]%d%d%d$') then out[n]=t end
  end
  return out
end

return M
