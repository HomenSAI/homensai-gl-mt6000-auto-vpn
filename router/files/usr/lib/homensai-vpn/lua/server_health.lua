-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- server_health.lua: dead servers of every channel (a12-66, owner 21.11.2026 ~22:05 «отображать мёртвые серверы, рекомендовать
-- их заменить и писать, как мы поняли, что они не работают»; ~22:08 «и коды ошибок»). Lua twin of server_health.py: the same
-- names, file (canon.encode = Python json.dumps sort_keys), arithmetic and texts; shared cases router/tests/server_health_cases.json.
-- The meaning of every function is documented in server_health.py. Never deletes a server: recommendations only.
local canon=require('canon')

local M={}
local NULL=canon.null
M.FILE='server-health.json';M.PERSIST='/etc/homensai-vpn';M.RUNTIME='/var/run/homensai-vpn'
M.K_DEFAULT=3;M.K_MIN=1;M.K_MAX=10
M.WINDOW=86400;M.KEEP=14*86400;M.EVIDENCE_KEEP=7*86400;M.MAX_SERVERS=128;M.NOTICE_EVERY=86400;M.OK_REFRESH=21600;M.PROBE_FRESH=900  -- a12-71 (server_health.PROBE_FRESH)
M.WORKED_FRESH=7*86400;M.ALT_MAX=3;M.DETAIL_MAX=80;M.LOG_LINES=300;M.OVPN_WAIT=60;M.OVPN_PROBE_WAIT=20
M.NO_HANDSHAKE='WG-SERVER-NO-HANDSHAKE';M.HOST_SHARED='WG-SERVER-HOST-SHARED'
M.NO_ANSWER='WG-SERVER-NO-ANSWER'  -- LEGACY: superseded (VPN-SRV-052 -> 063), read from files of older versions only, never recorded
M.SILENT='WG-SERVER-SILENT';M.LOADED='WG-SERVER-LOADED'  -- a12-70 (server_health.py: the meaning)
M.AUTH_FAILED='OVPN-SERVER-AUTH-FAILED';M.TLS_FAILED='OVPN-SERVER-TLS-FAILED';M.NO_CONNECT='OVPN-SERVER-NO-CONNECT'
-- a12-70 codes audit (server_health.py: the meaning): SERVER-DEAD (VPN-SRV-057) superseded by SERVER-FAILED-REPEATEDLY (VPN-SRV-070)
M.DEAD='SERVER-FAILED-REPEATEDLY';M.REPLACE='SERVER-DEAD-REPLACE';M.NO_ALTERNATIVE='SERVER-DEAD-NO-ALTERNATIVE';M.ALIVE='SERVER-ALIVE-AGAIN'
M.EVIDENCE={M.SILENT,M.LOADED,M.NO_HANDSHAKE,M.HOST_SHARED,M.AUTH_FAILED,M.TLS_FAILED,M.NO_CONNECT,M.NO_ANSWER}  -- LEGACY last: old files still load
M.RECORDED={M.SILENT,M.LOADED,M.NO_HANDSHAKE,M.AUTH_FAILED,M.TLS_FAILED,M.NO_CONNECT}  -- codes audit: HOST_SHARED no failure
local IS_EVIDENCE={};for _,c in ipairs(M.RECORDED) do IS_EVIDENCE[c]=true end
M.AREA='VPN-SRV-';M.NUMERIC='005-010-'
local CODE_ROWS={
  {M.NO_HANDSHAKE,'050','Новый сервер WireGuard не ответил','The new WireGuard server did not answer'},
  {M.NO_ANSWER,'052','Новый сервер WireGuard не ответил на пробное рукопожатие','The new WireGuard server did not answer a test handshake'},  -- LEGACY
  {M.SILENT,'063','Сервер WireGuard молчит на пробное рукопожатие','The WireGuard server is silent to a test handshake'},
  {M.LOADED,'064','Сервер WireGuard перегружен: отвечает только сигналом перегрузки','The WireGuard server is under load: it answers only with an overload signal'},
  {M.HOST_SHARED,'053','Сервер уже занят другим каналом с тем же ключом','The server is already used by another channel with the same key'},
  {M.AUTH_FAILED,'054','Сервер OpenVPN отклонил вход','The OpenVPN server refused the sign-in'},
  {M.TLS_FAILED,'055','TLS-рукопожатие с сервером OpenVPN не удалось','The TLS handshake with the OpenVPN server failed'},
  {M.NO_CONNECT,'056','Сервер OpenVPN не подключился вовремя','The OpenVPN server did not connect in time'},
  {M.DEAD,'070','Сервер не прошёл проверку несколько раз подряд','The server failed its check several times in a row'},
  {M.REPLACE,'058','Рекомендуем заменить сервер, который не проходит проверку','We recommend replacing a server that fails its check'},
  {M.NO_ALTERNATIVE,'059','Сервер не проходит проверку: проверенной замены в канале нет','A server fails its check: no proven replacement in the channel'},
  {M.ALIVE,'060','Сервер снова работает','The server works again'},
}
M.CODES={}
for _,r in ipairs(CODE_ROWS) do M.CODES[r[1]]={M.AREA..r[2],M.NUMERIC..r[2],r[3],r[4]} end
local PROTOCOLS={wireguard=true,openvpn=true}

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) end
local function is_list(v) return canon.is_array(v) or (type(v)=='table' and v~=NULL and not canon.is_object(v) and not canon.is_float(v) and (next(v)==nil or v[1]~=nil)) end
local function present(v) return v~=nil and v~=NULL end
local function n0(v) if v==nil then return NULL end;return v end
local function sorted_keys(t) local out={};for k in pairs(t) do if type(k)=='string' then out[#out+1]=k end end;table.sort(out);return out end

-- a whole non-negative number below 1e12 as an integer, else nil (a boolean is not a number)
local function int(v)
  if type(v)=='boolean' then return nil end
  local x=canon.number(v)
  if type(x)~='number' or x~=x or x<0 or x>=1e12 then return nil end
  return math.floor(x)
end
M.int=int

function M.k_of(v)
  if type(v)=='string' and string.find(v,'^[0-9][0-9]?$') then v=tonumber(v) end
  if type(v)~='number' or v%1~=0 or v<M.K_MIN or v>M.K_MAX then return M.K_DEFAULT end
  return v
end

local function line_ok(s)
  if type(s)~='string' then return false end
  local rest=s
  local prefix,tail=string.match(s,'^([a-z]+):(.*)$')
  if prefix then if #prefix>16 then return false end;rest=tail end
  local g,i=string.match(rest,'^([0-9]+)_([0-9]+)$')
  return g~=nil and #g<=9 and #i<=9
end

function M.key(tunnel_id,profile)
  if type(tunnel_id)~='number' or tunnel_id%1~=0 or tunnel_id<0 or tunnel_id>=1e9 then return nil end
  if not line_ok(profile) then return nil end
  return string.format('%d',tunnel_id)..':'..profile
end

function M.detail_of(v)
  if type(v)=='string' and #v<=M.DETAIL_MAX and string.find(v,'^[%w .,:;_()/+%%%-]*$') then return v end
  return ''
end

local function entry(raw,name)
  if not is_dict(raw) then return nil end
  local tid,profile=raw.tunnel_id,raw.profile
  if M.key(tid,profile)~=name or not PROTOCOLS[raw.protocol] then return nil end
  local streak=is_list(raw.streak) and raw.streak or {}
  local times=canon.array({})
  for i=math.max(1,#streak-M.K_MAX+1),#streak do local x=int(streak[i]);if x~=nil then times[#times+1]=x end end
  local evidence=canon.object()
  local raw_ev=is_dict(raw.evidence) and raw.evidence or {}
  for _,code in ipairs(M.EVIDENCE) do
    local e=raw_ev[code]
    if is_dict(e) then
      local count,first,last=int(e.count),int(e.first),int(e.last)
      if count and count~=0 and first~=nil and last~=nil and first<=last then
        evidence[code]=canon.object({count=count,first=first,last=last,detail=M.detail_of(e.detail)})
      end
    end
  end
  -- a12-70 codes audit (server_health.py: the meaning): a streak of WG-SERVER-HOST-SHARED only starts again, the evidence stays
  local only_shared=evidence[M.HOST_SHARED]~=nil
  for _,code in ipairs(M.EVIDENCE) do if code~=M.HOST_SHARED and evidence[code]~=nil then only_shared=false end end
  if only_shared and #times>0 then times=canon.array({}) end
  return canon.object({tunnel_id=tid,protocol=raw.protocol,profile=profile,last_ok=n0(int(raw.last_ok)),last_fail=n0(int(raw.last_fail)),
    streak=times,total=int(raw.total) or 0,notified=n0(int(raw.notified)),evidence=evidence})
end

function M.load(text)
  local ok,value=pcall(function() return canon.decode(text) end)
  if not ok or type(text)~='string' then value=nil end
  local servers=canon.object()
  local raw=is_dict(value) and is_dict(value.servers) and value.servers or {}
  for _,name in ipairs(sorted_keys(raw)) do
    local e=entry(raw[name],name)
    if e~=nil then servers[name]=e end
  end
  local out=canon.object({v=1,k=M.k_of(is_dict(value) and value.k or nil),servers=servers})
  if is_dict(value) and value.auth_k~=nil then out.auth_k=M.k_of(value.auth_k) end  -- a12-70 (server_health.load)
  return out
end

function M.encode(state) return canon.encode(state) end

local function num(v) if v==nil or v==NULL then return nil end;return v end
local function recent(e) return math.max(num(e.last_ok) or 0,num(e.last_fail) or 0) end

function M.prune(state,now)
  local servers=state.servers
  for _,name in ipairs(sorted_keys(servers)) do
    local e=servers[name]
    if now-recent(e)>M.KEEP then servers[name]=nil
    elseif #e.streak==0 then
      for _,code in ipairs(sorted_keys(e.evidence)) do
        if now-e.evidence[code].last>M.EVIDENCE_KEEP then e.evidence[code]=nil end
      end
    end
  end
  local names=sorted_keys(servers)
  if #names>M.MAX_SERVERS then
    table.sort(names,function(a,b)
      local ea,eb=servers[a],servers[b]
      local fa,fb=#ea.streak>0 and 0 or 1,#eb.streak>0 and 0 or 1
      if fa~=fb then return fa<fb end
      local ra,rb=recent(ea),recent(eb)
      if ra~=rb then return ra>rb end
      return a<b
    end)
    for i=M.MAX_SERVERS+1,#names do servers[names[i]]=nil end
  end
  return state
end

local function new(tunnel_id,protocol,profile)
  return canon.object({tunnel_id=tunnel_id,protocol=protocol,profile=profile,last_ok=NULL,last_fail=NULL,streak=canon.array({}),total=0,
    notified=NULL,evidence=canon.object()})
end

-- -> state, streak length after it (nil: invalid input, nothing changed)
function M.fail(state,tunnel_id,protocol,profile,code,now,detail)
  local name,t=M.key(tunnel_id,profile),int(now)
  if name==nil or not PROTOCOLS[protocol] or not IS_EVIDENCE[code] or t==nil then return state,nil end
  local e=state.servers[name] or new(tunnel_id,protocol,profile)
  e.protocol=protocol
  if num(e.last_fail)~=nil and t-e.last_fail>M.WINDOW then e.streak=canon.array({}) end
  local s=canon.array({});for _,x in ipairs(e.streak) do s[#s+1]=x end;s[#s+1]=t
  local keep=canon.array({});for i=math.max(1,#s-M.K_MAX+1),#s do keep[#keep+1]=s[i] end
  e.streak=keep;e.last_fail=t;e.total=e.total+1
  local ev=e.evidence[code] or canon.object({count=0,first=t,last=t,detail=''})
  ev.count=ev.count+1;ev.last=t
  local d=M.detail_of(detail)
  if d~='' then ev.detail=d end
  e.evidence[code]=ev
  state.servers[name]=e
  M.prune(state,t)
  return state,#e.streak
end

-- -> state, changed, streak length before it
function M.ok(state,tunnel_id,protocol,profile,now,refresh)
  refresh=refresh or 0
  local name,t=M.key(tunnel_id,profile),int(now)
  if name==nil or not PROTOCOLS[protocol] or t==nil then return state,false,0 end
  local e=state.servers[name]
  if e~=nil and refresh>0 and #e.streak==0 and num(e.last_ok)~=nil and t-e.last_ok>=0 and t-e.last_ok<refresh then return state,false,0 end
  e=e or new(tunnel_id,protocol,profile)
  local before=#e.streak
  e.protocol=protocol;e.last_ok=t;e.streak=canon.array({})
  state.servers[name]=e
  M.prune(state,t)
  return state,true,before
end

function M.dead(e,k) return #e.streak>=k end

-- a12-71 (Nano a1270 X2; server_health.fresh_ok): the server's last success is younger than `fresh` s and no failure came after it
function M.fresh_ok(io_,tunnel_id,profile,now,fresh)
  fresh=fresh or M.PROBE_FRESH
  local ok,res=pcall(function()
    local name=M.key(tunnel_id,profile)
    local e=name~=nil and M.read(io_).servers[name] or nil
    local lo=e~=nil and num(e.last_ok) or nil
    if lo==nil or type(now)~='number' or now-lo<0 or now-lo>fresh then return false end
    local lf=num(e.last_fail)
    return lf==nil or lf<lo
  end)
  return ok and res==true
end
-- a12-72e (A2; Python: server_health.last_ok): the time of the server's last success, or nil
function M.last_ok(io_,tunnel_id,profile)
  local ok,res=pcall(function()
    local name=M.key(tunnel_id,profile)
    local e=name~=nil and M.read(io_).servers[name] or nil
    return e~=nil and num(e.last_ok) or nil
  end)
  if ok then return res end
  return nil
end
-- owner 23.11 (server_health.fresh_fail): the server's last failure is younger than `fresh` s and no success came after it (known dead)
function M.fresh_fail(io_,tunnel_id,profile,now,fresh)
  fresh=fresh or M.PROBE_FRESH
  local ok,res=pcall(function()
    local name=M.key(tunnel_id,profile)
    local e=name~=nil and M.read(io_).servers[name] or nil
    local lf=e~=nil and num(e.last_fail) or nil
    if lf==nil or type(now)~='number' or now-lf<0 or now-lf>fresh then return false end
    local lo=num(e.last_ok)
    return lo==nil or lo<lf
  end)
  return ok and res==true
end
function M.since(e,k) if M.dead(e,k) then return e.streak[k] end;return nil end  -- the k-th failure of the streak

function M.plural_ru(n)
  if (n%10==2 or n%10==3 or n%10==4) and not (n%100==12 or n%100==13 or n%100==14) then return 'раза' end
  return 'раз'
end

function M.times_text(ev,lang)
  local n=ev.count
  if n==1 then return lang=='ru' and '1 раз' or 'once' end
  local hours=math.max(1,math.floor((ev.last-ev.first+3599)/3600))
  if lang=='ru' then return string.format('%d %s за %d ч',n,M.plural_ru(n),hours) end
  return string.format('%d times in %d h',n,hours)
end

local function digits_of(d,pattern,most)
  local x=string.match(d,pattern)
  if x~=nil and #x>=1 and #x<=most then return x end
  return nil
end

function M.say(code,ev,lang)
  local d=type(ev.detail)=='string' and ev.detail or ''
  local ping=digits_of(d,'^ping ([0-9]+) ms$',5) or digits_of(d,'^ping ([0-9]+) ms;',5)
  local wait=digits_of(d,'^([0-9]+) s$',4)
  local ru=lang=='ru'
  local text=(d~='' and wait==nil and digits_of(d,'^ping ([0-9]+) ms$',5)==nil) and d or ''
  local s
  if code==M.SILENT or code==M.LOADED then  -- a12-70 (server_health.say)
    local counts=string.gsub(string.gsub(d,'^ping [0-9]+ ms; ',''),'^ping [0-9]+ ms$','')
    if code==M.SILENT then
      s=ru and 'пробное рукопожатие WireGuard (до 12 с): после двух попыток от сервера не пришло ни одного пакета'
        or 'test WireGuard handshake (up to 12 s): after two attempts not one packet came from the server'
    else
      s=ru and 'пробное рукопожатие WireGuard 12 с: сервер отвечал только cookie (перегружен), рукопожатия не было'
        or 'test WireGuard handshake for 12 s: the server answered only with cookies (under load), no handshake'
    end
    if ping then s=s..(ru and (', хотя ping отвечает ('..ping..' мс)') or (', although ping answers ('..ping..' ms)')) end
    if counts~='' then s=s..' ['..counts..']' end
  elseif code==M.NO_ANSWER then
    if ru then s='пробное рукопожатие WireGuard с временного интерфейса: ответа нет за 5 с'..(ping and (', хотя ping отвечает ('..ping..' мс)') or '')
    else s='test WireGuard handshake from a temporary interface: no answer within 5 s'..(ping and (', although ping answers ('..ping..' ms)') or '') end
  elseif code==M.NO_HANDSHAKE then
    local n=wait or '20'
    s=ru and ('после смены на этот сервер рукопожатие WireGuard не пришло за '..n..' с, прежний сервер возвращён')
      or ('after a change to this server no WireGuard handshake came within '..n..' s; the previous server is back')
  elseif code==M.HOST_SHARED then
    s=ru and 'этот хост уже текущий сервер другого канала с тем же ключом (один ключ — один сервер)'
      or 'this host is already the current server of another channel with the same key (one key, one server)'
  elseif code==M.AUTH_FAILED then
    s=ru and 'сервер OpenVPN ответил AUTH_FAILED: вход с вашим логином не принят' or 'the OpenVPN server answered AUTH_FAILED: the sign-in with your login was refused'
    if text~='' then s=s..(ru and (' (причина: «'..text..'»)') or (' (reason: «'..text..'»)')) end
  elseif code==M.TLS_FAILED then
    s=ru and 'TLS-рукопожатие с сервером OpenVPN не завершилось' or 'the TLS handshake with the OpenVPN server did not complete'
    if text~='' then s=s..(ru and (' (журнал: «'..text..'»)') or (' (log: «'..text..'»)')) end
  else
    local n=wait or tostring(M.OVPN_WAIT)
    s=ru and ('OpenVPN не подключился к этому серверу за '..n..' с') or ('OpenVPN did not connect to this server within '..n..' s')
  end
  return s..' — '..M.times_text(ev,lang)
end

function M.coded(code)
  local c=M.CODES[code]
  return canon.object({code=code,vpn=c[1],number=c[2],title_ru=c[3],title_en=c[4]})
end

local function country(v) if type(v)=='string' and string.find(v,'^[A-Za-z][A-Za-z]$') then return string.lower(v) end;return nil end
local function host(v) if type(v)=='string' and #v<=253 and string.find(v,'^[%w][%w%.:%-]*$') then return v end;return nil end
local function ms(v) local x=int(v);if x~=nil and x<=60000 then return x end;return nil end

function M.view(state,picked,now,k,allow_other)
  k=M.k_of(k);if not is_dict(allow_other) then allow_other={} end
  local servers=is_dict(state) and is_dict(state.servers) and state.servers or {}
  local tunnels={}
  local rows=is_dict(picked) and is_list(picked.tunnels) and picked.tunnels or {}
  for _,row in ipairs(rows) do
    local tid=is_dict(row) and row.tunnel_id or nil
    if type(tid)=='number' and tid%1==0 and tunnels[tid]==nil then
      local cands={}
      for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do if is_dict(c) and type(c.profile)=='string' then cands[#cands+1]=c end end
      tunnels[tid]={protocol=PROTOCOLS[row.protocol] and row.protocol or nil,interface=type(row.interface)=='string' and row.interface or nil,candidates=cands}
    end
  end
  local by_tunnel,tids={},{}
  for _,name in ipairs(sorted_keys(servers)) do
    local e=servers[name]
    if M.dead(e,k) then
      if by_tunnel[e.tunnel_id]==nil then by_tunnel[e.tunnel_id]={};tids[#tids+1]=e.tunnel_id end
      local list=by_tunnel[e.tunnel_id];list[#list+1]=e
    end
  end
  table.sort(tids)
  local out,total=canon.array({}),0
  for _,tid in ipairs(tids) do
    local info=tunnels[tid] or {candidates={}}
    local cands=info.candidates
    local function cand(profile) for _,c in ipairs(cands) do if c.profile==profile then return c end end;return nil end
    local items=canon.array({})
    for _,e in ipairs(by_tunnel[tid]) do
      local c=cand(e.profile) or {}
      local own=country(c.country)
      local codes=sorted_keys(e.evidence)
      table.sort(codes,function(a,b) local la,lb=e.evidence[a].last,e.evidence[b].last;if la~=lb then return la>lb end;return a<b end)
      local evidence=canon.array({})
      for _,code in ipairs(codes) do
        local ev=e.evidence[code]
        local item=M.coded(code)
        item.count=ev.count;item.first=ev.first;item.last=ev.last;item.detail=ev.detail
        item.say_ru=M.say(code,ev,'ru');item.say_en=M.say(code,ev,'en')
        evidence[#evidence+1]=item
      end
      local alts,hidden={},0
      for _,a in ipairs(cands) do
        local p=a.profile
        if p~=e.profile then
          local h=servers[M.key(tid,p) or '']
          if not (h~=nil and M.dead(h,k)) then
            local worked=nil
            if h~=nil and num(h.last_ok)~=nil and now-h.last_ok>=0 and now-h.last_ok<=M.WORKED_FRESH and #h.streak==0 then worked=h.last_ok end
            if worked~=nil or a.alive==true then
              local ac=country(a.country)
              if own~=nil and ac~=own and allow_other[string.format('%d',tid)]~=true then hidden=hidden+1
              else
                alts[#alts+1]={profile=p,country=ac,endpoint=host(a.endpoint),latency_ms=(a.alive==true) and ms(a.latency_ms) or nil,
                  last_ok=worked,why=worked~=nil and 'worked' or 'ping',same_country=own==nil or ac==own}
              end
            end
          end
        end
      end
      table.sort(alts,function(x,y)
        local sx,sy=x.same_country and 0 or 1,y.same_country and 0 or 1
        if sx~=sy then return sx<sy end
        local wx,wy=x.why=='worked' and 0 or 1,y.why=='worked' and 0 or 1
        if wx~=wy then return wx<wy end
        local ox,oy=-(x.last_ok or 0),-(y.last_ok or 0)
        if ox~=oy then return ox<oy end
        local lx,ly=x.latency_ms or 60001,y.latency_ms or 60001
        if lx~=ly then return lx<ly end
        return x.profile<y.profile
      end)
      local list=canon.array({})
      for i=1,math.min(#alts,M.ALT_MAX) do
        local a=alts[i]
        list[i]=canon.object({profile=a.profile,country=n0(a.country),endpoint=n0(a.endpoint),latency_ms=n0(a.latency_ms),last_ok=n0(a.last_ok),why=a.why,same_country=a.same_country})
      end
      local advice=M.coded(#list>0 and M.REPLACE or M.NO_ALTERNATIVE)
      if #list>0 then
        local names={}
        for i,a in ipairs(list) do names[i]=a.profile..(a.endpoint~=NULL and (' ('..a.endpoint..')') or '') end
        local joined=table.concat(names,', ')
        advice.say_ru='Замените этот сервер в панели GL.iNet → VPN; работающие замены этого канала: '..joined..'. Сами мы серверы не удаляем.'
        advice.say_en='Replace this server in the GL.iNet panel → VPN; working replacements in this channel: '..joined..'. We never delete servers ourselves.'
      else
        advice.say_ru='Проверенной замены в этом канале нет: добавьте другой сервер в панели GL.iNet → VPN'..(hidden>0 and ' или разрешите другие страны в настройках полосы' or '')..'. Сами мы серверы не удаляем.'
        advice.say_en='There is no proven replacement in this channel: add another server in the GL.iNet panel → VPN'..(hidden>0 and ' or allow other countries in the lane settings' or '')..'. We never delete servers ourselves.'
      end
      advice.alternatives=list;advice.hidden_other_countries=hidden
      local item=M.coded(M.DEAD)
      item.profile=e.profile;item.protocol=e.protocol;item.endpoint=n0(host(c.endpoint));item.country=n0(own)
      item.since=n0(M.since(e,k));item.fails=#e.streak;item.total=e.total;item.last_ok=e.last_ok;item.last_fail=e.last_fail
      item.notified=e.notified;item.evidence=evidence;item.advice=advice
      items[#items+1]=item
    end
    total=total+#items
    out[#out+1]=canon.object({tunnel_id=tid,protocol=info.protocol or items[1].protocol,interface=n0(info.interface),dead=items})
  end
  return canon.object({time=n0(int(now)),k=k,dead_count=total,tunnels=out})
end

function M.allow_other_of(lanes_config)
  local out=canon.object()
  for _,lane in ipairs(is_list(lanes_config) and lanes_config or {}) do
    if is_dict(lane) and type(lane.lane_id)=='number' and lane.lane_id%1==0 and (lane.free_route==1 or lane.free_route==2) then
      out[string.format('%d',lane.lane_id)]=true
    end
  end
  return out
end

function M.due(item,now)
  local n=is_dict(item) and int(item.notified) or nil
  return n==nil or now-n>=M.NOTICE_EVERY or n>now+5
end

function M.code_line(code,lang)
  local c=M.CODES[code]
  return c[1]..' ('..c[2]..') '..code..' — '..(lang=='ru' and c[3] or c[4])
end

function M.telegram_text(tunnel,item,lang)
  local function block(l)
    local ru=l=='ru'
    local proto=({wireguard='WireGuard',openvpn='OpenVPN'})[item.protocol] or '?'
    local where=(ru and 'Канал (туннель GL) ' or 'Channel (GL tunnel) ')..tostring(tunnel.tunnel_id)..', '..proto..(ru and ', сервер ' or ', server ')..tostring(item.profile)
    if type(item.endpoint)=='string' and item.endpoint~='' then where=where..' ('..item.endpoint..')' end
    local lines={M.code_line(M.DEAD,l),where,string.format(ru and 'Подряд неудач: %d. Как мы это поняли:' or 'Failures in a row: %d. How we know:',item.fails or 0)}
    for _,ev in ipairs(is_list(item.evidence) and item.evidence or {}) do
      lines[#lines+1]='• '..M.code_line(ev.code,l)..': '..(ru and ev.say_ru or ev.say_en)
    end
    local adv=is_dict(item.advice) and item.advice or {}
    if M.CODES[adv.code] then lines[#lines+1]=M.code_line(adv.code,l)..': '..tostring(ru and adv.say_ru or adv.say_en) end
    return table.concat(lines,'\n')
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end

function M.notice(view_block,now)
  for _,t in ipairs(is_dict(view_block) and is_list(view_block.tunnels) and view_block.tunnels or {}) do
    for _,item in ipairs(is_list(t.dead) and t.dead or {}) do
      if M.due(item,now) then return t,item end
    end
  end
  return nil
end

-- ---- file I/O over an injected io {read, write, runtime [, persist, log, exec]} ----
function M.path_of(io_)
  local p=type(io_)=='table' and io_.persist or nil
  if type(p)=='string' and p~='' then return p..'/'..M.FILE end
  local r=type(io_)=='table' and io_.runtime or nil
  if type(r)~='string' or string.gsub(r,'/+$','')==M.RUNTIME then return M.PERSIST..'/'..M.FILE end
  return r..'/'..M.FILE
end

function M.read(io_)
  local ok,text=pcall(io_.read,M.path_of(io_))
  return M.load(ok and text or nil)
end

local function save(io_,state)
  local ok,wrote=pcall(io_.write,M.path_of(io_),M.encode(state))
  return ok and wrote~=false
end

local function log(io_,line) if type(io_.log)=='function' then pcall(io_.log,line) end end

local function head(code) local c=M.CODES[code];return c[1]..' ('..c[2]..') '..code end

-- Nano d2 D4 (server_health.remember_k: the meaning)
function M.remember_k(io_,k,auth_k)
  local state=M.read(io_);k=M.k_of(k)
  local a=state.auth_k
  if auth_k~=nil then a=M.k_of(auth_k) end
  if state.k==k and state.auth_k==a then return false end
  state.k=k
  if a~=nil then state.auth_k=a end
  return save(io_,state)
end
-- a12-70 (server_health.auth_k: the meaning)
function M.auth_k(io_)
  local ok,state=pcall(M.read,io_)
  if ok and state.auth_k~=nil then return state.auth_k end
  return M.K_DEFAULT
end

function M.record_fail(io_,tunnel_id,protocol,profile,code,now,detail,k)
  local state=M.read(io_)
  local n
  state,n=M.fail(state,tunnel_id,protocol,profile,code,now,detail)
  if n==nil or not save(io_,state) then return nil end
  log(io_,string.format('%s: tunnel %s %s evidence %s (%d in a row)',head(code),tostring(tunnel_id),profile,code,n))
  if n==(k==nil and state.k or M.k_of(k)) then log(io_,string.format('%s: tunnel %s %s after %d failures in a row; replace it in the GL panel (never deleted by Auto)',M.code_line(M.DEAD,'en'),tostring(tunnel_id),profile,n)) end
  return n
end

function M.record_ok(io_,tunnel_id,protocol,profile,now,refresh,k)
  local state=M.read(io_)
  local changed,before
  state,changed,before=M.ok(state,tunnel_id,protocol,profile,now,refresh or 0)
  if not changed then return false end
  if not save(io_,state) then return false end
  if before>=(k==nil and state.k or M.k_of(k)) then log(io_,string.format('%s: tunnel %s %s',M.code_line(M.ALIVE,'en'),tostring(tunnel_id),profile)) end
  return true
end

function M.published_ping(io_,tunnel_id,profile)
  local ok,out=pcall(function()
    local value=canon.decode(io_.read(io_.runtime..'/server-pick.json') or 'null')
    for _,row in ipairs(is_dict(value) and is_list(value.tunnels) and value.tunnels or {}) do
      if is_dict(row) and row.tunnel_id==tunnel_id then
        for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do
          if is_dict(c) and c.profile==profile and c.alive==true and ms(c.latency_ms)~=nil then return string.format('ping %d ms',ms(c.latency_ms)) end
        end
      end
    end
    return ''
  end)
  return ok and out or ''
end

-- a12-70 (server_health.published_host: the meaning)
function M.published_host(io_,tunnel_id,profile)
  local ok,out=pcall(function()
    local value=canon.decode(io_.read(io_.runtime..'/server-pick.json') or 'null')
    for _,row in ipairs(is_dict(value) and is_list(value.tunnels) and value.tunnels or {}) do
      if is_dict(row) and row.tunnel_id==tunnel_id then
        for _,c in ipairs(is_list(row.candidates) and row.candidates or {}) do
          if is_dict(c) and c.profile==profile then
            for _,k in ipairs({'endpoint','address'}) do if host(c[k]) then return c[k] end end
          end
        end
      end
    end
    return nil
  end)
  if ok then return out end
  return nil
end

function M.probe_effect(protocol,verdict)
  if protocol~='wireguard' and protocol~='openvpn' then return nil end
  if verdict=='ok' then  -- a12-69 (server_health.probe_effect): the OpenVPN check opens no session, its 'ok' is no evidence
    if protocol=='wireguard' then return 'ok',nil,'' end
    return nil
  end
  if protocol=='wireguard' then
    -- a12-70: the 12 s probe with the nft counter; the old 5 s code (052) is never recorded any more
    if verdict=='silent' then return 'fail',M.SILENT,'' end
    if verdict=='loaded' then return 'fail',M.LOADED,'' end
    if verdict=='neighbour' then return nil end  -- codes audit a12-70: our own other channel holds the host, no evidence
    return nil
  end
  local detail=string.format('%d s',M.OVPN_PROBE_WAIT)
  -- a12-71 (server_health.probe_effect): rc 1 of the OpenVPN connect test is 'silent' since a12-70; 'no-answer' is the old name
  if verdict=='silent' or verdict=='no-answer' then return 'fail',M.NO_CONNECT,detail end
  if verdict=='auth-failed' then return 'fail',M.AUTH_FAILED,detail end
  if verdict=='tls-error' then return 'fail',M.TLS_FAILED,detail end
  return nil
end

-- a12-70 (server_health.probe_detail: the meaning)
function M.probe_detail(ping,counts)
  local parts={}
  for _,x in ipairs({ping,counts}) do if type(x)=='string' and x~='' and M.detail_of(x)==x then parts[#parts+1]=x end end
  return string.sub(table.concat(parts,'; '),1,M.DETAIL_MAX)
end
function M.note_probe(io_,tunnel,profile,verdict,now,counts)
  pcall(function()
    local tid,protocol=tunnel.tunnel_id,tunnel.protocol
    local kind,code,detail=M.probe_effect(protocol,verdict)
    if kind==nil then return end
    if kind=='ok' then M.record_ok(io_,tid,protocol,profile,now)
    else M.record_fail(io_,tid,protocol,profile,code,now,(code==M.SILENT or code==M.LOADED) and M.probe_detail(M.published_ping(io_,tid,profile),counts) or detail) end
  end)
end

function M.ovpn_code(text,interface) return (M.ovpn_scan(text,interface)) end

-- a12-70 (server_health.reason_text: the meaning; shared cases 'reason')
function M.reason_text(line,code)
  if type(line)~='string' or line=='' then return '' end
  local text
  local at=string.find(line,'AUTH_FAILED',1,true)
  if code==M.AUTH_FAILED and at then
    local tail=string.sub(line,at+#'AUTH_FAILED')
    tail=string.gsub(string.gsub(tail,'^[,: ]+',''),'%s+$','')
    text='AUTH_FAILED'..(tail~='' and (' '..tail) or '')
  else
    text=string.match(line,'%]: (.*)$') or line
  end
  text=string.gsub(text,'[^A-Za-z0-9 .,:;_()/+%%%-]',' ')
  text=string.gsub(string.gsub(string.gsub(text,' +',' '),'^ ',''),' $','')
  text=string.sub(text,1,M.DETAIL_MAX)
  return (string.gsub(text,' +$',''))
end

function M.ovpn_scan(text,interface)
  local lines={}
  for l in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    l=string.gsub(l,'\r$','')
    -- a12-69 (server_health.ovpn_code): GL's clients log with the tag «ovpnclient<N>[pid]:» (--syslog <interface>)
    if string.find(string.lower(l),'openvpn',1,true) or string.find(l,'ovpnclient%d+%[%d+%]:') then lines[#lines+1]=l end
  end
  if type(interface)=='string' and interface~='' then
    -- a12-69 (Nano a1269 X1; server_health.ovpn_code): interface names are whole tokens (ovpnclient1 is not ovpnclient10); a line
    -- naming only OTHER interfaces never counts, a line naming none (a generic openvpn line) counts unless this one has own lines
    local function names(l) local s={};local n=false;for x in string.gmatch(l,'ovpnclient%d+') do s[x]=true;n=true end;return s,n end
    local own,generic={},{}
    for _,l in ipairs(lines) do
      local s,n=names(l)
      if s[interface] then own[#own+1]=l elseif not n then generic[#generic+1]=l end
    end
    if #own>0 then lines=own else lines=generic end
  end
  local found,line,auth=M.NO_CONNECT,'',''
  for i=math.max(1,#lines-M.LOG_LINES+1),#lines do
    local l=lines[i]
    if string.find(l,'AUTH_FAILED',1,true) or string.find(l,'auth-failure',1,true) then
      found,line=M.AUTH_FAILED,l
      if string.find(l,'AUTH_FAILED',1,true) then auth=l end  -- a12-70: the server's own line beats «SIGTERM[soft,auth-failure]»
    elseif string.find(l,'TLS Error',1,true) or string.find(l,'TLS handshake failed',1,true) or string.find(l,'TLS key negotiation failed',1,true) then found,line=M.TLS_FAILED,l end
  end
  if found==M.AUTH_FAILED and auth~='' then line=auth end
  return found,M.reason_text(line,found)
end

function M.ovpn_reason(io_,interface) return (M.ovpn_reason_full(io_,interface)) end
function M.ovpn_reason_full(io_,interface)
  local ok,rc,out=pcall(io_.exec,{'logread','-l',tostring(M.LOG_LINES)},5)
  if not ok then return M.NO_CONNECT,'' end
  return M.ovpn_scan(rc==0 and out or '',interface)
end

-- a12-69 (server_health.change_evidence: the meaning): the evidence code of a rolled back change, or nil (the server answered)
function M.change_evidence(protocol,reason,shook)
  if protocol=='wireguard' then if shook==true then return nil end;return M.NO_HANDSHAKE end
  if protocol~='openvpn' then return nil end
  -- a12-70 NANO-A (Nano a1269 X1): a tunnel that came up has passed TLS and auth with THIS server - an AUTH_FAILED / TLS line in
  -- `logread -l` is then an older line of the same ovpnclientN (the previous failed change): never evidence against this one
  if shook==true then return nil end
  if reason==M.AUTH_FAILED or reason==M.TLS_FAILED then return reason end
  return M.NO_CONNECT
end

-- a12-70 (server_health.change_verdict / note_change_failed: the meaning) -> code (nil: no evidence), detail
function M.change_verdict(io_,pending,shook)
  local ok,code,detail=pcall(function()
    local protocol=pending.protocol
    if protocol=='wireguard' then return M.change_evidence(protocol,nil,shook==true),string.format('%d s',pending.wait or 20) end
    if protocol=='openvpn' then
      local reason,text=M.ovpn_reason_full(io_,pending.interface)
      local c=M.change_evidence(protocol,reason,shook==true)
      if (c==M.AUTH_FAILED or c==M.TLS_FAILED) and text~='' then return c,text end
      return c,string.format('%d s',pending.wait or M.OVPN_WAIT)
    end
    return nil,''
  end)
  if not ok then return nil,'' end
  return code,detail or ''
end
function M.note_change_failed(io_,pending,now,shook,verdict)
  local ok,code,detail=pcall(function()
    local c,d
    if type(verdict)=='table' and verdict[2]~=nil then c,d=verdict[1],verdict[2] else c,d=M.change_verdict(io_,pending,shook) end
    if c then M.record_fail(io_,pending.tunnel_id,pending.protocol,pending.line,c,now,d) end
    return c,d
  end)
  if not ok then return nil,'' end
  return code,detail or ''
end

-- Nano d1 X1 (server_health.changed_since: the meaning)
function M.changed_since(io_,tunnel_id,stamp)
  local ok,out=pcall(function()
    local state=canon.decode(io_.read(io_.runtime..'/server-pick-state.json') or '{}')
    local last=is_dict(state) and is_dict(state.last) and state.last[string.format('%d',tunnel_id)] or nil
    local t=is_dict(last) and int(last.time) or nil
    return t~=nil and (stamp==nil or t>=stamp)
  end)
  if not ok then return true end
  return out
end

function M.monitor_ok(io_,picked,rows,now)
  pcall(function()
    local healthy,any={},false
    for _,r in ipairs(type(rows)=='table' and rows or {}) do
      if type(r)=='table' and r.code==NULL and type(r.interface)=='string' then healthy[r.interface]=true;any=true end
    end
    if not any or not is_dict(picked) then return end
    local state,changed=nil,false
    for _,t in ipairs(is_list(picked.tunnels) and picked.tunnels or {}) do
      if is_dict(t) and type(t.interface)=='string' and healthy[t.interface] and type(t.current)=='string' then
        if state==nil then state=M.read(io_) end
        local e=state.servers[M.key(t.tunnel_id,t.current) or '']
        local stamp=int(picked.time)
        if not (e~=nil and num(e.last_fail)~=nil and (stamp==nil or e.last_fail>=stamp)) and not M.changed_since(io_,t.tunnel_id,stamp) then
          local c
          state,c=M.ok(state,t.tunnel_id,t.protocol,t.current,now,M.OK_REFRESH)
          changed=changed or c
        end
      end
    end
    if changed then save(io_,state) end
  end)
end

function M.still_due(io_,tunnel_id,profile,now)
  local e=M.read(io_).servers[M.key(tunnel_id,profile) or '']
  return e~=nil and M.due(e,now)
end

function M.mark_notified(io_,tunnel_id,profile,now)
  local state=M.read(io_)
  local e,t=state.servers[M.key(tunnel_id,profile) or ''],int(now)
  if e==nil or t==nil then return false end
  e.notified=t
  return save(io_,state)
end

return M
