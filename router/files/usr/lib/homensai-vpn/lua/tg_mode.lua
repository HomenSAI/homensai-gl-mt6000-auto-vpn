-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- tg_mode.lua: a12-103 (owner 28.11.2026 23:00 «Telegram по режиму»): every Telegram message says which mode runs NOW and its notices
-- fit that mode. Twin of tg_mode.py (the reference text: facts, mode line, frame, mode class); shared cases router/tests/tg_mode_cases.json.
-- gather(read, status, up): read(path) -> text | nil is the only input besides the product status and /proc/uptime; only files the module
-- and the product already keep are read, no command, no network probe in the send path; never raises.
local canon=require('canon')

local M={}
local NULL=canon.null
M.CONF='/etc/homensai-ov'
M.RAM='/var/run/homensai-ov'
M.TEST_MARK='/tmp/homensai-ov-test'
M.AUTO_RETIRED_FLAG='/usr/share/homensai-vpn/auto-retired'
M.TAKEOVER_MARKS={'gl-backup.json','gl-backup.2.json','gl-neutral/99-vpn-client-tunnel-switch','gl-neutral/network-rules'}
M.FRESH=90
M.KEYS={'mode','test','auto','gl','proto','server','internet','lines','speed'}
-- a12-112 (owner 02.12.2026 13:58): the last known internet speed in the mode line (see py SPEED_FILE / speed_of / speed_part)
M.SPEED_FILE='/etc/homensai-vpn/speed-history.json'
M.SPEED={ru={'скорость','Мбит/с','замер','ещё не измерялась'},en={'speed','Mbit/s','measured','not measured yet'}}
M.TEST={en='[test] ',ru='[тест] '}
local UNKNOWN={en='unknown',ru='неизвестно'}

local function is_dict(v) return canon.is_object(v) end
local function list(v) if canon.is_array(v) then return v end;return {} end
local function num(v)
  if type(v)=='boolean' then return nil end
  local n=canon.number(v);if n==nil or n~=n then return nil end;return n
end
local function str(v) return type(v)=='string' end

function M.empty() return {test=false} end

local function rawread(read,path)
  local ok,text=pcall(read,path)
  if ok and type(text)=='string' then return text end
  return nil
end
local function json(read,path)
  local text=rawread(read,path)
  if text==nil or text=='' then return nil end
  local ok,v=pcall(canon.decode,text)
  if ok and v~=nil and v~=NULL then return v end
  return nil
end
local function exists(read,path) return rawread(read,path)~=nil end
local function mbps(v)
  v=num(v)
  if v==nil or v<0 or v>100000 then return nil end
  if v<10 then return string.format('%.1f',v) end
  return string.format('%.0f',v)
end
function M.speed_of(read)
  local d=json(read,M.SPEED_FILE)
  local data=is_dict(d) and d.data or nil
  local rows=is_dict(data) and data.results or nil
  if not canon.is_array(rows) then return nil end
  local bt,bd,bu
  for _,r in ipairs(rows) do
    if is_dict(r) then
      local t=num(r.time)
      local down,up=mbps(r.download_mbps),mbps(r.upload_mbps)
      if t~=nil and t>=0 and t<=4e9 and (down~=nil or up~=nil) and (bt==nil or t>=bt) then bt,bd,bu=t,down,up end
    end
  end
  if bt==nil then return nil end
  return {down=bd,up=bu,at=os.date('%d.%m %H:%M',math.floor(bt))}
end
M.NAMECAP={ru='Скорость',en='Speed'}  -- a13-119: the speed line of the bulleted mode block (see py)
function M.speed_part(f,lang,bullet)
  lang=lang=='ru' and 'ru' or 'en'
  local w=M.SPEED[lang]
  local s=type(f)=='table' and f.speed or nil
  local head=bullet and ('\n• '..M.NAMECAP[lang]..': ') or (' · '..w[1]..': ')
  if type(s)~='table' or type(s.at)~='string' then return head..w[4] end
  local function v(x)
    if type(x)~='string' then return UNKNOWN[lang] end
    if lang=='ru' then x=string.gsub(x,'%.',',') end
    return x..' '..w[2]
  end
  return head..'↓ '..v(s.down)..' ↑ '..v(s.up)..' ('..w[3]..' '..s.at..')'
end

local function dev_ok(v) return str(v) and (string.match(v,'^ov[wo]%d$')~=nil or string.match(v,'^ov[wo]%d%d$')~=nil) end
local function tid_ok(v) return str(v) and #v>=1 and #v<=31 and string.find(v,'^[A-Za-z0-9_.-]+$')~=nil end
local function iface_ok(v) return str(v) and #v>=1 and #v<=15 and string.find(v,'^[A-Za-z0-9_.-]+$')~=nil end

local function strip(s) return (string.gsub(string.gsub(s,'^ +',''),' +$','')) end
function M.clean(v)
  if not str(v) then return nil end
  local o={}
  for c in string.gmatch(v,'[%z\1-\127\194-\244][\128-\191]*') do  -- a13-152: Cyrillic letters stay (see py)
    local a,b=string.byte(c,1,2)
    if #c==1 then if string.find(c,'^[A-Za-z0-9 ._:#()+/,%-]$') then o[#o+1]=c end
    elseif #c==2 and (a==208 or a==209 or (a==210 and (b==144 or b==145))) then o[#o+1]=c end
  end
  local i,j=1,#o
  while i<=j and o[i]==' ' do i=i+1 end
  while j>=i and o[j]==' ' do j=j-1 end
  j=math.min(j,i+39)
  local s=strip(table.concat(o,'',i,j))
  if s=='' then return nil end
  return s
end
function M.place(s,host)
  if not is_dict(s) then s={} end
  local name=M.clean(s.name) or M.clean(s.host) or M.clean(host)
  local cc=nil
  if str(s.country) and string.find(s.country,'^[A-Za-z][A-Za-z]$') then cc=string.upper(s.country) end
  local parts={}
  if cc then parts[#parts+1]=cc end
  local city=M.clean(s.city)
  if city then parts[#parts+1]=city end
  local where=table.concat(parts,', ')
  if name==nil then if where~='' then return where end;return nil end
  if where~='' then return name..' ('..where..')' end
  return name
end
local function by(items,key,value)
  for _,x in ipairs(list(items)) do if is_dict(x) and x[key]==value then return x end end
  return nil
end

function M.mode_of(read)
  local m=json(read,M.CONF..'/mode.json')
  if m==nil then
    if rawread(read,M.CONF..'/mode.json')~=nil then return 'unknown' end
    for _,x in ipairs(M.TAKEOVER_MARKS) do if exists(read,M.CONF..'/'..x) then return 'unknown' end end
    return exists(read,M.CONF..'/orphan-hold') and 'hold' or 'gl'
  end
  local v=is_dict(m) and m.mode or nil
  if v=='off' then return exists(read,M.CONF..'/orphan-hold') and 'hold' or 'gl' end
  if v=='on' then return 'own' end
  if v=='enabling' then return 'enabling' end
  if v=='restoring' then return exists(read,M.CONF..'/gl-hold.json') and 'hold' or 'restoring' end
  return 'unknown'
end

local function own(read,up,f)
  local eg=json(read,M.RAM..'/egress.json')
  local devs={}
  for _,e in ipairs(list(is_dict(eg) and eg.devs or nil)) do if is_dict(e) and dev_ok(e.dev) then devs[#devs+1]=e end end
  local function fresh(v)
    v=num(v);return v~=nil and up~=nil and v<=up+5 and up-v<=M.FRESH
  end
  local live=is_dict(eg) and fresh(eg.up)
  local ok,pair={},{}
  for _,e in ipairs(devs) do
    if live and fresh(e.ok) then ok[#ok+1]=e end
    if e.role=='pair' then pair[#pair+1]=e end
  end
  if live then
    if #pair>0 then
      f.internet=false
      for _,e in ipairs(ok) do if e.role=='pair' then f.internet=true end end
    else f.internet=#ok>0 end
  end
  local carrier=nil
  for _,e in ipairs(ok) do if e.role=='pair' then carrier=e;break end end
  carrier=carrier or pair[1] or ok[1] or devs[1]  -- a silent pair is shown as it is, never a lane in its place
  local model=json(read,M.CONF..'/model.json')
  if not is_dict(model) then model=nil end
  if model then
    local n=0
    for _,c in ipairs(list(model.channels)) do if is_dict(c) and c.enabled~=false then n=n+1 end end
    f.lines=n
  end
  if carrier==nil then return end
  f.proto=string.sub(carrier.dev,1,3)=='ovw' and 'WireGuard' or 'OpenVPN'
  local tid=tid_ok(carrier.tunnel) and carrier.tunnel or nil
  if tid==nil or model==nil then return end
  if f.proto=='WireGuard' then
    local t=by(model.tunnels,'id',tid)
    local s=(t and t.active~=nil and t.active~=NULL) and by(model.servers,'id',t.active) or nil
    f.server=s and M.place(s) or nil
  else
    local ov=json(read,M.RAM..'/ovpn.json')
    local x=is_dict(ov) and ov[tid] or nil
    local host=is_dict(x) and str(x.host) and x.host or nil
    local e=by(model.openvpn,'id',tid)
    local s=(e and host) and by(e.servers,'host',host) or nil
    if s~=nil or host~=nil then f.server=M.place(s,host) end
  end
end

function M.gather(read,status,up)
  local f=M.empty()
  pcall(function()
    f.test=exists(read,M.TEST_MARK)
    f.auto=exists(read,M.AUTO_RETIRED_FLAG) and 'off' or nil
    f.mode=M.mode_of(read)
    if f.mode=='gl' then
      local profiles=is_dict(status) and status.profiles or nil
      if canon.is_array(profiles) then
        local gl,seen={},{}
        for _,p in ipairs(profiles) do
          local i=is_dict(p) and p.interface or nil
          if iface_ok(i) and not seen[i] then seen[i]=true;gl[#gl+1]=i end
        end
        f.gl=gl
      end
    elseif f.mode=='own' then own(read,num(up),f) end
  end)
  pcall(function() f.speed=M.speed_of(read) end)
  return f
end

function M.mode_class(f)
  local m=type(f)=='table' and f.mode or nil
  if m=='gl' then return 'gl' end
  if m=='own' then return 'own' end
  if m=='enabling' or m=='restoring' or m=='hold' or m=='unknown' then return 'transition' end
  return nil
end

local function yes(v,lang)
  if v==true then return lang=='ru' and 'да' or 'yes' end
  if v==false then return lang=='ru' and 'нет' or 'no' end
  return UNKNOWN[lang]
end

function M.mode_line(f,lang)
  lang=lang=='ru' and 'ru' or 'en'
  if type(f)~='table' then f=M.empty() end
  local u=UNKNOWN[lang]
  local m=f.mode
  if m=='own' then
    local lines=(type(f.lines)=='number' and f.lines==math.floor(f.lines)) and string.format('%d',f.lines) or u
    if lang=='ru' then
      return 'Режим: Свой VPN\n• Протокол: '..(f.proto or u)..'\n• Сервер: '..(f.server or u)..'\n• Интернет через VPN: '..yes(f.internet,lang)..'\n• Линий: '..lines..M.speed_part(f,lang,true)
    end
    return 'Mode: Own VPN\n• Protocol: '..(f.proto or u)..'\n• Server: '..(f.server or u)..'\n• Internet via VPN: '..yes(f.internet,lang)..'\n• Lines: '..lines..M.speed_part(f,lang,true)
  end
  if m=='gl' then
    local vpn=u
    if type(f.gl)=='table' then
      if #f.gl>0 then vpn=table.concat(f.gl,', ') else vpn=lang=='ru' and 'не поднят' or 'not up' end
    end
    local auto=f.auto=='off' and (lang=='ru' and 'выключен' or 'off') or u
    if lang=='ru' then return 'Режим: GL\n• VPN GL: '..vpn..'\n• Auto: '..auto..M.speed_part(f,lang,true) end
    return 'Mode: GL\n• GL VPN: '..vpn..'\n• Auto: '..auto..M.speed_part(f,lang,true)
  end
  if m=='enabling' then return lang=='ru' and 'Режим: переход — включается «Свой VPN»' or 'Mode: transition — «Own VPN» is being enabled' end
  if m=='restoring' then return lang=='ru' and 'Режим: переход — возврат на GL' or 'Mode: transition — returning to GL' end
  if m=='hold' then
    return lang=='ru' and 'Режим: переход — возврат на GL, блокировка держится (ждём VPN GL)'
      or "Mode: transition — returning to GL, the block holds (waiting for GL's VPN)"
  end
  if m=='unknown' then
    return lang=='ru' and 'Режим: неизвестно — файл режима «Свой VPN» не читается, блокировка модуля остаётся'
      or 'Mode: unknown — the «Own VPN» mode file does not read, the module block stays'
  end
  return lang=='ru' and 'Режим: неизвестно' or 'Mode: unknown'
end

M.REPORT_NOTE={
  own={ru='Сейчас VPN ведёт «Свой VPN»: раздел «Свой VPN» — текущий VPN; строки о контроллере GL и Auto ниже описывают GL, а не текущий VPN.',
       en='Now «Own VPN» runs the VPN: the «Own VPN» section is the current VPN; the lines below about the GL controller and Auto describe GL, not the current VPN.'},
  transition={ru='Идёт смена режима: строки ниже о каналах GL могут быть неполными.',
              en='The mode is changing: the lines below about GL channels may be incomplete.'}}

local function split(text,sep)
  local out,pos={},1
  while true do
    local a,b=string.find(text,sep,pos,true)
    if not a then out[#out+1]=string.sub(text,pos);return out end
    out[#out+1]=string.sub(text,pos,a-1);pos=b+1
  end
end
local function starts(s,p) return string.sub(s,1,#p)==p end
local function cyrillic(s) return string.find(s,'[\208\209\210\211][\128-\191]')~=nil end
local function has_num(s) return string.find(s,'%(%d%d%d%-%d%d%d%-%d%d%d%)')~=nil end
local function has_code(s) return string.find(s,'%u[%u%d]*%-[%u%d]')~=nil end

function M.frame_block(block,f,report)
  if string.find(block,'%S')==nil then return block end
  local lines=split(block,'\n')
  for _,x in ipairs(lines) do if starts(x,'Режим: ') or starts(x,'Mode: ') then return block end end
  local lang=cyrillic(block) and 'ru' or 'en'
  local at=nil
  if string.find(lines[1],':%s*$') then at=1
  else
    for i,x in ipairs(lines) do if has_num(x) then at=i;break end end
    if at==nil then for i,x in ipairs(lines) do if has_code(x) then at=i;break end end end
    at=at or 1
  end
  local add={M.mode_line(f,lang)}
  local cls=M.mode_class(f)
  if report and M.REPORT_NOTE[cls] then add[#add+1]=M.REPORT_NOTE[cls][lang] end
  for k=#add,1,-1 do table.insert(lines,at+1,add[k]) end
  if type(f)=='table' and f.test==true and not (starts(lines[1],M.TEST.en) or starts(lines[1],M.TEST.ru)) then
    lines[1]=M.TEST[lang]..lines[1]
  end
  return table.concat(lines,'\n')
end

function M.frame(text,f,report)
  if type(text)~='string' then return text end
  local ok,out=pcall(function()
    local blocks=split(text,'\n\n')
    for i,b in ipairs(blocks) do blocks[i]=M.frame_block(b,f,report) end
    return table.concat(blocks,'\n\n')
  end)
  if ok then return out end
  return text
end

-- the facts of this router now: d.read (the sender deps), the status of this round (d.status) or <runtime>/status.json, d.clock() = uptime
function M.current(d)
  local read=function(path)
    if d and d.read then return d.read(path) end
    local fh=io.open(path,'rb');if not fh then return nil end
    local t=fh:read(1048577);fh:close();return t or ''
  end
  local status=d and d.status or nil
  if not is_dict(status) and d and d.runtime then status=json(read,d.runtime..'/status.json') end
  local up=nil
  if d and d.clock then local ok,v=pcall(d.clock);if ok then up=num(v) end end
  return M.gather(read,status,up)
end

return M
