-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_uplink.lua: «Внешние причины», group C, the Wi-Fi uplink of a repeater (apcli0) (a12-70, owner 22.11.2026; contract
-- EXT-CONTRACT.md). Python twin: ext_uplink.py; shared cases router/tests/ext2_cases.json. Only REPORTS.
-- Input status.ext_inputs.apcli {up, signal, channel, auth_fail_total}; no block = not a repeater = nothing.
-- C1 UPLINK-WIFI-WEAK, C2 UPLINK-WIFI-CHANGED. State: fixed-size rings only.
local L=require('ext2_lib')
local M={}
M.GROUP='C';M.NAME='uplink'
M.WEAK_DBM=-75;M.BAD_DBM=-82;M.WEAK_SAMPLES=3;M.WEAK_WINDOW=900;M.AP_MAX=16
M.DROP_WINDOW=1800;M.DROP_MIN=3;M.DROP_HIGH=6;M.DROP_MAX=16
M.AUTHF_MIN=2;M.AUTHF_HIGH=5;M.AUTHF_MAX=16;M.CHAN_SHOW=3600;M.CHAN_DROP=120
local WEAK,CHANGED='UPLINK-WIFI-WEAK','UPLINK-WIFI-CHANGED'
M.PATTERNS={WEAK,CHANGED}
-- @texts begin (generated from the Python twin)
M.CODES=L.make_codes({
  ['UPLINK-WIFI-WEAK']={'090','Вероятно, слабый сигнал Wi-Fi от верхнего роутера','The Wi-Fi signal from the upstream router is likely weak'},
  ['UPLINK-WIFI-CHANGED']={'091','Вероятно, верхний роутер сменил канал или пароль Wi-Fi','The upstream router likely changed its Wi-Fi channel or password'},
})
M.TEXTS={
  ['UPLINK-WIFI-WEAK']={
    'Роутер подключён к интернету по Wi-Fi (режим репитера). Сигнал от верхнего роутера {signal} дБм, разрывов связи за 30 мин: {drops}. Вероятно, при таком сигнале связь рвётся, и VPN падает не по вине провайдера.',
    'The router reaches the internet over Wi-Fi (repeater mode). The upstream signal is {signal} dBm, disconnects in 30 min: {drops}. With such a signal the link likely drops, and the VPN fails not because of the provider.',
    'Auto не наказывает VPN-серверы за разрывы Wi-Fi. Поставьте роутер ближе к верхнему роутеру или подключите его кабелем.',
    'Auto does not penalise VPN servers for Wi-Fi drops. Move the router closer to the upstream router or connect it with a cable.',
  },
  ['UPLINK-WIFI-CHANGED']={
    'Верхний роутер отказал в подключении {auth_fails} раз за 30 мин; канал Wi-Fi: был {old_channel}, стал {new_channel}. Вероятно, на верхнем роутере сменили пароль или канал Wi-Fi.',
    'The upstream router refused the connection {auth_fails} times in 30 min; the Wi-Fi channel was {old_channel}, now {new_channel}. The upstream router password or Wi-Fi channel was likely changed.',
    'Проверьте пароль сети в интерфейсе GL (Интернет -> Репитер) и переподключитесь к верхнему роутеру.',
    'Check the network password in the GL interface (Internet -> Repeater) and reconnect to the upstream router.',
  },
}
-- @texts end

function M.new_state() return {ap={},drops={},authf={},auth_total=nil,up=nil,channel=nil,chan=nil} end

local function pass(s,t,status)
  local a=L.obj(L.obj(L.obj(status).ext_inputs).apcli)
  if type(a.up)~='boolean' then return end
  local up=a.up;local sig=L.num(a.signal);local ch=L.num(a.channel)
  if s.up==true and not up then L.push(s.drops,t,M.DROP_MAX) end
  s.up=up
  if up then
    if sig~=nil and sig>-120 and sig<0 then L.push(s.ap,{t,sig},M.AP_MAX) end
    if ch~=nil and ch>0 then
      if s.channel~=nil and ch~=s.channel then s.chan={t,s.channel,ch} end
      s.channel=ch
    end
  end
  local d=L.delta(s,'auth_total',a.auth_fail_total)
  if d>0 then L.push(s.authf,{t,d},M.AUTHF_MAX) end
end

function M.observe(state,event)
  local e=L.obj(event);local t=L.num(e.t)
  if e.kind=='pass' and t~=nil then pass(state,t,e.status) end
end

local function fresh(now,t,win) return now-t>=0 and now-t<win end

function M.detect(state,now)
  local s=state;local out={}
  local sig,vals,drops={},{},{}
  for _,x in ipairs(s.ap) do if fresh(now,x[1],M.WEAK_WINDOW) then sig[#sig+1]=x;vals[#vals+1]=x[2] end end
  for _,x in ipairs(s.drops) do if fresh(now,x,M.DROP_WINDOW) then drops[#drops+1]=x end end
  local med=#sig>=M.WEAK_SAMPLES and L.lower_median(vals) or nil
  local weak=med~=nil and med<=M.WEAK_DBM
  local conf=nil
  if weak then conf=med<=M.BAD_DBM and 2 or 1 end
  if #drops>=M.DROP_MIN then conf=math.max(conf or 0,#drops>=M.DROP_HIGH and 2 or 1) end
  if conf then
    local since=nil
    if weak then since=sig[1][1] end
    if #drops>=M.DROP_MIN and (since==nil or drops[1]<since) then since=drops[1] end
    out[#out+1]=L.finding(M.GROUP,M.CODES,WEAK,conf,since,nil,{signal=L.nz(med),drops=#drops},{},M.TEXTS)
  end
  local af={};local fails=0
  for _,x in ipairs(s.authf) do if fresh(now,x[1],M.DROP_WINDOW) then af[#af+1]=x;fails=fails+x[2] end end
  local ch=(s.chan~=nil and fresh(now,s.chan[1],M.CHAN_SHOW)) and s.chan or nil
  conf=nil
  if fails>=M.AUTHF_MIN then conf=fails>=M.AUTHF_HIGH and 2 or 1 end
  if ch~=nil then
    local dropped=false
    for _,x in ipairs(s.drops) do
      if (ch[1]-x>=0 and ch[1]-x<=M.CHAN_DROP) or (x-ch[1]>=0 and x-ch[1]<=M.CHAN_DROP) then dropped=true end
    end
    conf=math.max(conf or 0,dropped and 1 or 0)
  end
  if conf then
    local since=nil
    if fails>=M.AUTHF_MIN then since=af[1][1] end
    if ch~=nil and (since==nil or ch[1]<since) then since=ch[1] end
    out[#out+1]=L.finding(M.GROUP,M.CODES,CHANGED,conf,since,nil,
      {auth_fails=fails,old_channel=ch and ch[2] or L.nz(nil),new_channel=ch and ch[3] or L.nz(nil)},{},M.TEXTS)
  end
  return out
end

return M
