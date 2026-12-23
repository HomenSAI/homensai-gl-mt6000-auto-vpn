-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module a13-130: the JUDGE of a tunnel's liveness. Python twin: py/ov_judge.py (the reference; read its header).
--   M.judge(ev) M.web_script(dev,dns_port,tmo) M.web_parse(text)
local M={}
local I=require('ov_import')
M.SITES={{'nmcheck.gnome.org','/check_network_status.txt','200','NetworkManager is online'},
  {'firefox-portal-detection.com','/generate_204','204',''},
  {'fedoraproject.org','/static/hotspot.txt','200','OK'},
  {'cp.cloudflare.com','/generate_204','204',''},
  {'captive.apple.com','/hotspot-detect.html','200','<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>'},
  {'www.msftconnecttest.com','/connecttest.txt','200','Microsoft Connect Test'}}
M.SITE_QUORUM=3
M.DNS_GRACE=120
M.DNS_TTL_MAX=3600
M.WEB_TMO=3
M.WEB_FRESH=12  -- (see py)
M.WAIT_MAX=30
M.TRAFFIC_EVERY=120
M.TRAFFIC_MIN=1024
M.RX_WIN=10  -- (see py)
M.ADDR_MIN=2  -- a13-150 M1 (see py)
M.HS_FRESH=require('ov_stops').val('hs_fresh')  -- ONE table, as ov_ctl (see py)
M.NET_FAIL={7,28,35,52,55,56}
M.TEMPLATE="( reply=$(dig +noall +comments +answer +time=1 +tries=1 @127.0.0.1 -p @PORT@ @HOST@ A 2>/dev/null); "..
  "set -- $(printf '%s\\n' \"$reply\" | awk '$4==\"A\" && $2 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$/ { print $5,$2; exit }'); "..
  "ip=${1-}; ttl=${2-}; port=80; scheme=http; "..
  "if [ -z \"$ip\" ]; then case \"$reply\" in *'status: NXDOMAIN,'*|*'status: NOERROR,'*) echo 'N @HOST@' ;; "..
  "*) ip='@CACHED@'; port=443; scheme=https ;; esac; fi; "..
  "if [ -n \"$ip\" ]; then r=$(curl -q -s -m @TMO@ --max-filesize 65536 --noproxy '*' -w '\\n%{http_code}' --interface 'if!@DEV@' "..
  "--resolve @HOST@:$port:$ip $scheme://@HOST@@PATH@ 2>/dev/null); e=$?; case $e in 0) c=$(printf '%s\\n' \"$r\" | tail -n 1); "..
  "[ -n \"$c\" ] || c=err;@CHK@ ;; @NET@) c=000 ;; *) c=err ;; esac; "..
  "if [ \"$port\" = 443 ]; then if [ \"$c\" = '@WANT@' ]; then echo 'H @HOST@'; else c=dns; fi; "..
  "elif [ \"$c\" = '@WANT@' ]; then echo \"D @HOST@ $ip $ttl\"; fi; else c=dns; fi; echo \"W @HOST@ ${c:-err}\" ) &"
M.ADDR_TEMPLATE="( curl -q -s -o /dev/null -m @TMO@ --noproxy '*' --interface 'if!@DEV@' https://@IP@/ 2>/dev/null; echo \"A @IP@ $?\" ) &"  -- a13-150 M1 (see py)
M.CHK=" [ \"$c\" = 200 ] && { b=$(printf '%s\\n' \"$r\" | sed '$d' | tr -d '\\r\\n'); [ \"$b\" = '@BODY@' ] || c=body; };"
local function num(v) return type(v)=='number' and v==v end
local function rep(s,k,v) local i,j=string.find(s,k,1,true) while i do s=string.sub(s,1,i-1)..v..string.sub(s,j+1) i,j=string.find(s,k,i+#v,true) end return s end

function M.judge(ev)
  ev=type(ev)=='table' and ev or {}
  local s=type(ev.sites)=='table' and ev.sites or nil
  local function out(v,kind,why,need) return {verdict=v,kind=kind,need_sites=need==true,why=why} end
  if ev.wan==false then return out('unknown',nil,'wan') end
  if ev.ping==true then return out('alive','active','ping') end
  local answered=s~=nil and s.asked==#M.SITES and num(s.ok) and s.ok or 0
  if answered>=M.SITE_QUORUM and answered<=#M.SITES then return out('alive','active','sites') end
  if num(ev.rx10) and ev.rx10>=M.TRAFFIC_MIN then  -- all-variants 2: data arriving is alive whatever the handshake age (see py)
    return out('alive','traffic','traffic')
  end
  if answered>0 and answered<M.SITE_QUORUM then return out('unknown','partial','sites-partial') end
  if s~=nil and s.asked==#M.SITES and s.net==#M.SITES and s.ok==0 and num(ev.rx10) then return out('dead',nil,'sites') end  -- all-variants (see py)
  -- a13-150 M1: nothing at all comes back through this tunnel, its DNS included (see py rule 7)
  if s~=nil and s.asked==#M.SITES and s.ok==0 and (s.net or 0)+(s.dns or 0)==#M.SITES and (s.addr or 0)>=M.ADDR_MIN and s.addr_net==s.addr
    and num(ev.rx10) and ev.rx10==0 and num(ev.quiet) and num(ev.age) and ev.quiet>=math.max(M.RX_WIN,ev.age) then return out('dead',nil,'address') end
  return out('unknown',nil,ev.txnorx and 'tx' or 'silent',true)  -- trio 07.12: an inconclusive check asks for the next (see py)
end

local function pick(only)  -- a13-137 stage 5: the one site of a light check (see py web_script only) | the whole list | nil (bad index)
  if only==nil then return M.SITES end
  if not num(only) or only<0 or only>=#M.SITES or math.floor(only)~=only then return nil end
  return {M.SITES[only+1]}
end

function M.web_script(dev,dns_port,tmo,cached,only,addrs)  -- the module DNS only (see py)
  dev=tostring(dev or '')
  if not string.match(dev,'^[A-Za-z0-9_.-]+$') or #dev>15 or not num(dns_port) then return nil end
  local list=pick(only)
  if list==nil then return nil end
  tmo=math.floor(tmo or M.WEB_TMO)
  local net={}
  for i,x in ipairs(M.NET_FAIL) do net[i]=tostring(x) end
  local parts={}
  for _,s in ipairs(list) do
    local host,path,body=s[1],s[2],s[4]
    local chk=''
    if body~='' then chk=rep(M.CHK,'@BODY@',body) end
    local t=rep(M.TEMPLATE,'@CHK@',chk)
    t=rep(t,'@PORT@',tostring(math.floor(dns_port)))
    t=rep(t,'@TMO@',tostring(tmo))
    t=rep(t,'@DEV@',dev)
    t=rep(t,'@PATH@',path)
    t=rep(t,'@NET@',table.concat(net,'|'))
    t=rep(t,'@CACHED@',I.ipv4((cached or {})[host]) or '')
    t=rep(t,'@WANT@',s[3])
    t=rep(t,'@HOST@',host)
    parts[#parts+1]=t
  end
  local asked,n={},0
  for _,ip in ipairs(addrs or {}) do  -- a13-150 M1: the ping's own addresses over HTTPS (see py)
    if n<M.ADDR_MIN and I.ipv4(ip) and not asked[ip] then
      asked[ip]=true;n=n+1
      parts[#parts+1]=rep(rep(rep(M.ADDR_TEMPLATE,'@TMO@',tostring(tmo)),'@DEV@',dev),'@IP@',ip)
    end
  end
  return table.concat(parts,' ')..' wait\n'
end

function M.web_parse(text,only)  -- {ok, net, asked} | nil (see py)
  local list=pick(only)
  if list==nil then return nil end
  local want={}
  for _,s in ipairs(list) do want[s[1]]=s[3] end
  local seen,hits,cnt,addr,bad={},{},0,{},{}
  for ln in string.gmatch(tostring(text or ''),'[^\n]+') do
    local h,c=string.match(ln,'^%s*W ([a-z0-9.-]+) ([0-9a-z]+)%s*$')
    if h and want[h] then
      if seen[h]~=nil and seen[h]~=c then return nil end
      if seen[h]==nil then cnt=cnt+1 end
      seen[h]=c
    else
      local hit=string.match(ln,'^H ([a-z0-9.-]+)$')
      if hit and want[hit] then hits[hit]=true end
      local ip,rc=string.match(ln,'^%s*A ([0-9.]+) ([0-9]+)%s*$')
      if ip then addr[ip]=rc=='28' and addr[ip]~=false;if rc~='0' then bad[ip]=true end end
    end
  end
  if cnt<#list then return nil end
  local ok,net=0,0
  for h,c in pairs(seen) do
    if c==want[h] then ok=ok+1 end
    if c=='000' then net=net+1 end
  end
  local out={ok=ok,net=net,asked=#list}
  local cache_hits=0
  for h in pairs(hits) do if seen[h]==want[h] then cache_hits=cache_hits+1 end end
  if cache_hits>0 then out.cache_hits=cache_hits end
  local dns=0  -- a13-137 F2: sites never tried through the tunnel (see py)
  for _,c in pairs(seen) do if c=='dns' then dns=dns+1 end end
  if dns>0 then out.dns=dns end
  if next(addr)~=nil then
    out.addr,out.addr_net=0,0
    for _,silent in pairs(addr) do out.addr=out.addr+1;if silent then out.addr_net=out.addr_net+1 end end
    local good=0
    for ip in pairs(addr) do if not bad[ip] then good=good+1 end end
    if good>0 then out.addr_ok=good end  -- a13-152 (see py)
  end
  return out
end

function M.addr_proven(text)  -- a13-150 F16 (see py)
  local s=M.web_parse(text)
  if s==nil or (s.dns or 0)+s.ok~=#M.SITES then return false end
  local seen,n={},0
  for ln in string.gmatch(text,'[^\n]+') do
    if string.sub(ln,1,2)=='N ' then return false end
    local ip,rc=string.match(ln,'^%s*A ([0-9.]+) ([0-9]+)%s*$')
    if ip then
      if rc~='0' then return false end
      if not seen[ip] then seen[ip]=true;n=n+1 end
    end
  end
  return n>=M.ADDR_MIN
end

function M.dns_learn(text,now)
  local hosts,out={},{}
  for _,s in ipairs(M.SITES) do hosts[s[1]]=true end
  for line in string.gmatch(text,'[^\n]+') do
    local host,ip,ttl=string.match(line,'^D ([a-z0-9.-]+) ([0-9.]+) ([0-9]+)$')
    if host and hosts[host] and I.ipv4(ip) and #ttl<=10 and tonumber(ttl)>0 then
      out[host]={ip,now,math.min(tonumber(ttl),M.DNS_TTL_MAX)+M.DNS_GRACE}
    end
  end
  return out
end

function M.dns_cached(entry,key,now)
  local out={}
  if entry and entry.key==key then
    for host,x in pairs(entry.hosts) do
      if now-x[2]>=0 and now-x[2]<x[3] then out[host]=x[1] end
    end
  end
  return out
end

function M.dns_fresh(last,now)  -- a13-150 F16 (see py)
  local n=0
  for _,x in pairs(last or {}) do if 0<=now-x[2] and now-x[2]<x[3] then n=n+1 end end
  return n
end

function M.dns_known(last,entry,key,now)  -- a13-150 F16 (see py)
  local out=M.dns_cached(entry,key,now)
  for host,x in pairs(last or {}) do if out[host]==nil then out[host]=x[1] end end
  return out
end

function M.dns_forget(text,entry,key)
  if entry and entry.key==key then
    for line in string.gmatch(text,'[^\n]+') do
      local host=string.match(line,'^N (.+)$')
      if host then entry.hosts[host]=nil end
    end
  end
end

return M
