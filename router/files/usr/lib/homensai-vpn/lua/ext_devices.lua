-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_devices.lua: «Внешние причины», group G (G1: the same VPN account busy with other devices). Twin of ext_devices.py
-- (the Python header describes the rule and the negatives; shared cases router/tests/ext_g1_cases.json). Only REPORTS.
-- State: references to the last pass objects only (constant size).
local canon=require('canon')
local M={}
M.GROUP='G';M.NAME='devices'
M.BUSY='ACCOUNT-BUSY-OTHER-DEVICES'
M.PATTERNS={M.BUSY}
M.AREA='VPN-EXT-';M.NUMERIC='005-016-'
M.CODES={[M.BUSY]={M.AREA..'045',M.NUMERIC..'045','Вероятно, аккаунт VPN занят другими устройствами','The VPN account is likely busy with other devices'}}
M.TEXTS={[M.BUSY]={{ru='VPN-аккаунт отказывает во входе {refusals} раз на {hosts} разных серверах уже {span_s} с, хотя по нашему счёту он не заполнен (наших сессий {ours}, в настройке «занято другими» {other}, лимит {limit}). Вероятно, аккаунт сейчас используют другие устройства.',
                    en='The VPN account refused the login {refusals} times on {hosts} different servers for {span_s} s although by our count it is not full (our sessions {ours}, setting «busy by others» {other}, limit {limit}). Other devices likely use the account now.'},
                   {ru='Auto ничего не переключает по этой причине. Отключите VPN на других устройствах этого аккаунта или увеличьте в настройках число «занято другими».',
                    en='Auto switches nothing for this reason. Disconnect the VPN on other devices of this account or raise the «busy by others» number in the settings.'}}}
M.WINDOW=1800;M.SPAN=600;M.SPAN_HIGH=1200;M.HOSTS_MIN=2;M.HOSTS_HIGH=3;M.REFUSALS_MIN=3;M.NEAR=1;M.AUTH_MAX=32;M.SERVERS_MAX=8
local NULL=canon.null
local function int(v) if type(v)=='number' and v%1==0 and v>=0 and v<2^53 then return v end;return nil end
local function dict(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and v[1]~=nil then return v end;return {} end
local function host(v) if type(v)=='string' and #v<=64 and string.find(v,'^[%w][%w%._:%-]*$') then return v end;return nil end
local function fmt(template,ev)
  return (string.gsub(template,'{([a-z_]+)}',function(k)
    local v=ev[k];if int(v) then return string.format('%d',v) end;if type(v)=='string' then return v end;return '-' end))
end

function M.new_state() return {t=nil,auth=nil,picked=nil,health=nil} end

function M.observe(state,event)
  if type(event)~='table' or event.kind~='pass' or int(event.t)==nil then return end
  local function ref(v) if type(v)=='table' and v~=NULL then return v end;return nil end
  state.t=event.t;state.auth=ref(event.auth_recent);state.picked=ref(event.picked);state.health=ref(event.health)
end

local function account(picked)
  for _,a in ipairs(list(dict(picked).accounts)) do
    if type(a)=='table' and int(a.openvpn) and a.openvpn>0 and int(a.used) and int(a.limit) and a.limit>0 then return a end
  end
  return nil
end

function M.detect(state,now)
  local out=canon.array({})
  local a=account(state.picked)
  if a==nil or a.used>=a.limit-M.NEAR then return out end
  local auth=list(state.auth);local rows={}
  for i=math.max(1,#auth-M.AUTH_MAX+1),#auth do
    local r=auth[i]
    if type(r)=='table' and int(r.t) and host(r.host) and now-r.t>=0 and now-r.t<=M.WINDOW then rows[#rows+1]={r.t,r.host} end
  end
  table.sort(rows,function(x,y) if x[1]~=y[1] then return x[1]<y[1] end;return x[2]<y[2] end)
  local seen,hosts={},{}
  for _,r in ipairs(rows) do if not seen[r[2]] then seen[r[2]]=true;hosts[#hosts+1]=r[2] end end
  table.sort(hosts)
  if #rows<M.REFUSALS_MIN or #hosts<M.HOSTS_MIN then return out end
  local first=rows[1][1];local span=rows[#rows][1]-first
  if span<M.SPAN then return out end
  local servers=dict(dict(state.health).servers)
  for k,e in pairs(servers) do
    if type(k)=='string' and type(e)=='table' and e.protocol=='openvpn' and int(e.last_ok) and e.last_ok>=first then return out end
  end
  local ev={refusals=#rows,hosts=#hosts,span_s=span,ours=int(a.sessions) or NULL,other=int(a.other) or NULL,limit=a.limit}
  local sv=canon.array({});for i,h in ipairs(hosts) do if i<=M.SERVERS_MAX then sv[#sv+1]=h end end
  local t=M.TEXTS[M.BUSY];local evo=canon.object({});for k,v in pairs(ev) do evo[k]=v end
  out[1]=canon.object({group=M.GROUP,pattern=M.BUSY,code=M.BUSY,db=M.CODES[M.BUSY][1],numeric=M.CODES[M.BUSY][2],
    confidence=(span>=M.SPAN_HIGH and #hosts>=M.HOSTS_HIGH) and 'high' or 'medium',since=first,
    subject=host(a.account) or NULL,evidence=evo,servers=sv,
    explain=canon.object({ru=fmt(t[1].ru,ev),en=fmt(t[1].en,ev)}),advice=canon.object({ru=fmt(t[2].ru,ev),en=fmt(t[2].en,ev)})})
  return out
end

return M
