-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_sites.lua: «Внешние причины», group F (F1 site blocks VPN addresses, F2 noisy probe target). Twin of ext_sites.py
-- (the Python header describes inputs, thresholds and negatives; shared cases router/tests/ext_g1_cases.json).
-- Only REPORTS. Fixed-size rings only.
local canon=require('canon')
local M={}
M.GROUP='F';M.NAME='sites'
M.SITE_BLOCKS='SITE-BLOCKS-VPN';M.TARGET_NOISY='PROBE-TARGET-NOISY'
M.PATTERNS={M.SITE_BLOCKS,M.TARGET_NOISY}
M.AREA='VPN-EXT-';M.NUMERIC='005-016-'
M.CODES={
  [M.SITE_BLOCKS]={M.AREA..'055',M.NUMERIC..'055','Вероятно, сайт блокирует адреса VPN','The website likely blocks VPN addresses'},
  [M.TARGET_NOISY]={M.AREA..'056',M.NUMERIC..'056','Цель проверки шумит: одна цель не отвечает, остальные отвечают','A probe target is noisy: one target fails, the others answer'},
}
M.TEXTS={
  [M.SITE_BLOCKS]={{ru='Сайт {site} открывается без VPN, но через VPN не открылся ни разу на {servers} разных серверах ({fails} попыток), а другие сайты через VPN открываются. Вероятно, сайт блокирует адреса VPN.',
                    en='The website {site} opens without the VPN but never opened through the VPN on {servers} different servers ({fails} attempts), while other websites open through the VPN. The website likely blocks VPN addresses.'},
                   {ru='Auto ничего не переключает: другой VPN-сервер обычно не помогает. Откройте этот сайт без VPN (исключение/маршрут мимо VPN) или обратитесь к владельцу сайта.',
                    en='Auto switches nothing: another VPN server usually does not help. Open this website without the VPN (an exception / a route past the VPN) or contact the website owner.'}},
  [M.TARGET_NOISY]={{ru='Цель проверки {target} не ответила {fails} раз из {total} ({pct}%), а {healthy} других целей отвечают. Вероятно, шумит сама цель, а не VPN.',
                     en='The probe target {target} failed {fails} of {total} times ({pct}%) while {healthy} other targets answer. The target itself is likely noisy, not the VPN.'},
                    {ru='Auto не переключается из-за одной шумной цели: решение принимается по всем целям. Делать ничего не нужно; если повторяется часто - выберите другие цели проверки.',
                     en='Auto does not switch because of one noisy target: the decision uses all targets. Nothing to do; if it repeats often, choose other probe targets.'}},
}
M.PROBE_RING=24;M.TARGETS_PER_PASS=4;M.SITE_RING=32;M.SITE_PER_PASS=16
M.PROBE_WINDOW=600;M.FAIL_MIN=3;M.FAIL_HIGH=6;M.FAIL_PCT=60;M.OK_PCT=80;M.OK_TOTAL=3;M.HEALTHY_MIN=2
M.SITE_WINDOW=1800;M.SERVERS_MIN=2;M.SERVERS_HIGH=3
M.SERVERS_MAX=8
local NULL=canon.null
local function int(v) if type(v)=='number' and v%1==0 and v>=0 and v<2^53 then return v end;return nil end
local function dict(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and v[1]~=nil then return v end;return {} end
local function name(v) if type(v)=='string' and #v<=64 and string.find(v,'^[%w][%w%._:%-]*$') then return v end;return nil end
local function push(ring,item,cap) ring[#ring+1]=item;while #ring>cap do table.remove(ring,1) end end
local function fmt(template,ev)
  return (string.gsub(template,'{([a-z_]+)}',function(k)
    local v=ev[k];if int(v) then return string.format('%d',v) end;if type(v)=='string' then return v end;return '-' end))
end
local function finding(key,conf,since,ev,servers,subject)
  local c=M.CODES[key];local t=M.TEXTS[key]
  local sv=canon.array({});for i,s in ipairs(servers) do if i<=M.SERVERS_MAX then sv[#sv+1]=s end end
  local evo=canon.object({});for k,v in pairs(ev) do evo[k]=v end
  return canon.object({group=M.GROUP,pattern=key,code=key,db=c[1],numeric=c[2],confidence=conf,since=since,
    subject=subject==nil and NULL or subject,evidence=evo,servers=sv,
    explain=canon.object({ru=fmt(t[1].ru,ev),en=fmt(t[1].en,ev)}),advice=canon.object({ru=fmt(t[2].ru,ev),en=fmt(t[2].en,ev)})})
end

function M.new_state() return {probe={},sites={}} end

function M.observe(state,event)
  if type(event)~='table' or event.kind~='pass' or int(event.t)==nil then return end
  local t=event.t;local status=dict(event.status)
  local names,ok,fail={},{},{}
  for _,r in ipairs(list(status.profiles)) do
    for _,c in ipairs(list(dict(r).probe_checks)) do
      if type(c)=='table' and c~=NULL then
        local n=name(c.target);local res=c.result
        if n and type(res)=='string' and res~='unknown' then
          local known=ok[n]~=nil
          if not known and #names<M.TARGETS_PER_PASS then names[#names+1]=n;ok[n]=0;fail[n]=0;known=true end
          if known then if res=='ok' then ok[n]=ok[n]+1 else fail[n]=fail[n]+1 end end
        end
      end
    end
  end
  if #names>0 then
    local items={};for _,n in ipairs(names) do items[#items+1]={n,ok[n],fail[n]} end
    push(state.probe,{t=t,items=items},M.PROBE_RING)
  end
  local sc=list(status.site_checks)
  for i=1,math.min(#sc,M.SITE_PER_PASS) do
    local s=sc[i]
    if type(s)=='table' and s~=NULL then
      local site=name(s.site);local via=s.via
      if site and (via=='vpn' or via=='direct') and type(s.ok)=='boolean' then
        push(state.sites,{t=t,site=site,via=via,server=name(s.server),ok=s.ok and 1 or 0},M.SITE_RING)
      end
    end
  end
end

local function sorted_keys(map) local out={};for k in pairs(map) do out[#out+1]=k end;table.sort(out);return out end

local function noisy(state,now,out)
  local tot,first={},{}
  for _,x in ipairs(state.probe) do
    if now-x.t>=0 and now-x.t<=M.PROBE_WINDOW then
      for _,it in ipairs(x.items) do
        local n,o,f=it[1],it[2],it[3]
        local a=tot[n];if not a then a={0,0};tot[n]=a end
        a[1]=a[1]+o;a[2]=a[2]+f
        if f>0 and first[n]==nil then first[n]=x.t end
      end
    end
  end
  local names=sorted_keys(tot)
  for _,n in ipairs(names) do
    local o,f=tot[n][1],tot[n][2];local total=o+f
    if f>=M.FAIL_MIN and math.floor(f*100/total)>=M.FAIL_PCT then
      local healthy=0
      for _,m in ipairs(names) do
        if m~=n then
          local mo,mf=tot[m][1],tot[m][2]
          if mo+mf>=M.OK_TOTAL and math.floor(mo*100/(mo+mf))>=M.OK_PCT then healthy=healthy+1 end
        end
      end
      if healthy>=M.HEALTHY_MIN then
        out[#out+1]=finding(M.TARGET_NOISY,f>=M.FAIL_HIGH and 'high' or 'medium',first[n],
          {target=n,fails=f,total=total,pct=math.floor(f*100/total),healthy=healthy},{},n)
      end
    end
  end
end

local function blocks(state,now,out)
  local rows={};local set={}
  for _,x in ipairs(state.sites) do if now-x.t>=0 and now-x.t<=M.SITE_WINDOW then rows[#rows+1]=x;set[x.site]=true end end
  for _,s in ipairs(sorted_keys(set)) do
    local direct,vpn,vpn_ok,servers,ns,other=nil,{},false,{},0,false
    for _,x in ipairs(rows) do
      if x.site==s then
        if x.via=='direct' then direct=x
        else
          vpn[#vpn+1]=x;if x.ok==1 then vpn_ok=true end
          local k=x.server or '?';if not servers[k] then servers[k]=true;ns=ns+1 end
        end
      elseif x.via=='vpn' and x.ok==1 then other=true end
    end
    if direct and direct.ok==1 and not vpn_ok and ns>=M.SERVERS_MIN and other then
      out[#out+1]=finding(M.SITE_BLOCKS,ns>=M.SERVERS_HIGH and 'high' or 'medium',vpn[1].t,
        {site=s,servers=ns,fails=#vpn},sorted_keys(servers),s)
    end
  end
end

function M.detect(state,now)
  local out=canon.array({})
  blocks(state,now,out)
  noisy(state,now,out)
  return out
end

return M
