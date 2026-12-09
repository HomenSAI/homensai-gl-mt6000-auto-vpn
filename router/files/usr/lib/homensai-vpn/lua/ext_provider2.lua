-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_provider2.lua: «Внешние причины», group A (A6-A10; A1-A5 are ext_provider of the framework branch) (a12-70, owner
-- 22.11.2026; contract EXT-CONTRACT.md). Python twin: ext_provider2.py (the docstring there lists every input); shared cases
-- router/tests/ext2_cases.json. Only REPORTS. A6 PROVIDER-API-BAD, A7 PROVIDER-SERVER-RETIRED, A8 PROVIDER-KEY-REJECTED,
-- A9 PROVIDER-TUNNEL-DNS, A10 PROVIDER-ENDPOINT-MOVED. State: fixed-size rings + references to the last pass health.
local L=require('ext2_lib')
local canon=require('canon')
local NULL=canon.null
local M={}
M.GROUP='A';M.NAME='provider2'
M.API_MIN=3;M.API_SPAN=1800;M.API_HIGH=6;M.GARBAGE_MIN=2;M.GARBAGE_WHY={garbage=true,rejected=true}
M.GONE_MAX=8;M.SERVERS_MAX=8
M.KEY_MIN=4;M.KEY_HIGH=6;M.KEY_FRESH=3600;M.SILENT='WG-SERVER-SILENT';M.CHECK_KEY_MIN=3;M.CHECK_MAX=8
M.REACH={ok=true,auth_failed=true,loaded=true}
M.DNS_MIN=3;M.DNS_HIGH=6
M.EP_MAX=8;M.EP_MEDIUM=2
local API,RETIRED,KEY,DNS,ENDPOINT='PROVIDER-API-BAD','PROVIDER-SERVER-RETIRED','PROVIDER-KEY-REJECTED','PROVIDER-TUNNEL-DNS','PROVIDER-ENDPOINT-MOVED'
M.PATTERNS={API,RETIRED,KEY,DNS,ENDPOINT}
-- @texts begin (generated from the Python twin)
M.CODES=L.make_codes({
  ['PROVIDER-API-BAD']={'100','Вероятно, сервис списка серверов VPN-провайдера не работает','The VPN provider server-list service is likely down'},
  ['PROVIDER-SERVER-RETIRED']={'101','Вероятно, сервер выведен провайдером из работы','A server was likely taken out of service by the provider'},
  ['PROVIDER-KEY-REJECTED']={'102','Вероятно, ключ или аккаунт VPN больше не принимается','The VPN key or account is likely no longer accepted'},
  ['PROVIDER-TUNNEL-DNS']={'103','Вероятно, DNS провайдера внутри туннеля не отвечает','The provider DNS inside the tunnel likely does not answer'},
  ['PROVIDER-ENDPOINT-MOVED']={'104','Вероятно, сервер провайдера сменил адрес','A provider server likely changed its address'},
})
M.TEXTS={
  ['PROVIDER-API-BAD']={
    'Сервис списка серверов провайдера не ответил или ответил неправильно {fails} раз подряд за {hours} ч (ответов-мусора: {garbage}). Интернет при этом работает, значит, вероятно, сбой на стороне провайдера.',
    'The provider server-list service failed or answered wrongly {fails} times in a row over {hours} h (garbage answers: {garbage}). The internet works meanwhile, so the fault is likely on the provider side.',
    'Auto продолжает работать по последнему хорошему списку серверов. Проверьте статус сервиса на сайте провайдера; если долго, напишите в его поддержку.',
    'Auto keeps working with the last good server list. Check the service status on the provider website; if it lasts, contact its support.',
  },
  ['PROVIDER-SERVER-RETIRED']={
    'Серверов из ваших настроек нет в списке провайдера или они отключены: {count} (нет в списке: {missing}, технология выключена: {tech_off}, не в сети: {offline}). Вероятно, провайдер вывел их на обслуживание или убрал.',
    'Servers of your settings are missing from the provider list or switched off: {count} (not listed: {missing}, technology off: {tech_off}, offline: {offline}). The provider likely put them into maintenance or removed them.',
    'Auto выбирает другие серверы. Замените эти серверы в настройках или включите автоматический выбор сервера.',
    'Auto picks other servers. Replace these servers in the settings or turn on automatic server choice.',
  },
  ['PROVIDER-KEY-REJECTED']={
    'Ни один сервер WireGuard не отвечает на наш ключ: молчат {silent}, ответили {answered}, интернет при этом работает. Вероятно, ключ отозван или срок аккаунта у провайдера истёк.',
    'No WireGuard server answers our key: {silent} silent, {answered} answered, while the internet works. The key was likely revoked or the provider account expired.',
    'Auto переходит на другие протоколы, если они есть. Проверьте оплату аккаунта на сайте провайдера и создайте новый ключ WireGuard, затем импортируйте его.',
    'Auto moves to other protocols if there are any. Check the account payment on the provider website and create a new WireGuard key, then import it.',
  },
  ['PROVIDER-TUNNEL-DNS']={
    'Туннель работает, но DNS провайдера внутри него не ответил {fails} раз подряд: сайты не открываются по именам. Вероятно, сбой DNS у провайдера.',
    'The tunnel works, but the provider DNS inside it did not answer {fails} times in a row: sites do not open by name. A provider DNS fault is likely.',
    'Auto ничего не переключает из-за этого. Включите в настройках другой DNS для VPN или сообщите провайдеру.',
    'Auto switches nothing because of it. Set another DNS for the VPN in the settings or tell the provider.',
  },
  ['PROVIDER-ENDPOINT-MOVED']={
    'Сервер отвечает не с того адреса, что в настройках: {count} сервер(ов). Вероятно, провайдер сменил адрес сервера.',
    'A server answers from another address than configured: {count} server(s). The provider likely changed the server address.',
    'Обновите конфигурацию этого сервера у провайдера и импортируйте её заново.',
    'Download this server configuration from the provider again and re-import it.',
  },
}
-- @texts end

function M.new_state()
  return {wan_ok=nil,health=nil,api_t=nil,api_fails=0,api_first=nil,api_garbage=0,gone={},dns_t=nil,dns_fails=0,dns_first=nil,
    ep_t=nil,eps={},checks={},reach=nil}
end

local function find(ring,host) for _,r in ipairs(ring) do if r[1]==host then return r end end return nil end
local function drop(ring,host) for i=#ring,1,-1 do if ring[i][1]==host then table.remove(ring,i) end end end
local function nonempty(x) return type(x)=='string' and x~='' end

local function pass(s,t,e)
  local status=L.obj(e.status);local inp=L.obj(status.ext_inputs)
  s.wan_ok=nil;if type(e.wan_ok)=='boolean' then s.wan_ok=e.wan_ok end
  s.health=(type(e.health)=='table' and e.health~=NULL) and e.health or nil
  local api=L.obj(inp.api);local at=L.num(api.t)
  if at~=nil and at~=s.api_t and type(api.ok)=='boolean' then
    s.api_t=at
    if api.ok then s.api_fails=0;s.api_first=nil;s.api_garbage=0
    elseif s.wan_ok~=false then
      s.api_fails=s.api_fails+1
      if s.api_first==nil then s.api_first=at end
      if M.GARBAGE_WHY[api.why] then s.api_garbage=s.api_garbage+1 end
    end
    local srv=L.list(inp.servers) or {}
    for i=1,math.min(#srv,M.SERVERS_MAX) do
      local row=L.obj(srv[i]);local host=row.host
      if nonempty(host) then
        local why=nil
        if row.listed==false then why='missing' elseif row.tech==false then why='tech_off' elseif row.online==false then why='offline' end
        local r=find(s.gone,host)
        if why==nil then drop(s.gone,host)
        elseif r~=nil then r[2]=why;r[4]=r[4]+1
        else L.push(s.gone,{host,why,at,1},M.GONE_MAX) end
      end
    end
  end
  local dns=L.obj(inp.tunnel_dns);local dt=L.num(dns.t)
  if dt~=nil and dt~=s.dns_t and dns.tunnel_ok==true and type(dns.ok)=='boolean' then
    s.dns_t=dt
    if dns.ok then s.dns_fails=0;s.dns_first=nil
    else s.dns_fails=s.dns_fails+1;if s.dns_first==nil then s.dns_first=dt end end
  end
  local et=L.num(inp.endpoints_t);local eps=L.list(inp.endpoints)
  if et~=nil and et~=s.ep_t and eps then
    s.ep_t=et
    for i=1,math.min(#eps,M.SERVERS_MAX) do
      local row=L.obj(eps[i])
      if nonempty(row.host) and nonempty(row.expected) and nonempty(row.seen) then
        local r=find(s.eps,row.host)
        if row.expected==row.seen then drop(s.eps,row.host)
        elseif r~=nil then r[2]=r[2]+1
        else L.push(s.eps,{row.host,1,et},M.EP_MAX) end
      end
    end
  end
end

function M.observe(state,event)
  local e=L.obj(event);local t=L.num(e.t)
  if t==nil then return end
  if e.kind=='pass' then pass(state,t,e)
  elseif e.kind=='check_result' then
    local step=L.obj(e.step)
    if M.REACH[e.verdict] then state.reach=t end  -- a server answered (even a refusal): the internet works
    if step.kind=='wireguard' and (e.verdict=='ok' or e.verdict=='silent') then
      L.push(state.checks,{t,e.verdict=='ok' and 1 or 0,L.str(step.host) or ''},M.CHECK_MAX)
    end
  end
end

local function starts(s,p) return string.sub(s,1,#p)==p end

local function wg(health,now)
  local servers=L.obj(L.obj(health).servers);local keys={}
  for k in pairs(servers) do keys[#keys+1]=k end
  table.sort(keys)
  local silent,answered={},0
  for _,k in ipairs(keys) do
    local e=L.obj(servers[k]);local ev=L.obj(L.obj(e.evidence)[M.SILENT])
    local last=L.num(ev.last);local ok=L.num(e.last_ok)
    local name=L.str(e.profile) or tostring(k)
    local isw=last~=nil or not (starts(name,'openvpn') or starts(name,'ovpn'))
    if isw then
      if ok~=nil and now-ok>=0 and now-ok<M.KEY_FRESH then answered=answered+1
      elseif last~=nil and now-last>=0 and now-last<M.KEY_FRESH then silent[#silent+1]={L.num(ev.first) or last,name} end
    end
  end
  return silent,answered
end

function M.detect(state,now)
  local s=state;local out={}
  local function add(alias,conf,since,ev,servers) out[#out+1]=L.finding(M.GROUP,M.CODES,alias,conf,since,nil,ev,servers or {},M.TEXTS) end
  -- A6
  local f=s.api_fails
  if s.api_first~=nil and ((f>=M.API_MIN and now-s.api_first>=M.API_SPAN) or s.api_garbage>=M.GARBAGE_MIN) then
    add(API,f>=M.API_HIGH and 2 or 1,s.api_first,{fails=f,garbage=s.api_garbage,hours=math.floor((now-s.api_first)/3600)})
  end
  -- A7
  if #s.gone>0 then
    local hi,since,names,c={false},nil,{},{missing=0,tech_off=0,offline=0}
    for _,r in ipairs(s.gone) do
      if r[4]>=2 then hi[1]=true end
      if since==nil or r[3]<since then since=r[3] end
      names[#names+1]=r[1];c[r[2]]=c[r[2]]+1
    end
    table.sort(names)
    add(RETIRED,hi[1] and 2 or 1,since,{count=#s.gone,missing=c.missing,tech_off=c.tech_off,offline=c.offline},names)
  end
  -- A8
  local key=false
  if s.wan_ok==true and s.health~=nil then
    local silent,answered=wg(s.health,now)
    if answered==0 and #silent>=M.KEY_MIN then
      local since,names=nil,{}
      for _,x in ipairs(silent) do if since==nil or x[1]<since then since=x[1] end;names[#names+1]=x[2] end
      table.sort(names)
      add(KEY,#silent>=M.KEY_HIGH and 2 or 1,since,{silent=#silent,answered=0},names);key=true
    end
  end
  -- Nano X1/X2: only fresh steps, and only while the internet is proven (wan_ok or another server answered in the check)
  local c={}
  for _,x in ipairs(s.checks) do if now-x[1]>=0 and now-x[1]<M.KEY_FRESH then c[#c+1]=x end end
  local reach=s.wan_ok==true or (s.reach~=nil and now-s.reach>=0 and now-s.reach<M.KEY_FRESH)
  if reach and #c>=M.CHECK_KEY_MIN and not key then
    local oks,set,names=0,{},{}
    for _,x in ipairs(c) do oks=oks+x[2];if x[3]~='' and not set[x[3]] then set[x[3]]=true;names[#names+1]=x[3] end end
    table.sort(names)
    if oks==0 then add(KEY,1,c[1][1],{silent=#c,answered=0},names) end
  end
  -- A9
  if s.dns_fails>=M.DNS_MIN then add(DNS,s.dns_fails>=M.DNS_HIGH and 2 or 1,s.dns_first,{fails=s.dns_fails}) end
  -- A10
  if #s.eps>0 then
    local med,since,names=false,nil,{}
    for _,r in ipairs(s.eps) do
      if r[2]>=M.EP_MEDIUM then med=true end
      if since==nil or r[3]<since then since=r[3] end
      names[#names+1]=r[1]
    end
    table.sort(names)
    add(ENDPOINT,med and 1 or 0,since,{count=#s.eps},names)
  end
  return out
end

return M
