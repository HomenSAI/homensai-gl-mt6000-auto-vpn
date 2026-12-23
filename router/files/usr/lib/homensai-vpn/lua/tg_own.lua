-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-108 tg (owner 29.11.2026 22:00 / 22:05 / 22:23): the «Own VPN» part of the Telegram messages in the three layouts (compact / lamps /
-- timeline). Python twin: tg_own.py (the reference: read its header - the files it reads, the layouts, the rules). Shared cases:
-- router/tests/tg_own_cases.json (gen_tg_own_cases.py) checked by router/tests/lua/test_tg_own.lua.
--   M.notice_lines(read,d,lang,layout,line,code_key,extra) M.report_lines(read,d,lang,layout,line,minutes) M.waits(read,d,item)
--   M.timeline_item(item,d) M.layout_of(v)
local canon=require('canon')
local tm=require('tg_mode')
local M={}
local NULL=canon.null
M.CONF,M.RAM=tm.CONF,tm.RAM
M.CODES_LUA='/usr/lib/homensai-ov/lua/ov_codes.lua'
M.PLACES='/usr/lib/homensai-vpn/places.json'
M.BOARD='/tmp/sysinfo/board_name'
M.LAYOUTS={'compact','lamps','timeline'}
M.CORE_FRESH=30
M.RECENT=50  -- a13-152: how many transitions the recorder keeps (ov_trans)
M.STATE_FILE='/core-state.json'  -- a13-137 F13 (see py)
M.BOOT_WAIT=600
M.WINDOW=600
M.ERR_SHOW=6
M.TRANS_SHOW=8
local NO_GAP={['bridge-back']=true,['return-primary']=true}
local TIMELINE={['power-cut']=true,boot=true,['gl-hold']=true,['gl-hold-end']=true,['auto-return']=true}
local KINDS={['power-cut']=true,reboot=true,crash=true}
local PS={wg='WG',ovpn='OVPN'}
local PL={wg='WireGuard',ovpn='OpenVPN'}
local SEV={perm=0,temp=1}
local LAMP={g='🟢',y='🟡',r='🔴'}
local MARK={g='✅',y='⚠',r='❌'}
local floor=math.floor
local T={
  own={'Own VPN','Свой VPN'},
  pair={'Main VPN','Основной VPN'},lane={'Line %s','Линия %s'},pair_d={'main VPN','основной VPN'},
  nodata={'no data','нет данных'},noclock={'no data (clock not synchronised)','нет данных (часы не сверены)'},
  on={'%s → %s power on','%s → %s включено'},
  in_s={'%s · in %s','%s · за %s'},not_up={'not up yet','ещё не поднялась'},
  no_bt={'no data — «Own VPN» published no timeline of this boot','нет данных — «Свой VPN» не публиковал хронологию этой загрузки'},
  late={'no data — «Own VPN» was started %s after the power-on, not by the boot','нет данных — «Свой VPN» запущен через %s после включения, не загрузкой'},
  gap={'🌐 Without internet: %s','🌐 Без интернета: %s'},
  upto={'up to %s','до %s'},
  atleast={'at least %s (no sign of life before the cut)','не меньше %s (нет признака жизни до обрыва)'},
  atleast_c={'at least %s (the clock is not synchronised)','не меньше %s (часы не сверены)'},
  gap_none={'no data — the internet through the VPN is not confirmed yet','нет данных — интернет через VPN ещё не подтверждён'},
  errs={'⚠ Errors','⚠ Ошибки'},errs_p={'⚠ Errors in the period','⚠ Ошибки за период'},
  no_errs={'✅ No errors','✅ Ошибок нет'},no_errs_p={'✅ No errors in the period','✅ Ошибок за период нет'},
  since_j={' (the journal holds them since %s)',' (журнал хранит их с %s)'},
  more={'… and %d more codes (the journal on the page)','… и ещё кодов: %d (журнал на странице)'},
  sec_ch={'━━━━━ Channels ━━━━━','━━━━━ Каналы ━━━━━'},sec_err={'━━━━━ Errors ━━━━━','━━━━━ Ошибки ━━━━━'},
  sec_sum={'━━━━━ Summary ━━━━━','━━━━━ Итог ━━━━━'},none={'none','нет'},
  up_b={'up %s · in %s','поднялся %s · за %s'},not_up_b={'not up yet','ещё не поднялся'},
  foot={'Without internet %s · power %s','Без интернета %s · питание %s'},
  router={'Router','Роутер'},tl={'⚡ %s · Own VPN · timeline','⚡ %s · Свой VPN · хронология'},
  d_alive={'last sign of life','последний признак жизни'},d_alive_none={'last sign of life: no data','последний признак жизни: нет данных'},
  d_nonet={' (no internet already)',' (интернета уже не было)'},
  d_power={'power back','питание вернулось'},d_tun={'«Own VPN» tunnels up','туннели «Свой VPN» подняты'},
  d_net={'🌐 internet through the VPN','🌐 интернет через VPN'},['in']={'in %s','за %s'},
  d_total={'Total: without internet %s','Итог: без интернета %s'},
  quiet={'the whole period without a transition','весь период без переходов'},
  since={'since %s','с %s'},boot_how={'power-on, in %s','включение питания, за %s'},
  kind_in={'%s in %s','%s за %s'},q={' · %s · loss %s',' · %s · потери %s'},ms={'%d ms','%d мс'},
  uptime={'🌐 Internet (main VPN): %s · outages: %d','🌐 Интернет (основной VPN): %s · отключений: %d'},
  uptime_b={'Internet (main VPN) %s · outages %d','Интернет (основной VPN) %s · отключений %d'},
  gaps={' · %s in total · the longest %s',' · всего %s · самое долгое %s'},
  part={' · counted for %s only',' · данные только за %s'},
  no_wall={' · not counted (no time): %d',' · не учтено (нет времени): %d'},
  off_unk={' · the time without power is unknown',' · время без питания неизвестно'},
  tr={'🔀 Transitions (%d):','🔀 Переходы (%d):'},tr_b={'Transitions (%d):','Переходы (%d):'},
  tr_none={'🔀 No transitions','🔀 Переходов нет'},
  cut={'cut by a power loss (%s)','прерван отключением питания (%s)'},
  boot_row={'power-on: without internet %s','включение питания: без интернета %s'},
  now={'📶 Now: %s','📶 Сейчас: %s'},
  d_sum={'Total: internet (main VPN) %s · outages %d','Итог: интернет (основной VPN) %s · отключений %d'},
  stale={'no data — the module does not answer (its last data came %s ago)','нет данных — модуль не отвечает (последние данные были %s назад)'},
  nocore={'no data — the module published no state in this boot','нет данных — модуль не публиковал состояние в этой загрузке'},
}
local EV={['power-cut']={'⚡','Power was lost','Питание пропадало'},reboot={'🔄','Reboot','Перезагрузка'},
  crash={'⚠','Crash and reboot','Сбой и перезагрузка'},none={'⚡','The router booted','Роутер загрузился'}}
local INET={[true]={'internet up','интернет есть'},[false]={'no internet','интернета нет'},none={'internet: no data','интернет: нет данных'}}
local TK={['server-change']={'server change','смена сервера'},['protocol-change']={'protocol switch','смена протокола'},
  ['bridge-start']={'bridge on','мост включён'},['bridge-back']={'back from the bridge','возврат с моста'},
  ['bridge-end']={'bridge: nobody answered','мост: никто не ответил'},['return-primary']={'back to the primary','возврат на основной'},
  ['walk-exhausted']={'no server answered','ни один сервер не ответил'},recovered={'recovered on the same server','восстановился сам'},
  switch={'a switch','переход'},server={"your server change","ваша смена сервера"}}
local TK_NONE={'transition','переход'}
local CODES_CACHE={}

local function ix(lang) if lang=='ru' then return 2 end;return 1 end
local function t(key,lang) return T[key][ix(lang)] end
function M.layout_of(v) if v=='compact' or v=='lamps' or v=='timeline' then return v end;return 'compact' end
local function is_dict(v) return canon.is_object(v) end
local function dict(v) if is_dict(v) then return v end;return nil end
local function list(v) if canon.is_array(v) then return v end;return {} end
local function num(v)
  if type(v)=='boolean' or v==nil or v==NULL then return nil end
  local n=canon.number(v);if n==nil or n~=n then return nil end;return n
end
local function int(v) local n=num(v);if n==nil then return nil end;return floor(n) end
local function text(read,path)
  local ok,x=pcall(read,path)
  if ok and type(x)=='string' then return x end
  return nil
end
local function json(read,path)
  local x=text(read,path)
  if x==nil or x=='' then return nil end
  local ok,v=pcall(canon.decode,x)
  if ok and v~=nil and v~=NULL then return v end
  return nil
end
local function fmt(f,...) return string.format(f,...) end
local function d_(n) return fmt('%d',floor(n)) end
local function join(parts,sep) local o={};for i=1,#parts do if parts[i]~=nil and parts[i]~=false and parts[i]~='' then o[#o+1]=parts[i] end end;return table.concat(o,sep) end
local function add(out,...) for _,v in ipairs({...}) do out[#out+1]=v end end

-- formatting (see py) ------------------------------------------------------------------------------------------------------------------
local function civil(z)
  z=z+719468
  local era=floor((z>=0 and z or z-146096)/146097)
  local doe=z-era*146097
  local yoe=floor((doe-floor(doe/1460)+floor(doe/36524)-floor(doe/146096))/365)
  local doy=doe-(365*yoe+floor(yoe/4)-floor(yoe/100))
  local mp=floor((5*doy+2)/153)
  return (mp<10 and mp+3 or mp-9),doy-floor((153*mp+2)/5)+1
end
function M.hms(x,d,short)
  x=floor(x);local tz=floor(num(d.tz) or 0);local now=floor(d.now)
  local loc=x+tz
  local day,sod=floor(loc/86400),loc%86400
  local s
  if short then s=fmt('%02d:%02d',floor(sod/3600),floor(sod%3600/60))
  else s=fmt('%02d:%02d:%02d',floor(sod/3600),floor(sod%3600/60),sod%60) end
  if day~=floor((now+tz)/86400) then local m,dd=civil(day);s=fmt('%02d.%02d %s',dd,m,s) end
  return s
end
local hms=M.hms
function M.dur(sec,lang,short)
  sec=math.max(0,floor(sec))
  local ru=lang=='ru'
  local s_=ru and 'с' or 's'
  local m_
  if short then m_=ru and 'м' or 'm' else m_=ru and 'мин' or 'min' end
  local h_=ru and 'ч' or 'h'
  if sec<60 then return fmt('%d %s',sec,s_) end
  if sec<3600 then return fmt('%d %s %d %s',floor(sec/60),m_,sec%60,s_) end
  return fmt('%d %s %d %s',floor(sec/3600),h_,floor(sec%3600/60),m_)
end
local dur=M.dur
function M.dsec(ds,lang,short)
  ds=math.max(0,floor(ds))
  if ds<600 then return fmt('%d%s%d %s',floor(ds/10),lang=='ru' and ',' or '.',ds%10,lang=='ru' and 'с' or 's') end
  return dur(floor(ds/10),lang,short)
end
local dsec=M.dsec
local function pct(pm,lang)
  if pm>=1000 then return '100 %' end
  return fmt('%d%s%d %%',floor(pm/10),lang=='ru' and ',' or '.',pm%10)
end
function M.split_line(x)
  local head,title=x,''
  local a,b=string.find(x,' — ',1,true)
  if a then head,title=string.sub(x,1,a-1),string.sub(x,b+1) end
  local p1,p2=string.match(head,'^(%S+) (%S+)')
  if p1 and string.sub(p2,1,1)=='(' then head=p1..' '..p2 end
  return head,title
end
local split_line=M.split_line

-- the data --------------------------------------------------------------------------------------------------------------------------
local function codes(read)
  local x=text(read,M.CODES_LUA)
  if x==nil then return {} end
  local k=#x
  if CODES_CACHE[k]==nil then
    CODES_CACHE={}
    local c={}
    for code,key,cls in string.gmatch(x,'{"(VPN%-OWN%-%d%d%d)","(OWN%-[A-Z0-9%-]+)","([a-z]+)"') do c[code]={key,cls} end
    CODES_CACHE[k]=c
  end
  return CODES_CACHE[k]
end
local function events(read)
  local out={}
  for _,name in ipairs({'events.log.1','events.log'}) do
    local x=text(read,M.RAM..'/'..name) or ''
    for ln in string.gmatch(x..'\n','([^\n]*)\n') do
      local u,code,rest=string.match(ln,'^(%d+%.?%d*) (VPN%-OWN%-%d%d%d)(.*)$')
      if u and (rest=='' or string.sub(rest,1,1)==' ') and not string.find(u,'%.$') then out[#out+1]={tonumber(u),code} end
    end
  end
  return out
end
local function host(read)
  local x=text(read,M.BOARD) or ''
  local h=string.match(x,'^[a-z0-9%-]+,([a-z0-9%-]+)%s*$')
  if h and #h>=2 and #h<=24 then return string.upper(h) end
  return nil
end
local function by(items,key,value)
  for _,x in ipairs(list(items)) do if is_dict(x) and x[key]==value then return x end end
  return nil
end
local function boot_ok(v) return type(v)=='string' and #v>=1 and #v<=64 and string.find(v,'^[A-Za-z0-9%-]+$')~=nil end

local function live_row(cid,tid,sid,state,facts)
  local f=dict((dict(facts) or {}).tunnel) or {}
  local ms,loss=num(f.ms),num(f.loss)
  return {id=cid,carrier=type(tid)=='string' and tid or nil,server=type(sid)=='string' and sid or nil,state=type(state)=='string' and state or nil,
    rtt=ms~=nil and floor(ms+0.5) or nil,loss=loss~=nil and floor(loss+0.5) or nil}
end
function M.daemon_gone(read)  -- a13-137 R2-7: the daemon that wrote the core state is known gone (see py daemon_gone)
  local pid=json(read,M.RAM..'/daemon.pid')
  if type(pid)~='number' or pid~=math.floor(pid) then return true end  -- R3-7: no / broken pid file = gone, the rpc's rule (see py)
  local cmd=text(read,'/proc/'..string.format('%d',pid)..'/cmdline')
  return not (type(cmd)=='string' and cmd:find('ov_main',1,true)~=nil and cmd:find('daemon',1,true)~=nil)
end

function M.live(cs)  -- a13-137 F13: the carriers now by the core state, the pair first (see py live)
  local out={}
  if cs==nil then return out end
  local pair=dict(cs.pair)
  if pair~=nil and type(pair.channel)=='string' then
    local c=dict(pair.carrier) or {}
    out[#out+1]=live_row(pair.channel,c.tunnel,c.server,c.state,c.facts)
  end
  for _,ln in ipairs(list(cs.lanes)) do
    if is_dict(ln) and type(ln.id)=='string' then
      local v=dict(ln.via) or {}
      out[#out+1]=live_row(ln.id,v.tunnel,v.server,ln.state,ln.facts)
    end
  end
  return out
end

local function state(read,d)
  local boot=boot_ok(d.boot) and d.boot or nil
  local up=num(d.up)
  local core=dict(json(read,M.RAM..'/core.json'))
  if core~=nil and (boot==nil or core.boot~=boot) then core=nil end
  local bt=core~=nil and dict(core.bt) or nil
  if bt~=nil and (bt.b~=boot or int(bt.start)==nil) then bt=nil end
  local bw=nil
  if core~=nil and core.synced==true and up~=nil then bw=floor(d.now-up) end
  local cs=dict(json(read,M.RAM..M.STATE_FILE))
  local cm=cs~=nil and dict(cs.meta) or nil
  if cm==nil or boot==nil or cm.boot~=boot or num(cm.up)==nil then cs,cm=nil,nil end
  local lim=cm~=nil and num(cm.stale_after_s) or nil
  local fresh=cs~=nil and up~=nil and up-num(cm.up)>=-5 and up-num(cm.up)<=(lim or M.CORE_FRESH)
  if fresh and cm.source~='rpc' and M.daemon_gone(read) then fresh=false end  -- a13-137 R2-7 (see py)
  local trans=dict(json(read,M.RAM..'/transitions.json')) or dict(json(read,M.CONF..'/transitions.json')) or {}
  local tlog=dict(json(read,M.CONF..'/trans-log.json')) or {}
  local places=dict((dict(json(read,M.PLACES)) or {}).countries) or {}
  local recent,cuts={},{}
  for _,r in ipairs(list(trans.recent)) do if is_dict(r) then recent[#recent+1]=r end end
  for _,r in ipairs(list(tlog.done)) do if is_dict(r) and r.i==1 and r.k=='switch' then cuts[#cuts+1]=r end end
  local lives=M.live(cs)
  local byid={}
  for _,c in ipairs(lives) do byid[c.id]=c end
  return {core=core,cs=cs,lives=lives,live=byid,fresh=fresh,bt=bt,bw=bw,up=up,model=dict(json(read,M.CONF..'/model.json')) or {},
    ovpn=dict(json(read,M.RAM..'/ovpn.json')) or {},places=places,host=host(read),recent=recent,cuts=cuts,ev=events(read),codes=codes(read)}
end

local function proto(s,tid,p)
  if PS[p or ''] then return p end
  if tid~=nil and by(s.model.tunnels,'id',tid)~=nil then return 'wg' end
  if tid~=nil and by(s.model.openvpn,'id',tid)~=nil then return 'ovpn' end
  return nil
end
local function server(s,tid,sid,p)
  p=proto(s,tid,p)
  local rec,hostname=nil,nil
  if p=='ovpn' then
    local e=by(s.model.openvpn,'id',tid)
    if e~=nil and sid~=nil then rec=by(e.servers,'id',sid) end
    if rec==nil and sid==nil then
      local o=type(tid)=='string' and dict(s.ovpn[tid]) or nil
      hostname=o and o.host or nil
      if e~=nil and type(hostname)=='string' then rec=by(e.servers,'host',hostname) end
    end
  elseif sid~=nil then rec=by(s.model.servers,'id',sid) end
  rec=rec or {}
  local name=tm.clean(rec.name) or tm.clean(rec.host) or tm.clean(hostname) or tm.clean(sid)
  if name and string.find(name,'.',1,true) and not string.match(name,'^[0-9.]+$') then
    local first=string.match(name,'^([^.]*)')
    if first~='' then name=first end
  end
  local cc=nil
  if type(rec.country)=='string' and string.match(rec.country,'^[A-Za-z][A-Za-z]$') then cc=string.upper(rec.country) end
  return name,cc
end
local function country(s,cc,lang)
  local x=cc and s.places[string.lower(cc)] or nil
  if canon.is_array(x) and #x==2 and type(x[1])=='string' and type(x[2])=='string' then
    if lang~='ru' then return tm.clean(x[1]) end
    return x[2]
  end
  return cc
end
local function label(s,cid,lang,tl)
  local c=by(s.model.channels,'id',cid)
  if c~=nil and c.role=='pair' then return t(tl and 'pair_d' or 'pair',lang) end
  local tg=c~=nil and dict(c.targets) or nil
  local name=(c~=nil and tm.clean(c.label) or nil) or (tg~=nil and tm.clean(tg.set) or nil) or tm.clean(cid) or '?'
  if tl then return name end
  return fmt(t('lane',lang),name)
end
local function chan_order(s)
  local pairs_,lanes={},{}
  for _,c in ipairs(list(s.model.channels)) do
    if is_dict(c) and type(c.id)=='string' and c.enabled~=false then
      if c.role=='pair' then pairs_[#pairs_+1]={c.id,'pair'} else lanes[#lanes+1]={c.id,'lane'} end
    end
  end
  for _,x in ipairs(lanes) do pairs_[#pairs_+1]=x end
  return pairs_
end
local function short_which(s,tid,sid,p)
  p=proto(s,tid,p)
  local name,cc=server(s,tid,sid,p)
  return join({PS[p or ''],name,cc},' ')
end
local function quality(s,cid)  -- a13-137 F13: the core state's verdict; R2-6: the row of THIS channel (see py)
  local x={}
  if cid~=nil then
    for _,c in ipairs(s.lives) do if c.id==cid then x=c;break end end
  end
  local rtt,loss,st=x.rtt,x.loss,x.state
  local lamp
  if st=='alive' then
    lamp='g'  -- a13-152: the core's verdict alone; its own limits (20 %, 300 ms) made it amber where the page is green
  elseif st=='checking' or st=='wait_sites' or st=='unchecked' or st=='paused' then lamp='y'
  else lamp='r' end
  return lamp,rtt,loss
end
local function errors(s,lo,hi)
  local seen,keys,first={},{},nil
  for _,e in ipairs(s.ev) do
    local u,code=e[1],e[2]
    if first==nil or u<first then first=u end
    local row=s.codes[code]
    if row~=nil and SEV[row[2]]~=nil and u>=lo and u<=hi then
      local x=seen[code]
      if x==nil then seen[code]={code=code,key=row[1],sev=row[2],n=1,first=u,last=u};keys[#keys+1]=code
      else x.n=x.n+1;x.last=math.max(x.last,u);x.first=math.min(x.first,u) end
    end
  end
  local out={}
  for _,k in ipairs(keys) do out[#out+1]=seen[k] end
  table.sort(out,function(a,b)
    if SEV[a.sev]~=SEV[b.sev] then return SEV[a.sev]<SEV[b.sev] end
    if a.n~=b.n then return a.n>b.n end
    if a.last~=b.last then return a.last>b.last end
    return a.code<b.code
  end)
  return out,first
end
local function boot_total(s)
  local bt=s.bt
  local net=nil
  if bt~=nil and bt.start<=M.WINDOW then net=int(bt.net) end
  if net==nil then return nil,nil,false end
  local prev=dict(bt.prev)
  if prev~=nil and s.bw~=nil and int(prev.w)~=nil and s.bw>=prev.w then
    local off=s.bw-prev.w
    return off+net,off,true
  end
  return net,nil,false
end
local function at(s,d,u,short)
  if s.bw~=nil and u~=nil then return hms(s.bw+u,d,short) end
  return nil
end
local function gap_text(s,lang,short)
  local total,_,exact=boot_total(s)
  if total==nil then return t('gap_none',lang) end
  if exact then return fmt(t('upto',lang),dur(total,lang,short)) end
  local prev=s.bt~=nil and dict(s.bt.prev) or nil
  return fmt(t((prev~=nil and s.bw==nil) and 'atleast_c' or 'atleast',lang),dur(total,lang,short))
end
local function err_rows(s,d,lang,line,errs,layout)
  local out={}
  for i=1,math.min(#errs,M.ERR_SHOW) do
    local e=errs[i]
    local head,title=split_line(line(e.key,lang))
    if title=='' then title=e.key end
    local when=at(s,d,e.last,true) or '+'..dur(e.last,lang,true)
    if layout=='lamps' then
      add(out,(e.sev=='perm' and LAMP.r or LAMP.y)..' '..head,title..' · '..d_(e.n)..'× · '..when)
    else
      add(out,head,title..' — '..d_(e.n)..'×')
    end
  end
  if #errs>M.ERR_SHOW then out[#out+1]=fmt(t('more',lang),#errs-M.ERR_SHOW) end
  return out
end
local function code_head(errs,code_key,line,lang)
  if not code_key then return {} end
  for _,e in ipairs(errs) do if e.key==code_key then return {} end end
  local head,title=split_line(line(code_key,lang))
  return {head..(title~='' and ' — '..title or '')}
end
local function cat(a,b) for _,v in ipairs(b) do a[#a+1]=v end;return a end

-- the notice ------------------------------------------------------------------------------------------------------------------------
local function chan_rows(s)
  local ch=dict(s.bt.ch) or {}
  local order=chan_order(s)
  if #order==0 then
    local ks={}
    for k in pairs(ch) do if type(k)=='string' then ks[#ks+1]=k end end
    table.sort(ks)
    for _,k in ipairs(ks) do order[#order+1]={k,(dict(ch[k]) or {}).r or 'lane'} end
  end
  local out={}
  for _,o in ipairs(order) do
    local r=dict(ch[o[1]])
    if r~=nil and int(r.u)==nil then r=nil end
    out[#out+1]={o[1],o[2],r}
  end
  return out
end

local function notice(s,d,lang,layout,line,code_key,extra)
  local i=ix(lang)
  local ev=EV[KINDS[d.kind] and d.kind or 'none']
  local bt=s.bt
  local prev=bt~=nil and dict(bt.prev) or nil
  local alive=(prev~=nil and int(prev.w)~=nil) and hms(prev.w,d) or t('nodata',lang)
  local power=s.bw~=nil and hms(s.bw,d) or t('noclock',lang)
  local errs=errors(s,0,s.up or 0)
  local bad=nil
  if bt==nil then bad=t('no_bt',lang)
  elseif bt.start>M.WINDOW then bad=fmt(t('late',lang),dur(bt.start,lang)) end
  local rows=bad==nil and chan_rows(s) or {}
  local hostname=s.host or t('router',lang)
  local out={}
  if layout=='compact' then
    add(out,ev[1]..' '..ev[1+i]..' · '..t('own',lang),fmt(t('on',lang),alive,power))
    cat(out,code_head(errs,code_key,line,lang))
    if bad~=nil then out[#out+1]='❔ '..bad end
    for _,x in ipairs(rows) do
      local cid,r=x[1],x[3]
      if r==nil then add(out,MARK.r..' '..label(s,cid,lang),t('not_up',lang))
      else
        local which=short_which(s,r.t,r.s,r.p)
        if which=='' then which=t('nodata',lang) end
        add(out,MARK.g..' '..label(s,cid,lang)..' · '..which,fmt(t('in_s',lang),at(s,d,r.u) or t('noclock',lang),dur(r.u,lang,true)))
      end
    end
    out[#out+1]=fmt(t('gap',lang),gap_text(s,lang,true))
    if #errs>0 then out[#out+1]=t('errs',lang);cat(out,err_rows(s,d,lang,line,errs,layout)) else out[#out+1]=t('no_errs',lang) end
    return cat(out,extra)
  end
  if layout=='lamps' then
    local net=d.internet
    if net~=true and net~=false then net=nil end
    local lamp=net==true and 'g' or (net==false and 'r' or 'y')
    add(out,LAMP[lamp]..' '..hostname..' · '..t('own',lang)..' · '..INET[net==nil and 'none' or net][i],
      ev[1]..' '..ev[1+i]..': '..fmt(t('on',lang),alive,power))
    cat(out,code_head(errs,code_key,line,lang))
    out[#out+1]=t('sec_ch',lang)
    if bad~=nil then out[#out+1]='❔ '..bad end
    for _,x in ipairs(rows) do
      local cid,r=x[1],x[3]
      local c=by(s.model.channels,'id',cid) or {}
      local tid=r~=nil and r.t or c.active
      local p=proto(s,tid,r~=nil and r.p or nil)
      local name,cc=server(s,tid,r~=nil and r.s or nil,p)
      local head=label(s,cid,lang)..(PL[p or ''] and ' ('..PL[p]..')' or '')
      local where=join({name,country(s,cc,lang)},' · ')
      if where=='' then where=t('nodata',lang) end
      if r==nil then add(out,LAMP.r..' '..head,where,t('not_up_b',lang))
      else
        local lp='g'
        if s.fresh then
          lp=quality(s,cid)
        end
        add(out,(lp=='g' and LAMP.g or LAMP.y)..' '..head,where,fmt(t('up_b',lang),at(s,d,r.u) or t('noclock',lang),dur(r.u,lang)))
      end
    end
    out[#out+1]=t('sec_err',lang)
    if #errs>0 then cat(out,err_rows(s,d,lang,line,errs,layout)) else out[#out+1]=t('none',lang) end
    out[#out+1]=fmt(t('foot',lang),gap_text(s,lang,false),power)
    return cat(out,extra)
  end
  -- timeline (D)
  out[#out+1]=fmt(t('tl',lang),hostname)
  cat(out,code_head(errs,code_key,line,lang))
  local items={}
  local function when(u) return at(s,d,u) or '+'..dur(u,lang,true) end
  if prev~=nil and int(prev.w)~=nil then
    local k=s.bw~=nil and prev.w-s.bw or nil
    items[#items+1]={k,0,{hms(prev.w,d)..' '..t('d_alive',lang)..(prev.net==0 and t('d_nonet',lang) or '')}}
  else items[#items+1]={nil,0,{'—:—:— '..t('d_alive_none',lang)}} end
  items[#items+1]={0,1,{(s.bw~=nil and power or '+0 '..(lang=='ru' and 'с' or 's'))..' '..t('d_power',lang)}}
  if bad~=nil then items[#items+1]={0,2,{'❔ '..bad}} end
  if bt~=nil and int(bt.tun)~=nil and bad==nil then items[#items+1]={bt.tun,3,{when(bt.tun)..' '..t('d_tun',lang)}} end
  for j=1,math.min(#errs,M.ERR_SHOW) do
    local e=errs[j]
    local head,title=split_line(line(e.key,lang))
    if title=='' then title=e.key end
    items[#items+1]={e.first,4,{when(e.first)..' '..head,title..(e.n>1 and ' ×'..d_(e.n) or '')}}
  end
  for _,x in ipairs(rows) do
    local cid,role,r=x[1],x[2],x[3]
    if r==nil then items[#items+1]={1e9,6,{'—:—:— '..MARK.r..' '..label(s,cid,lang,true)..': '..t('not_up',lang)}}
    else
      local which=short_which(s,r.t,r.s,r.p)
      local txt=when(r.u)..' '..MARK.g..' '..label(s,cid,lang,true)..(which~='' and ' '..which or '')
      if role=='pair' then items[#items+1]={r.u,5,{txt,fmt(t('in',lang),dur(r.u,lang,true))}}
      else items[#items+1]={r.u,5,{txt..' · '..fmt(t('in',lang),dur(r.u,lang,true))}} end
    end
  end
  if bt~=nil and int(bt.net)~=nil and bad==nil then items[#items+1]={bt.net,5,{when(bt.net)..' '..t('d_net',lang)}} end
  -- the Python sort is stable on (key, seq): keep the insertion order as the last tie-breaker
  for j,x in ipairs(items) do x[4]=j end
  table.sort(items,function(a,b)
    local ka,kb=a[1] or -1e10,b[1] or -1e10
    if ka~=kb then return ka<kb end
    if a[2]~=b[2] then return a[2]<b[2] end
    return a[4]<b[4]
  end)
  for _,x in ipairs(items) do cat(out,x[3]) end
  if #errs>M.ERR_SHOW then out[#out+1]=fmt(t('more',lang),#errs-M.ERR_SHOW) end
  out[#out+1]=fmt(t('d_total',lang),gap_text(s,lang,true))
  return cat(out,extra)
end

function M.notice_lines(read,d,lang,layout,line,code_key,extra)
  local ex={}
  for _,v in ipairs(extra or {}) do ex[#ex+1]=v end
  local ok,res=pcall(function() return notice(state(read,d),d,lang,M.layout_of(layout),line,code_key,ex) end)
  if ok and type(res)=='table' then return res end
  return ex
end

function M.waits(read,d,item)
  local ok,res=pcall(function()
    if type(item)~='table' or not TIMELINE[item.kind] or item.b~=d.boot then return false end
    local up=num(d.up)
    if up==nil or up>=M.BOOT_WAIT then return false end
    local m=dict(json(read,M.CONF..'/mode.json'))
    if m==nil or m.mode~='on' then return false end
    local s=state(read,d)
    return s.bt==nil or int(s.bt.net)==nil
  end)
  return ok and res==true
end

function M.timeline_item(item,d)
  if type(item)~='table' or not TIMELINE[item.kind] or item.b==nil or item.b~=d.boot then return false end
  if item.kind=='power-cut' or item.kind=='boot' then return true end
  local up,tt=num(d.up),num(item.t)
  return up~=nil and tt~=nil and tt-(d.now-up)<=M.WINDOW
end

-- the periodic report ---------------------------------------------------------------------------------------------------------------
local function merge(iv)
  table.sort(iv,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end;return a[2]<b[2] end)
  local out={}
  for _,x in ipairs(iv) do
    if #out>0 and x[1]<=out[#out][2] then out[#out][2]=math.max(out[#out][2],x[2])
    else out[#out+1]={x[1],x[2]} end
  end
  return out
end
local function tk_word(r,i)
  local k=nil
  if type(r.tk)=='string' and TK[r.tk] then k=r.tk elseif type(r.k)=='string' and TK[r.k] then k=r.k end
  return (k and TK[k] or TK_NONE)[i]
end

local function day_core(s,span)  -- a13-152 «единое ядро»: the last 24 hours = the numbers of the page «Статистика» (see py day_core)
  local x=dict((dict(s.cs) or {}).stats24) or {}
  local g=dict(x.gaps) or {}
  if span~=86400 or not s.fresh or num(x.vpn_pct)==nil or num(x.down_s)==nil or int(g.n)==nil then return nil end
  return {floor(num(x.vpn_pct)*10+0.5),int(g.n),floor(num(x.down_s))*10,floor(num(g.longest_s) or 0)*10}
end

local function report(s,d,lang,layout,line,minutes)
  local i=ix(lang)
  local now=floor(d.now)
  local span=math.max(60,floor(minutes)*60)
  local lo=now-span
  local core=s.core
  local pairs_={}
  for _,o in ipairs(chan_order(s)) do if o[2]=='pair' then pairs_[o[1]]=true end end
  local recs,no_wall={},0
  for _,r in ipairs(s.recent) do
    if int(r.w)~=nil and r.w>=lo and r.w<=now+5 and int(r.ds)~=nil then recs[#recs+1]=r end
    if int(r.w)==nil then no_wall=no_wall+1 end
  end
  local boot_in=s.bt~=nil and s.bt.start<=M.WINDOW and s.bw~=nil and s.bw>=lo
  local total,off,exact=nil,nil,false
  if boot_in then total,off,exact=boot_total(s) end
  local short=layout~='lamps'
  local chans={}
  if s.fresh then
    local cur=s.live
    for _,o in ipairs(chan_order(s)) do
      local cid,role=o[1],o[2]
      local c=cur[cid] or {}  -- a13-137 F13: a row of M.live (a plain table)
      local tid=type(c.carrier)=='string' and c.carrier or nil
      local p=proto(s,tid)
      local name,cc=nil,nil  -- R2-7: the server of the core state, never ovpn.json beside it (see py)
      if type(c.server)=='string' then name,cc=server(s,tid,c.server,p) end
      local lamp,rtt,loss=quality(s,cid)
      local last=nil
      for _,r in ipairs(recs) do if r.ch==cid and (last==nil or r.w>=last.w) then last=r end end
      local bc=boot_in and dict((dict(s.bt.ch) or {})[cid]) or nil
      local at_,how,boot=nil,nil,false
      if bc~=nil and int(bc.u)~=nil and (last==nil or s.bw+bc.u>=last.w) then
        at_,how,boot=s.bw+bc.u,fmt(t('boot_how',lang),dur(bc.u,lang,short)),true
      elseif last~=nil then
        at_=last.w
        how=fmt(t('kind_in',lang),(TK[last.k or ''] or TK_NONE)[i],dsec(last.ds,lang,short))
      end
      chans[#chans+1]={cid=cid,role=role,tid=tid,p=p,name=name,cc=cc,lamp=lamp,rtt=rtt,loss=loss,at=at_,how=how,boot=boot}
    end
  end
  local up=s.up or 0
  local errs,first=errors(s,math.max(0,up-span),up)
  local since=''
  if first~=nil and first>up-span+1 then since=fmt(t('since_j',lang),at(s,d,first) or '+'..dur(first,lang,true)) end
  local iv={}
  for _,r in ipairs(recs) do
    if pairs_[r.ch] and r.b~=1 and not NO_GAP[r.k or ''] then iv[#iv+1]={math.max(r.w*10-r.ds,lo*10),math.min(r.w*10,now*10)} end
  end
  if boot_in and total~=nil then
    local a=exact and (s.bw-off)*10 or s.bw*10
    iv[#iv+1]={math.max(a,lo*10),math.min((s.bw+int(s.bt.net))*10,now*10)}
  end
  local iv2={}
  for _,x in ipairs(iv) do if x[2]>x[1] then iv2[#iv2+1]=x end end
  iv=iv2
  local first_w=nil  -- a13-152: the last RECENT transitions may start later than the period (see py)
  for _,r in ipairs(s.recent) do if int(r.w)~=nil and (first_w==nil or int(r.w)<first_w) then first_w=int(r.w) end end
  local part=#s.recent>=M.RECENT and first_w~=nil and first_w>lo and first_w<now
  if part then
    local cut={}
    for _,x in ipairs(iv) do if x[2]>first_w*10 then cut[#cut+1]={math.max(x[1],first_w*10),x[2]} end end
    iv=cut
  end
  local longest=0
  for _,x in ipairs(iv) do if x[2]-x[1]>longest then longest=x[2]-x[1] end end
  local copy={}
  for _,x in ipairs(iv) do copy[#copy+1]={x[1],x[2]} end
  local gap=0
  for _,x in ipairs(merge(copy)) do gap=gap+x[2]-x[1] end
  local known=part and now-first_w or span
  gap=math.min(gap,known*10)
  local pm=floor(((known*10-gap)*2000+known*10)/(known*20))
  local n24=day_core(s,span)
  local n=#iv
  if n24~=nil then pm,n,gap,longest=n24[1],n24[2],n24[3],n24[4] end
  local up_txt=fmt(t(layout=='lamps' and 'uptime_b' or 'uptime',lang),pct(pm,lang),n)
  if n>0 or gap>0 then up_txt=up_txt..fmt(t('gaps',lang),dsec(gap,lang,short),dsec(longest,lang,short)) end
  if n24==nil and part then up_txt=up_txt..fmt(t('part',lang),dur(known,lang,short)) end
  if n24==nil and no_wall>0 then up_txt=up_txt..fmt(t('no_wall',lang),no_wall) end
  if n24==nil and boot_in and total~=nil and not exact then up_txt=up_txt..t('off_unk',lang) end
  local rows={}
  for _,r in ipairs(recs) do
    local kw=(TK[r.k or ''] or TK_NONE)[i]
    local fp=PS[r.fp or ''] and r.fp or nil
    local tp=PS[r.tp or ''] and r.tp or nil
    local a=server(s,r.f,r.fs,fp)
    local b=server(s,r.t,r.ts,tp)
    local pr=(tp and PS[tp]) or (fp and PS[fp]) or nil
    if fp and tp and fp~=tp then pr=PS[fp]..' → '..PS[tp] end
    local moved=''
    if (a or b) and a~=b then moved=' '..(a or '?')..' → '..(b or '?') elseif a then moved=' '..a end
    rows[#rows+1]={r.w,#rows,label(s,r.ch,lang,true)..': '..kw..moved..(pr and ' ('..pr..')' or '')..', '..dsec(r.ds,lang,short),'🔀'}
  end
  for _,r in ipairs(s.cuts) do
    if int(r.w)~=nil and r.w>=lo and r.w<=now+5 then
      rows[#rows+1]={r.w,#rows,label(s,r.ch,lang,true)..': '..fmt(t('cut',lang),tk_word(r,i)),'⚡'}
    end
  end
  if boot_in then rows[#rows+1]={s.bw,#rows,fmt(t('boot_row',lang),gap_text(s,lang,short)),'⚡'} end
  table.sort(rows,function(a,b) if a[1]~=b[1] then return a[1]>b[1] end;return a[2]<b[2] end)
  local out={}
  local bad=nil
  if s.cs==nil then bad=t('nocore',lang)
  elseif not s.fresh then bad=fmt(t('stale',lang),dur(math.max(0,up-(num(s.cs.meta.up) or 0)),lang,short)) end
  local function qtxt(c)
    return fmt(t('q',lang),c.rtt~=nil and fmt(t('ms',lang),c.rtt) or t('nodata',lang),c.loss~=nil and d_(c.loss)..' %' or t('nodata',lang))
  end
  if layout=='compact' then
    if bad~=nil then out[#out+1]='❔ '..bad end
    for _,c in ipairs(chans) do
      local which=join({PS[c.p or ''],c.name,c.cc},' ')
      if which=='' then which=t('nodata',lang) end
      add(out,MARK[c.lamp]..' '..label(s,c.cid,lang)..' · '..which,(c.how and hms(c.at,d)..' · '..c.how or t('quiet',lang))..qtxt(c))
    end
    if #errs>0 then out[#out+1]=t('errs_p',lang)..since;cat(out,err_rows(s,d,lang,line,errs,layout)) else out[#out+1]=t('no_errs_p',lang)..since end
    out[#out+1]=up_txt
    if #rows>0 then
      out[#out+1]=fmt(t('tr',lang),#rows)
      for j=1,math.min(#rows,M.TRANS_SHOW) do out[#out+1]=hms(rows[j][1],d)..' '..rows[j][3] end
    else out[#out+1]=t('tr_none',lang) end
    return out
  end
  if layout=='lamps' then
    out[#out+1]=t('sec_ch',lang)
    if bad~=nil then out[#out+1]='❔ '..bad end
    for _,c in ipairs(chans) do
      local where=join({c.name,country(s,c.cc,lang)},' · ')
      if where=='' then where=t('nodata',lang) end
      add(out,LAMP[c.lamp]..' '..label(s,c.cid,lang)..(PL[c.p or ''] and ' ('..PL[c.p]..')' or ''),where,
        (c.how and fmt(t('since',lang),hms(c.at,d))..' · '..c.how or t('quiet',lang))..qtxt(c))
    end
    out[#out+1]=t('sec_err',lang)..since
    if #errs>0 then cat(out,err_rows(s,d,lang,line,errs,layout)) else out[#out+1]=t('none',lang) end
    add(out,t('sec_sum',lang),up_txt)
    if #rows>0 then
      out[#out+1]=fmt(t('tr_b',lang),#rows)
      for j=1,math.min(#rows,M.TRANS_SHOW) do out[#out+1]=hms(rows[j][1],d)..' '..rows[j][3] end
    end
    return out
  end
  -- timeline (D)
  local items={}
  for j=1,math.min(#rows,M.TRANS_SHOW) do local x=rows[j];items[#items+1]={x[1],x[2],{hms(x[1],d)..' '..x[4]..' '..x[3]}} end
  for j=1,math.min(#errs,M.ERR_SHOW) do
    local e=errs[j]
    local head,title=split_line(line(e.key,lang))
    if title=='' then title=e.key end
    local k=s.bw~=nil and s.bw+e.first or nil
    items[#items+1]={k or now,100+#items,{(k~=nil and hms(k,d) or '+'..dur(e.first,lang,true))..' '..head,title..(e.n>1 and ' ×'..d_(e.n) or '')}}
  end
  for _,c in ipairs(chans) do
    if c.boot and c.at>=lo then
      local which=join({PS[c.p or ''],c.name,c.cc},' ')
      items[#items+1]={c.at,200+#items,{hms(c.at,d)..' '..MARK[c.lamp]..' '..label(s,c.cid,lang,true)..(which~='' and ' '..which or '')..' · '..c.how}}
    end
  end
  table.sort(items,function(a,b) if a[1]~=b[1] then return a[1]<b[1] end;return a[2]<b[2] end)
  if bad~=nil then out[#out+1]='❔ '..bad end
  for _,x in ipairs(items) do cat(out,x[3]) end
  if #errs>M.ERR_SHOW then out[#out+1]=fmt(t('more',lang),#errs-M.ERR_SHOW) end
  if #errs==0 then out[#out+1]=t('no_errs_p',lang)..since end
  local tail=fmt(t('d_sum',lang),pct(pm,lang),n)
  if n>0 or gap>0 then tail=tail..fmt(t('gaps',lang),dsec(gap,lang,true),dsec(longest,lang,true)) end
  if n24==nil and part then tail=tail..fmt(t('part',lang),dur(known,lang,true)) end
  out[#out+1]=tail
  local parts={}
  for _,c in ipairs(chans) do
    parts[#parts+1]=label(s,c.cid,lang,true)..' '..(c.rtt~=nil and fmt(t('ms',lang),c.rtt) or t('nodata',lang))..(c.loss~=nil and ' · '..d_(c.loss)..' %' or '')
  end
  if #parts>0 then out[#out+1]=fmt(t('now',lang),table.concat(parts,'; ')) end
  return out
end

function M.report_lines(read,d,lang,layout,line,minutes)
  local ok,res=pcall(report,state(read,d),d,lang,M.layout_of(layout),line,minutes)
  if ok and type(res)=='table' then return res end
  return {t('nocore',lang)}
end

-- a12-111 rc2 (owner 01.12.2026 ~16:15): the `net-loss` notice of the module (an internet-loss episode or a fold of several) - the twin of
-- tg_own.py netloss_lines (read its comment: the files, the rules). Shared cases: router/tests/tg_netloss_cases.json (gen_tg_netloss_cases.py).
M.NETLOSS=M.RAM..'/netloss.json'
M.NETLOSS_HIST=M.CONF..'/netloss-hist.json'
M.NL_FIT=3500
local NL_CAPS={24,12,6,3,0}
local NL_DAY,NL_WEEK=86400,604800
local NL_LANES,NL_LANE_STEPS=6,6
local NL={
  hdr={'🌐 Internet was lost — No. %d in 24 hours (%d in 7 days)','🌐 Интернет пропадал — №%d за 24 часа (%d за 7 дней)'},
  hdr_nd={'🌐 Internet was lost — the counters of the day and the week: no data','🌐 Интернет пропадал — счётчик за сутки и неделю: нет данных'},
  fold={'🌐 %d internet losses within the hour — summary','🌐 %d пропаж интернета за час — сводка'},
  time={'Time: %s – %s · lasted %s','Время: %s – %s · длилось %s'},
  chan={'Where: %s%s','Где: %s%s'},was={' · was %s',' · был %s'},
  cause={'Cause: %s','Причина: %s'},cause_nocode={'Cause code: no data','Код причины: нет данных'},
  tried={'Servers tried: %s · bridge: %s','Серверов перебрано: %s · мост: %s'},yes={'yes','да'},no={'no','нет'},
  wan_in={'The router itself had no internet for %s of it','Сам роутер был без интернета %s из этого времени'},
  gap_in={'Not observed by the module: %s','Модуль не наблюдал: %s'},
  steps={'Steps:','Шаги:'},steps_none={'Steps: none (the system switched nothing)','Шаги: нет (система ничего не переключала)'},
  steps_nd={'Steps: no data','Шаги: нет данных'},
  hidden={'Steps not shown: %d (the journal on the page holds them)','Шагов не показано: %d (они в журнале на странице)'},
  res={'Result: %s','Итог: %s'},res_chan={'works again through %s','снова работает через %s'},
  res_gl={'handed to GL','передано GL'},
  res_off={'handed to GL (the «Own VPN» mode was switched off)','передано GL (режим «Свой VPN» выключен)'},
  blips={'Short drops since the last message: %d (%s in total)','Короткие провалы с прошлого сообщения: %d (всего %s)'},
  blips_nd={'Short drops since the last message: no data','Короткие провалы с прошлого сообщения: нет данных'},
  miss={'No data for %d more episodes (the journal on the page holds them)','Нет данных по эпизодам: %d (они в журнале на странице)'},
  none_all={'no data — the module kept no record of this internet loss (the journal on the page holds the facts)',
    'нет данных — модуль не сохранил запись об этой пропаже интернета (факты в журнале на странице)'},
  one={'No. %s · %s – %s · %s · %s · %s','№%s · %s – %s · %s · %s · %s'},
  one_steps={' · steps: %d',' · шагов: %d'},
  lanes={'Lines that lost their internet meanwhile:', 'Линии, потерявшие интернет в это время:'},
  lane_row={'• %s: from %s, lasted %s · %s','• %s: с %s, длилось %s · %s'},
  lanes_more={'Lines not shown: %d (the journal on the page holds them)','Линий не показано: %d (они в журнале на странице)'},
  lane_loss={'Losses on the lines since the last message: %d (%s in total)','Пропажи на линиях с прошлого сообщения: %d (всего %s)'},
}
local NL_CAUSE={
  wan={'the router itself lost the internet, before the VPN', 'пропал интернет у самого роутера, ещё до VPN'},
  server={'the VPN server stopped answering','VPN-сервер перестал отвечать'},
  ['all-dead']={'no server answered','не отвечал ни один сервер'},
  provider={'the VPN provider did not answer','провайдер VPN не отвечал'},
  auth={'the VPN provider refused the login','провайдер VPN отклонил вход'},
  gl={'the VPN control passed to GL','управление VPN перешло к GL'},
  restart={'the module or the router restarted','перезапуск модуля или роутера'},
  power={'the router lost power or hung (no clean stop before the reboot)','роутер терял питание или зависал (без штатной остановки)'},
  reboot={'the router was rebooted','перезагрузка роутера'},
  user={'the owner changed the settings meanwhile','в это время менялись настройки'},
  kernel={'a fault in the router system (network, memory or USB)', 'сбой в системе роутера (сеть, память или USB)'},
  dns={'DNS did not answer','не отвечал DNS'},
  unknown={'the cause is not determined','причина не определена'},
}
-- step code number -> {EN, RU, the line names the server it moved to}
local NL_STEP={
  ['012']={'server change','смена сервера',true},
  ['074']={'line server change (another country)','смена сервера линии (другая страна)',true},
  ['290']={'OpenVPN server attempt','попытка подключиться к серверу OpenVPN',true},
  ['034']={'move to another tunnel','переход на другой туннель',true},
  ['124']={'OpenVPN server change','смена сервера OpenVPN',true},
  ['159']={'the search in the failed tunnel is over','поиск в упавшем туннеле закончен',false},
  ['175']={'bridge on','мост включён',false},
  ['712']={'move to a tunnel where sites open','переход на туннель, где открываются сайты',false},  -- a13-137 F11
  ['055']={'neither the main nor the reserve tunnel answers','не отвечает ни основной, ни резервный туннель',false},
  ['060']={'the router itself lost the internet','пропал интернет у самого роутера',false},
  ['061']={'the router has internet again','интернет у роутера вернулся',false},
  ['063']={'back to the primary tunnel','возврат на основной туннель',false},
  ['229']={'return to GL (waiting for its VPN)','возврат к GL (ждём его VPN)',false},
  ['560']={'move to the reserve provider','переход на резервного провайдера',false},
  ['561']={'no server of the main provider answered','у основного провайдера не ответил ни один сервер',false},
  ['562']={'bridge through the reserve provider','мост через резервного провайдера',false},
  ['563']={'back to the main provider','возврат на основного провайдера',false},
  ['564']={'the main provider failed again right after the return','основной провайдер снова пропал сразу после возврата',false},
  ['565']={'the reserve provider does not answer','резервный провайдер не отвечает',false},
  ['566']={'neither the main nor the reserve provider answers','не отвечает ни основной, ни резервный провайдер',false},
}
local NL_STEP_PROV={'a step of the provider failover','шаг перехода между провайдерами',false}
local function nl(key,lang) return NL[key][ix(lang)] end
local function nls(v) if type(v)=='string' and v~='' then return v end;return nil end
local function nl_ids(reason)
  if type(reason)~='string' then return nil end
  local a,b=string.match(reason,'^(%d+)$'),nil
  if a then b=a else a,b=string.match(reason,'^(%d+)%-(%d+)$') end
  if not a or #a>9 or #b>9 then return nil end
  a,b=tonumber(a),tonumber(b)
  if a>=1 and a<=b then return a,b end
  return nil
end
local function nl_lane_chs(model)
  local o={}
  for _,c in ipairs(list(model.channels)) do if is_dict(c) and c.role~='pair' and type(c.id)=='string' then o[c.id]=true end end
  return o
end
local function nl_is_lane(ep) return is_dict(ep) and ep.role=='lane' end
-- starts / ends hold the LAN's (pair) losses only: owner 01.12 «одно сообщение на пропажу интернета у LAN» (see py _nl_load)
local function nl_load(read,lane_chs)
  local nlj=dict(json(read,M.NETLOSS)) or {}
  local hist=dict(json(read,M.NETLOSS_HIST)) or {}
  local eps={}
  for _,x in ipairs(list(nlj.items)) do
    local i=is_dict(x) and int(x.id) or nil
    if i~=nil and i>=1 then eps[i]=x end
  end
  local starts,ends,hlane={},{},{}
  for _,r in ipairs(list(hist.e)) do
    if canon.is_array(r) and #r>=5 and r[3]=='loss' then
      local w,ds,i=int(r[1]),int(r[2]),int(r[5])
      if w~=nil and w>0 and i~=nil and i>=1 then
        if type(r[4])=='string' and lane_chs[r[4]] then hlane[i]=true
        else
          starts[i]=w
          if ds~=nil and ds>=0 then ends[i]=w+floor(ds/10) end
        end
      end
    end
  end
  for i,x in pairs(eps) do
    if nl_is_lane(x) then starts[i]=nil;ends[i]=nil;hlane[i]=true
    else
      local w0,w1=int(x.w0),int(x.w1)
      if w0~=nil and w0>0 then starts[i]=w0 end
      if w1~=nil and w1>0 then ends[i]=w1 end
    end
  end
  return nlj,eps,starts,ends,hlane
end
local function nl_span(x)
  local u0,u1=num(x.u0),num(x.u1)
  local w0,w1=int(x.w0),int(x.w1)
  local b=type(x.b)=='string' and x.b~='' and x.b or nil
  return u0,u1,b,(w0~=nil and w0>0) and w0 or nil,(w1~=nil and w1>0) and w1 or nil
end
local function nl_overlap(a,b)
  local au0,au1,ab,aw0,aw1=nl_span(a)
  local bu0,bu1,bb,bw0,bw1=nl_span(b)
  if ab~=nil and ab==bb and au0~=nil and au1~=nil and bu0~=nil and bu1~=nil then return au0<=bu1 and bu0<=au1 end
  if aw0~=nil and aw1~=nil and bw0~=nil and bw1~=nil then return aw0<=bw1 and bw0<=aw1 end
  return false
end
local function nl_offset(a,b)
  local au0,_,ab,aw0=nl_span(a)
  local bu0,_,bb,bw0=nl_span(b)
  if ab~=nil and ab==bb and au0~=nil and bu0~=nil then return floor(bu0-au0) end
  if aw0~=nil and bw0~=nil then return bw0-aw0 end
  return nil
end
local function nl_counts(starts,i,w0,tz)
  if w0==nil or w0<=0 then return nil end
  local n,m=0,0
  for k,w in pairs(starts) do
    if k<=i and w>w0-NL_DAY then n=n+1 end  -- a13-152: 24 hours like the page (it was the calendar day)
    if k<=i and w>w0-NL_WEEK then m=m+1 end
  end
  return {n,m}
end
local function nl_blips(nlj,ends,i,w0)
  if w0==nil or w0<=0 then return nil end
  local lo,best=0,nil
  for k,w in pairs(ends) do if k<i and (best==nil or k>best) then best=k;lo=w end end
  local k,s=0,0
  for _,b in ipairs(list(nlj.blips)) do
    if canon.is_array(b) and #b>=2 then
      local w,ds=int(b[1]),int(b[2])
      if w~=nil and ds~=nil and w>0 and ds>=0 and lo<=w and w<w0 then k=k+1;s=s+ds end
    end
  end
  return {k,s}
end
local function nl_kv(text_)
  local out,n={},0
  if type(text_)~='string' then return out end
  for tok in string.gmatch(text_,'[^ \t\n\r\f\v]+') do
    n=n+1
    if n>16 then break end
    local k,v=string.match(tok,'^([^=]*)=(.*)$')
    if k and #k>=1 and #k<=16 and string.find(k,'^[a-z_]+$') and #v>=1 and #v<=40 and string.find(v,'^[A-Za-z0-9_.:%-]+$') and out[k]==nil then out[k]=v end
  end
  return out
end
local function nl_target(s,ep,kv)
  local sid=kv.to_server or kv.server or kv.s
  if sid==nil then return nil end
  local to,fr=dict(ep.to) or {},dict(ep.from) or {}
  local tid=kv.tunnel or kv.t or nls(to.t) or nls(fr.t)
  local own=kv.tunnel or kv.t  -- a tunnel named by the step decides its protocol by itself (the model); else the episode's ends
  local name,cc=server(s,tid,sid,(not own) and (nls(to.p) or nls(fr.p)) or nil)
  local r=join({name,cc},' ')
  if r=='' then return nil end
  return r
end
local function nl_step(s,ep,code,kv,lang,cmap,line)
  local num=string.match(code,'^VPN%-OWN%-(%d%d%d)$')
  local row=cmap[code]
  local key=row and row[1] or nil
  local st=NL_STEP[num]
  if st==nil and num>='560' and num<='577' then st=NL_STEP_PROV end
  if st==nil then
    if key then return line(key,lang) end
    return code
  end
  local words=st[ix(lang)]
  if st[3] then
    local name=nl_target(s,ep,nl_kv(kv))
    if name then words=words..' → '..name end
  end
  local head=code
  if key then head=split_line(line(key,lang)) end
  return words..' · '..head
end
local function nl_which(s,x)
  x=dict(x)
  if x==nil then return nil end
  local tid,sid,p=nls(x.t),nls(x.s),nls(x.p)
  local w=short_which(s,tid,sid,p)
  if w=='' then return nil end
  local pr=proto(s,tid,p)
  return w..(PL[pr or ''] and ' ('..PL[pr]..')' or '')
end
local function nl_chan(s,ep,lang)
  local ch=nls(ep.ch)
  if ch~=nil and by(s.model.channels,'id',ch)~=nil then return label(s,ch,lang) end
  if ep.role=='pair' then return t('pair',lang) end
  if ep.role=='lane' and tm.clean(ch) then return fmt(t('lane',lang),tm.clean(ch)) end
  return t('nodata',lang)
end
local function nl_lane(c,pair,ep,lang,cap)
  local s,line,cmap=c.s,c.line,c.cmap
  local off,ds=nl_offset(pair,ep),int(ep.ds)
  local when=t('nodata',lang)
  if off~=nil then when=fmt('%s%02d:%02d',off>=0 and '+' or '-',floor(math.abs(off)/60),math.abs(off)%60) end
  local cause=type(ep.cause)=='string' and NL_CAUSE[ep.cause] and ep.cause or nil
  local out={fmt(nl('lane_row',lang),nl_chan(s,ep,lang),when,(ds~=nil and ds>=0) and dsec(ds,lang) or t('nodata',lang),
    cause and NL_CAUSE[cause][ix(lang)] or t('nodata',lang))}
  local code=type(ep.code)=='string' and string.find(ep.code,'^VPN%-OWN%-%d%d%d$') and ep.code or nil
  if code then out[#out+1]='  '..(cmap[code] and line(cmap[code][1],lang) or code) end
  local raw=list(ep.steps)
  local steps={}
  for _,x in ipairs(raw) do
    if canon.is_array(x) and #x>=2 and int(x[1])~=nil and int(x[1])>=0 and type(x[2])=='string' and string.find(x[2],'^VPN%-OWN%-%d%d%d$') then steps[#steps+1]=x end
  end
  local more=int(ep.more)
  local hidden=#raw-#steps+((more~=nil and more>0) and more or 0)
  local shown
  if #steps<=cap then shown=steps
  else
    shown={}
    for j=1,cap-floor(cap/2) do shown[#shown+1]=steps[j] end
    if floor(cap/2)>0 then for j=#steps-floor(cap/2)+1,#steps do shown[#shown+1]=steps[j] end end
  end
  for _,x in ipairs(shown) do
    local o=floor(int(x[1])/10)
    out[#out+1]=fmt('  +%02d:%02d %s',floor(o/60),o%60,nl_step(s,ep,x[2],x[3],lang,cmap,line))
  end
  hidden=hidden+#steps-#shown
  if hidden>0 then out[#out+1]='  '..fmt(nl('hidden',lang),hidden) end
  return out
end
local function nl_lane_loss(c,i,ep)
  local pid,best=0,nil
  for k in pairs(c.ends) do if k<i and (best==nil or k>best) then best=k end end
  if best~=nil then pid=best end
  local prev=c.eps[pid]
  if prev==nil and c.starts[pid]~=nil and c.ends[pid]~=nil then prev={w0=c.starts[pid],w1=c.ends[pid]} end
  local n,s=0,0
  for k,x in pairs(c.eps) do
    if nl_is_lane(x) and k>pid and k<i and not nl_overlap(ep,x) and not (prev~=nil and nl_overlap(prev,x)) then
      local ds=int(x.ds)
      n=n+1
      if ds~=nil and ds>0 then s=s+ds end
    end
  end
  return n,s
end
local function nl_block(c,i,ep,lang,cap,one)
  local s,d,line,cmap=c.s,c.d,c.line,c.cmap
  local tz=floor(num(d.tz) or 0)
  local w0,w1,ds=int(ep.w0),int(ep.w1),int(ep.ds)
  local counts=nl_counts(c.starts,i,w0,tz)
  local cause=type(ep.cause)=='string' and NL_CAUSE[ep.cause] and ep.cause or nil
  local why=cause and NL_CAUSE[cause][ix(lang)] or t('nodata',lang)
  local code=type(ep.code)=='string' and string.find(ep.code,'^VPN%-OWN%-%d%d%d$') and ep.code or nil
  local t0=(w0~=nil and w0>0) and hms(w0,d) or t('noclock',lang)
  local t1=(w1~=nil and w1>0) and hms(w1,d) or t('noclock',lang)
  local how=(ds~=nil and ds>=0) and dsec(ds,lang) or t('nodata',lang)
  local raw=list(ep.steps)
  local steps={}
  for _,x in ipairs(raw) do
    if canon.is_array(x) and #x>=2 and int(x[1])~=nil and int(x[1])>=0 and type(x[2])=='string' and string.find(x[2],'^VPN%-OWN%-%d%d%d$') then steps[#steps+1]=x end
  end
  local bad=#raw-#steps
  local more=int(ep.more)
  if not (more~=nil and more>0) then more=0 end
  if one then
    local head='—'
    if code then
      if cmap[code] then head=split_line(line(cmap[code][1],lang)) else head=code end
    end
    local out=fmt(nl('one',lang),counts and d_(counts[1]) or t('nodata',lang),t0,t1,how,why,head)
    if #steps>0 or bad>0 or more>0 then out=out..fmt(nl('one_steps',lang),#steps+bad+more) end
    return {out}
  end
  local out={}
  out[#out+1]=counts and fmt(nl('hdr',lang),counts[1],counts[2]) or nl('hdr_nd',lang)
  out[#out+1]=fmt(nl('time',lang),t0,t1,how)
  local fr=nl_which(s,ep.from)
  out[#out+1]=fmt(nl('chan',lang),nl_chan(s,ep,lang),fr and fmt(nl('was',lang),fr) or '')
  out[#out+1]=fmt(nl('cause',lang),why)
  if code~=nil then out[#out+1]=cmap[code] and line(cmap[code][1],lang) or code else out[#out+1]=nl('cause_nocode',lang) end
  local tried,bridge=int(ep.tried),ep.bridge
  out[#out+1]=fmt(nl('tried',lang),(tried~=nil and tried>=0) and d_(tried) or t('nodata',lang),
    (type(bridge)=='number' and (bridge==0 or bridge==1)) and nl(bridge==1 and 'yes' or 'no',lang) or t('nodata',lang))
  local wan_s,gap_s=int(ep.wan_s),int(ep.gap_s)
  if wan_s~=nil and wan_s>0 then out[#out+1]=fmt(nl('wan_in',lang),dur(wan_s,lang)) end
  if gap_s~=nil and gap_s>0 then out[#out+1]=fmt(nl('gap_in',lang),dur(gap_s,lang)) end
  if not canon.is_array(ep.steps) then out[#out+1]=nl('steps_nd',lang)
  elseif #steps==0 and bad==0 and more==0 then out[#out+1]=nl('steps_none',lang)
  else
    local shown
    if #steps>cap then
      shown={}
      for j=1,cap-floor(cap/2) do shown[#shown+1]=steps[j] end
      if floor(cap/2)>0 then for j=#steps-floor(cap/2)+1,#steps do shown[#shown+1]=steps[j] end end
    else shown=steps end
    if #shown>0 then out[#out+1]=nl('steps',lang) end
    for _,x in ipairs(shown) do
      local off=floor(int(x[1])/10)
      out[#out+1]=fmt('+%02d:%02d %s',floor(off/60),off%60,nl_step(s,ep,x[2],x[3],lang,cmap,line))
    end
    local hidden=bad+more+#steps-#shown
    if hidden>0 then out[#out+1]=fmt(nl('hidden',lang),hidden) end
  end
  local res
  if ep['end']=='gl' then res=nl('res_gl',lang)
  elseif ep['end']=='off' then res=nl('res_off',lang)
  else
    local to=nl_which(s,ep.to)
    res=to and fmt(nl('res_chan',lang),to) or t('nodata',lang)
  end
  out[#out+1]=fmt(nl('res',lang),res)
  if not nl_is_lane(ep) then  -- the lanes that lost their internet while the LAN did (owner 01.12: ONE message per loss of the LAN's internet)
    local lanes={}
    for k,x in pairs(c.eps) do if nl_is_lane(x) and k~=i and nl_overlap(ep,x) then lanes[#lanes+1]=k end end
    table.sort(lanes)
    if #lanes>0 then
      out[#out+1]=nl('lanes',lang)
      for j=1,math.min(#lanes,NL_LANES) do
        for _,x in ipairs(nl_lane(c,ep,c.eps[lanes[j]],lang,math.min(cap,NL_LANE_STEPS))) do out[#out+1]=x end
      end
      if #lanes>NL_LANES then out[#out+1]=fmt(nl('lanes_more',lang),#lanes-NL_LANES) end
    end
    local ln,ls=nl_lane_loss(c,i,ep)
    if ln>0 then out[#out+1]=fmt(nl('lane_loss',lang),ln,dsec(ls,lang)) end
  end
  local b=nl_blips(c.nl,c.ends,i,w0)
  out[#out+1]=b and fmt(nl('blips',lang),b[1],dsec(b[2],lang)) or nl('blips_nd',lang)
  return out
end
local function nl_len(lines)
  local _,n=string.gsub(table.concat(lines,'\n'),'[^\128-\191]','')
  return n
end
local function netloss(read,d,lang,reason,line,code_key,fit)
  local model=dict(json(read,M.CONF..'/model.json')) or {}
  local nlj,eps,starts,ends,hlane=nl_load(read,nl_lane_chs(model))
  local s={model=model,ovpn=dict(json(read,M.RAM..'/ovpn.json')) or {},places={}}
  local head={}
  if type(code_key)=='string' and code_key~='' then head={line(code_key,lang)} end
  local a,b=nl_ids(reason)
  local inr,ids={},{}
  if a~=nil then for k in pairs(eps) do if k>=a and k<=b then inr[#inr+1]=k end end end
  table.sort(inr)
  for _,k in ipairs(inr) do if not nl_is_lane(eps[k]) then ids[#ids+1]=k end end
  if #ids==0 then ids=inr end  -- only lanes asked for (a module that tells them): their own blocks
  if #ids==0 then
    local o={};for _,x in ipairs(head) do o[#o+1]=x end
    o[#o+1]=nl('hdr_nd',lang);o[#o+1]=nl('none_all',lang)
    return o
  end
  local total=b-a+1
  if total>1000000 then total=#ids
  else
    local inids={}
    for _,k in ipairs(ids) do inids[k]=true end
    for k in pairs(hlane) do if k>=a and k<=b and not inids[k] then total=total-1 end end
  end
  if total<#ids then total=#ids end
  local c={s=s,d=d,line=line,cmap=codes(read),nl=nlj,starts=starts,ends=ends,eps=eps}
  local levels={}
  for _,cap in ipairs(NL_CAPS) do levels[#levels+1]={cap,false} end
  if total>1 then levels[#levels+1]={0,true} end
  local out={}
  for _,lv in ipairs(levels) do
    local cap,one=lv[1],lv[2]
    out={}
    for _,x in ipairs(head) do out[#out+1]=x end
    if total>1 then out[#out+1]=fmt(nl('fold',lang),total) end
    for _,i in ipairs(ids) do
      if total>1 and not one then out[#out+1]='' end
      for _,x in ipairs(nl_block(c,i,eps[i],lang,cap,one)) do out[#out+1]=x end
    end
    if total>#ids then
      if not one then out[#out+1]='' end
      out[#out+1]=fmt(nl('miss',lang),total-#ids)
    end
    if nl_len(out)<=fit then break end
  end
  return out
end
function M.netloss_lines(read,d,lang,reason,line,code_key,fit)
  local ok,res=pcall(netloss,read,d,lang,reason,line,code_key,(type(fit)=="number" and fit>0) and fit or M.NL_FIT)
  if ok and type(res)=='table' then return res end
  local out={}
  local okh,h=pcall(function() if type(code_key)=='string' and code_key~='' then return line(code_key,lang) end;return nil end)
  if okh and h~=nil then out[1]=h end
  out[#out+1]=nl('hdr_nd',lang);out[#out+1]=nl('none_all',lang)
  return out
end

return M
