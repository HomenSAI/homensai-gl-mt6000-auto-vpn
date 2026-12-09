-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- boot_timeline.lua: the boot, second by second, for the Log window (owner spec 12.11.2026, alpha12-18 part 1).
-- Twin of boot_timeline.py (shared cases router/tests/boot_timeline_cases.json). The module is pure: the caller passes
-- the logread text, uptime, time() and the two file mtimes. No I/O here, and it never raises on junk input.
-- Time:
--   anchors (kernel '[ mono]', our 'at <uptime>') give exact seconds;
--   other lines use the wall clock of their clock segment (an NTP jump starts a new segment);
--   file mtimes (UTC) get the local zone offset rounded to 15 min.
-- The returned rows are plain tables inside a canon.array (an empty result encodes as [] like Python); wrap each row with
-- canon.object before canon.encode when it must be canonical.
local M={}
M.LIMIT=4*1024*1024
M.MAX_LINE=2048
M.MAX_ROWS=60
M.MAX_T=1000000000
M.EPOCH_MAX=100000000000
M.JUMP_SECONDS=5
M.SLACK=2
M.TZ_STEP=900
M.STEP_TEXT=80
M.TAIL_TEXT=40
M.DETAIL_MAX=40
M.ORDER={'BOOT-TL-NET-IF-UP','BOOT-TL-NET-LINK-UP','BOOT-TL-VPN-OVPN-START','BOOT-TL-VPN-OVPN-UP','BOOT-TL-GL-HNAT-OFF','BOOT-TL-GL-VPN-CLIENT-BOOTED','BOOT-TL-GL-FW-RELOAD',
  'BOOT-TL-GL-FW-STATE','BOOT-TL-GL-ROTATION','BOOT-TL-GL-ROTATION-DONE','BOOT-TL-GL-ROTATION-FAILED','BOOT-TL-AUTO-TUNNELS-STARTED','BOOT-TL-AUTO-CARRY-ON','BOOT-TL-AUTO-CARRY-KEPT','BOOT-TL-AUTO-SESSION-ADOPTED','BOOT-TL-AUTO-HANDOVER',
  'BOOT-TL-AUTO-PAIR-CLEANUP','BOOT-TL-AUTO-CARRY-OFF','BOOT-TL-AUTO-PAIR-REATTESTED','BOOT-TL-AUTO-STEP'}
local RANK={};for i,code in ipairs(M.ORDER) do RANK[code]=i end
M.WHO={GL=true,Auto=true,VPN=true,Net=true}
local FILES={{'vpn_client_booted_mtime','BOOT-TL-GL-VPN-CLIENT-BOOTED'},{'fw3_state_mtime','BOOT-TL-GL-FW-STATE'}}
local DAYS={Mon=true,Tue=true,Wed=true,Thu=true,Fri=true,Sat=true,Sun=true}
local MONTHS={Jan=1,Feb=2,Mar=3,Apr=4,May=5,Jun=6,Jul=7,Aug=8,Sep=9,Oct=10,Nov=11,Dec=12}
local NET_IFACES={wan=true,wan6=true,wwan=true,wwan6=true,secondwan=true,secondwan6=true,tethering=true,tethering6=true}
local NET_DEVICES={eth0=true,apcli0=true,apclix0=true,usb0=true,wwan0=true}
local REASONS={['SESSION-GL']={'сеть ведёт GL','GL carries the network'},
  ['SESSION-BOUND']={'сеть ведёт сессия Auto','the Auto session carries the network'},
  JOURNAL={'транзакция пары в журнале','a pair transaction in the journal'},
  PROBE={'проверка канала','tunnel probe'},
  STOP={'Auto остановлен','Auto stopped'},
  TIMEOUT={'время вышло','timed out'}}
local WORDS={['BOOT-TL-AUTO-PAIR-CLEANUP']={'очистка пары','pair cleanup'},['BOOT-TL-AUTO-HANDOVER']={'передача сети','handover'},
  ['BOOT-TL-AUTO-SESSION-ADOPTED']={'сессия пары принята','pair session adopted'}}
local PREFIXES={{'pair cleanup','BOOT-TL-AUTO-PAIR-CLEANUP'},{'handover','BOOT-TL-AUTO-HANDOVER'},{'pair session adopted','BOOT-TL-AUTO-SESSION-ADOPTED'}}
local W='[0-9A-Za-z_%.:,%+%-]'  -- detail charset (Python: [0-9A-Za-z_.:,+\-])
local STAMP='^(%a%a%a) (%a%a%a) +(%d%d?) (%d%d):(%d%d):(%d%d) (%d%d%d%d) ([^ ]+) (.*)$'

-- JSON floats decoded by canon arrive boxed (canon.float): unbox them like lane_stats.lua (API review 12.11.2026)
local okcanon,canon=pcall(require,'canon')
if not okcanon then canon=nil end
local function num(v)
  if canon and type(v)=='table' and canon.is_float(v) then v=canon.number(v) end
  if type(v)~='number' or v~=v or v==math.huge or v==-math.huge then return nil end
  return v
end
local function starts(s,prefix) return string.sub(s,1,#prefix)==prefix end
local function clean(s) return (string.gsub(s,'[^ -~]','?')) end

-- days since 1970-01-01 of a civil date (proleptic Gregorian)
local function days(y,m,d)
  if m<=2 then y=y-1 end
  local era=math.floor(y/400)
  local yoe=y-era*400
  local mp=m>2 and m-3 or m+9
  local doy=math.floor((153*mp+2)/5)+d-1
  local doe=yoe*365+math.floor(yoe/4)-math.floor(yoe/100)+doy
  return era*146097+doe-719468
end

local function paren(ru,en,inner)
  if inner~='' then return ru..' ('..inner..')',en..' ('..inner..')' end
  return ru,en
end
local function colon(ru,en,tail)
  if tail and tail~='' then return ru..': '..tail,en..': '..tail end
  return ru,en
end

local function make(code,d,text)
  local who,ru,en='Auto',nil,nil
  if code=='BOOT-TL-NET-IF-UP' or code=='BOOT-TL-NET-LINK-UP' then
    local kind=''
    if starts(d,'wgclient') then kind='WireGuard' elseif starts(d,'ovpnclient') then kind='OpenVPN' end
    who=kind~='' and 'VPN' or 'Net'
    if code=='BOOT-TL-NET-LINK-UP' then ru,en='устройство '..d..': линк поднят','device '..d..': link up'
    else
      ru,en='интерфейс '..d..' поднят','interface '..d..' up'
      if kind~='' then ru,en=kind..': '..ru,kind..': '..en end
    end
  elseif code=='BOOT-TL-VPN-OVPN-START' then who='VPN';ru,en=paren('OpenVPN запущен','OpenVPN started',d)
  elseif code=='BOOT-TL-VPN-OVPN-UP' then who='VPN';ru,en=paren('OpenVPN: соединение установлено','OpenVPN: connection established',d)
  elseif code=='BOOT-TL-GL-HNAT-OFF' then who='GL';ru,en='аппаратное ускорение NAT выключено','hardware NAT offload off'
  elseif code=='BOOT-TL-GL-VPN-CLIENT-BOOTED' then who='GL';ru,en='VPN-клиент GL загрузился','GL VPN client booted'
  elseif code=='BOOT-TL-GL-FW-RELOAD' then who='GL';ru,en=paren('файрвол перезагружен','firewall reloaded',d~='' and 'ifup '..d or '')
  elseif code=='BOOT-TL-GL-FW-STATE' then who='GL';ru,en='файрвол GL перестроен (последний раз)','GL firewall rebuilt (last time)'
  elseif code=='BOOT-TL-GL-ROTATION' then who='GL';ru,en=paren('GL перебирает серверы VPN — интернета через VPN у устройств нет','GL is rotating the VPN servers — the devices have no VPN internet',d)
  elseif code=='BOOT-TL-GL-ROTATION-DONE' then who='GL';ru,en='GL переключился на сервер '..d..' — интернет через VPN снова есть','GL switched to server '..d..' — VPN internet is back'
  elseif code=='BOOT-TL-GL-ROTATION-FAILED' then who='GL';ru,en='GL не нашёл рабочий сервер VPN — интернета через VPN нет','GL found no working VPN server — no VPN internet'
  elseif code=='BOOT-TL-AUTO-CARRY-ON' then ru,en='клиенты в интернете через '..d,'clients online via '..d
  elseif code=='BOOT-TL-AUTO-CARRY-KEPT' then ru,en='сессия начала переключение — перенос сохранён','the session started switching — carry kept'
  elseif code=='BOOT-TL-AUTO-CARRY-OFF' then
    local words=REASONS[d] or {d,d}
    ru,en='перенос снят: '..words[1],'carry removed: '..words[2]
  elseif code=='BOOT-TL-AUTO-TUNNELS-STARTED' then ru,en='туннели запущены: '..d,'tunnels started: '..d
  elseif code=='BOOT-TL-AUTO-PAIR-REATTESTED' then ru,en='удержанная пара снова подтверждена','held pair re-attested'
  elseif WORDS[code] then ru,en=colon(WORDS[code][1],WORDS[code][2],text)
  else ru,en=text or '',text or '' end
  return {code=code,who=who,detail=d,text_ru=ru,text_en=en}
end

local function tail(rest)
  local s=clean(rest)
  s=string.gsub(s,'^[ :]+','')
  s=string.gsub(s,' +$','')
  return string.sub(s,1,M.TAIL_TEXT)
end

-- one BOOT-RECOVERY-STEP text (the ' at N' already cut) -> row or nil
local function auto_step(step)
  local core=starts(step,'fast boot: ') and string.sub(step,12) or step
  local id=string.match(core,'^own carry on ('..W..'+)')
  if id and #id<=M.DETAIL_MAX then return make('BOOT-TL-AUTO-CARRY-ON',id) end
  local reason=string.match(core,'own carry removed %(('..W..'+)%)')
  if reason and #reason<=M.DETAIL_MAX then return make('BOOT-TL-AUTO-CARRY-OFF',reason) end
  if string.find(core,'kept through the session switch',1,true) then return make('BOOT-TL-AUTO-CARRY-KEPT','') end
  local list=string.match(core,'tunnels ('..W..'+) started')
  if list and #list<=M.DETAIL_MAX then return make('BOOT-TL-AUTO-TUNNELS-STARTED',list) end
  for _,p in ipairs(PREFIXES) do
    if starts(core,p[1]) then return make(p[2],'',tail(string.sub(core,#p[1]+1))) end
  end
  local text=string.sub(clean(step),1,M.STEP_TEXT)
  if text=='' then return nil end
  return make('BOOT-TL-AUTO-STEP','',text)
end

local function tunnel(name) return string.find(name,'^wgclient%d+$')~=nil or string.find(name,'^ovpnclient%d+$')~=nil end
local function net(name,device)
  if #name>M.DETAIL_MAX then return false end
  if tunnel(name) then return true end
  if device then return NET_DEVICES[name]==true end
  return NET_IFACES[name]==true or string.find(name,'^modem_[%d_]+$')~=nil
end

-- -> mono or nil, row or nil
local function recognise(name,msg)
  if name=='kernel' then
    local mono,body=nil,msg
    local value,rest=string.match(msg,'^%[ *(%d+%.%d+)%] ?(.*)$')
    if value then
      value=tonumber(value)
      if value and value>=0 and value<=M.MAX_T then mono=value end
      body=rest
    end
    if string.find(body,'hook is disabled now',1,true) then return mono,make('BOOT-TL-GL-HNAT-OFF','') end
    return mono,nil
  end
  if name=='homensai-vpn' then
    if starts(msg,'BOOT-RECOVERY-STEP: ') then
      local step,mono=string.sub(msg,21),nil
      local text,value=string.match(step,'^(.*) at (%d+%.?%d*)$')
      if text then
        value=tonumber(value)
        if value and value>=0 and value<=M.MAX_T then mono=value;step=text end
      end
      return mono,auto_step(step)
    end
    if starts(msg,'PAIR-HELD-REATTESTED') then return nil,make('BOOT-TL-AUTO-PAIR-REATTESTED','') end
    return nil,nil
  end
  if name=='netifd' then
    local iface=string.match(msg,"^Interface '([^']+)' is now up$")
    if iface and net(iface,false) then return nil,make('BOOT-TL-NET-IF-UP',iface) end
    local dev=string.match(msg,"^Network device '([^']+)' link is up$")
    if dev and net(dev,true) then return nil,make('BOOT-TL-NET-LINK-UP',dev) end
    return nil,nil
  end
  if name=='firewall' then
    if not starts(msg,'Reloading firewall') then return nil,nil end
    local d=string.match(msg,'ifup of ('..W..'+)')
    return nil,make('BOOT-TL-GL-FW-RELOAD',(d and #d<=M.DETAIL_MAX) and d or '')
  end
  if string.find(name,'^tunnel_id_%d+$') and #name<=19 then
    -- GL's own tunnel-switch.sh rotation (a12-43): the devices have no VPN internet while it runs
    if string.find(msg,'proceeding with failover',1,true) then
      local iface=nil
      for cand in string.gmatch(msg,'interface (%a+%d+) still down') do
        if tunnel(cand) then iface=cand;break end
      end
      return nil,make('BOOT-TL-GL-ROTATION',(iface and #iface<=M.DETAIL_MAX) and iface or '')
    end
    local id=string.match(msg,'Tunnel switched successfully to (%d+)')
    if id and #id<=M.DETAIL_MAX then return nil,make('BOOT-TL-GL-ROTATION-DONE',id) end
    if string.find(msg,'no working tunnel found',1,true) then return nil,make('BOOT-TL-GL-ROTATION-FAILED','') end
    return nil,nil
  end
  local ovpn=string.find(name,'^ovpnclient%d+$')~=nil
  if name=='openvpn' or ovpn then
    local d=(ovpn and #name<=M.DETAIL_MAX) and name or ''
    if starts(msg,'Initialization Sequence Completed') then return nil,make('BOOT-TL-VPN-OVPN-UP',d) end
    if string.find(msg,'^OpenVPN %d') then return nil,make('BOOT-TL-VPN-OVPN-START',d) end
  end
  return nil,nil
end

local function parse(line)
  local dow,mon,day,hh,mi,ss,year,_,rest=string.match(line,STAMP)
  if not dow or not DAYS[dow] or not MONTHS[mon] then return nil end
  day,hh,mi,ss,year=tonumber(day),tonumber(hh),tonumber(mi),tonumber(ss),tonumber(year)
  if day<1 or day>31 or hh>23 or mi>59 or ss>60 or year<1970 or year>2999 then return nil end
  local wall=days(year,MONTHS[mon],day)*86400+hh*3600+mi*60+ss  -- naive: local wall clock read as UTC
  local i=string.find(rest,': ',1,true)
  if not i then return nil end
  local name=string.match(string.sub(rest,1,i-1),'^([^%[]*)')
  local mono,row=recognise(name,string.sub(rest,i+2))
  if mono==nil and row==nil then return nil end
  return {wall=wall,mono=mono,row=row}
end

local function keep(found,row,x,limit,seq)
  if not row or not (x>=0 and x<=limit) then return end
  found[#found+1]={t=math.floor(x+0.5),seq=seq,code=row.code,who=row.who,detail=row.detail,text_ru=row.text_ru,text_en=row.text_en}
end

local function build(logread_text,uptime_now,epoch_now,files)
  local text=type(logread_text)=='string' and string.sub(logread_text,1,M.LIMIT) or ''
  local uptime=num(uptime_now)
  if uptime and not (uptime>=0 and uptime<=M.MAX_T) then uptime=nil end
  local epoch=num(epoch_now)
  if epoch and not (epoch>=0 and epoch<=M.EPOCH_MAX) then epoch=nil end
  local boot=nil
  if uptime and epoch then boot=epoch-uptime end
  local limit=M.MAX_T
  if uptime then limit=math.min(M.MAX_T,uptime+M.SLACK) end
  local entries={}
  local pos,n=1,#text
  while pos<=n do
    local nl=string.find(text,'\n',pos,true)
    local line
    if nl then line=string.sub(text,pos,nl-1);pos=nl+1 else line=string.sub(text,pos);pos=n+1 end
    if string.sub(line,-1)=='\r' then line=string.sub(line,1,-2) end
    if #line<=M.MAX_LINE then
      local entry=parse(line)
      if entry then entries[#entries+1]=entry end
    end
  end
  local anchors,segments,seg_of={},{},{}
  for _,e in ipairs(entries) do
    if e.mono then
      anchors[#anchors+1]=e
      local off=e.wall-e.mono
      local last=segments[#segments]
      if not last or math.abs(off-last.first)>M.JUMP_SECONDS then
        segments[#segments+1]={first=off,off=off,hi=e.mono}
      else
        if off>last.off then last.off=off end
        last.hi=e.mono
      end
      seg_of[#anchors]=#segments
    end
  end
  local found={}
  local seen=0
  for seq,e in ipairs(entries) do
    local x
    if e.mono then
      seen=seen+1
      x=e.mono
    elseif #segments>0 then
      local pick=1
      if seen>0 then
        pick=seg_of[seen]
        local nxt=seg_of[seen+1]
        if nxt and nxt~=pick and e.wall-segments[nxt].off>=anchors[seen].mono-1 then pick=nxt end
      end
      x=e.wall-segments[pick].off
    elseif boot then x=e.wall-boot end
    if x then keep(found,e.row,x,limit,seq) end
  end
  if boot and type(files)=='table' then
    for index,pair in ipairs(FILES) do
      local mtime=num(files[pair[1]])
      if mtime and mtime>0 and mtime<=M.EPOCH_MAX then
        local x
        if #segments>0 then
          local tz=math.floor((segments[#segments].off-boot)/M.TZ_STEP+0.5)*M.TZ_STEP
          local wall=mtime+tz
          local pick=1
          for i=#segments,2,-1 do
            if wall-segments[i].off>=segments[i-1].hi-1 then pick=i;break end
          end
          x=wall-segments[pick].off
        else x=mtime-boot end
        keep(found,make(pair[2],''),x,limit,#entries+index)
      end
    end
  end
  table.sort(found,function(a,b)
    if a.t~=b.t then return a.t<b.t end
    if RANK[a.code]~=RANK[b.code] then return RANK[a.code]<RANK[b.code] end
    return a.seq<b.seq
  end)
  local rows,keys={},{}
  local episode=0
  for _,r in ipairs(found) do
    local key=r.code..'\n'..r.detail..'\n'..r.text_en
    -- a12-45 (Nano round 12 finding 7): the rotation rows carry the rotation episode (a kept DONE / FAILED row closes one), so a
    -- repeated rotation is shown again, the lines of one rotation once. Python: _build
    local closes=r.code=='BOOT-TL-GL-ROTATION-DONE' or r.code=='BOOT-TL-GL-ROTATION-FAILED'
    if r.code=='BOOT-TL-GL-ROTATION' or closes then key=key..'\n'..tostring(episode) end
    if not keys[key] then
      keys[key]=true
      rows[#rows+1]={t=r.t,who=r.who,code=r.code,text_ru=r.text_ru,text_en=r.text_en,detail=r.detail}
      if closes then episode=episode+1 end
      if #rows>=M.MAX_ROWS then break end
    end
  end
  return rows
end

-- build(logread_text, uptime_now, epoch_now, files) -> rows; never raises (junk lines and values are skipped)
function M.build(logread_text,uptime_now,epoch_now,files)
  local ok,rows=pcall(build,logread_text,uptime_now,epoch_now,files)
  if not (ok and type(rows)=='table') then rows={} end
  if canon then return canon.array(rows) end
  return rows
end

-- '+070 с  Auto   ...' (lang 'ru') or '+070 s  Auto   ...' (else); rows that are not well-formed are skipped
function M.format_rows(rows,lang)
  local out={}
  if type(rows)~='table' then return out end
  local ru=lang=='ru'
  pcall(function()
    for _,row in ipairs(rows) do
      if type(row)=='table' then
        local t,who,text=row.t,row.who,nil
        if ru then text=row.text_ru else text=row.text_en end
        if type(t)=='number' and t==t and t>=0 and t<=M.MAX_T and t==math.floor(t)
          and type(who)=='string' and M.WHO[who] and type(text)=='string' then
          out[#out+1]=string.format('+%03d %s  %-7s%s',t,ru and 'с' or 's',who,text)
        end
      end
    end
  end)
  return out
end

M.ONLINE_TEXT={ru='HomenSAI Auto VPN: интернет у устройств через %d с после включения (Пульт → Журнал → «Загрузка по секундам»)',
  en='HomenSAI Auto VPN: internet for the devices %d s after power-on (Console → Log → "Boot by seconds")'}
-- the second the clients had internet: our carry put them online, else GL took the network over (boot_timeline.py: the same).
-- a12-43 (P4/P8 after an owner Stop, VPN-FLT-046): if GL's tunnel-switch rotation ran at or after that second the devices did
-- not keep internet: the answer is the first rotation-done second from the LAST rotation row on, or nil (failed / no end)
function M.devices_online(rows)
  if type(rows)~='table' then return nil end
  local online,rot,done=nil,nil,{}
  for _,r in ipairs(rows) do
    if type(r)=='table' and type(r.t)=='number' and r.t==math.floor(r.t) then
      if online==nil and (r.code=='BOOT-TL-AUTO-CARRY-ON' or (r.code=='BOOT-TL-AUTO-CARRY-OFF' and r.detail=='SESSION-GL')) then online=r.t
      elseif r.code=='BOOT-TL-GL-ROTATION' then if rot==nil or r.t>rot then rot=r.t end
      elseif r.code=='BOOT-TL-GL-ROTATION-DONE' then done[#done+1]=r.t end
    end
  end
  if online==nil then return nil end
  if rot==nil or rot<online then return online end
  local best=nil
  for _,x in ipairs(done) do if x>=rot and (best==nil or x<best) then best=x end end
  return best
end
function M.online_text(seconds,lang)
  if lang=='ru' or lang=='en' then return string.format(M.ONLINE_TEXT[lang],seconds) end
  return string.format(M.ONLINE_TEXT.en,seconds)..'\n\n'..string.format(M.ONLINE_TEXT.ru,seconds)
end

return M
