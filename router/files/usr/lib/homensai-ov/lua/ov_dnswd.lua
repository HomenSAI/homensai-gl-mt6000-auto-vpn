-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 rc4 (owner 02.12 ~09:15): «DNS-сторож» - the DNS watchdog of the router's resolvers. Pure; Python twin: py/ov_dnswd.py (the
-- full description there). main = the router's dnsmasq on the LAN address :53, glNNNN = a GL per-tunnel dnsmasq instance (REDIRECT
-- --to-ports of every nat chain reachable from dns_dispatcher, only the ports of a uci dhcp dnsmasq instance). dig -p when the router
-- has it, else nslookup for :53 only. «localhost» (answered locally; rc4b: no external name, GL instances only while dns~='tunnel' - see py); FAILS rounds without an answer while healthy -> one restart (GAP s apart, HOUR_MAX per
-- hour, then the pause). Codes 694 restart, 695 no help, 696 paused, 697 back. OWNER DECISION 02.12: an exception to the «no dnsmasq
-- restart» principle (ov_plan); review 02.12: own ports skipped as GL ports, own dnsmasq only with its local localhost (ov_dns.LOCALHOST) and killed alone, nohelp, fresh, background; a refused connection
-- = dead (nothing listens on a port the LAN DNS is redirected to: a crashed instance; stand MT3000 02.12).
local M={}
M.SETTINGS={dns_watch=1}
M.BOUNDS={dns_watch={0,1}}
M.KEYS={'dns_watch'}
M.MIN={dns_watch=0}
M.MAX={dns_watch=1}
M.FILE='dnswd.json'
M.OUT='dnswd.out'
M.EVERY=30
M.FAILS=3
M.RESTART_GAP=600
M.HOUR_MAX=3
M.WAIT=2
M.RUN_MAX=28
M.ORPHAN=3  -- rc4b (see py)
M.MAX_PORTS=8
M.LOCAL_NAME='localhost'
M.OWN_MARK='address=/localhost/'  -- see py
M.EXT_DOMAIN='example.com'
M.OK={'name:',"can't find",'nxdomain','servfail','no answer','status: '}  -- stand 02.12: + dig (see py)
M.BAD={'timed out','no servers could be reached','connection refused','connection reset','network unreachable'}
M.NONE={"can't resolve '",'invalid ns server','no-dig'}
M.BUILTIN={REDIRECT=true,ACCEPT=true,RETURN=true,DROP=true,DNAT=true,SNAT=true,MASQUERADE=true,MARK=true,CONNMARK=true,LOG=true,REJECT=true,CT=true,NETMAP=true}

local function isint(v) return type(v)=='number' and v==math.floor(v) end
local function isnum(v) return type(v)=='number' and v==v end
local function has(low,list) for _,n in ipairs(list) do if string.find(low,n,1,true) then return true end end;return false end

function M.new() return {v=1,bad={},r={},after=nil,paused=false,ports={},t=nil,nohelp={}} end

function M.clean(x)
  local s=M.new()
  if type(x)~='table' or x.v~=1 then return s end
  if type(x.bad)=='table' then for k,v in pairs(x.bad) do if type(k)=='string' and isint(v) and v>=0 then s.bad[k]=v end end end
  if type(x.r)=='table' then
    local r={};for _,t in ipairs(x.r) do if isnum(t) then r[#r+1]=t end end
    local from=math.max(1,#r-M.HOUR_MAX*2+1);for i=from,#r do s.r[#s.r+1]=r[i] end
  end
  local a=x.after
  if type(a)=='table' and isnum(a.t) and type(a.ids)=='table' then
    local ids={};for _,i in ipairs(a.ids) do if type(i)=='string' then ids[#ids+1]=i end end
    s.after={t=a.t,ids=ids}
  end
  s.paused=x.paused==true
  if type(x.nohelp)=='table' then
    local seen,l={},{}
    for _,i in ipairs(x.nohelp) do if type(i)=='string' and not seen[i] then seen[i]=true;l[#l+1]=i end end
    table.sort(l);for i=1,math.min(#l,M.MAX_PORTS+2) do s.nohelp[i]=l[i] end
  end
  if type(x.ports)=='table' then for _,p in ipairs(x.ports) do if isint(p) and p>0 and p<65536 and #s.ports<M.MAX_PORTS then s.ports[#s.ports+1]=p end end end
  if isnum(x.t) then s.t=x.t end
  return s
end

function M.due(s,now)
  local t=s.t
  return not isnum(t) or now<t or now-t>=M.EVERY
end

local function lines(text)
  local o={};for ln in ((type(text)=='string' and text or '')..'\n'):gmatch('([^\n]*)\n') do o[#o+1]=ln end;return o
end
local function words(ln) local w={};for x in string.gmatch(ln,'%S+') do w[#w+1]=x end;return w end
local function rules(text)  -- see py _rules
  local out={}
  for _,ln in ipairs(lines(text)) do
    local w=words(ln)
    if #w>=2 and w[1]=='-A' then
      local j=nil
      for i=1,#w do if w[i]=='-j' then j=w[i+1];break end end
      out[#out+1]={w[2],j,string.lower(ln)}
    end
  end
  return out
end
function M.nat_ports(text)  -- see py nat_ports
  local rows=rules(text)
  local chains,inl={'dns_dispatcher'},{dns_dispatcher=true}
  local grew=true
  while grew do
    grew=false
    for _,r in ipairs(rows) do
      if inl[r[1]] and r[2] and not M.BUILTIN[r[2]] and not inl[r[2]] then chains[#chains+1]=r[2];inl[r[2]]=true;grew=true end
    end
  end
  local out,seen={},{}
  for _,r in ipairs(rows) do
    local c,j,low=r[1],r[2],r[3]
    if j=='REDIRECT' and string.find(low,'--to-ports',1,true) and c~='HV_OV_DNS' and (inl[c] or string.find(low,'dport 53',1,true)) then
      local i=string.find(low,'--to-ports',1,true)
      local rest=string.gsub(string.sub(low,i+10),'^%s+','')
      local w=string.match(rest,'^[^ ]*') or ''
      w=string.match(w,'^[^-]*') or '';w=string.match(w,'^[^:]*') or ''
      if w~='' and string.match(w,'^%d+$') then
        local p=tonumber(w)
        if p>0 and p<65536 and p~=53 and not seen[p] then seen[p]=true;out[#out+1]=p end
      end
    end
  end
  table.sort(out)
  local r={};for i=1,math.min(#out,M.MAX_PORTS) do r[i]=out[i] end
  return r
end
function M.dhcp_ports(text)  -- see py dhcp_ports
  local out,seen={},{}
  for _,ln in ipairs(lines(text)) do
    ln=string.gsub(string.gsub(ln,'^%s+',''),'%s+$','')
    local i=string.find(ln,'.port=',1,true)
    if string.sub(ln,1,5)=='dhcp.' and i then
      local v=string.gsub(string.gsub(string.sub(ln,i+6),'^%s+',''),'%s+$','')
      v=string.gsub(string.gsub(v,"^'+",''),"'+$",'');v=string.gsub(string.gsub(v,'^"+',''),'"+$','')
      if string.match(v,'^%d+$') then
        local p=tonumber(v)
        if p>0 and p<65536 and not seen[p] then seen[p]=true;out[#out+1]=p end
      end
    end
  end
  table.sort(out)
  return out
end

function M.targets(ports,own_port,skip)
  local out={{'main','$L'}}
  local sk={}
  for _,x in ipairs(type(skip)=='table' and skip or {}) do if isint(x) then sk[x]=true end end
  for _,p in ipairs(type(ports)=='table' and ports or {}) do
    if isint(p) and p>0 and p<65536 and p~=53 and not sk[p] then out[#out+1]={'gl'..string.format('%d',p),string.format('$L:%d',p)} end
  end
  if isint(own_port) and own_port>0 and own_port<65536 then out[#out+1]={'own',string.format('$L:%d',own_port)} end
  return out
end

function M.ext_name(now,pid)
  local n=math.floor((isnum(now) and now or 0)*1000)%1000000000
  return string.format('hw%d-%d.%s',n,(isint(pid) and pid or 0)%100000,M.EXT_DOMAIN)
end

function M.ask_cmd(srv,name)  -- see py ask_cmd
  local host,port=string.match(srv,'^(.+):(%d+)$')
  if not host then host,port=srv,'53' end
  local dig=string.format('o=$(timeout %d dig +time=1 +tries=1 -p %s @"%s" %s 2>&1); r=$?',M.WAIT,port,host,name)
  local other=port=='53' and string.format('o=$(timeout %d nslookup %s "%s" 2>&1); r=$?',M.WAIT,name,host) or 'o=no-dig; r=0'
  return string.format('if command -v dig >/dev/null 2>&1; then %s; else %s; fi',dig,other)
end

function M.probe_argv(tg,ext,path)  -- see py probe_argv (rc4b HIGH-1: the body is its own argument, no quote anywhere)
  local q={}
  for _,t in ipairs(tg) do
    local kinds={{'l',M.LOCAL_NAME}}
    if t[1]=='main' and type(ext)=='string' and ext~='' then kinds[2]={'x',ext} end
    for _,k in ipairs(kinds) do
      q[#q+1]=string.format('echo "@q %s %s"; %s; echo "$o" | head -c 400; echo; echo "@rc $r"',t[1],k[1],M.ask_cmd(t[2],k[2]))
    end
  end
  local body='L=$(uci -q get network.lan.ipaddr); L=${L%%/*}; echo "@lan $L"; echo "@nat"; '..
    '{ iptables-save -t nat 2>/dev/null || iptables -w 2 -t nat -S 2>/dev/null; } | grep -e "^-A" | head -n 300; echo "@dhcp"; '..
    'uci -q show dhcp 2>/dev/null | grep -e "\\.port=" | head -n 20; '..table.concat(q,'; ')..'; echo "@end"'
  return {'sh','-c',string.format('(timeout %d sh -c "$0" >"%s.tmp" 2>&1; mv -f "%s.tmp" "%s") >/dev/null 2>&1 &',M.RUN_MAX,path,path,path),body}
end

function M.own_cmdline(cmd,conf)  -- rc5 (critic A2 LOW-2): the module's own dnsmasq only (--conf-file=<conf> exactly; see py)
  if type(cmd)~='string' or type(conf)~='string' or conf=='' then return false end
  local c=string.gsub(cmd,'%z+$','')
  local want,prog,conf_ok,i='--conf-file='..conf,false,false,1
  while true do  -- -112: dnsmasq is a program argument (its basename), never a substring of one - our conf path carries 'dnsmasq' (see py)
    local j=string.find(c,'\0',i,true)
    local a=string.sub(c,i,(j or 0)-1)
    if string.match(a,'([^/]*)$')=='dnsmasq' then prog=true end
    if a==want then conf_ok=true end
    if not j then break end
    i=j+1
  end
  return prog and conf_ok
end

function M.judge(text,rc)
  local low=string.lower(type(text)=='string' and text or '')
  if rc==124 or rc==143 then return false end
  if rc==127 or has(low,M.NONE) then return nil end
  if has(low,M.BAD) then return false end
  if has(low,M.OK) then return true end
  return nil
end

function M.parse(text)
  local out={done=false,lan=nil,ports={},res={}}
  if type(text)~='string' then return out end
  local nat,dhcp,cur,buf,per,mode={},{},nil,{},{},nil
  local order={}
  for ln in (text..'\n'):gmatch('([^\n]*)\n') do
    if string.sub(ln,1,4)=='@lan' then
      local v=string.gsub(string.gsub(string.sub(ln,5),'^%s+',''),'%s+$','')
      out.lan=v~='' and v or nil;mode=nil
    elseif ln=='@nat' then mode='nat'
    elseif ln=='@dhcp' then mode='dhcp'
    elseif string.sub(ln,1,3)=='@q ' then
      mode='q';cur=string.match(string.sub(ln,4),'^[^ ]*');buf={}
    elseif string.sub(ln,1,4)=='@rc ' then
      if mode=='q' and type(cur)=='string' and cur~='' then
        local rc=string.gsub(string.gsub(string.sub(ln,5),'^%s+',''),'%s+$','')
        if not per[cur] then per[cur]={};order[#order+1]=cur end
        local j=M.judge(table.concat(buf,'\n'),string.match(rc,'^%d+$') and tonumber(rc) or nil)
        per[cur][#per[cur]+1]=j==nil and 'n' or (j and 't' or 'f')
      end
      mode=nil;cur=nil
    elseif ln=='@end' then out.done=true;mode=nil
    elseif mode=='nat' then nat[#nat+1]=ln
    elseif mode=='dhcp' then dhcp[#dhcp+1]=ln
    elseif mode=='q' then buf[#buf+1]=ln end
  end
  local dp={};for _,x in ipairs(M.dhcp_ports(table.concat(dhcp,'\n'))) do dp[x]=true end
  for _,x in ipairs(M.nat_ports(table.concat(nat,'\n'))) do if dp[x] then out.ports[#out.ports+1]=x end end
  for _,k in ipairs(order) do
    local t,f=false,false
    for _,j in ipairs(per[k]) do if j=='t' then t=true elseif j=='f' then f=true end end
    if t then out.res[k]=true elseif f then out.res[k]=false else out.res[k]='none' end
  end
  return out
end

local function sorted_keys(t) local k={};for x in pairs(t) do k[#k+1]=x end;table.sort(k);return k end
local function who(ids) local c={};for _,i in ipairs(ids) do c[#c+1]=i end;table.sort(c);return table.concat(c,',') end

-- res: {id: true | false | 'none'} (the Lua «None» of parse; nil = not asked)
function M.step(s,now,res,healthy)
  s.t=now
  res=type(res)=='table' and res or {}
  local out={restart=nil,ev={}}
  local r={};for _,t in ipairs(s.r) do if isnum(t) and now-t>=0 and now-t<3600 then r[#r+1]=t end end;s.r=r
  if not healthy then s.bad={};return out end
  for _,k in ipairs(sorted_keys(res)) do
    if res[k]==true then
      s.bad[k]=0
      local nh={};for _,i in ipairs(s.nohelp) do if i~=k then nh[#nh+1]=i end end;s.nohelp=nh
    elseif res[k]==false then s.bad[k]=(s.bad[k] or 0)+1 end
  end
  for _,k in ipairs(sorted_keys(s.bad)) do if res[k]==nil then s.bad[k]=nil end end
  local dead,isdead={},{}
  local nohelp={};for _,i in ipairs(s.nohelp) do nohelp[i]=true end
  for _,k in ipairs(sorted_keys(s.bad)) do if s.bad[k]>=M.FAILS and not nohelp[k] then dead[#dead+1]=k;isdead[k]=true end end
  local a=s.after
  if a~=nil then
    local ids=a.ids
    local secs=math.floor(math.max(0,now-a.t))
    local all,any,asked=#ids>0,false,false
    local dl={}
    for _,i in ipairs(ids) do
      if res[i]~=true then all=false end
      if isdead[i] then any=true;dl[#dl+1]=i end
      if res[i]~=nil then asked=true end
    end
    if all then
      out.ev[#out.ev+1]={'OWN-DNSWD-BACK',{{'who',who(ids)},{'seconds',secs}}};s.after=nil
    elseif any then
      out.ev[#out.ev+1]={'OWN-DNSWD-NO-HELP',{{'who',who(dl)},{'seconds',secs},{'n',#s.r}}};s.after=nil
      for _,i in ipairs(dl) do nohelp[i]=true end
      local l={};for i in pairs(nohelp) do l[#l+1]=i end;table.sort(l);s.nohelp=l
      local d2={};for _,i in ipairs(dead) do if not nohelp[i] then d2[#d2+1]=i end end;dead=d2
    elseif not asked or now-a.t>=3600 then s.after=nil end
    if s.after~=nil then return out end
  end
  if #dead==0 then
    if s.paused and #s.r<M.HOUR_MAX then s.paused=false end
    return out
  end
  local last,first=nil,nil
  for _,t in ipairs(s.r) do if last==nil or t>last then last=t end;if first==nil or t<first then first=t end end
  if #s.r>=M.HOUR_MAX then
    if not s.paused then
      s.paused=true
      out.ev[#out.ev+1]={'OWN-DNSWD-PAUSED',{{'who',who(dead)},{'n',#s.r},{'next',math.floor(math.max(0,3600-(now-first)))}}}
    end
    return out
  end
  if last~=nil and now-last<M.RESTART_GAP then return out end
  s.paused=false
  s.r[#s.r+1]=now
  for _,k in ipairs(dead) do s.bad[k]=0 end
  s.after={t=now,ids=dead}
  out.restart=dead
  return out
end

return M
