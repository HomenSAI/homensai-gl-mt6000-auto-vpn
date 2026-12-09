-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_gl.lua: «Внешние причины», group D, the GL firmware (a12-70, owner 22.11.2026; contract the internal design notes).
-- Python twin: ext_gl.py (the docstring there lists every input); shared cases router/tests/ext2_cases.json.
-- Only REPORTS, never switches. D1 GL-WORKER-BUSY-LONG, D2 GL-OVPN-LOGIN-STORM, D3 GL-RULES-REWRITTEN, D4 GL-SCRIPTS-CHANGED,
-- D5 GL-SETTINGS-CHANGED-OUTSIDE, D6 GL-RPC-OVERLOADED. State: fixed-size rings only.
local L=require('ext2_lib')
local M={}
M.GROUP='D';M.NAME='gl'
M.BUSY_LONG=600;M.BUSY_HIGH=1800;M.BUSY_DAY=86400;M.BUSY_EPISODES=3;M.EP_MAX=8
M.STORM_WINDOW=300;M.STORM_N=10;M.STORM_HIGH=30;M.HELD_N=5;M.AUTH_MAX=32;M.OURS_ALLOW=2
M.OUR_GRACE=60;M.OURS_MAX=8
M.REWRITE_WINDOW=3600;M.REWRITE_MIN=2;M.REWRITE_HIGH=4;M.REWRITE_MAX=16
M.HASH_SHOW=7*86400
M.CFG_WINDOW=86400;M.CFG_MEDIUM=2;M.CFG_HIGH=4;M.CFG_MAX=16
M.RPC_WINDOW=600;M.RPC_MIN=3;M.RPC_HIGH=6;M.RPC_MAX=16
M.OUTSIDE_CODES={['PAIR-EXTERNAL-CONFIG-CHANGE']=true,['PAIR-OUTSIDE-CHANGE-ADOPTED']=true,['PAIR-OUTSIDE-CHANGE-HELD']=true}
M.HELD_CODE='OVPN-AUTH-CLIENT-HELD';M.BUSY_CODE='VENDOR-WORKER-BUSY'
local BUSY,STORM,REWRITE,SCRIPTS,OUTSIDE,RPC='GL-WORKER-BUSY-LONG','GL-OVPN-LOGIN-STORM','GL-RULES-REWRITTEN','GL-SCRIPTS-CHANGED','GL-SETTINGS-CHANGED-OUTSIDE','GL-RPC-OVERLOADED'
M.PATTERNS={BUSY,STORM,REWRITE,SCRIPTS,OUTSIDE,RPC}
-- @texts begin (generated from the Python twin)
M.CODES=L.make_codes({
  ['GL-WORKER-BUSY-LONG']={'070','Вероятно, скрипты прошивки GL надолго заняты','The GL firmware scripts are likely busy for a long time'},
  ['GL-OVPN-LOGIN-STORM']={'071','Вероятно, клиент OpenVPN прошивки GL повторяет вход без остановки','The GL firmware OpenVPN client likely repeats its login non-stop'},
  ['GL-RULES-REWRITTEN']={'072','Вероятно, прошивка GL переписывает правила маршрутизации','The GL firmware likely rewrites the routing rules'},
  ['GL-SCRIPTS-CHANGED']={'073','Скрипты прошивки GL изменились (вероятно, обновление прошивки)','The GL firmware scripts changed (likely a firmware update)'},
  ['GL-SETTINGS-CHANGED-OUTSIDE']={'074','Вероятно, настройки VPN меняются снаружи (приложение или облако GL)','VPN settings are likely changed from outside (GL app or cloud)'},
  ['GL-RPC-OVERLOADED']={'075','Вероятно, служба управления роутером перегружена','The router management service is likely overloaded'},
})
M.TEXTS={
  ['GL-WORKER-BUSY-LONG']={
    'Скрипты прошивки GL заняты уже {busy_min} мин подряд (долгих периодов за сутки: {episodes}). Пока они заняты, переключить канал нельзя. Вероятно, прошивка выполняет долгую задачу или зависла: это прошивка, а не продукт.',
    'The GL firmware scripts have been busy for {busy_min} min in a row (long spells in a day: {episodes}). While they are busy the channel cannot be switched. The firmware is likely running a long task or stuck: this is the firmware, not the product.',
    'Auto ждёт, когда скрипты GL освободятся, и ничего не ломает. Если так часто: перезагрузите роутер, обновите прошивку GL или напишите в поддержку GL.',
    'Auto waits until the GL scripts are free and breaks nothing. If this is frequent: reboot the router, update the GL firmware or contact GL support.',
  },
  ['GL-OVPN-LOGIN-STORM']={
    'Клиент OpenVPN прошивки GL получил отказ во входе {fails} раз за {window_min} мин (примерно раз в {gap_s} с; удержаний продуктом: {held}). Вероятно, так быстро повторяет вход сама прошивка; провайдер может временно заблокировать аккаунт.',
    'The GL firmware OpenVPN client got {fails} login refusals in {window_min} min (about one every {gap_s} s; product holds: {held}). The firmware itself likely repeats the login this fast; the provider may lock the account for a while.',
    'Auto не добавляет свои входы, пока идёт шторм. Проверьте логин и пароль OpenVPN в настройках провайдера, отключите лишние профили OpenVPN в интерфейсе GL.',
    'Auto adds no logins of its own during the storm. Check the OpenVPN login and password at the provider, turn off unused OpenVPN profiles in the GL interface.',
  },
  ['GL-RULES-REWRITTEN']={
    'Прошивка GL перезагрузила брандмауэр или поменяла порядок правил маршрутизации {rewrites} раз за {window_min} мин без участия продукта. Вероятно, это делает прошивка (её служба VPN или правила), и продукт восстанавливает свои правила после неё.',
    'The GL firmware reloaded the firewall or reordered the routing rules {rewrites} times in {window_min} min without the product. The firmware (its VPN service or rules) likely does it, and the product restores its rules after it.',
    'Auto восстанавливает свои правила. Не меняйте VPN-политики в интерфейсе GL, пока работает Auto; если повторяется, обновите прошивку GL.',
    'Auto restores its rules. Do not change VPN policies in the GL interface while Auto runs; if it repeats, update the GL firmware.',
  },
  ['GL-SCRIPTS-CHANGED']={
    'Хэш скриптов прошивки GL изменился (версия прошивки изменилась: {firmware_changed}). Вероятно, прошивку обновили: продукт проверял старые скрипты.',
    'The hash of the GL firmware scripts changed (firmware version changed: {firmware_changed}). The firmware was likely updated: the product was checked against the old scripts.',
    'Продукт продолжает работать с проверками готовности. Проверьте, что версия прошивки поддерживается (README), и при сбоях переустановите продукт.',
    'The product keeps running with its readiness checks. Check that the firmware version is supported (README) and reinstall the product if something fails.',
  },
  ['GL-SETTINGS-CHANGED-OUTSIDE']={
    'Настройки VPN изменились снаружи продукта {changes} раз за сутки. Вероятно, их меняет приложение GL, облако GL (GoodCloud) или кто-то в интерфейсе GL.',
    'VPN settings changed outside the product {changes} times in a day. The GL app, the GL cloud (GoodCloud) or someone in the GL interface likely changes them.',
    'Auto принимает или удерживает такие изменения по своим правилам. Отключите управление VPN из облака GL и приложения, если не пользуетесь им.',
    'Auto adopts or holds such changes by its rules. Turn off VPN control from the GL cloud and app if you do not use it.',
  },
  ['GL-RPC-OVERLOADED']={
    'Служба управления роутером (rpcd/ubus) не ответила {timeouts} раз из {calls} запросов за 10 мин. Вероятно, роутер перегружен другими службами или прошивкой.',
    'The router management service (rpcd/ubus) did not answer {timeouts} of {calls} calls in 10 min. The router is likely overloaded by other services or the firmware.',
    'Auto повторяет запросы позже. Закройте лишние вкладки интерфейса GL, отключите ненужные службы, перезагрузите роутер.',
    'Auto retries later. Close extra GL interface tabs, turn off unneeded services, reboot the router.',
  },
}
-- @texts end

function M.new_state()
  return {seen=0,busy_since=nil,eps={},auth={},held={},auth_total=nil,ours={},rewrites={},fw_total=nil,policy_foreign=false,
    hash=nil,hash_fw=nil,changed=nil,cfg={},cfg_last=nil,rpc={},rpc_total=nil,rpc_to_total=nil,our_last=nil,vo_seen=0}
end

local function pass(s,t,status)
  status=L.obj(status);local inp=L.obj(status.ext_inputs)
  local ours=L.num(inp.our_write_t)
  if ours~=nil and ours~=s.our_last then s.our_last=ours;L.push(s.ours,ours,M.OURS_MAX) end
  local codes=L.new_codes(s,status)
  -- D1
  local busy=status.code==M.BUSY_CODE or L.obj(status.native_failover).code==M.BUSY_CODE or inp.vendor_busy==true
  if busy and inp.ours_busy~=true then
    if s.busy_since==nil then s.busy_since=t end
  elseif s.busy_since~=nil then
    if t-s.busy_since>=M.BUSY_LONG then L.push(s.eps,{s.busy_since,t},M.EP_MAX) end
    s.busy_since=nil
  end
  -- D2
  local d=L.delta(s,'auth_total',inp.gl_auth_total)
  if d>0 and L.near(t,s.ours,M.OUR_GRACE) then d=math.max(0,d-M.OURS_ALLOW) end
  if d>0 then L.push(s.auth,{t,d},M.AUTH_MAX) end
  for _,c in ipairs(codes) do
    if c[2]==M.HELD_CODE then L.push(s.held,c[1],M.AUTH_MAX) end
    if M.OUTSIDE_CODES[c[2]] then L.push(s.cfg,c[1],M.CFG_MAX) end
  end
  -- D3
  if L.delta(s,'fw_total',inp.fw_reload_total)>0 then L.push(s.rewrites,t,M.REWRITE_MAX) end
  local pf=inp.policy_foreign==true
  if pf and not s.policy_foreign then L.push(s.rewrites,t,M.REWRITE_MAX) end
  s.policy_foreign=pf
  -- D4
  local h=inp.gl_hash;local fw=L.str(inp.firmware)
  if type(h)=='string' and h~='' then
    if s.hash==nil then s.hash=h;s.hash_fw=fw
    elseif h==s.hash then s.changed=nil
    elseif s.changed==nil then s.changed={t,fw~=s.hash_fw and 1 or 0}
    elseif t-s.changed[1]>=M.HASH_SHOW then s.hash=h;s.hash_fw=fw;s.changed=nil end
  end
  -- D5
  local cfg=L.num(inp.config_change_t)
  if cfg~=nil and cfg~=s.cfg_last then s.cfg_last=cfg;L.push(s.cfg,cfg,M.CFG_MAX) end
  local vo=L.list(L.obj(status.vendor_observation).events)
  if vo then
    for i=math.max(1,#vo-M.CFG_MAX+1),#vo do
      local e=L.obj(vo[i]);local et=L.num(e.time)
      if et~=nil and et>s.vo_seen and e.previous_profile~=nil and e.previous_profile~=require('canon').null then
        s.vo_seen=et;L.push(s.cfg,et,M.CFG_MAX)
      end
    end
  end
  -- D6
  local calls=L.delta(s,'rpc_total',inp.rpc_total);local tos=L.delta(s,'rpc_to_total',inp.rpc_timeout_total)
  if calls>0 or tos>0 then L.push(s.rpc,{t,calls,tos},M.RPC_MAX) end
end

function M.observe(state,event)
  local e=L.obj(event);local t=L.num(e.t)
  if e.kind=='pass' and t~=nil then pass(state,t,e.status) end
end

function M.detect(state,now)
  local s=state;local out={}
  local function add(alias,conf,since,ev) out[#out+1]=L.finding(M.GROUP,M.CODES,alias,conf,since,nil,ev,{},M.TEXTS) end
  -- D1
  local cur=s.busy_since~=nil and now-s.busy_since or 0
  local eps={}
  for _,e in ipairs(s.eps) do if now-e[2]>=0 and now-e[2]<M.BUSY_DAY then eps[#eps+1]=e end end
  local n=#eps+(cur>=M.BUSY_LONG and 1 or 0)
  local conf=nil
  if cur>=M.BUSY_HIGH then conf=2 elseif cur>=M.BUSY_LONG or n>=M.BUSY_EPISODES then conf=1 end
  if conf then add(BUSY,conf,cur>=M.BUSY_LONG and s.busy_since or eps[1][1],{busy_min=math.floor(cur/60),episodes=n}) end
  -- D2
  local rows={};local fails=0
  for _,r in ipairs(s.auth) do if now-r[1]>=0 and now-r[1]<M.STORM_WINDOW then rows[#rows+1]=r;fails=fails+r[2] end end
  local held=0
  for _,x in ipairs(s.held) do if now-x>=0 and now-x<M.REWRITE_WINDOW then held=held+1 end end
  conf=nil
  if fails>=M.STORM_HIGH then conf=2 elseif fails>=M.STORM_N or (held>0 and fails>=M.HELD_N) then conf=1 end
  if conf then add(STORM,conf,rows[1][1],{fails=fails,window_min=math.floor(M.STORM_WINDOW/60),gap_s=math.floor(M.STORM_WINDOW/fails),held=held}) end
  -- D3
  local rw={}
  for _,x in ipairs(s.rewrites) do if now-x>=0 and now-x<M.REWRITE_WINDOW and not L.near(x,s.ours,M.OUR_GRACE) then rw[#rw+1]=x end end
  if #rw>=M.REWRITE_MIN then add(REWRITE,#rw>=M.REWRITE_HIGH and 2 or 1,rw[1],{rewrites=#rw,window_min=math.floor(M.REWRITE_WINDOW/60)}) end
  -- D4
  local c=s.changed
  if c~=nil and now-c[1]>=0 and now-c[1]<M.HASH_SHOW then add(SCRIPTS,c[2]==1 and 2 or 1,c[1],{firmware_changed=c[2]}) end
  -- D5
  local cf={}
  for _,x in ipairs(s.cfg) do if now-x>=0 and now-x<M.CFG_WINDOW and not L.near(x,s.ours,M.OUR_GRACE) then cf[#cf+1]=x end end
  table.sort(cf)
  if #cf>0 then add(OUTSIDE,#cf>=M.CFG_HIGH and 2 or (#cf>=M.CFG_MEDIUM and 1 or 0),cf[1],{changes=#cf}) end
  -- D6
  local rr={};local calls,tos=0,0
  for _,r in ipairs(s.rpc) do if now-r[1]>=0 and now-r[1]<M.RPC_WINDOW then rr[#rr+1]=r;calls=calls+r[2];tos=tos+r[3] end end
  if tos>=M.RPC_MIN and tos*2>=math.max(calls,tos) then
    add(RPC,tos>=M.RPC_HIGH and 2 or 1,rr[1][1],{timeouts=tos,calls=math.max(calls,tos)})
  end
  return out
end

return M
