-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- ext_router.lua: «Внешние причины», group E, the router itself (a12-70, owner 22.11.2026; contract EXT-CONTRACT.md).
-- Python twin: ext_router.py (the docstring there lists every input); shared cases router/tests/ext2_cases.json. Only REPORTS.
-- E1 ROUTER-UNEXPLAINED-REBOOTS, E2 ROUTER-MEMORY-FOREIGN (never our own growth: ours_rss_kb must be known and normal),
-- E3 ROUTER-FLASH-FULL (not when our files take half of the used space), E4 ROUTER-OVERHEAT. State: fixed-size rings only.
local L=require('ext2_lib')
local M={}
M.GROUP='E';M.NAME='router'
M.BOOT_WINDOW=7*86400;M.BOOT_MAX=16;M.UNEXPLAINED={crash=true,unknown=true,hang=true,watchdog=true};M.CANARY_CODE='NET-FREEZE-CANARY-REBOOTED'
M.LOW_PCT=10;M.LOW_KB=20480;M.CRIT_PCT=5;M.OURS_NORMAL_KB=40960;M.MEM_SAMPLES=3;M.MEM_SPAN=1800;M.MEM_MAX=6
M.FLASH_CRIT_KB=1024;M.FLASH_LOW_KB=4096;M.FLASH_CRIT_PCT=5;M.FLASH_LOW_PCT=10;M.FLASH_FRESH=3600
M.HOT_MC=95000;M.HOT_CRIT_MC=105000;M.HOT_SAMPLES=3;M.HOT_WINDOW=600;M.HOT_MAX=12
local REBOOTS,MEMORY,FLASH,HEAT='ROUTER-UNEXPLAINED-REBOOTS','ROUTER-MEMORY-FOREIGN','ROUTER-FLASH-FULL','ROUTER-OVERHEAT'
M.PATTERNS={REBOOTS,MEMORY,FLASH,HEAT}
-- @texts begin (generated from the Python twin)
M.CODES=L.make_codes({
  ['ROUTER-UNEXPLAINED-REBOOTS']={'080','Вероятно, роутер зависает или перезагружается сам','The router likely hangs or reboots by itself'},
  ['ROUTER-MEMORY-FOREIGN']={'081','Вероятно, память роутера занята другими программами','The router memory is likely taken by other programs'},
  ['ROUTER-FLASH-FULL']={'082','Флеш-память роутера почти заполнена','The router flash is nearly full'},
  ['ROUTER-OVERHEAT']={'083','Вероятно, роутер перегревается','The router likely overheats'},
})
M.TEXTS={
  ['ROUTER-UNEXPLAINED-REBOOTS']={
    'Роутер перезагрузился без понятной причины {reboots} раз за {days} дней (из них зависаний сети: {hangs}). Отключения питания и ваши перезагрузки не считаются. Вероятно, это зависание ядра или драйвера прошивки (известное зависание ускорителя сети MediaTek).',
    'The router rebooted without a clear reason {reboots} times in {days} days (network hangs among them: {hangs}). Power cuts and your reboots are not counted. A kernel or firmware driver hang is likely (the known MediaTek network accelerator hang).',
    'Auto после загрузки сам возвращает VPN. Обновите прошивку GL; если повторяется, отключите аппаратное ускорение сети в интерфейсе GL и напишите в поддержку GL.',
    'Auto brings the VPN back by itself after a boot. Update the GL firmware; if it repeats, turn off hardware network acceleration in the GL interface and contact GL support.',
  },
  ['ROUTER-MEMORY-FOREIGN']={
    'Свободной памяти осталось {avail_mb} МБ из {total_mb} МБ. Программы продукта занимают {ours_mb} МБ (норма), остальное ({foreign_mb} МБ), вероятно, заняли другие программы; больше всех: {top} ({top_mb} МБ).',
    'Only {avail_mb} MB of {total_mb} MB memory is free. The product programs use {ours_mb} MB (normal), the rest ({foreign_mb} MB) is likely taken by other programs; the largest: {top} ({top_mb} MB).',
    'Auto продолжает работу. Отключите лишние службы и пакеты (например, AdGuard, облако GL, торренты) или перезагрузите роутер.',
    'Auto keeps running. Turn off extra services and packages (for example AdGuard, GL cloud, torrents) or reboot the router.',
  },
  ['ROUTER-FLASH-FULL']={
    'На флеш-памяти роутера свободно {free_kb} КБ ({pct} %). Файлы продукта, вероятно, не главная причина. Когда флеш заполнен, настройки и журналы перестают сохраняться.',
    'Only {free_kb} KB ({pct} %) of the router flash is free. The product files are likely not the main cause. With a full flash, settings and logs stop being saved.',
    'Удалите ненужные пакеты в интерфейсе GL (Приложения -> Плагины) или сбросьте старые журналы. Продукт хранит свою статистику в пределах вашей настройки размера.',
    'Remove unneeded packages in the GL interface (Applications -> Plug-ins) or clear old logs. The product keeps its statistics within your size setting.',
  },
  ['ROUTER-OVERHEAT']={
    'Температура роутера достигала {max_c} °C ({hot_samples} раз за 10 мин). Вероятно, роутеру жарко: процессор может замедляться, связь становится хуже.',
    'The router temperature reached {max_c} °C ({hot_samples} times in 10 min). The router is likely too hot: the processor may slow down and the connection gets worse.',
    'Поставьте роутер в проветриваемое место, не накрывайте его, уберите от источников тепла.',
    'Put the router in a ventilated place, do not cover it, keep it away from heat sources.',
  },
}
-- @texts end

function M.new_state() return {seen=0,boot_id=nil,boots={},mem={},flash=nil,heat={}} end

local function pass(s,t,status)
  status=L.obj(status);local inp=L.obj(status.ext_inputs)
  local b=L.obj(inp.boot);local bid=b.id;local bt=L.num(b.t)
  if type(bid)=='string' and bid~='' and bt~=nil and bid~=s.boot_id then
    s.boot_id=bid
    if M.UNEXPLAINED[b.kind] then L.push(s.boots,{bt,b.kind=='hang' and 1 or 0},M.BOOT_MAX) end
  end
  for _,c in ipairs(L.new_codes(s,status)) do
    if c[2]==M.CANARY_CODE then
      local last=s.boots[#s.boots]
      if last~=nil and math.abs(c[1]-last[1])<=600 then last[2]=1 else L.push(s.boots,{c[1],1},M.BOOT_MAX) end
    end
  end
  local total=L.num(inp.mem_total_kb);local avail=L.num(inp.mem_avail_kb)
  if total~=nil and avail~=nil and total>0 then
    L.push(s.mem,{t,total,avail,L.num(inp.ours_rss_kb),L.str(inp.foreign_top),L.num(inp.foreign_top_kb)},M.MEM_MAX)
  end
  local free=L.num(inp.overlay_free_kb);local ftotal=L.num(inp.overlay_total_kb)
  if free==nil then
    local fb=L.num(L.obj(L.obj(status.stats_mode).capacity).flash_free)
    if fb~=nil then free=math.floor(fb/1024);ftotal=nil end
  end
  if free~=nil then s.flash={t,free,ftotal,L.num(inp.ours_flash_kb)} end
  local mc=L.num(inp.thermal_mc)
  if mc~=nil and mc>0 and mc<200000 then L.push(s.heat,{t,mc},M.HOT_MAX) end
end

function M.observe(state,event)
  local e=L.obj(event);local t=L.num(e.t)
  if e.kind=='pass' and t~=nil then pass(state,t,e.status) end
end

local function low(r) return r[3]*100<M.LOW_PCT*r[2] or r[3]<M.LOW_KB end

function M.detect(state,now)
  local s=state;local out={}
  local function add(alias,conf,since,ev,subject) out[#out+1]=L.finding(M.GROUP,M.CODES,alias,conf,since,subject,ev,{},M.TEXTS) end
  -- E1
  local bs={};local hangs=0
  for _,x in ipairs(s.boots) do if now-x[1]>=0 and now-x[1]<M.BOOT_WINDOW then bs[#bs+1]=x;hangs=hangs+x[2] end end
  if #bs>=2 or hangs>=1 then
    local conf=(#bs>=3 or (#bs>=2 and hangs>=1)) and 2 or (#bs>=2 and 1 or 0)
    add(REBOOTS,conf,bs[1][1],{reboots=#bs,hangs=hangs,days=math.floor(M.BOOT_WINDOW/86400)})
  end
  -- E2
  local m={}
  for i=math.max(1,#s.mem-M.MEM_SAMPLES+1),#s.mem do m[#m+1]=s.mem[i] end
  if #m==M.MEM_SAMPLES and now-m[1][1]>=0 and now-m[1][1]<=M.MEM_SPAN then
    local ok=true
    for _,r in ipairs(m) do if not low(r) or r[4]==nil or r[4]>M.OURS_NORMAL_KB then ok=false end end
    if ok then
      local r=m[#m];local foreign=math.max(0,r[2]-r[3]-r[4])
      add(MEMORY,r[3]*100<M.CRIT_PCT*r[2] and 2 or 1,m[1][1],
        {avail_mb=math.floor(r[3]/1024),total_mb=math.floor(r[2]/1024),ours_mb=math.floor(r[4]/1024),foreign_mb=math.floor(foreign/1024),
         top=L.nz(r[5]),top_mb=r[6]==nil and L.nz(nil) or math.floor(r[6]/1024)},r[5])
    end
  end
  -- E3
  local f=s.flash
  if f~=nil and now-f[1]>=0 and now-f[1]<M.FLASH_FRESH then
    local free,total,ours=f[2],f[3],f[4]
    local mine=ours~=nil and total~=nil and ours*2>=total-free
    local pct=nil
    if total~=nil and total~=0 then pct=math.floor(free*100/total) end
    local crit=free<M.FLASH_CRIT_KB or (pct~=nil and pct<M.FLASH_CRIT_PCT)
    local lw=free<M.FLASH_LOW_KB or (pct~=nil and pct<M.FLASH_LOW_PCT)
    if (crit or lw) and not mine then add(FLASH,crit and 2 or 1,f[1],{free_kb=free,total_kb=L.nz(total),pct=L.nz(pct)}) end
  end
  -- E4
  local hot={};local mx=0
  for _,x in ipairs(s.heat) do if now-x[1]>=0 and now-x[1]<M.HOT_WINDOW and x[2]>=M.HOT_MC then hot[#hot+1]=x;if x[2]>mx then mx=x[2] end end end
  if #hot>0 and (#hot>=M.HOT_SAMPLES or (mx>=M.HOT_CRIT_MC and #hot>=2)) then
    add(HEAT,(mx>=M.HOT_CRIT_MC and #hot>=2) and 2 or 1,hot[1][1],{max_c=math.floor(mx/1000),hot_samples=#hot})
  end
  return out
end

return M
