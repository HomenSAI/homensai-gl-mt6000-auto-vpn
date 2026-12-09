-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф2: NordVPN server address proof (K13). Python twin: py/ov_proof.py (the reference; read its
-- header: name == hostname AND our key == the record's WireGuard key AND the station is IPv4 - never a name, never a
-- pool; the old address is kept for the rollback).
--   M.candidates(model) M.query_url(base,name) M.verify(server,text) M.apply(model,sid,station) M.refuse(model,sid,reason)
--   M.mark_ok(model,sid) M.revert(model,sid)
local json=require('cjson')
local codes=require('ov_codes')
local I=require('ov_import')
local Mo=require('ov_model')
local M={}
local NULL=json.null
local function C(key) return codes.code(key) end
local function by_id(items,i) for _,x in ipairs(items or {}) do if x.id==i then return x end end;return nil end
-- Codex 22.11 M3: the answer is checked with its RAW types (JSON null stays json.null, never a hole): a null record or
-- technology is refused exactly like the Python twin; every field read checks its type
-- Codex 22.11 M4: size caps (bytes in ov_main.cmd_prove, structure here) -> VPN-OWN-138
M.MAX_BYTES=262144
M.MAX_RECORDS=50
M.MAX_ITEMS=64
local function too_big(v)
  if #v>M.MAX_RECORDS then return 'records' end
  for _,x in ipairs(v) do
    if type(x)=='table' and type(x.technologies)=='table' then
      if #x.technologies>M.MAX_ITEMS then return 'technologies' end
      for _,t in ipairs(x.technologies) do
        if type(t)=='table' and type(t.metadata)=='table' and #t.metadata>M.MAX_ITEMS then return 'metadata' end
      end
    end
  end
  return nil
end

function M.name_ok(n)
  return type(n)=='string' and string.find(n,'^%l%l%d+%.nordvpn%.com$')~=nil and #n<=#'aa99999.nordvpn.com'
end

function M.candidates(model)
  local out={}
  for _,s in ipairs(model.servers or {}) do
    if s.code==C('OWN-WG-ENDPOINT-POOL') and s.proof==nil and M.name_ok(s.proposed_host) then out[#out+1]=s.id end
  end
  return out
end

function M.query_url(base,name)
  if not M.name_ok(name) then return nil end
  return base..'?filters%5Bhostname%5D='..name
end

-- stage A (lesson №4): the minimal shape of one record (see py/ov_proof.valid_record)
function M.valid_record(x)
  if type(x)~='table' then return false end
  for _,k in ipairs({'hostname','station','status'}) do
    if type(x[k])~='string' or x[k]=='' then return false end
  end
  if type(x.technologies)~='table' or (#x.technologies==0 and next(x.technologies)~=nil) then return false end
  for _,t in pairs(x.technologies) do
    if type(t)~='table' or type(t.identifier)~='string' then return false end
  end
  return true
end

function M.verify(server,text)
  local name=type(server)=='table' and server.proposed_host or nil
  local out={ok=false,code=C('OWN-PROOF-UNAVAILABLE'),station=nil,reason='answer'}
  if not M.name_ok(name) then out.code=C('OWN-PROOF-MISMATCH');out.reason='name';return out end
  local v
  if type(text)=='string' then
    local ok,x=pcall(json.decode,text)
    if ok then v=x end
  end
  if type(v)=='table' and type(v.servers)=='table' then v=v.servers end
  if type(v)~='table' or (#v==0 and next(v)~=nil) then return out end  -- an object, not a list
  local big=too_big(v)
  if big then out.code=C('OWN-API-TOO-BIG');out.reason=big;return out end
  -- stage A (lesson №4): one broken record = the whole answer is refused
  for _,x in ipairs(v) do
    if not M.valid_record(x) then out.code=C('OWN-API-BAD');out.reason='broken';return out end
  end
  local item
  for _,x in ipairs(v) do
    if string.lower(x.hostname)==name then item=x;break end
  end
  if item==nil then out.code=C('OWN-PROOF-MISMATCH');out.reason='no-name';return out end
  local station=item.station
  if I.ipv4(station)==nil then out.code=C('OWN-PROOF-MISMATCH');out.reason='station';return out end
  -- stage A (lesson №3): suitable = online + WireGuard technology online + a public key
  if item.status~='online' then out.code=C('OWN-SERVER-UNSUITABLE');out.reason='offline';return out end
  local found,wg,pubs=false,false,0
  for _,t in ipairs(item.technologies) do
    if t.identifier=='wireguard_udp' and type(t.pivot)=='table' and t.pivot.status=='online' then
      wg=true
      for _,m in ipairs(type(t.metadata)=='table' and t.metadata or {}) do
        if type(m)=='table' and m.name=='public_key' and type(m.value)=='string' and m.value~='' then
          pubs=pubs+1
          if m.value==server.pub then found=true end
        end
      end
    end
  end
  if not wg then out.code=C('OWN-SERVER-UNSUITABLE');out.reason='no-wg';return out end
  if pubs==0 then out.code=C('OWN-SERVER-UNSUITABLE');out.reason='no-key';return out end
  if not found then out.code=C('OWN-PROOF-MISMATCH');out.reason='key';return out end
  out.ok=true;out.code=C('OWN-PROOF-OK');out.station=station;out.reason=nil
  return out
end

function M.apply(model,sid,station)
  local m=Mo.deepcopy(model)
  local s=by_id(m.servers,sid)
  if s==nil then return m end
  for _,o in ipairs(m.servers) do
    if o.id~=sid and o.pub==s.pub and o.host==station and o.port==s.port then
      s.proof={name=s.proposed_host,refused='duplicate'}
      return m
    end
  end
  s.proof={name=s.proposed_host,station=station,old_host=s.host,old_code=s.code,ok=false}
  s.host=station
  s.usable=true
  s.code=nil
  return m
end

function M.refuse(model,sid,reason)
  local m=Mo.deepcopy(model)
  local s=by_id(m.servers,sid)
  if s then s.proof={name=s.proposed_host,refused=reason} end
  return m
end

function M.mark_ok(model,sid)
  local m=Mo.deepcopy(model)
  local s=by_id(m.servers,sid)
  if s and type(s.proof)=='table' and (s.proof.old_host~=nil or s.proof.keyless==true) then s.proof.ok=true end  -- a12-111: + keyless
  return m
end

-- a12-111 walkfix R3: reverted only after PROOF_FAILS failed uses outside a general outage (see py failed)
M.PROOF_FAILS=3
function M.failed(model,sid,outage)
  local s=by_id(type(model)=='table' and model.servers or {},sid)
  if s==nil or type(s.proof)~='table' or (s.proof.old_host==nil and s.proof.keyless~=true) or s.proof.ok then return model,nil end
  if outage then return model,'outage' end
  local m=Mo.deepcopy(model)
  local p=by_id(m.servers,sid).proof
  local n=((type(p.fails)=='number' and p.fails>0) and p.fails or 0)+1
  if n>=M.PROOF_FAILS then return M.revert(m,sid),'reverted' end
  p.fails=n
  return m,'counted'
end
function M.revert(model,sid)
  local m=Mo.deepcopy(model)
  local s=by_id(m.servers,sid)
  if s==nil or type(s.proof)~='table' or (s.proof.old_host==nil and s.proof.keyless~=true) then return m end
  local p=s.proof
  if p.old_host~=nil and p.old_host~=NULL then s.host=p.old_host end  -- a12-111 mt6000fit: a keyless server keeps the station
  if p.swap==true then  -- a12-111 mt6000fit F1: the pool swap - the old name and key back
    s.pub,s.name,s.proposed_host,s.host_name=p.old_pub,p.old_name,p.old_proposed,nil
  end
  s.usable=false
  s.code=p.old_code or C('OWN-WG-ENDPOINT-POOL')
  s.proof={name=p.name,refused='no-handshake',station=p.station}
  if p.keyless==true then s.proof.keyless=true end
  return m
end

-- -------------------------------------------------------------------------------------------------------------------------------
-- a12-111 mt6000fit (F1/F3, MT6000 01.12): the proof by the COUNTRY server list + the keyless hook + the tunnel made when proven (see
-- py ov_proof: the product verified the NordVPN API live 19.11 - filters[hostname] is ignored; the country id, then one list per country)
M.COUNTRY_ALIAS={uk='GB'}
M.LIST_MAX_BYTES=2097152
M.LIST_MAX_RECORDS=3000
M.MAX_COUNTRIES=4
M.MAX_WANT=40
M.EVERY_FAIL=900
M.RUN_STALE=180
M.NOVPN_GAP=180

function M.api_base(url)
  if type(url)~='string' then return nil end
  local scheme,host,rest=string.match(url,'^(https?)://([a-z0-9.-]+)(.*)$')
  if not scheme or #host>253 then return nil end
  local port,path=string.match(rest,'^:(%d+)(/.*)$')
  if not port then port,path=nil,rest end
  if port~=nil and #port>5 then return nil end
  if string.sub(path,1,1)~='/' or #path>201 or string.find(path,'^/[A-Za-z0-9/._-]*$')==nil then return nil end  -- Nano F2: a path is required (py)
  local p=port and tonumber(port) or (scheme=='https' and 443 or 80)
  local ip=I.ipv4(host)
  if p<1 or p>65535 or (scheme=='http' and ip==nil) then return nil end
  path=string.gsub(path,'/+$','')
  return {scheme=scheme,host=host,port=p,path=path,ip=ip}
end
local function origin(b)
  local dflt=b.scheme=='https' and 443 or 80
  return b.scheme..'://'..b.host..(b.port==dflt and '' or (':'..string.format('%d',b.port)))..b.path
end
function M.countries_url(b) return origin(b)..'/countries' end
function M.servers_url(b,cid,city)  -- a city (filters[country_city_id]) or a country list (see py)
  return origin(b)..'?limit=0&filters['..(city and 'country_city_id' or 'country_id')..']='..string.format('%d',cid)..
    '&filters[servers_technologies][identifier]=wireguard_udp'..
    '&fields[servers.hostname]&fields[servers.station]&fields[servers.status]&fields[servers.technologies.identifier]'..
    '&fields[servers.technologies.metadata]'
end
function M.fetch_argv(dev,url,b,ip)
  local argv={'curl','-q','-g','-sS','-4','--max-redirs','0','--connect-timeout','8','--max-time','20','--max-filesize',
    tostring(M.LIST_MAX_BYTES),'--interface','if!'..dev}
  if b.scheme=='https' then argv[#argv+1]='--proto';argv[#argv+1]='=https' end
  if ip~=nil and b.ip==nil then argv[#argv+1]='--resolve';argv[#argv+1]=b.host..':'..string.format('%d',b.port)..':'..ip end
  argv[#argv+1]=url
  return argv
end
function M.country_code(name)
  local cc=type(name)=='string' and string.match(name,'^(%l%l)%d%d?%d?%d?%d?%.nordvpn%.com$') or nil
  if not cc then return nil end
  return M.COUNTRY_ALIAS[cc] or string.upper(cc)
end
local function is_list(v) return type(v)=='table' and (#v>0 or next(v)==nil) end
local function id_ok(v) return type(v)=='number' and v==math.floor(v) and v>0 and v<100000000 end
function M.parse_countries(text)  -- -> {DE=81, ['DE/berlin']=2181458, ...} | nil (see py)
  if type(text)~='string' then return nil end
  local ok,v=pcall(json.decode,text)
  if not ok or not is_list(v) or #v>400 then return nil end
  local out,any={},false
  for _,x in ipairs(v) do
    if type(x)=='table' and id_ok(x.id) and type(x.code)=='string' and string.find(x.code,'^%a%a$') then
      local cc=string.upper(x.code)
      out[cc]=x.id;any=true
      local cities=is_list(x.cities) and x.cities or {}
      for i,c in ipairs(cities) do
        if i>400 then break end
        if type(c)=='table' and id_ok(c.id) and type(c.dns_name)=='string' and #c.dns_name>=1 and #c.dns_name<=40
            and string.find(c.dns_name,'^[a-z-]+$') then
          out[cc..'/'..c.dns_name]=c.id
        end
      end
    end
  end
  return any and out or nil
end
function M.area_of(item,cmap)
  local cc=M.country_code(item.name)
  cmap=cmap or {}
  local city,pc=nil,nil
  if type(item.host)=='string' then city,pc=string.match(item.host,'^([a-z-]+)%.(%l%l)%.wg%.nordhold%.net$') end
  if city and #city<=40 and cc~=nil and string.upper(pc)==cc and cmap[cc..'/'..city]~=nil then return cc..'/'..city end
  if cc~=nil and cmap[cc]~=nil then return cc end
  return nil
end
function M.doh_nx(body)
  if type(body)~='string' or #body>65536 then return false end
  local ok,x=pcall(json.decode,body)
  return ok and type(x)=='table' and x.Status==3
end
function M.by_station(recs,ip)
  local keys={}
  for k in pairs(recs or {}) do keys[#keys+1]=k end
  table.sort(keys)
  for _,k in ipairs(keys) do if recs[k].station==ip then return k,recs[k] end end
  return nil,nil
end
function M.apply_swap(model,sid,station,name,pub)  -- F1 RESOLVE-RULES rule 2 (see py apply_swap)
  local m=Mo.deepcopy(model)
  local s=by_id(m.servers,sid)
  if s==nil then return m end
  for _,o in ipairs(m.servers) do
    if o.id~=sid and o.pub==pub and o.host==station and o.port==s.port then
      s.proof={name=s.proposed_host,refused='duplicate'}
      return m
    end
  end
  s.proof={name=name,station=station,old_host=s.host,old_code=s.code,old_pub=s.pub,old_name=s.name,old_proposed=s.proposed_host,
    swap=true,ok=false}
  s.host,s.pub,s.name,s.proposed_host,s.host_name,s.usable=station,pub,name,name,name,true
  s.code=nil
  return m
end
function M.parse_list(text)
  local v
  if type(text)=='string' then local ok,x=pcall(json.decode,text);if ok then v=x end end
  if type(v)=='table' and type(v.servers)=='table' then v=v.servers end
  if not is_list(v) then return nil,{code=C('OWN-PROOF-UNAVAILABLE'),reason='answer'} end
  if #v>M.LIST_MAX_RECORDS then return nil,{code=C('OWN-API-TOO-BIG'),reason='records'} end
  for _,x in ipairs(v) do
    local techs=type(x)=='table' and x.technologies or nil
    if is_list(techs) then
      if #techs>M.MAX_ITEMS then return nil,{code=C('OWN-API-TOO-BIG'),reason='technologies'} end
      for _,t in ipairs(techs) do
        if type(t)=='table' and is_list(t.metadata) and #t.metadata>M.MAX_ITEMS then return nil,{code=C('OWN-API-TOO-BIG'),reason='metadata'} end
      end
    end
  end
  local out={}
  for _,x in ipairs(v) do
    if type(x)~='table' or type(x.hostname)~='string' or x.hostname=='' or type(x.station)~='string'
        or (x.status~=nil and type(x.status)~='string') then
      return nil,{code=C('OWN-API-BAD'),reason='broken'}
    end
    local techs=x.technologies
    if not is_list(techs) then return nil,{code=C('OWN-API-BAD'),reason='broken'} end
    for _,t in ipairs(techs) do
      if type(t)~='table' or type(t.identifier)~='string' then return nil,{code=C('OWN-API-BAD'),reason='broken'} end
    end
    local k=string.lower(x.hostname)
    if out[k]==nil then out[k]=x end
  end
  return out,nil
end
function M.judge(rec,name,pub)
  local out={ok=false,code=C('OWN-SERVER-UNSUITABLE'),reason='no-name'}
  if type(rec)~='table' then return out end
  local station=I.ipv4(rec.station)
  if station==nil then out.code=C('OWN-PROOF-MISMATCH');out.reason='station';return out end
  if rec.status~=nil and rec.status~='online' then out.reason='offline';return out end
  local pubs,seen,wg={},{},false
  for _,t in ipairs(rec.technologies or {}) do
    if t.identifier=='wireguard_udp' and (t.pivot==nil or (type(t.pivot)=='table' and t.pivot.status=='online')) then
      wg=true
      for _,m in ipairs(is_list(t.metadata) and t.metadata or {}) do
        if type(m)=='table' and m.name=='public_key' and I.valid_key(m.value) and not seen[m.value] then
          seen[m.value]=true;pubs[#pubs+1]=m.value
        end
      end
    end
  end
  if not wg then out.reason='no-wg';return out end
  if #pubs==0 then out.reason='no-key';return out end
  if pub~=nil and not seen[pub] then out.code=C('OWN-PROOF-MISMATCH');out.reason='key';return out end
  if pub==nil and #pubs~=1 then out.reason='keys';return out end
  out.ok=true;out.code=C('OWN-PROOF-OK');out.station=station;out.pub=pub or pubs[1];out.reason=nil
  return out
end
function M.waits(model)
  local out={}
  for _,w in ipairs(type(model)=='table' and type(model.wait)=='table' and model.wait or {}) do
    if type(w)=='table' and type(w.gl_iface)=='string' then out[#out+1]=w end
  end
  return out
end
function M.wanted(model)
  local out={}
  for _,sid in ipairs(M.candidates(model)) do
    local s=by_id(model.servers,sid) or {}
    if type(s.proposed_host)=='string' then out[#out+1]={k='pool',sid=sid,name=s.proposed_host,pub=s.pub,host=s.host} end
  end
  for _,w in ipairs(M.waits(model)) do
    for _,x in ipairs(type(w.keyless)=='table' and w.keyless or {}) do
      if type(x)=='table' and M.name_ok(x.name) and type(x.refused)~='string' then out[#out+1]={k='key',name=x.name,iface=w.gl_iface} end
    end
  end
  local cut={}
  for i=1,math.min(#out,M.MAX_WANT) do cut[i]=out[i] end
  return cut
end
function M.countries_of(items,cmap)
  local out,seen={},{}
  for _,x in ipairs(items) do
    local a=M.area_of(x,cmap)
    if a~=nil and not seen[a] and #out<M.MAX_COUNTRIES then seen[a]=true;out[#out+1]=a end
  end
  return out
end
local function wait_of(m,iface) for _,w in ipairs(M.waits(m)) do if w.gl_iface==iface then return w end end;return nil end
function M.apply_key(model,iface,name,station,pub)
  local m=Mo.deepcopy(model)
  local w=wait_of(m,iface)
  local k,ki
  for i,x in ipairs(w and type(w.keyless)=='table' and w.keyless or {}) do if type(x)=='table' and x.name==name and k==nil then k,ki=x,i end end
  if k==nil then return m,nil end
  local port=k.port or 51820  -- Nano nordkeys D-proof F1: no port in the record = NordLynx 51820 (py NORD_PORT)
  for _,s in ipairs(m.servers or {}) do
    if s.pub==pub and s.host==station and s.port==port then k.refused='duplicate';return m,nil end
  end
  local sid=I.next_id(m,'s')
  if type(m.servers)~='table' then m.servers={} end
  m.servers[#m.servers+1]={id=sid,source=k.source,name=name,host=station,port=port,pub=pub,psk=false,identity=k.identity,
    keepalive=k.keepalive,country=k.country,city=k.city,group=k.group,usable=true,provider='nordvpn',host_name=name,
    proof={name=name,station=station,old_code=C('OWN-WG-KEY-MISSING'),ok=false,keyless=true}}
  table.remove(w.keyless,ki)
  w.proven=type(w.proven)=='table' and w.proven or {}
  w.proven[#w.proven+1]=sid
  I.own_append(m,'wg',sid)
  return m,sid
end
function M.refuse_key(model,iface,name,reason)
  local m=Mo.deepcopy(model)
  local w=wait_of(m,iface)
  for _,k in ipairs(w and type(w.keyless)=='table' and w.keyless or {}) do if type(k)=='table' and k.name==name then k.refused=reason end end
  return m
end
local function home(t,s)  -- see py _home: no countries (nil / JSON null) = every country
  if type(t.countries)~='table' then return true end
  for _,c in ipairs(t.countries) do if s.country==c then return true end end
  return false
end
local function concat_l(a,b) local out={};for _,x in ipairs(a) do out[#out+1]=x end;for _,x in ipairs(b) do out[#out+1]=x end;return out end
function M.join(model)
  local m=Mo.deepcopy(model)
  local by={}
  for _,s in ipairs(m.servers or {}) do if type(s)=='table' and type(s.id)=='string' then by[s.id]=s end end
  local done,keep={},{}
  m.tunnels=m.tunnels or {}
  for _,w in ipairs(M.waits(m)) do
    local proven={}
    for _,i in ipairs(type(w.proven)=='table' and w.proven or {}) do if by[i] then proven[#proven+1]=i end end
    local t
    for _,x in ipairs(m.tunnels) do if (x.kind or 'wg')=='wg' and x.gl_iface==w.gl_iface and t==nil then t=x end end
    local wsrv=type(w.servers)=='table' and w.servers or {}
    if t==nil and w.role=='pair' then
      local ready={}
      for _,i in ipairs(concat_l(wsrv,proven)) do if by[i] and by[i].usable then ready[#ready+1]=i end end
      local pair
      for _,c in ipairs(m.channels or {}) do if c.role=='pair' and pair==nil then pair=c end end
      local nt=0
      for _,x in ipairs(m.tunnels) do if type(x)=='table' then nt=nt+1 end end
      if #ready>0 and pair~=nil and #(pair.members or {})<2 and nt<I.MAX_TUNNELS then
        local act=ready[1]
        local n,dn=0,0
        for _,x in ipairs(m.tunnels) do n=math.max(n,I.numof(x.id,'t'));dn=math.max(dn,I.numof(x.dev,I.DEV_PREFIX)) end
        local countries=nil
        if (m.country_mode or 'strict')=='strict' and by[act].country~=nil then countries={by[act].country} end
        local hl,ol,seen={},{},{}
        local cand={}
        for _,i in ipairs(wsrv) do if by[i] then cand[#cand+1]=i end end
        for _,i in ipairs(proven) do cand[#cand+1]=i end
        for _,i in ipairs(cand) do
          if not seen[i] then
            seen[i]=true
            if countries==nil or by[i].country==countries[1] then
              if #hl<I.MAX_SERVERS then hl[#hl+1]=i end
            elseif by[i].country~=nil and #ol<I.MAX_SERVERS then ol[#ol+1]=i end
          end
        end
        t={id='t'..(n+1),dev=I.DEV_PREFIX..(dn+1),kind='wg',gl_iface=w.gl_iface,identity=by[act].identity,servers=hl,active=act,
          countries=countries,cost=0}
        if #ol>0 then t.other=ol end
        m.tunnels[#m.tunnels+1]=t
        local mem={}
        for _,x in ipairs(pair.members or {}) do mem[#mem+1]=x end
        mem[#mem+1]=t.id
        pair.members=mem
        done[#done+1]={tunnel=t.id,new=1,ids=concat_l(hl,ol),other=#ol}
        w.tunnel,w.servers,w.proven=t.id,{},{}
      end
    elseif t~=nil and #proven>0 then
      local got,oth={},0
      t.servers=type(t.servers)=='table' and t.servers or {}
      for _,i in ipairs(proven) do
        local inl=false
        for _,x in ipairs(t.servers) do if x==i then inl=true end end
        for _,x in ipairs(type(t.other)=='table' and t.other or {}) do if x==i then inl=true end end
        if not inl then
          local h=home(t,by[i])
          if not h and type(t.other)~='table' then t.other={} end
          local lst=h and t.servers or t.other
          if #lst<I.MAX_SERVERS then lst[#lst+1]=i;got[#got+1]=i;if not h then oth=oth+1 end end
        end
      end
      w.proven={}
      if #got>0 then done[#done+1]={tunnel=t.id,new=0,ids=got,other=oth} end
    end
    local live=false
    for _,k in ipairs(type(w.keyless)=='table' and w.keyless or {}) do if type(k)=='table' and type(k.refused)~='string' then live=true end end
    local ws=type(w.servers)=='table' and w.servers or {}
    if live or (type(w.proven)=='table' and #w.proven>0) or (t==nil and #ws>0) then keep[#keep+1]=w end
  end
  if #keep>0 then m.wait=keep else m.wait=nil end
  return m,done
end
function M.due(st,now,every)
  st=type(st)=='table' and st or {}
  every=(type(every)=='number' and every>=600) and math.floor(every) or 21600
  local run=st.run
  if type(run)=='number' and now-run>=0 and now-run<M.RUN_STALE then return false end
  local t=st.t
  if type(t)~='number' or now<t then return true end
  local why=st.why
  local gap=(why==nil or why=='' or why=='none') and every or (why=='no-vpn' and M.NOVPN_GAP or M.EVERY_FAIL)
  return now-t>=gap
end

return M
