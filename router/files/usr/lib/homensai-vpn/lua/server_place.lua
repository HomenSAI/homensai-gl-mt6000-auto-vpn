-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- server_place.lua: where a VPN server is - country (city when the provider encodes it) and its real IP address
-- (owner standard 09.11.2026, docs/architecture/SERVER-DISPLAY-2026-11-09.ru.md). Lua twin of server_place.py: the
-- same rules, order, cache text and line text (shared cases router/tests/server_place_cases.json, Lua = Python).
-- Sources, strongest first: the provider's host name (pattern table, from_host), GL's `location` text
-- (from_location), the registration country of the IP from the official regional registries (RDAP over HTTPS, owner
-- switch server_country_lookup, default on; shown "by registry"). The IP comes from the router's resolver
-- (nixio.getaddrinfo: the libc path the measurement's ping and connect use). Runs in the server_pick job child only.
local canon=require('canon')
local NULL=canon.null

local M={}
M.PLACES='/usr/lib/homensai-vpn/places.json'
M.CACHE='/etc/homensai-vpn/server-place.json'
M.SCHEMA=1
M.TTL=30*86400;M.FAIL_TTL=6*3600;M.CACHE_MAX=128
M.LOOKUPS_PER_ROUND=3;M.LOOKUPS_PER_HOUR=12
M.RESOLVE_MAX=32;M.RESOLVE_SECONDS=20;M.RDAP_SECONDS=25;M.CURL_SECONDS=12
M.RDAP_START='https://rdap.db.ripe.net/ip/'
M.RDAP_HOSTS={['rdap.db.ripe.net']=true,['rdap.arin.net']=true,['rdap.apnic.net']=true,['rdap.lacnic.net']=true,
  ['rdap.afrinic.net']=true,['rdap.registro.br']=true}
M.RDAP_REDIRECTS=2
M.MAX_BODY=262144
M.SOURCES={host=true,provider=true,rdap=true}
M.FIELDS={'endpoint_ip','endpoint_more','country','city','place'}

local function none(v) return v==nil or v==NULL end
local function n0(v) if v==nil then return NULL end;return v end
local function str(v) return type(v)=='string' end
local function letters(s,n) return str(s) and #s==n and string.find(s,'^[a-z]+$')~=nil end
local function digits(s) return str(s) and string.find(s,'^[0-9]+$')~=nil end
local function lower_only(s) return str(s) and string.find(s,'^[a-z]+$')~=nil end
local function int(v) return type(v)=='number' and v==math.floor(v) end
local function stamp(v) return int(v) and v>=0 and v<=2147483647 end
local function is_dict(v) return canon.is_object(v) end
local function is_list(v) return canon.is_array(v) end
local function sorted_keys(t) local out={};for k in pairs(t) do out[#out+1]=k end;table.sort(out);return out end
-- Python str.split(sep) for a one-byte separator: empty parts kept
local function split(s,sep)
  local out,start={},1
  while true do
    local at=string.find(s,sep,start,true)
    if not at then out[#out+1]=string.sub(s,start);return out end
    out[#out+1]=string.sub(s,start,at-1);start=at+1
  end
end
local function join(list,from,to) local out={};for i=from,to do out[#out+1]=list[i] end;return table.concat(out) end
local function ends(s,suffix) return #s>=#suffix and string.sub(s,-#suffix)==suffix end
local function starts(s,prefix) return string.sub(s,1,#prefix)==prefix end

-- ASCII letters and digits only, lower case: the matching key of a name (string.lower lowers A-Z only)
function M.word(text) if not str(text) then return '' end;return (string.gsub(string.lower(text),'[^a-z0-9]','')) end

function M.ipv4(text)
  if not str(text) or #text>15 then return nil end
  local parts=split(text,'.')
  if #parts~=4 then return nil end
  for _,p in ipairs(parts) do
    if not digits(p) or #p>3 or (#p>1 and string.sub(p,1,1)=='0') or tonumber(p)>255 then return nil end
  end
  return text
end
function M.ipv6(text)
  if not str(text) or #text<2 or #text>39 then return nil end
  local low=string.lower(text)
  if not string.find(low,'^[0-9a-f:]+$') or select(2,string.gsub(low,':',''))<2 or string.find(low,':::',1,true) then return nil end
  return low
end
function M.address(text) return M.ipv4(text) or M.ipv6(text) end

function M.public(ip)
  if M.ipv4(ip) then
    local p=split(ip,'.');local a,b=tonumber(p[1]),tonumber(p[2])
    return not (a==0 or a==10 or a==127 or a>=224 or (a==169 and b==254) or (a==172 and b>=16 and b<=31) or (a==192 and b==168)
      or (a==100 and b>=64 and b<=127))
  end
  local low=M.ipv6(ip)
  if not low then return false end
  for _,pre in ipairs({'fc','fd','fe8','fe9','fea','feb','ff'}) do if starts(low,pre) then return false end end
  return low~='::' and low~='::1'
end

------------------------------------------------------------------------------------------------------
-- the one text source of names: places.json
------------------------------------------------------------------------------------------------------
function M.load_places(text)
  if not str(text) then return nil end
  local ok,data=pcall(canon.decode,text)
  if not ok or not is_dict(data) or data.schema~=1 then return nil end
  local countries,cities=data.countries,data.cities
  if not is_dict(countries) or not is_dict(cities) then return nil end
  for k,v in pairs(countries) do
    if not letters(k,2) or not is_list(v) or #v~=2 or not (str(v[1]) and v[1]~='' and str(v[2]) and v[2]~='') then return nil end
  end
  for k,v in pairs(cities) do
    if not letters(k,3) or not is_list(v) or #v~=3 or not str(v[1]) or countries[v[1]]==nil then return nil end
  end
  local ca,ci=data.country_aliases,data.city_aliases
  if none(ca) then ca=canon.object() end;if none(ci) then ci=canon.object() end
  if not is_dict(ca) or not is_dict(ci) then return nil end
  local out={countries=countries,cities=cities,country_aliases={},city_aliases={},words={},city_words={}}
  for _,k in ipairs(sorted_keys(countries)) do local w=M.word(countries[k][1]);if out.words[w]==nil then out.words[w]=k end end
  for _,k in ipairs(sorted_keys(ca)) do if str(ca[k]) and countries[ca[k]]~=nil then out.words[k]=ca[k];out.country_aliases[k]=ca[k] end end
  for _,k in ipairs(sorted_keys(cities)) do local w=M.word(cities[k][2]);if out.city_words[w]==nil then out.city_words[w]=k end end
  for _,k in ipairs(sorted_keys(ci)) do if str(ci[k]) and cities[ci[k]]~=nil then out.city_words[k]=ci[k];out.city_aliases[k]=ci[k] end end
  return out
end

function M.country(places,code)
  if not places or not str(code) then return nil end
  code=string.lower(code)
  if letters(code,2) and places.countries[code]~=nil then return code end
  return places.country_aliases[code]
end

function M.country_word(places,text)
  local w=M.word(text)
  if not places or w=='' then return nil end
  if #w==2 then return M.country(places,w) end
  return places.words[w] or places.country_aliases[w]
end

function M.city(places,code,cc)
  if not places or not str(code) or code=='' then return nil end
  local w=M.word(code)
  local cid
  if places.cities[w]~=nil then cid=w else cid=places.city_aliases[w] or places.city_words[w] end
  if cid==nil or (cc~=nil and places.cities[cid][1]~=cc) then return nil end
  return cid
end

local function make(cc,cid) if cc then return {country=cc,city=cid} end;return nil end

------------------------------------------------------------------------------------------------------
-- 1. the provider's host name (server_place.py from_host: the same table and order)
------------------------------------------------------------------------------------------------------
function M.from_host(places,host)
  if not places or not str(host) or #host>253 or M.address(host) then return nil end
  local h=string.lower(host)
  if ends(h,'.') then h=string.sub(h,1,-2) end
  if h=='' or not string.find(h,'^[a-z0-9.%-]+$') then return nil end
  local labels=split(h,'.');local first=labels[1]
  local dom=table.concat(labels,'.',2)
  local parts=split(first,'-')
  local function cc(x) if letters(x,2) then return M.country(places,x) end;return nil end
  local function head2(s) return #s>2 and letters(string.sub(s,1,2),2) and digits(string.sub(s,3)) end
  if dom=='nordvpn.com' then
    if #parts==2 and letters(parts[1],2) and head2(parts[2]) then return make(cc(string.sub(parts[2],1,2))) end
    if #parts==1 and head2(first) then return make(cc(string.sub(first,1,2))) end
    return nil
  end
  if dom=='prod.surfshark.com' then
    if #parts>=2 and letters(parts[1],2) and letters(parts[2],3) then local c=cc(parts[1]);return make(c,M.city(places,parts[2],c)) end
    return nil
  end
  if dom=='protonvpn.net' or dom=='protonvpn.com' then
    if #parts==3 and parts[1]=='node' and letters(parts[2],2) and digits(parts[3]) then return make(cc(parts[2])) end
    if #parts==3 and (parts[1]=='ch' or parts[1]=='is' or parts[1]=='se') and letters(parts[2],2) and digits(parts[3]) then return make(cc(parts[2])) end
    if #parts==3 and letters(parts[1],2) and letters(parts[2],2) and digits(parts[3]) then return make(cc(parts[1])) end
    if #parts==2 and letters(parts[1],2) and digits(parts[2]) then return make(cc(parts[1])) end
    return nil
  end
  if dom=='relays.mullvad.net' or dom=='mullvad.net' or dom=='' then
    local kind=#parts>=4 and table.concat(parts,'-',3,#parts-1) or nil
    if (kind=='wg' or kind=='ovpn' or kind=='br' or kind=='wg-socks5') and letters(parts[1],2) and letters(parts[2],3) and digits(parts[#parts]) then
      local c=cc(parts[1]);return make(c,M.city(places,parts[2],c))
    end
    return nil
  end
  if dom=='privacy.network' then
    local sep=string.sub(first,3,3)
    if #first>3 and letters(string.sub(first,1,2),2) and (sep=='-' or sep=='_') then
      local c=cc(string.sub(first,1,2));return make(c,M.city(places,string.sub(first,4),c))
    end
    return nil
  end
  if dom=='expressnetw.com' or dom=='expressprovider.com' then
    local name=ends(first,'-ca-version-2') and string.sub(first,1,#first-#'-ca-version-2') or first
    local tokens={};for _,x in ipairs(split(name,'-')) do if x~='' and not digits(x) then tokens[#tokens+1]=x end end
    for _,k in ipairs({3,2,1}) do
      if #tokens>=k then
        local c=M.country_word(places,join(tokens,1,k))
        if c then return make(c,#tokens>k and M.city(places,join(tokens,k+1,#tokens),c) or nil) end
      end
    end
    return nil
  end
  if dom=='cg-dialup.net' then
    if #parts==3 and digits(parts[1]) and digits(parts[2]) and letters(parts[3],2) then return make(cc(parts[3])) end
    return nil
  end
  if dom=='gw.ivpn.net' or dom=='wg.ivpn.net' then
    if #parts==1 and head2(first) then return make(cc(string.sub(first,1,2))) end
    if #parts==2 and letters(parts[1],2) and head2(parts[2]) then return make(cc(parts[1])) end
    return nil
  end
  if dom=='whiskergalaxy.com' or dom=='windscribe.com' then
    if #parts>=2 and letters(parts[1],2) and (digits(parts[2]) or (#parts>=3 and lower_only(parts[2]) and digits(parts[3]))) then return make(cc(parts[1])) end
    return nil
  end
  if dom=='ptoserver.com' or dom=='pointtoserver.com' then
    if #parts>=2 and head2(parts[1]) then return make(cc(string.sub(parts[1],1,2))) end
    return nil
  end
  if dom=='ipvanish.com' then
    if #parts==2 and letters(parts[1],3) and #parts[2]>1 and letters(string.sub(parts[2],1,1),1) and digits(string.sub(parts[2],2)) then
      local cid=M.city(places,parts[1])
      if cid then return make(places.cities[cid][1],cid) end
    end
    return nil
  end
  if dom=='hideservers.net' then if letters(first,2) then return make(cc(first)) end;return nil end
  return nil
end

------------------------------------------------------------------------------------------------------
-- 2. GL's own location text
------------------------------------------------------------------------------------------------------
function M.from_location(places,text)
  if not places or not str(text) or #text>64 then return nil end
  local raw=string.gsub(string.lower(text),'[^a-z0-9]',' ')
  local tokens={};for x in string.gmatch(raw,'[^ ]+') do tokens[#tokens+1]=x end
  if #tokens==1 and letters(tokens[1],2) then return make(M.country(places,tokens[1])) end
  local found=nil
  for _,n in ipairs({6,5,4,3,2,1}) do
    for i=1,#tokens-n+1 do
      local joined=join(tokens,i,i+n-1)
      if #joined>=3 then
        local c=places.words[joined] or places.country_aliases[joined]
        if c then found={c,i,i+n};break end
      end
    end
    if found then break end
  end
  local cid=nil
  for _,n in ipairs({3,2,1}) do
    for i=1,#tokens-n+1 do
      if not (found and found[2]<i+n and i<found[3]) then
        local joined=join(tokens,i,i+n-1)
        local c=#joined>=4 and (places.city_words[joined] or places.city_aliases[joined]) or nil
        if c and (found==nil or places.cities[c][1]==found[1]) then cid=c;break end
      end
    end
    if cid then break end
  end
  if found then return make(found[1],cid) end
  if cid then return make(places.cities[cid][1],cid) end
  return nil
end

function M.place(places,host,location)
  local p=M.from_host(places,host)
  if p then return {country=p.country,city=p.city,place='host'} end
  p=M.from_location(places,location)
  if p then return {country=p.country,city=p.city,place='provider'} end
  return {}
end

------------------------------------------------------------------------------------------------------
-- 3. the registries (RDAP)
------------------------------------------------------------------------------------------------------
function M.rdap_argv(url)
  return {'curl','-q','-s','--proto','=https','--max-redirs','0','--connect-timeout','4','-m','8','--max-filesize','262144',
    '-H','Accept: application/rdap+json','-w','\\n%{http_code} %{redirect_url}',url}
end

function M.rdap_reply(text)
  if not str(text) or #text>M.MAX_BODY+600 then return nil end
  local body,tail=string.match(text,'^(.*)\n([^\n]*)$')
  if not body then return nil end
  local status,location=string.match(tail,'^([^ ]*) ?(.*)$')
  if not digits(status) or #status~=3 then return nil end
  return {status=tonumber(status),location=location~='' and location or nil,body=body}
end

function M.rdap_next(location,ip)
  if not str(location) or #location>300 or not starts(location,'https://') then return nil end
  local rest=string.sub(location,9)
  local slash=string.find(rest,'/',1,true)
  if not slash or slash<=1 then return nil end
  local host,path=string.lower(string.sub(rest,1,slash-1)),string.sub(rest,slash)
  if not M.RDAP_HOSTS[host] or not ends(path,'/ip/'..ip) or not string.find(path,'^[a-z0-9/.:%-]+$') then return nil end
  return location
end

local function adr_country(places,item)
  if not is_list(item) or #item<4 or item[1]~='adr' then return nil end
  local params=is_dict(item[2]) and item[2] or {}
  local cc=params.cc
  if str(cc) and #cc==2 and M.country(places,cc) then return M.country(places,cc) end
  local value=item[4]
  if is_list(value) and #value>=7 and str(value[7]) and value[7]~='' then
    local c=M.country_word(places,value[7])
    if c then return c end
  end
  local label=params.label
  if str(label) and label~='' then
    local last=string.match(label,'([^,\n]*)$') or ''
    if #M.word(last)>2 then return M.country_word(places,last) end
    return nil
  end
  return nil
end

local function entity_country(places,entity)
  if not is_dict(entity) then return nil end
  local card=entity.vcardArray
  if not is_list(card) or #card<2 or not is_list(card[2]) then return nil end
  for _,item in ipairs(card[2]) do local c=adr_country(places,item);if c then return c end end
  return nil
end

function M.parse_rdap(places,body)
  if not places or not str(body) or #body>M.MAX_BODY then return nil end
  local ok,data=pcall(canon.decode,body)
  if not ok or not is_dict(data) or data.objectClassName~='ip network' then return nil end
  local cc=data.country
  if str(cc) and #cc==2 and M.country(places,cc) then return M.country(places,cc) end
  local entities=is_list(data.entities) and data.entities or {}
  local function registrant(e)
    if not is_dict(e) or not is_list(e.roles) then return false end
    for _,r in ipairs(e.roles) do if r=='registrant' then return true end end
    return false
  end
  for _,want in ipairs({true,false}) do
    for i=1,math.min(16,#entities) do
      local e=entities[i]
      if want==registrant(e) then local c=entity_country(places,e);if c then return c end end
    end
  end
  return nil
end

------------------------------------------------------------------------------------------------------
-- the cache file
------------------------------------------------------------------------------------------------------
function M.fresh(entry,now)
  if type(entry)~='table' or not stamp(entry.t) or entry.t>now+300 then return false end
  return now-entry.t<(none(entry.c) and M.FAIL_TTL or M.TTL)
end

function M.cache_load(text,now)
  local out={ip={},recent={}}
  if not str(text) or #text>65536 then return out end
  local ok,envelope=pcall(canon.decode,text)
  if not ok or not is_dict(envelope) or envelope.schema~=M.SCHEMA or not is_dict(envelope.data) then return out end
  local data=envelope.data
  if canon.sha256(canon.encode(data))~=envelope.sha256 then return out end
  local rows=is_dict(data.ip) and data.ip or {}
  for ip,e in pairs(rows) do
    if M.address(ip) and is_dict(e) and stamp(e.t) and (none(e.c) or letters(e.c,2)) then
      local entry={c=not none(e.c) and e.c or nil,t=e.t}
      if M.fresh(entry,now) then out.ip[ip]=entry end
    end
  end
  local recent={}
  for _,t in ipairs(is_list(data.recent) and data.recent or {}) do if stamp(t) and now-3600<t and t<=now then recent[#recent+1]=t end end
  table.sort(recent)
  for i=math.max(1,#recent-M.LOOKUPS_PER_HOUR+1),#recent do out.recent[#out.recent+1]=recent[i] end
  return out
end

function M.cache_text(cache)
  local rows={}
  for ip,e in pairs(cache.ip) do rows[#rows+1]={ip,e} end
  table.sort(rows,function(a,b) if a[2].t~=b[2].t then return a[2].t>b[2].t end;return a[1]<b[1] end)
  local ips=canon.object()
  for i=1,math.min(#rows,M.CACHE_MAX) do ips[rows[i][1]]=canon.object({c=n0(rows[i][2].c),t=rows[i][2].t}) end
  local recent=canon.array({})
  for i=math.max(1,#cache.recent-M.LOOKUPS_PER_HOUR+1),#cache.recent do recent[#recent+1]=cache.recent[i] end
  local data=canon.object({ip=ips,recent=recent})
  return canon.encode(canon.object({data=data,schema=M.SCHEMA,sha256=canon.sha256(canon.encode(data))}))
end

-- one registry question: country|nil, transport_ok
function M.lookup(io_,ip,places)
  local url=M.RDAP_START..ip
  for _=1,M.RDAP_REDIRECTS+1 do
    local ok,rc,out=pcall(io_.exec,M.rdap_argv(url),M.CURL_SECONDS)
    if not ok then return nil,false end
    local reply=rc==0 and M.rdap_reply(out) or nil
    if reply==nil then return nil,false end
    local s=reply.status
    if s==301 or s==302 or s==303 or s==307 or s==308 then
      url=M.rdap_next(reply.location,ip)
      if url==nil then return nil,true end
    elseif s~=200 then return nil,true
    else return M.parse_rdap(places,reply.body),true end
  end
  return nil,true
end

------------------------------------------------------------------------------------------------------
-- the job's enrichment
------------------------------------------------------------------------------------------------------
function M.pick_address(addresses,used)
  local list={};for _,a in ipairs(addresses or {}) do if M.address(a) then list[#list+1]=a end end
  if #list==0 then if M.address(used) then return {ip=used,more=0} end;return {} end
  if M.address(used) then local n=0;for _,a in ipairs(list) do if a~=used then n=n+1 end end;return {ip=used,more=n} end
  return {ip=list[1],more=#list-1}
end

function M.blank(row) for _,k in ipairs(M.FIELDS) do row[k]=nil end;return row end

function M.carry(rows,previous)
  local old={}
  if is_list(previous) then for _,c in ipairs(previous) do if is_dict(c) and str(c.profile) then old[c.profile]=c end end end
  for _,row in ipairs(rows) do
    M.blank(row);local c=old[row.profile];local eps=row.endpoints
    if c and type(eps)=='table' and eps[1] and c.endpoint==eps[1].host then
      for _,k in ipairs(M.FIELDS) do if not none(c[k]) then row[k]=c[k] end end
    end
  end
end

function M.enrich(rows,io_,request,now)
  now=math.floor(now)
  local places=io_.read and M.load_places(io_.read(M.PLACES)) or nil
  local clock=io_.clock or function() return 0 end
  local lookup_on=type(request)=='table' and request.country_lookup==true
  local okc,cache=pcall(function() return M.cache_load(io_.read(M.CACHE),now) end)
  if not okc then cache={ip={},recent={}} end
  local before=M.cache_text(cache)
  local resolved,count,start={},0,clock()
  for _,row in ipairs(rows) do
    M.blank(row)
    local eps=row.endpoints
    local host=(type(eps)=='table' and eps[1]) and eps[1].host or nil
    if host~=nil then
      local addresses
      local literal=M.address(host)
      if literal then addresses={literal}
      elseif resolved[host] then addresses=resolved[host]
      elseif io_.resolve and count<M.RESOLVE_MAX and clock()-start<M.RESOLVE_SECONDS then
        local okr,found=pcall(io_.resolve,host)
        addresses={}
        if okr and type(found)=='table' then for _,a in ipairs(found) do if M.address(a) and #addresses<16 then addresses[#addresses+1]=a end end end
        resolved[host]=addresses;count=count+1
      else addresses={} end
      local used=nil
      for _,a in ipairs(addresses) do if row.address~=nil and a==row.address then used=a end end
      local picked=M.pick_address(addresses,used)
      row.endpoint_ip,row.endpoint_more=picked.ip,picked.more
      local p=M.place(places,host,row.location)
      row.country,row.city,row.place=p.country,p.city,p.place
    end
  end
  local asked=0;start=clock()
  for _,row in ipairs(rows) do
    local ip=row.endpoint_ip
    if row.place==nil and ip~=nil and M.public(ip) then
      local entry=cache.ip[ip]
      if entry==nil and lookup_on and places and asked<M.LOOKUPS_PER_ROUND and #cache.recent<M.LOOKUPS_PER_HOUR and clock()-start<M.RDAP_SECONDS then
        asked=asked+1;cache.recent[#cache.recent+1]=now
        local cc,ok=M.lookup(io_,ip,places)
        entry={c=cc,t=now};cache.ip[ip]=entry
        if not ok then asked=M.LOOKUPS_PER_ROUND end
      end
      if entry~=nil and entry.c~=nil and M.country(places,entry.c) then row.country,row.city,row.place=entry.c,nil,'rdap' end
    end
  end
  local after=M.cache_text(cache)
  if after~=before and io_.write then
    local okw,wrote=pcall(io_.write,M.CACHE,after)
    return okw and wrote==true
  end
  return false
end

------------------------------------------------------------------------------------------------------
-- the status side
------------------------------------------------------------------------------------------------------
function M.project_fields(c)
  local ip=M.address(c.endpoint_ip);local more,cc,cid,src=c.endpoint_more,c.country,c.city,c.place
  local ok_more=int(more) and more>=0 and more<=64
  local placed=letters(cc,2) and str(src) and M.SOURCES[src]==true
  return {endpoint_ip=n0(ip),endpoint_more=(ip and ok_more) and more or NULL,country=placed and cc or NULL,
    city=(placed and letters(cid,3)) and cid or NULL,place=placed and src or NULL}
end

function M.live(picked,profiles)
  if not is_dict(picked) then return picked end
  local peers={}
  for _,p in ipairs(is_list(profiles) and profiles or (type(profiles)=='table' and profiles) or {}) do
    local e=type(p)=='table' and p.server_endpoint or nil
    if type(e)=='table' and e.source=='live-kernel-peer' and str(e.interface) and M.address(e.host) then peers[e.interface]=e.host end
  end
  for _,t in ipairs(is_list(picked.tunnels) and picked.tunnels or {}) do
    if is_dict(t) then
      local host=str(t.interface) and peers[t.interface] or nil
      for _,c in ipairs(is_list(t.candidates) and t.candidates or {}) do
        if is_dict(c) then
          local mine=host~=nil and c.profile==t.current
          if mine and c.endpoint_ip~=host then
            if not int(c.endpoint_more) then c.endpoint_more=0 end
            c.endpoint_ip=host
          end
          c.endpoint_live=mine
        end
      end
    end
  end
  return picked
end

-- the standard line of the server a monitored channel uses now (Telegram, reports), '' when status.server_pick does not know it
function M.profile_line(places,status,profile,lang,host)
  if host==nil then host=true end
  local pick=type(status)=='table' and status.server_pick or nil
  local iface=type(profile)=='table' and profile.interface or nil
  if type(pick)~='table' or pick==NULL or not str(iface) then return '' end
  for _,t in ipairs(is_list(pick.tunnels) and pick.tunnels or {}) do
    if is_dict(t) and t.interface==iface and str(t.current) then
      for _,c in ipairs(is_list(t.candidates) and t.candidates or {}) do
        if is_dict(c) and c.profile==t.current then
          local protocol=str(t.protocol) and t.protocol or (str(profile.protocol) and profile.protocol or nil)
          return M.text(places,c,lang,protocol,host)
        end
      end
    end
  end
  return ''
end

-- does a server_pick candidate profile ('40354_2034', '10004_2002') stand for the GL id of a pair profile id
-- ('openvpn:40354_2034' -> '40354_2034', 'wireguard:peer_2002' -> 'peer_2002')? server_place.py _gl_id: the same
local function gl_id(protocol,candidate,gid)
  if not str(candidate) or candidate=='' then return false end
  if candidate==gid then return true end
  return protocol=='wireguard' and gid=='peer_'..string.match(candidate,'([^_]*)$')
end

-- the standard line of a pair profile id (journal, boot carry, timeline): its candidate in the server_pick block (the
-- current one of a tunnel first), else the protocol and the GL id alone; '' for a value that is no profile id
function M.id_line(places,pick,profile_id,lang,host)
  if not str(profile_id) or #profile_id>80 then return '' end
  local protocol,gid=string.match(profile_id,'^([^:]*):(.*)$')
  if protocol==nil or M.PROTOCOLS[protocol]==nil or gid=='' then return '' end
  local found=nil
  local tunnels=(type(pick)=='table' and is_list(pick.tunnels)) and pick.tunnels or {}
  for _,t in ipairs(tunnels) do
    if is_dict(t) and (none(t.protocol) or t.protocol==protocol) then
      for _,c in ipairs(is_list(t.candidates) and t.candidates or {}) do
        if is_dict(c) and gl_id(protocol,c.profile,gid) then
          if found==nil or c.profile==t.current then found=c end
        end
      end
    end
  end
  if found==nil then found={profile=gid} end
  return M.text(places,found,lang,protocol,host)
end

-- places.json of the router, read once; nil when missing
local loaded=nil
function M.places()
  if loaded==nil then
    -- the router path, else next to this module's directory (a test tree): lua/server_place.lua -> ../places.json
    local here=string.match(debug.getinfo(1,'S').source or '','^@(.*)/lua/[^/]*$')
    local f=io.open(M.PLACES,'rb') or (here and io.open(here..'/places.json','rb'))
    local text=f and f:read('*a');if f then f:close() end
    loaded=M.load_places(text) or false
  end
  return loaded or nil
end

M.TEXT={ru={rdap='по реестру',more='и ещё %d',no_ip='IP не получен',no_country='страна не определена'},
  en={rdap='by registry',more='and %d more',no_ip='IP not resolved',no_country='country unknown'}}
M.PROTOCOLS={openvpn='OpenVPN',wireguard='WireGuard'}

-- "OpenVPN · Германия, Франкфурт · 185.12.34.56 (40354_2034)" (owner standard 12.11.2026); host=true appends the
-- provider host name. server_place.py text() and ui/srvline.js text(): the same bytes (shared cases).
function M.text(places,c,lang,protocol,host)
  lang=lang=='ru' and 'ru' or 'en';local T=M.TEXT[lang];local index=lang=='ru' and 2 or 1
  c=type(c)=='table' and c or {}
  local f=M.project_fields(c);local name=(str(c.endpoint) and c.endpoint~='') and c.endpoint or nil
  local cc,cid,ip=not none(f.country) and f.country or nil,not none(f.city) and f.city or nil,not none(f.endpoint_ip) and f.endpoint_ip or nil
  local more=not none(f.endpoint_more) and f.endpoint_more or 0
  if ip==nil and name and M.address(name) then ip=M.address(name);more=0 end  -- an older block
  local loc=(str(c.location) and c.location~='') and c.location or nil
  local gid=(str(c.profile) and c.profile~='') and c.profile or nil
  local parts={}
  if M.PROTOCOLS[protocol or ''] then parts[1]=M.PROTOCOLS[protocol] end
  if cc and places and places.countries[cc]~=nil then
    local where=places.countries[cc][index]
    if f.place=='rdap' then where=where..' ('..T.rdap..')'
    elseif cid and places.cities[cid]~=nil then where=where..', '..places.cities[cid][index+1] end
    parts[#parts+1]=where
  elseif name or ip then parts[#parts+1]=loc or T.no_country  -- no country known: GL's own text, else unknown
  elseif loc then parts[#parts+1]=loc end
  local addr=nil
  if ip then addr=ip..(more~=0 and ' '..string.format(T.more,more) or '')
  elseif name then addr=T.no_ip end
  if addr then parts[#parts+1]=addr..(gid and ' ('..gid..')' or '')
  elseif gid then
    if #parts>0 then parts[#parts]=parts[#parts]..' ('..gid..')' else parts[1]=gid end
  end
  if host and name and name~=ip then parts[#parts+1]=name end
  if #parts==0 then return '?' end
  return table.concat(parts,' · ')
end

return M
