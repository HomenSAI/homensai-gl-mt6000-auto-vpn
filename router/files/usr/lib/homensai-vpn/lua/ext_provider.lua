-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_provider.lua: «Внешние причины», group A «VPN-провайдер» A1-A5. Twin of ext_provider.py (the Python header describes the
-- five patterns, their thresholds and the negatives; shared cases router/tests/ext_provider_cases.json, contract
-- the internal design notes: new_state / observe / detect). Only REPORTS: never switches anything.
-- State: fixed size - the refusal ring (AUTH_MAX), the one-shot check servers (CHECK_MAX), REFERENCES to the last pass objects.
local canon=require('canon')
local NULL=canon.null
local M={}
M.GROUP='A';M.NAME='provider'
M.WINDOW=600;M.CLUSTER=10;M.REACCEPT=600;M.AUTH_KEEP=1800;M.AUTH_MAX=32;M.NEAR=1;M.SESSION_MIN=2;M.SILENT_MIN=2;M.LOADED_MIN=2
M.FRESH=3600;M.ANSWER_FRESH=7*3600;M.OUTAGE_WINDOW=600;M.OUTAGE_MIN=3;M.OUTAGE_SHARE=60;M.CHECK_MAX=6
M.HOSTS_DEFAULT=2;M.HOSTS_MIN=2;M.HOSTS_MAX=5
M.SILENT='WG-SERVER-SILENT';M.LOADED='WG-SERVER-LOADED'
M.LOGIN_RATE='PROVIDER-LOGIN-RATE-LIMIT';M.SESSION_LIMIT='PROVIDER-ACCOUNT-SESSION-LIMIT';M.SILENT_KEY='PROVIDER-SERVER-SILENT-TO-KEY'
M.OVERLOADED='PROVIDER-SERVER-OVERLOADED';M.OUTAGE='PROVIDER-WIDE-OUTAGE'
M.PATTERNS={M.LOGIN_RATE,M.SESSION_LIMIT,M.SILENT_KEY,M.OVERLOADED,M.OUTAGE}
M.LETTER={[M.LOGIN_RATE]='A1',[M.SESSION_LIMIT]='A2',[M.SILENT_KEY]='A3',[M.OVERLOADED]='A4',[M.OUTAGE]='A5'}
M.AREA='VPN-EXT-';M.NUMERIC='005-016-'
M.CONFIDENCE={[0]='low',[1]='medium',[2]='high'}
M.CHECK_VERDICTS={ok=true,silent=true,loaded=true,auth_failed=true,no_connect=true}

local function int(v) if type(v)=='number' and v%1==0 and v>=0 and v<2^53 then return v end;return nil end
local function isd(v) return type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_array(v) end
local function isl(v) return type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) end
local function host_ok(v) return type(v)=='string' and #v<=253 and string.find(v,'^[%w][%w%.:_%-]*$')~=nil end
function M.name_of(v) if type(v)=='string' and #v<=40 and string.find(v,'^[%w][%w ._:+%-]*$') then return v end;return nil end
local name_of=M.name_of
local function sorted_keys(t) local k={};for key in pairs(t) do if type(key)=='string' then k[#k+1]=key end end;table.sort(k);return k end
local function uniq_sorted(list) local s,out={},{};for _,x in ipairs(list) do if not s[x] then s[x]=true;out[#out+1]=x end end;table.sort(out);return out end
local function first8(list) local out=canon.array({});for i=1,math.min(#list,8) do out[i]=list[i] end;return out end
local function nn(v) if v==nil then return NULL end;return v end
M.int,M.isd,M.isl,M.host_ok=int,isd,isl,host_ok

-- the setting provider_check_hosts (P1: different refused hosts within 10 min): HOSTS_MIN..HOSTS_MAX, else HOSTS_DEFAULT
function M.hosts_of(v)
  if type(v)=='string' and #v<=2 and string.find(v,'^[0-9]+$') then v=tonumber(v) end
  if int(v)==nil or v<M.HOSTS_MIN or v>M.HOSTS_MAX then return M.HOSTS_DEFAULT end
  return v
end

local function near(r) return r.used~=nil and r.limit~=nil and r.used>=r.limit-M.NEAR end

local function servers_of(health)
  local out={}
  local s=isd(health) and health.servers or nil
  if not isd(s) then return out end
  for _,k in ipairs(sorted_keys(s)) do if isd(s[k]) then out[#out+1]=s[k] end end
  return out
end

local function providers(picked)
  local out={}
  local rows=isd(picked) and picked.tunnels or nil
  for _,row in ipairs(isl(rows) and rows or {}) do
    if isd(row) and int(row.tunnel_id) then out[row.tunnel_id]=name_of(row.provider) end
  end
  return out
end

local function evidence(e,code,now)
  local all=isd(e.evidence) and e.evidence or {}
  local ev=all[code]
  if not isd(ev) or int(ev.count)==nil or int(ev.last)==nil or not (now-ev.last>=0 and now-ev.last<M.FRESH) then return nil end
  return ev
end
local function ok_since(e,t) return int(e.last_ok)~=nil and e.last_ok>=t end

-- A1 (P1) + A2 (P2) from the refusals of the window
local function login(ctx)
  local state,now=ctx.state,ctx.now
  local rows={}
  for _,r in ipairs(state.auth) do if now-r.t>=0 and now-r.t<M.WINDOW then rows[#rows+1]=r end end
  if #rows==0 then return {} end
  local out={}
  local below={};for _,r in ipairs(rows) do if not near(r) then below[#below+1]=r end end
  local bh={};for _,r in ipairs(below) do bh[#bh+1]=r.host end
  local hosts=uniq_sorted(bh)
  local gap=nil
  for i=2,#below do local g=below[i].t-below[i-1].t;if gap==nil or g<gap then gap=g end end
  -- the one-shot check spaces its logins CHECK_GAP s apart (the rate limit itself): no cluster rule there (ctx.cluster nil)
  if #hosts>=ctx.hosts_min and gap~=nil and (ctx.cluster==nil or gap<=ctx.cluster) then
    local back=0
    for _,e in ipairs(servers_of(ctx.health)) do
      local ev=isd(e.evidence) and e.evidence['OVPN-SERVER-AUTH-FAILED'] or nil
      if e.protocol=='openvpn' and isd(ev) and int(ev.last) and now-ev.last>=0 and now-ev.last<M.WINDOW+M.REACCEPT
        and int(e.last_ok) and e.last_ok-ev.last>0 and e.last_ok-ev.last<=M.REACCEPT then back=back+1 end
    end
    local used,limit=nil,nil
    for _,r in ipairs(below) do
      if r.used~=nil and (used==nil or r.used>used) then used=r.used end
      if r.limit~=nil and (limit==nil or r.limit>limit) then limit=r.limit end
    end
    local conf=(back>=1 and #hosts>=3) and 2 or ((back>=1 or #hosts>=3) and 1 or 0)
    out[#out+1]={M.LOGIN_RATE,below[1].provider,below[1].t,conf,
      {refusals=#below,hosts=#hosts,gap_s=gap,accepted_again=back,used=nn(used),limit=nn(limit)},first8(hosts)}
  end
  if #rows>=M.SESSION_MIN and #below==0 then
    local full,used,limit,all=true,nil,nil,{}
    for _,r in ipairs(rows) do
      if r.used<r.limit then full=false end
      if used==nil or r.used>used then used=r.used end
      if limit==nil or r.limit>limit then limit=r.limit end
      all[#all+1]=r.host
    end
    local hs=uniq_sorted(all)
    out[#out+1]={M.SESSION_LIMIT,rows[1].provider,rows[1].t,full and 2 or 1,{refusals=#rows,hosts=#hs,used=used,limit=limit},first8(hs)}
  end
  return out
end

-- A3 (P3) + A4 (P4) from the WireGuard probe evidence
local function wireguard(ctx)
  local now=ctx.now
  local names=providers(ctx.picked);local groups={}
  for _,e in ipairs(servers_of(ctx.health)) do
    if e.protocol=='wireguard' and int(e.tunnel_id) then
      local key=names[e.tunnel_id] or ''
      local g=groups[key];if g==nil then g={silent={},loaded={},answer=0};groups[key]=g end
      local s,c=evidence(e,M.SILENT,now),evidence(e,M.LOADED,now)
      if s and s.count>=M.SILENT_MIN and not ok_since(e,s.last) then g.silent[#g.silent+1]={e,s}
      elseif c and c.count>=M.LOADED_MIN and not ok_since(e,c.last) then g.loaded[#g.loaded+1]={e,c}
      elseif int(e.last_ok) and now-e.last_ok>=0 and now-e.last_ok<M.ANSWER_FRESH then g.answer=g.answer+1 end
    end
  end
  local out={}
  local function sums(list)
    local probes,first,profiles=0,nil,{}
    for _,x in ipairs(list) do
      probes=probes+x[2].count
      if first==nil or x[2].first<first then first=x[2].first end
      profiles[#profiles+1]=x[1].profile
    end
    table.sort(profiles)
    return probes,first,profiles
  end
  for _,name in ipairs(sorted_keys(groups)) do
    local g=groups[name]
    if #g.silent>0 and g.answer>=1 then
      local probes,first,profiles=sums(g.silent)
      out[#out+1]={M.SILENT_KEY,name~='' and name or nil,first,(probes>=4 and g.answer>=2) and 2 or 1,
        {servers=#g.silent,probes=probes,answering=g.answer},first8(profiles)}
    end
    if #g.loaded>0 then
      local probes,first,profiles=sums(g.loaded)
      out[#out+1]={M.OVERLOADED,name~='' and name or nil,first,probes>=4 and 2 or 1,{servers=#g.loaded,probes=probes},first8(profiles)}
    end
  end
  return out
end

-- A5 (P5): most servers of one provider failed together while the WAN link is up
local function outage(ctx)
  local now=ctx.now
  if ctx.wan_ok~=true then return {} end
  local names=providers(ctx.picked);local groups={}
  for _,e in ipairs(servers_of(ctx.health)) do
    if int(e.tunnel_id) then
      local f,o=int(e.last_fail),int(e.last_ok)
      local fresh_f=f~=nil and now-f>=0 and now-f<M.OUTAGE_WINDOW
      local fresh_o=o~=nil and now-o>=0 and now-o<M.OUTAGE_WINDOW
      if fresh_f or fresh_o then
        local key=names[e.tunnel_id] or ''
        local g=groups[key];if g==nil then g={seen=0,failed={},ok=0};groups[key]=g end
        g.seen=g.seen+1
        if fresh_f and (o==nil or o<f) then g.failed[#g.failed+1]=e else g.ok=g.ok+1 end
      end
    end
  end
  local out={}
  for _,name in ipairs(sorted_keys(groups)) do
    local g=groups[name];local n=#g.failed
    if n>=M.OUTAGE_MIN and n*100>=M.OUTAGE_SHARE*g.seen and g.ok==0 then
      local first,profiles=nil,{}
      for _,e in ipairs(g.failed) do if first==nil or e.last_fail<first then first=e.last_fail end;profiles[#profiles+1]=e.profile end
      table.sort(profiles)
      out[#out+1]={M.OUTAGE,name~='' and name or nil,first,n>=5 and 2 or 1,{failed=n,seen=g.seen},first8(profiles)}
    end
  end
  return out
end

-- the empty state: 'auth' the refusal ring, 'check' the one-shot servers (nil outside a check), 'last' the last pass
function M.new_state() return {auth={},check=nil,last=nil} end

local function account(picked)
  local rows=isd(picked) and picked.accounts or nil
  for _,a in ipairs(isl(rows) and rows or {}) do
    if isd(a) and int(a.openvpn) and a.openvpn>0 then return a end
  end
  return nil
end

local function by_t_host(a,b) if a.t~=b.t then return a.t<b.t end;return a.host<b.host end

function M.observe(state,event)
  if not isd(event) or int(event.t)==nil then return end
  local now=event.t
  if event.kind=='pass' then
    local picked=isd(event.picked) and event.picked or nil
    local acc=account(picked);local settings=isd(event.settings) and event.settings or {}
    local used=acc and int(acc.used) or nil;local limit=acc and int(acc.limit) or nil
    local provider=acc and name_of(acc.account) or nil
    local seen={};for _,r in ipairs(state.auth) do seen[r.t..'\0'..r.host]=true end
    local keep={}
    for _,r in ipairs(state.auth) do if now-r.t>=0 and now-r.t<M.AUTH_KEEP then keep[#keep+1]=r end end
    local recent=isl(event.auth_recent) and event.auth_recent or {}
    for i=1,math.min(#recent,256) do
      local r=recent[i]
      if isd(r) and int(r.t) and host_ok(r.host) and not seen[r.t..'\0'..r.host] and now-r.t>=0 and now-r.t<M.AUTH_KEEP then
        keep[#keep+1]={t=r.t,host=r.host,provider=provider,used=used,limit=limit};seen[r.t..'\0'..r.host]=true
      end
    end
    table.sort(keep,by_t_host)
    local ring={};for i=math.max(1,#keep-M.AUTH_MAX+1),#keep do ring[#ring+1]=keep[i] end
    state.auth=ring
    state.last={health=isd(event.health) and event.health or nil,picked=picked,wan_ok=event.wan_ok,
      hosts_min=M.hosts_of(settings.provider_check_hosts),cluster=M.CLUSTER}
    return
  end
  if event.kind=='check_result' then
    local step,v=event.step,event.verdict
    if not isd(step) or (step.kind~='wireguard' and step.kind~='openvpn') or int(step.tunnel_id)==nil or type(v)~='string' or not M.CHECK_VERDICTS[v] then return end
    if not host_ok(step.profile) then return end
    if state.check==nil then state.check={servers={},count=0,tunnels={},budget=isd(event.budget) and event.budget or nil,wan_ok=true} end
    local c=state.check
    if event.wan_ok==false then c.wan_ok=false end  -- Nano 06bfd8c3 X2: the WAN fell during the check: never A5
    local name=string.format('%d:%s',step.tunnel_id,step.profile)
    if c.servers[name]==nil and c.count>=M.CHECK_MAX then return end
    c.tunnels[step.tunnel_id]=name_of(step.provider) or false
    local e=c.servers[name]
    if e==nil then
      e={tunnel_id=step.tunnel_id,protocol=step.kind,profile=step.profile,evidence={}};c.servers[name]=e;c.count=c.count+1
    end
    if v=='ok' then e.last_ok=now;return end
    e.last_fail=now
    local code=({silent=M.SILENT,loaded=M.LOADED,auth_failed='OVPN-SERVER-AUTH-FAILED'})[v] or 'OVPN-SERVER-NO-CONNECT'
    -- one silent / cookie-only probe already holds >= 2 initiations (stand X1): it counts as SILENT_MIN / LOADED_MIN
    e.evidence[code]={count=(v=='silent' and M.SILENT_MIN) or (v=='loaded' and M.LOADED_MIN) or 1,first=now,last=now}
    if v=='auth_failed' then
      local b=c.budget or {}
      state.auth[#state.auth+1]={t=now,host=host_ok(step.host) and step.host or step.profile,provider=name_of(step.provider),used=int(b.used),limit=int(b.limit)}
      while #state.auth>M.AUTH_MAX do table.remove(state.auth,1) end
    end
  end
end

-- the findings of the contract (shared cases 'detect') in the order of PATTERNS
function M.detect(state,now)
  local ctx
  if state.check~=nil then
    local c=state.check;local tunnels={}
    local ids={};for k in pairs(c.tunnels) do ids[#ids+1]=k end;table.sort(ids)
    for _,k in ipairs(ids) do tunnels[#tunnels+1]={tunnel_id=k,provider=c.tunnels[k] or nil} end
    ctx={state=state,health={servers=c.servers},picked={tunnels=tunnels},now=now,wan_ok=c.wan_ok~=false,hosts_min=M.HOSTS_DEFAULT,cluster=nil}
  elseif state.last~=nil then
    local l=state.last
    ctx={state=state,health=l.health,picked=l.picked,now=now,wan_ok=l.wan_ok,hosts_min=l.hosts_min,cluster=l.cluster}
  else
    ctx={state=state,health=nil,picked=nil,now=now,wan_ok=nil,hosts_min=M.HOSTS_DEFAULT,cluster=M.CLUSTER}
  end
  local first={}
  for _,list in ipairs({login(ctx),wireguard(ctx),outage(ctx)}) do
    for _,f in ipairs(list) do if first[f[1]]==nil then first[f[1]]=f end end
  end
  local out=canon.array({})
  for _,p in ipairs(M.PATTERNS) do
    local f=first[p]
    if f then
      local code,t=M.CODES[p],M.TEXTS[p]
      local ev=canon.object({});for k,v in pairs(f[5]) do ev[k]=v end
      out[#out+1]=canon.object({group=M.GROUP,pattern=p,code=p,db=code[1],numeric=code[2],confidence=M.CONFIDENCE[f[4]],
        since=math.min(f[3],now),subject=nn(f[2]),evidence=ev,servers=f[6],
        explain=canon.object({ru=t[1][1]..' '..t[1][2],en=t[2][1]..' '..t[2][2]}),
        advice=canon.object({ru='Что делает Auto: '..t[1][3]..' Что можете сделать вы: '..t[1][4],en='What Auto does: '..t[2][3]..' What you can do: '..t[2][4]})})
    end
  end
  return out
end

-- ---- codes and texts: generated from ext_provider.py (an internal generator), byte-identical --------
-- @@GENERATED@@
M.CODES={
  ["PROVIDER-LOGIN-RATE-LIMIT"]={"VPN-EXT-001","005-016-001","Вероятно, VPN-провайдер ограничивает частоту входов","The VPN provider likely limits the login rate"},
  ["PROVIDER-ACCOUNT-SESSION-LIMIT"]={"VPN-EXT-002","005-016-002","Вероятно, исчерпан лимит подключений аккаунта VPN","The VPN account connection limit is likely reached"},
  ["PROVIDER-SERVER-SILENT-TO-KEY"]={"VPN-EXT-003","005-016-003","Вероятно, сервер провайдера не отвечает на наш ключ","A provider server likely ignores our key"},
  ["PROVIDER-SERVER-OVERLOADED"]={"VPN-EXT-004","005-016-004","Вероятно, сервер провайдера перегружен","A provider server is likely overloaded"},
  ["PROVIDER-WIDE-OUTAGE"]={"VPN-EXT-005","005-016-005","Вероятно, сбой у VPN-провайдера: не отвечают многие серверы","Likely a VPN provider outage: many servers fail"},
}
M.TEXTS={
  ["PROVIDER-LOGIN-RATE-LIMIT"]={{"Сервер VPN отказал во входе (AUTH_FAILED) на нескольких разных серверах за короткое время, хотя подключений аккаунта меньше лимита. Отказы идут кучками, а тот же сервер через несколько минут снова пускает.",
    "Вероятно, VPN-провайдер ограничивает частоту или серию входов (по аккаунту, серверу или IP — со стороны роутера не видно). Пароль верный: иначе отказывали бы все серверы всегда.",
    "Auto делает паузу 2 мин после отказа, не наказывает серверы при отказах на разных хостах, не перебирает серверы подряд и останавливает клиент полосы на паузу, чтобы прошивка не повторяла вход каждые 7 с.",
    "Предпочитайте WireGuard (у него этой проблемы нет); держите в пулах OpenVPN серверы, которые реже отказывают; не подключайте один аккаунт на много устройств одновременно."},
   {"The VPN refused the login (AUTH_FAILED) on several different servers within a short time although the account has fewer connections than its limit. The refusals come in clusters and the same server accepts again a few minutes later.",
    "Most likely the VPN provider limits the login rate or burst (per account, server or IP - the router cannot see which). The password is right: otherwise every server would refuse every time.",
    "Auto pauses 2 min after a refusal, penalises no server when different hosts refuse, never cycles servers in a row and holds the lane client so that the firmware stops retrying every 7 s.",
    "Prefer WireGuard (it has no such problem); keep OpenVPN servers that refuse less often; avoid many simultaneous devices on one account."}},
  ["PROVIDER-ACCOUNT-SESSION-LIMIT"]={{"Отказы во входе (AUTH_FAILED) приходят только тогда, когда подключений аккаунта столько же, сколько разрешает лимит, или на одно меньше.",
    "Вероятно, у аккаунта VPN заняты все подключения: наши туннели и ваши другие устройства (телефон, другой роутер).",
    "Auto не открывает пробных подключений сверх лимита и 30 мин не открывает новых сессий OpenVPN; серверы не наказываются.",
    "Отключите VPN на других устройствах этого аккаунта или поправьте «Лимит подключений аккаунта» и «Занято другими устройствами»."},
   {"Login refusals (AUTH_FAILED) come only while the account has as many connections as its limit allows, or one fewer.",
    "Most likely every connection of the VPN account is taken: our tunnels plus your other devices (a phone, another router).",
    "Auto opens no test connection beyond the limit and no new OpenVPN session for 30 min; no server is penalised.",
    "Disconnect the VPN on other devices of this account or correct «Account connection limit» and «Used by other devices»."}},
  ["PROVIDER-SERVER-SILENT-TO-KEY"]={{"Сервер WireGuard не прислал ни одного пакета на несколько пробных рукопожатий, а другие серверы того же провайдера с тем же ключом отвечают.",
    "Вероятно, этот сервер провайдера не принимает наш ключ (ключ не разослан на сервер, сервер в обслуживании или отбрасывает трафик). Со стороны роутера причину не видно.",
    "Auto не выбирает этот сервер, пока он молчит, и показывает его в «Серверы, которые не проходят проверку».",
    "Замените сервер в панели GL.iNet → VPN на другой этого провайдера; если молчат многие — обновите конфигурацию WireGuard у провайдера."},
   {"A WireGuard server sent not a single packet to several test handshakes while other servers of the same provider answer the same key.",
    "Most likely this provider server does not accept our key (the key is not on that server, the server is in maintenance or drops the traffic). The router cannot see the cause.",
    "Auto does not pick this server while it is silent and lists it under «Servers failing their checks».",
    "Replace the server in the GL.iNet panel → VPN with another one of this provider; if many are silent, renew the WireGuard configuration at the provider."}},
  ["PROVIDER-SERVER-OVERLOADED"]={{"Сервер WireGuard на пробные рукопожатия отвечает только cookie (просьбой повторить позже) и не завершает рукопожатие.",
    "Вероятно, сервер провайдера перегружен: WireGuard отвечает cookie, когда сервер под нагрузкой.",
    "Auto не выбирает этот сервер, пока он отвечает только cookie; через время он может снова работать.",
    "Обычно ничего делать не нужно. Если это повторяется днями — замените сервер в панели GL.iNet → VPN."},
   {"A WireGuard server answers test handshakes only with a cookie (a request to retry later) and never completes the handshake.",
    "Most likely the provider server is overloaded: WireGuard answers with a cookie when the server is under load.",
    "Auto does not pick this server while it answers only with a cookie; it may work again later.",
    "Usually nothing to do. If it repeats for days, replace the server in the GL.iNet panel → VPN."}},
  ["PROVIDER-WIDE-OUTAGE"]={{"Большинство серверов одного провайдера не прошли проверку в одни и те же минуты, а подключение роутера к интернету (WAN) при этом есть.",
    "Вероятно, сбой на стороне VPN-провайдера (авария, обслуживание или блокировка его сети).",
    "Auto держит рабочий канал, если он есть, и не наказывает серверы за общий сбой сверх обычных правил.",
    "Проверьте страницу состояния провайдера; если сбой долгий — добавьте канал другого провайдера."},
   {"Most servers of one provider failed their checks in the same minutes while this router's Internet connection (WAN) is up.",
    "Most likely an outage on the VPN provider side (an incident, maintenance or a block of its network).",
    "Auto holds a working channel if there is one and penalises no server for a common outage beyond the usual rules.",
    "Check the provider's status page; if the outage lasts, add a channel of another provider."}},
}
-- @@END-GENERATED@@
return M
