-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage G part 2 (phase F6): the OpenVPN tunnel model (kind 'ovpn', device ovoN), the .ovpn profile
-- import into the ov_ovpn spec, the server order host -> port -> protocol, routes + kill switch in our tables, the
-- make-before-break server change (pure, no I/O). Python twin: py/ov_ovprof.py (the reference; read its header).
--   M.parse_profile(text) -> prof,blobs,err   M.describe(prof,tid,dev,gl_iface,source,role)   M.secrets_of(tid,blobs,u,p)
--   M.files(entry,run_dir)  M.spec(entry,idx,dev,run_dir,mark)  M.order(entry,cur)  M.pick(entry,cur,st,now,cfg,facts)
--   M.free_dev(used)  M.route_steps(dev,table)  M.killswitch_steps(table,dev)  M.probe_steps(dev)  M.live(fails,info,probe)
--   M.switch_plan(entry,old_dev,new_idx,new_dev,table,run_base)
local codes=require('ov_codes')
local O=require('ov_ovpn')
local S=require('ov_stops')
local M={}
local function C(key) return codes.code(key) end

M.MAX_TEXT=65536;M.MAX_BLOB=16384;M.MAX_REMOTES=32
M.RT_PROTO='199';M.BLACKHOLE_METRIC='65535'
M.PROBE_TABLE=5300;M.PROBE_PRIO=5100;M.DEAD_PROBES=S.val('ovpn_dead_probes')
local BLOCKS={ca=true,['tls-auth']=true,['tls-crypt']=true,['auth-user-pass']=true}
M.MAX_SERVERS=64  -- a12-72e Ф6 (see py)
local SAME={'cipher','auth','comp_lzo','key_direction','tls','mtu','auth_file'}
local function auth_path_ok(p)
  if type(p)~='string' or #p<14 or #p>213 or p:sub(1,13)~='/etc/openvpn/' or not p:sub(14):find('^[%w._/%-]+$') then return false end
  for seg in p:gmatch('[^/]+') do if seg=='..' then return false end end
  return true
end
local REFUSED_BLOCKS={cert=true,key=true,['tls-crypt-v2']=true,pkcs12=true,['extra-certs']=true,secret=true,
  ['http-proxy-user-pass']=true}
local CERT_BLOCKS={cert=true,key=true,pkcs12=true,['extra-certs']=true}
local PROTO={udp='udp',udp4='udp',tcp='tcp',['tcp-client']='tcp',tcp4='tcp',['tcp4-client']='tcp'}
local PEM_CA='-----BEGIN CERTIFICATE-----'
local PEM_KEY='-----BEGIN OpenVPN Static key V1-----'

local function int(v) return type(v)=='number' and v==math.floor(v) end
local function strip(s) return (s:gsub('^%s+',''):gsub('%s+$','')) end
local function has(s,sub) return s:find(sub,1,true)~=nil end
local function words(s) local o={};for w in s:gmatch('%S+') do o[#o+1]=w end;return o end
local function bad(reason) return nil,nil,{code=C('OWN-OVPN-PROFILE-BAD'),reason=reason} end
local function port_of(s)
  if O.digits(s) and #s<=5 and tonumber(s)>=1 and tonumber(s)<=65535 then return tonumber(s) end
  return nil
end
local function devn(dev)
  if type(dev)~='string' then return nil end
  local n=dev:match('^ovo(%d%d?)$')
  return n and tonumber(n) or nil
end
local function lines(text)
  local out,i={},1
  while true do
    local j=text:find('\n',i,true)
    if not j then out[#out+1]=text:sub(i);break end
    out[#out+1]=text:sub(i,j-1);i=j+1
  end
  return out
end

-- Nano p2 X1: the arguments of a verify-x509-name line (a quoted name may hold spaces) -> {name[,type]} | nil (see py)
function M.x509_args(ln)
  local rest=strip(ln:sub(#'verify-x509-name'+1))
  local name,tail
  if rest:sub(1,1)=='"' then
    local e=rest:find('"',2,true)
    if not e then return nil end
    name,tail=rest:sub(2,e-1),words(rest:sub(e+1))
  else
    local w=words(rest)
    if #w==0 then return nil end
    name=w[1];tail={}
    for i=2,#w do tail[#tail+1]=w[i] end
  end
  if not O.x509_ok(name) or #tail>1 or (tail[1]~=nil and not O.X509_TYPES[tail[1]]) then return nil end
  return {name,tail[1]}
end

function M.parse_profile(text)
  if type(text)~='string' or text=='' or #text>M.MAX_TEXT then return bad('text') end
  local blobs,block,buf={},nil,{}
  local opt={proto='udp',port=1194,auth_user_pass=false}
  local x509
  local remotes,names,tls_dir={},0,nil
  for _,raw in ipairs(lines(text)) do
    local ln=strip(raw)
    if block~=nil then
      if ln=='</'..block..'>' then
        local body=table.concat(buf,'\n')..'\n'
        if #body>M.MAX_BLOB then return bad('blob') end
        blobs[block]=body;block=nil;buf={}
      else buf[#buf+1]=ln end
    elseif ln~='' and ln:sub(1,1)~='#' and ln:sub(1,1)~=';' then
      local name=ln:match('^<([a-z0-9%-]+)>$')
      if name and #name<=24 then
        if REFUSED_BLOCKS[name] then return bad(CERT_BLOCKS[name] and 'client_cert' or name) end
        if not BLOCKS[name] or blobs[name] then return bad('block') end
        block=name
      else
        local w=words(ln)
        local k=w[1]
        local a1,a2,a3=w[2],w[3],w[4]
        if k=='remote' then
          if not a1 or #remotes+names>=M.MAX_REMOTES then return bad('remote') end
          local port=a2 and port_of(a2) or nil
          local proto=a3 and PROTO[a3] or nil
          if (a2 and port==nil) or (a3 and proto==nil) then return bad('remote') end
          if not O.ipv4(a1) then names=names+1
          else remotes[#remotes+1]={a1,port,proto} end
        elseif k=='proto' then
          if not a1 or not PROTO[a1] then return bad('proto') end
          opt.proto=PROTO[a1]
        elseif k=='port' then
          if not a1 or not port_of(a1) then return bad('port') end
          opt.port=port_of(a1)
        elseif k=='cipher' or k=='data-ciphers-fallback' then
          if not a1 or not O.CBC_OK[a1:upper()] then return bad('cipher') end
          opt.cipher=a1:upper()
        elseif k=='auth' then
          if not a1 or not O.AUTH_OK[a1:upper()] then return bad('auth') end
          opt.auth=a1:upper()
        elseif k=='comp-lzo' then
          local v=a1 or 'adaptive'
          if not O.COMP[v] then return bad('comp_lzo') end
          opt.comp_lzo=v
        elseif k=='compress' then return bad('compress')
        elseif k=='key-direction' then
          if a1~='0' and a1~='1' then return bad('key_direction') end
          opt.key_direction=tonumber(a1)
        elseif k=='tun-mtu' then
          if not a1 or not O.digits(a1) or tonumber(a1)<1280 or tonumber(a1)>1500 then return bad('mtu') end
          opt.mtu=tonumber(a1)
        elseif k=='dev' then
          if not a1 or a1:sub(1,3)~='tun' then return bad('tap') end
        elseif k=='dev-type' then
          if a1~='tun' then return bad('tap') end
        elseif k=='ca' or k=='tls-auth' or k=='tls-crypt' then
          if a1~='[inline]' then return bad('key_file') end
          if k=='tls-auth' and a2 then
            if a2~='0' and a2~='1' then return bad('key_direction') end
            tls_dir=tonumber(a2)
          end
        elseif k=='cert' or k=='key' or k=='pkcs12' or k=='tls-crypt-v2' or k=='secret' then
          return bad((k=='cert' or k=='key' or k=='pkcs12') and 'client_cert' or k)
        elseif k=='auth-user-pass' then
          if a1 then  -- a12-72e Ф6: only a file of GL's own OpenVPN store (see py)
            if not auth_path_ok(a1) then return bad('auth_file') end
            opt.auth_file=a1
          end
          opt.auth_user_pass=true
        elseif k=='verify-x509-name' then
          x509=M.x509_args(ln)
          if x509==nil then return bad('x509') end
        end
      end
    end
  end
  if block~=nil then return bad('block') end
  if not blobs.ca or not has(blobs.ca,PEM_CA) then return bad('ca') end
  if blobs['tls-auth'] and blobs['tls-crypt'] then return bad('tls_both') end
  local tls=blobs['tls-auth'] and 'auth' or (blobs['tls-crypt'] and 'crypt' or nil)
  if tls and not has(blobs['tls-'..tls],PEM_KEY) then return bad('tls_key') end
  if blobs['auth-user-pass'] then opt.auth_user_pass=true end  -- a12-72e Ф6: an inline login block
  if not opt.auth_user_pass then return bad('no_auth') end
  if #remotes==0 then return bad('remote') end
  local servers={}
  for _,r in ipairs(remotes) do
    local s={host=r[1],port=r[2] or opt.port,proto=r[3] or opt.proto}
    local dup=false
    for _,x in ipairs(servers) do
      if x.host==s.host and x.port==s.port and x.proto==s.proto then dup=true end
    end
    if not dup then servers[#servers+1]=s end
  end
  if x509~=nil then  -- a12-72e Ф6: the certificate name of this profile's server
    for _,s in ipairs(servers) do s.x509=x509[1];s.x509_type=x509[2] end
  end
  local kd=opt.key_direction
  if kd==nil and tls_dir~=nil then kd=tls_dir end
  if tls=='auth' and kd==nil then kd=1 end
  local prof={servers=servers,cipher=opt.cipher,auth=opt.auth,comp_lzo=opt.comp_lzo,
    key_direction=(tls=='auth') and kd or nil,tls=tls,mtu=opt.mtu,names=names,auth_file=opt.auth_file}
  return prof,{ca=blobs.ca,tls=tls and blobs['tls-'..tls] or nil,auth=blobs['auth-user-pass']},nil
end

local function same_server(a,b) return a.host==b.host and a.port==b.port and a.proto==b.proto end

-- a12-72e Ф6: the profiles of one GL tunnel server list -> prof,blobs,notes (see py/ov_ovprof.merge)
-- a12-81: the owner's switch of a server record / may the walk of this OpenVPN tunnel take host s (see py on, host_ok)
function M.on(rec) return type(rec)=='table' and rec.enabled~=false and rec.del~=true end
function M.host_ok(entry,s)
  if not M.on(s) or s.away==true then return false end
  local c=type(entry)=='table' and entry.countries or nil
  if type(c)~='table' or #c==0 then return true end
  for _,x in ipairs(c) do if x==s.country then return true end end
  return false
end

-- a12-81: may a running tunnel take the changed entry without touching its process? (see py adopt) -> ok, 0-based index | nil, entry
local SOFT={servers=true,out=true,mode=true,pin=true,countries=true,active=true,hold=true,provider=true,provider_auto=true,sessions_max=true}  -- a12-82: hold; a12-111: provider (the page's choice, read before each login)
function M.adopt(old,new,idx)
  for k,v in pairs(old) do if not SOFT[k] and new[k]~=v then return false,nil,nil end end
  for k,v in pairs(new) do if not SOFT[k] and old[k]~=v then return false,nil,nil end end
  if idx==nil then return true,nil,new end
  local c=(old.servers or {})[idx+1]
  if c==nil then return false,nil,nil end
  for i,s in ipairs(new.servers or {}) do
    if s.host==c.host and s.port==c.port and s.proto==c.proto and s.x509==c.x509 and s.x509_type==c.x509_type then return true,i-1,new end
  end
  local run,c2={},{}
  for k,v in pairs(new) do run[k]=v end
  for k,v in pairs(c) do c2[k]=v end
  c2.away=true
  run.servers={}
  for i,s in ipairs(new.servers or {}) do run.servers[i]=s end
  run.servers[#run.servers+1]=c2
  return true,#run.servers-1,run
end

function M.merge(items)
  local base,bblobs,servers,notes=nil,nil,{},{}
  for _,it in ipairs(type(items)=='table' and items or {}) do
    local sec=type(it)=='table' and it.sec or nil
    local text=type(it)=='table' and it.text or nil
    if type(text)~='string' then notes[#notes+1]={'OWN-OVPN-PROFILE-BAD',sec,'unread'}
    else
      local prof,blobs,b=M.parse_profile(text)
      if b~=nil then notes[#notes+1]={'OWN-OVPN-PROFILE-BAD',sec,b.reason}
      else
        local ok=true
        if base==nil then base,bblobs=prof,blobs
        else
          for _,k in ipairs(SAME) do if prof[k]~=base[k] then ok=false end end
          if blobs.ca~=bblobs.ca or blobs.tls~=bblobs.tls or blobs.auth~=bblobs.auth then ok=false end
          if not ok then notes[#notes+1]={'OWN-OVPN-PROFILE-MIXED',sec,'differs'} end
        end
        if ok then
          for _,sv in ipairs(prof.servers) do
            local dup=false
            for _,x in ipairs(servers) do if same_server(sv,x) then dup=true end end
            if not dup then
              if #servers>=M.MAX_SERVERS then notes[#notes+1]={'OWN-LIMIT',sec,'servers'};break end
              servers[#servers+1]=sv
            end
          end
        end
      end
    end
  end
  if base==nil then return nil,nil,notes end
  local out={}
  for k,v in pairs(base) do out[k]=v end
  out.servers=servers
  return out,bblobs,notes
end

-- a12-72e Ф6: an auth-user-pass file / inline block -> user,password or nil,nil (see py)
function M.login_text(text)
  if type(text)~='string' or #text>1024 then return nil,nil end
  local rows={}
  local t=text:gsub('\r','')
  local i=1
  while true do
    local j=t:find('\n',i,true)
    if not j then rows[#rows+1]=t:sub(i);break end
    rows[#rows+1]=t:sub(i,j-1);i=j+1
  end
  if #rows<2 or rows[1]=='' or rows[2]=='' then return nil,nil end
  return rows[1],rows[2]
end

function M.describe(prof,tid,dev,gl_iface,source,role)
  if type(prof)~='table' or type(tid)~='string' or not tid:match('^[tv]%d%d?$') or devn(dev)==nil then return nil end
  local srv={}
  for i,s in ipairs(prof.servers) do srv[i]={host=s.host,port=s.port,proto=s.proto,x509=s.x509,x509_type=s.x509_type} end
  return {id=tid,kind='ovpn',dev=dev,servers=srv,active=0,cipher=prof.cipher,auth=prof.auth,comp_lzo=prof.comp_lzo,
    key_direction=prof.key_direction,tls=prof.tls,mtu=prof.mtu,secrets='ovpn:'..tid,code=C('OWN-OVPN-IMPORTED'),
    gl_iface=gl_iface,source=source,role=role}
end

function M.secrets_of(tid,blobs,user,password)
  if type(blobs)~='table' or type(blobs.ca)~='string' then return nil,C('OWN-OVPN-PROFILE-BAD') end
  local _,b=O.auth_reply(user,password)
  if b~=nil then return nil,b end
  return {['ovpn:'..tid]={ca=blobs.ca,tls=blobs.tls,user=user,password=password}},nil
end

function M.files(entry,run_dir)
  local d=run_dir:gsub('/+$','')
  local out={{path=d..'/ca.pem',blob='ca'}}
  if entry.tls=='auth' or entry.tls=='crypt' then out[2]={path=d..'/tls.key',blob='tls'} end
  return out
end

function M.spec(entry,idx,dev,run_dir,mark)
  if type(entry)~='table' or not int(idx) or idx<0 or idx>=#(entry.servers or {}) or type(run_dir)~='string' then
    return nil
  end
  local s=entry.servers[idx+1]
  local d=run_dir:gsub('/+$','')
  local sp={dev=dev,host=s.host,port=s.port,proto=s.proto,ca=d..'/ca.pem'}
  if entry.tls=='auth' then
    sp.tls_auth=d..'/tls.key'
    sp.key_direction=entry.key_direction~=nil and entry.key_direction or 1
  elseif entry.tls=='crypt' then sp.tls_crypt=d..'/tls.key' end
  sp.cipher=entry.cipher;sp.auth=entry.auth;sp.comp_lzo=entry.comp_lzo;sp.mtu=entry.mtu;sp.mark=mark
  sp.x509=s.x509;sp.x509_type=s.x509_type  -- a12-72e Ф6: the certificate name of THIS server
  return sp
end

function M.order(entry,cur)
  local srv=type(entry)=='table' and entry.servers or {}
  local out={}
  if not int(cur) or cur<0 or cur>=#srv then
    for i=0,#srv-1 do out[#out+1]=i end
    return out
  end
  local c=srv[cur+1]
  local rank={}
  for i0=0,#srv-1 do
    if i0~=cur then
      local s=srv[i0+1]
      local r
      if s.host~=c.host then r=(s.port==c.port and s.proto==c.proto) and 0 or 1
      elseif s.proto==c.proto then r=2 else r=3 end
      rank[#rank+1]={r,i0}
    end
  end
  table.sort(rank,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)
  for _,x in ipairs(rank) do out[#out+1]=x[2] end
  return out
end

-- the server indexes the walk takes after `cur`, in order (a12-81: the owner's order / switches / pin - see py candidates)
-- a12-111 probewalk: the pre-auth liveness probe of OpenVPN (see py probe_alive / probe_view / probe_skipped / probe_ahead)
M.PROBE_FRESH=600
M.PROBE_AHEAD=4
M.PROBE_RENEW=120
local function pnum(v) return type(v)=='number' end
local function probe_sets(probe)  -- probe_view() -> dead, alive: {[0-based row index]=true}
  local d,a={},{}
  if type(probe)~='table' then return d,a end
  for _,i in ipairs(type(probe.dead)=='table' and probe.dead or {}) do if pnum(i) then d[i]=true end end
  for _,i in ipairs(type(probe.alive)=='table' and probe.alive or {}) do if pnum(i) then a[i]=true end end
  return d,a
end
function M.probe_alive(s,rec,now,fresh)  -- -> true | false | nil (unknown; see py)
  if type(rec)~='table' or type(rec.alive)~='boolean' or not pnum(rec.at) or type(s)~='table' then return nil end
  if not (now-rec.at>=0 and now-rec.at<fresh) then return nil end
  local port,proto=M.probe_ep(s)  -- a13-137 C10: the endpoint as ov_ovprobe.targets probes it (see py)
  if rec.proto~=nil and rec.proto~=proto then return nil end
  if rec.port~=nil and not (pnum(rec.port) and rec.port==port) then return nil end
  return rec.alive
end
function M.probe_ep(s)  -- a13-137 C10 -> port, 'tcp'|'udp' (see py probe_ep)
  local p=s.port
  local port=(type(p)=='number' and p==math.floor(p) and p>0 and p<65536) and p or 1194
  return port,(string.sub(tostring(s.proto or 'udp'),1,3)=='tcp') and 'tcp' or 'udp'
end
local function fresh_s(fresh) return (pnum(fresh) and fresh>0) and fresh or M.PROBE_FRESH end
function M.probe_view(entry,ovprobe,now,fresh,cal,ep)  -- -> {dead={idx...},alive={idx...}} | nil (see py: the calibration guard; ep: R2 M-1)
  if type(ovprobe)~='table' or type(entry)~='table' then return nil end
  local fr=fresh_s(fresh)
  local dead,alive={},{}
  for k,s in ipairs(entry.servers or {}) do
    if type(s)=='table' and type(s.host)=='string' and M.host_ok(entry,s) then
      local rec=ovprobe[s.host]
      local v=M.probe_alive(s,rec,now,fr)
      if v==true then alive[#alive+1]=k-1
      elseif v==false and not (type(ep)=='number' and rec.at<ep) then dead[#dead+1]=k-1 end  -- R2 M-1: no «dead» from before the episode
    end
  end
  if #alive==0 and cal~='ok' then dead={} end
  if #dead==0 and #alive==0 then return nil end
  return {dead=dead,alive=alive}
end
function M.candidates(entry,cur,st,now,ep,probe)  -- a12-83 R82-06: ep = the member's failure episode (see py); a12-111: probe (see py)
  st=O.norm(st)  -- a13-150: checked once
  local srv=entry.servers or {}
  local pd,pa=probe_sets(probe)
  local raw
  if entry.mode=='list' then
    local at=(int(cur) and cur>=0 and cur<#srv) and cur or -1
    raw={}
    for i=at+1,#srv-1 do raw[#raw+1]=i end
    for i=0,at-1 do raw[#raw+1]=i end
  else raw=M.order(entry,cur) end
  local cands={}
  for _,i in ipairs(raw) do if M.host_ok(entry,srv[i+1]) and not pd[i] then cands[#cands+1]=i end end
  -- a12-73: every host not tried yet first, the tried ones after (the OpenVPN walk memory, see py)
  local list,seen,pin,old={},{},nil,{}
  for k,i in ipairs(cands) do
    if not O.tried(st,srv[i+1].host,now,ep) then
      seen[i]=true
      if pin==nil and type(entry.pin)=='string' and srv[i+1].id==entry.pin then pin=i
      elseif O.tried(st,srv[i+1].host,now) then old[#old+1]={O.failed_at(st,srv[i+1].host),k,i}  -- an earlier episode's: after (see py)
      else list[#list+1]=i end
    end
  end
  table.sort(old,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)
  for _,x in ipairs(old) do list[#list+1]=x[3] end
  if next(pa)~=nil then  -- a12-111 probewalk: the hosts that answered the probe first among the untried ones (stable, see py)
    local l2={}
    for _,i in ipairs(list) do if pa[i] then l2[#l2+1]=i end end
    for _,i in ipairs(list) do if not pa[i] then l2[#l2+1]=i end end
    list=l2
  end
  if pin~=nil then table.insert(list,1,pin) end
  local rest={}
  for k,i in ipairs(cands) do if not seen[i] then rest[#rest+1]={O.failed_at(st,entry.servers[i+1].host),k,i} end end
  table.sort(rest,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)  -- the longest failed first (see py)
  for _,x in ipairs(rest) do list[#list+1]=x[3] end
  -- a12-82 (Fable -81 L1): the CURRENT server comes back last, never «excluded forever» (see py)
  if int(cur) and cur>=0 and cur<#srv and M.host_ok(entry,srv[cur+1]) and not pd[cur] and O.has_failed(st,srv[cur+1].host) then
    local inl=false
    for _,i in ipairs(list) do if i==cur then inl=true end end
    if not inl then list[#list+1]=cur end
  end
  return list
end

function M.probe_skipped(entry,cur,st,now,ep,probe)  -- a12-111 probewalk: distinct hosts skipped only by the probe (see py)
  local pd=probe_sets(probe)
  if next(pd)==nil or type(entry)~='table' then return 0 end
  st=O.norm(st)
  local srv=entry.servers or {}
  local seen,n={},0
  for _,i in ipairs(M.candidates(entry,cur,st,now,ep)) do
    local h=srv[i+1].host
    if pd[i] and not seen[h] and not O.tried(st,h,now,ep) then seen[h]=true;n=n+1 end
  end
  return n
end
function M.probe_ahead(entry,cur,st,now,ep,ovprobe,fresh,n)  -- a12-111 probewalk: the next untried hosts to probe (see py)
  if type(entry)~='table' then return {} end
  st=O.norm(st)
  n=n or M.PROBE_AHEAD
  local fr=fresh_s(fresh)
  local keep=fr-math.min(M.PROBE_RENEW,fr/2)
  local op=type(ovprobe)=='table' and ovprobe or {}
  local srv=entry.servers or {}
  local out,seen={},{}
  for _,i in ipairs(M.candidates(entry,cur,st,now,ep)) do
    local h=srv[i+1].host
    if #out>=n then break end
    local rec=op[h]
    -- reconcile -111: an answer from before the episode ep began (the failure) is asked for again too (see py)
    local old=type(rec)=='table' and type(ep)=='number' and type(rec.at)=='number' and rec.at<ep
    if type(h)=='string' and h:match('^[0-9]+%.[0-9]+%.[0-9]+%.[0-9]+$') and not seen[h] and not O.tried(st,h,now,ep)
        and (old or M.probe_alive(srv[i+1],rec,now,keep)==nil) then
      seen[h]=true;out[#out+1]=h
    end
  end
  return out
end

-- a12-108 (stand -106 restart82): a live process whose host the walk may no longer take is adopted, its row kept or added back at the
-- end marked away (from its own --remote / --verify-x509-name); the normal change moves it later (see py adopt_keep)
function M.adopt_keep(entry,argv)
  local a={}
  for _,v in ipairs(type(argv)=='table' and argv or {}) do if type(v)=='string' then a[#a+1]=v end end
  local r,x
  for i=1,#a do
    if a[i]=='--remote' and r==nil and i+3<=#a then r={a[i+1],a[i+2],a[i+3]}
    elseif a[i]=='--verify-x509-name' and x==nil and i+1<=#a then
      x={a[i+1]}
      if i+2<=#a and a[i+2]:sub(1,2)~='--' then x[2]=a[i+2] end
    end
  end
  if r==nil or r[1]=='' or not r[2]:match('^%d+$') or r[3]=='' or type(entry)~='table' then return nil,nil end
  local srv={}
  for i,s in ipairs(entry.servers or {}) do srv[i]=s end
  for i,s in ipairs(srv) do
    if type(s)=='table' and s.host==r[1] and tostring(s.port)==r[2] and s.proto==r[3] then return entry,i-1 end
  end
  local row={host=r[1],port=tonumber(r[2]),proto=r[3],away=true}
  if x~=nil then row.x509=x[1];row.x509_type=x[2] end
  local run={}
  for k,v in pairs(entry) do run[k]=v end
  srv[#srv+1]=row
  run.servers=srv
  return run,#srv-1
end

-- a12-82 (Fable -81 L1): every server row the owner left on is the same host (see py single_host)
function M.single_host(entry)
  local hosts,n={},0
  for _,s in ipairs(type(entry)=='table' and entry.servers or {}) do
    if type(s)=='table' and M.host_ok(entry,s) and s.host~=nil and not hosts[s.host] then hosts[s.host]=true;n=n+1 end
  end
  return n==1
end

-- a12-82 (owner rule 3, A81-13): is argv (a list) OUR openvpn of this tunnel on dev? -> idx | nil,why (see py adopt_match)
function M.adopt_match(entry,dev,run_dir,argv)
  local a={}
  for _,x in ipairs(type(argv)=='table' and argv or {}) do if type(x)=='string' then a[#a+1]=x end end
  local d=type(run_dir)=='string' and run_dir:gsub('/+$','') or ''
  local function after(opt,n)
    n=n or 1
    for i=1,#a-n do
      if a[i]==opt then
        local o={}
        for k=1,n do o[k]=a[i+k] end
        return o
      end
    end
    return nil
  end
  local wp=after('--writepid')
  if #a==0 or not a[1]:find('openvpn',1,true) or wp==nil or wp[1]~=d..'/pid' then return nil,'foreign' end
  local dv=after('--dev')
  if dv==nil or dv[1]~=dev then return nil,'dev' end
  local r=after('--remote',3)
  for i,s in ipairs(type(entry)=='table' and entry.servers or {}) do
    if r~=nil and s.host==r[1] and tostring(s.port)==r[2] and s.proto==r[3] and M.host_ok(entry,s) then return i-1,nil end
  end
  return nil,'host'
end

function M.pick(entry,cur,st,now,cfg,facts)
  local why={}
  local f={}
  st,cfg=O.norm(st),O.norm_cfg(cfg)  -- a13-150: checked once
  for k,v in pairs(type(facts)=='table' and facts or {}) do f[k]=v end
  f.single=M.single_host(entry)  -- a12-82: the only host of a member is retried by ovpn_self_retry
  for _,i in ipairs(M.candidates(entry,cur,st,now,f.ep,f.probe)) do  -- a12-111 probewalk: + the probe's view
    local ok,code,at=O.may_try(st,entry.servers[i+1].host,now,cfg,f)
    if ok then return i,nil,why end
    why[#why+1]={idx=i,code=code,at=at}  -- a12-73: no early end (an untried host later passes, see py pick)
  end
  return nil,C('OWN-OVPN-NO-CANDIDATE'),why
end

function M.free_dev(used)
  local u={}
  for _,d in ipairs(used or {}) do u[d]=true end
  for n=1,99 do if not u['ovo'..n] then return 'ovo'..n end end
  return nil
end

-- stage G part 3: the TWO devices of one OpenVPN tunnel: ovoN + the make-before-break twin ovo(N+50), N = 1..49
function M.devs(entry)
  local n=type(entry)=='table' and devn(entry.dev) or nil
  if n==nil or n<1 or n>49 then return {} end
  return {'ovo'..n,'ovo'..(n+50)}
end

-- used: a list of devices or a map {dev: process}
function M.mbb_dev(entry,used)
  local u={}
  for k,v in pairs(used or {}) do if type(k)=='string' then u[k]=true else u[v]=true end end
  for _,d in ipairs(M.devs(entry)) do if not u[d] then return d end end
  return nil
end

function M.route_steps(dev,table_)
  if devn(dev)==nil or not int(table_) or table_<1 or table_>=2^31 then return nil end
  local t=tostring(table_)
  return {{'ip','route','replace','blackhole','default','metric',M.BLACKHOLE_METRIC,'table',t,'proto',M.RT_PROTO},
    {'ip','route','replace','default','dev',dev,'table',t,'proto',M.RT_PROTO}}
end

function M.killswitch_steps(table_,dev)
  local t=tostring(table_)
  local out={{'ip','route','replace','blackhole','default','metric',M.BLACKHOLE_METRIC,'table',t,'proto',M.RT_PROTO}}
  if devn(dev)~=nil then out[2]={'ip','route','del','default','dev',dev,'table',t,'proto',M.RT_PROTO} end
  return out
end

function M.probe_steps(dev)
  local n=devn(dev)
  if n==nil then return nil end
  local t,p=tostring(M.PROBE_TABLE+n),tostring(M.PROBE_PRIO+n)
  return {add={{'ip','route','replace','default','dev',dev,'table',t,'proto',M.RT_PROTO},
      {'ip','rule','add','priority',p,'oif',dev,'lookup',t}},
    del={{'ip','rule','del','priority',p,'oif',dev,'lookup',t},{'ip','route','flush','table',t}}}  -- a12-105: the full spec (see py)
end

-- one probe through dev (see py): two targets at once, answered by the first answer -> argv or nil
function M.probe_argv(dev,targets)
  local ts={}
  for _,x in ipairs(type(targets)=='table' and targets or {targets}) do if #ts<2 and O.ipv4(x) then ts[#ts+1]=x end end
  if devn(dev)==nil or #ts==0 then return nil end
  if #ts==1 then return {'ping','-c','1','-W','1','-I',dev,ts[1]} end
  local function p(t) return '( ping -c 1 -W 1 -I '..dev..' '..t..' >/dev/null 2>&1 && kill -USR1 $$ ) & ' end
  return {'sh','-c','r=0; trap "r=1" USR1; '..p(ts[1])..'a=$!; '..p(ts[2])..
    'b=$!; [ $r = 1 ] || wait; kill $a $b 2>/dev/null; [ $r = 1 ]'}
end

function M.live(fails,info,probe)
  local f=(int(fails) and fails>=0) and fails or 0
  local i=type(info)=='table' and info or {}
  if probe==true then return 0,'alive',nil end
  if i.code==C('OWN-OVPN-TX-NO-RX') then return f+1,'dead',C('OWN-OVPN-TX-NO-RX') end
  if i.alive==true then return 0,'alive',C('OWN-PASSIVE-ALIVE') end
  if probe==false then
    f=f+1
    if f>=M.DEAD_PROBES then return f,'dead',C('OWN-OVPN-PROBE-FAIL') end
  end
  return f,'wait',nil
end

function M.switch_plan(entry,old_dev,new_idx,new_dev,table_,run_base)
  local run_dir=type(run_base)=='string' and (run_base:gsub('/+$','')..'/'..tostring(new_dev)) or nil
  local sp=run_dir and M.spec(entry,new_idx,new_dev,run_dir) or nil
  -- stage Б: table nil = a hot reserve (the channel route stays; see py/ov_ovprof.switch_plan)
  local rt
  if table_==nil then rt={} else rt=M.route_steps(new_dev,table_) end
  local pr=M.probe_steps(new_dev)
  if sp==nil or rt==nil or pr==nil or new_dev==old_dev or O.check(sp,run_dir)~=nil then return nil end
  -- a12-73 (stand 24.11): BREAK-before-make. NordVPN refuses a second concurrent login of the same account (AUTH_FAILED
  -- with the right password, MT3000 probe 18:36 and the walk 19:55), so the old process stops FIRST: one session per channel
  local steps={}
  if old_dev~=nil then
    local old=M.probe_steps(old_dev)
    steps[#steps+1]={['do']='stop',dev=old_dev}
    if old~=nil then steps[#steps+1]={['do']='cmds',argv=old.del} end
  end
  steps[#steps+1]={['do']='files',dev=new_dev,run_dir=run_dir,files=M.files(entry,run_dir)}
  steps[#steps+1]={['do']='start',dev=new_dev,idx=new_idx,spec=sp,run_dir=run_dir}
  steps[#steps+1]={['do']='wait',dev=new_dev,['for']='connected',seconds=30}
  steps[#steps+1]={['do']='cmds',argv=pr.add}
  steps[#steps+1]={['do']='probe',dev=new_dev}
  if #rt>0 then steps[#steps+1]={['do']='cmds',argv=rt} end
  steps[#steps+1]={['do']='active',idx=new_idx,dev=new_dev}
  return {steps=steps,on_fail={{['do']='stop',dev=new_dev},{['do']='cmds',argv=pr.del}},
    code=old_dev~=nil and C('OWN-OVPN-SWITCH') or C('OWN-OVPN-CONNECTED')}
end

return M
