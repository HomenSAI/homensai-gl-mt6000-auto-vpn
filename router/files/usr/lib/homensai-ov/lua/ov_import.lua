-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module: ONE read-only import of the GL VPN configuration into our model. Python twin: py/ov_import.py (the
-- reference: read its header for the model, the rules and the lessons behind them; same constants, codes and order).
--   local I=require('ov_import'); local model,secrets=I.import_gl(texts,opts)
-- Nothing is written, no GL provider script is called. WireGuard only in this phase (owner 21.11.2026).
local codes=require('ov_codes')
local U=require('ov_uci')
local P=require('ov_ovprof')
local M={}

M.DEV_PREFIX='ovw'
M.MAX_TUNNELS=8
M.MAX_CHANNELS=8
M.MAX_SERVERS=32
M.TABLE_BASE=5200
M.LANE_PRIO_BASE=5210
M.PAIR_PRIO=5290
M.SUPPRESS_PRIO=5200  -- Ф2 (N4): iif br-lan lookup main suppress_prefixlength 0
M.MARK_SHIFT=16
M.MARK_MASK='0x00ff0000'
M.DEFAULT_MTU=1420
M.DEFAULT_KEEPALIVE=25
M.LAN='br-lan'

local function C(key) return codes.code(key) end
local find=string.find

function M.valid_key(v)
  return type(v)=='string' and #v==44 and find(v,'^[A-Za-z0-9+/]+=$')~=nil
    and find('AEIMQUYcgkosw048',string.sub(v,43,43),1,true)~=nil
end

-- dotted IPv4 (no leading zeros) or nil; 0.x, 127.x, >=224.x, 169.254.x refused (product rule wg_seed)
function M.ipv4(v)
  if type(v)~='string' then return nil end
  local parts={}
  local start=1
  while true do
    local d=find(v,'.',start,true)
    if not d then parts[#parts+1]=string.sub(v,start);break end
    parts[#parts+1]=string.sub(v,start,d-1)
    start=d+1
  end
  if #parts~=4 then return nil end
  local out={}
  for i,p in ipairs(parts) do
    if not (p=='0' or find(p,'^[1-9]%d?%d?$')) then return nil end
    out[i]=tonumber(p)
    if out[i]>255 then return nil end
  end
  if out[1]==0 or out[1]==127 or out[1]>=224 or (out[1]==169 and out[2]==254) then return nil end
  return string.format('%d.%d.%d.%d',out[1],out[2],out[3],out[4])
end

function M.valid_host(h)
  if type(h)~='string' or #h<1 or #h>253 or find(h,'^[0-9.]+$') then return false end
  local labels=0
  for label in string.gmatch(h..'.','([^.]*)%.') do
    if #label<1 or #label>63 or not (find(label,'^[a-z0-9]$') or find(label,'^[a-z0-9][a-z0-9-]*[a-z0-9]$')) then
      return false
    end
    labels=labels+1
  end
  return labels>=2
end

-- 'host:port' -> host, port or nil (one colon only)
function M.endpoint(v)
  if type(v)~='string' then return nil end
  local _,colons=string.gsub(v,':','')
  if colons~=1 then return nil end
  local c=find(v,':',1,true)
  local host,port=string.lower(string.sub(v,1,c-1)),string.sub(v,c+1)
  if not find(port,'^%d+$') or #port>5 then return nil end
  local p=tonumber(port)
  if p<1 or p>65535 then return nil end
  if M.ipv4(host)==nil and not M.valid_host(host) then return nil end
  return host,p
end

function M.address(v)
  if type(v)~='string' then return nil end
  local slash=find(v,'/',1,true)
  local ip=slash and string.sub(v,1,slash-1) or v
  if M.ipv4(ip)==nil then return nil end
  if not slash then return ip..'/32' end
  local pre=string.sub(v,slash+1)
  if not (pre=='0' or find(pre,'^[1-9]%d?$')) or tonumber(pre)>32 then return nil end
  return ip..'/'..pre
end

local function bounded_int(v,lo,hi,default)
  v=U.one(v)
  if type(v)=='string' and find(v,'^%d+$') and #v<=6 then
    local n=tonumber(v)
    if n>=lo and n<=hi then return n end
  end
  return default
end

local function is_pool(h)
  return type(h)=='string' and find(h,'^[a-z0-9.-]+%.wg%.nordhold%.net$')~=nil and #h>#'.wg.nordhold.net'
end
M.is_pool=is_pool  -- a12-81: the page refuses a city pool without its server
local function pool_place(h)
  local city,cc=string.match(h,'^([a-z-]+)%.([a-z][a-z])%.wg%.nordhold%.net$')
  return city,cc
end
local function server_name(t)
  local cc,digits=string.match(t,'^([a-z][a-z])(%d+)%.[a-z0-9.-]+$')
  if cc and #digits<=5 then return cc end
  return nil
end
local function relay_name(t)
  local cc,city,num=string.match(t,'^([a-z][a-z])%-([a-z][a-z][a-z])%-wg%-(%d+)%.[a-z0-9.-]+$')
  if cc and #num<=4 then return cc,city end
  return nil
end

-- (country, city): explicit GL field, then the server name, the relay name, the pool host; else nil
function M.place(name,host,explicit)
  local country,city=nil,nil
  if type(explicit)=='string' and find(string.lower(explicit),'^[a-z][a-z]$') then country=string.lower(explicit) end
  for _,text in ipairs({name or false,host or false}) do
    if country==nil and type(text)=='string' then
      local t=string.lower(text)
      local cc=server_name(t)
      if cc then country=cc
      else
        local rc,rcity=relay_name(t)
        if rc then country,city=rc,rcity
        else
          local pcity,pcc=pool_place(t)
          if pcc then country,city=pcc,pcity end
        end
      end
    end
  end
  if city==nil and type(host)=='string' then
    local pcity,pcc=pool_place(string.lower(host))
    if pcc and pcc==country then city=pcity end
  end
  return country,city
end

-- Ф2: provider-neutral model (see py/ov_import.provider_of)
function M.provider_of(name,host)
  for _,v in ipairs({host or false,name or false}) do
    if type(v)=='string' then
      v=string.lower(v)
      if (#v>#'.nordvpn.com' and string.sub(v,-#'.nordvpn.com')=='.nordvpn.com') or v=='.nordvpn.com' or is_pool(v) then
        return 'nordvpn'
      end
    end
  end
  -- a12-111 item 31: Proton (its hosts, its Free server names US-FREE#125, proton-* names) - the reserve provider (see py)
  for _,v in ipairs({host or false,name or false}) do
    if type(v)=='string' and require('ov_prov').provider_of(v,nil)=='proton' then return 'proton' end
  end
  return 'wg'
end
local function unsafe(v) return find(v,'[%c`$;|&<>"\'\\]')~=nil end
local function display_ok(v) return #v>=1 and #v<=64 and find(v,'^[A-Za-z0-9 #._()+-]+$')~=nil end

-- a12-111 mt6000fit (Nano nordkeys D-hook F6): the NordVPN account of a GL group (see py group_identity)
function M.group_identity(identities,peer_groups,group)
  if group==nil then return nil end
  for _,x in ipairs(identities or {}) do
    local src=type(x)=='table' and x.source or nil
    local sec=type(src)=='string' and string.sub(src,1,10)=='wireguard:' and string.sub(src,11) or nil
    if x.provider=='nordvpn' and type(x.id)=='string' and sec~=nil and (peer_groups or {})[sec]==group then return x.id end
  end
  return nil
end

local function note(notes,key,source,detail)
  notes[#notes+1]={code=C(key),source=source,detail=detail}
end

local function concat(a,b) local out={};for _,x in ipairs(a) do out[#out+1]=x end;for _,x in ipairs(b) do out[#out+1]=x end;return out end

-- a GL wireguard.peer_N section -> server, identity, refusal key
-- a72c B3: resolve(name) -> IPv4 text | nil (from import_gl) turns the NAME of a GL end_point into the address `wg set` needs (the name
-- stays in server.resolved_from); without it, or unresolved, the refusal VPN-OWN-104 stays; a city POOL is never resolved
function M.read_peer(sec,resolve)
  for _,opt in ipairs({'private_key','public_key','presharedkey','preshared_key','end_point','endpoint','name','country','group_id'}) do
    local v=U.one(sec[opt])
    if v~=nil and unsafe(v) then return nil,nil,'OWN-VALUE-UNSAFE' end
  end
  for _,v in ipairs(concat(concat(U.many(sec.address_v4),U.many(sec.address)),U.many(sec.dns))) do
    if unsafe(v) then return nil,nil,'OWN-VALUE-UNSAFE' end
  end
  local priv,pub=U.one(sec.private_key),U.one(sec.public_key)
  local psk=U.one(sec.presharedkey)
  if psk==nil or psk=='' then psk=U.one(sec.preshared_key) end
  if psk=='' then psk=nil end
  if not priv or priv=='' or not pub or pub=='' then return nil,nil,'OWN-WG-KEY-MISSING' end
  if not M.valid_key(priv) or not M.valid_key(pub) or (psk~=nil and not M.valid_key(psk)) or priv==pub then
    return nil,nil,'OWN-WG-KEY-BAD'
  end
  local epv=U.one(sec.end_point)
  if epv==nil or epv=='' then epv=U.one(sec.endpoint) end
  local host,port=M.endpoint(epv)
  if not host then return nil,nil,'OWN-WG-ENDPOINT-BAD' end
  local raw=U.many(sec.address_v4)
  if #raw==0 then for _,a in ipairs(U.many(sec.address)) do if not find(a,':',1,true) then raw[#raw+1]=a end end end
  if #raw==0 then return nil,nil,'OWN-WG-ADDRESS-BAD' end
  local addrs={}
  for i,a in ipairs(raw) do addrs[i]=M.address(a);if addrs[i]==nil then return nil,nil,'OWN-WG-ADDRESS-BAD' end end
  local name=U.one(sec.name)
  if not (type(name)=='string' and display_ok(name)) then name=nil end
  local country,city=M.place(name,host,U.one(sec.country))
  local dns={}
  for _,x in ipairs(U.many(sec.dns)) do local d=M.ipv4(x);if d then dns[#dns+1]=d end end
  local server={name=name,host=host,port=port,pub=pub,psk=psk,country=country,city=city,group=U.one(sec.group_id),
    keepalive=bounded_int(sec.persistent_keepalive,0,65535,M.DEFAULT_KEEPALIVE)}
  local identity={private_key=priv,address=addrs,mtu=bounded_int(sec.mtu,1280,1500,M.DEFAULT_MTU),dns=dns}
  if is_pool(host) then
    server.proposed_host=(name and server_name(string.lower(name))) and string.lower(name) or nil
    return server,identity,'OWN-WG-ENDPOINT-POOL'
  end
  if M.ipv4(host)==nil then  -- stage A (T8): only IPv4 into `wg set`
    local ip=resolve and M.ipv4(resolve(host)) or nil
    if ip==nil then return server,identity,'OWN-HOST-NOT-IPV4' end
    server.host=ip
    server.resolved_from=host
  end
  return server,identity,nil
end

local function empty(v) return v==nil or v=='' or (type(v)=='table' and #v==0) end

local function rule_shape(r)
  if not empty(r.from_type) or not empty(r.from) then return nil end
  if empty(r.to_type) and empty(r.to) and empty(r.to_list_external) and (empty(r.to_manual) or r.to_manual=='0') then
    return 'pair'
  end
  if r.to_type=='ipset' and type(r.to)=='string' and #r.to<=31 and find(r.to,'^[A-Za-z0-9_]+$') then
    local lst=r.to_list_external
    if lst==nil or (type(lst)=='string' and #lst<=205 and find(lst,'^/etc/[A-Za-z0-9_./-]+$') and #lst>5
        and not find(lst,'..',1,true)) then
      return 'lane'
    end
  end
  return nil
end

local function wg_client(v) return type(v)=='string' and find(v,'^wgclient[1-9]%d?%d?%d?$')~=nil end
local function ovpn_client(v) return type(v)=='string' and find(v,'^ovpnclient[1-9]%d?%d?%d?$')~=nil end
M.rule_shape=rule_shape  -- F80-1 (ov_plan.rules_lan)
M.wg_client=wg_client
M.ovpn_client=ovpn_client
local function peer_section(v) return type(v)=='string' and find(v,'^peer_%d+$')~=nil and #v<=14 end

-- stage G part 2: a GL OpenVPN client -> the ov_ovprof entry (kind 'ovpn', ovoN) when the executor read its profile
-- (texts.ovpn_profiles[<network config>]) and the ovpnclient section holds the login; otherwise VPN-OWN-009 as before.
-- [проверить на стенде] the GL keys ovpnclient.<config>.username/password and the profile path.
M.MAX_LIST=32
local function list_sec_ok(x) return type(x)=='string' and #x>=1 and #x<=40 and find(x,'^[A-Za-z0-9_]+$')~=nil end
local function path_noup(p) for seg in p:gmatch('[^/]+') do if seg=='..' then return false end end;return true end
local function ovpn_path_ok(p)
  return type(p)=='string' and #p>=14 and #p<=213 and p:sub(1,13)=='/etc/openvpn/' and find(p:sub(14),'^[A-Za-z0-9._/-]+$')~=nil
    and path_noup(p)
end
local function vpn_list_ok(p) return type(p)=='string' and find(p,'^/etc/vpn_profiles%.d/profile%d+$')~=nil and #p<=36 end

-- a12-72e Ф6: a GL server list file -> its section names (see py/ov_import.list_secs)
function M.list_secs(text)
  local out={}
  if type(text)~='string' then return out end
  for line in (text..'\n'):gmatch('([^\n]*)\n') do
    local x=line:gsub('^%s+',''):gsub('%s+$','')
    local dup=false
    for _,y in ipairs(out) do if y==x then dup=true end end
    if list_sec_ok(x) and not dup and #out<M.MAX_LIST then out[#out+1]=x end
  end
  return out
end

local function parsed_of(texts)
  local out={}
  for _,cfg in ipairs({'network','ovpnclient','route_policy'}) do
    local t=type(texts)=='table' and texts[cfg] or nil
    out[cfg]=(U.parse_show(type(t)=='string' and t or ''))
  end
  return out
end

-- -73 indep: every route_policy rule, the enabled ones first (GL order), then the disabled ones (see py _rules)
local function rules_of(rp)
  local on,off={},{}
  for _,r in ipairs(rp or {}) do
    if r['.type']=='rule' then if r.enabled=='1' then on[#on+1]=r else off[#off+1]=r end end
  end
  for _,r in ipairs(off) do on[#on+1]=r end
  return on
end

local function net_by_of(parsed)
  local net_by={}
  for _,x in ipairs(parsed.network) do if x['.type']=='interface' then net_by[x['.name']]=x end end
  return net_by
end
local function digits(x) return type(x)=='string' and #x>=1 and #x<=9 and find(x,'^%d+$')~=nil end
-- a12-111 mt6000fit F4: the GL client a rule without `via` names ('96690_9' / 'peer_2008') or nil (see py rule_client)
function M.rule_client(rule)
  local vt=U.one(rule.via_type)
  if vt=='openvpn' then
    local gid,cid=U.one(rule.group_id),U.one(rule.client_id)
    if digits(gid) and digits(cid) then return gid..'_'..cid end
  elseif vt=='wireguard' then
    local pid=U.one(rule.peer_id)
    if digits(pid) then return 'peer_'..pid end
  end
  return nil
end
-- a12-111 mt6000fit F4: the GL client of a rule (its via, else the ONE GL interface whose config is the rule's client; see py rule_via)
function M.rule_via(rule,net_by)
  local via=U.one(rule.via)
  if via~=nil then return via end
  local vt=U.one(rule.via_type)
  local cfg=M.rule_client(rule)
  if cfg==nil then return nil end
  local proto,ok=nil,nil
  if vt=='openvpn' then proto,ok='ovpnclient',ovpn_client elseif vt=='wireguard' then proto,ok='wgclient',wg_client else return nil end
  local hits={}
  for n,x in pairs(net_by or {}) do
    if ok(n) and x.proto==proto and U.one(x.config)==cfg then hits[#hits+1]=n end
  end
  table.sort(hits)
  if #hits==1 then return hits[1] end
  return nil
end

local function ovpn_rules(parsed)
  local net_by=net_by_of(parsed)
  local out={}
  for _,r in ipairs(rules_of(parsed.route_policy)) do
    local via=M.rule_via(r,net_by)  -- a12-111 mt6000fit F4
    if ovpn_client(via) then
      out[#out+1]={r,via,U.one((net_by[via] or {}).config)}
    end
  end
  return out
end

local function ovpn_secs(cfg,rule,lists)
  local secs={}
  if list_sec_ok(cfg) then secs[1]=cfg end
  for _,x in ipairs(M.list_secs(type(lists)=='table' and lists[rule] or nil)) do
    local dup=false
    for _,y in ipairs(secs) do if y==x then dup=true end end
    if not dup then secs[#secs+1]=x end
  end
  return secs
end

-- a12-72e Ф6 (Nano p3 D3): may cmd_import read this GL file (see py read_ok)
function M.read_ok(path,kind)
  if type(path)~='string' or find(path,'..',1,true) then return false end
  if kind=='list' then return vpn_list_ok(path) end
  if kind=='ovpn' then return ovpn_path_ok(path) end
  if kind=='lane' then return #path>5 and #path<=205 and find(path,'^/etc/[A-Za-z0-9_./-]+$')~=nil end
  return false
end

function M.ovpn_list_paths(texts)
  local out={}
  for _,x in ipairs(ovpn_rules(parsed_of(texts))) do
    local path=U.one(x[1].profiles)
    if vpn_list_ok(path) then out[x[1]['.name']]=path end
  end
  return out
end

-- a12-72e merge (s14, pure): the GL server lists of the WireGuard rules (-73 indep: enabled or not) -> {rule section: path} (see py)
function M.wg_list_paths(texts)
  local out={}
  local parsed=parsed_of(texts)
  local net_by=net_by_of(parsed)
  for _,r in ipairs(rules_of(parsed.route_policy)) do
    local via=M.rule_via(r,net_by)  -- a12-111 mt6000fit F4
    if wg_client(via) then
      local path=U.one(r.profiles)
      if vpn_list_ok(path) then out[r['.name']]=path end
    end
  end
  return out
end

-- a12-72e merge (s14): a GL WireGuard server list ('<group_id>_<peer_id>' / 'peer_N' lines) -> peer sections in order (see py)
function M.wg_list_peers(text)
  local out,seen={},{}
  for _,x in ipairs(M.list_secs(text)) do
    local n=x:match('^%d+_(%d+)$') or x:match('^peer_(%d+)$')
    local g=x:match('^(%d+)_%d+$')
    if n and #n<=9 and (g==nil or #g<=9) and not seen['peer_'..n] then seen['peer_'..n]=true;out[#out+1]='peer_'..n end
  end
  return out
end

local function sec_path(sections,sec)
  for _,y in ipairs(sections) do
    if y['.name']==sec then
      local path=U.one(y.path)
      if ovpn_path_ok(path) then return path end
      return nil
    end
  end
  return nil
end

function M.ovpn_profile_paths(texts,lists)
  local parsed=parsed_of(texts)
  local out={}
  for _,x in ipairs(ovpn_rules(parsed)) do
    for _,sec in ipairs(ovpn_secs(x[3],x[1]['.name'],lists)) do
      local path=sec_path(parsed.ovpnclient,sec)
      if path then out[sec]=path end
    end
  end
  return out
end

function M.ovpn_auth_paths(profiles)
  local set,out={},{}
  for _,text in pairs(type(profiles)=='table' and profiles or {}) do
    local prof,_,b=P.parse_profile(text)
    local a=b==nil and prof.auth_file or nil
    if ovpn_path_ok(a) and not set[a] then set[a]=true;out[#out+1]=a end  -- Nano merge72e p2 X1: GL's store only (see py)
  end
  table.sort(out)
  return out
end

function M.lane_list_paths(texts)
  local out,set={},{}
  for _,r in ipairs(rules_of(parsed_of(texts).route_policy)) do
    if rule_shape(r)=='lane' then
      local path=U.one(r.to_list_external)
      if type(path)=='string' and #path>5 and #path<=205 and find(path,'^/etc/[A-Za-z0-9_./-]+$') and not find(path,'..',1,true)
        and not set[path] then
        set[path]=true;out[#out+1]=path
      end
    end
  end
  table.sort(out)
  return out
end

local function ovpn_login(sections,cfg,prof,blobs,auths)
  if type(blobs.auth)=='string' then
    local u,p=P.login_text(blobs.auth)
    if u~=nil then return u,p,'inline' end
  end
  if prof.auth_file then
    local u,p=P.login_text(type(auths)=='table' and auths[prof.auth_file] or nil)
    if u~=nil then return u,p,'file' end
  end
  local sec={}
  for _,x in ipairs(sections) do if x['.name']==cfg then sec=x;break end end
  local u,p=U.one(sec.username),U.one(sec.password)
  if u and u~='' and p and p~='' then return u,p,'client' end
  local gid=U.one(sec.group_id)
  if gid and gid~='' then
    for _,g in ipairs(sections) do
      if g['.type']=='groups' and U.one(g.group_id)==gid then
        local gu,gp=U.one(g.username),U.one(g.password)
        if gu and gu~='' and gp and gp~='' then return gu,gp,'group' end
        break
      end
    end
  end
  return u,p,nil
end

-- stage G part 2 + a12-72e Ф6: a GL OpenVPN client (+ every profile of its GL server list) -> one ov_ovprof entry (see py)
local function ovpn_entry(via,cfg,shape,sections,texts,n,secrets,notes,rule,unrun)
  local source='ovpnclient:'..(cfg or '?')
  local base={gl_iface=via,source=source,role=shape,code=C('OWN-OVPN-DEFERRED')}
  if type(unrun)=='string' and unrun~='' then  -- a12-73: the openvpn binary cannot run at all (VPN-OWN-167, see py)
    note(notes,'OWN-OVPN-UNRUNNABLE',source,unrun)
    base.code=C('OWN-OVPN-UNRUNNABLE');base.reason=unrun
    return base
  end
  local profiles=type(texts.ovpn_profiles)=='table' and texts.ovpn_profiles or {}
  local items,any={},false  -- an unread profile of the list stays in the items (merge names it, see py)
  for _,x in ipairs(ovpn_secs(cfg,rule,texts.ovpn_lists)) do
    items[#items+1]={sec=x,text=profiles[x]}
    if type(profiles[x])=='string' then any=true end
  end
  if not any then return base end
  local prof,blobs,mnotes=P.merge(items)
  local bad,got,tid,how
  if prof==nil then
    bad={code=C('OWN-OVPN-PROFILE-BAD'),reason=mnotes[1] and mnotes[1][3] or 'text'}
  else
    for _,x in ipairs(mnotes) do note(notes,x[1],'ovpnclient:'..tostring(x[2]),x[3]) end
    tid='v'..n
    local u,p
    u,p,how=ovpn_login(sections,cfg,prof,blobs,texts.ovpn_auth)
    local why
    got,why=P.secrets_of(tid,blobs,u,p)
    if why~=nil then bad={code=C('OWN-OVPN-PROFILE-BAD'),reason='credentials'} end
  end
  if bad~=nil then
    note(notes,'OWN-OVPN-PROFILE-BAD',source,bad.reason)
    base.reason=bad.reason
    return base
  end
  for k,v in pairs(got) do secrets[k]=v end
  local detail='servers='..#prof.servers
  if #items>1 then detail=detail..' profiles='..#items end
  if how~='client' then detail=detail..' login='..tostring(how) end
  note(notes,'OWN-OVPN-IMPORTED',source,detail)
  return P.describe(prof,tid,'ovo'..n,via,source,shape)
end

local function list_key(text)
  if type(text)~='string' then return nil end
  local set,rows={},{}
  for line in (text..'\n'):gmatch('([^\n]*)\n') do
    local x=line:gsub('^%s+',''):gsub('%s+$','')
    if x~='' and x:sub(1,1)~='#' and not set[x] then set[x]=true;rows[#rows+1]=x end
  end
  if #rows==0 then return nil end
  table.sort(rows)
  return table.concat(rows,'\n')
end

M.list_key=list_key  -- -73 indep: ov_main.lanes_read (GL's list has entries?)

-- a72c B3: opts.resolved ({name=ip}) and/or opts.resolve (function name -> ip | nil, called once per name) -> resolver | nil, counters
local function make_resolver(opts)
  local known=type(opts.resolved)=='table' and opts.resolved or {}
  local fn=type(opts.resolve)=='function' and opts.resolve or nil
  local stat={ok=0,fail=0}
  if next(known)==nil and fn==nil then return nil,stat end
  local cache={}
  local function resolve(name)
    if cache[name]==nil then
      local ip=nil
      if known[name]~=nil then ip=known[name]
      elseif fn~=nil then
        local okc,v=pcall(fn,name)
        if okc then ip=v end
      end
      ip=type(ip)=='string' and M.ipv4(ip) or nil
      cache[name]=ip or false
      if ip then stat.ok=stat.ok+1 else stat.fail=stat.fail+1 end
    end
    return cache[name] or nil
  end
  return resolve,stat
end

-- `nslookup <name>` (busybox / bind) -> the IPv4 addresses of the ANSWER (the resolver's own address before the first Name: line is skipped)
function M.parse_nslookup(text)
  local out,seen_name={},false
  if type(text)~='string' then return out end
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    line=string.gsub(line,'^%s+','');line=string.gsub(line,'%s+$','')
    if string.sub(line,1,5)=='Name:' then seen_name=true
    else
      local a,rest=string.match(line,'^Address %d+:%s*([%d.]+)(.*)$')
      if not a then a,rest=string.match(line,'^Address:%s*([%d.]+)(.*)$') end
      if a and seen_name then
        rest=string.gsub(rest,'^[#:]%d+','')
        if rest=='' or string.find(rest,'^%s') then
          local ip=M.ipv4(a)
          if ip then
            local dup=false
            for _,x in ipairs(out) do if x==ip then dup=true end end
            if not dup then out[#out+1]=ip end
          end
        end
      end
    end
  end
  return out
end

-- `resolveip -4 <name>` (one address per line) -> IPv4 list
function M.parse_resolveip(text)
  local out={}
  if type(text)~='string' then return out end
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    line=string.gsub(line,'^%s+','');line=string.gsub(line,'%s+$','')
    local ip=M.ipv4(line)
    if ip then
      local dup=false
      for _,x in ipairs(out) do if x==ip then dup=true end end
      if not dup then out[#out+1]=ip end
    end
  end
  return out
end

function M.import_gl(texts,opts)
  texts=type(texts)=='table' and texts or {}
  opts=type(opts)=='table' and opts or {}
  local country_mode=opts.country_mode=='any' and 'any' or 'strict'
  local resolver,rstat=make_resolver(opts)
  local notes={}
  local parsed={}
  for _,cfg in ipairs({'network','wireguard','ovpnclient','route_policy'}) do
    local text=texts[cfg]
    if type(text)~='string' then text='' end
    local secs,bad=U.parse_show(text)
    parsed[cfg]=secs
    if bad>0 then note(notes,'OWN-UCI-UNREADABLE',cfg,string.format('lines=%d',bad)) end
  end
  local model={schema=1,country_mode=country_mode,identities={},servers={},tunnels={},channels={},openvpn={},notes=notes}
  local secrets={}
  if #parsed.route_policy==0 or #parsed.network==0 then
    note(notes,'OWN-UCI-UNREADABLE',#parsed.route_policy==0 and 'route_policy' or 'network','empty')
    return model,secrets
  end
  local peers,peer_by={},{}
  for _,s in ipairs(parsed.wireguard) do
    if s['.type']=='peers' and peer_section(s['.name']) then peers[#peers+1]=s;peer_by[s['.name']]=s end
  end
  local net_by={}
  for _,s in ipairs(parsed.network) do if s['.type']=='interface' then net_by[s['.name']]=s end end

  local server_by_source,identity_by_key,srv_by_id,peer_cache={},{},{},{}
  local NONE={}
  local function peer_read(section)
    if not peer_cache[section] then
      local srv,ident,refusal=M.read_peer(peer_by[section],resolver)
      peer_cache[section]={srv,ident,refusal}
    end
    local c=peer_cache[section]
    return c[1],c[2],c[3]
  end
  local function server_of(section)
    local source='wireguard:'..section
    local known=server_by_source[source]
    if known==NONE then return nil end
    if known then return known end
    local srv,ident,refusal=peer_read(section)
    if srv==nil then server_by_source[source]=NONE;note(notes,refusal,source);return nil end
    for _,other in ipairs(model.servers) do
      if other.pub==srv.pub and other.host==srv.host and other.port==srv.port then
        server_by_source[source]=NONE;note(notes,'OWN-DUP-SERVER',source,other.id);return nil
      end
    end
    if #model.servers>=M.MAX_TUNNELS*M.MAX_SERVERS then
      server_by_source[source]=NONE;note(notes,'OWN-LIMIT',source,'servers');return nil
    end
    local ikey=ident.private_key..'\n'..table.concat(ident.address,',')..'\n'..ident.mtu
    if not identity_by_key[ikey] then
      local iid='i'..(#model.identities+1)
      identity_by_key[ikey]=iid
      local addr={};for i,a in ipairs(ident.address) do addr[i]=a end
      model.identities[#model.identities+1]={id=iid,source=source,address=addr,mtu=ident.mtu,dns=ident.dns,
        provider=M.provider_of(srv.name,srv.resolved_from or srv.host)}  -- Nano a72c X2: the provider is told by the NAME GL stored
      secrets['key:'..iid]=ident.private_key
    end
    local sid='s'..(#model.servers+1)
    local entry={id=sid,source=source,name=srv.name,host=srv.host,port=srv.port,pub=srv.pub,psk=srv.psk~=nil,
      identity=identity_by_key[ikey],keepalive=srv.keepalive,country=srv.country,city=srv.city,group=srv.group,
      usable=refusal==nil,provider=M.provider_of(srv.name,srv.resolved_from or srv.host)}
    if srv.resolved_from~=nil then entry.host_name=srv.resolved_from end
    if refusal~=nil then
      entry.code=C(refusal)
      entry.proposed_host=srv.proposed_host
      note(notes,refusal,source)
    end
    if srv.psk~=nil then secrets['psk:'..sid]=srv.psk end
    model.servers[#model.servers+1]=entry
    srv_by_id[sid]=entry
    server_by_source[source]=sid
    return sid
  end

  -- a12-111 mt6000fit: the HOOK of F3 (a GL provider peer with a NordVPN server name and no key; F3 lives on fix/a12-111-nordkeys,
  -- see py keyless; integ -111: F3 is in - ov_nordkeys.hook, nil = the peer stays skipped with VPN-OWN-003)
  local function keyless(sec,group,iid) return require('ov_nordkeys').hook(peer_by[sec],group,iid,opts,function(k,s) note(notes,k,s) end) end
  local function nord_name(v) return type(v)=='string' and find(v,'^%l%l%d%d?%d?%d?%d?%.nordvpn%.com$')~=nil end
  -- a12-111 mt6000fit F1/F3: what of this GL tunnel waits for the proof through a tunnel -> a model.wait entry or nil (see py wait_of)
  local function wait_of(iface,order,ids,base,group,shape,tid)
    local pool,sv={},{}
    for _,i in ipairs(ids) do if srv_by_id[i]~=nil then sv[#sv+1]=srv_by_id[i] end end  -- Nano nordkeys D-hook F3: known records only
    for _,s in ipairs(sv) do
      if s.code==C('OWN-WG-ENDPOINT-POOL') and nord_name(s.proposed_host) then pool[#pool+1]=s.id end
    end
    local iid=nil
    if base~=nil and srv_by_id[base]~=nil then iid=srv_by_id[base].identity end
    if iid==nil then for _,s in ipairs(sv) do if iid==nil and s.provider=='nordvpn' then iid=s.identity end end end
    if iid~=nil then
      local prov,found=nil,false
      for _,x in ipairs(model.identities) do if not found and x.id==iid then prov=x.provider;found=true end end  -- the first, as py
      if prov~='nordvpn' then iid=nil end
    end
    if iid==nil then  -- Nano nordkeys D-hook F6: the account of the GL group (see py)
      local pg={}
      for k,v in pairs(peer_by) do pg[k]=U.one(v.group_id) end
      iid=M.group_identity(model.identities,pg,group)
    end
    local known={}
    for _,x in ipairs(model.servers) do
      for _,k in ipairs({'name','host_name','proposed_host'}) do if type(x[k])=='string' then known[string.lower(x[k])]=true end end
    end
    local kl={}
    for _,sec in ipairs(order) do
      local _s,_i,refusal=peer_read(sec)
      if refusal=='OWN-WG-KEY-MISSING' then
        local r=keyless(sec,group,iid)
        if r~=nil and not known[r.name] and #kl<M.MAX_SERVERS then known[r.name]=true;kl[#kl+1]=r end
      end
    end
    if tid==nil and (shape~='pair' or (#pool==0 and #kl==0)) then return nil end
    if tid~=nil and #kl==0 then return nil end
    local w={gl_iface=iface,role=shape,tunnel=tid,servers=tid==nil and pool or {},keyless=kl}
    model.wait=model.wait or {}
    model.wait[#model.wait+1]=w
    note(notes,'OWN-PROOF-WAIT','network:'..iface,string.format('tunnel=%s pool=%d keyless=%d',tid or '-',#w.servers,#kl))
    return w
  end

  local tunnel_by_iface={}
  local function tunnel_of(rule,iface)
    local known=tunnel_by_iface[iface]
    if known==NONE then return nil end
    if known then return known end
    local net=net_by[iface] or {}
    local section=U.one(net.config)
    if not section or not peer_by[section] then
      local pid=U.one(rule.peer_id)
      section=(type(pid)=='string' and find(pid,'^%d+$') and #pid<=9) and 'peer_'..pid or nil
    end
    if not section or not peer_by[section] then
      tunnel_by_iface[iface]=NONE;note(notes,'OWN-NO-WG-SERVER','network:'..iface,'no peer');return nil
    end
    local base=server_of(section)
    local group=U.one(peer_by[section].group_id)
    local same_group={}
    if group~=nil then
      for _,s in ipairs(peers) do
        if s['.name']~=section and U.one(s.group_id)==group then same_group[#same_group+1]=s['.name'] end
      end
    end
    local wl=type(texts.wg_lists)=='table' and texts.wg_lists or {}
    local glist={}
    for _,x in ipairs(M.wg_list_peers(wl[rule['.name']])) do if peer_by[x] then glist[#glist+1]=x end end
    local order,outl={section},{}
    if #glist>0 then  -- a12-72e merge (s14): the tunnel's GL list is the source of truth (see py tunnel_of)
      local inl={[section]=true}
      for _,x in ipairs(glist) do if x~=section then order[#order+1]=x;inl[x]=true end end
      for _,x in ipairs(same_group) do if not inl[x] then outl[#outl+1]=x end end
    else
      for _,x in ipairs(same_group) do order[#order+1]=x end  -- no readable GL list: the GL group (as before)
    end
    local ids,seen={},{}
    for _,sec in ipairs(order) do
      local sid=server_of(sec)
      if sid and not seen[sid] then seen[sid]=true;ids[#ids+1]=sid end
    end
    local usable,first={},nil
    for _,i in ipairs(ids) do if srv_by_id[i].usable then usable[#usable+1]=i;if i==base then first=base end end end
    if #usable==0 then
      tunnel_by_iface[iface]=NONE
      local w=wait_of(iface,order,ids,base,group,rule_shape(rule),nil)  -- a12-111 mt6000fit F1: the tunnel comes when proven
      note(notes,'OWN-NO-WG-SERVER','network:'..iface,w~=nil and 'wait=proof' or nil)
      return nil
    end
    first=first or usable[1]
    local countries=nil
    if country_mode=='strict' and srv_by_id[first].country~=nil then countries={srv_by_id[first].country} end
    local unknown=country_mode=='strict' and countries==nil  -- Nano D9: «same country» never silently off
    if unknown then note(notes,'OWN-COUNTRY-UNKNOWN',srv_by_id[first].source,'tunnel='..iface) end
    local listed,other={},{}
    for _,i in ipairs(ids) do
      local s=srv_by_id[i]
      if countries~=nil and s.country~=countries[1] then note(notes,'OWN-COUNTRY-OUTSIDE',s.source,'tunnel='..iface)
        if s.country~=nil then other[#other+1]=i end  -- Ф3: a lane may use them when its own country is dead
      elseif unknown and s.host~=srv_by_id[first].host then -- only other ports of the same host
      else listed[#listed+1]=i end
    end
    if #listed>M.MAX_SERVERS then
      note(notes,'OWN-LIMIT','network:'..iface,'servers')
      local cut={};for k=1,M.MAX_SERVERS do cut[k]=listed[k] end;listed=cut
    end
    local skipped={}  -- s14: the group peers the tunnel would have taken without its GL list (see py)
    for _,x in ipairs(outl) do
      local srv=peer_read(x)
      if srv~=nil and (countries==nil or srv.country==countries[1]) and #skipped<8 then skipped[#skipped+1]=x end
    end
    if #skipped>0 then
      note(notes,'OWN-WG-GL-LIST','network:'..iface,'list='..tostring(U.one(rule.profiles))..' servers='..#listed..
        ' skipped='..table.concat(skipped,','))
    end
    if #model.tunnels>=M.MAX_TUNNELS then
      tunnel_by_iface[iface]=NONE;note(notes,'OWN-LIMIT','network:'..iface,'tunnels');return nil
    end
    local tid='t'..(#model.tunnels+1)
    model.tunnels[#model.tunnels+1]={id=tid,dev=M.DEV_PREFIX..(#model.tunnels+1),kind='wg',gl_iface=iface,
      identity=srv_by_id[first].identity,servers=listed,active=first,countries=countries,cost=0}
    if #other>0 then  -- only when there are some (absent otherwise, as in the Python twin)
      local cut={};for k=1,math.min(#other,M.MAX_SERVERS) do cut[k]=other[k] end
      model.tunnels[#model.tunnels].other=cut
    end
    tunnel_by_iface[iface]=tid
    wait_of(iface,order,ids,base,group,rule_shape(rule),tid)  -- a12-111 mt6000fit F3: the keyless peers of this tunnel
    return tid
  end

  local pair_members,lanes,seen_ovpn={},{},{}
  local function add_member(shape,r,tid)
    if shape=='pair' then
      local dup=false
      for _,x in ipairs(pair_members) do if x==tid then dup=true end end
      if not dup then pair_members[#pair_members+1]=tid end
    else lanes[#lanes+1]={r,tid} end
  end
  for _,r in ipairs(rules_of(parsed.route_policy)) do
    do
      local via=M.rule_via(r,net_by)  -- a12-111 mt6000fit F4: a rule without `via` - its client derived (or nil)
      local rid='route_policy:'..r['.name']
      local shape=rule_shape(r)
      if shape==nil then note(notes,'OWN-RULE-UNSUPPORTED',rid)
      elseif ovpn_client(via) and not seen_ovpn[via] and #model.openvpn>=M.MAX_TUNNELS then
        note(notes,'OWN-OVPN-DEFERRED',rid,via)  -- Nano a47f7baa X1: at most MAX_TUNNELS OpenVPN clients (see py)
      elseif ovpn_client(via) then
        if not seen_ovpn[via] then
          seen_ovpn[via]=true
          local net=net_by[via] or {}
          model.openvpn[#model.openvpn+1]=ovpn_entry(via,U.one(net.config),shape,parsed.ovpnclient,texts,
            #model.openvpn+1,secrets,notes,r['.name'],opts.ovpn_unrunnable)
        end
        local ov
        for _,e in ipairs(model.openvpn) do if e.gl_iface==via then ov=e end end
        -- stage G part 3: an imported OpenVPN tunnel is a channel member like a WG tunnel (see py)
        if ov.kind=='ovpn' then
          if r.enabled~='1' then note(notes,'OWN-GL-RULE-OFF',rid,via) end  -- -73 indep (see py)
          add_member(shape,r,ov.id)
        else  -- every rule is named (Nano D8); a12-73: the binary cannot run -> VPN-OWN-167
          note(notes,ov.code==C('OWN-OVPN-UNRUNNABLE') and 'OWN-OVPN-UNRUNNABLE' or 'OWN-OVPN-DEFERRED',rid,via)
        end
      elseif not wg_client(via) or (net_by[via] or {}).proto~='wgclient' then
        local cl=U.one(r.via)==nil and M.rule_client(r) or nil  -- F4: which GL client has no interface
        note(notes,'OWN-RULE-UNSUPPORTED',rid,cl==nil and 'via' or ('via via_type='..tostring(U.one(r.via_type))..' client='..cl))
      else
        local tid=tunnel_of(r,via)
        if tid then
          if r.enabled~='1' then note(notes,'OWN-GL-RULE-OFF',rid,via) end  -- -73 indep: a GL rule switched off is still data
          add_member(shape,r,tid)
        end
      end
    end
  end
  local n=0
  if #pair_members>0 then
    n=n+1
    local members={pair_members[1],pair_members[2]}
    model.channels[#model.channels+1]={id='c'..n,role='pair',table=M.TABLE_BASE+n,prio=M.PAIR_PRIO,members=members,
      active=pair_members[1],primary=pair_members[1]}
    if #pair_members>2 then note(notes,'OWN-LIMIT','pair','members') end
  end
  -- a12-72e Ф6: two lane rules with the same target list and members of different protocols = one lane (see py)
  local llists=type(texts.lane_lists)=='table' and texts.lane_lists or {}
  local ovids={}
  for _,e in ipairs(model.openvpn) do if e.kind=='ovpn' then ovids[e.id]=true end end
  local groups={}
  for _,lt in ipairs(lanes) do
    local r,tid=lt[1],lt[2]
    local key=list_key(llists[U.one(r.to_list_external) or ''])
    local host
    for _,g in ipairs(groups) do
      if host==nil and key~=nil and g[3]==key and #g[2]==1 and (ovids[g[2][1]]==true)~=(ovids[tid]==true) then host=g end
    end
    if host then
      host[2][#host[2]+1]=tid
      local s2,s1=U.one(r.to),U.one(host[1].to)  -- Nano merge72e p2 X2: the set this rule does not carry is named (see py)
      note(notes,'OWN-LANE-MERGED','route_policy:'..r['.name'],'lane='..host[1]['.name']..
        ((type(s2)=='string' and s2~=s1) and (' set_not_used='..s2) or ''))
    else groups[#groups+1]={r,{tid},key} end
  end
  for _,g in ipairs(groups) do
    local r,members=g[1],g[2]
    if n>=M.MAX_CHANNELS then note(notes,'OWN-LIMIT','route_policy:'..r['.name'],'channels');break end
    n=n+1
    model.channels[#model.channels+1]={id='c'..n,role='lane',table=M.TABLE_BASE+n,prio=M.LANE_PRIO_BASE+n,
      mark=string.format('0x%08x',n*65536),targets={set=r.to,list=U.one(r.to_list_external)},members=members,active=members[1]}
  end
  if rstat.ok>0 or rstat.fail>0 then note(notes,'OWN-HOST-RESOLVED','wireguard',string.format('ok=%d failed=%d',rstat.ok,rstat.fail)) end
  return model,secrets
end
-- -------------------------------------------------------------------------------------------------------------------------------
-- -73 indep: the module's own copy of the GL data (pure; see py ov_import: own_lists, compare, diff_any, merge_new, known_names)
M.LIST_DIR='lists'
-- -81: the identity of the GL rule behind a lane (see py lane_gl_id / lane_ids)
function M.lane_gl_id(rp_text,setname,gl_list)
  local Lanes=require('ov_lanes')
  local best
  for _,r in ipairs(rules_of((U.parse_show(type(rp_text)=='string' and rp_text or '')))) do
    if r.to==setname and U.one(r.to_list_external)==gl_list then
      local function part(x) return (type(x)=='string' and #x<=31 and string.find(x,'^[A-Za-z0-9_]+$')) and x or '-' end
      local name=U.one(r.name)
      local id=part(U.one(r.tunnel_id))..'.'..part(U.one(r.via_type))..'.'..Lanes.text_hash(type(name)=='string' and name or '')
      if best==nil or id<best then best=id end
    end
  end
  return best
end
function M.lane_ids(model,rp_text)
  for _,c in ipairs((model or {}).channels or {}) do
    local t=c.role=='lane' and c.targets or nil
    if type(t)=='table' then t.gl_id=M.lane_gl_id(rp_text,t.set,t.gl_list or t.list) end
  end
end
M.STORE_SCHEMA=2  -- the format version of the module's copy (see py STORE_SCHEMA; stage V -72e Н4)
function M.store_stale(model)
  local st=type(model)=='table' and model.store or nil
  return not (type(st)=='table' and st.schema==M.STORE_SCHEMA)
end
local OVPN_SAME={'cipher','auth','comp_lzo','key_direction','tls','mtu'}
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
local function setname_ok(v) return type(v)=='string' and #v>=1 and #v<=31 and find(v,'^[A-Za-z0-9_]+$')~=nil end
local function sorted_keys(t) local o={};for k in pairs(t) do o[#o+1]=k end;table.sort(o);return o end
local function same_secret(a,b)
  if type(a)~='table' or type(b)~='table' then return false end
  for k,v in pairs(a) do if b[k]~=v then return false end end
  for k,v in pairs(b) do if a[k]~=v then return false end end
  return true
end

-- a12-81 (the page «Servers and lines»): the owner's edits live in the copy - see the block comment of py/ov_import OWN_V
M.OWN_V=1
function M.own_of(model)
  local o=(model or {}).own
  return type(o)=='table' and o or {}
end
function M.own_rev(model)
  local r=M.own_of(model).rev
  return type(r)=='number' and r>=0 and math.floor(r) or 0
end
function M.wg_key(s) return 'wg:'..tostring(s.pub) end
local function itext(v) return type(v)=='number' and string.format('%.0f',v) or tostring(v) end
function M.ov_key(s) return 'ovpn:'..tostring(s.host)..':'..itext(s.port)..':'..tostring(s.proto) end
function M.removed_keys(model)
  local out={}
  local r=M.own_of(model).removed
  for _,x in ipairs(type(r)=='table' and r or {}) do if type(x)=='table' and type(x.key)=='string' then out[x.key]=true end end
  return out
end
function M.ov_entries(model)
  local out={}
  for _,e in ipairs((model or {}).openvpn or {}) do if type(e)=='table' and e.kind=='ovpn' then out[#out+1]=e end end
  return out
end
function M.ov_hosts(entry)
  local out={}
  for _,s in ipairs(entry.servers or {}) do if type(s)=='table' then out[#out+1]=s end end
  for _,s in ipairs(type(entry.out)=='table' and entry.out or {}) do if type(s)=='table' then out[#out+1]=s end end
  return out
end
function M.id_top(items,prefix)
  local n=0
  for _,x in ipairs(items or {}) do
    local d=type(x)=='table' and type(x.id)=='string' and string.match(x.id,'^'..prefix..'(%d+)$') or nil
    if d and #d<=6 and tonumber(d)>n then n=tonumber(d) end
  end
  return n+1
end
function M.id_items(model,prefix)  -- the records that carry the ids <prefix><n> (see py id_items)
  model=type(model)=='table' and model or {}
  if prefix=='s' then return type(model.servers)=='table' and model.servers or {} end
  if prefix=='i' then return type(model.identities)=='table' and model.identities or {} end
  local items={}
  for _,e in ipairs(M.ov_entries(model)) do for _,s in ipairs(M.ov_hosts(e)) do items[#items+1]=s end end
  return items
end
local function next_num(v)
  return (type(v)=='number' and v>=1 and v<=999999) and math.floor(v) or 1
end
-- a12-84: own.next of every prefix above every id the copy holds now and every id of prev (the copy it replaces) - see py seal_ids
function M.seal_ids(model,prev)
  if type(model.own)~='table' then model.own={v=M.OWN_V,rev=0} end
  local nx=model.own.next
  if type(nx)~='table' then nx={};model.own.next=nx end
  local pn=type(prev)=='table' and M.own_of(prev).next or nil
  pn=type(pn)=='table' and pn or {}
  for _,prefix in ipairs({'s','i','h'}) do
    nx[prefix]=math.max(M.id_top(M.id_items(model,prefix),prefix),next_num(nx[prefix]),next_num(pn[prefix]),
      M.id_top(M.id_items(prev,prefix),prefix))
  end
  return model
end
function M.next_id(model,prefix)
  local nx=M.seal_ids(model).own.next
  local n=nx[prefix]
  nx[prefix]=n+1
  return prefix..string.format('%.0f',n)
end
-- a12-85 (Nano n84small X1): a full import keeps the ids of the same records of the copy it replaces and gives every other record an
-- id above everything that copy ever gave; the references follow (see py renumber)
local function ktxt(v)
  if type(v)=='number' then return string.format('%.0f',v) end
  return type(v)=='string' and v or '-'
end
local function ikey(ident,key)  -- key false = no key: addresses and MTU only (a12-85 Nano n85ids X1, see py _ikey)
  if type(key)~='string' and key~=false then return nil end
  local a={}
  for _,x in ipairs(type(ident.address)=='table' and ident.address or {}) do a[#a+1]=ktxt(x) end
  return (key==false and '' or key)..'|'..table.concat(a,',')..'|'..ktxt(ident.mtu)
end
-- a12-85 (Nano n85ids X1): nil = the replaced copy's secrets fit it | 'unreadable' | 'mismatch' (see py secrets_fit)
function M.secrets_fit(prev,prev_secrets)
  if type(prev)~='table' then return nil end
  if type(prev_secrets)~='table' then return 'unreadable' end
  for _,x in ipairs(M.id_items(prev,'i')) do
    if type(x)=='table' and type(x.id)=='string' and type(prev_secrets['key:'..x.id])~='string' then return 'mismatch' end
  end
  return nil
end
local function wkeys(s)
  return {ktxt(s.pub)..'|'..ktxt(s.host)..'|'..ktxt(s.port),type(s.pub)=='string' and s.pub or nil}
end
function M.renumber(model,secrets,prev,prev_secrets)
  local m=deep(model)
  local sec={}
  for k,v in pairs(type(secrets)=='table' and secrets or {}) do sec[k]=v end
  if type(prev)~='table' then return M.seal_ids(m),sec end
  local psec=type(prev_secrets)=='table' and prev_secrets or {}
  local pnx=M.own_of(prev).next
  local top={}
  for _,p in ipairs({'s','i','h'}) do
    top[p]=math.max(M.id_top(M.id_items(prev,p),p),type(pnx)=='table' and next_num(pnx[p]) or 1)
  end
  local function fresh_id(p)
    local n=top[p]
    top[p]=n+1
    return p..string.format('%.0f',n)
  end
  -- recs / prevrecs: {{record, {key per pass}}} -> {index in recs = new id}; each id of prev is taken once
  local function assign(recs,passes,prevrecs,p)
    local out,used={},{}
    for j=1,passes do
      local known={}
      for _,rk in ipairs(prevrecs) do
        local k=rk[2][j]
        if k~=nil and known[k]==nil and type(rk[1].id)=='string' then known[k]=rk[1].id end
      end
      for i,rk in ipairs(recs) do
        local k=rk[2][j]
        if out[i]==nil and k~=nil and known[k]~=nil and not used[known[k]] then out[i]=known[k];used[known[k]]=true end
      end
    end
    for i=1,#recs do if out[i]==nil then out[i]=fresh_id(p) end end
    return out
  end
  local srv,recs,prevrecs={},{},{}
  for _,s in ipairs(type(m.servers)=='table' and m.servers or {}) do if type(s)=='table' then srv[#srv+1]=s;recs[#recs+1]={s,wkeys(s)} end end
  for _,s in ipairs(M.id_items(prev,'s')) do if type(s)=='table' then prevrecs[#prevrecs+1]={s,wkeys(s)} end end
  local got=assign(recs,2,prevrecs,'s')
  local smap={}
  for i,s in ipairs(srv) do if type(s.id)=='string' then smap[s.id]=got[i] end end
  local idn={}
  recs,prevrecs={},{}
  for _,x in ipairs(type(m.identities)=='table' and m.identities or {}) do
    if type(x)=='table' then idn[#idn+1]=x;recs[#recs+1]={x,{ikey(x,sec['key:'..tostring(x.id)]),ikey(x,false)}} end
  end
  for _,x in ipairs(M.id_items(prev,'i')) do  -- pass 2: an account whose key is not readable, by addresses and MTU (see py)
    if type(x)=='table' then
      local k=psec['key:'..tostring(x.id)]
      prevrecs[#prevrecs+1]={x,{ikey(x,k),(type(k)~='string') and ikey(x,false) or nil}}
    end
  end
  got=assign(recs,2,prevrecs,'i')
  local imap={}
  for i,x in ipairs(idn) do if type(x.id)=='string' then imap[x.id]=got[i] end end
  local known,hid={},{}
  for _,s in ipairs(M.id_items(prev,'h')) do
    if type(s)=='table' and type(s.id)=='string' and known[M.ov_key(s)]==nil then known[M.ov_key(s)]=s.id end
  end
  for _,e in ipairs(M.ov_entries(m)) do
    for _,s in ipairs(M.ov_hosts(e)) do
      local k=M.ov_key(s)
      if hid[k]==nil then hid[k]=known[k] or fresh_id('h') end
      s.id=hid[k]
    end
  end
  for _,s in ipairs(srv) do
    if s.id~=nil and smap[s.id]~=nil then s.id=smap[s.id] end
    if s.identity~=nil and imap[s.identity]~=nil then s.identity=imap[s.identity] end
  end
  for _,x in ipairs(idn) do if x.id~=nil and imap[x.id]~=nil then x.id=imap[x.id] end end
  for _,t in ipairs(type(m.tunnels)=='table' and m.tunnels or {}) do
    if type(t)=='table' then
      for _,k in ipairs({'servers','other','out'}) do
        if type(t[k])=='table' then
          local l={}
          for i2,v in ipairs(t[k]) do l[i2]=(type(v)=='string' and smap[v]) or v end
          t[k]=l
        end
      end
      if type(t.active)=='string' and smap[t.active]~=nil then t.active=smap[t.active] end
      if type(t.identity)=='string' and imap[t.identity]~=nil then t.identity=imap[t.identity] end
    end
  end
  for _,w in ipairs(type(m.wait)=='table' and m.wait or {}) do  -- a12-111 mt6000fit: the entries waiting for the proof follow too
    if type(w)=='table' then
      for _,k in ipairs({'servers','proven'}) do
        if type(w[k])=='table' then
          local l={}
          for i2,v in ipairs(w[k]) do l[i2]=(type(v)=='string' and smap[v]) or v end
          w[k]=l
        end
      end
      for _,x in ipairs(type(w.keyless)=='table' and w.keyless or {}) do
        if type(x)=='table' and type(x.identity)=='string' and imap[x.identity]~=nil then x.identity=imap[x.identity] end
      end
    end
  end
  for _,n in ipairs(type(m.notes)=='table' and m.notes or {}) do
    if type(n)=='table' and n.code==C('OWN-DUP-SERVER') and type(n.detail)=='string' and smap[n.detail]~=nil then n.detail=smap[n.detail] end
  end
  local out={}
  for k,v in pairs(sec) do
    local a,b=string.sub(k,1,4),string.sub(k,5)
    if a=='psk:' and smap[b]~=nil then out['psk:'..smap[b]]=v
    elseif a=='key:' and imap[b]~=nil then out['key:'..imap[b]]=v
    else out[k]=v end
  end
  if type(m.own)=='table' then m.own.next=nil end  -- the import's own counter knew only its positional ids
  M.seal_ids(m,prev)
  local nx=m.own.next
  for _,p in ipairs({'s','i','h'}) do nx[p]=math.max(nx[p],top[p]) end
  return m,out
end
-- name, country of an OpenVPN host from the certificate name its profile pins (see py host_place)
function M.host_place(s)
  local v=s.x509
  if type(v)~='string' then return nil,nil end
  local name=string.match(v,'^.*CN=([a-z0-9][a-z0-9.-]*)$') or string.match(v,'^([a-z0-9][a-z0-9.-]*)$')
  if name==nil or #name>251 or not string.find(name,'.',1,true) then return nil,nil end
  return name,(M.place(name,nil,nil))
end
-- a copy of an older build gets the own block and the stable ids of its OpenVPN hosts (see py upgrade)
function M.upgrade(model)
  local m=deep(model)
  if type(m.own)~='table' then m.own={v=M.OWN_V,rev=0} end
  local ids={}
  for _,e in ipairs(M.ov_entries(m)) do
    for _,s in ipairs(M.ov_hosts(e)) do
      local k=M.ov_key(s)
      if type(s.id)=='string' and ids[k]==nil then ids[k]=s.id end
    end
  end
  for _,e in ipairs(M.ov_entries(m)) do
    for _,s in ipairs(M.ov_hosts(e)) do
      if type(s.id)~='string' then
        local k=M.ov_key(s)
        if ids[k]==nil then ids[k]=M.next_id(m,'h') end
        s.id=ids[k]
      end
      local name,country=M.host_place(s)
      if name~=nil and s.name==nil then s.name=name end
      if country~=nil and s.country==nil and s.country_by==nil then s.country=country end
    end
  end
  return M.seal_ids(m)  -- a12-84: every id the copy holds is in own.next before a removal can purge it
end
function M.own_append(model,proto,sid)
  local o=M.own_of(model).order
  local x=type(o)=='table' and o[proto] or nil
  local ids=type(x)=='table' and x.ids or nil
  if type(ids)=='table' and #ids>0 then
    for _,y in ipairs(ids) do if y==sid then return end end
    ids[#ids+1]=sid
  end
end
local function user_origin(s) return s.origin=='manual' or s.origin=='file' end

function M.own_lists(model,lane_lists,conf_dir)
  local out={}
  local ll=type(lane_lists)=='table' and lane_lists or {}
  for _,c in ipairs((model or {}).channels or {}) do
    local t=c.role=='lane' and c.targets or nil
    if type(t)=='table' and setname_ok(t.set) then
      local gl=type(t.gl_list)=='string' and t.gl_list or t.list
      local text=type(gl)=='string' and ll[gl] or nil
      if type(text)=='string' then
        local path=string.gsub(conf_dir,'/+$','')..'/'..M.LIST_DIR..'/'..t.set..'.list'
        t.gl_list,t.list=gl,path
        out[path]=text
      end
    end
  end
  return out
end

local function wg_by_iface(model)
  local by_id={}
  for _,s in ipairs((model or {}).servers or {}) do if type(s)=='table' and type(s.id)=='string' then by_id[s.id]=s end end
  local out={}
  for _,t in ipairs((model or {}).tunnels or {}) do
    if (t.kind or 'wg')=='wg' and type(t.gl_iface)=='string' then
      local x=out[t.gl_iface] or {}
      out[t.gl_iface]=x
      local ids={}
      for _,i in ipairs(t.servers or {}) do ids[#ids+1]=i end
      for _,i in ipairs(t.other or {}) do ids[#ids+1]=i end
      for _,i in ipairs(t.out or {}) do ids[#ids+1]=i end  -- a12-81: 'out' = known, not walked
      for _,sid in ipairs(ids) do
        local s=by_id[sid]
        if s~=nil and type(s.pub)=='string' and x[s.pub]==nil then x[s.pub]=s end
      end
    end
  end
  return out
end

local function ov_by_iface(model)
  local out={}
  for _,e in ipairs((model or {}).openvpn or {}) do
    if type(e)=='table' and e.kind=='ovpn' and type(e.gl_iface)=='string' then
      local l={}
      for _,s in ipairs(M.ov_hosts(e)) do l[#l+1]=tostring(s.host)..':'..itext(s.port)..':'..tostring(s.proto) end
      out[e.gl_iface]=l
    end
  end
  return out
end
local function has(l,v) for _,x in ipairs(l) do if x==v then return true end end;return false end

-- Nano indep p1 X1: {channel key ('pair' | 'lane:<set>'): sorted GL clients of its members} (see py _chan_sigs)
local function chan_sigs(model)
  local iface={}
  for _,t in ipairs((model or {}).tunnels or {}) do if type(t)=='table' and t.id then iface[t.id]=t.gl_iface end end
  for _,e in ipairs((model or {}).openvpn or {}) do if type(e)=='table' and e.id then iface[e.id]=e.gl_iface end end
  local out={}
  for _,c in ipairs((model or {}).channels or {}) do
    local key=c.role=='pair' and 'pair' or ('lane:'..tostring((c.targets or {}).set))
    local l={}
    for _,m in ipairs(c.members or {}) do l[#l+1]=tostring(iface[m]) end
    table.sort(l)
    out[key]=table.concat(l,',')
  end
  return out
end

function M.compare(stored,fresh,own,gl)
  local out={new=0,usable=0,gone=0,tunnels_new={},tunnels_gone={},lists={},channels={}}
  local rm,mine=M.removed_keys(stored),{}  -- a12-81: removed by the owner = no news; the owner's own server is not «gone» in GL
  for _,e in ipairs(M.ov_entries(stored)) do
    for _,s in ipairs(M.ov_hosts(e)) do if user_origin(s) then mine[string.sub(M.ov_key(s),6)]=true end end
  end
  do
    local ca,cb=chan_sigs(stored),chan_sigs(fresh)
    local keys={}
    for k in pairs(ca) do keys[k]=true end
    for k in pairs(cb) do keys[k]=true end
    -- a12-86: a lane the owner removed (own.removed 'lane:<set>') is no news; a12-111: nor a lane the owner created (see py)
    local made={}
    for _,c in ipairs(type(stored)=='table' and stored.channels or {}) do
      if c.role=='lane' and type(c.targets)=='table' and c.targets.origin=='owner' then made[M.lane_key(c.targets.set)]=true end
    end
    for _,k in ipairs(sorted_keys(keys)) do
      if ca[k]~=cb[k] and not (ca[k]==nil and rm[k]) and not (made[k] and cb[k]==nil) then out.channels[#out.channels+1]=k end
    end
  end
  local a,b=wg_by_iface(stored),wg_by_iface(fresh)
  local oa,ob=ov_by_iface(stored),ov_by_iface(fresh)
  local function union(x,y) local u={};for k in pairs(x) do u[k]=true end;for k in pairs(y) do u[k]=true end;return sorted_keys(u) end
  -- a12-86: a GL client only lanes the owner removed use is no news (see py _tomb_ifaces)
  local dead,live={},{}
  do
    local ca=chan_sigs(stored)
    local iface={}
    for _,t in ipairs((fresh or {}).tunnels or {}) do if type(t)=='table' and t.id then iface[t.id]=t.gl_iface end end
    for _,e in ipairs((fresh or {}).openvpn or {}) do if type(e)=='table' and e.id then iface[e.id]=e.gl_iface end end
    for _,c in ipairs((fresh or {}).channels or {}) do
      local key=c.role=='pair' and 'pair' or M.lane_key((c.targets or {}).set)
      local to=(rm[key] and ca[key]==nil) and dead or live
      for _,mm in ipairs(c.members or {}) do if iface[mm]~=nil then to[iface[mm]]=true end end
    end
  end
  for _,iface in ipairs(union(b,ob)) do
    if a[iface]==nil and oa[iface]==nil and not (dead[iface] and not live[iface]) then out.tunnels_new[#out.tunnels_new+1]=iface end
  end
  for _,iface in ipairs(union(a,oa)) do
    if b[iface]==nil and ob[iface]==nil then out.tunnels_gone[#out.tunnels_gone+1]=iface end
  end
  for _,iface in ipairs(sorted_keys(a)) do
    if b[iface]~=nil then
      for pub,s in pairs(b[iface]) do
        if a[iface][pub]==nil and not rm['wg:'..pub] then out.new=out.new+1;if s.usable then out.usable=out.usable+1 end end
      end
      for pub,s in pairs(a[iface]) do if b[iface][pub]==nil and not user_origin(s) then out.gone=out.gone+1 end end
    end
  end
  for _,iface in ipairs(sorted_keys(oa)) do
    if ob[iface]~=nil then
      for _,k in ipairs(ob[iface]) do if not has(oa[iface],k) and not rm['ovpn:'..k] then out.new=out.new+1;out.usable=out.usable+1 end end
      for _,k in ipairs(oa[iface]) do if not has(ob[iface],k) and not mine[k] then out.gone=out.gone+1 end end
    end
  end
  own=type(own)=='table' and own or {}
  gl=type(gl)=='table' and gl or {}
  for _,c in ipairs((stored or {}).channels or {}) do
    local t=c.role=='lane' and c.targets or nil
    if type(t)=='table' and type(t.gl_list)=='string' and t.list~=t.gl_list then
      local g=list_key(gl[t.gl_list])
      if g~=nil and g~=list_key(own[t.list or '']) then out.lists[#out.lists+1]=t.set end
    end
  end
  return out
end

function M.diff_any(d)
  return type(d)=='table' and (d.new>0 or d.gone>0 or #d.tunnels_new>0 or #d.tunnels_gone>0 or #d.lists>0 or #(d.channels or {})>0)
end

-- a compare() result as a stable text (see py diff_key)
function M.diff_key(d)
  local l={}
  for _,x in ipairs(d.lists) do if type(x)=='string' then l[#l+1]=x end end
  return table.concat({string.format('%d',d.new),string.format('%d',d.usable),string.format('%d',d.gone),table.concat(d.tunnels_new,','),
    table.concat(d.tunnels_gone,','),table.concat(l,','),table.concat(d.channels or {},',')},'|')
end

function M.merge_new(stored,ssec,fresh,fsec)  -- -73 indep: only additions from GL into the copy (see py merge_new)
  local m=M.upgrade(stored)
  local rm=M.removed_keys(m)
  local sec={}
  for k,v in pairs(type(ssec)=='table' and ssec or {}) do sec[k]=v end
  fsec=type(fsec)=='table' and fsec or {}
  fresh=type(fresh)=='table' and fresh or {}
  local added={}
  m.identities=m.identities or {}
  m.servers=m.servers or {}
  local function kof(key,i) return key..'\n'..table.concat(i.address or {},',')..'\n'..tostring(i.mtu) end
  local ikey={}
  for _,i in ipairs(m.identities) do
    if type(i)=='table' and type(sec['key:'..tostring(i.id)])=='string' then
      local k=kof(sec['key:'..i.id],i)
      if ikey[k]==nil then ikey[k]=i.id end
    end
  end
  local fby,fid_by={},{}
  for _,s in ipairs(fresh.servers or {}) do if type(s)=='table' and s.id then fby[s.id]=s end end
  for _,i in ipairs(fresh.identities or {}) do if type(i)=='table' and i.id then fid_by[i.id]=i end end
  local have=wg_by_iface(m)
  for _,t in ipairs(m.tunnels or {}) do
    if (t.kind or 'wg')=='wg' and type(t.gl_iface)=='string' then
      local ft
      for _,x in ipairs(fresh.tunnels or {}) do if ft==nil and (x.kind or 'wg')=='wg' and x.gl_iface==t.gl_iface then ft=x end end
      if ft~=nil then
        local pubs=have[t.gl_iface] or {}
        local ids={}
        for _,x in ipairs(ft.servers or {}) do ids[#ids+1]=x end
        for _,x in ipairs(ft.other or {}) do ids[#ids+1]=x end
        for _,fid in ipairs(ids) do
          local fs=fby[fid]
          if fs~=nil and fs.usable and type(fs.pub)=='string' and pubs[fs.pub]==nil and not rm[M.wg_key(fs)] then
            local fi=fid_by[fs.identity]
            local key=fi~=nil and fsec['key:'..fi.id] or nil
            if type(key)=='string' then
              local home=t.countries==nil or has(t.countries,fs.country)
              local lst
              if home then lst=t.servers else t.other=t.other or {};lst=t.other end
              if #lst<M.MAX_SERVERS then
                local k=kof(key,fi)
                if ikey[k]==nil then
                  ikey[k]=M.next_id(m,'i')
                  local ni=deep(fi)
                  ni.id=ikey[k]
                  m.identities[#m.identities+1]=ni
                  sec['key:'..ikey[k]]=key
                end
                local known
                for _,x in ipairs(m.servers) do
                  if known==nil and x.pub==fs.pub and x.host==fs.host and x.port==fs.port and x.identity==ikey[k] and x.del~=true then known=x end  -- nanohigh H05: a switched-off one too (see py)
                end
                if known~=nil then  -- a12-81: the copy has it: the same record, never a second one
                  local l2
                  if t.countries==nil or has(t.countries,known.country) then l2=t.servers else t.other=t.other or {};l2=t.other end
                  l2[#l2+1]=known.id
                  pubs[fs.pub]=known
                  added[#added+1]=known.id
                else
                  local sid=M.next_id(m,'s')
                  local e=deep(fs)
                  e.id,e.identity=sid,ikey[k]
                  m.servers[#m.servers+1]=e
                  lst[#lst+1]=sid
                  if fs.psk and type(fsec['psk:'..fid])=='string' then sec['psk:'..sid]=fsec['psk:'..fid] end
                  pubs[fs.pub]=e
                  added[#added+1]=sid
                  M.own_append(m,'wg',sid)
                end
              end
            end
          end
        end
      end
    end
  end
  for _,e in ipairs(m.openvpn or {}) do
    if type(e)=='table' and e.kind=='ovpn' and type(e.gl_iface)=='string' then
      local fe
      for _,x in ipairs(fresh.openvpn or {}) do
        if fe==nil and type(x)=='table' and x.kind=='ovpn' and x.gl_iface==e.gl_iface then fe=x end
      end
      local same=fe~=nil
      if same then for _,k in ipairs(OVPN_SAME) do if fe[k]~=e[k] then same=false end end end
      if same and same_secret(sec[e.secrets or ''],fsec[fe.secrets or '']) then
        for _,sv in ipairs(fe.servers or {}) do
          local dup=rm[M.ov_key(sv)]==true
          for _,x in ipairs(M.ov_hosts(e)) do if M.ov_key(sv)==M.ov_key(x) then dup=true end end
          if not dup and #e.servers<P.MAX_SERVERS then
            local nh=deep(sv)
            local same
            for _,e2 in ipairs(M.ov_entries(m)) do
              for _,x in ipairs(M.ov_hosts(e2)) do if same==nil and M.ov_key(x)==M.ov_key(sv) then same=x end end
            end
            if same~=nil then  -- another profile has the host: the same id, name, country and switch
              for _,f in ipairs({'id','name','country','country_by','label','enabled'}) do
                if same[f]~=nil then nh[f]=same[f] end
              end
            else
              nh.id=M.next_id(m,'h')
              local name,country=M.host_place(nh)
              if name~=nil and nh.name==nil then nh.name=name end
              if country~=nil and nh.country==nil then nh.country=country end
              M.own_append(m,'ovpn',nh.id)
            end
            e.servers[#e.servers+1]=nh
            added[#added+1]=e.id..':'..tostring(sv.host)..':'..tostring(sv.port)..':'..tostring(sv.proto)
          end
        end
      end
    end
  end
  for _,st in ipairs(M.lanes_new(m,sec,fresh,fsec)) do added[#added+1]=M.lane_key(st) end  -- a12-86: the lanes GL has (see py)
  return m,sec,added
end

-- a12-86: the name of a lane in own.removed and in compare()'s channels (see py lane_key)
function M.lane_key(setname) return 'lane:'..tostring(setname) end
local function numof(v,prefix)
  local d=type(v)=='string' and string.match(v,'^'..prefix..'(%d+)$') or nil
  return (d and #d<=6) and tonumber(d) or 0
end
local function int0(v) return type(v)=='number' and (v>=0 and math.floor(v) or math.ceil(v)) or 0 end
M.numof,M.int0=numof,int0  -- a12-111: ov_servers lane_create numbers a lane / a tunnel the same way
-- a12-86: the number N a channel stands on (id, table, lane prio, mark) - see py chan_num
function M.chan_num(c)
  if type(c)~='table' then return 0 end
  local tb=int0(c.table)
  local n=math.max(numof(c.id,'c'),tb>M.TABLE_BASE and tb-M.TABLE_BASE or 0,int0(c.n))
  if c.role=='lane' and int0(c.prio)>M.LANE_PRIO_BASE then n=math.max(n,int0(c.prio)-M.LANE_PRIO_BASE) end
  local mk=c.mark
  if type(mk)=='string' and string.match(mk,'^0x[0-9a-fA-F]+$') and #mk<=10 then n=math.max(n,math.floor(tonumber(mk)/65536)) end
  return n
end

-- a12-92 (Nano n90c9 X4): is tunnel tid a member of a channel of the copy m (the pair or a lane)? (see py _in_channel)
local function in_channel(m,tid)
  for _,c in ipairs(m.channels or {}) do if type(c)=='table' and has(c.members or {},tid) then return true end end
  return false
end
-- a12-86 (stand -83, LANES-C0-ANALYSIS): the lanes of `fresh` the copy lacks and the owner did not remove join the copy as a fresh
-- import builds them (see py lanes_new). Changes m / sec in place -> {sets added}
function M.lanes_new(m,sec,fresh,fsec)
  fresh=type(fresh)=='table' and fresh or {}
  fsec=type(fsec)=='table' and fsec or {}
  local rm=M.removed_keys(m)
  m.channels=m.channels or {}
  m.tunnels=m.tunnels or {}
  local have={}
  for _,c in ipairs(m.channels) do
    if type(c)=='table' and c.role=='lane' and type(c.targets)=='table' and c.targets.set~=nil then have[c.targets.set]=true end
  end
  local tomb={}
  local rr=M.own_of(m).removed
  for _,r in ipairs(type(rr)=='table' and rr or {}) do if type(r)=='table' and r.proto=='lane' then tomb[#tomb+1]=r end end
  local fby,fid_by,ft_by,fe_by={},{},{},{}
  for _,s in ipairs(fresh.servers or {}) do if type(s)=='table' and type(s.id)=='string' then fby[s.id]=s end end
  for _,i in ipairs(fresh.identities or {}) do if type(i)=='table' and type(i.id)=='string' then fid_by[i.id]=i end end
  for _,t in ipairs(fresh.tunnels or {}) do if type(t)=='table' and (t.kind or 'wg')=='wg' and type(t.id)=='string' then ft_by[t.id]=t end end
  for _,e in ipairs(M.ov_entries(fresh)) do if type(e.id)=='string' then fe_by[e.id]=e end end
  local function kof(key,i) return key..'\n'..table.concat(i.address or {},',')..'\n'..tostring(i.mtu) end
  local ikey={}
  for _,i in ipairs(m.identities or {}) do
    if type(i)=='table' and type(sec['key:'..tostring(i.id)])=='string' then
      local k=kof(sec['key:'..i.id],i)
      if ikey[k]==nil then ikey[k]=i.id end
    end
  end
  local taken,tried={},{}  -- fresh server id -> the copy's server id (one record per server in every new tunnel)
  local function take_wg(fid)
    if tried[fid] then return taken[fid] end
    tried[fid]=true
    local fs=fby[fid]
    if fs==nil or type(fs.pub)~='string' or rm[M.wg_key(fs)] then return nil end
    local fi=fid_by[fs.identity]
    local key=fi~=nil and fsec['key:'..fi.id] or nil
    if type(key)~='string' then return nil end
    local k=kof(key,fi)
    if ikey[k]==nil then
      ikey[k]=M.next_id(m,'i')
      local ni=deep(fi)
      ni.id=ikey[k]
      m.identities=m.identities or {}
      m.identities[#m.identities+1]=ni
      sec['key:'..ikey[k]]=key
    end
    m.servers=m.servers or {}
    for _,x in ipairs(m.servers) do
      if type(x)=='table' and x.pub==fs.pub and x.host==fs.host and x.port==fs.port and x.identity==ikey[k] and x.del~=true then
        taken[fid]=x.id  -- the copy has it: the same record, the owner's name and switch hold in the new lane too
        return x.id
      end
    end
    local sid=M.next_id(m,'s')
    local e=deep(fs)
    e.id,e.identity=sid,ikey[k]
    m.servers[#m.servers+1]=e
    if fs.psk and type(fsec['psk:'..fid])=='string' then sec['psk:'..sid]=fsec['psk:'..fid] end
    M.own_append(m,'wg',sid)
    taken[fid]=sid
    return sid
  end
  local function new_wg(ft)
    local nt=0
    for _,t in ipairs(m.tunnels) do if type(t)=='table' then nt=nt+1 end end
    if nt>=M.MAX_TUNNELS then return nil end
    local lists={servers={},other={}}
    for _,k in ipairs({'servers','other'}) do
      for _,fid in ipairs(ft[k] or {}) do
        local sid=take_wg(fid)
        if sid~=nil and not has(lists.servers,sid) and not has(lists.other,sid) and #lists[k]<M.MAX_SERVERS then lists[k][#lists[k]+1]=sid end
      end
    end
    local by={}
    for _,s in ipairs(m.servers or {}) do if type(s)=='table' and type(s.id)=='string' then by[s.id]=s end end
    local usable={}
    for _,i in ipairs(lists.servers) do if by[i].usable and P.on(by[i]) then usable[#usable+1]=i end end
    if #usable==0 then return nil end
    local act=taken[ft.active]
    if not has(usable,act) then act=usable[1] end
    local n,d=0,0
    for _,t in ipairs(m.tunnels) do
      if type(t)=='table' then n=math.max(n,numof(t.id,'t'));d=math.max(d,numof(t.dev,M.DEV_PREFIX)) end
    end
    local t={id='t'..string.format('%d',n+1),dev=M.DEV_PREFIX..string.format('%d',d+1),kind='wg',gl_iface=ft.gl_iface,
      identity=by[act].identity,servers=lists.servers,active=act,countries=deep(ft.countries),
      cost=(type(ft.cost)=='number' and ft.cost==math.floor(ft.cost)) and ft.cost or 0}
    if #lists.other>0 then t.other=lists.other end
    m.tunnels[#m.tunnels+1]=t
    return t.id
  end
  local function new_ovpn(fe)
    local blob=type(fe.secrets)=='string' and fsec[fe.secrets] or nil
    if #M.ov_entries(m)>=M.MAX_TUNNELS or type(blob)~='table' then return nil end
    local hosts,fresh_ids={},{}
    for _,sv in ipairs(fe.servers or {}) do
      if type(sv)=='table' and not rm[M.ov_key(sv)] and #hosts<P.MAX_SERVERS then
        local dup=false
        for _,x in ipairs(hosts) do if M.ov_key(x)==M.ov_key(sv) then dup=true end end
        if not dup then
          local nh=deep(sv)
          local same
          for _,e2 in ipairs(M.ov_entries(m)) do
            for _,x in ipairs(M.ov_hosts(e2)) do if same==nil and M.ov_key(x)==M.ov_key(sv) then same=x end end
          end
          if same~=nil then  -- another profile has the host: the same id, name, country and switch
            for _,f in ipairs({'id','name','country','country_by','label','enabled'}) do
              if same[f]~=nil then nh[f]=same[f] end
            end
          else
            nh.id=M.next_id(m,'h')
            local name,country=M.host_place(nh)
            if name~=nil and nh.name==nil then nh.name=name end
            if country~=nil and nh.country==nil then nh.country=country end
            fresh_ids[#fresh_ids+1]=nh.id
          end
          hosts[#hosts+1]=nh
        end
      end
    end
    local any_ok=false  -- a12-89 F88-02: none switched on (the owner's switches hold) = no member (see py)
    for _,h in ipairs(hosts) do if P.host_ok(fe,h) then any_ok=true end end
    if not any_ok then return nil end
    for _,i in ipairs(fresh_ids) do M.own_append(m,'ovpn',i) end
    local n=0
    for _,e in ipairs(m.openvpn or {}) do
      if type(e)=='table' then n=math.max(n,numof(e.id,'v'),numof(e.dev,'ovo')) end
    end
    n=n+1
    if n>49 then return nil end
    local e=deep(fe)
    local tid='v'..string.format('%d',n)
    e.id,e.dev,e.servers,e.active,e.secrets=tid,'ovo'..string.format('%d',n),hosts,0,'ovpn:'..tid
    sec['ovpn:'..tid]=deep(blob)
    m.openvpn=m.openvpn or {}
    m.openvpn[#m.openvpn+1]=e
    return tid
  end
  -- a12-89 (Fable F88-02): the copy's tunnel / entry of the same GL client only while it has a switched-on usable server / a host the
  -- walk may take; its active one becomes such a one (see py cur_wg / cur_ovpn) -> id | nil
  local function cur_wg(ft)
    if type(ft.gl_iface)~='string' then return nil end
    local by={}
    for _,x in ipairs(m.servers or {}) do if type(x)=='table' and type(x.id)=='string' then by[x.id]=x end end
    for _,t in ipairs(m.tunnels) do
      if type(t)=='table' and (t.kind or 'wg')=='wg' and t.gl_iface==ft.gl_iface then
        local ok={}
        for _,i in ipairs(t.servers or {}) do if by[i]~=nil and by[i].usable and P.on(by[i]) then ok[#ok+1]=i end end
        if #ok>0 then
          if not has(ok,t.active) and not in_channel(m,t.id) then t.active=ok[1];t.identity=by[ok[1]].identity end  -- a12-92 Nano n90c9 X4 (see py)
          return t.id
        end
      end
    end
    return nil
  end
  local function cur_ovpn(fe)
    if type(fe.gl_iface)~='string' then return nil end
    for _,e in ipairs(M.ov_entries(m)) do
      if e.gl_iface==fe.gl_iface then
        local ok={}
        for k,h in ipairs(type(e.servers)=='table' and e.servers or {}) do
          if type(h)=='table' and P.host_ok(e,h) then ok[#ok+1]=k-1 end  -- 'active' is the 0-based index (as in py)
        end
        if #ok>0 then
          if not has(ok,e.active) and not in_channel(m,e.id) then e.active=ok[1] end  -- a12-92 Nano n90c9 X4 (see py)
          return e.id
        end
      end
    end
    return nil
  end
  local out={}
  for _,fc in ipairs(fresh.channels or {}) do
    local st=type(fc)=='table' and fc.role=='lane' and type(fc.targets)=='table' and fc.targets.set or nil
    if setname_ok(st) and not have[st] and not rm[M.lane_key(st)] then
      local n=0
      for _,c in ipairs(m.channels) do n=math.max(n,M.chan_num(c)) end
      for _,r in ipairs(tomb) do n=math.max(n,int0(r.n)) end
      n=n+1
      if #m.channels<M.MAX_CHANNELS and M.LANE_PRIO_BASE+n<M.PAIR_PRIO then
        local fmap,members={},{}
        for _,fm in ipairs(fc.members or {}) do
          local tid
          if ft_by[fm]~=nil then
            local ft=ft_by[fm]
            tid=cur_wg(ft)
            if tid==nil then tid=new_wg(ft) end
          elseif fe_by[fm]~=nil then
            local fe=fe_by[fm]
            tid=cur_ovpn(fe)
            if tid==nil then tid=new_ovpn(fe) end
          end
          if tid~=nil and not has(members,tid) then fmap[fm]=tid;members[#members+1]=tid end
        end
        if #members>0 then
          local act=fmap[fc.active]
          if not has(members,act) then act=members[1] end
          m.channels[#m.channels+1]={id='c'..string.format('%d',n),role='lane',table=M.TABLE_BASE+n,prio=M.LANE_PRIO_BASE+n,
            mark=string.format('0x%08x',n*65536),targets={set=st,list=fc.targets.list},members=members,active=act}
          have[st]=true
          out[#out+1]=st
        end
      end
    end
  end
  return out
end

function M.known_names(model)
  local out={}
  for _,s in ipairs((model or {}).servers or {}) do
    if type(s)=='table' and type(s.host_name)=='string' and M.ipv4(s.host)~=nil then out[s.host_name]=s.host end
  end
  return out
end
return M
