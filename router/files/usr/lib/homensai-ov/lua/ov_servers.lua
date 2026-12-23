-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-81 (owner 25.11: the page «Servers and lines»): the owner's edits of the module's own copy - pure functions, no I/O.
-- Python twin: py/ov_servers.py (the reference; read its header and ov_import OWN_V). Contract:
-- private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md. A null of the request is '' here (clean), an empty list = no field.
local codes=require('ov_codes')
local Ctl=require('ov_ctl')
local I=require('ov_import')
local Mo=require('ov_model')
local O=require('ov_ovpn')
local P=require('ov_ovprof')
local Ln=require('ov_lanes')
local LS=require('ov_loss')  -- a12-112 loss: the WAN loss / rtt per server row (see py)
local PV=require('ov_prov')  -- a12-111 item 31: the reserve provider (OPS.provider_reserve, M.providers_view)
local okj,json=pcall(require,'cjson')
local NULL=okj and json.null or nil
local M={}
M.OPS_MAX,M.NAME_MAX,M.TOTAL_MAX,M.TEXT_MAX,M.UPLOAD_MAX,M.ZIP_FILES,M.ZIP_UNPACKED,M.TOKEN_TTL=200,64,256,48000,2097152,100,1048576,900
local PROTOS={'wg','ovpn'}

local function C(key) return codes.code(key) end
local function by_id(items,i) for _,x in ipairs(items or {}) do if x.id==i then return x end end;return nil end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
local function num(v) return type(v)=='number' end
local function int(v) return type(v)=='number' and v==math.floor(v) end
local function rnd(v) return math.floor(v+0.5) end
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
local function shallow(v) local o={};for k,x in pairs(v) do o[k]=x end;return o end
local function keep(items,gone)
  local o={}
  for _,x in ipairs(items or {}) do if not contains(gone,x) then o[#o+1]=x end end
  return o
end
-- a list field: an empty list = no field
local function set(rec,k,items) if #items>0 then rec[k]=items else rec[k]=nil end end
local function tbl(v) return type(v)=='table' and v or {} end

function M.rid_ok(v) return type(v)=='string' and #v>=8 and #v<=40 and string.find(v,'^[A-Za-z0-9-]+$')~=nil end
function M.is_list(v)
  if type(v)~='table' then return false end
  local n=0
  for _ in pairs(v) do n=n+1 end
  return n==#v
end
-- a list of strings of the request (an empty value = {}), nil = not one
local function list(v)
  if v=='' or v==nil then return {} end
  if not M.is_list(v) then return nil end
  for _,x in ipairs(v) do if type(x)~='string' then return nil end end
  return v
end
local function unique(l) local s={};for _,x in ipairs(l) do if s[x] then return false end;s[x]=true end;return true end

local function utf8_len(v)  -- characters of a valid UTF-8 text, nil = not valid
  local n,i=0,1
  while i<=#v do
    local b=string.byte(v,i)
    local need
    if b<128 then need=0 elseif b>=194 and b<=223 then need=1 elseif b>=224 and b<=239 then need=2 elseif b>=240 and b<=244 then need=3
    else return nil end
    for k=1,need do local c=string.byte(v,i+k);if c==nil or c<128 or c>191 then return nil end end
    local c2=need>0 and string.byte(v,i+1) or 0
    if (b==224 and c2<160) or (b==237 and c2>159) or (b==240 and c2<144) or (b==244 and c2>143) then return nil end
    i=i+need+1;n=n+1
  end
  return n
end
M.utf8_len=utf8_len
function M.utf8_cut(v,n)  -- the first n characters of a valid UTF-8 text
  local i,k=1,0
  while i<=#v do
    local b=string.byte(v,i)
    i=i+(b<128 and 1 or (b<224 and 2 or (b<240 and 3 or 4)))
    k=k+1
    if k==n then return string.sub(v,1,i-1) end
  end
  return v
end
function M.name_ok(v)
  if type(v)~='string' or v=='' or string.find(v,'^ ') or string.find(v,' $') or string.find(v,'%c') then return false end
  local n=utf8_len(v)
  return n~=nil and n<=M.NAME_MAX
end
local function ascii(v) return not string.find(v,'[\128-\255]') end
local function country_ok(v) return type(v)=='string' and string.find(v,'^[a-z][a-z]$')~=nil end
local function trim(v) return (string.gsub(string.gsub(v,'^ +',''),' +$','')) end

local function clean(v)
  if v==nil or (NULL~=nil and v==NULL) then return '' end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=clean(x) end
  return o
end
M.clean=clean

local function tunnel(m,tid) return by_id(m.tunnels,tid) end
local function entry(m,tid) return by_id(I.ov_entries(m),tid) end
local function all_hosts(m)
  local o={}
  for _,e in ipairs(I.ov_entries(m)) do for _,s in ipairs(I.ov_hosts(e)) do o[#o+1]=s end end
  return o
end
local function recs_of(m,sid)
  if type(sid)~='string' then return nil,{} end
  local s=by_id(m.servers,sid)
  if s~=nil and s.del~=true then return 'wg',{s} end
  local h={}
  for _,x in ipairs(all_hosts(m)) do if x.id==sid and x.del~=true then h[#h+1]=x end end
  if #h>0 then return 'ovpn',h end
  return nil,{}
end

function M.proto_ids(m,proto)
  local cur,ok={},{}
  if proto=='wg' then
    for _,t in ipairs(m.tunnels or {}) do
      for _,k in ipairs({'servers','other','out'}) do for _,x in ipairs(tbl(t[k])) do cur[#cur+1]=x end end
    end
    for _,s in ipairs(m.servers or {}) do cur[#cur+1]=s.id;if s.del~=true then ok[s.id]=true end end
  else
    for _,s in ipairs(all_hosts(m)) do if s.id~=nil then cur[#cur+1]=s.id;if s.del~=true then ok[s.id]=true end end end
  end
  local out,seen={},{}
  local function add(x) if ok[x] and not seen[x] then seen[x]=true;out[#out+1]=x end end
  for _,x in ipairs(tbl(Mo.order_of(m,proto).ids)) do add(x) end
  for _,x in ipairs(cur) do add(x) end
  return out
end

local function order_block(m,proto)
  if type(m.own.order)~='table' then m.own.order={} end
  local o=m.own.order
  if type(o[proto])~='table' then o[proto]={} end
  return o[proto]
end

-- ---------------------------------------------------------------------------------------------------------------- purge / settle
local function wg_gone(model)
  local act,out={},{}
  for _,t in ipairs(model.tunnels or {}) do act[#act+1]=t.active end
  for _,s in ipairs(model.servers or {}) do
    if type(s)=='table' and s.del==true and not contains(act,s.id) then out[#out+1]=s.id end
  end
  return out
end
local function ov_gone(model,busy)
  local out={}
  for _,s in ipairs(all_hosts(model)) do
    if s.del==true and not contains(busy,s.id) and not contains(out,s.id) then out[#out+1]=s.id end
  end
  return out
end

function M.purgeable(model,busy) return #wg_gone(model)>0 or #ov_gone(model,busy)>0 end

-- -> model, secrets, {ids}, secrets changed? a12-111: only = purge just these removed WireGuard servers (see py)
function M.purge(model,secrets,busy,only)
  local m=deep(model)
  local sec=shallow(tbl(secrets))
  local wg,ov=wg_gone(m),ov_gone(m,busy)
  if only~=nil then
    local w={}
    for _,i in ipairs(wg) do if contains(only,i) then w[#w+1]=i end end
    wg,ov=w,{}
  end
  if #wg>0 or #ov>0 then I.seal_ids(m) end  -- a12-84: the ids that leave the copy stay known to own.next (see py)
  local function hosts(l)
    local o={}
    for _,s in ipairs(l or {}) do if not contains(ov,s.id) then o[#o+1]=s end end
    return o
  end
  local srv={}
  for _,s in ipairs(m.servers or {}) do if not contains(wg,s.id) then srv[#srv+1]=s end end
  m.servers=srv
  for _,t in ipairs(m.tunnels or {}) do
    t.servers=keep(t.servers,wg)
    for _,k in ipairs({'other','out'}) do if type(t[k])=='table' then set(t,k,keep(t[k],wg)) end end
  end
  for _,e in ipairs(I.ov_entries(m)) do
    e.servers=hosts(e.servers)
    if type(e.out)=='table' then set(e,'out',hosts(e.out)) end
  end
  local changed=false
  for _,sid in ipairs(wg) do
    if sec['psk:'..sid]~=nil then sec['psk:'..sid]=nil;changed=true end
  end
  for proto,gone in pairs({wg=wg,ovpn=ov}) do
    local x=Mo.order_of(m,proto)
    if type(x.ids)=='table' then set(x,'ids',keep(x.ids,gone)) end
    if x.pin~=nil and contains(gone,x.pin) then x.pin=nil end
  end
  for _,e in ipairs(I.ov_entries(m)) do if e.pin~=nil and contains(ov,e.pin) then e.pin=nil end end
  local ids={}
  for _,x in ipairs(wg) do ids[#ids+1]=x end
  for _,x in ipairs(ov) do ids[#ids+1]=x end
  return m,sec,ids,changed
end

local function sorted_by(l,pos,n,id)
  local idx={}
  for i,x in ipairs(l) do idx[i]={pos[id(x)] or n,i,x} end
  table.sort(idx,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end return a[2]<b[2] end)
  local o={}
  for i,x in ipairs(idx) do o[i]=x[3] end
  return o
end
function M.materialize(m)
  local ids=Mo.order_of(m,'wg').ids
  if type(ids)=='table' and #ids>0 then
    local pos={}
    for i,x in ipairs(ids) do pos[x]=i end
    for _,t in ipairs(m.tunnels or {}) do
      for _,k in ipairs({'servers','other','out'}) do
        if type(t[k])=='table' then t[k]=sorted_by(t[k],pos,#ids+1,function(x) return x end) end
      end
    end
  end
  local o=Mo.order_of(m,'ovpn')
  local pos,n={},0
  if type(o.ids)=='table' then for i,x in ipairs(o.ids) do pos[x]=i;n=i end end
  for _,e in ipairs(I.ov_entries(m)) do
    if n>0 then
      for _,k in ipairs({'servers','out'}) do
        if type(e[k])=='table' then e[k]=sorted_by(e[k],pos,n+1,function(s) return s.id or '' end) end
      end
    end
    for _,k in ipairs({'mode','pin'}) do e[k]=type(o[k])=='string' and o[k] or nil end
  end
end

function M.partition(m,t)
  local ids={}
  for _,x in ipairs(t.servers or {}) do ids[#ids+1]=x end
  for _,x in ipairs(tbl(t.other)) do ids[#ids+1]=x end
  local home,other={},{}
  for _,x in ipairs(ids) do
    local s=by_id(m.servers,x)
    if t.countries==nil or (s~=nil and contains(t.countries,s.country)) then home[#home+1]=x else other[#other+1]=x end
  end
  t.servers=home
  set(t,'other',other)
end

local function settle(m,t)
  local cand=Mo.ranked(m,t.id,{})
  if #cand>0 then
    local pin=Mo.pin_of(m,'wg')
    t.active=(pin~=nil and contains(cand,pin)) and pin or cand[1]
    t.identity=by_id(m.servers,t.active).identity
  end
end

function M.line_empty(m,c,foreign)
  for _,tid in ipairs(c.members or {}) do
    local t=tunnel(m,tid)
    if t~=nil then
      local ids={}
      for _,x in ipairs(t.servers or {}) do ids[#ids+1]=x end
      if c.role=='lane' and foreign then
        local fb=type(t.fallback)=='table' and #t.fallback>0 and t.fallback or nil
        for _,x in ipairs(t.other or {}) do
          local s=by_id(m.servers,x)
          if fb==nil or (s~=nil and contains(fb,s.country)) then ids[#ids+1]=x end
        end
      end
      for _,x in ipairs(ids) do
        local s=by_id(m.servers,x)
        if s~=nil and s.usable and P.on(s) and I.ipv4(s.host)~=nil then return false end
      end
    else
      local e=entry(m,tid)
      if e==nil then return false end
      for _,s in ipairs(e.servers or {}) do if P.host_ok(e,s) then return false end end
    end
  end
  return true
end

-- a12-82: has a line that holds its country no switched-on server of that country in any protocol (see py hold_empty)
function M.hold_empty(m,c)
  local h=Mo.hold_of(c)
  if h==nil then return false end
  for _,tid in ipairs(c.members or {}) do
    local t=tunnel(m,tid)
    if t~=nil then
      for _,x in ipairs(t.servers or {}) do
        local q=by_id(m.servers,x)
        if q~=nil and q.country==h.country and q.usable and P.on(q) and I.ipv4(q.host)~=nil then return false end
      end
    else
      local e=entry(m,tid)
      if e~=nil then
        for _,q in ipairs(e.servers or {}) do if q.country==h.country and P.host_ok(e,q) then return false end end
      end
    end
  end
  return true
end

-- ---------------------------------------------------------------------------------------------------------------- the operations
local function bad(field,why,key,extra)
  local e={refused=true,field=field,why=why,code=C(key or 'OWN-EDIT-REFUSED')}
  for k,v in pairs(extra or {}) do e[k]=v end
  error(e,0)
end
local function none(v) return v==nil or v=='' end
local function bool(op,k) if type(op[k])~='boolean' then bad(k,'form') end;return op[k] end
local function server(x,op)
  local sid=op.server
  if type(sid)=='string' and x.refs[sid]~=nil then sid=x.refs[sid] end
  local proto,recs=recs_of(x.m,sid)
  if proto==nil then bad('server','unknown','OWN-UNKNOWN-ID') end
  return sid,proto,recs
end
local function line(x,op,lane)
  local c=by_id(x.m.channels,op.line)
  if c==nil then bad('line','unknown','OWN-UNKNOWN-ID') end
  if lane and c.role~='lane' then bad('line','pair') end
  return c
end
local function line_tunnel(x,op)
  local t,e=tunnel(x.m,op.tunnel),entry(x.m,op.tunnel)
  if t==nil and e==nil then bad('tunnel','unknown','OWN-UNKNOWN-ID') end
  return t,e
end
local function tomb(m,proto,s)
  local key=proto=='wg' and I.wg_key(s) or I.ov_key(s)
  local rm=tbl(m.own.removed)
  local rec={key=key,proto=proto,host=s.host,port=s.port,name=s.label or s.name}
  local had=false
  for _,r in ipairs(rm) do if r.key==key then had=true end end
  if not had then rm[#rm+1]=rec end
  m.own.removed=rm
end
local function untomb(m,key)
  local rm,left=tbl(m.own.removed),{}
  for _,r in ipairs(rm) do if r.key~=key then left[#left+1]=r end end
  local changed=#left~=#rm
  set(m.own,'removed',left)
  return changed
end

local OPS={}
function OPS.enable(x,op)
  local sid,_,recs=server(x,op)
  local on=bool(op,'on')
  for _,s in ipairs(recs) do if on then s.enabled=nil else s.enabled=false end end
  return 'OWN-STORE-SAVED',sid
end
function OPS.remove(x,op)
  local sid,proto,recs=server(x,op)
  tomb(x.m,proto,recs[1])
  for _,s in ipairs(recs) do s.del=true;s.usable=false end
  local o=Mo.order_of(x.m,proto)
  if o.pin==sid then o.pin=nil end
  return 'OWN-EDIT-REMOVED',sid
end
function OPS.restore(x,op)
  if type(op.key)~='string' or not untomb(x.m,op.key) then bad('key','unknown','OWN-UNKNOWN-ID') end
  return 'OWN-STORE-SAVED',op.key
end
function OPS.pin(x,op)
  if not contains(PROTOS,op.proto) then bad('proto','form') end
  local o=order_block(x.m,op.proto)
  if none(op.server) then o.pin=nil;return 'OWN-EDIT-ORDER',op.proto end
  local sid,p=server(x,op)
  if p~=op.proto then bad('server','unknown','OWN-UNKNOWN-ID') end
  o.pin=sid
  return 'OWN-EDIT-ORDER',sid
end
local function refs(x,ids) local o={};for i,v in ipairs(ids) do o[i]=x.refs[v] or v end;return o end
function OPS.order(x,op)
  local ids=list(op.ids)
  if not contains(PROTOS,op.proto) then bad('proto','form') end
  if ids==nil or #ids==0 or not unique(ids) then bad('ids','form') end
  ids=refs(x,ids)
  local have=M.proto_ids(x.m,op.proto)
  for _,i in ipairs(ids) do if not contains(have,i) then bad('ids','unknown','OWN-UNKNOWN-ID',{id=i}) end end
  for _,i in ipairs(have) do if not contains(ids,i) then ids[#ids+1]=i end end
  order_block(x.m,op.proto).ids=ids
  return 'OWN-EDIT-ORDER',op.proto
end
function OPS.mode(x,op)
  if not contains(PROTOS,op.proto) then bad('proto','form') end
  if op.mode~='fastest' and op.mode~='list' then bad('mode','form') end
  order_block(x.m,op.proto).mode=op.mode
  return 'OWN-EDIT-ORDER',op.proto
end
function OPS.primary(x,op)
  local c=line(x,op)
  if c.role~='pair' or not contains(c.members,op.tunnel) then bad('tunnel','unknown','OWN-UNKNOWN-ID') end
  c.primary=op.tunnel
  return 'OWN-STORE-SAVED',c.id
end
local function set_country(recs,v)
  for _,s in ipairs(recs) do
    if v=='' then
      if s.country_by~=nil then s.country_by=nil;s.country=s.country_gl;s.country_gl=nil end
    else
      if s.country_by~='user' then
        if s.country~=nil then s.country_gl=s.country end
        s.country_by='user'
      end
      s.country=v
    end
  end
end
local function addr(x,host)
  if type(host)~='string' or #host>253 or not ascii(host) then bad('host','host') end
  local h=string.lower(trim(host))
  local ip=I.ipv4(h)
  if ip~=nil then return ip,nil end
  if not I.valid_host(h) then bad('host','host') end
  if I.is_pool(h) then bad('host','pool','OWN-WG-ENDPOINT-POOL') end
  ip=I.ipv4(tbl(x.ctx.resolved)[h])
  if ip==nil then bad('host','resolve','OWN-HOST-NOT-IPV4') end
  x.notes[#x.notes+1]={i=x.i,code=C('OWN-EDIT-RESOLVED'),host_name=h,host=ip}
  return ip,h
end
local function port(op)
  local p=op.port
  if not int(p) or p<1 or p>65535 then bad('port','port') end
  return p
end
local function wkey(op,k,need)
  local v=op[k]
  if need==false and none(v) then return nil end
  if not I.valid_key(v) then bad(k,k=='psk' and 'psk' or 'key','OWN-EDIT-KEY-BAD') end
  return v
end
local function name_of(op)
  local v=op.name
  if none(v) then return nil end
  if type(v)=='string' then v=trim(v) end
  if not M.name_ok(v) then bad('name','name') end
  return v
end
local function country_of(op)
  local v=op.country
  if none(v) then return '' end
  if type(v)=='string' and ascii(v) then v=string.lower(v) end
  if not country_ok(v) then bad('country','country') end
  return v
end
local function wg_dup(m,pub,host,prt,skip)  -- a removed record (del) is no duplicate: see py _wg_dup
  for _,s in ipairs(m.servers or {}) do
    if s.id~=skip and s.del~=true and s.pub==pub and s.host==host and s.port==prt then bad('host','dup','OWN-EDIT-DUP',{id=s.id}) end
  end
end
local function x509_of(x,op,e,host_name)
  local v=op.x509
  local ref
  for _,s in ipairs(I.ov_hosts(e)) do if ref==nil and type(s.x509)=='string' then ref=s end end
  if not none(v) then
    if type(v)~='string' or not O.x509_ok(v) then bad('x509','x509') end
    if op.origin=='file' then return v,O.X509_TYPES[op.x509_type or ''] and op.x509_type or nil end
    return v,ref and ref.x509_type or nil
  end
  if ref==nil then return nil,nil end
  local name=I.host_place(ref)
  if name==nil or host_name==nil or string.sub(ref.x509,-#name)~=name then bad('x509','x509') end
  return string.sub(ref.x509,1,#ref.x509-#name)..host_name,ref.x509_type
end
function OPS.edit(x,op)
  local sid,proto,recs=server(x,op)
  local m=x.m
  local net
  for _,k in ipairs({'host','port','pub','psk','transport','x509'}) do if net==nil and op[k]~=nil then net=k end end
  if net~=nil and contains(x.stand,sid) then bad(net,'carrying') end
  if op.name~=nil then
    local n=name_of(op)
    for _,s in ipairs(recs) do s.label=n end
  end
  if op.country~=nil then
    set_country(recs,country_of(op))
    if proto=='wg' then
      for _,t in ipairs(m.tunnels or {}) do
        if t.countries~=nil and (contains(t.servers,sid) or contains(t.other,sid)) then M.partition(m,t) end
      end
    end
  end
  if net==nil then return 'OWN-STORE-SAVED',sid end
  local s=recs[1]
  local old=proto=='wg' and I.wg_key(s) or I.ov_key(s)
  local host,hname=s.host,s.host_name
  if op.host~=nil then host,hname=addr(x,op.host) end
  local prt=s.port
  if op.port~=nil then prt=port(op) end
  local mine=s.origin=='manual' or s.origin=='file'
  if proto=='wg' then
    if op.transport~=nil or op.x509~=nil then bad(op.transport~=nil and 'transport' or 'x509','form') end
    local pub=s.pub
    if op.pub~=nil then pub=wkey(op,'pub') end
    wg_dup(m,pub,host,prt,sid)
    if (op.host~=nil or op.pub~=nil) and I.wg_key({pub=pub})~=old and not mine then tomb(m,'wg',s) end
    s.host,s.port,s.pub=host,prt,pub
    if op.psk~=nil then
      local k=wkey(op,'psk',false)
      x.sec['psk:'..sid]=k
      s.psk=k~=nil
    end
    s.usable=true
    s.code=nil
  else
    if op.pub~=nil or op.psk~=nil then bad(op.pub~=nil and 'pub' or 'psk','form') end
    local tr=s.proto
    if op.transport~=nil then tr=op.transport end
    if tr~='udp' and tr~='tcp' then bad('transport','form') end
    local new={host=host,port=prt,proto=tr}
    for _,h in ipairs(all_hosts(m)) do
      if h.id~=sid and I.ov_key(h)==I.ov_key(new) then bad('host','dup','OWN-EDIT-DUP',{id=h.id}) end
    end
    if I.ov_key(new)~=old and not mine then tomb(m,'ovpn',s) end
    for _,e in ipairs(I.ov_entries(m)) do
      for _,h in ipairs(I.ov_hosts(e)) do
        if h.id==sid then
          if op.x509~=nil or (op.host~=nil and h.x509~=nil) then
            local v,ty=x509_of(x,op,e,hname)
            h.x509=v
            h.x509_type=v~=nil and ty or nil
          end
          h.host,h.port,h.proto=host,prt,tr
        end
      end
    end
  end
  if op.host~=nil then for _,r in ipairs(recs) do r.host_name=hname end end
  return 'OWN-STORE-SAVED',sid
end
local function place_of(op)
  local p=op.place
  if none(p) then p='last' end
  if p~='last' and p~='first' then bad('place','form') end
  return p
end
local function placed(m,proto,sid,place)
  if place=='first' then
    local o=order_block(m,proto)
    local ids={sid}
    for _,i in ipairs(M.proto_ids(m,proto)) do if i~=sid then ids[#ids+1]=i end end
    o.ids=ids
  else
    local ids=Mo.order_of(m,proto).ids
    if type(ids)=='table' and #ids>0 and not contains(ids,sid) then ids[#ids+1]=sid end
  end
end
local function stash_of(x,op)
  local f=op.from
  if none(f) then
    local o=shallow(op)
    o.origin=nil;o.x509_type=nil;o.keepalive=nil;o.newprof=nil  -- only a parsed file says these (a12-111: + a new OpenVPN profile)
    return o
  end
  if type(f)~='table' then bad('from','form') end
  local st=type(f.token)=='string' and tbl(x.ctx.stash)[f.token] or nil
  local items=type(st)=='table' and st.items or nil
  local it=type(items)=='table' and int(f.n) and items[string.format('%.0f',f.n)] or nil
  if type(it)~='table' then bad('from','token') end
  local out=shallow(it)
  for _,k in ipairs({'lines','place','ref','name','country','login','provider','plan'}) do  -- a12-111: + login / provider (see py)
    if op[k]~=nil and not ((k=='name' or k=='country') and op[k]=='') then out[k]=op[k] end
  end
  out.origin='file'
  return out
end
local function identity_of(x,op)
  local m,a=x.m,op.account
  if type(a)=='string' and a~='' then
    local i=by_id(m.identities,a)
    if i==nil then bad('account','account','OWN-UNKNOWN-ID') end
    return i.id
  end
  if type(a)~='table' then bad('account','account') end
  local priv=a.private_key
  if not I.valid_key(priv) or priv==op.pub then bad('account','key','OWN-EDIT-KEY-BAD') end
  local raw,addrs=list(a.address),{}
  for _,v in ipairs(raw or {}) do
    local y=I.address(v)
    if y==nil then bad('account','address') end
    addrs[#addrs+1]=y
  end
  if #addrs==0 or #addrs>4 then bad('account','address') end
  local mtu=a.mtu
  if none(mtu) then mtu=I.DEFAULT_MTU end
  if not int(mtu) or mtu<1280 or mtu>1500 then bad('account','form') end
  for _,i in ipairs(m.identities or {}) do
    if x.sec['key:'..tostring(i.id)]==priv then
      if table.concat(tbl(i.address),',')~=table.concat(addrs,',') then bad('account','address') end
      return i.id
    end
  end
  local iid=I.next_id(m,'i')
  m.identities=m.identities or {}
  m.identities[#m.identities+1]={id=iid,source='manual',address=addrs,mtu=mtu,
    provider=I.provider_of(type(op.name)=='string' and op.name or nil,type(op.host)=='string' and op.host or nil)}
  x.sec['key:'..iid]=priv
  return iid
end
local function add_wg(x,op,lines,name,country)
  local m=x.m
  local pub,psk=wkey(op,'pub'),wkey(op,'psk',false)
  local host,hname=addr(x,op.host)
  local prt=port(op)
  wg_dup(m,pub,host,prt)
  local ts={}
  for _,tid in ipairs(lines) do
    local t=tunnel(m,tid)
    if t==nil then bad('lines','unknown','OWN-UNKNOWN-ID',{id=tid}) end
    ts[#ts+1]=t
  end
  if #(m.servers or {})>=M.TOTAL_MAX then bad('lines','limit','OWN-LIMIT') end
  local iid=identity_of(x,op)
  local sid=I.next_id(m,'s')
  local ka=op.keepalive
  local s={id=sid,source='manual',host=host,port=prt,pub=pub,psk=psk~=nil,identity=iid,
    keepalive=(int(ka) and ka>=1 and ka<=65535) and ka or I.DEFAULT_KEEPALIVE,usable=true,
    provider=I.provider_of(name,hname or host),origin=op.origin=='file' and 'file' or 'manual',label=name,host_name=hname}
  if country~='' then s.country,s.country_by=country,'user'
  else s.country,s.city=I.place(name,hname,nil) end
  if psk~=nil then x.sec['psk:'..sid]=psk end
  m.servers=m.servers or {}
  m.servers[#m.servers+1]=s
  for _,t in ipairs(ts) do
    local l
    if t.countries==nil or contains(t.countries,s.country) then l=t.servers else t.other=t.other or {};l=t.other end
    if #l>=I.MAX_SERVERS then bad('lines','limit','OWN-LIMIT',{id=t.id}) end
    l[#l+1]=sid
  end
  untomb(m,I.wg_key(s))
  return sid
end
local OVPN_SAME={'cipher','auth','comp_lzo','key_direction','tls','mtu'}
function M.same_profile(m,sec,a,b)
  if a==b or (a.id==b.id and a.id~=nil) then return true end
  for _,k in ipairs(OVPN_SAME) do if a[k]~=b[k] then return false end end
  local x,y=sec[a.secrets or ''],sec[b.secrets or '']
  return type(x)=='table' and type(y)=='table' and x.ca==y.ca and x.tls==y.tls
end
local function numof(v,prefix)
  local d=type(v)=='string' and string.match(v,'^'..prefix..'(%d+)$') or nil
  return (d and #d<=6) and tonumber(d) or 0
end
local function provider_op(op)  -- a12-111 (see py _provider_op)
  local pid,plan=op.provider,op.plan
  if none(pid) or pid=='auto' then return nil end
  if not contains(O.PROVIDER_IDS,pid) or (not none(plan) and not contains(O.PLANS,plan)) then bad('provider','form') end
  local out={id=pid}
  if contains(O.PLANS,plan) and pid=='proton' then out.plan=plan end
  return out
end
local function new_profile(x,op)  -- a12-111 (owner 30.11, BACKLOG-110 item 30; see py _new_profile)
  local m,np=x.m,op.newprof
  local opts=type(np.opts)=='table' and np.opts or nil
  if opts==nil or type(np.ca)~='string' then bad('from','token') end
  local u,p=nil,nil
  if type(np.auth)=='string' then u,p=P.login_text(np.auth) end
  if u==nil then
    local lg=op.login
    if type(lg)~='table' or none(lg.user) or none(lg.password) then bad('login','login','OWN-OVPN-LOGIN-NEEDED') end
    u,p=lg.user,lg.password
  end
  local _,why=O.auth_reply(u,p)
  if why~=nil then bad('login','login_bad','OWN-OVPN-LOGIN-NEEDED') end
  local tls=type(np.tls)=='string' and np.tls or nil
  for _,e in ipairs(I.ov_entries(m)) do
    local s=x.sec[e.secrets or '']
    if type(s)=='table' and s.ca==np.ca and s.tls==tls and s.user==u and s.password==p then
      local same=true
      for _,k in ipairs(OVPN_SAME) do if e[k]~=opts[k] then same=false end end
      if same then return e,false end
    end
  end
  local n=0
  for _,e in ipairs(m.openvpn or {}) do
    if type(e)=='table' then n=math.max(n,numof(e.id,'v'),numof(e.dev,'ovo')) end
  end
  n=n+1
  if n>49 then bad('profile','limit','OWN-LIMIT') end
  local tid='v'..string.format('%d',n)
  local prof={servers={}}
  for _,k in ipairs(OVPN_SAME) do prof[k]=opts[k] end
  local e=P.describe(prof,tid,'ovo'..string.format('%d',n),nil,'page')
  e.origin='file'
  e.provider_auto={id=contains(O.PROVIDER_IDS,np.provider) and np.provider or 'other',plan=contains(O.PLANS,np.plan) and np.plan or nil}
  e.provider=provider_op(op)
  m.openvpn=m.openvpn or {}
  m.openvpn[#m.openvpn+1]=e
  x.sec['ovpn:'..tid]={ca=np.ca,tls=tls,user=u,password=p}
  return e,true
end
local function add_ovpn(x,op,lines,name,country)
  local m=x.m
  local e
  local fresh=type(op.newprof)=='table' and none(op.profile)
  if fresh then  -- a12-111: a new provider / account from a .ovpn (see py)
    e,x.made=new_profile(x,op)
    local l2={}
    for _,tid in ipairs(lines) do if tid~=e.id then l2[#l2+1]=tid end end
    lines=l2
  else e=entry(m,op.profile) end
  if e==nil then bad('profile','profile','OWN-UNKNOWN-ID') end
  if op.transport~='udp' and op.transport~='tcp' then bad('transport','form') end
  local host,hname=addr(x,op.host)
  local new={host=host,port=port(op),proto=op.transport}
  for _,s in ipairs(all_hosts(m)) do if I.ov_key(s)==I.ov_key(new) then bad('host','dup','OWN-EDIT-DUP',{id=s.id}) end end
  local v,ty=x509_of(x,op,e,hname)
  if v~=nil then new.x509=v;new.x509_type=ty end
  local es={}
  for _,tid in ipairs(lines) do
    local e2=entry(m,tid)
    if e2==nil then bad('lines','unknown','OWN-UNKNOWN-ID',{id=tid}) end
    if not M.same_profile(m,x.sec,e,e2) then bad('lines','profile',nil,{id=tid}) end
    if #(e2.servers or {})>=P.MAX_SERVERS then bad('lines','limit','OWN-LIMIT',{id=tid}) end
    es[#es+1]=e2
  end
  if #M.proto_ids(m,'ovpn')>=M.TOTAL_MAX then bad('lines','limit','OWN-LIMIT') end
  new.id=I.next_id(m,'h')
  new.origin=op.origin=='file' and 'file' or 'manual'
  new.label,new.host_name=name,hname
  local n2,c2=I.host_place(new)
  if n2~=nil then new.name=n2 end
  if country~='' then new.country,new.country_by=country,'user'
  else new.country=c2 or (I.place(name,hname,nil)) end
  for _,e2 in ipairs(es) do e2.servers[#e2.servers+1]=deep(new) end
  if #es==0 and fresh then
    if #e.servers>=P.MAX_SERVERS then bad('lines','limit','OWN-LIMIT',{id=e.id}) end
    e.servers[#e.servers+1]=new
  elseif #es==0 then e.out=tbl(e.out);e.out[#e.out+1]=new end
  untomb(m,I.ov_key(new))
  return new.id
end
function OPS.add(x,op)
  op=stash_of(x,op)
  if not contains(PROTOS,op.proto) then bad('proto','form') end
  local lines=list(op.lines)
  if lines==nil or not unique(lines) then bad('lines','lines') end
  local place,name,country=place_of(op),name_of(op),country_of(op)
  x.made=false
  local sid=(op.proto=='wg' and add_wg or add_ovpn)(x,op,lines,name,country)
  placed(x.m,op.proto,sid,place)
  if type(op.ref)=='string' and op.ref~='' then x.refs[op.ref]=sid end
  return x.made and 'OWN-OVPN-ACCOUNT-NEW' or 'OWN-EDIT-ADDED',sid
end
function OPS.sessions(x,op)  -- a12-111 onesession (see py op_sessions)
  local e=entry(x.m,op.profile)
  if e==nil then bad('profile','unknown','OWN-UNKNOWN-ID') end
  local v=op.sessions
  if none(v) then e.sessions_max=nil
  elseif int(v) and v>=1 and v<=O.SESSIONS_MAX then e.sessions_max=v
  else bad('sessions','form') end
  return 'OWN-OVPN-PROVIDER-SET',e.id  -- the account's settings (VPN-OWN-584)
end
function OPS.provider(x,op)  -- a12-111 (owner 30.11, BACKLOG-110 item 28; see py op_provider)
  local e=entry(x.m,op.profile)
  if e==nil then bad('profile','unknown','OWN-UNKNOWN-ID') end
  e.provider=provider_op(op)
  return 'OWN-OVPN-PROVIDER-SET',e.id
end
function OPS.members(x,op)
  local t,e=line_tunnel(x,op)
  local ids=list(op.servers)
  if ids==nil or not unique(ids) then bad('servers','form') end
  ids=refs(x,ids)
  local m=x.m
  if t~=nil then
    for _,i in ipairs(ids) do if recs_of(m,i)~='wg' then bad('servers','unknown','OWN-UNKNOWN-ID',{id=i}) end end
    local have,out,kept={},{},{}
    for _,k in ipairs({'servers','other','out'}) do for _,i in ipairs(tbl(t[k])) do have[#have+1]=i end end
    for _,i in ipairs(have) do
      if contains(ids,i) then kept[#kept+1]=i
      elseif (by_id(m.servers,i) or {}).del~=true then out[#out+1]=i end
    end
    for _,i in ipairs(ids) do if not contains(have,i) then kept[#kept+1]=i end end
    t.servers=kept
    t.other=nil
    M.partition(m,t)
    if #t.servers>I.MAX_SERVERS or #(t.other or {})>I.MAX_SERVERS then bad('servers','limit','OWN-LIMIT') end
    set(t,'out',out)
    return 'OWN-STORE-SAVED',t.id
  end
  local pool={}
  local function take(e2)
    for _,s in ipairs(I.ov_hosts(e2)) do if s.del~=true and s.id~=nil and pool[s.id]==nil then pool[s.id]={e2,s} end end
  end
  take(e)
  for _,e2 in ipairs(I.ov_entries(m)) do if e2~=e then take(e2) end end
  for _,i in ipairs(ids) do
    if pool[i]==nil then bad('servers','unknown','OWN-UNKNOWN-ID',{id=i}) end
    if not M.same_profile(m,x.sec,pool[i][1],e) then bad('servers','profile',nil,{id=i}) end
  end
  if #ids>P.MAX_SERVERS then bad('servers','limit','OWN-LIMIT') end
  local mine,srv,out={},{},{}
  local have=I.ov_hosts(e)
  for _,s in ipairs(have) do mine[s.id]=true;if contains(ids,s.id) then srv[#srv+1]=s end end
  for _,i in ipairs(ids) do if not mine[i] then srv[#srv+1]=deep(pool[i][2]) end end
  for _,s in ipairs(have) do
    if not contains(ids,s.id) then
      if s.del==true then srv[#srv+1]=s else out[#out+1]=s end
    end
  end
  e.servers=srv
  set(e,'out',out)
  return 'OWN-STORE-SAVED',e.id
end
local function countries_of(v)
  if none(v) then return nil end
  local cs=list(v)
  if cs==nil or #cs==0 or not unique(cs) then bad('countries','country') end
  for _,c in ipairs(cs) do if not country_ok(c) then bad('countries','country') end end
  return cs
end
function OPS.countries(x,op)
  local t,e=line_tunnel(x,op)
  local cs=countries_of(op.countries)
  if t~=nil then
    t.countries=cs
    M.partition(x.m,t)
    if #t.servers>I.MAX_SERVERS or #(t.other or {})>I.MAX_SERVERS then bad('countries','limit','OWN-LIMIT') end
    return 'OWN-STORE-SAVED',t.id
  end
  e.countries=cs
  return 'OWN-STORE-SAVED',e.id
end
function OPS.fallback(x,op)
  local c=line(x,op,true)
  local on=bool(op,'on')
  if contains(x.ctx.stable,tbl(c.targets).set) then bad('line','stable') end
  local cs=countries_of(op.countries)
  c.fallback={on=on}
  for _,tid in ipairs(c.members or {}) do
    local t=tunnel(x.m,tid)
    if t~=nil then
      local l={}
      for i,v in ipairs(cs or {}) do l[i]=v end
      set(t,'fallback',l)
    end
  end
  return 'OWN-STORE-SAVED',c.id
end
-- a12-82 (owner 26.11 «Держать страну»): the hold of a line (see py op_hold)
local function carrier_country(x,c)
  local t,e=tunnel(x.m,c.active),entry(x.m,c.active)
  if t~=nil then return (by_id(x.m.servers,t.active) or {}).country end
  if e~=nil then
    for _,h in ipairs(tbl(tbl(x.ctx.busy)[c.active])) do return (by_id(e.servers,h) or {}).country end
  end
  return nil
end
function OPS.hold(x,op)
  local c=line(x,op)
  local h={}
  for k,v in pairs(tbl(c.hold)) do h[k]=v end
  h.on=bool(op,'on')
  if not none(op.country) then
    if not country_ok(op.country) then bad('country','country') end
    h.country=op.country
  elseif h.on and not country_ok(h.country) then
    local cc=carrier_country(x,c)
    if not country_ok(cc) then bad('country','country') end
    h.country=cc
  end
  if op.leave~=nil then
    h.leave=bool(op,'leave')
    if h.leave and c.role=='lane' and contains(x.ctx.stable,tbl(c.targets).set) then bad('leave','stable') end  -- (see py)
  end
  if op.after~=nil then
    if not int(op.after) or op.after<1 or op.after>Mo.HOLD_AFTER_MAX then bad('after','form') end
    h.after=op.after
  end
  if op.countries~=nil then
    if c.role=='lane' then bad('countries','lane') end
    local cs=list(op.countries)
    if cs==nil or not unique(cs) then bad('countries','country') end
    for _,q in ipairs(cs) do if not country_ok(q) then bad('countries','country') end end
    set(h,'to',cs)
  end
  c.hold=h
  return 'OWN-STORE-SAVED',c.id
end
function OPS.other_protocol(x,op)
  local c=line(x,op,true)
  c.other_protocol=bool(op,'on')
  return 'OWN-STORE-SAVED',c.id
end
function OPS.lane(x,op)
  local c=line(x,op,true)
  if bool(op,'on') then c.enabled=nil else c.enabled=false end
  return 'OWN-LANE-ONOFF',c.id
end
function OPS.lane_order(x,op)
  local ids=list(op.lines)
  local lanes,a,b={},{},{}
  for _,c in ipairs(x.m.channels or {}) do if c.role=='lane' then lanes[#lanes+1]=c.id end end
  for i,v in ipairs(ids or {}) do a[i]=v end
  for i,v in ipairs(lanes) do b[i]=v end
  table.sort(a);table.sort(b)
  if ids==nil or #ids==0 or #a~=#b or table.concat(a,'\n')~=table.concat(b,'\n') then bad('lines','lines') end
  local out,k={},0
  for i,c in ipairs(x.m.channels) do
    if c.role=='lane' then k=k+1;out[i]=by_id(x.m.channels,ids[k]) else out[i]=c end
  end
  x.m.channels=out
  return 'OWN-STORE-SAVED','lanes'
end
function OPS.lane_name(x,op)
  local c=line(x,op,true)
  c.label=name_of(op)
  return 'OWN-STORE-SAVED',c.id
end
-- a12-86: the lane leaves the copy, its traffic goes with the pair; the tombstone keeps «Обновить из GL» from bringing it back (see py)
function OPS.lane_remove(x,op)
  local c=line(x,op,true)
  local m=x.m
  local st=type(c.targets)=='table' and c.targets.set or nil
  local key=I.lane_key(st)
  local rm=tbl(m.own.removed)
  local had=false
  for _,r in ipairs(rm) do if type(r)=='table' and r.key==key then had=true end end
  if not had then
    local nm=(c.label~=nil and c.label~='' and c.label~=false) and c.label or st
    if nm=='' then nm=nil end
    rm[#rm+1]={key=key,proto='lane',line=c.id,n=I.chan_num(c),name=nm}
  end
  m.own.removed=rm
  local left={}
  for _,y in ipairs(m.channels or {}) do if y~=c then left[#left+1]=y end end
  m.channels=left
  if M.lane_origin(c)=='owner' then x.lists_gone[#x.lists_gone+1]=st end  -- a12-111: its list goes with it (see py)
  return 'OWN-LANE-REMOVED',c.id
end

-- ---------------------------------------------------------------------------------------------------------------- a12-111
-- The Proton lane test 30.11: «Удалить аккаунт» and «Создать полосу» (see py op_account_remove / op_lane_create)
function M.account_users(m,iid)
  local act,out={},{}
  for _,t in ipairs(m.tunnels or {}) do act[#act+1]=t.active end
  for _,s in ipairs(m.servers or {}) do
    if type(s)=='table' and s.identity==iid and (s.del~=true or contains(act,s.id)) then out[#out+1]=s.id end
  end
  for _,t in ipairs(m.tunnels or {}) do if t.identity==iid and not contains(out,t.id) then out[#out+1]=t.id end end
  return out
end
function OPS.account_remove(x,op)
  local m=x.m
  local iid=op.account
  if type(iid)~='string' or by_id(m.identities,iid)==nil then bad('account','unknown','OWN-UNKNOWN-ID') end
  local users=M.account_users(m,iid)
  if #users>0 then bad('account','in_use','OWN-ACCOUNT-IN-USE',{users=users}) end
  local ghosts={}
  for _,s in ipairs(m.servers or {}) do if type(s)=='table' and s.identity==iid then ghosts[#ghosts+1]=s.id end end
  if #ghosts>0 then
    local m2,sec2=M.purge(m,x.sec,nil,ghosts)
    for k in pairs(m) do m[k]=nil end
    for k,v in pairs(m2) do m[k]=v end
    x.sec=sec2
  end
  local left={}
  for _,i in ipairs(m.identities or {}) do if i.id~=iid then left[#left+1]=i end end
  m.identities=left
  x.sec['key:'..iid]=nil
  x.forget[#x.forget+1]='key:'..iid
  return 'OWN-ACCOUNT-REMOVED',iid
end
M.LANE_SET='own%d'
function M.lane_origin(c) return (type(c.targets)=='table' and c.targets.origin=='owner') and 'owner' or 'gl' end
-- a12-111 item 31: the per-lane «use the reserve provider» flag (default OFF; c.reserve true only, see py)
local function lane_reserve(c,op)
  if none(op.reserve) then return end
  if bool(op,'reserve') then c.reserve=true else c.reserve=nil end
end
-- a12-111 item 31: «Сделать резервным» / «Убрать резерв» (see py op_provider_reserve, _account_of, _account_runs, providers_view)
local function acc_split(a) return string.match(a,'^([a-z]+):(.*)$') end
local function account_of(m,acc)
  for _,p in ipairs(PV.providers(m)) do
    for _,a in ipairs(p.accounts or {}) do
      local _k,ref=acc_split(a)
      if acc==a or acc==ref then return p.name,a end
    end
  end
  return nil,nil
end
local function account_runs(m,a)
  local kind,ref=acc_split(a)
  if kind=='wg' then
    for _,s in ipairs(m.servers or {}) do
      if type(s)=='table' and s.identity==ref and s.usable~=false and s.enabled~=false and not s.del then return true end
    end
    return false
  end
  local e=entry(m,ref)
  if e==nil then return false end
  for _,h in ipairs(I.ov_hosts(e)) do if h.del~=true then return true end end
  return false
end
M.RESERVE_WHY={['OWN-PROVIDER-SAME-ACCOUNT']='same_account',['OWN-PROVIDER-NO-RESERVE']='no_servers'}
function OPS.provider_reserve(x,op)
  local m=x.m
  local on=bool(op,'on')
  local pid,acc=op.provider,op.account
  local field,name,akey='provider',nil,nil
  if not none(acc) then
    field='account'
    if type(acc)~='string' then bad('account','form') end
    name,akey=account_of(m,acc)
    if name==nil then bad('account','unknown','OWN-UNKNOWN-ID') end
    if not none(pid) and pid~=name then bad('provider','account') end
  elseif not none(pid) then
    local known=false
    for _,p in ipairs(PV.providers(m)) do if type(pid)=='string' and p.name==pid then known=true end end
    if not known then bad('provider','unknown','OWN-UNKNOWN-ID') end
    name=pid
  else
    if on then bad('provider','form') end
  end
  local cur=PV.reserve_name(m)
  if not on then
    if name~=nil and name~=cur then bad(field,'not_reserve') end
    local m2=PV.set_reserve(m,nil)
    if type(m2.providers)=='table' and next(m2.providers)~=nil then m.providers=m2.providers else m.providers=nil end
    -- a13-122: the stale reserve record of the pair is cleared with the reserve provider (see py)
    for _,ch in ipairs(m.channels or {}) do
      if type(ch)=='table' and ch.role=='pair' then ch.reserve=nil;ch.tier2=nil;break end
    end
    m.variants=nil
    return 'OWN-STORE-SAVED',cur
  end
  if name==PV.primary_name(m) then bad(field,'same_account','OWN-PROVIDER-SAME-ACCOUNT') end
  if akey~=nil and not account_runs(m,akey) then bad(field,'no_servers','OWN-PROVIDER-NO-RESERVE') end
  local m2,key=PV.set_reserve(m,name)
  if M.RESERVE_WHY[key]~=nil then bad(field,M.RESERVE_WHY[key],key) end
  m.providers=m2.providers
  if name~=cur then  -- Nano X2 (see py)
    for _,ch in ipairs(m.channels or {}) do
      if type(ch)=='table' and ch.role=='pair' then ch.reserve=nil;ch.tier2=nil;break end
    end
    m.variants=nil
  end
  return 'OWN-PROVIDER-PROFILE',name
end
-- a13-119 (owner 03.12 «произвольный порядок вариантов»): see py op_variant_first
function OPS.variant_first(x,op)
  local m=x.m
  local name,proto=op.provider,op.proto
  if proto~='wg' and proto~='ovpn' then bad('proto','form') end
  local known=false
  for _,p in ipairs(PV.providers(m)) do if type(name)=='string' and p.name==name then known=true end end
  if not known then bad('provider','unknown','OWN-UNKNOWN-ID') end
  if name==PV.primary_name(m) then
    local c=nil
    for _,ch in ipairs(m.channels or {}) do if type(ch)=='table' and ch.role=='pair' then c=ch;break end end
    if c==nil then bad('provider','unknown','OWN-UNKNOWN-ID') end
    local want=nil
    for _,tid in ipairs(c.members or {}) do
      if want==nil and ((tunnel(m,tid)~=nil)==(proto=='wg')) then want=tid end
    end
    if want==nil then bad('proto','no_member','OWN-UNKNOWN-ID') end
    c.primary=want
    return 'OWN-STORE-SAVED',c.id
  end
  if name~=PV.reserve_name(m) then bad('provider','not_reserve') end
  local wg,ov=PV.usable(m,name)
  if #(proto=='wg' and wg or ov)==0 then bad('proto','no_servers','OWN-PROVIDER-NO-RESERVE') end
  for _,p in ipairs(m.providers or {}) do
    if type(p)=='table' and p.name==name and p.role=='reserve' then p.proto=proto end
  end
  return 'OWN-PROVIDER-PROFILE',name
end
-- a13-122 (owner 04.12): the ORDER of the variants (see py op_variants)
function OPS.variants(x,op)
  local m=x.m
  local new,why=PV.apply_variants(m,op.order)
  if why~=nil then
    if why=='unknown' then bad('provider','unknown','OWN-UNKNOWN-ID') end
    if why=='no_member' then bad('order','no_member','OWN-PROVIDER-NO-RESERVE') end
    bad('order',why)
  end
  for _,k in ipairs({'channels','tunnels','providers','variants'}) do
    m[k]=new[k]
  end
  local cid=nil
  for _,ch in ipairs(m.channels or {}) do if type(ch)=='table' and ch.role=='pair' then cid=ch.id;break end end
  return 'OWN-STORE-SAVED',cid
end
-- a13-120 (owner 04.12): the PREFERRED reserve provider (see py op_provider_prefer)
function OPS.provider_prefer(x,op)
  local m=x.m
  local name,on=op.provider,bool(op,'on')
  local known=false
  for _,p in ipairs(PV.providers(m)) do if type(name)=='string' and p.name==name then known=true end end
  if not known then bad('provider','unknown','OWN-UNKNOWN-ID') end
  if name~=PV.reserve_name(m) then bad('provider','not_reserve') end
  for _,p in ipairs(m.providers or {}) do
    if type(p)=='table' and p.name==name and p.role=='reserve' then
      if on then p.prefer=true else p.prefer=nil end
    end
  end
  return 'OWN-PROVIDER-PROFILE',name
end
local function prov_hosts(m,a)
  local kind,ref=acc_split(a)
  local k=0
  if kind=='wg' then
    for _,s in ipairs(m.servers or {}) do if type(s)=='table' and s.identity==ref and not s.del then k=k+1 end end
    return k
  end
  local e=entry(m,ref)
  if e==nil then return 0 end
  for _,h in ipairs(I.ov_hosts(e)) do if h.del~=true then k=k+1 end end
  return k
end
local function prov_ovpn(m,accs)  -- a13-149: the different OpenVPN hosts of a provider (see py)
  local seen,k={},0
  for _,a in ipairs(accs) do
    if a.kind=='ovpn' then
      local _,ref=acc_split(a.id)
      local e=entry(m,ref)
      for _,h in ipairs(e~=nil and I.ov_hosts(e) or {}) do
        local x=tostring(h.host)
        if h.del~=true and not seen[x] then seen[x]=true;k=k+1 end
      end
    end
  end
  return k
end
function M.server_now_phase(model,code,tid,stage)  -- review A02 / round 2 (see py)
  local m=type(model)=='table' and model or {}
  local ovpn=false
  for _,e in ipairs(m.openvpn or {}) do if type(e)=='table' and e.id==tid then ovpn=true end end
  local phase
  if code==C('OWN-PROVIDER-FAILOVER') or code==C('OWN-OWNER-WALK') then phase='REQUESTED'  -- a13-131 (see py)
  elseif code==C('OWN-JOURNAL-COMMITTED') or code==C('OWN-SERVER-SAME') then phase=ovpn and 'REQUESTED' or 'COMMITTED'
  else phase='REFUSED' end
  local pair=nil
  for _,c in ipairs(m.channels or {}) do if type(c)=='table' and c.role=='pair' then pair=c;break end end
  local moves=false
  if pair~=nil then for _,x in ipairs(pair.members or {}) do if x==tid then moves=true end end end
  if (not moves) and phase~='REFUSED' and not ovpn then
    local ok,r=pcall(function()
      local a=PV.attach_reserve(m,0,nil)
      for _,c in ipairs(a.channels or {}) do if type(c)=='table' and c.role=='pair' then return type(c.reserve)=='table' and c.reserve.members or {} end end
      return {}
    end)
    if ok then for _,x in ipairs(r) do if x==tid then moves=true end end end
  end
  local st=type(stage)=='table' and stage or {}
  local out={phase=phase,accepted=phase~='REFUSED',moves_lan=moves,lan_phase=type(st.lan)=='string' and st.lan or 'NONE'}
  if type(st.server)=='string' then
    out.server_phase=st.server
    out.moves_lan=out.lan_phase=='REQUESTED' or out.lan_phase=='COMMITTED' or out.lan_phase=='CARRIER'
  end
  if code==C('OWN-SERVER-SAME') and (out.lan_phase=='NONE' or out.lan_phase=='CARRIER') then out.phase='NOOP' end
  return out
end

function M.providers_view(model,facts)
  local f=type(facts)=='table' and facts or {}
  local m=type(model)=='table' and model or {}
  local pc=PV.cfg_of(f.prov_cfg)
  local prim,res=PV.primary_name(m),PV.reserve_name(m)
  local rows,res_ok={},false
  local lan_ids={}  -- R3 A03: mirror server_now, not the broader preference order (see py).
  for _,c in ipairs(Mo.effective(m).channels or {}) do
    if type(c)=='table' and c.role=='pair' then for _,x in ipairs(c.members or {}) do lan_ids[x]=true end;break end
  end
  pcall(function()
    if PV.reserve_name(m)==nil then return end
    local a=PV.attach_reserve(m,pc.reserve_keep,pc.reserve_plan)
    for _,c in ipairs(a.channels or {}) do
      if type(c)=='table' and c.role=='pair' and type(c.reserve)=='table' then
        for _,x in ipairs(c.reserve.members or {}) do if tunnel(m,x)~=nil then lan_ids[x]=true end end
      end
    end
  end)
  for _,p in ipairs(PV.providers(m)) do
    local accs,nwg,nov={},0,0
    for _,a in ipairs(p.accounts or {}) do
      local kind=acc_split(a)
      local n=prov_hosts(m,a)
      accs[#accs+1]={id=a,kind=kind,servers=n}
      if kind=='wg' then nwg=nwg+n end
    end
    nov=prov_ovpn(m,accs)
    local key='OWN-PROVIDER-SAME-ACCOUNT'
    if p.role~='primary' then local _m;_m,key=PV.set_reserve(m,p.name) end
    local ok=key=='OWN-PROVIDER-PROFILE'
    if p.role=='reserve' then res_ok=ok end
    local why=nil
    if not ok then if p.role=='primary' then why='primary' else why=M.RESERVE_WHY[key] end end
    local first=nil  -- a13-119: the protocol the provider starts with (see py)
    if p.role=='primary' then
      local c0=nil
      for _,ch in ipairs(m.channels or {}) do if type(ch)=='table' and ch.role=='pair' then c0=ch;break end end
      if c0~=nil and c0.primary~=nil then first=tunnel(m,c0.primary)~=nil and 'wg' or 'ovpn' end
    elseif p.role=='reserve' then
      local f0=(PV.roles and PV.roles(m) or {})[p.name]
      first=type(f0)=='table' and f0.proto or nil
      if first~='wg' and first~='ovpn' then
        first='ovpn'
        for _,a in ipairs(accs) do if a.kind=='wg' then first='wg' end end
      end
    end
    local pf=false
    if p.role=='reserve' then local f1=(PV.roles and PV.roles(m) or {})[p.name];pf=type(f1)=='table' and f1.prefer==true end
    local go,go_lan=nil,nil  -- review A03 / round 2 (see py)
    for _,pk in ipairs({'wg','ovpn'}) do
      local gt=PV.variant_member(m,p.name,pk,false)
      if gt then go=go or {};go_lan=go_lan or {};go[pk]=gt;go_lan[pk]=lan_ids[gt]==true end
    end
    rows[#rows+1]={name=p.name,first=first,prefer=pf,title=PV.TITLE[p.name] or PV.TITLE.other,role=p.role,accounts=accs,wg=nwg,ovpn=nov,ok=ok,why=why,
      code=(not ok) and C(key) or nil,go=go,go_lan=go_lan}
  end
  local vs={}  -- a13-122: the owner's order of the variants ([] = the default)
  for _,v in ipairs(type(m.variants)=='table' and m.variants or {}) do
    if type(v)=='table' then local o={};for k,x in pairs(v) do o[k]=x end;vs[#vs+1]=o end
  end
  local out={primary=prim,reserve=res,state='none',bridge=false,members={},keep={},keep_kind={},settings=pc,list=rows,variants=vs}
  if res==nil then return out end
  local c=nil
  local ma=PV.attach_reserve(m,pc.reserve_keep,pc.reserve_plan)  -- a new reserve tunnel exists only in this view
  for _,ch in ipairs(ma.channels or {}) do
    if type(ch)=='table' and ch.role=='pair' then c=ch;break end
  end
  local r=(c~=nil and type(c.reserve)=='table') and c.reserve or {}
  local pv=type(f.prov)=='table' and f.prov or {}
  local keep={}
  if type(pv.up)=='table' then for _,t in ipairs(pv.up) do if contains(r.members,t) then keep[#keep+1]=t end end end
  for _,t in ipairs(r.members or {}) do out.members[#out.members+1]=t end
  if #keep==0 then for _,t in ipairs(r.keep or {}) do keep[#keep+1]=t end end
  out.keep=keep
  for i,t in ipairs(keep) do out.keep_kind[i]=tunnel(ma,t)~=nil and 'wg' or 'ovpn' end
  if not (res_ok or res==prim) or #out.members==0 then  -- Nano X3
    out.state='empty';out.code=C('OWN-PROVIDER-NO-RESERVE')
  elseif pc.provider_failover~=1 then out.state='off'
  elseif f.mode~='on' then out.state='ready'
  elseif pv.on=='reserve' then
    out.state='carrying';out.bridge=pv.mode=='bridge'
    out.code=C(pv.mode=='bridge' and 'OWN-PROVIDER-BRIDGE' or 'OWN-PROVIDER-FAILOVER')
    if num(pv.since) and num(f.now) and f.now>=pv.since then out.for_s=rnd(f.now-pv.since) end
  else
    local rst=type(pv.rst)=='table' and pv.rst or {}
    local fails=type(rst.fails)=='table' and rst.fails or {}
    local need=Ctl._cfg_of(f.cfg).fails_needed
    local dead=false
    for _,t in ipairs(keep) do if num(fails[t]) and fails[t]>=need then dead=true end end
    if pv.rdown==true or (dead and pv.ready~=true) then out.state='down';out.code=C('OWN-PROVIDER-RESERVE-DOWN')
    elseif pv.ready==true then out.state='kept';out.code=C('OWN-PROVIDER-RESERVE-READY')
    else out.state='starting' end
  end
  return out
end
function OPS.lane_reserve(x,op)  -- a12-111 item 31 (see py op_lane_reserve)
  local c=line(x,op,true)
  lane_reserve(c,{reserve=bool(op,'on')})
  return 'OWN-STORE-SAVED',c.id
end
local function new_wg(x,op)
  local m=x.m
  local ids=list(op.new_wg)
  if ids==nil or #ids==0 or not unique(ids) then bad('new_wg','form','OWN-LANE-CREATE-REFUSED') end
  ids=refs(x,ids)
  for _,i in ipairs(ids) do if recs_of(m,i)~='wg' then bad('new_wg','unknown','OWN-UNKNOWN-ID',{id=i}) end end
  if #ids>I.MAX_SERVERS then bad('new_wg','limit','OWN-LIMIT') end
  local ts={}
  for _,t in ipairs(m.tunnels or {}) do if type(t)=='table' then ts[#ts+1]=t end end
  if #ts>=I.MAX_TUNNELS then bad('new_wg','tunnels','OWN-LIMIT') end
  local ok={}
  for _,i in ipairs(ids) do
    local s=by_id(m.servers,i)
    if s.usable and P.on(s) and I.ipv4(s.host)~=nil then ok[#ok+1]=i end
  end
  if #ok==0 then bad('new_wg','empty_line','OWN-EDIT-EMPTY-LINE') end
  local n,d=0,0
  for _,t in ipairs(ts) do n=math.max(n,I.numof(t.id,'t'));d=math.max(d,I.numof(t.dev,I.DEV_PREFIX)) end
  local t={id='t'..(n+1),dev=I.DEV_PREFIX..(d+1),kind='wg',identity=by_id(m.servers,ok[1]).identity,servers=ids,active=ok[1],cost=0}
  m.tunnels=m.tunnels or {}
  m.tunnels[#m.tunnels+1]=t
  return t.id
end
function OPS.lane_create(x,op)
  local m=x.m
  m.channels=m.channels or {}
  local chans=m.channels
  local name=name_of(op)
  local text=op.list
  if M.is_list(text) then
    local all=true
    for _,v in ipairs(text) do if type(v)~='string' then all=false end end
    if all then text=table.concat(text,'\n') end
  end
  if type(text)~='string' then bad('list','form','OWN-LANE-CREATE-REFUSED') end
  if #text>Ln.LIST_TEXT_MAX then bad('list','size','OWN-LANE-CREATE-REFUSED') end
  local r=Ln.check_list(text)
  if r.bad_n>0 then bad('list','list_form','OWN-LANE-CREATE-REFUSED',{bad=r.bad}) end
  if #r.items==0 then bad('list','list_empty','OWN-LANE-CREATE-REFUSED') end
  local body=table.concat(r.items,'\n')..'\n'
  if #body>Ln.LIST_TEXT_MAX then bad('list','size','OWN-LANE-CREATE-REFUSED') end
  local mem=list(op.members)
  if mem==nil or not unique(mem) then bad('members','form','OWN-LANE-CREATE-REFUSED') end
  local protos={}
  for _,tid in ipairs(mem) do
    if tunnel(m,tid)~=nil then protos[#protos+1]='wg'
    elseif entry(m,tid)~=nil then protos[#protos+1]='ovpn'
    else bad('members','unknown','OWN-UNKNOWN-ID',{id=tid}) end
  end
  local fresh=not none(op.new_wg)
  if fresh then protos[#protos+1]='wg' end
  if #protos==0 then bad('members','no_tunnel','OWN-LANE-CREATE-REFUSED') end
  if not unique(protos) then
    local nwg=0
    for _,p in ipairs(protos) do if p=='wg' then nwg=nwg+1 end end
    bad((fresh and nwg>1) and 'new_wg' or 'members','proto','OWN-LANE-CREATE-REFUSED')
  end
  local n=0
  for _,c in ipairs(chans) do n=math.max(n,I.chan_num(c)) end
  for _,r2 in ipairs(tbl(I.own_of(m).removed)) do
    if type(r2)=='table' and r2.proto=='lane' then n=math.max(n,I.int0(r2.n)) end
  end
  n=n+1
  if #chans>=I.MAX_CHANNELS or I.LANE_PRIO_BASE+n>=I.PAIR_PRIO then bad('line','limit','OWN-LIMIT') end
  local place=place_of(op)
  local c={id='c'..n,role='lane',table=I.TABLE_BASE+n,prio=I.LANE_PRIO_BASE+n,mark=string.format('0x%08x',n*65536)}  -- n << MARK_SHIFT (16), as ov_import
  if not none(op.other_protocol) then c.other_protocol=bool(op,'other_protocol') end
  if not none(op.on) and not bool(op,'on') then c.enabled=false end
  lane_reserve(c,op)
  if fresh then
    local tid=new_wg(x,op)
    local l={tid}
    for _,v in ipairs(mem) do l[#l+1]=v end
    mem=l
  end
  local st=string.format(M.LANE_SET,n)
  c.targets={set=st,gl_id='own:'..st,origin='owner'}
  c.members=mem
  c.active=mem[1]
  c.label=name
  local first
  for i,y in ipairs(chans) do if first==nil and y.role=='lane' then first=i end end
  if place=='first' and first~=nil then table.insert(chans,first,c) else chans[#chans+1]=c end
  x.lists[st]='# lane-id: own:'..st..'\n'..body
  if type(op.ref)=='string' and op.ref~='' then x.refs[op.ref]=c.id end
  return 'OWN-LANE-CREATED',c.id
end
local CUTS={enable=true,remove=true,members=true,countries=true,fallback=true,lane=true,edit=true,hold=true,lane_create=true}

function M.names_of(ops)
  local out={}
  for _,op in ipairs(type(ops)=='table' and ops or {}) do
    local h=type(op)=='table' and (op.op=='add' or op.op=='edit') and op.host or nil
    if type(h)=='string' and #h<=253 and ascii(h) then
      h=string.lower(trim(h))
      if I.ipv4(h)==nil and I.valid_host(h) and not I.is_pool(h) and not contains(out,h) then out[#out+1]=h end
    end
  end
  return out
end

function M.standing(model,ctx)
  if ctx.mode~='on' then return {} end
  local e=Mo.effective(model)
  local used,out={},{}
  for _,c in ipairs(e.channels or {}) do for _,x in ipairs(c.members or {}) do used[x]=true end end
  for _,t in ipairs(e.tunnels or {}) do if used[t.id] then out[#out+1]=t.active end end
  local busy,ks=tbl(ctx.busy),{}
  for k in pairs(busy) do ks[#ks+1]=k end
  table.sort(ks)
  for _,k in ipairs(ks) do for _,h in ipairs(busy[k]) do out[#out+1]=h end end
  return out
end

function M.edit(model,secrets,ops,ctx)
  ctx=tbl(ctx)
  ops=clean(ops)
  local ans={ok=false,errors={},results={},notes={},leaving={}}
  if not M.is_list(ops) or #ops<1 or #ops>M.OPS_MAX then ans.why='form';return ans end
  local m=I.upgrade(model)
  local x={m=m,sec=shallow(tbl(secrets)),ctx=ctx,refs={},notes=ans.notes,i=0,forget={},lists={},lists_gone={}}
  local stand=M.standing(model,ctx)
  x.stand=stand
  local foreign=tbl(ctx.foreign)
  local function may_foreign(c)
    local on=Mo.lane_fallback(c).on
    local n=tbl(c.targets).set
    local f
    if type(on)=='boolean' then f=on else f=n==nil or foreign[n]~=false end
    return f and not contains(ctx.stable,n)
  end
  local was={}
  for _,c in ipairs(m.channels or {}) do was[c.id]=Mo.lane_on(c) and M.line_empty(m,c,may_foreign(c)) end
  local was_hold={}
  for _,c in ipairs(m.channels or {}) do was_hold[c.id]=M.hold_empty(m,c) end
  local last
  for i,op in ipairs(ops) do
    x.i=i-1
    local fn=type(op)=='table' and type(op.op)=='string' and OPS[op.op] or nil
    if fn==nil then ans.errors[#ans.errors+1]={i=i-1,field='op',code=C('OWN-EDIT-REFUSED'),why='op'}
    else
      if CUTS[op.op] then last=i-1 end
      local ok,k,rid=pcall(fn,x,op)
      if ok then ans.results[#ans.results+1]={i=i-1,code=C(k),id=rid}
      elseif type(k)=='table' and k.refused then
        local e=shallow(k)
        e.refused=nil
        e.i=i-1
        ans.errors[#ans.errors+1]=e
      else error(k,0) end
    end
  end
  if #ans.errors==0 then
    for _,c in ipairs(m.channels or {}) do
      if Mo.lane_on(c) and not was[c.id] and M.line_empty(m,c,may_foreign(c)) then
        ans.errors[#ans.errors+1]={i=last or (#ops-1),field='line',code=C('OWN-EDIT-EMPTY-LINE'),why='empty_line',line=c.id}
      elseif Mo.lane_on(c) and not was_hold[c.id] and M.hold_empty(m,c) then  -- a12-82 (see py)
        ans.errors[#ans.errors+1]={i=last or (#ops-1),field='line',code=C('OWN-EDIT-EMPTY-LINE'),why='hold',line=c.id,
          country=Mo.hold_of(c).country}
      end
    end
  end
  if #ans.errors>0 then ans.why='ops';ans.results={};ans.notes={};return ans end
  M.materialize(m)
  m.own.edits=true
  local used0={}
  for _,c in ipairs(Mo.effective(model).channels or {}) do for _,q in ipairs(c.members or {}) do used0[q]=true end end
  for _,t in ipairs(m.tunnels or {}) do
    if (ctx.mode~='on' or not used0[t.id]) and Mo.must_leave(m,t) then settle(m,t) end
  end
  local sec=x.sec
  local gone,seen={},{}
  local function leave(id) if not seen[id] then seen[id]=true;gone[#gone+1]=id end end
  local eff,going
  if ctx.mode~='on' then m,sec=M.purge(m,sec,{})
  else
    eff=Mo.effective(m)
    going=Mo.leaving(eff)
    for _,t in ipairs(eff.tunnels or {}) do if contains(going,t.id) then leave(t.active) end end
    local busy=tbl(ctx.busy)
    for _,e in ipairs(I.ov_entries(m)) do
      for _,h in ipairs(busy[e.id] or {}) do
        local s=by_id(e.servers,h)
        if s==nil or not P.host_ok(e,s) then leave(h) end
      end
    end
  end
  table.sort(gone)
  ans.leaving=gone
  for _,r in ipairs(ans.results) do
    local o=ops[r.i+1].op
    if (o=='enable' or o=='remove') and contains(gone,r.id) then r.code=C('OWN-EDIT-LEAVING')
    elseif o=='members' and ctx.mode=='on' then  -- a12-111: VPN-OWN-179 of a members change (see py _members_leaving)
      local on={}
      local t=tunnel(eff,r.id)
      if t~=nil then
        if contains(going,t.id) and contains(gone,t.active) then on[1]=t.active end
      else
        for _,h in ipairs(tbl(tbl(ctx.busy)[r.id])) do if contains(gone,h) then on[#on+1]=h end end
      end
      for _,sid in ipairs(on) do ans.notes[#ans.notes+1]={i=r.i,code=C('OWN-EDIT-LEAVING'),server=sid,tunnel=r.id} end
    end
  end
  if #x.forget>0 then ans.forget=x.forget end  -- a12-111: only when there is some (see py)
  if next(x.lists)~=nil then ans.lists=x.lists end
  if #x.lists_gone>0 then ans.lists_gone=x.lists_gone end
  ans.ok=true;ans.model=m;ans.secrets=sec
  return ans
end

-- ---------------------------------------------------------------------------------------------------------------- the read answer
local function walk_wg(model,st,t,now,cfg,lane,foreign)
  local avoid={}
  for _,o in ipairs(model.tunnels) do if o.id~=t.id then local h=Ctl._host(model,o.id);if h then avoid[#avoid+1]=h end end end
  local out={}
  if lane then
    local skip=Ctl._skip(st,now,cfg)
    for _=1,64 do
      local sel=Ctl._lane_select(model,st,t.id,now,cfg,skip,avoid,foreign)
      if sel.code~=C('OWN-SERVER-CHANGE') then return out end
      out[#out+1]=sel.to
      skip[sel.to]=now+1
    end
    return out
  end
  local s=shallow(st)
  s.failed_at=deep(st.failed_at or {})
  local skip=Ctl._skip(s,now)
  for _=1,64 do
    local to=Ctl.walk_pick(model,s,t.id,now,cfg,skip,avoid,true,true)
    if to==nil then return out end
    out[#out+1]=to
    Ctl._mark_failed(s,t.id,to,now)
  end
  return out
end

-- a12-82: «Держать страну» of a line for the page (see py hold_line)
function M.hold_line(c,st,now)
  local h=tbl(c.hold)
  local on=Mo.hold_of(c)
  local r=tbl(tbl(st.hold)[c.id])
  if on==nil or r.cc~=on.country then r={} end
  local state='hold'
  if on==nil then state='off' elseif num(r.out) then state='out' elseif num(r.since) then state='wait' elseif num(r.away) then state='away' end
  local a=h.after
  local out={on=on~=nil,country=country_ok(h.country) and h.country or nil,leave=h.leave==true,
    after=(int(a) and a>=1 and a<=Mo.HOLD_AFTER_MAX) and a or Mo.HOLD_AFTER,state=state}
  if type(h.to)=='table' and c.role~='lane' then
    local l={}
    for _,q in ipairs(h.to) do if country_ok(q) then l[#l+1]=q end end
    out.to=l
  end
  if state=='wait' then out.code=C('OWN-HOLD-WAIT') elseif state=='out' then out.code=C('OWN-HOLD-LEFT') end
  if state=='wait' then
    local w=now-r.since-(r.pz or 0)-(num(r.wd) and (now-r.wd) or 0)
    out.waited=math.max(0,rnd(w))
    if on.leave then out.left=math.max(0,rnd(on.after*60-w)) end
  end
  return out
end
function M.view(model,facts)
  local m=I.upgrade(model)
  local now,st,ov=facts.now,facts.ctl,tbl(facts.ovpn)
  local cfg=Ctl._cfg_of(facts.cfg)
  local lcfg=tbl(facts.lanes)
  local running=facts.mode=='on'
  local eff=Mo.effective(m)
  local members_eff={}
  for _,c in ipairs(eff.channels or {}) do members_eff[c.id]=c.members or {} end
  local need=cfg.fails_needed
  local carr,resv,state,cur,stands_l={},{},{},{},{}
  local function row_is(s,n) return s.host==n[1] and s.port==n[2] and s.proto==n[3] end
  local function stand_of(tid)
    local t=tunnel(m,tid)
    if t~=nil then return t.active,math.floor(st.fails[tid] or 0)<need end
    local e,o=entry(m,tid),tbl(ov[tid])
    local n=o.now
    if e==nil or o.dev==nil or type(n)~='table' or #n~=3 then return nil,false end
    for _,s in ipairs(I.ov_hosts(e)) do if row_is(s,n) then return s.id,o.verdict=='alive' end end
    return nil,o.verdict=='alive'
  end
  for _,c in ipairs(m.channels or {}) do
    for _,tid in ipairs(c.members or {}) do
      local sid,alive
      if running and contains(members_eff[c.id],tid) then sid,alive=stand_of(tid) end
      cur[c.id..' '..tid]=sid
      if sid~=nil then
        local w=c.active==tid and carr or resv
        w[sid]=w[sid] or {}
        w[sid][#w[sid]+1]=c.id
        stands_l[#stands_l+1]=sid
        if not alive then state[sid]='dead' end
      end
    end
  end
  local ping,rank=tbl(facts.ping),tbl(st.rank)
  local held={}
  for _,o in pairs(ov) do
    if type(o)=='table' and type(o.held)=='table' then
      for h,u in pairs(o.held) do if num(u) and u>now then held[h]=math.max(held[h] or 0,u) end end
    end
  end
  local order={}
  for _,proto in ipairs(PROTOS) do
    local o=Mo.order_of(m,proto)
    order[proto]={mode=Mo.order_mode(m,proto,cfg.server_order),mode_own=o.mode=='fastest' or o.mode=='list',
      pin=type(o.pin)=='string' and o.pin or nil,ids=M.proto_ids(m,proto)}
  end
  local lines,in_line,n_lane={},{},0
  for _,c in ipairs(m.channels or {}) do
    local lane=c.role=='lane'
    local name=lane and tbl(c.targets).set or nil
    local x=name~=nil and tbl(lcfg[name]) or {}
    local foreign=x.other_country==true
    local ms,fbc={},nil
    for _,tid in ipairs(c.members or {}) do
      local t,e=tunnel(m,tid),entry(m,tid)
      local live=contains(members_eff[c.id],tid)
      local servers,other,walk,on_n,alive,cs={},{},{},0,0,nil
      if t~=nil then
        local function kept(l) local o={};for _,i in ipairs(l or {}) do if (by_id(m.servers,i) or {}).del~=true then o[#o+1]=i end end;return o end
        servers,other=kept(t.servers),kept(t.other)
        if live then walk=walk_wg(eff,st,t,now,cfg,lane,foreign) end
        for _,i in ipairs(servers) do
          local s=by_id(m.servers,i)
          if P.on(s) and s.usable then
            on_n=on_n+1
            if carr[i]~=nil or resv[i]~=nil or Ctl.warm_state(st,i,now,cfg)=='live' then alive=alive+1 end
          end
        end
        if type(t.fallback)=='table' and #t.fallback>0 then fbc=t.fallback end
        cs=t.countries
      elseif e~=nil then
        local cset=type(e.countries)=='table' and #e.countries>0 and e.countries or nil
        for _,s in ipairs(e.servers or {}) do
          if s.del~=true then
            if cset==nil or contains(cset,s.country) then servers[#servers+1]=s.id else other[#other+1]=s.id end
            if P.host_ok(e,s) then
              on_n=on_n+1
              if carr[s.id]~=nil or resv[s.id]~=nil then alive=alive+1 end
            end
          end
        end
        local o=tbl(ov[tid])
        local idx
        for i,s in ipairs(e.servers or {}) do
          if idx==nil and s.id~=nil and s.id==cur[c.id..' '..tid] then idx=i-1 end
        end
        if live then
          for _,i in ipairs(P.candidates(e,idx,type(o.soft)=='table' and {soft=o.soft} or {},now)) do
            local s=e.servers[i+1]
            if held[s.host]==nil then walk[#walk+1]=s.id end
          end
        end
        cs=cset
      end
      if t~=nil or e~=nil then
        for k,l in ipairs({servers,other}) do
          for _,i in ipairs(l) do
            in_line[i]=in_line[i] or {}
            in_line[i][#in_line[i]+1]={line=c.id,tunnel=tid,other=k==2}
          end
        end
        local sv
        if running then sv=cur[c.id..' '..tid] elseif t~=nil then sv=t.active end
        ms[#ms+1]={tunnel=tid,proto=t~=nil and 'wg' or 'ovpn',dev=(t or e).dev,server=sv,countries=cs,servers=servers,other=other,
          walk=walk,enabled_n=on_n,alive_n=alive,dormant=not live and Mo.lane_on(c)}
      end
    end
    if lane then n_lane=n_lane+1 end
    local L={line=c.id,role=c.role,set=name,name=c.label or name,enabled=Mo.lane_on(c),order=lane and n_lane or 0,active=c.active,
      ['end']='block',off=Mo.LANE_OFF,members=ms}
    if lane then
      L.fallback={on=foreign,countries=fbc,locked=x.character=='stable'}
      L.other_protocol=x.other_protocol==true
      L.reserve=c.reserve==true  -- a12-111 item 31
      L.character=x.character
    else L.primary=c.primary end
    L.hold=M.hold_line(c,st,now)
    lines[#lines+1]=L
  end
  local going=Mo.leaving(eff)
  local hosts={}
  for _,e in ipairs(I.ov_entries(m)) do
    for _,s in ipairs(I.ov_hosts(e)) do
      if s.id~=nil then
        hosts[s.id]=hosts[s.id] or {s,{}}
        local l=hosts[s.id][2]
        l[#l+1]=e.id
      end
    end
  end
  local rows,done={},{}
  for _,proto in ipairs(PROTOS) do
    local n=0
    local ids={}
    for _,i in ipairs(order[proto].ids) do ids[#ids+1]=i end
    for _,i in ipairs(stands_l) do if carr[i]~=nil and not contains(ids,i) then ids[#ids+1]=i end end
    for _,i in ipairs(stands_l) do if resv[i]~=nil and not contains(ids,i) then ids[#ids+1]=i end end
    for _,sid in ipairs(ids) do
      local s
      if proto=='wg' then s=by_id(m.servers,sid) else s=hosts[sid] and hosts[sid][1] or nil end
      if s~=nil and not done[sid] then
        done[sid]=true
        local own=P.on(s)
        local stands=carr[sid]~=nil or resv[sid]~=nil
        local usable=proto=='ovpn' or s.usable==true or s.del==true
        local lns={}
        for _,q in ipairs(in_line[sid] or {}) do
          local why
          if not own then why='off' elseif not usable then why='unusable' elseif q.other then why='country' end
          lns[#lns+1]={line=q.line,tunnel=q.tunnel,walk=why==nil,why=why}
        end
        local counts=own and usable and #lns>0
        if counts then n=n+1 end
        local paused
        if proto=='wg' then paused=st.blocked[sid] else paused=held[s.host] end
        if num(paused) and paused>now then paused=paused-now else paused=nil end
        local wm=proto=='wg' and Ctl.warm_state(st,sid,now,cfg) or nil
        local w=tbl(st.warm)
        local at
        for _,k in ipairs({'ok','fail'}) do
          local v=tbl(w[k])[sid]
          if num(v) and (at==nil or v>at) then at=v end
        end
        local lamp
        if stands and state[sid]~=nil then lamp=state[sid] elseif carr[sid]~=nil then lamp='carrier' elseif resv[sid]~=nil then lamp='reserve'
        elseif not own then lamp='off' elseif paused~=nil then lamp='pause' elseif wm=='live' then lamp='alive'
        elseif wm=='dead' then lamp='dead' else lamp='unknown' end
        local leave
        if stands then
          if s.del==true then leave='remove'
          elseif not own then leave='off'
          elseif proto=='wg' then
            for _,t in ipairs(m.tunnels or {}) do if t.active==sid and contains(going,t.id) then leave='off' end end
          else
            for _,c in ipairs(m.channels or {}) do
              for _,e in ipairs(I.ov_entries(m)) do
                if contains(c.members,e.id) and cur[c.id..' '..e.id]==sid then
                  local fine=false
                  for _,s2 in ipairs(e.servers or {}) do if s2.id==sid and P.host_ok(e,s2) then fine=true end end
                  if not fine then leave='off' end
                end
              end
            end
          end
        end
        local rk=type(rank[sid])=='table' and rank[sid] or nil
        local pg=type(ping[sid])=='table' and #ping[sid]==2 and ping[sid] or nil
        local r={id=sid,proto=proto,name=s.label or s.name,host=s.host,host_name=s.host_name,port=s.port,
          transport=proto=='wg' and 'udp' or s.proto,country=s.country,origin=(s.origin=='manual' or s.origin=='file' or s.origin=='autopool') and s.origin or 'gl',  -- a12-111 nordpool: + autopool
          enabled=own,pin=order[proto].pin==sid,usable=usable,leaving=leave,state=lamp,lines=lns,carries=carr[sid],reserves=resv[sid]}
        if s.country_by=='user' then r.country_by='user' elseif s.country~=nil then r.country_by='gl' end
        if proto=='wg' then
          r.account=s.identity;r.psk=s.psk==true
          if not usable then r.code=s.code end
        else r.profiles=hosts[sid][2] end
        if paused~=nil then r.pause_left=rnd(paused) end
        if at~=nil then r.checked_ago=math.max(0,rnd(now-at)) end
        if counts then r.n=n end
        if rk~=nil then
          r.answers,r.failures=rk[1],rk[2]
          if rk[1]~=0 then r.first_answer_s=rk[3] end
        end
        if pg~=nil then r.ping_ms,r.ping_ago=pg[1],math.max(0,rnd(now-pg[2])) end
        for k,v in pairs(LS.view_row(type(facts.loss)=='table' and facts.loss or {},s.host,now,
          type(facts.loss_bad)=='number' and facts.loss_bad or LS.SETTINGS.loss_bad,
          type(facts.loss_stale)=='number' and facts.loss_stale or LS.STALE_S)) do r[k]=v end  -- a12-112 loss (see py)
        rows[#rows+1]=r
      end
    end
  end
  local login=tbl(facts.login)
  local acct=tbl(facts.ovpn_acct)  -- a12-111 onesession (see py sess_open)
  local nd=tbl(facts.ovpn_need)
  local function need_of(tid)
    local x=nd[tid]
    if type(x)~='table' or not int(x.need) or not int(x.allowed) then return nil end
    local w={}
    for _,c in ipairs(type(x.wait)=='table' and x.wait or {}) do if type(c)=='string' then w[#w+1]=c end end
    return {need=x.need,allowed=x.allowed,wait=w}
  end
  local function sess_open(e)
    local a,n=acct[e.id],0
    for _,e2 in ipairs(I.ov_entries(m)) do
      local same
      if a~=nil then same=acct[e2.id]==a else same=e2.id==e.id end
      if same and type(ov[e2.id])=='table' and ov[e2.id].dev then n=n+1 end
    end
    return n
  end
  local own=I.own_of(m)
  local accounts,profiles,removed={},{},{}
  for _,i in ipairs(m.identities or {}) do
    local k=0
    for _,s in ipairs(m.servers or {}) do if s.identity==i.id and s.del~=true then k=k+1 end end
    accounts[#accounts+1]={id=i.id,provider=i.provider,address=i.address,servers=k}
  end
  for _,e in ipairs(I.ov_entries(m)) do
    local k,x5=0,false
    for _,s in ipairs(I.ov_hosts(e)) do if s.del~=true then k=k+1 end;if type(s.x509)=='string' then x5=true end end
    profiles[#profiles+1]={id=e.id,dev=e.dev,servers=k,login=contains(login,e.id),x509=x5,origin=e.origin=='file' and 'file' or 'gl',
      provider=O.provider_view(e,facts.ovpn_cfg,tbl(facts.ovpn_ca)[e.id]),sessions_open=sess_open(e),sessions_need=need_of(e.id)}  -- a12-111 (+ onesession)
  end
  for i,r in ipairs(tbl(own.removed)) do removed[i]={key=r.key,proto=r.proto,name=r.name,host=r.host,port=r.port} end
  return {api=1,rev=I.own_rev(m),mode=facts.mode,clock=math.floor(now*10+0.5)/10,
    limits={servers_per_wg=I.MAX_SERVERS,servers_per_ovpn=P.MAX_SERVERS,servers_total=M.TOTAL_MAX,ops=M.OPS_MAX,name=M.NAME_MAX,
      upload_bytes=M.UPLOAD_MAX,text_bytes=M.TEXT_MAX,zip_files=M.ZIP_FILES,zip_unpacked=M.ZIP_UNPACKED},
    order=order,accounts=accounts,profiles=profiles,servers=rows,lines=lines,removed=removed,
    last_edit=type(own.last)=='table' and own.last or nil,providers=M.providers_view(m,facts),  -- a12-111 item 31
    unsupported={'devices','dns_rework'}}  -- a12-111: lane_create is an operation now
end
return M
