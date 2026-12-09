-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_isp.lua: «Внешние причины», group B (Internet provider / WAN, B1-B7). Twin of ext_isp.py: the same names, rings,
-- integer arithmetic and texts (the Python header describes inputs, thresholds and precedence; shared cases
-- router/tests/ext_g1_cases.json). Only REPORTS: never switches, probes or writes. Fixed-size rings only.
local canon=require('canon')
local M={}
M.GROUP='B';M.NAME='isp'
M.NO_INTERNET='ISP-NO-INTERNET';M.DNS_BROKEN='ISP-DNS-BROKEN';M.BLOCKS_VPN='ISP-BLOCKS-VPN-PROTOCOLS';M.LOSS='ISP-LOSS-LATENCY'
M.MTU='ISP-MTU-BLACK-HOLE';M.PORTAL='ISP-CAPTIVE-PORTAL';M.NTP='ISP-NTP-BLOCKED'
M.PATTERNS={M.NO_INTERNET,M.PORTAL,M.BLOCKS_VPN,M.DNS_BROKEN,M.LOSS,M.MTU,M.NTP}
M.AREA='VPN-EXT-';M.NUMERIC='005-016-'
local RAW={
  [M.NO_INTERNET]={'030','Вероятно, нет интернета у провайдера (WAN)','Likely no Internet from the provider (WAN)'},
  [M.DNS_BROKEN]={'031','Вероятно, сломан DNS интернет-провайдера','The Internet provider DNS is likely broken'},
  [M.BLOCKS_VPN]={'032','Вероятно, интернет-провайдер блокирует VPN-протоколы','The Internet provider likely blocks VPN protocols'},
  [M.LOSS]={'033','Вероятно, потери или задержки у интернет-провайдера','Likely packet loss or delay at the Internet provider'},
  [M.MTU]={'034','Вероятно, у провайдера теряются крупные пакеты (MTU)','The provider likely drops large packets (MTU)'},
  [M.PORTAL]={'035','Вероятно, сеть требует входа через страницу (портал)','The network likely requires a login page (captive portal)'},
  [M.NTP]={'036','Вероятно, время не сверяется: NTP закрыт','The clock likely cannot sync: NTP is blocked'},
}
M.CODES={}
for k,v in pairs(RAW) do M.CODES[k]={M.AREA..v[1],M.NUMERIC..v[1],v[2],v[3]} end
M.TEXTS={
  [M.NO_INTERNET]={{ru='Связь роутера с интернет-провайдером пропала: {bad} проверок подряд без интернета (кабель/линк: {link_down}, шлюз за кабелем: {underlay_fail}). Вероятно, сбой у провайдера или с кабелем/модемом.',
                    en='The router lost its Internet provider link: {bad} checks in a row without Internet (cable/link: {link_down}, gateway behind the cable: {underlay_fail}). Likely a provider fault or a cable/modem problem.'},
                   {ru='Auto ничего не переключает и не наказывает VPN-серверы, пока нет интернета. Проверьте кабель и модем, перезагрузите модем; если не помогло - позвоните провайдеру.',
                    en='Auto switches nothing and does not penalise VPN servers while there is no Internet. Check the cable and the modem, restart the modem; if that does not help, call the provider.'}},
  [M.DNS_BROKEN]={{ru='Обычный DNS провайдера не отвечает в {split} проверках подряд, а DNS через VPN-туннель работает. Вероятно, сломан DNS-сервер интернет-провайдера.',
                   en='The plain provider DNS failed in {split} checks in a row while DNS through the VPN tunnel works. The Internet provider DNS server is likely broken.'},
                  {ru='Auto ничего не переключает: трафик через VPN не зависит от этого DNS. Можно указать в роутере другой DNS (например 1.1.1.1) или сообщить провайдеру.',
                   en='Auto switches nothing: traffic through the VPN does not depend on this DNS. You can set another DNS on the router (e.g. 1.1.1.1) or tell the provider.'}},
  [M.BLOCKS_VPN]={{ru='WireGuard (UDP) не отвечает на {wg_hosts} разных серверах ({wg_fail} попыток), ни один WireGuard-сервер не ответил, а OpenVPN работает ({ovpn_ok}). Вероятно, интернет-провайдер фильтрует VPN-протоколы (DPI).',
                   en='WireGuard (UDP) is silent on {wg_hosts} different servers ({wg_fail} attempts), no WireGuard server answered, while OpenVPN works ({ovpn_ok}). The Internet provider likely filters VPN protocols (DPI).'},
                  {ru='Auto ничего не переключает сам по этой причине. Используйте OpenVPN (лучше TCP 443) или обфусцированные серверы; спросите провайдера, не блокирует ли он VPN.',
                   en='Auto switches nothing for this reason. Use OpenVPN (preferably TCP 443) or obfuscated servers; ask the provider whether it blocks VPN.'}},
  [M.LOSS]={{ru='До шлюза провайдера теряется {gw_loss}% пакетов, средняя задержка {gw_rtt} мс ({gw_sent} пакетов); дальше потери {far_loss}%. Вероятно, проблема на линии или у провайдера, а не у VPN.',
             en='{gw_loss}% of packets to the provider gateway are lost, average delay {gw_rtt} ms ({gw_sent} packets); further on the loss is {far_loss}%. Likely a line or provider problem, not the VPN.'},
            {ru='Auto ничего не переключает: смена VPN-сервера это не исправит. Проверьте кабель/модем, при Wi-Fi - сигнал; сообщите провайдеру о потерях.',
             en='Auto switches nothing: another VPN server will not fix this. Check the cable/modem, the signal on Wi-Fi; report the loss to the provider.'}},
  [M.MTU]={{ru='Крупные пакеты теряются сразу на {bh} VPN-каналах, мелкие проходят ({passes} проверок). Вероятно, «чёрная дыра» MTU на линии провайдера.',
            en='Large packets are lost on {bh} VPN channels at once while small ones pass ({passes} checks). Likely an MTU black hole on the provider line.'},
           {ru='Auto ничего не переключает по этой причине. Уменьшите MTU WAN/VPN (например 1400) или сообщите провайдеру.',
            en='Auto switches nothing for this reason. Lower the WAN/VPN MTU (e.g. 1400) or tell the provider.'}},
  [M.PORTAL]={{ru='Сеть перенаправляет запросы на страницу входа ({hits} раз). Вероятно, это сеть отеля/кафе с порталом авторизации.',
               en='The network redirects requests to a login page ({hits} times). Likely a hotel/cafe network with a captive portal.'},
              {ru='Auto ничего не переключает. Откройте любой сайт с устройства в этой сети и пройдите вход на странице портала.',
               en='Auto switches nothing. Open any website from a device on this network and complete the portal login.'}},
  [M.NTP]={{ru='Часы роутера не сверены уже {unsynced_s} с, хотя интернет работает. Вероятно, провайдер или сеть закрывают NTP (UDP 123).',
            en='The router clock has not synced for {unsynced_s} s although the Internet works. The provider or the network likely blocks NTP (UDP 123).'},
           {ru='Auto ничего не переключает; проверки серверов ждут сверки часов. Разрешите UDP 123 или укажите доступный NTP-сервер в настройках роутера.',
            en='Auto switches nothing; server checks wait for the clock sync. Allow UDP 123 or set a reachable NTP server in the router settings.'}},
}
M.WAN_RING=8;M.PORTAL_RING=4;M.DNS_RING=8;M.MTU_RING=8;M.QUAL_RING=8;M.CHECK_RING=8
M.WAN_FRESH=120;M.WAN_MIN=2;M.PORTAL_FRESH=600
M.DNS_WINDOW=600;M.DNS_MIN=3;M.DNS_HIGH=5
M.VPN_WINDOW=1800;M.WG_HOSTS_MIN=2;M.WG_FAIL_MIN=2;M.WG_HOSTS_HIGH=3
M.SILENT='WG-SERVER-SILENT'
M.QUAL_WINDOW=600;M.QUAL_SAMPLES=3;M.LOSS_PCT=10;M.RTT_MS=200
M.MTU_WINDOW=1800;M.MTU_PASSES=2;M.MTU_HIGH=3
M.CLOCK_GRACE=600;M.CLOCK_HIGH=1800;M.HTTPS_FRESH=120
M.CLOCK_CODE='SERVER-CHECK-CLOCK-UNSYNCED'
M.SERVERS_MAX=8
local NULL=canon.null

local function int(v) if type(v)=='number' and v%1==0 and v>=0 and v<2^53 then return v end;return nil end
local function dict(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and v[1]~=nil then return v end;return {} end
local function host(v) if type(v)=='string' and #v<=64 and string.find(v,'^[%w][%w%._:%-]*$') then return v end;return nil end
local function push(ring,item,cap) ring[#ring+1]=item;while #ring>cap do table.remove(ring,1) end end
local function fmt(template,ev)
  return (string.gsub(template,'{([a-z_]+)}',function(k)
    local v=ev[k]
    if int(v) then return string.format('%d',v) end
    if type(v)=='string' then return v end
    return '-'
  end))
end
local function finding(key,conf,since,ev,servers,subject)
  local c=M.CODES[key];local t=M.TEXTS[key]
  local sv=canon.array({})
  for i,s in ipairs(servers or {}) do if i<=M.SERVERS_MAX then sv[#sv+1]=s end end
  local evo=canon.object({});for k,v in pairs(ev) do evo[k]=v end
  return canon.object({group=M.GROUP,pattern=key,code=key,db=c[1],numeric=c[2],confidence=conf,since=since,
    subject=subject==nil and NULL or subject,evidence=evo,servers=sv,
    explain=canon.object({ru=fmt(t[1].ru,ev),en=fmt(t[1].en,ev)}),advice=canon.object({ru=fmt(t[2].ru,ev),en=fmt(t[2].en,ev)})})
end
M.finding_of=finding

function M.new_state()
  return {wan={},portal={},dns={},mtu={},qual={},checks={},unsynced_since=nil,https_t=nil,health=nil,t=nil}
end

local function rows_of(status)
  local out={};for _,r in ipairs(list(status.profiles)) do if type(r)=='table' and r~=NULL then out[#out+1]=r end end;return out
end

local function clock_unsynced(status,picked)
  if status.clock_synced==false then return true end
  if status.clock_synced==true then return false end
  if picked.code==M.CLOCK_CODE then return true end
  for _,r in ipairs(list(picked.tunnels)) do if type(r)=='table' and r.code==M.CLOCK_CODE then return true end end
  return false
end

local function on_pass(state,event)
  local t=event.t;local status=dict(event.status);local picked=dict(event.picked)
  local diag=dict(status.wan_diagnosis);local ev=dict(diag.evidence);local rows=rows_of(status)
  local link_down=ev.link=='down' and 1 or 0
  local under=ev.underlay=='fail' and 1 or 0
  local no_wan=(event.wan_ok==false or diag.code=='WAN-DOWN') and 1 or 0
  local up=(event.wan_ok==true or ev.underlay=='ok') and 1 or 0
  push(state.wan,{t=t,down=(link_down+under+no_wan>0) and 1 or 0,up=up,link_down=link_down,underlay_fail=under},M.WAN_RING)
  local redirect=ev.portal=='yes' and 1 or 0
  for _,r in ipairs(rows) do
    for _,c in ipairs(list(r.probe_checks)) do if type(c)=='table' and c.trust=='portal-redirect' then redirect=1 end end
  end
  push(state.portal,{t=t,on=redirect},M.PORTAL_RING)
  local plain=dict(status.wan_dns).plain
  if plain=='ok' or plain=='fail' then
    local tunnel=0;for _,r in ipairs(rows) do if r.dns_ok==true then tunnel=1 end end
    push(state.dns,{t=t,v=plain=='ok' and 'ok' or (tunnel==1 and 'split' or 'both')},M.DNS_RING)
  end
  local bh,ok=0,0
  for _,r in ipairs(rows) do
    local s=dict(r.mtu_check).state
    if s=='black-hole' then bh=bh+1 elseif s=='ok' then ok=ok+1 end
  end
  if bh>0 or ok>0 then push(state.mtu,{t=t,bh=bh,ok=ok},M.MTU_RING) end
  local q=dict(status.wan_quality);local gw=dict(q.gw);local far=dict(q.far)
  if int(gw.sent) and gw.sent>0 and int(gw.lost) and gw.lost<=gw.sent then
    local fs=int(far.sent) or 0;local fl=int(far.lost)
    local good=fl~=nil and fl<=fs
    push(state.qual,{t=t,gs=gw.sent,gl=gw.lost,gr=int(gw.rtt_ms),fs=good and fs or 0,fl=good and fl or 0},M.QUAL_RING)
  end
  for _,r in ipairs(rows) do if int(r.https_success) and r.https_success>=2 then state.https_t=t end end
  if clock_unsynced(status,picked) then
    if state.unsynced_since==nil then state.unsynced_since=t end
  else state.unsynced_since=nil end
  local h=event.health
  state.health=(type(h)=='table' and h~=NULL) and h or nil
  state.t=t
end

local VERDICTS={ok=true,silent=true,loaded=true,auth_failed=true,no_connect=true}
function M.observe(state,event)
  if type(event)~='table' or int(event.t)==nil then return end
  if event.kind=='pass' then on_pass(state,event)
  elseif event.kind=='check_result' then
    local step=dict(event.step);local v=event.verdict
    if (step.kind=='wireguard' or step.kind=='openvpn') and type(v)=='string' and VERDICTS[v] then
      push(state.checks,{t=event.t,kind=step.kind,host=host(step.host),verdict=v},M.CHECK_RING)
    end
  end
end

local function fresh(ring,now,window)
  local out={};for _,x in ipairs(ring) do if now-x.t>=0 and now-x.t<=window then out[#out+1]=x end end;return out
end

local function no_internet(state,now)
  local rows=fresh(state.wan,now,M.WAN_FRESH)
  local bad=0
  for i=#rows,1,-1 do if rows[i].down==0 then break end;bad=bad+1 end
  if bad<M.WAN_MIN then return nil end
  local ld,uf=0,0
  for i=#rows-bad+1,#rows do ld=ld+rows[i].link_down;uf=uf+rows[i].underlay_fail end
  return finding(M.NO_INTERNET,(ld>0 or bad>=4) and 'high' or 'medium',rows[#rows-bad+1].t,{bad=bad,link_down=ld,underlay_fail=uf})
end

local function portal(state,now)
  local rows=fresh(state.portal,now,M.PORTAL_FRESH)
  if #rows==0 or rows[#rows].on==0 then return nil end
  local hits,first=0,nil
  for _,x in ipairs(rows) do if x.on==1 then hits=hits+1;if first==nil then first=x.t end end end
  return finding(M.PORTAL,hits>=2 and 'high' or 'medium',first,{hits=hits})
end

local function dns(state,now)
  local rows=fresh(state.dns,now,M.DNS_WINDOW)
  local split=0
  for i=#rows,1,-1 do if rows[i].v~='split' then break end;split=split+1 end
  if split<M.DNS_MIN then return nil end
  return finding(M.DNS_BROKEN,split>=M.DNS_HIGH and 'high' or 'medium',rows[#rows-split+1].t,{split=split})
end

local function blocks(state,now)
  local hosts,nh,wg_fail,wg_ok,ovpn_ok,first={},0,0,0,0,nil
  local function add(h) h=h or '?';if not hosts[h] then hosts[h]=true;nh=nh+1 end end
  local servers=dict(dict(state.health).servers)
  local names={};for k in pairs(servers) do if type(k)=='string' then names[#names+1]=k end end;table.sort(names)
  for _,name in ipairs(names) do
    local e=servers[name]
    if type(e)=='table' and e~=NULL then
      local lo=int(e.last_ok)
      if e.protocol=='wireguard' then
        local s=dict(dict(e.evidence)[M.SILENT]);local last=int(s.last);local cnt=int(s.count)
        if last and cnt and cnt>0 and now-last>=0 and now-last<=M.VPN_WINDOW and (lo==nil or lo<last) then
          add(host(name));wg_fail=wg_fail+cnt;if first==nil or last<first then first=last end
        end
        if lo and now-lo>=0 and now-lo<=M.VPN_WINDOW then wg_ok=wg_ok+1 end
      elseif e.protocol=='openvpn' and lo and now-lo>=0 and now-lo<=M.VPN_WINDOW then ovpn_ok=ovpn_ok+1 end
    end
  end
  for _,c in ipairs(fresh(state.checks,now,M.VPN_WINDOW)) do
    if c.kind=='wireguard' and (c.verdict=='silent' or c.verdict=='no_connect') then
      add(c.host);wg_fail=wg_fail+1;if first==nil or c.t<first then first=c.t end
    elseif c.kind=='wireguard' and c.verdict=='ok' then wg_ok=wg_ok+1
    elseif c.kind=='openvpn' and c.verdict=='ok' then ovpn_ok=ovpn_ok+1 end
  end
  if nh<M.WG_HOSTS_MIN or wg_fail<M.WG_FAIL_MIN or wg_ok>0 or ovpn_ok<1 then return nil end
  local sorted={};for h in pairs(hosts) do sorted[#sorted+1]=h end;table.sort(sorted)
  return finding(M.BLOCKS_VPN,(nh>=M.WG_HOSTS_HIGH and ovpn_ok>=2) and 'high' or 'medium',first,
    {wg_hosts=nh,wg_fail=wg_fail,ovpn_ok=ovpn_ok},sorted)
end

local function loss(state,now)
  local rows=fresh(state.qual,now,M.QUAL_WINDOW)
  if #rows<M.QUAL_SAMPLES then return nil end
  local gs,gl,rs,rn,fs,fl=0,0,0,0,0,0
  for _,x in ipairs(rows) do
    gs=gs+x.gs;gl=gl+x.gl;fs=fs+x.fs;fl=fl+x.fl
    if x.gr then rs=rs+x.gr;rn=rn+1 end
  end
  local rtt=rn>0 and math.floor(rs/rn) or 0
  local lp=math.floor(gl*100/gs)
  if lp<M.LOSS_PCT and rtt<M.RTT_MS then return nil end
  local far=fs>0 and math.floor(fl*100/fs) or nil
  return finding(M.LOSS,(far~=nil and far>=M.LOSS_PCT) and 'high' or 'medium',rows[1].t,
    {gw_loss=lp,gw_rtt=rtt,gw_sent=gs,far_loss=far==nil and NULL or far})
end

local function mtu(state,now)
  local rows=fresh(state.mtu,now,M.MTU_WINDOW)
  if #rows==0 or not (rows[#rows].bh>=2 and rows[#rows].ok==0) then return nil end
  local hit,bh={},0
  for _,x in ipairs(rows) do if x.bh>=2 and x.ok==0 then hit[#hit+1]=x;if x.bh>bh then bh=x.bh end end end
  if #hit<M.MTU_PASSES then return nil end
  return finding(M.MTU,bh>=M.MTU_HIGH and 'high' or 'medium',hit[1].t,{bh=bh,passes=#hit})
end

local function ntp(state,now)
  local since,https=state.unsynced_since,state.https_t
  if since==nil or https==nil or now-https<0 or now-https>M.HTTPS_FRESH then return nil end
  local span=now-since
  if span<M.CLOCK_GRACE then return nil end
  return finding(M.NTP,span>=M.CLOCK_HIGH and 'high' or 'medium',since,{unsynced_s=span})
end

function M.detect(state,now)
  local out=canon.array({})
  local b1=no_internet(state,now)
  if b1 then out[1]=b1;return out end
  local b6=portal(state,now)
  if b6 then out[1]=b6;return out end
  for _,fn in ipairs({blocks,dns,loss,mtu,ntp}) do local f=fn(state,now);if f then out[#out+1]=f end end
  return out
end

return M
