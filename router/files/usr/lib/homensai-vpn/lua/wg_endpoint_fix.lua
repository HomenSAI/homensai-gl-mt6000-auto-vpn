-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-59 WG ENDPOINT POOL -> SERVER ADDRESS AUTO-CORRECTION (owner request 19.11.2026). Python twin: wg_endpoint_fix.py (the reference:
-- same constants, codes, files, setting, limits and decision order; read its header for the why and the rules). GL's NordVPN WireGuard
-- peers carry ONE server's public_key but a city POOL end_point (berlin.de.wg.nordhold.net): the handshake fails. The module detects
-- such peers, proves the key through the provider database (country list -> one request per country; verified live 19.11.2026), and only
-- then sets end_point = <server name>:<port> (backup on flash, rollback when the active peer gets no handshake, per-boot limits).
-- Setting homensai_vpn.main.wg_endpoint_fix: absent or '1' = on, '0' = detect and report only. Leak-neutral, no GL provider script.
-- NO RESTART (review 19.11): this module never restarts an interface (no ubus down/up). GL's own watcher restarts a failing WireGuard
-- every 8-15 s and re-reads uci. A corrected peer of an UP interface without a fresh handshake is a PENDING record on flash
-- (M.PENDING_PATH, durable write, survives a power cut); a handshake clears it, none within HANDSHAKE_WAIT s (monotonic; a record of a
-- previous boot: from this boot's first look) restores the backup in uci ONLY (WG-ENDPOINT-ROLLBACK). tick(env,system,busy): busy()
-- ~= false (pair transaction/journal, GL tunnel switch, any error) -> 'BUSY', nothing is written. Python: tick(system,busy).
-- Entry: M.tick(env) from pair_own.wg_side (the supervisor's idle loop). M.system is the router (tests replace it).
local canon=require('canon')
local wgs=require('wg_seed')
local M={}
M.ENABLED=true
M.SETTING_OPTION='wg_endpoint_fix'
M.PROOF_PATH='/etc/homensai-vpn/wg-endpoint-proof.json'
M.BACKUP_PATH='/etc/homensai-vpn/wg-endpoint-backup.json'
M.PENDING_PATH='/etc/homensai-vpn/wg-endpoint-pending.json'
M.BLOCKED_PATH='/etc/homensai-vpn/wg-endpoint-blocked.json'  -- a12-60: rolled-back peers with the wall time; survives a reboot
M.BLOCK_SECONDS=24*3600
M.BLOCK_KEEP=32
M.STATE_PATH='/tmp/homensai-wg-endpoint-fix.json'
M.NOTICES_PATH='/tmp/homensai-wg-endpoint-notices.json'
M.WIREGUARD_CONFIG='/etc/config/wireguard'
M.FILE_MAX=65536
M.PROOF_MAX_AGE=7*86400
M.BACKUP_KEEP=5
M.MIN_EVERY=180
M.IDLE_EVERY=900
M.BACKOFF_FIRST=60
M.BACKOFF_MAX=1800
M.HANDSHAKE_WAIT=120
M.HANDSHAKE_FRESH=180
M.MAX_FIX_PER_BOOT=8
M.NOTICE_KEEP=8
M.FETCH_SECONDS=15
M.COUNTRIES_URL='https://api.nordvpn.com/v1/servers/countries'
M.SERVERS_URL='https://api.nordvpn.com/v1/servers?limit=0&filters[country_id]=%d&filters[servers_technologies][identifier]=wireguard_udp'
  ..'&fields[servers.hostname]&fields[servers.station]&fields[servers.technologies.identifier]&fields[servers.technologies.metadata]'
M.COUNTRIES_MAX_AGE=30*86400
M.MAX_BODY=2097152
M.HOST_COUNTRY_ALIAS={UK='GB'}

local function now_of(env) return canon.number(env.run.clock()) or 0 end
local function wall_of(env) return canon.number(env.run.wall()) or 0 end
local function sorted_keys(t) local o={};for k in pairs(t) do if type(k)=='string' then o[#o+1]=k end end;table.sort(o);return o end
local function log(env,text) pcall(wgs.log,env,text) end
local function isint(v) return type(v)=='number' and v%1==0 end
local function in_list(list,v) for _,x in ipairs(list) do if x==v then return true end end;return false end

---------------------------------------------------------------------------------------------------------------------------
-- pure parsers (Python: same names)
---------------------------------------------------------------------------------------------------------------------------
M.ipv4=wgs.ipv4
M.valid_pub=wgs.valid_pub

local function valid_pool(host)
  return wgs.valid_host(host) and string.find(host,'^[a-z0-9.-]+%.wg%.nordhold%.net$')~=nil and #host>#'.wg.nordhold.net'
end
local function valid_server(name)
  local digits=string.match(name,'^%a%a(%d+)%.nordvpn%.com$')
  return digits~=nil and #digits<=5 and string.find(name,'^[a-z][a-z]%d+%.nordvpn%.com$')~=nil
end
M.PROVIDERS={{id='nordvpn',pool=valid_pool,server=valid_server,proof='nordvpn'}}

function M.parse_endpoint(text)
  if type(text)~='string' then return nil end
  local _,colons=string.gsub(text,':','')
  if colons~=1 then return nil end
  local host,port=string.match(text,'^%s*([^:%s]+):(%d+)%s*$')
  if not host or #port>5 then return nil end
  host=string.lower(host)
  if not wgs.valid_host(host) or tonumber(port)<1 or tonumber(port)>65535 then return nil end
  return host,tonumber(port)
end

function M.parse_uci_show(text)
  local sections={}
  if type(text)~='string' then return sections end
  for line in string.gmatch(text,'[^\r\n]+') do
    line=string.match(line,'^%s*(.-)%s*$')
    local name,opt,raw=string.match(line,'^wireguard%.([%w_]+)%.([%w_]+)=(.*)$')
    if name then
      sections[name]=sections[name] or {}
      local vals={}
      for v in string.gmatch(raw,"'([^']*)'") do vals[#vals+1]=v end
      sections[name][opt]=#vals>0 and table.concat(vals,' ') or (string.gsub(raw,"'",''))
    else
      local sname,typ=string.match(line,'^wireguard%.([%w_]+)=(.*)$')
      if sname then sections[sname]=sections[sname] or {};sections[sname]['.type']=(string.gsub(typ,"'",'')) end
    end
  end
  return sections
end

-- a peer section -> nil or {provider,name,host,port,pub,proof}
function M.classify(section)
  if type(section)~='table' then return nil end
  local name,pub=section.name,section.public_key
  local host,port=M.parse_endpoint(section.end_point)
  if host==nil or type(name)~='string' or not M.valid_pub(pub) then return nil end
  name=string.lower(string.match(name,'^%s*(.-)%s*$'))
  for _,prov in ipairs(M.PROVIDERS) do
    if prov.pool(host) and prov.server(name) and wgs.valid_host(name) then
      return {provider=prov.id,name=name,host=host,port=port,pub=pub,proof=prov.proof}
    end
  end
  return nil
end

function M.country_code(name)
  if type(name)~='string' then return nil end
  local cc=string.match(name,'^([a-z][a-z])%d+%.nordvpn%.com$')
  if not cc or #string.match(name,'^[a-z][a-z](%d+)%.')>5 then return nil end
  cc=string.upper(cc)
  return M.HOST_COUNTRY_ALIAS[cc] or cc
end

local function list_of(text)
  local ok,data=pcall(canon.decode,text)
  if not ok or type(data)~='table' or canon.is_object(data) then return nil end
  return data
end

function M.parse_nordvpn_countries(text)
  local data=list_of(text)
  if data==nil then return nil end
  local out,n={},0
  for _,row in ipairs(data) do
    if canon.is_object(row) and isint(row.id) and type(row.code)=='string' and string.find(row.code,'^%a%a$') then
      out[string.upper(row.code)]=row.id;n=n+1
    end
  end
  if n==0 then return nil end
  return out
end

function M.parse_nordvpn_servers(text)
  local data=list_of(text)
  if data==nil then return nil end
  local out={}
  for _,server in ipairs(data) do
    if canon.is_object(server) and type(server.hostname)=='string' and type(server.technologies)=='table' then
      for _,tech in ipairs(server.technologies) do
        if canon.is_object(tech) and tech.identifier=='wireguard_udp' and type(tech.metadata)=='table' then
          for _,meta in ipairs(tech.metadata) do
            if canon.is_object(meta) and meta.name=='public_key' and M.valid_pub(meta.value) then
              out[string.lower(server.hostname)]={pub=meta.value,station=M.ipv4(server.station)}
            end
          end
        end
      end
    end
  end
  return out
end

-- 'MATCH'|'MISMATCH'|'NOPROOF'|'DNS', station
function M.proof_verdict(proof,pub,dns_answer)
  if type(proof)~='table' or not M.valid_pub(proof.pub) then return 'NOPROOF',nil end
  if proof.pub~=pub then return 'MISMATCH',proof.station end
  local station=M.ipv4(proof.station)
  if station==nil then return 'NOPROOF',nil end
  if type(dns_answer)=='table' and #dns_answer>0 and not in_list(dns_answer,station) then return 'DNS',station end
  return 'MATCH',station
end

---------------------------------------------------------------------------------------------------------------------------
-- files (ours)
---------------------------------------------------------------------------------------------------------------------------
local function read_file(path)
  local f=io.open(path,'rb')
  if not f then return nil end
  local text=f:read(M.FILE_MAX+1);f:close()
  if text==nil or #text>M.FILE_MAX then return nil end
  local ok,value=pcall(canon.decode,text)
  if ok and canon.is_object(value) then return value end
  return nil
end
local function tmp_name(path) return path..'.tmp.'..tostring(os.time())..tostring(math.random(100000,999999)) end
-- flash files (backup, proof, pending): the project's durable writer (temp file, fsync, rename, directory fsync; lesson S-01), so a
-- power cut keeps either the old or the new file. Tests replace M.durable_write.
function M.durable_write(path,text) return require('durable').write(path,text) end
local function write_file(path,value,durable)
  if durable then return pcall(M.durable_write,path,canon.encode(value)) end
  local tmp=tmp_name(path)
  local ok=pcall(function()
    local f=assert(io.open(tmp,'wb'));assert(f:write(canon.encode(value)))
    f:close();assert(os.rename(tmp,path))
  end)
  if not ok then os.remove(tmp) end
  return ok
end
local function obj(t) return canon.object(t or {}) end
local function arr(t) return canon.array(t or {}) end

local function load_state()
  local s=read_file(M.STATE_PATH) or obj({})
  local out={sig=nil,next=tonumber(s.next) or 0,fixes=tonumber(s.fixes) or 0,unv={},pdl={},blocked={},told={}}
  if type(s.sig)=='table' and #s.sig==2 then out.sig={s.sig[1],s.sig[2]} end
  if canon.is_object(s.unv) then for k,v in pairs(s.unv) do if canon.is_object(v) then out.unv[k]={back=tonumber(v.back)} end end end
  if canon.is_object(s.pdl) then for k,v in pairs(s.pdl) do if type(k)=='string' and tonumber(v) then out.pdl[k]=tonumber(v) end end end
  for _,key in ipairs({'blocked','told'}) do
    if type(s[key])=='table' then for _,v in ipairs(s[key]) do if type(v)=='string' then out[key][#out[key]+1]=v end end end
  end
  return out
end
local function save_state(st)
  local unv,pdl=obj({}),obj({})
  for k,v in pairs(st.unv) do unv[k]=obj({back=v.back}) end
  for k,v in pairs(st.pdl) do pdl[k]=v end
  return write_file(M.STATE_PATH,obj({v=1,sig=st.sig and arr({st.sig[1],st.sig[2]}) or nil,next=st.next,fixes=st.fixes,unv=unv,pdl=pdl,
    blocked=arr(st.blocked),told=arr(st.told)}))
end
local function tail(list,n) local o={};for i=math.max(1,#list-n+1),#list do o[#o+1]=list[i] end;return o end

local function notices_items()
  local data=read_file(M.NOTICES_PATH)
  local items=data and data.items
  local out={}
  if type(items)=='table' then for _,it in ipairs(items) do if canon.is_object(it) then out[#out+1]=it end end end
  return out
end
local function notice(env,code,st,key,fields)
  local mark=code..'|'..key
  if in_list(st.told,mark) then return false end
  st.told=tail((function() local t={};for _,v in ipairs(st.told) do t[#t+1]=v end;t[#t+1]=mark;return t end)(),64)
  local items=notices_items()
  local item=obj({code=code,key=key,at=math.floor(wall_of(env))})
  for k,v in pairs(fields or {}) do item[k]=v end
  items[#items+1]=item
  write_file(M.NOTICES_PATH,obj({v=1,items=arr(tail(items,M.NOTICE_KEEP))}))
  return true
end

---------------------------------------------------------------------------------------------------------------------------
-- the system (every command bounded). Tests replace M.system with a fake having the same functions.
---------------------------------------------------------------------------------------------------------------------------
local S={}
M.system=S
local function exec(argv,seconds,max)
  local sys=require('sys')
  local rc,out=sys.exec(argv,{timeout=seconds,max=max or 262144})
  return rc,out
end
function S.allowed()
  local rc,out=exec({'uci','-q','get','homensai_vpn.main.'..M.SETTING_OPTION},5)
  if rc==0 then return (string.match(out,'^%s*(.-)%s*$'))~='0' end
  if rc==1 then return true end  -- option absent
  return false  -- unknown: change nothing
end
function S.config_sig()
  local ok,st=pcall(function() return require('sys').stat(M.WIREGUARD_CONFIG) end)
  if ok and type(st)=='table' and st.mtime and st.size then return {st.mtime,st.size} end
  return nil
end
function S.peers()
  local rc,out=exec({'uci','-q','show','wireguard'},8)
  if rc~=0 then return nil end
  return M.parse_uci_show(out)
end
function S.peer_interface(section)
  local rc,out=exec({'uci','-q','show','network'},8)
  if rc~=0 then return nil end
  for iface,cfg in string.gmatch(out,"network%.(wgclient%d+)%.config='([^']*)'") do
    if cfg==section then
      local rc2,st=exec({'ubus','-t','3','call','network.interface.'..iface,'status'},5)
      local up=false
      if rc2==0 then local ok,d=pcall(canon.decode,st);up=ok and canon.is_object(d) and d.up==true end
      return {interface=iface,up=up}
    end
  end
  return nil
end
function S.handshake_fresh(interface,wall)
  local rc,out=exec({'wg','show',interface,'latest-handshakes'},5)
  if rc~=0 then return false end
  for line in string.gmatch(out,'[^\n]+') do
    local ts=string.match(line,'^%S+%s+(%d+)%s*$')
    if ts and tonumber(ts)>0 and math.abs(wall-tonumber(ts))<=M.HANDSHAKE_FRESH then return true end
  end
  return false
end
function S.channels(wall)
  local out={}
  local rc,o=exec({'wg','show','all','latest-handshakes'},5)
  if rc==0 then
    for dev,ts in string.gmatch(o,'(wgclient%d+)%s+%S+%s+(%d+)') do
      if tonumber(ts)>0 and math.abs(wall-tonumber(ts))<=M.HANDSHAKE_FRESH and not in_list(out,dev) then out[#out+1]=dev end
    end
  end
  local rc2,names=exec({'ubus','list','network.interface.ovpnclient*'},5)
  if rc2==0 then
    for name in string.gmatch(names,'%S+') do
      if string.find(name,'^network%.interface%.ovpnclient%d+$') then
        local rc3,st=exec({'ubus','-t','3','call',name,'status'},5)
        local ok,d=false,nil
        if rc3==0 then ok,d=pcall(canon.decode,st) end
        local dev=ok and canon.is_object(d) and (d.l3_device or d.device) or nil
        if ok and d.up==true and type(dev)=='string' and string.find(dev,'^[%w_.-]+$') and #dev<=15 and not in_list(out,dev) then out[#out+1]=dev end
      end
    end
  end
  out[#out+1]=false  -- the plain WAN (curl without --interface); Python: None
  return out
end
function S.fetch(url,interface)
  local sys=require('sys')
  local tmp=os.tmpname()
  local argv={'curl','-g','-sS','--fail','--proto','=https','--max-time',tostring(M.FETCH_SECONDS),'--max-filesize',tostring(M.MAX_BODY),'-o',tmp}
  if interface then argv[#argv+1]='--interface';argv[#argv+1]=interface end
  argv[#argv+1]=url
  local rc=sys.exec(argv,{timeout=M.FETCH_SECONDS+3})
  local body=nil
  if rc==0 then
    local f=io.open(tmp,'rb')
    if f then local t=f:read(M.MAX_BODY+1);f:close();if t and #t<=M.MAX_BODY then body=t end end
  end
  os.remove(tmp)
  return body
end
function S.resolve(host)
  local rc,out=exec({'nslookup',host,'127.0.0.1'},5,65536)
  if rc~=0 then return nil end
  local after=string.match(out,'Name:(.*)') or ''
  local ips={}
  for ip in string.gmatch(after,'Address[ %d]*: ([%d.]+)') do local v=M.ipv4(ip);if v then ips[#ips+1]=v end end
  return ips
end
function S.uci_set(section,option,value)
  return exec({'uci','set','wireguard.'..section..'.'..option..'='..value},5)==0
end
function S.uci_commit() return exec({'uci','commit','wireguard'},8)==0 end

---------------------------------------------------------------------------------------------------------------------------
-- verification and correction
---------------------------------------------------------------------------------------------------------------------------
local function proofs_for(env,system,cands)
  local cache=read_file(M.PROOF_PATH) or obj({})
  local good=cache.v==1
  local entries=good and canon.is_object(cache.entries) and cache.entries or obj({})
  local cmap=good and canon.is_object(cache.countries) and cache.countries or obj({})
  local wall=wall_of(env)
  local out,need,dirty={},{},false
  local codes={}
  for _,cand in ipairs(cands) do
    local name=cand.name
    local hit=entries[name]
    if canon.is_object(hit) and M.valid_pub(hit.pub) and isint(hit.at) and wall-hit.at>=0 and wall-hit.at<=M.PROOF_MAX_AGE then
      out[name]={pub=hit.pub,station=hit.station}
    elseif cand.proof=='nordvpn' and M.country_code(name) then
      local cc=M.country_code(name)
      if not need[cc] then need[cc]={};codes[#codes+1]=cc end
      need[cc][#need[cc]+1]=name
    else
      out[name]=false
    end
  end
  table.sort(codes)
  local channels=#codes>0 and system.channels(wall) or {}
  local function get(url)
    for _,channel in ipairs(channels) do
      local body=system.fetch(url,channel or nil)
      if body~=nil then return body end
    end
    return nil
  end
  local mapping=nil
  if isint(cmap.at) and wall-cmap.at>=0 and wall-cmap.at<=M.COUNTRIES_MAX_AGE and canon.is_object(cmap.map) then mapping=cmap.map end
  for _,code in ipairs(codes) do
    if mapping==nil or mapping[code]==nil then
      local body=get(M.COUNTRIES_URL)
      local fresh=body~=nil and M.parse_nordvpn_countries(body) or nil
      if fresh~=nil then
        mapping=obj({});for k,v in pairs(fresh) do mapping[k]=v end
        cmap=obj({at=math.floor(wall),map=mapping});dirty=true
      end
    end
    local cid=mapping and mapping[code] or nil
    local body=isint(cid) and get(string.format(M.SERVERS_URL,cid)) or nil
    local found=body~=nil and M.parse_nordvpn_servers(body) or nil
    for _,name in ipairs(need[code]) do
      local rec=found and found[name] or nil
      out[name]=rec or false
      if rec then entries[name]=obj({pub=rec.pub,station=rec.station,at=math.floor(wall)});dirty=true end
    end
  end
  if dirty then
    local names=sorted_keys(entries)
    table.sort(names,function(a,b) local x,y=entries[a].at or 0,entries[b].at or 0;if x==y then return a<b end;return x<y end)
    local keep=obj({})
    for i=math.max(1,#names-31),#names do keep[names[i]]=entries[names[i]] end
    write_file(M.PROOF_PATH,obj({v=1,entries=keep,countries=cmap}),true)
  end
  return out
end

local function backup(env,section,options)
  local data=read_file(M.BACKUP_PATH) or obj({})
  local items={}
  if type(data.items)=='table' then for _,it in ipairs(data.items) do items[#items+1]=it end end
  local opts=obj({});for k,v in pairs(options) do opts[k]=v end
  items[#items+1]=obj({peer=section,wall=math.floor(wall_of(env)),options=opts})
  return write_file(M.BACKUP_PATH,obj({v=1,items=arr(tail(items,M.BACKUP_KEEP))}),true)
end
local function last_backup(section)
  local data=read_file(M.BACKUP_PATH)
  local items=data and data.items
  if type(items)~='table' then return nil end
  for i=#items,1,-1 do
    local it=items[i]
    if canon.is_object(it) and it.peer==section and canon.is_object(it.options) then return it.options end
  end
  return nil
end
local function restore(system,section,options)
  local ok=true
  for _,opt in ipairs({'end_point','end_point_ip'}) do
    local value=options[opt]
    if value~=nil and value~='' then ok=system.uci_set(section,opt,value) and ok end
  end
  return system.uci_commit() and ok
end

local function pending_items()
  local data=read_file(M.PENDING_PATH)
  local out={}
  if data and canon.is_object(data.items) then
    for k,v in pairs(data.items) do
      if type(k)=='string' and string.find(k,'^[%w_]+$') and canon.is_object(v) and type(v.interface)=='string' and string.find(v.interface,'^wgclient[1-9]%d*$') then
        out[k]={interface=v.interface,wall=tonumber(v.wall) or 0}
      end
    end
  end
  return out
end
local function pending_store(items)
  if next(items)==nil then
    os.remove(M.PENDING_PATH)
    return true
  end
  local o=obj({})
  for k,v in pairs(items) do o[k]=obj({interface=v.interface,wall=v.wall}) end
  return write_file(M.PENDING_PATH,obj({v=1,items=o}),true)
end

local function correct(env,system,st,section,cand,station,opts,now)
  if st.fixes>=M.MAX_FIX_PER_BOOT then return 'LIMIT' end
  local saved={}
  for _,k in ipairs({'name','end_point','end_point_ip','public_key'}) do if opts[k]~=nil then saved[k]=opts[k] end end
  if not backup(env,section,saved) then return 'BACKUP_FAILED' end
  local new_ep=string.format('%s:%d',cand.name,cand.port)
  local ok=system.uci_set(section,'end_point',new_ep)
  if ok and opts.end_point_ip and opts.end_point_ip~='' then ok=system.uci_set(section,'end_point_ip',string.format('%s:%d',station,cand.port)) end
  if not (ok and system.uci_commit()) then restore(system,section,saved);return 'UCI_FAILED' end
  st.fixes=st.fixes+1
  log(env,string.format('WG-ENDPOINT-CORRECTED: %s %s -> %s (key proven by the provider database)',section,cand.host,new_ep))
  notice(env,'WG-ENDPOINT-CORRECTED',st,section..'|'..new_ep,{peer=section,name=cand.name,old=cand.host,new=new_ep})
  local act=system.peer_interface(section)
  if act and act.up==true and not system.handshake_fresh(act.interface,wall_of(env)) then
    local items=pending_items();items[section]={interface=act.interface,wall=math.floor(wall_of(env))}
    if pending_store(items) then
      st.pdl[section]=now+M.HANDSHAKE_WAIT
      log(env,string.format('WG-ENDPOINT-CORRECTED: %s waits for a handshake with the new address (%d s); no restart by us',act.interface,M.HANDSHAKE_WAIT))
      return 'CORRECTED_PENDING'
    end
  end
  return 'CORRECTED'
end

-- a12-60: {section=wall time} of the peers whose correction was rolled back, still inside BLOCK_SECONDS (a record from the future by
-- more than BLOCK_SECONDS - a clock that was reset - is dropped as well)
local function blocked_items(wall)
  local data=read_file(M.BLOCKED_PATH)
  local out={}
  if data and canon.is_object(data.items) then
    for k,v in pairs(data.items) do
      if type(k)=='string' and string.find(k,'^[%w_]+$') and type(v)=='number' and v%1==0 then
        local age=wall-v
        if age>-M.BLOCK_SECONDS and age<M.BLOCK_SECONDS then out[k]=v end
      end
    end
  end
  return out
end
local function blocked_store(items)
  local keys={};for k in pairs(items) do keys[#keys+1]=k end
  table.sort(keys,function(a,b) if items[a]~=items[b] then return items[a]<items[b] end;return a<b end)
  while #keys>M.BLOCK_KEEP do items[table.remove(keys,1)]=nil end
  if #keys==0 then
    os.remove(M.BLOCKED_PATH)
    return true
  end
  local o=obj({})
  for k,v in pairs(items) do o[k]=v end
  return write_file(M.BLOCKED_PATH,obj({v=1,items=o}),true)
end

local function check_pending(env,system,st,now)
  local items=pending_items()
  local changed=false
  for _,section in ipairs(sorted_keys(items)) do
    local rec=items[section]
    if st.pdl[section]==nil then st.pdl[section]=now+M.HANDSHAKE_WAIT end  -- a record of a previous boot: the wait starts at the first look
    local deadline=st.pdl[section]
    if system.handshake_fresh(rec.interface,wall_of(env)) then
      log(env,string.format('WG-ENDPOINT-CORRECTED: %s has a handshake after the correction',rec.interface))
      items[section]=nil;st.pdl[section]=nil;changed=true
    elseif now>=deadline then
      local old=last_backup(section)
      items[section]=nil;st.pdl[section]=nil;changed=true
      st.blocked=tail((function() local t={};for _,v in ipairs(st.blocked) do t[#t+1]=v end;t[#t+1]=section;return t end)(),32)
      do local stamp=math.floor(wall_of(env));local held=blocked_items(stamp);held[section]=stamp;blocked_store(held) end  -- a12-60: durable, 24 h
      if old~=nil and restore(system,section,old) then
        log(env,string.format('WG-ENDPOINT-ROLLBACK: %s no handshake within %d s, the previous address is back in uci (GL picks it at its next restart)',rec.interface,M.HANDSHAKE_WAIT))
        notice(env,'WG-ENDPOINT-ROLLBACK',st,section,{peer=section,interface=rec.interface})
      else
        log(env,string.format('WG-ENDPOINT-ROLLBACK: %s no handshake and the backup could not be restored',rec.interface))
        notice(env,'WG-ENDPOINT-ROLLBACK',st,section,{peer=section,interface=rec.interface,failed=true})
      end
    end
  end
  if changed then pending_store(items) end
  return items
end

local function sig_equal(a,b)
  if a==nil or b==nil then return a==nil and b==nil end
  return a[1]==b[1] and a[2]==b[2]
end

-- One pass from the supervisor's idle loop. 'OFF'|'BUSY'|'SKIP'|'NONE'|'WAIT'|'DONE'|'ERROR'. Never raises. Python: tick
function M.tick(env,system,busy)
  local ok,status=pcall(function()
    if M.ENABLED~=true then return 'OFF' end
    system=system or M.system
    local now=now_of(env)
    local st=load_state()
    local sig=system.config_sig()
    local same=sig_equal(st.sig,sig)
    local had=next(pending_items())~=nil
    if same and now<st.next and not had then return 'SKIP' end  -- the cheap path: no busy check
    if busy~=nil then
      local bok,b=pcall(busy)
      if not bok or b~=false then return 'BUSY' end
    end
    local pending=check_pending(env,system,st,now)
    if had or next(pending)~=nil then save_state(st) end
    if same and now<st.next then return 'SKIP' end
    local peers=system.peers()
    if peers==nil then
      st.sig=sig;st.next=now+M.IDLE_EVERY;save_state(st);return 'ERROR'
    end
    local cands={}
    local held=blocked_items(wall_of(env))
    for _,section in ipairs(sorted_keys(peers)) do
      local c=M.classify(peers[section])
      if c and not in_list(st.blocked,section) and held[section]==nil and pending[section]==nil then cands[#cands+1]={section=section,cand=c} end
    end
    st.sig=sig
    if #cands==0 then st.next=now+M.IDLE_EVERY;save_state(st);return 'NONE' end
    local allowed=system.allowed()==true
    local result,wait='WAIT',{}
    local proofs={}
    if allowed then
      local list={};for _,x in ipairs(cands) do list[#list+1]=x.cand end
      proofs=proofs_for(env,system,list)
    end
    for _,x in ipairs(cands) do
      local section,cand=x.section,x.cand
      local opts=peers[section]
      local key=section..'|'..cand.host
      notice(env,'WG-ENDPOINT-POOL-KEY-MISMATCH',st,key,{peer=section,name=cand.name,host=cand.host})
      log(env,string.format('WG-ENDPOINT-POOL-KEY-MISMATCH: %s name %s but end_point is the pool %s',section,cand.name,cand.host))
      if allowed then
        local rec=proofs[cand.name] or nil
        local verdict,station=M.proof_verdict(rec,cand.pub,rec and system.resolve(cand.name) or nil)
        if verdict~='MATCH' then
          local back=st.unv[section] and st.unv[section].back or M.BACKOFF_FIRST
          st.unv[section]={back=math.min(M.BACKOFF_MAX,back*2)}
          wait[#wait+1]=back
          log(env,string.format('WG-ENDPOINT-UNVERIFIED: %s %s not changed (%s)',section,cand.name,verdict))
          notice(env,'WG-ENDPOINT-UNVERIFIED',st,key,{peer=section,name=cand.name,reason=verdict})
          result='DONE'
        else
          st.unv[section]=nil
          local res=correct(env,system,st,section,cand,station,opts,now)
          result='DONE'
          if res=='LIMIT' or res=='BACKUP_FAILED' or res=='UCI_FAILED' then
            log(env,string.format('WG-ENDPOINT-UNVERIFIED: %s %s not changed (%s)',section,cand.name,res))
            notice(env,'WG-ENDPOINT-UNVERIFIED',st,key,{peer=section,name=cand.name,reason=res})
          end
          st.sig=system.config_sig()  -- our own commit changed it
        end
      end
    end
    local delay=M.MIN_EVERY
    if #wait>0 then
      local least=wait[1];for _,v in ipairs(wait) do if v<least then least=v end end
      delay=math.max(M.MIN_EVERY,least)
    elseif not allowed then delay=M.IDLE_EVERY end
    st.next=now+delay
    save_state(st)
    return result
  end)
  if ok then return status end
  return 'ERROR'
end

---------------------------------------------------------------------------------------------------------------------------
-- Telegram: the notices of the RAM ring (items without sent), one message per round (Python: telegram_text / pending_notice / mark_sent)
---------------------------------------------------------------------------------------------------------------------------
M.TEXT={
  ['WG-ENDPOINT-POOL-KEY-MISMATCH']={'The WireGuard server %(name)s in GL has a pool address (%(host)s) but the key of that one server: the handshake can fail.',
    'WireGuard-сервер %(name)s в GL записан с адресом пула (%(host)s), а ключ у него от одного сервера: рукопожатие может не проходить.'},
  ['WG-ENDPOINT-CORRECTED']={'The address of %(name)s was corrected from %(old)s to %(new)s (the key was proven by the provider database). Nothing to do.',
    'Адрес %(name)s исправлен с %(old)s на %(new)s (ключ подтверждён базой провайдера). Делать ничего не нужно.'},
  ['WG-ENDPOINT-UNVERIFIED']={'The address of %(name)s was NOT changed: no proof (%(reason)s). Allow the correction in the settings or fix the address by hand.',
    'Адрес %(name)s НЕ изменён: нет подтверждения (%(reason)s). Разрешите исправление в настройках или поправьте адрес вручную.'},
  ['WG-ENDPOINT-ROLLBACK']={'The correction was rolled back: %(interface)s got no handshake, the previous address is back. Check the server in GL.',
    'Исправление отменено: у %(interface)s нет рукопожатия, прежний адрес возвращён. Проверьте сервер в GL.'},
  -- a12-63 (F2): the notices of fw_zone_restore travel in this same RAM ring
  ['FW3-TUNNEL-ZONE-MISSING']={'GL firewall settings have no zone for the tunnel %(interface)s. Recreate the line in GL (GL panel -> VPN: delete the tunnel and add it again), or turn on «Restore a missing GL firewall zone» in the product settings.',  -- a12-103: no Auto advice (Auto is off)
    'В настройках брандмауэра GL нет зоны для туннеля %(interface)s. Пересоздайте линию в GL (панель GL -> VPN: удалите туннель и добавьте заново) или включите в настройках продукта «Восстанавливать недостающую зону брандмауэра GL».'},
  ['FW3-TUNNEL-ZONE-RESTORED']={'The firewall zone of the tunnel %(interface)s was recreated from %(name)s (backup on flash). Nothing to do.',
    'Зона брандмауэра для туннеля %(interface)s создана заново по образцу %(name)s (резервная копия на флеш). Делать ничего не нужно.'}}

local function safe_field(item,key)
  local v=item[key]
  if type(v)=='string' and #v>=1 and #v<=80 and string.find(v,'^[A-Za-z0-9._:-]+$') then return v end
  return '?'
end
local function fill(text,fields)
  return (string.gsub(text,'%%%((%w+)%)s',function(k) return fields[k] or '?' end))
end
-- a12-103 (owner 28.11.2026 «Telegram по режиму»): the «Свой VPN» wording of the GL-config notices (twin of OWN_TEXT / OWN_NOTE)
M.OWN_TEXT={
  ['FW3-TUNNEL-ZONE-MISSING']={'GL firewall settings have no zone for the tunnel %(interface)s. Now «Own VPN» runs the VPN: the current internet does not use this zone. It matters for the return to GL: before «Give control back to GL» recreate the line in GL (GL panel -> VPN) or turn on «Restore a missing GL firewall zone» in the product settings.',
    'В настройках брандмауэра GL нет зоны для туннеля %(interface)s. Сейчас VPN ведёт «Свой VPN»: текущий интернет эту зону не использует. Она нужна для возврата на GL: перед «Вернуть управление GL» пересоздайте линию в GL (панель GL -> VPN) или включите в настройках продукта «Восстанавливать недостающую зону брандмауэра GL».'}}
M.OWN_NOTE={' Now «Own VPN» runs the VPN: this concerns only the GL settings and matters after the return to GL.',
  ' Сейчас VPN ведёт «Свой VPN»: это касается только настроек GL и важно после возврата на GL.'}
-- mode (a12-103, tg_mode.mode_class): 'own' -> the «Свой VPN» wording, anything else -> M.TEXT
function M.telegram_text(item,lang,code_line,mode)
  local code=item.code
  if type(code)~='string' or M.TEXT[code]==nil then return nil end
  local fields={}
  for _,k in ipairs({'name','host','old','new','reason','interface'}) do fields[k]=safe_field(item,k) end
  local function block(l)
    local line=code
    if code_line then local ok,v=pcall(code_line,code,l);if ok and type(v)=='string' then line=v end end
    local i=l=='en' and 1 or 2
    local body
    if mode=='own' then
      if M.OWN_TEXT[code] then body=fill(M.OWN_TEXT[code][i],fields) else body=fill(M.TEXT[code][i],fields)..M.OWN_NOTE[i] end
    else body=fill(M.TEXT[code][i],fields) end
    return line..'\n'..body
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
function M.pending_notice()
  for index,item in ipairs(notices_items()) do
    if item.sent~=true and M.TEXT[item.code]~=nil then return index,item end
  end
  return nil
end
-- a12-103 (review X1): with item the ring is read again and the entry is found by code + key + creation second (another process appends
-- and trims the ring during the send, the index may name another notice by then); a gone entry is a no-op. Twin of mark_sent(index, item).
local function same(a,b)
  if type(a)~='table' or type(b)~='table' then return false end
  return a.code==b.code and a.key==b.key and canon.number(a.at)==canon.number(b.at)
end
function M.mark_sent(index,item)
  local data=read_file(M.NOTICES_PATH)
  local items=notices_items()
  if data==nil then return false end
  if item~=nil then
    index=nil
    for i,x in ipairs(items) do if same(x,item) then index=i;break end end
    if index==nil then return false end
  end
  if not items[index] then return false end
  items[index].sent=true
  return write_file(M.NOTICES_PATH,obj({v=1,items=arr(items)}))
end

return M
