-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-111 nordpool: «Автопул провайдера». Python twin: py/ov_autopool.py (the reference; read its header: the areas
-- in use = the owner's NordVPN servers, the lists only through a live VPN device, the auto servers marked origin 'autopool' at the END
-- of the lists, dead / no longer offered ones leave, the golden rule and the OpenVPN logins untouched). Must answer alike.
local json=require('cjson')
local codes=require('ov_codes')
local E=require('ov_exec')
local I=require('ov_import')
local O=require('ov_ovprof')
local Pr=require('ov_proof')
local Mo=require('ov_model')
local M={}
local NULL=json.null

M.SETTINGS={autopool=1,autopool_max=10,autopool_every=86400}
M.BOUNDS={autopool={0,1},autopool_max={1,50},autopool_every={3600,604800}}
M.KEYS={'autopool','autopool_max','autopool_every'}
M.MIN,M.MAX={},{}
for k,b in pairs(M.BOUNDS) do M.MIN[k]=b[1];M.MAX[k]=b[2] end
M.FILE='autopool.json'
M.ORIGIN='autopool'
M.TECH={wg='wireguard_udp',udp='openvpn_udp',tcp='openvpn_tcp'}
M.PROTOS={'wg','udp','tcp'}
M.OV_PORT={udp=1194,tcp=443}
M.MAX_AREAS=6
M.MAX_LISTS=8
M.KICK_GAP=600
M.FAIL_GAP=900
M.NOVPN_GAP=180
M.RUN_STALE=300
M.DEAD_KEEP=86400
M.DEAD_MAX=200
M.DEAD_KEY='apdead'  -- own.apdead {proto:name: wall s} (autopool-low SL-A2, see py)
local ALIVE={alive=true,unverified=true}
local function fine(why) return why==nil or why==NULL or why=='' or why=='none' or why=='off' end
local NORD_PORT=51820

local function C(k) return codes.code(k) end
local function num(v) return type(v)=='number' and v==v end
local function int(v) return num(v) and v==math.floor(v) end
local function list(v) return type(v)=='table' and v or {} end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
local function str(v) return type(v)=='string' and v or nil end
local function name_ok(n) return Pr.name_ok(n) end

function M.cfg_of(settings)
  local s=type(settings)=='table' and settings or {}
  local out={}
  for _,k in ipairs(M.KEYS) do
    local v=s[k]
    out[k]=(int(v) and v>=M.BOUNDS[k][1] and v<=M.BOUNDS[k][2]) and v or M.SETTINGS[k]
  end
  return out
end
function M.on(settings) return M.cfg_of(settings).autopool==1 end
function M.is_auto(x) return type(x)=='table' and x.origin==M.ORIGIN end

function M.host_name(h)
  if type(h)~='table' then return nil end
  local n=str(h.name)
  if n and name_ok(string.lower(n)) then return string.lower(n) end
  local nm=I.host_place(h)
  if type(nm)=='string' and name_ok(string.lower(nm)) then return string.lower(nm) end
  return nil
end
function M.wg_name(s)
  for _,k in ipairs({'name','host_name','proposed_host'}) do
    local v=str(s[k])
    if v and name_ok(string.lower(v)) then return string.lower(v) end
  end
  return nil
end
local function city_ok(v) return type(v)=='string' and #v<=40 and string.find(v,'^[a-z-]+$')~=nil and v or nil end
local function akey(cc,city) return city and (cc..'/'..city) or cc end

local function owner_wg(model)
  local out={}
  for _,s in ipairs(list((model or {}).servers)) do
    if type(s)=='table' and not M.is_auto(s) and s.del~=true and type(s.id)=='string' and M.wg_name(s)~=nil then out[#out+1]=s end
  end
  return out
end
local function owner_ov(model)
  local out={}
  for _,e in ipairs(I.ov_entries(model)) do
    for _,h in ipairs(list(e.servers)) do
      if type(h)=='table' and not M.is_auto(h) and h.del~=true and (h.proto=='udp' or h.proto=='tcp') and M.host_name(h)~=nil then
        out[#out+1]={e,h}
      end
    end
  end
  return out
end

function M.areas(model)
  local acc,keys,wcity={},{},{}
  local function add(cc,city,p)
    local k=akey(cc,city)
    if acc[k]==nil then acc[k]={key=k,cc=cc,city=city,protos={}};keys[#keys+1]=k end
    if not contains(acc[k].protos,p) then acc[k].protos[#acc[k].protos+1]=p end
  end
  for _,s in ipairs(owner_wg(model)) do
    local cc=Pr.country_code(M.wg_name(s))
    local city=city_ok(s.city)
    if city then
      wcity[cc]=wcity[cc] or {}
      if not contains(wcity[cc],city) then wcity[cc][#wcity[cc]+1]=city end
    end
    add(cc,city,'wg')
  end
  for _,eh in ipairs(owner_ov(model)) do
    local h=eh[2]
    local cc=Pr.country_code(M.host_name(h))
    local cs=wcity[cc] or {}
    local city=city_ok(h.city) or (#cs==1 and cs[1] or nil)
    add(cc,city,h.proto)
  end
  table.sort(keys)
  local out={}
  for _,k in ipairs(keys) do
    local a=acc[k]
    local ps={}
    for _,p in ipairs(M.PROTOS) do if contains(a.protos,p) then ps[#ps+1]=p end end
    a.protos=ps
    if #out<M.MAX_AREAS then out[#out+1]=a end
  end
  return out
end

function M.lists_of(ars,cmap)
  local out={}
  cmap=type(cmap)=='table' and cmap or {}
  for _,a in ipairs(ars) do
    local ck=a.city and (a.cc..'/'..a.city) or nil
    local lid,city
    if ck~=nil and cmap[ck]~=nil then lid,city=cmap[ck],true
    elseif cmap[a.cc]~=nil then lid,city=cmap[a.cc],false end
    if lid~=nil then
      local ov={}
      for _,p in ipairs(a.protos) do if p=='udp' or p=='tcp' then ov[#ov+1]=p end end
      local wg=contains(a.protos,'wg') and {'wg'} or {}
      for _,tp in ipairs({{'wireguard_udp',wg},{#ov>0 and M.TECH[ov[1]] or nil,ov}}) do
        if #tp[2]>0 and #out<M.MAX_LISTS then out[#out+1]={area=a.key,protos=tp[2],tech=tp[1],id=lid,city=city} end
      end
    end
  end
  return out
end

function M.list_url(b,lid,city,tech)
  local u=Pr.servers_url(b,lid,city)
  local i,j=string.find(u,'identifier]=wireguard_udp',1,true)
  if i then u=string.sub(u,1,i-1)..'identifier]='..tech..string.sub(u,j+1) end
  return u..'&fields[servers.load]'
end

function M.offered(recs,proto)
  local names={}
  for k in pairs(type(recs)=='table' and recs or {}) do if type(k)=='string' then names[#names+1]=k end end
  table.sort(names)
  local out={}
  for _,name in ipairs(names) do
    local r=recs[name]
    local ok=name_ok(name) and type(r)=='table'
    if ok and r.status~=nil and r.status~='online' then ok=false end
    local st=ok and I.ipv4(r.station) or nil
    local pub=nil
    if st~=nil then
      if proto=='wg' then
        local v=Pr.judge(r,name,nil)
        if v.ok then pub=v.pub else st=nil end
      else
        local has=false
        for _,t in ipairs(list(r.technologies)) do if type(t)=='table' and t.identifier==M.TECH[proto] then has=true end end
        if not has then st=nil end
      end
    end
    if st~=nil then
      local ld=r.load
      out[#out+1]={name=name,station=st,pub=pub,load=(int(ld) and ld>=0 and ld<=100) and ld or 100}
    end
  end
  table.sort(out,function(a,b) if a.load~=b.load then return a.load<b.load end;return a.name<b.name end)
  return out
end

function M.autos(model)
  local out={}
  for _,s in ipairs(list((model or {}).servers)) do if M.is_auto(s) then out[#out+1]={'wg',s,nil} end end
  for _,e in ipairs(I.ov_entries(model)) do
    for _,h in ipairs(list(e.servers)) do if M.is_auto(h) then out[#out+1]={h.proto,h,e} end end
  end
  return out
end

function M.carried(model)
  local out={}
  for _,t in ipairs(list((model or {}).tunnels)) do if type(t)=='table' and type(t.active)=='string' then out[t.active]=true end end
  for _,e in ipairs(I.ov_entries(model)) do
    local srv=list(e.servers)
    local a=e.active
    if int(a) and a>=0 and a<#srv and type(srv[a+1])=='table' and type(srv[a+1].id)=='string' then out[srv[a+1].id]=true end
  end
  return out
end
function M.removable(model)
  local busy=M.carried(model)
  local out={}
  for _,a in ipairs(M.autos(model)) do if not busy[a[2].id] then out[#out+1]=a[2].id end end
  return out
end

function M.counts(model)
  local out,seen={},{}
  for _,a in ipairs(M.autos(model)) do
    local k=tostring(a[1])..':'..tostring(a[2].ap)
    local nm=k..'|'..tostring(a[2].name)
    if not seen[nm] then seen[nm]=true;out[k]=(out[k] or 0)+1 end
  end
  return out
end

function M.dead(model,ctl,ps)
  local warm=type(ctl)=='table' and type(ctl.warm)=='table' and ctl.warm or {}
  local fail=type(warm.fail)=='table' and warm.fail or {}
  local ok=type(warm.ok)=='table' and warm.ok or {}
  local hosts=type(ps)=='table' and type(ps.hosts)=='table' and ps.hosts or {}
  local out,seen={},{}
  for _,a in ipairs(M.autos(model)) do
    local p,x=a[1],a[2]
    local bad
    if p=='wg' then
      local f,o=x.id and fail[x.id],x.id and ok[x.id]
      bad=num(f) and not (num(o) and o>=f)
    else
      local h=type(x.host)=='string' and hosts[x.host] or nil
      bad=type(h)=='table' and (h.state=='refused' or (h.state=='dead' and int(h.dead_n) and h.dead_n>=2))
    end
    if bad and x.id~=nil and not seen[x.id] then seen[x.id]=true;out[#out+1]={p,x.id,x.name} end
  end
  return out
end

function M.remove(model,ids,busy)
  local m=Mo.deepcopy(model)
  local want={}
  for _,i in ipairs(ids or {}) do if type(i)=='string' then want[i]=true end end
  local bz={}
  for _,i in ipairs(busy or {}) do bz[i]=true end
  for _,t in ipairs(list(m.tunnels)) do if type(t)=='table' and type(t.active)=='string' then bz[t.active]=true end end
  local gone,gset,keep={},{},{}
  for _,s in ipairs(list(m.servers)) do
    if M.is_auto(s) and want[s.id] and not bz[s.id] then gone[#gone+1]=s.id;gset[s.id]=true else keep[#keep+1]=s end
  end
  if #gone>0 then
    m.servers=keep
    for _,t in ipairs(list(m.tunnels)) do
      if type(t)=='table' then
        for _,k in ipairs({'servers','other'}) do
          if type(t[k])=='table' then
            local nl={}
            for _,i in ipairs(t[k]) do if not gset[i] then nl[#nl+1]=i end end
            t[k]=nl
          end
        end
      end
    end
  end
  for _,e in ipairs(I.ov_entries(m)) do
    local srv=list(e.servers)
    local act=(int(e.active) and e.active>=0 and e.active<#srv) and e.active or nil
    local cur=act~=nil and srv[act+1] or nil
    local nl,ci={},nil
    for _,h in ipairs(srv) do
      if M.is_auto(h) and want[h.id] and not bz[h.id] and h~=cur then gone[#gone+1]=h.id;gset[h.id]=true
      else
        nl[#nl+1]=h
        if h==cur then ci=#nl-1 end
      end
    end
    if #nl~=#srv then
      e.servers=nl
      if cur~=nil then e.active=ci end
    end
  end
  if #gone>0 then
    local order=I.own_of(m).order
    for _,p in ipairs({'wg','ovpn'}) do
      local x=type(order)=='table' and order[p] or nil
      if type(x)=='table' and type(x.ids)=='table' then
        local nl={}
        for _,i in ipairs(x.ids) do if not gset[i] then nl[#nl+1]=i end end
        x.ids=nl
      end
    end
  end
  return m,gone
end

local function wg_tunnel(m,cc)
  local by={}
  for _,s in ipairs(owner_wg(m)) do by[s.id]=s end
  local idp={}
  for _,i in ipairs(list(m.identities)) do if type(i)=='table' and i.id~=nil then idp[i.id]=i.provider end end
  for _,t in ipairs(list(m.tunnels)) do
    if type(t)=='table' and (t.kind==nil or t.kind=='wg') then
      local ids={}
      for _,i in ipairs(list(t.servers)) do ids[#ids+1]=i end
      for _,i in ipairs(list(t.other)) do ids[#ids+1]=i end
      for _,i in ipairs(ids) do
        local s=by[i]
        if s~=nil and Pr.country_code(M.wg_name(s))==cc and type(s.identity)=='string' and idp[s.identity]=='nordvpn' then
          return t,s.identity
        end
      end
    end
  end
  return nil,nil
end

local function ov_entry(m,cc,proto)
  for _,eh in ipairs(owner_ov(m)) do
    local e,h=eh[1],eh[2]
    local hn=M.host_name(h)
    if h.proto==proto and Pr.country_code(hn)==cc and type(h.x509)=='string' then
      local lx=string.lower(h.x509)
      if #lx>=#hn and string.sub(lx,-#hn)==hn then
        local ps,seen={},{}
        for _,x in ipairs(list(e.servers)) do
          if type(x)=='table' and not M.is_auto(x) and x.proto==proto and int(x.port) and x.port>0 and x.port<65536
              and M.host_name(x)~=nil and not seen[x.port] then
            seen[x.port]=true;ps[#ps+1]=x.port
          end
        end
        table.sort(ps)
        if #ps==0 then ps={M.OV_PORT[proto]} end
        return e,h,ps
      end
    end
  end
  return nil,nil,nil
end

local function have_srv(m,proto,name,station,pub)
  local rm=I.removed_keys(m)
  if proto=='wg' then
    if rm[I.wg_key({pub=pub})] then return true end
    for _,s in ipairs(list(m.servers)) do
      if type(s)=='table' and (s.pub==pub or M.wg_name(s)==name) then return true end
    end
    return false
  end
  for _,e in ipairs(I.ov_entries(m)) do
    for _,h in ipairs(I.ov_hosts(e)) do
      if type(h)=='table' and h.proto==proto and (h.host==station or M.host_name(h)==name) then return true end
    end
  end
  local pre='ovpn:'..station..':'
  for k in pairs(rm) do if string.sub(k,1,#pre)==pre then return true end end
  return false
end

function M.fill(model,area,proto,offer,cap,dead_names)
  local m=Mo.deepcopy(model)
  local names,pubs={},{}
  for _,o in ipairs(offer) do names[o.name]=true;pubs[o.name]=o.pub end
  local stale={}
  for _,a in ipairs(M.autos(m)) do
    local x=a[2]
    if a[1]==proto and x.ap==area.key and (not names[x.name] or (proto=='wg' and pubs[x.name]~=x.pub)) then stale[#stale+1]=x.id end
  end
  local gone
  m,gone=M.remove(m,stale)
  local have,nh={},0
  for _,a in ipairs(M.autos(m)) do
    if a[1]==proto and a[2].ap==area.key and a[2].name~=nil and not have[a[2].name] then have[a[2].name]=true;nh=nh+1 end
  end
  local added,why={},nil
  if nh>=cap then return m,added,gone,why end
  local cc=area.cc
  dead_names=dead_names or {}
  if proto=='wg' then
    local t,iid=wg_tunnel(m,cc)
    if t==nil then return m,added,gone,'no-tunnel' end
    for _,o in ipairs(offer) do
      if nh>=cap then break end
      if not (have[o.name] or dead_names['wg:'..o.name] or have_srv(m,'wg',o.name,o.station,o.pub)) then
        local country=string.sub(o.name,1,2)
        local home=t.countries==nil or t.countries==NULL or contains(list(t.countries),country)
        local k=home and 'servers' or 'other'
        if type(t[k])~='table' then t[k]={} end
        local lst=t[k]
        if #lst>=I.MAX_SERVERS then why='full';break end
        local sid=I.next_id(m,'s')
        if type(m.servers)~='table' then m.servers={} end
        local rec={id=sid,source=M.ORIGIN,origin=M.ORIGIN,ap=area.key,name=o.name,host=o.station,port=NORD_PORT,pub=o.pub,psk=false,
          identity=iid,keepalive=25,country=country,usable=true,provider='nordvpn',host_name=o.name}
        if area.city then rec.city=area.city end
        m.servers[#m.servers+1]=rec
        lst[#lst+1]=sid
        I.own_append(m,'wg',sid)
        have[o.name]=true;nh=nh+1
        added[#added+1]=sid
      end
    end
    return m,added,gone,why
  end
  local e,sib,ports=ov_entry(m,cc,proto)
  if e==nil then return m,added,gone,'no-entry' end
  local sname=M.host_name(sib)
  for _,o in ipairs(offer) do
    if nh>=cap then break end
    if not (have[o.name] or dead_names[proto..':'..o.name] or have_srv(m,proto,o.name,o.station,nil)) then
      if #list(e.servers)+#ports>O.MAX_SERVERS then why='full';break end
      local x509=string.sub(sib.x509,1,#sib.x509-#sname)..o.name
      if type(e.servers)~='table' then e.servers={} end
      for _,port in ipairs(ports) do
        local h={id=I.next_id(m,'h'),host=o.station,port=port,proto=proto,x509=x509,name=o.name,country=string.sub(o.name,1,2),
          origin=M.ORIGIN,ap=area.key}
        if type(sib.x509_type)=='string' then h.x509_type=sib.x509_type end
        e.servers[#e.servers+1]=h
        I.own_append(m,'ovpn',h.id)
        added[#added+1]=h.id
      end
      have[o.name]=true;nh=nh+1
    end
  end
  return m,added,gone,why
end

-- a12-111 walkfix R4: an owner's NordVPN WireGuard server the fetched list does not offer: its name through the tunnel (DoH) -
-- NXDOMAIN = retired (VPN-OWN-681, out of the walk), still resolving = the mark api_missing (see py missing / judge_missing)
M.MISS_MAX=4
local function wg_key(s) return 'wg:'..akey(Pr.country_code(M.wg_name(s)),city_ok(s.city)) end
local function offers(got,k,n)
  local l=type(got)=='table' and got[k] or nil
  if type(l)~='table' then return nil end
  for _,o in ipairs(l) do if type(o)=='table' and o.name==n then return true end end
  return false
end
function M.missing(model,got)
  local out={}
  for _,s in ipairs(owner_wg(model)) do
    local pending=type(s.proof)=='table' and (s.proof.old_host~=nil or s.proof.keyless==true) and s.proof.ok~=true
    if s.usable~=false and not pending and offers(got,wg_key(s),M.wg_name(s))==false then out[#out+1]={s.id,M.wg_name(s)} end
  end
  table.sort(out,function(a,b) return a[1]<b[1] end)
  local cut={}
  for i=1,math.min(#out,M.MISS_MAX) do cut[i]=out[i] end
  return cut
end
function M.judge_missing(model,got,checks)
  local m=Mo.deepcopy(model)
  local retired,changed={},false
  local ch=type(checks)=='table' and checks or {}
  for _,s in ipairs(owner_wg(m)) do
    if s.api_missing==true and offers(got,wg_key(s),M.wg_name(s))==true then s.api_missing=nil;changed=true end
  end
  local by={}
  for _,s in ipairs(owner_wg(m)) do by[s.id]=s end
  for _,x in ipairs(M.missing(m,got)) do
    local s,v=by[x[1]],ch[x[2]]
    if s~=nil then
      if v=='nx' then
        s.usable=false;s.code=C('OWN-SERVER-RETIRED');s.api_missing=nil
        retired[#retired+1]={x[1],x[2]};changed=true
      elseif v=='live' and s.api_missing~=true then s.api_missing=true;changed=true end
    end
  end
  return m,retired,changed
end
function M.check_missing(app,dev,model,got)
  local out={}
  for _,x in ipairs(M.missing(model,got)) do
    local ip,nx=app:proof_doh(dev,x[2])
    if nx then out[x[2]]='nx' elseif ip then out[x[2]]='live' end
  end
  return out
end

function M.track(model,proto,offer)  -- owner 01.12: an address / key change of a listed server (see py track)
  local m=Mo.deepcopy(model)
  local by={}
  for _,o in ipairs(offer) do by[o.name]=o end
  local moved,rekeyed={},{}
  if proto=='wg' then
    local hosts={}
    for _,s in ipairs(list(m.servers)) do if type(s)=='table' and s.host~=nil then hosts[s.host]=true end end
    for _,s in ipairs(list(m.servers)) do
      if type(s)=='table' and s.del~=true and s.usable~=false then
        local o=by[M.wg_name(s) or '']
        if o~=nil and I.ipv4(s.host)~=nil and not (type(s.proof)=='table' and s.proof.ok==false) then
          if s.pub~=o.pub then
            if not M.is_auto(s) then
              s.usable=false;s.code=C('OWN-SERVER-KEY-CHANGED')
              rekeyed[#rekeyed+1]={s.id,o.name}
            end
          elseif s.host~=o.station and not hosts[o.station] then
            moved[#moved+1]={s.id,o.name,s.host,o.station}
            hosts[o.station]=true
            s.host=o.station
          end
        end
      end
    end
    return m,moved,rekeyed
  end
  for _,e in ipairs(I.ov_entries(m)) do
    local srv=list(e.servers)
    local taken={}
    local function tk(h,p,pr) return tostring(h)..'|'..tostring(p)..'|'..tostring(pr) end
    for _,h in ipairs(srv) do if type(h)=='table' then taken[tk(h.host,h.port,h.proto)]=true end end
    for _,h in ipairs(srv) do
      if type(h)=='table' and h.proto==proto and h.del~=true then
        local o=by[M.host_name(h) or '']
        if o~=nil and I.ipv4(h.host)~=nil and h.host~=o.station and not taken[tk(o.station,h.port,proto)] then
          moved[#moved+1]={h.id,o.name,h.host,o.station}
          taken[tk(o.station,h.port,proto)]=true
          h.host=o.station
        end
      end
    end
  end
  return m,moved,rekeyed
end

function M.owner_failed(model,ctl,since)
  local warm=type(ctl)=='table' and type(ctl.warm)=='table' and ctl.warm or {}
  local fail=type(warm.fail)=='table' and warm.fail or {}
  local ok=type(warm.ok)=='table' and warm.ok or {}
  for _,s in ipairs(owner_wg(model)) do
    local f,o=fail[s.id],ok[s.id]
    if num(f) and f>since and not (num(o) and o>=f) and I.ipv4(s.host)~=nil then return true end
  end
  return false
end

function M.orphans(model,ars)
  local use={}
  for _,a in ipairs(ars) do for _,p in ipairs(a.protos) do use[p..':'..a.key]=true end end
  local out={}
  for _,a in ipairs(M.autos(model)) do
    if not use[tostring(a[1])..':'..tostring(a[2].ap)] then out[#out+1]=a[2].id end
  end
  return out
end

function M.dead_mem(st,now,model,wall)
  local d=type(st)=='table' and type(st.dead)=='table' and st.dead or {}
  local out={}
  for k,v in pairs(d) do if type(k)=='string' and num(v) and now-v>=0 and now-v<M.DEAD_KEEP then out[k]=v end end
  local pd=(type(model)=='table' and num(wall)) and I.own_of(model)[M.DEAD_KEY] or nil
  if type(pd)=='table' then
    for k,v in pairs(pd) do
      if type(k)=='string' and out[k]==nil and num(v) and wall-v>=0 and wall-v<M.DEAD_KEEP then out[k]=now-(wall-v) end
    end
  end
  return out
end

function M.dead_keep(model,dm,now,wall)
  local o=type(model)=='table' and model.own or nil
  if type(o)~='table' or not num(wall) then return end
  local pd,n={},0
  for k,v in pairs(dm or {}) do if type(k)=='string' and num(v) then pd[k]=math.floor(wall-(now-v));n=n+1 end end
  if n>0 then o[M.DEAD_KEY]=pd else o[M.DEAD_KEY]=nil end
end

function M.over(model,cap,ctl,ps,got)
  local warm=type(ctl)=='table' and type(ctl.warm)=='table' and ctl.warm or {}
  local ok=type(warm.ok)=='table' and warm.ok or {}
  local hosts=type(ps)=='table' and type(ps.hosts)=='table' and ps.hosts or {}
  local busy=M.carried(model)
  local groups,gkeys={},{}
  for pos,a in ipairs(M.autos(model)) do
    local p,x=a[1],a[2]
    local k=tostring(p)..':'..tostring(x.ap)
    local nm=type(x.name)=='string' and x.name or '#'..tostring(x.id)
    if groups[k]==nil then groups[k]={list={},by={}};gkeys[#gkeys+1]=k end
    local g=groups[k]
    local r=g.by[nm]
    if r==nil then r={ids={},pos=pos,busy=false,good=-1,name=nm};g.by[nm]=r;g.list[#g.list+1]=r end
    r.ids[#r.ids+1]=x.id
    if x.id~=nil and busy[x.id] then r.busy=true end
    local v
    if p=='wg' then v=x.id~=nil and ok[x.id] or nil
    else
      local h=type(x.host)=='string' and hosts[x.host] or nil
      v=(type(h)=='table' and ALIVE[h.state]) and h.at or nil
    end
    if num(v) and v>r.good then r.good=v end
  end
  table.sort(gkeys)
  local out={}
  for _,k in ipairs(gkeys) do
    local rs=groups[k].list
    if #rs>cap then
      local load={}
      for _,o in ipairs(list(type(got)=='table' and got[k] or nil)) do
        if type(o)=='table' and type(o.name)=='string' and int(o.load) then load[o.name]=o.load end
      end
      table.sort(rs,function(a,b)
        local ba,bb=a.busy and 0 or 1,b.busy and 0 or 1
        if ba~=bb then return ba<bb end
        if a.good~=b.good then return a.good>b.good end
        local la,lb=load[a.name] or 100,load[b.name] or 100
        if la~=lb then return la<lb end
        return a.pos<b.pos
      end)
      for i=cap+1,#rs do
        if not rs[i].busy then for _,id in ipairs(rs[i].ids) do if type(id)=='string' then out[#out+1]=id end end end
      end
    end
  end
  return out
end

function M.due(st,now,settings,model,ctl,ps)
  st=type(st)=='table' and st or {}
  if num(st.run) and now-st.run>=0 and now-st.run<M.RUN_STALE then return nil end
  local cfg=M.cfg_of(settings)
  if cfg.autopool~=1 then return #M.removable(model)>0 and 'off' or nil end
  if #M.areas(model)==0 and #M.autos(model)==0 then return nil end
  local t=st.t
  if not num(t) or now<t then return 'run' end
  local why=st.why
  local gap
  if fine(why) then gap=cfg.autopool_every
  elseif why=='no-vpn' then gap=M.NOVPN_GAP else gap=M.FAIL_GAP end
  if now-t>=gap then return 'run' end
  if not fine(why) then return nil end  -- autopool-low SL-F2: a failing run is retried only after its gap (15 min), no 10 min kicks
  if #M.over(model,cfg.autopool_max,ctl,ps)>0 then return 'run' end  -- autopool-low SL-G: a lowered cap trims at once
  if now-t>=M.KICK_GAP and (#M.dead(model,ctl,ps)>0 or M.owner_failed(model,ctl,t)) then return 'run' end
  if now-t>=M.KICK_GAP and #M.autos(model)==0 and type(st.n)=='table' then  -- the copy was replaced from GL (see py)
    for _,v in pairs(st.n) do if int(v) and v>0 then return 'run' end end
  end
  return nil
end

function M.view(st,model,settings,now)
  st=type(st)=='table' and st or {}
  local cfg=M.cfg_of(settings)
  local n=M.counts(model)
  local total=0
  for _,v in pairs(n) do total=total+v end
  local t=st.t
  return {on=cfg.autopool,n_by_proto_city=n,total=total,
    last_refresh_ago=(num(t) and now>=t) and math.max(0,math.floor(now-t)) or NULL,
    last_error_code=type(st.code)=='string' and st.code or NULL,why=type(st.why)=='string' and st.why or NULL,
    max=cfg.autopool_max,every=cfg.autopool_every}
end

-- the daemon side (see py) ----------------------------------------------------------------------------------------------------------
function M.state(app)
  local x=E.read_json(app:r(M.FILE))
  return type(x)=='table' and x or {}
end
local function copyt(t) local o={};for k,v in pairs(t or {}) do o[k]=v end;return o end
local function note(app,st,now,why,code,extra)
  local s=copyt(st)
  s.run=nil
  s.v,s.t,s.why,s.code=1,now,why or '',code
  for k,v in pairs(extra or {}) do s[k]=v end
  E.write_json(app:r(M.FILE),s,false)
  return s
end
local function facts(app)
  local ctl=E.read_json(app:r('ctl.json'))
  local ps=E.read_json(app:r('ovprobe.json'))
  return type(ctl)=='table' and ctl or {},type(ps)=='table' and ps or {}
end

function M.tick(app)
  local ok,res=pcall(function()
    local now=app.ctx:clock()
    if app.autopool_next~=nil and now<app.autopool_next then return false end
    app.autopool_next=now+60
    if app:mode()~='on' then return false end
    local model=app:model()
    if model==nil then return false end
    local st=M.state(app)
    local ctl,ps=facts(app)
    if M.due(st,now,app.settings,model,ctl,ps)==nil then return false end
    local s2=copyt(st);s2.run=now
    E.write_json(app:r(M.FILE),s2,false)
    return app:autopool_spawn()
  end)
  return ok and res or false
end

function M.fetch(app,dev,ars)
  local b=Pr.api_base(app.settings.proof_url)
  if b==nil then return 'answer',{} end
  local ip=nil
  if b.ip==nil then
    ip=app:proof_doh(dev,b.host)
    if ip==nil then return 'dns',{} end
  end
  local cache=E.read_json(app:r('proof-countries.json'))
  local cmap=type(cache)=='table' and type(cache.map)=='table' and next(cache.map)~=nil and cache.map or nil
  if not cmap then
    local rc,out=app.ctx:run(Pr.fetch_argv(dev,Pr.countries_url(b),b,ip),nil,Pr.LIST_MAX_BYTES,25)
    cmap=rc==0 and Pr.parse_countries(out) or nil
    if not cmap then return (rc~=0 and 'net' or 'answer'),{} end
    E.write_json(app:r('proof-countries.json'),{map=cmap},false)
  end
  local got,why,n={},nil,0
  for _,ls in ipairs(M.lists_of(ars,cmap)) do
    local rc,out=app.ctx:run(Pr.fetch_argv(dev,M.list_url(b,ls.id,ls.city,ls.tech),b,ip),nil,Pr.LIST_MAX_BYTES,25)
    if rc~=0 or #(out or '')>Pr.LIST_MAX_BYTES then why=why or 'net'
    else
      local recs=Pr.parse_list(out)
      if recs==nil then why=why or 'answer'
      else
        for _,p in ipairs(ls.protos) do got[p..':'..ls.area]=M.offered(recs,p);n=n+1 end
      end
    end
  end
  return why,got,n
end

function M.commit(app,got,now,st,checks)
  local model=app:model()
  if model==nil then return app:say(C('OWN-UCI-UNREADABLE')),{} end
  model=I.upgrade(model)
  local cfg=M.cfg_of(app.settings)
  local ctl,ps=facts(app)
  local wall=app.ctx:wall()
  local dm=M.dead_mem(st,now,model,wall)
  local ars=M.areas(model)
  local dd=M.dead(model,ctl,ps)
  local ids={}
  for _,d in ipairs(dd) do ids[#ids+1]=d[2] end
  local gone_dead,gone_orph
  model,gone_dead=M.remove(model,ids)
  for _,d in ipairs(dd) do if contains(gone_dead,d[2]) and type(d[3])=='string' then dm[d[1]..':'..d[3]]=now end end
  model,gone_orph=M.remove(model,M.orphans(model,ars))
  local gone_cap
  model,gone_cap=M.remove(model,M.over(model,cfg.autopool_max,ctl,ps,got))  -- autopool-low SL-G
  local added,gone_list,full,moved,rekeyed=0,0,{},{},{}
  for _,a in ipairs(ars) do
    for _,p in ipairs(a.protos) do
      local k=p..':'..a.key
      if got[k]~=nil then
        local ad,gn,why,mv,rk
        model,mv,rk=M.track(model,p,got[k])
        for _,x in ipairs(mv) do moved[#moved+1]=x end
        for _,x in ipairs(rk) do rekeyed[#rekeyed+1]=x end
        model,ad,gn,why=M.fill(model,a,p,got[k],cfg.autopool_max,dm)
        added=added+#ad;gone_list=gone_list+#gn
        if why~=nil then full[#full+1]=k..'='..why end
      end
    end
  end
  local retired,mchg
  model,retired,mchg=M.judge_missing(model,got,checks)  -- walkfix R4
  local dk={}
  for k in pairs(dm) do dk[#dk+1]=k end
  if #dk>M.DEAD_MAX then
    table.sort(dk,function(a,b) if dm[a]~=dm[b] then return dm[a]>dm[b] end;return a<b end)
    local d2={}
    for i=1,M.DEAD_MAX do d2[dk[i]]=dm[dk[i]] end
    dm=d2
  end
  local code=C('OWN-PLAN-NOOP')
  for _,x in ipairs(retired) do code=app:say(C('OWN-SERVER-RETIRED'),{{'server',x[1]},{'name',x[2]},{'reason','nxdomain'},{'via','autopool'}}) end
  for _,x in ipairs(moved) do code=app:say(C('OWN-SERVER-MOVED'),{{'server',x[1]},{'name',x[2]},{'old',x[3]},{'new',x[4]}}) end
  for _,x in ipairs(rekeyed) do code=app:say(C('OWN-SERVER-KEY-CHANGED'),{{'server',x[1]},{'name',x[2]},{'reason','key'}}) end
  local n=M.counts(model)
  local big=added>0 or #gone_dead>0 or #gone_orph>0 or gone_list>0 or #gone_cap>0
  local rm=#gone_dead+#gone_orph+gone_list+#gone_cap
  if (#moved>0 or #rekeyed>0 or mchg) and not big then
    if type(model.own)=='table' then model.own.rev=I.own_rev(model)+1 end
    M.dead_keep(model,dm,now,wall)
    app:save_model(model)
  end
  if big then
    if type(model.own)=='table' then model.own.rev=I.own_rev(model)+1 end
    M.dead_keep(model,dm,now,wall)  -- SL-A2: the dead memory rides on this write
    app:save_model(model)
    local ks,total={},0
    for k,v in pairs(n) do ks[#ks+1]=k;total=total+v end
    table.sort(ks)
    local parts={}
    for _,k in ipairs(ks) do parts[#parts+1]=k..'='..string.format('%d',n[k]) end
    local sk=string.sub(table.concat(full,','),1,120)
    local fl={{'reason',string.format('+%d -%d',added,rm)},{'added',added},{'dead',#gone_dead},{'gone',gone_list},{'unused',#gone_orph}}
    if #gone_cap>0 then fl[#fl+1]={'trimmed',#gone_cap} end
    fl[#fl+1]={'total',total};fl[#fl+1]={'areas',string.sub(table.concat(parts,','),1,200)};fl[#fl+1]={'skipped',sk~='' and sk or nil}
    code=app:say(C('OWN-AUTOPOOL-CHANGED'),fl)
  end
  return code,{dead=dm,n=n,added=added,removed=rm}
end

-- autopool-low SL-F2/G: no list fetched -> only the local part under the lock (see py _local) -> st fields | {} (lock busy)
local function local_part(app,now,st,bg)
  if bg and not app:lock(15) then return {} end
  local ok,code,extra=pcall(M.commit,app,{},now,st,{})
  if bg then app:unlock() end
  if not ok then error(code,0) end
  return extra or {}
end
local function local_due(app,model,dead_too)
  local ctl,ps=facts(app)
  return (dead_too and #M.dead(model,ctl,ps)>0) or #M.over(model,M.cfg_of(app.settings).autopool_max,ctl,ps)>0
end

function M.run(app,bg)
  local now=app.ctx:clock()
  local st=M.state(app)
  local model=app:model()
  if model==nil then note(app,st,now,'model',C('OWN-UCI-UNREADABLE'));return app:say(C('OWN-UCI-UNREADABLE')) end
  if not M.on(app.settings) then
    if #M.removable(model)==0 then note(app,st,now,'off',nil,{n=M.counts(model)});return C('OWN-PLAN-NOOP') end
    if bg and not app:lock(15) then note(app,st,now,'busy',C('OWN-GATE-BUSY'));return app:say(C('OWN-GATE-BUSY'),{{'lock','autopool'}}) end
    local ok,code,m2=pcall(function()
      local m=app:model()
      local ids={}
      for _,a in ipairs(M.autos(m)) do ids[#ids+1]=a[2].id end
      local mm,gone=M.remove(I.upgrade(m),ids)
      if #gone>0 then
        if type(mm.own)=='table' then mm.own.rev=I.own_rev(mm)+1 end
        app:save_model(mm)
      end
      if #gone==0 then return C('OWN-PLAN-NOOP'),mm end
      return app:say(C('OWN-AUTOPOOL-OFF'),{{'removed',#gone},{'left',#M.autos(mm)}}),mm
    end)
    if bg then app:unlock() end
    if not ok then error(code,0) end
    note(app,st,now,'off',nil,{n=M.counts(m2)})
    return code
  end
  local ars=M.areas(model)
  if #ars==0 and #M.autos(model)==0 then note(app,st,now,'none');return app:say(C('OWN-PLAN-NOOP'),{{'autopool','none'}}) end
  local _,dev=app:news_carrier()
  if dev==nil then
    local again=bg and st.why=='no-vpn'
    local extra=local_due(app,model,false) and local_part(app,now,st,bg) or {}  -- SL-G: the cap needs no network
    note(app,st,now,'no-vpn',C('OWN-AUTOPOOL-FAIL'),extra)
    if again then return C('OWN-AUTOPOOL-FAIL') end
    return app:say(C('OWN-AUTOPOOL-FAIL'),{{'reason','no-vpn'},{'mode',app:mode()},{'areas',#ars}})
  end
  local ok,why,got,n=pcall(M.fetch,app,dev,ars)
  if not ok then why,got,n='net',{},0 end
  if why~=nil and (n or 0)==0 then
    local again=bg and st.why==why
    local extra=local_due(app,model,true) and local_part(app,now,st,bg) or {}  -- SL-F2: dead ones leave the walk at once
    note(app,st,now,why,C('OWN-AUTOPOOL-FAIL'),extra)
    if again then return C('OWN-AUTOPOOL-FAIL') end
    return app:say(C('OWN-AUTOPOOL-FAIL'),{{'reason',why},{'via',dev},{'areas',#ars}})
  end
  local okc,checks=pcall(M.check_missing,app,dev,model,got)  -- walkfix R4 (see py)
  if not okc then checks={} end
  if bg and not app:lock(15) then note(app,st,now,'busy',C('OWN-GATE-BUSY'));return app:say(C('OWN-GATE-BUSY'),{{'lock','autopool'}}) end
  local ok2,code,extra=pcall(M.commit,app,got,now,st,checks)
  if bg then app:unlock() end
  if not ok2 then note(app,st,now,'error',C('OWN-AUTOPOOL-FAIL'));error(code,0) end
  note(app,st,now,why,why and C('OWN-AUTOPOOL-FAIL') or nil,extra)
  return code
end

function M.status(app,st,model)
  local ok,v=pcall(function()
    local mdl=type(model)=='table' and model or (app:model() or {})
    return M.view(M.state(app),mdl,app.settings,app.ctx:clock())
  end)
  st.autopool=ok and v or NULL
  if type(st.settings)=='table' then
    local c=M.cfg_of(app.settings)
    for _,k in ipairs(M.KEYS) do st.settings[k]=c[k] end
  end
end

return M
