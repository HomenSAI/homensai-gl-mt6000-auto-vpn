-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- telegram.lua: Telegram reports on Lua (port of telegram_report.py, report_calendar.py, telegram_items.py and
-- telegram_state.py, owner plan item 7). Same message text, same schedule keys, same state file
-- (PERSIST/telegram-state.json + backup, checksummed envelope), same codes. Credentials never appear in a
-- reply, a status field, a log line or a command line: the bot URL goes to curl in a 0600 config file (-K).
--   format_report/format_period/delta_lines/prepare/limited_text  the text and the calendar (pure functions)
--   deliver(d, status, saved, now)  one delivery round (the monitor runs it in a child: `telegram.lua deliver`)
--   send_test / retry_unknown        rpc telegram_test / telegram_retry
-- Local time is the process TZ (monitor_io.TZ, CET-1CEST,M3.5.0,M10.5.0/3, set like agent.py does), so os.date
-- and os.time (mktime with isdst=-1) give Python's datetime.fromtimestamp/time.mktime values.
-- d (deps): runtime, persist, read/write/remove/size/is_link (speed_pause deps), wall(), sleep(s), config()->table,
-- lock(fn, directory) (blocking control lock of a directory), send(config, text) (raises a delivery error),
-- sha256(text), uuid(), allow(key, interval, now).
if arg and arg[0] and string.find(arg[0],'telegram%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
local canon=require('canon')

local M={}
M.ITEMS={'servers','events','traffic','delta','controller','controller_events','controller_totals','gaps'}
M.CURL='/usr/bin/curl'
M.TEST_TEXT='HomenSAI Auto VPN: delivery test. This is not router measurement data.'
-- a12-112 (owner 02.12.2026 14:02): the test message in the page language (see telegram_report.TEST_TEXTS / test_text)
M.TEST_TEXTS={en=M.TEST_TEXT,ru='HomenSAI Auto VPN: проверка доставки. Это не данные измерений роутера.'}
local NULL=canon.null

local function is_dict(v) return canon.is_object(v) end
local function is_list(v) return canon.is_array(v) or (type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v)) end
local function num(v) return canon.number(v) end
local function finite(v) local n=num(v);return n~=nil and n==n and n~=math.huge and n~=-math.huge end
local function truthy(v)
  if v==nil or v==NULL or v==false or v=='' or v==0 then return false end
  if canon.is_float(v) then return v.value~=0 end
  if type(v)=='table' then return next(v)~=nil end
  return true
end
local function get(t,k,default) if type(t)=='table' and t~=NULL and t[k]~=nil then return t[k] end;return default end
local function dict(v) if is_dict(v) or (type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v)) then return v end;return canon.object() end
local function count(t) local n=0;for _ in pairs(t) do n=n+1 end;return n end
-- a12-54 (owner 18.11.2026): the code of a message as the database line (errdb.code_line); the bare code when the table is not on
-- this machine. Twin of telegram_report._code_line.
local function code_line(code,lang)
  local ok,out=pcall(function() return require('errdb').code_line(code,lang) end)
  if ok then return out end
  return code
end
local function codeword(v) return type(v)=='string' and #v>=1 and #v<=96 and string.find(v,'^[A-Z0-9_-]+$')~=nil end

local Delivery={}
Delivery.__tostring=function(e) return e.code end
M.Delivery=Delivery
local function delivery_error(code,uncertain,retry_after) return setmetatable({code=code,uncertain=uncertain and true or false,retry_after=retry_after or 300},Delivery) end
M.delivery_error=delivery_error
function M.is_delivery_error(e) return type(e)=='table' and getmetatable(e)==Delivery end
-- Owner decision 10.11.2026 (Telegram egress): a message goes ONLY through a working VPN tunnel. With no carrying tunnel
-- nothing is run or connected (no curl, no DNS) and the sender fails with TELEGRAM-VPN-WAIT: a retryable wait, not a failed
-- delivery (no counter moves, nothing is uncertain); the item stays queued and the usual backoff (WAIT_RETRY s) tries again.
-- Twin: telegram_report.vpn_wait.
M.VPN_WAIT='TELEGRAM-VPN-WAIT'
M.WAIT_RETRY=60
function M.vpn_wait()
  local e=delivery_error(M.VPN_WAIT,false,M.WAIT_RETRY);e.wait=true;return e
end
-- the state counter a failed delivery moves: none for the VPN wait
function M.failure_counter(err)
  if err.wait then return nil end
  return err.uncertain and 'unknown_deliveries' or 'known_failures'
end
function M.rejection(code,retry_after)
  local known={[400]='TELEGRAM-REQUEST-REJECTED',[401]='TELEGRAM-TOKEN-REJECTED',[403]='TELEGRAM-PERMISSION',[429]='TELEGRAM-RATE-LIMIT'}
  return delivery_error(known[code] or 'TELEGRAM-DELIVERY-UNKNOWN',known[code]==nil,math.max(300,math.min(3600,retry_after or 300)))
end

------------------------------------------------------------------------------------------------------
-- Python text semantics
------------------------------------------------------------------------------------------------------
-- str(v) of a JSON value as Python prints it ('None', 'True', ints without a point, floats as repr)
local function pystr(v)
  if v==NULL then return 'None' end
  if v==true then return 'True' elseif v==false then return 'False' end
  if canon.is_float(v) then return canon.repr_float(v.value) end
  if type(v)=='number' then
    if v%1==0 and math.abs(v)<2^53 then return string.format('%d',v) end
    return canon.repr_float(v)
  end
  if type(v)=='string' then return v end
  return canon.encode(v)
end
M.pystr=pystr
local function fnum(v) local n=num(v);if n==nil then error('not a number',0) end;return n end
local function f3(x) return string.format('%.3f',x) end
local function trunc(x) return x>=0 and math.floor(x) or -math.floor(-x) end
local function pyd(x) return string.format('%d',trunc(fnum(x))) end

-- UTF-8 code points of a string (lone surrogates of canon's WTF-8 are single code points too)
local function codepoints(s)
  local out={}
  local i,n=1,#s
  while i<=n do
    local c=string.byte(s,i)
    local len=c<0x80 and 1 or (c<0xE0 and 2 or (c<0xF0 and 3 or 4))
    local cp
    if len==1 then cp=c
    elseif len==2 then cp=(c%0x20)*64+(string.byte(s,i+1) or 0)%64
    elseif len==3 then cp=((c%0x10)*64+(string.byte(s,i+1) or 0)%64)*64+(string.byte(s,i+2) or 0)%64
    else cp=(((c%0x08)*64+(string.byte(s,i+1) or 0)%64)*64+(string.byte(s,i+2) or 0)%64)*64+(string.byte(s,i+3) or 0)%64 end
    out[#out+1]={string.sub(s,i,i+len-1),cp}
    i=i+len
  end
  return out
end
-- text[:n] in code points
function M.head(text,n)
  local points=codepoints(text)
  if #points<=n then return text end
  local parts={};for i=1,n do parts[i]=points[i][1] end
  return table.concat(parts)
end
-- report_calendar.limited_text: Telegram counts UTF-16 units; keep headroom without splitting a pair.
function M.limited_text(text,units)
  units=units or 4000
  local points=codepoints(text)
  local total=0
  for _,p in ipairs(points) do total=total+(p[2]>0xFFFF and 2 or 1) end
  if total<=units then return text end
  local parts,used={},0
  for _,p in ipairs(points) do
    local size=p[2]>0xFFFF and 2 or 1
    if used+size>units-1 then break end
    parts[#parts+1]=p[1];used=used+size
  end
  return table.concat(parts)..'\226\128\166'
end

------------------------------------------------------------------------------------------------------
-- local calendar (process TZ): datetime.fromtimestamp / date arithmetic / time.mktime
------------------------------------------------------------------------------------------------------
local function seconds(t)  -- datetime.fromtimestamp rounds to microseconds first
  t=fnum(t)
  local s=math.floor(t);local us=math.floor((t-s)*1e6+0.5)
  if us>=1000000 then s=s+1 end
  return s
end
function M.strftime(fmt,t) return os.date(fmt,seconds(t)) end
local function days_from_civil(y,m,d)
  y=m<=2 and y-1 or y
  local era=math.floor(y/400);local yoe=y-era*400
  local doy=math.floor((153*(m+(m>2 and -3 or 9))+2)/5)+d-1
  local doe=yoe*365+math.floor(yoe/4)-math.floor(yoe/100)+doy
  return era*146097+doe-719468
end
local function civil_from_days(z)
  z=z+719468
  local era=math.floor(z/146097);local doe=z-era*146097
  local yoe=math.floor((doe-math.floor(doe/1460)+math.floor(doe/36524)-math.floor(doe/146096))/365)
  local y=yoe+era*400;local doy=doe-(365*yoe+math.floor(yoe/4)-math.floor(yoe/100))
  local mp=math.floor((5*doy+2)/153);local d=doy-math.floor((153*mp+2)/5)+1
  local m=mp+(mp<10 and 3 or -9)
  return {year=m<=2 and y+1 or y,month=m,day=d}
end
local function date_of(t) local x=os.date('*t',seconds(t));return {year=x.year,month=x.month,day=x.day} end
local function day_number(date) return days_from_civil(date.year,date.month,date.day) end
local function add_days(date,n) return civil_from_days(day_number(date)+n) end
local function weekday(date) return (day_number(date)+3)%7 end  -- Monday=0 (1970-01-01 was a Thursday)
local function iso(date) return string.format('%04d-%02d-%02d',date.year,date.month,date.day) end
local function at_hour(date,hour) return os.time({year=date.year,month=date.month,day=date.day,hour=hour,min=0,sec=0}) end
M.date_of,M.add_days,M.iso,M.at_hour=date_of,add_days,iso,at_hour

------------------------------------------------------------------------------------------------------
-- telegram_items
------------------------------------------------------------------------------------------------------
function M.parse_items(value)
  local all={};for _,k in ipairs(M.ITEMS) do all[k]=true end
  if value==nil or value=='' or value==NULL then return all end
  if value=='none' then return {} end
  if value=='brief' then return {brief=true} end
  if type(value)~='string' then return all end
  local chosen={}
  for part in string.gmatch(value..',','([^,]*),') do if all[part] then chosen[part]=true end end
  return chosen
end

------------------------------------------------------------------------------------------------------
-- telegram_report.format_report
------------------------------------------------------------------------------------------------------
local function role_name(role) return role=='source' and 'Primary channel' or (role=='target' and 'Reserve channel' or nil) end

-- Same current five-minute check population as channel_guidance.channelReliability.
function M.channel_reliability(status,identifier,now)
  local n,bad=0,0
  for _,row in ipairs(get(status,'samples',{})) do
    if row.id==identifier and finite(row.time) and now-fnum(row.time)>=-5 and now-fnum(row.time)<=300
        and row.code~='CHECK-001' and row.code~='CHECK-LIMIT' and row.code~='PROFILE-INACTIVE' then
      n=n+1
      if not ((row.code==nil or row.code==NULL) and row.dns_ok==true and finite(row.https_success) and fnum(row.https_success)>=2) then bad=bad+1 end
    end
  end
  if n<6 then return nil end
  return {n=n,bad=bad,loss=100*bad/n}
end
function M.format_brief(status,start,end_,now,key)
  local native=dict(status.native_failover);local history=dict(status.native_history)
  local reliability=dict(get(dict(status.accounting),'reliability'))
  local alarm=codeword(native.alarm) and native.alarm or nil
  local lines={'HomenSAI Auto VPN · кратко','Период: '..M.strftime('%d.%m %H:%M',start)..' — '..M.strftime('%d.%m %H:%M',end_)..' · Европа/Берлин'}
  lines[#lines+1]='Код: '..code_line('TELEGRAM-REPORT-PERIOD','ru')
  if key then lines[#lines+1]='Отчёт: '..key end
  lines[#lines+1]='Авария: '..(alarm and code_line(alarm,'ru')..' · автопереключение остановлено' or 'нет')
  local errors={}
  local function add(code) if codeword(code) and code~=alarm then errors[code]=(errors[code] or 0)+1 end end
  local function inside(e) return finite(e.time) and start<=fnum(e.time) and fnum(e.time)<end_ end
  for _,e in ipairs(get(reliability,'events',{})) do if e.kind=='FAILURE' and inside(e) then add(e.code) end end
  for _,e in ipairs(get(history,'events',{})) do
    if (e.state=='BLOCKED' or e.state=='FAILED') and inside(e) then
      local seen={};for _,code in ipairs(get(e,'codes',{})) do if not seen[code] then add(code);seen[code]=true end end
    end
  end
  if truthy(history.error) then errors['HISTORY-001']=(errors['HISTORY-001'] or 0)+1 end
  local keys={};for code in pairs(errors) do keys[#keys+1]=code end;table.sort(keys)
  local details={};for _,code in ipairs(keys) do details[#details+1]=code_line(code,'ru')..(errors[code]>1 and ' ×'..errors[code] or '') end
  lines[#lines+1]='Ошибки: '..M.limited_text(#details>0 and table.concat(details,'; ') or 'нет',1800)
  local switches={};local total=0
  for _,e in ipairs(get(history,'events',{})) do
    if inside(e) and not truthy(e.trial) and e.transition_completed==true and e.route_changed==true
        and (e.transition_outcome=='committed' or e.transition_outcome=='restored') and not truthy(e.activation_reapply) then
      local identity=canon.encode(canon.array({get(e,'attempt_id',get(e,'sequence',NULL)),e.transition_outcome,get(e,'destination_role',NULL)}))
      if not switches[identity] then switches[identity]=true;total=total+1 end
    end
  end
  lines[#lines+1]='Переключения: '..(truthy(history.error) and 'нет данных' or total..' (сохранённые события)')
  local percentages={}
  for _,pair in ipairs({{'source','основной'},{'target','резервный'}}) do
    local identifier
    for _,p in ipairs(get(status,'profiles',{})) do if p.role==pair[1] then identifier=p.id;break end end
    if not truthy(identifier) then identifier=native[pair[1]] end
    local r=truthy(identifier) and M.channel_reliability(status,identifier,now) or nil
    percentages[#percentages+1]=pair[2]..': '..(r and (100-math.floor(r.loss+0.5))..'%' or 'нет данных')
  end
  lines[#lines+1]='Надёжность сейчас, 5 мин: '..table.concat(percentages,'; ')
  return M.limited_text(table.concat(lines,'\n'))
end

function M.format_report(status,minutes,now,items,lang,own)
  -- a12-32: a code is told with its short meaning (UI language) and the numeric code of the error database (errdb.lua);
  -- without the table on the router the former code stays alone. Python twin: telegram_report.format_report(..., lang).
  local errdb=require('errdb')
  local function tell(code) return errdb.label(code,lang) end
  items=items or M.parse_items(nil)
  status=dict(status)
  if items.brief and count(items)==1 then return M.format_brief(status,now-minutes*60,now,now) end
  local lines={'HomenSAI Auto VPN · monitoring',M.strftime('%d.%m.%Y %H:%M Europe/Berlin',now),'Report interval: '..pystr(minutes)..' min','Code: '..code_line('TELEGRAM-REPORT-PERIOD',lang=='ru' and 'ru' or 'en')}
  if items.servers and type(own)=='table' then
    -- a12-108 tg: in «Свой VPN» mode the module's channels, codes and transitions (tg_own; see py format_report)
    lines[#lines+1]=lang=='ru' and '«Свой VPN»:' or '«Own VPN»:'
    for _,l in ipairs(own) do lines[#lines+1]=l end
  elseif items.servers then
    lines[#lines+1]='Currently connected servers:'
    local active={}
    for _,p in ipairs(get(status,'profiles',{})) do if truthy(get(p,'interface')) then active[#active+1]=p end end
    for _,p in ipairs(active) do
      local role=role_name(p.role) or 'Profile outside the confirmed pair'
      local code=truthy(p.code) and tell(p.code) or 'OK'
      local rtt=p.rtt_ms;if rtt==nil then rtt='—' end
      if p.name==nil or p.protocol==nil then error('profile fields',0) end
      -- server display standard: the server the channel uses now, "Country · City · IP (host)" (server_place.lua)
      local okw,where=pcall(function() local sp=require('server_place');return sp.profile_line(sp.places(),status,p,'en') end)
      where=(okw and type(where)=='string') and where or ''
      lines[#lines+1]=role..' · '..pystr(p.name)..' · '..pystr(p.protocol)..' · '..pystr(code)..' · HTTPS '..pystr(rtt)..' ms'..(where~='' and ' · '..where or '')
    end
    if #active==0 then lines[#lines+1]='No connected profiles found.' end
  end
  local cutoff=now-minutes*60
  if items.events then
    local events={}
    for _,e in ipairs(get(status,'events',{})) do if fnum(get(e,'time',0))>=cutoff then events[#events+1]=e end end
    lines[#lines+1]='State changes during the interval: '..#events
    for i=math.max(1,#events-19),#events do
      local event=events[i]
      local role=role_name(event.role) or (truthy(event.profile) and 'Channel not saved in event' or 'Service')
      lines[#lines+1]=M.strftime('%H:%M:%S',event.time)..' · '..role..' · '..pystr(get(event,'profile','service'))..' · '..tell(pystr(get(event,'code','OK')))
    end
  end
  local accounting=dict(get(status,'accounting',canon.object()))
  local month=M.strftime('%Y-%m',now)
  if items.traffic then
    local traffic=get(dict(get(accounting,'months',canon.object())),month)
    if truthy(traffic) then
      lines[#lines+1]='VPN traffic '..month..': '..f3((fnum(get(traffic,'rx',0))+fnum(get(traffic,'tx',0)))/1e9)..' GB (since monitoring started)'
    else lines[#lines+1]='Traffic: no accumulated measurements yet.' end
  end
  local native=dict(get(status,'native_failover',canon.object()))
  if items.controller then
    local state=get(native,'state','UNKNOWN')
    if not codeword(state) then state='UNKNOWN' end
    lines[#lines+1]='Native controller: '..state..' (not proof of LAN availability).'
  end
  -- An alarm is never optional: it says that automatic switching has stopped.
  local alarm=native.alarm
  if codeword(alarm) then lines[#lines+1]='ALARM: '..tell(alarm)..'. Automatic switching is stopped; see the Events page and Help.' end
  local history=dict(get(status,'native_history',canon.object()))
  if items.controller_events then
    if truthy(history.error) then lines[#lines+1]='Controller history unavailable: '..pystr(tell('HISTORY-001'))..'.' end
    local native_events={}
    for _,e in ipairs(get(history,'events',{})) do if finite(get(e,'time')) and num(e.time)>=cutoff then native_events[#native_events+1]=e end end
    lines[#lines+1]='Controller events during the interval: '..#native_events
    for i=math.max(1,#native_events-9),#native_events do
      local event=native_events[i]
      local event_state=get(event,'state','UNKNOWN')
      if not codeword(event_state) then event_state='UNKNOWN' end
      local codes={}
      for _,c in ipairs(get(event,'codes',{})) do if codeword(c) then codes[#codes+1]=tell(c) end end
      lines[#lines+1]=M.strftime('%H:%M:%S',event.time)..' · '..event_state..(truthy(event.trial) and ' · trial' or '')..' · '..table.concat(codes,', ')
    end
  end
  local totals=get(dict(get(history,'months',canon.object())),month)
  if truthy(totals) and items.controller_totals then
    lines[#lines+1]='Controller '..month..', accumulated: attempts '..pystr(get(totals,'attempts',0))..'; trials passed '..pystr(get(totals,'trials_passed',0))..
      '; automatic commits '..pystr(get(totals,'committed',0))..'; rollbacks '..pystr(get(totals,'rollbacks',0))..'. This is a partial month.'
  end
  if items.gaps then
    lines[#lines+1]='Observation gaps: '..pystr(get(accounting,'gaps',0))
    lines[#lines+1]='Router-originated IPv4 checks. A failure cause is stated only when supported by evidence.'
  end
  return M.head(table.concat(lines,'\n'),4000)
end

------------------------------------------------------------------------------------------------------
-- report_calendar
------------------------------------------------------------------------------------------------------
local function enabled(value,default)
  if value==nil or value=='' or value==NULL then return default end
  return value=='1' or value==true
end
local function pyint(text)
  if type(text)=='number' then return trunc(text) end
  local n=type(text)=='string' and string.match(text,'^%s*([+-]?%d+)%s*$')
  if not n then error('invalid literal for int()',0) end
  return tonumber(n)
end
local function orv(v,default) if truthy(v) then return v end;return default end

-- prepare(options, saved, now) -> jobs, state, public
function M.prepare(options,saved,now)
  local mode=orv(options.telegram_schedule,'interval')
  if mode~='interval' and mode~='daily' then error('TELEGRAM-SCHEDULE',0) end
  local minutes=math.max(5,math.min(10080,pyint(orv(options.telegram_interval,'60'))))
  local hour=pyint(orv(options.telegram_hour,'7'))
  if not (0<=hour and hour<=23) then error('TELEGRAM-SCHEDULE',0) end
  local today=date_of(now)
  local jobs={}
  local state=canon.object();for k,v in pairs(saved) do state[k]=v end
  local starts=canon.object();for k,v in pairs(dict(get(saved,'calendar_started',canon.object()))) do starts[k]=v end
  local confirmed=dict(get(saved,'period_keys',canon.object()))
  local unknown=dict(get(saved,'uncertain',canon.object()))
  if mode=='interval' and now-fnum(get(saved,'sent',0))>=minutes*60 then
    local key='interval:'..string.format('%d',math.floor(now/(minutes*60)))
    if unknown[key]==nil then jobs[#jobs+1]={kind='interval',key=key,minutes=minutes,start=now-minutes*60,['end']=now} end
  end
  for _,row in ipairs({{'daily',mode=='daily'},{'weekly',enabled(options.telegram_weekly,true)},{'monthly',enabled(options.telegram_monthly,true)}}) do
    local kind,wanted=row[1],row[2]
    if wanted then
      if starts[kind]==nil then starts[kind]=canon.float(now) end
      local end_,due,start
      if kind=='daily' then
        end_=today;due=at_hour(end_,hour)
        if now<due then end_=add_days(end_,-1);due=at_hour(end_,hour) end
        start=add_days(end_,-1)
      elseif kind=='weekly' then
        end_=add_days(today,-weekday(today));due=at_hour(end_,hour)
        if now<due then end_=add_days(end_,-7);due=at_hour(end_,hour) end
        start=add_days(end_,-7)
      else
        end_={year=today.year,month=today.month,day=1};due=at_hour(end_,hour)
        if now<due then local prev=add_days(end_,-1);end_={year=prev.year,month=prev.month,day=1};due=at_hour(end_,hour) end
        local prev=add_days(end_,-1);start={year=prev.year,month=prev.month,day=1}
      end
      local key=kind..':'..iso(start)
      -- New schedules start at their next slot. Restarts retain starts/keys and catch up once.
      if due>=fnum(starts[kind]) and confirmed[kind]~=key and unknown[key]==nil then
        jobs[#jobs+1]={kind=kind,key=key,start=at_hour(start,0),['end']=at_hour(end_,0)}
      end
    end
  end
  state.calendar_started=starts
  return jobs,state,canon.object({schedule=mode,hour=hour,interval_minutes=minutes,
    weekly=enabled(options.telegram_weekly,true),monthly=enabled(options.telegram_monthly,true)})
end

function M.traffic_lines(accounting,start,end_,monthly)
  accounting=dict(accounting)
  local first=M.strftime('%Y-%m-%d',start)
  local last=M.strftime('%Y-%m-%d',end_-1)
  if monthly then
    local item=get(dict(get(accounting,'months',canon.object())),string.sub(first,1,7))
    if not truthy(item) then return {'No measured monthly traffic.'} end
    return {f3((fnum(get(item,'rx',0))+fnum(get(item,'tx',0)))/1e9)..' GB; partial collection, interface overhead included.'}
  end
  local amount,observed,gaps=0,0,0
  for day,value in pairs(dict(get(accounting,'days',canon.object()))) do
    if first<=day and day<=last and truthy(get(value,'observed')) then
      observed=observed+1;amount=amount+fnum(get(value,'rx',0))+fnum(get(value,'tx',0));gaps=gaps+fnum(get(value,'gaps',0))
    end
  end
  if observed==0 then return {'No daily traffic samples for this period.'} end
  local expected=day_number(date_of(end_-1))-day_number(date_of(start))+1
  return {f3(amount/1e9)..' GB; observed days '..observed..'/'..string.format('%d',expected)..'; sampling discontinuities '..pyd(gaps)..
    '. Missing data is not reconstructed.'}
end

function M.format_period(status,job,now,items)
  items=items or M.parse_items(nil)
  status=dict(status)
  local start,end_=job.start,job['end']
  if items.brief and count(items)==1 then return M.format_brief(status,start,end_,now,job.key) end
  local first=M.strftime('%Y-%m-%d',start);local last=M.strftime('%Y-%m-%d',end_-1)
  local accounting=dict(get(status,'accounting',canon.object()));local history=dict(get(status,'native_history',canon.object()))
  local lines={'HomenSAI Auto VPN · '..string.upper(string.sub(job.kind,1,1))..string.sub(job.kind,2)..' summary','Report id: '..job.key,
    'Period: '..first..' to '..last..' · Europe/Berlin','Generated: '..M.strftime('%Y-%m-%d %H:%M',now),
    'Scope: router-originated measurements; LAN uptime is not verified.'}
  local function extend(list) for _,line in ipairs(list) do lines[#lines+1]=line end end
  if items.traffic then
    lines[#lines+1]='WAN traffic through this router:';extend(M.traffic_lines(truthy(accounting.wan) and accounting.wan or canon.object(),start,end_,job.kind=='monthly'))
    lines[#lines+1]='VPN interface traffic:';extend(M.traffic_lines(accounting,start,end_,job.kind=='monthly'))
  end
  if items.servers then
    local profiles={}
    for identifier,profile in pairs(dict(get(accounting,'activity',canon.object()))) do
      local total={up=0,down=0,unknown=0,connections=0,failures=0}
      local dates=0
      for day,bucket in pairs(dict(get(profile,'days',canon.object()))) do
        if first<=day and day<=last then
          dates=dates+1
          for key in pairs(total) do total[key]=total[key]+fnum(get(bucket,key,0)) end
        end
      end
      if dates>0 then profiles[#profiles+1]={identifier,profile,total} end
    end
    if #profiles>0 then
      -- Python: the activity dict's order, stable under the sort; that order is the sorted ids of a loaded file
      table.sort(profiles,function(a,b) if a[3].down~=b[3].down then return a[3].down>b[3].down end;return a[1]<b[1] end)
      local sums={up=0,down=0,unknown=0}
      local ordered={};for _,row in ipairs(profiles) do ordered[#ordered+1]=row end
      table.sort(ordered,function(a,b) return a[1]<b[1] end)
      for _,row in ipairs(ordered) do for key in pairs(sums) do sums[key]=sums[key]+row[3][key] end end
      lines[#lines+1]=string.format('Monitored server-hours (sum across servers): healthy %.2f; failed %.2f; unknown %.2f.',sums.up/3600,sums.down/3600,sums.unknown/3600)
      lines[#lines+1]='Server observations · up/down/unknown hours · connections · failure episodes:'
      for i=1,math.min(10,#profiles) do
        local profile,total=profiles[i][2],profiles[i][3]
        lines[#lines+1]=pystr(get(profile,'name','server'))..' · '..string.format('%.2f/%.2f/%.2f',total.up/3600,total.down/3600,total.unknown/3600)..
          ' h · '..pyd(total.connections)..' · '..pyd(total.failures)
      end
      if #profiles>10 then lines[#lines+1]='Showing 10 of '..#profiles..' observed servers; detailed history is available in the dashboard.' end
    else lines[#lines+1]='No server activity observations for this period.' end
  end
  if items.controller_events then
    local keys={'attempts','committed','trials_passed','rollbacks','blocked_episodes','automatic_attempts','automatic_committed','server_switches','channel_switches','protocol_switches'}
    local totals={};for _,k in ipairs(keys) do totals[k]=0 end
    for day,value in pairs(dict(get(history,'days',canon.object()))) do
      if first<=day and day<=last then for _,k in ipairs(keys) do totals[k]=totals[k]+fnum(get(value,k,0)) end end
    end
    local since=history.daily_since
    if since==nil or since==NULL then lines[#lines+1]='Daily controller counters: unavailable before the accounting upgrade.'
    else
      lines[#lines+1]='Recorded controller activity: attempts '..pyd(totals.attempts)..'; commits '..pyd(totals.committed)..'; passed trials '..pyd(totals.trials_passed)..
        '; restorations/rollbacks '..pyd(totals.rollbacks)..'; blocked episodes '..pyd(totals.blocked_episodes)..'.'
      lines[#lines+1]='Automatic transitions: successful '..pyd(totals.automatic_committed)..'/'..pyd(totals.automatic_attempts)..'; server/channel/protocol kinds '..
        pyd(totals.server_switches)..'/'..pyd(totals.channel_switches)..'/'..pyd(totals.protocol_switches)..'. Kind categories are not summed with the total.'
      if fnum(since)>start then lines[#lines+1]='Controller daily/kind counters are partial: collected since '..M.strftime('%Y-%m-%d %H:%M',since)..'.' end
    end
  end
  local months=dict(get(history,'months',canon.object()))
  if items.controller_totals and job.kind=='monthly' and months[string.sub(first,1,7)]~=nil then
    local value=months[string.sub(first,1,7)]
    lines[#lines+1]='Retained monthly controller totals: attempts '..pystr(get(value,'attempts',0))..'; commits '..pystr(get(value,'committed',0))..
      '; trials '..pystr(get(value,'trials_passed',0))..'; rollbacks '..pystr(get(value,'rollbacks',0))..'.'
  end
  local events=0
  for _,event in ipairs(get(status,'events',{})) do
    if finite(get(event,'time')) and start<=num(event.time) and num(event.time)<end_ then events=events+1 end
  end
  if items.events and events>0 then lines[#lines+1]='Retained measurement state changes in period: '..events..' (bounded event history).' end
  if items.gaps then
    lines[#lines+1]='Sampling discontinuities, cumulative: '..pystr(get(accounting,'gaps',0))..'. Unknown causes and unobserved intervals remain unknown.'
    if truthy(accounting.retention) then lines[#lines+1]='History retention limits were applied; some historical observations are unavailable.' end
  end
  return M.limited_text(table.concat(lines,'\n'))
end

------------------------------------------------------------------------------------------------------
-- traffic delta since the last confirmed report
------------------------------------------------------------------------------------------------------
function M.traffic_snapshot(status,now)
  status=dict(status)
  local accounting=dict(get(status,'accounting',canon.object()))
  local function totals(data)
    local out=canon.object()
    for key,row in pairs(dict(get(dict(data),'months',canon.object()))) do out[key]=fnum(get(row,'rx',0))+fnum(get(row,'tx',0)) end
    return out
  end
  local stamp=get(status,'time',now)
  return canon.object({time=canon.is_float(stamp) and stamp or (type(stamp)=='number' and stamp%1~=0 and canon.float(stamp) or stamp),
    vpn=totals(accounting),wan=totals(truthy(accounting.wan) and accounting.wan or canon.object())})
end

function M.delta_lines(status,saved,now)
  local old=saved.snapshot
  local current=M.traffic_snapshot(status,now)
  if not is_dict(old) then return {'Traffic delta: unavailable until the first confirmed report snapshot.'} end
  local stamp=get(old,'time',now)
  local lines={'Traffic delta since last confirmed report ('..M.strftime('%Y-%m-%d %H:%M',stamp)..'):'}
  for _,row in ipairs({{'wan','WAN'},{'vpn','VPN interfaces'}}) do
    local key,label=row[1],row[2]
    local d0=date_of(stamp);local prev=add_days({year=d0.year,month=d0.month,day=1},-1)
    local threshold=string.format('%04d-%02d',prev.year,prev.month)
    local before,any={},false
    for month,value in pairs(dict(get(old,key,canon.object()))) do if month>=threshold then before[month]=fnum(value);any=true end end
    if not any or next(current[key])==nil then lines[#lines+1]=label..': no comparable counters.'
    else
      local broken=false
      for month,value in pairs(before) do if current[key][month]==nil or current[key][month]<value then broken=true end end
      if broken then lines[#lines+1]=label..': counter discontinuity; delta is unknown.'
      else
        local lowest;for month in pairs(before) do if lowest==nil or month<lowest then lowest=month end end
        local delta=0
        for month,value in pairs(current[key]) do if month>=lowest then delta=delta+value-(before[month] or 0) end end
        lines[#lines+1]=label..': '..f3(delta/1e9)..' GB (available interface counters).'
      end
    end
  end
  return lines
end

------------------------------------------------------------------------------------------------------
-- telegram_state: checksummed sender ledger with legacy migration and previous-good recovery
------------------------------------------------------------------------------------------------------
local ALLOWED={sent=true,attempt=true,calendar_started=true,period_keys=true,uncertain=true,config_fingerprint=true,last_code=true,
  snapshot=true,retry_handled=true,retry_nonce=true,retry_after=true,confirmed_at=true,confirmed_reports=true,known_failures=true,unknown_deliveries=true,boot_carry_id=true,lane_audit_told=true,boot_online_id=true,lane_country_told=true,ownvpn_told=true}
local function nonneg(v) return finite(v) and num(v)>=0 end
function M.valid(data)
  if not is_dict(data) then return false end
  for k in pairs(data) do if not ALLOWED[k] then return false end end
  for _,key in ipairs({'sent','attempt','retry_handled','retry_after','confirmed_at','confirmed_reports','known_failures','unknown_deliveries'}) do
    local v=data[key];if v==nil then v=0 end
    if not nonneg(v) then return false end
  end
  for _,key in ipairs({'calendar_started','period_keys','uncertain'}) do
    local v=data[key]
    if v~=nil and (not is_dict(v) or count(v)>32) then return false end
  end
  for key,value in pairs(dict(data.period_keys)) do
    if key~='interval' and key~='daily' and key~='weekly' and key~='monthly' then return false end
    if type(value)~='string' or #value>128 or string.sub(value,1,#key+1)~=key..':' then return false end
  end
  for key in pairs(dict(data.calendar_started)) do if key~='daily' and key~='weekly' and key~='monthly' then return false end end
  for key in pairs(dict(data.uncertain)) do
    local kind,rest=string.match(key,'^(%a+):([0-9-]+)$')
    if #key>128 or not (kind=='interval' or kind=='daily' or kind=='weekly' or kind=='monthly') or not rest then return false end
  end
  for _,key in ipairs({'calendar_started','uncertain'}) do for _,v in pairs(dict(data[key])) do if not nonneg(v) then return false end end end
  for _,key in ipairs({'config_fingerprint','retry_nonce'}) do
    local v=data[key]
    if v~=nil and not (type(v)=='string' and #v>=32 and #v<=64 and string.find(v,'^[a-f0-9]+$')) then return false end
  end
  if data.last_code~=nil and not (type(data.last_code)=='string' and string.find(data.last_code,'^TELEGRAM%-[A-Z0-9_-]+$')) then return false end
  if data.boot_carry_id~=nil and not (type(data.boot_carry_id)=='string' and #data.boot_carry_id>=1 and #data.boot_carry_id<=64 and string.find(data.boot_carry_id,'^[A-Za-z0-9_.:-]+$')) then return false end
  if data.ownvpn_told~=nil and not (type(data.ownvpn_told)=='string' and string.find(data.ownvpn_told,'^%d+:%d+$') and #data.ownvpn_told<=23) then return false end
  if data.lane_country_told~=nil and not (type(data.lane_country_told)=='string' and string.find(data.lane_country_told,'^%d+:%d+$') and #data.lane_country_told<=23) then return false end
  if data.boot_online_id~=nil and not (type(data.boot_online_id)=='string' and #data.boot_online_id>=1 and #data.boot_online_id<=64 and string.find(data.boot_online_id,'^[A-Za-z0-9_.:-]+$')) then return false end
  if data.lane_audit_told~=nil then
    local told=data.lane_audit_told
    if not canon.is_array(told) or #told>64 then return false end
    for _,k in ipairs(told) do
      if type(k)~='string' or #k>80 or not string.find(k,'^%-?%d+:LANE%-[A-Z%-]+:[A-Z]?[A-Z]?:[a-z]*$') then return false end
    end
  end
  local snapshot=data.snapshot
  if snapshot~=nil and snapshot~=NULL then
    if not is_dict(snapshot) then return false end
    for k in pairs(snapshot) do if k~='time' and k~='wan' and k~='vpn' then return false end end
    local stamp=snapshot.time;if stamp==nil then stamp=0 end
    if not nonneg(stamp) then return false end
    for _,key in ipairs({'wan','vpn'}) do
      local rows=snapshot[key];if rows==nil then rows=canon.object() end
      if not is_dict(rows) or count(rows)>18 then return false end
      for month,value in pairs(rows) do
        if type(month)~='string' or not string.find(month,'^%d%d%d%d%-%d%d$') or not nonneg(value) then return false end
      end
    end
  end
  return true
end

function M.unwrap(raw)
  if is_dict(raw) and num(raw.schema)==1 then
    local data=raw.data
    if data==nil then data=NULL end
    if raw.sha256~=canon.digest(data) or not M.valid(data) then error('TELEGRAM-STATE-CORRUPT',0) end
    return data
  end
  if M.valid(raw) then return raw end
  error('TELEGRAM-STATE-CORRUPT',0)
end

local function read_json(d,path,default)
  if d.is_link(path) then error('symlink storage refused',0) end
  local text=d.read(path)
  if text==nil then return default end
  return canon.decode(text)
end

function M.load_state(d)
  local found=false
  for index,name in ipairs({'telegram-state.json','telegram-state.backup.json'}) do
    local ok,data=pcall(function()
      local raw=read_json(d,d.persist..'/'..name,nil)
      if raw==nil then return nil end
      found=true
      return M.unwrap(raw)
    end)
    if ok and data~=nil then return data,index>1 and 'TELEGRAM-STATE-RECOVERED' or nil end
    if not ok then found=true end
  end
  if found then return canon.object(),'TELEGRAM-STATE-CORRUPT' end
  return canon.object(),nil
end

function M.save_state(d,data)
  if not M.valid(data) then error('TELEGRAM-STATE-CORRUPT',0) end
  local path=d.persist..'/telegram-state.json'
  pcall(function()
    local old=read_json(d,path,nil)
    if old~=nil then M.unwrap(old);d.write(d.persist..'/telegram-state.backup.json',canon.encode(old)) end
  end)
  d.write(path,canon.encode(canon.object({schema=1,data=data,sha256=canon.digest(data)})))
end

------------------------------------------------------------------------------------------------------
-- deliver(status, saved, now) -> public, state, sent
------------------------------------------------------------------------------------------------------
local TOKEN='^[0-9]+:[A-Za-z0-9_-]+$'
local function chat_ok(chat)
  if type(chat)~='string' then return false end
  if string.find(chat,'^%-?%d+$') then local digits=#string.gsub(chat,'^%-','');return digits>=1 and digits<=20 end
  return #chat>=6 and #chat<=33 and string.find(chat,'^@[A-Za-z][A-Za-z0-9_]+$')~=nil
end
M.chat_ok=chat_ok
local function token_ok(token) return type(token)=='string' and string.find(token,TOKEN)~=nil end
M.token_ok=token_ok
local function copy(t) local out=canon.object();for k,v in pairs(t) do out[k]=v end;return out end
local function with(t,extra) local out=copy(t);for k,v in pairs(extra) do out[k]=v end;return out end

local function sort_uncertain(uncertain)
  local rows={}
  for k,v in pairs(uncertain) do rows[#rows+1]={k,v} end
  table.sort(rows,function(a,b) if fnum(a[2])~=fnum(b[2]) then return fnum(a[2])<fnum(b[2]) end;return a[1]<b[1] end)
  local out=canon.object()
  for i=math.max(1,#rows-15),#rows do out[rows[i][1]]=rows[i][2] end
  return out
end

-- A long VENDOR-WORKER-BUSY (pair.busy_fields) is told at once, apart from the schedule: no report is moved, the sender state
-- and flash are not touched. RAM key: one notice per cause and pid until the state ends; a failed send is tried again after
-- the usual backoff. The router needs its own way to Telegram: with no route there is no notice, the status still shows it.
-- The text says what was observed, not that GL is idle. Twin: telegram_report.vendor_notice.
M.NOTICE_FILE='telegram-vendor-notice.json'
M.NOTICE_MAX_AGE=60
M.NOTICE_TEXT={
  ['VENDOR-BUSY-RTP-LOCK-DEAD']='The GL.iNet rtp2 lock file names a process that is no longer running. This does not prove GL.iNet has finished: a killed rtp2 can leave its child commands running. A router reboot clears the file.',
  ['VENDOR-BUSY-RTP-LOCK-LIVE']='An rtp2 process named in the GL.iNet lock file is running.',
  ['VENDOR-BUSY-TUNNEL-SWITCH']='A GL.iNet tunnel-switch lock file is present.',
  ['VENDOR-BUSY-WORKERS']='No GL.iNet lock file is visible, but GL.iNet workers or service queues are running.',
  ['VENDOR-BUSY-UNIDENTIFIED']='The router reports GL.iNet busy and the cause could not be identified. A missing file does not prove GL.iNet is idle.'}
function M.vendor_notice_key(native,now)
  if not is_dict(native) or native.state~='BLOCKED' or not M.NOTICE_TEXT[native.reason] then return nil end
  local stamp=num(native.time)
  if not stamp or now-stamp>M.NOTICE_MAX_AGE then return nil end
  return native.reason..':'..(num(native.vendor_lock_pid) and string.format('%d',num(native.vendor_lock_pid)) or '0')
end
function M.vendor_notice_text(native)
  local pid=num(native.vendor_lock_pid)
  local workers=num(native.vendor_workers)
  return 'HomenSAI Auto VPN notice: '..code_line(native.reason,'en')..'\nObserved: Auto has been blocked by '..code_line('VENDOR-WORKER-BUSY','en')..' for '..
    string.format('%d',num(native.busy_seconds) or 0)..' s. '..M.NOTICE_TEXT[native.reason]..
    (pid and ('\nLock pid: '..string.format('%d',pid)) or '')..'\nVendor workers seen: '..(workers and string.format('%d',workers) or 'not read')..
    '\nAuto stays blocked and makes no switch attempt. It does not remove any lock.'
end
-- vendor_notice(d, config, status, state, now) -> state
function M.vendor_notice(d,config,status,state,now)
  local native=get(status,'native_failover')
  local path=d.runtime..'/'..M.NOTICE_FILE
  local key=M.vendor_notice_key(native,now)
  local okr,seen=pcall(read_json,d,path,canon.object())
  local known=okr and is_dict(seen) and seen.key or nil
  if key==nil then
    if known~=nil then pcall(d.remove,path) end
    return state
  end
  if known==key then return state end
  d.lock(function()
    local oks,err=pcall(d.send,config,M.limited_text(M.vendor_notice_text(native)))
    if oks then
      d.write(path,canon.encode(canon.object({key=key})))
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- R3 (2.1.0-alpha12): a long WRITER-UNRESOLVED (status.writer_alarm, writer_alarm.lua) is told once per recorded writer
-- (key: the record time), gated like the VENDOR-BUSY notice. Twin: telegram_report.writer_notice (same text and key).
M.WRITER_NOTICE_FILE='telegram-writer-notice.json'
function M.writer_notice_key(alarm)
  if not is_dict(alarm) or alarm.code~='WRITER-UNRESOLVED-ALARM' then return nil end
  local since=num(alarm.since)
  if finite(since) then return 'WRITER:'..string.format('%d',trunc(since)) end
  return 'WRITER:damaged'
end
function M.writer_notice_text(alarm)
  local command=alarm.command
  if type(command)~='string' or #command>32 or not string.find(command,'^[A-Za-z0-9_.%-]+$') then command='unknown' end
  local age=num(alarm.age)
  local seconds=(age and age%1==0) and string.format('%d',age) or '?'
  local damaged=alarm.damaged==true
  return 'HomenSAI Auto VPN notice: '..code_line('WRITER-UNRESOLVED-ALARM','en')..'\n'..
    'A policy writer ('..command..') has not confirmed its end for '..seconds..' s. '..
    (damaged and 'Its ownership record cannot be read back. ' or '')..
    'Recovery waits and changes nothing. What to do: reboot the router, or on the Overview check that no uci or rtp2 command runs and press "Clear the stuck writer record".\n'..
    code_line('WRITER-UNRESOLVED-ALARM','ru')..'\n'..
    'Программа записи политики ('..command..') не подтвердила завершение уже '..seconds..' с. '..
    (damaged and 'Её запись владения не читается. ' or '')..
    'Восстановление ждёт и ничего не меняет. Что сделать: перезагрузите роутер или на «Обзоре» убедитесь, что не идёт команда uci или rtp2, и нажмите «Снять зависшую запись».'
end
-- writer_notice(d, config, status, state, now) -> state
function M.writer_notice(d,config,status,state,now)
  local alarm=get(status,'writer_alarm')
  local path=d.runtime..'/'..M.WRITER_NOTICE_FILE
  local key=M.writer_notice_key(alarm)
  local okr,seen=pcall(read_json,d,path,canon.object())
  local known=okr and is_dict(seen) and seen.key or nil
  if key==nil then
    if known~=nil then pcall(d.remove,path) end
    return state
  end
  if known==key then return state end
  d.lock(function()
    local oks,err=pcall(d.send,config,M.limited_text(M.writer_notice_text(alarm)))
    if oks then
      d.write(path,canon.encode(canon.object({key=key})))
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- ROADMAP 21 (owner decision 09.11.2026): the boot resume gave up after 1 hour -> ONE notice per give-up episode.
-- boot_resume only RECORDS: RAM boot-resume.json {state='FAILED',trigger='boot',code=,notice=<hex32 episode id>}; the id lives
-- for the whole episode (the slow 10-min retries re-publish it) and is gone after RUNNING / RESUMED / SKIPPED (owner Stop).
-- Told-ness is a RAM file {key=id} written (atomically) after a confirmed send and removed when the row has no id; RAM like
-- the boot-resume row itself, so a power cut starts a new hour, a new episode and a new notice (no flash writes). A send that
-- succeeded but whose key was not written is told again on the next round (at-least-once, never lost). The owner's Stop
-- wins: boot_resume.wanted is read again right before the send. The sender never touches the resume: no Start, no terms.
-- ORDER (super-tester gap 2, 10.11.2026), the points a process can be killed at, in this order:
--   1 boot_resume.give_up makes the id    2 the row with the notice id is written   3 this sender reads the row
--   4 boot_resume.wanted (the owner's Stop) is checked, inside the lock    5 d.send transmits    6 the told key is written.
-- The told key is written ONLY AFTER a confirmed send (5 before 6) = AT-LEAST-ONCE: a kill before 5 sends it on the next round;
-- a kill between 5 and 6 (the message left, the key was not written) sends it a second time, at most once more, never lost;
-- a kill after 6 sends nothing more. Both files are RAM: a power cut starts a new hour and a new episode (new id, one new
-- notice), so a power cut right after a send can show the owner the message twice (once per episode). The Stop is checked
-- at 4, right before the send: nothing is transmitted after the owner's Stop was recorded.
-- Tests: tests/lua/test_boot_notice.lua 'kill at each point'; Python twin tests/test_boot_notice.py Kill.
-- Text: the UI language (appearance_language en|ru), unknown or unset: EN, a blank line, RU; only the validated code word.
-- Twin: telegram_report.boot_notice (same file, same text).
M.BOOT_NOTICE_FILE='telegram-boot-notice.json'
M.BOOT_STATE='boot-resume.json'
M.BOOT_TEXT={
  en={'HomenSAI Auto VPN: Auto did not resume','The router restarted and Auto did not come back within 1 hour. Last code: ',
      'The router keeps trying every 10 minutes; the working tunnels stay up. This notice is sent once.',
      'What to do: open the Auto page and Help for the code, then press Start when you want Auto on.'},
  ru={'HomenSAI Auto VPN: Auto не вернулся','Роутер перезагрузился, и Auto не вернулся за 1 час. Последний код: ',
      'Роутер продолжает пробовать каждые 10 минут; работающие туннели остаются поднятыми. Это уведомление отправляется один раз.',
      'Что сделать: откройте страницу Auto и Справку по этому коду, затем нажмите «Старт», когда Auto нужен.'}}
local function hex32(v) return type(v)=='string' and #v==32 and string.find(v,'^[0-9a-f]+$')~=nil end
function M.boot_notice_key(row)
  if not is_dict(row) or row.state~='FAILED' or row.trigger~='boot' or not hex32(row.notice) or not codeword(row.code) then return nil end
  return row.notice
end
function M.boot_notice_text(code,lang)
  local function block(l) local t=M.BOOT_TEXT[l];return table.concat({t[1],t[2]..code_line(code,l),t[3],t[4]},'\n') end
  if lang=='en' then return block('en') end
  if lang=='ru' then return block('ru') end
  return block('en')..'\n\n'..block('ru')
end
-- boot_notice(d, config, state, now) -> state
function M.boot_notice(d,config,state,now)
  local path=d.runtime..'/'..M.BOOT_NOTICE_FILE
  local okr,row=pcall(read_json,d,d.runtime..'/'..M.BOOT_STATE,nil)
  if not okr then return state end  -- unreadable: decide nothing
  local oks,seen=pcall(read_json,d,path,canon.object())
  local known=oks and is_dict(seen) and seen.key or nil
  if not (is_dict(row) and hex32(row.notice)) then  -- no episode (reset, Stop, a new boot): forget the told key
    if known~=nil then pcall(d.remove,path) end
    return state
  end
  local key=M.boot_notice_key(row)
  if key==nil or known==key then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  local text=M.limited_text(M.boot_notice_text(row.code,okl and lang or nil))
  d.lock(function()
    -- the owner's Stop (a newer latch), a missing or a damaged marker: nothing is sent
    local wok,wanted=pcall(require('boot_resume').wanted,d.read,d.persist)
    if not wok or not wanted then return end
    local sent,err=pcall(d.send,config,text)
    if sent then
      pcall(d.write,path,canon.encode(canon.object({key=key})))
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- alpha12-8 fast boot (owner decision 11.11.2026): ONE message per boot that followed a POWER CUT, when the first carrier was proven.
-- The fast-boot code writes RAM boot-carry.json {profile,name,primary,uptime_proven,boot_id}; the cause comes from boot_cause
-- (RAM boot-kind.json, the first start of the boot wins). Missing / corrupt marker or a cause other than power-cut = not yet.
-- Told-ness = state.boot_carry_id (the sender ledger) saved AT ONCE after a confirmed send; inside the control lock the
-- persisted ledger is read again, so a second notifier run never repeats it. ORDER: confirmed send -> ledger write =
-- AT-LEAST-ONCE (a kill between them repeats it once, never loses it). Only through d.send (VPN binding; no tunnel =
-- TELEGRAM-VPN-WAIT). The later return to the primary is NOT reported. Twin: telegram_report.boot_carry_notice.
M.BOOT_CARRY_FILE='boot-carry.json'
M.BOOT_CARRY_MAX_UPTIME=86400
M.BOOT_CARRY_TEXT={
  en={'HomenSAI Auto VPN: internet is back after a power cut',
      'Time from power-on to internet through a VPN: %d s',
      'Carrier channel (primary): %s','Carrier channel (not the primary): %s',
      'A later return to the primary channel is not reported. This notice is sent once per boot.'},
  ru={'HomenSAI Auto VPN: интернет восстановлен после отключения питания',
      'Время от включения питания до интернета через VPN: %d с',
      'Канал-носитель (основной): %s','Канал-носитель (не основной): %s',
      'Последующий возврат на основной канал не сообщается. Это уведомление отправляется один раз за загрузку.'}}
local function carry_id(v) return type(v)=='string' and #v>=1 and #v<=64 and string.find(v,'^[A-Za-z0-9_.:-]+$')~=nil end
local function carry_name(v)
  if type(v)~='string' then return nil end
  local cleaned=(string.gsub(v,'[%z\1-\31\127]',' '))
  cleaned=string.match(cleaned,'^ *(.-) *$')
  if cleaned==nil or cleaned=='' then return nil end
  return M.head(cleaned,64)
end
function M.boot_carry_marker(d)
  local ok,row=pcall(read_json,d,d.runtime..'/'..M.BOOT_CARRY_FILE,nil)
  if not ok or not is_dict(row) then return nil end
  local profile=row.profile
  if not (carry_id(profile) or (type(profile)=='number' and profile%1==0)) then return nil end
  local name=carry_name(row.name)
  if name==nil or type(row.primary)~='boolean' or not carry_id(row.boot_id) then return nil end
  local raw=row.uptime_proven
  if not (type(raw)=='number' or canon.is_float(raw)) then return nil end
  local up=num(raw)
  if up==nil or not (up>=0 and up<=M.BOOT_CARRY_MAX_UPTIME) then return nil end
  return {name=name,primary=row.primary,uptime=up,boot_id=row.boot_id,profile=profile}
end
-- the carrier by the server display standard (owner 12.11.2026), per language, from the RAM server_pick block; nil when
-- the profile is no pair profile id (the marker name as before). Never raises. Python: telegram_report.boot_carry_lines.
function M.boot_carry_lines(d,marker)
  local ok,lines=pcall(function()
    local sp=require('server_place')
    local okp,pick=pcall(read_json,d,d.runtime..'/server-pick.json',nil)
    if not okp then pick=nil end
    local places=sp.places()
    return {en=sp.id_line(places,pick,marker.profile,'en',true),ru=sp.id_line(places,pick,marker.profile,'ru',true)}
  end)
  if ok and type(lines)=='table' and lines.en~='' and lines.ru~='' then return lines end
  return nil
end
-- a12-54 E1: the boot-online line with its code; twin of telegram_report.online_text.
function M.online_text(seconds,lang)
  local bt=require('boot_timeline')
  local function block(l) return string.format(bt.ONLINE_TEXT[l],seconds)..'\n'..(l=='ru' and 'Код: ' or 'Code: ')..code_line('TELEGRAM-BOOT-ONLINE',l) end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
function M.boot_carry_text(marker,lang)
  local seconds=math.floor(marker.uptime+0.5)
  local function block(t,l)
    local name=(type(marker.lines)=='table' and marker.lines[l]) or marker.name
    return table.concat({t[1],(l=='ru' and 'Код: ' or 'Code: ')..code_line('TELEGRAM-BOOT-CARRY',l),string.format(t[2],seconds),string.format(marker.primary and t[3] or t[4],name),t[5]},'\n')
  end
  if lang=='en' then return block(M.BOOT_CARRY_TEXT.en,'en') end
  if lang=='ru' then return block(M.BOOT_CARRY_TEXT.ru,'ru') end
  return block(M.BOOT_CARRY_TEXT.en,'en')..'\n\n'..block(M.BOOT_CARRY_TEXT.ru,'ru')
end

-- a12-18 part A: ONE Telegram message per NEW lanes completeness finding (status.lanes.audit); state.lane_audit_told keeps the
-- told keys that still exist; one message per round, saved at once after a confirmed send. Twin: telegram_report.lane_audit_notice.
M.LANE_AUDIT_TOLD_MAX=64
function M.lane_audit_notice(d,config,state,now)
  local la=require('lane_audit')
  local lanes=type(d.status)=='table' and d.status.lanes or nil
  local audit=is_dict(lanes) and lanes.audit or nil
  if not canon.is_array(audit) then return state end
  local told={}
  if canon.is_array(state.lane_audit_told) then for _,k in ipairs(state.lane_audit_told) do if type(k)=='string' then told[#told+1]=k end end end
  local new,keys=la.news(audit,canon.array(told))
  local current={};for _,k in ipairs(keys) do current[k]=true end
  local kept=canon.array({})
  for _,k in ipairs(told) do if current[k] and #kept<M.LANE_AUDIT_TOLD_MAX then kept[#kept+1]=k end end
  local function plus(key)
    local out=canon.array({})
    for _,k in ipairs(kept) do out[#out+1]=k end
    out[#out+1]=key
    while #out>M.LANE_AUDIT_TOLD_MAX do table.remove(out,1) end
    return out
  end
  if #new==0 then
    if #kept~=#told then return with(state,{lane_audit_told=kept}) end
    return state
  end
  local finding=new[1];local key=la.key(finding)
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  local text=M.limited_text(la.telegram_text(finding,okl and lang or nil))
  d.lock(function()
    local fresh=M.load_state(d)  -- a second runner may have told it while this one waited
    if is_dict(fresh) and canon.is_array(fresh.lane_audit_told) and fresh.config_fingerprint==state.config_fingerprint then
      for _,k in ipairs(fresh.lane_audit_told) do if k==key then state=with(state,{lane_audit_told=plus(key)});return end end
    end
    local sent,err=pcall(d.send,config,text)
    if sent then
      state=with(state,{lane_audit_told=plus(key),last_code='TELEGRAM-DELIVERED'})
      pcall(M.save_state,d,state)  -- at once: a kill later in the round must not repeat the message
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- a12-18 part D: ONE short message per boot «internet for the devices N s after power-on» once the boot timeline is frozen
-- (uptime >= 900 s); not when the power-cut carry notice of this boot was told. Twin: telegram_report.boot_online_notice.
M.BOOT_ONLINE_AFTER=900
function M.boot_online_notice(d,config,state,now)
  local okr,R=pcall(require,'boot_timeline_rpc')
  if not okr then return state end
  local okio,io_=pcall(function() return d.boot_io or R.router_io() end)
  if not okio or type(io_)~='table' then return state end
  local okb,boot_id=pcall(io_.read,'/proc/sys/kernel/random/boot_id')
  boot_id=okb and type(boot_id)=='string' and string.match(boot_id,'^%s*(.-)%s*$') or ''
  if #boot_id<1 or #boot_id>64 or not string.find(boot_id,'^[A-Za-z0-9_.:-]+$') or boot_id==state.boot_online_id or boot_id==state.boot_carry_id then return state end
  local oku,up=pcall(io_.read,'/proc/uptime')
  up=oku and R.uptime_of(up) or nil
  if up==nil or up<M.BOOT_ONLINE_AFTER then return state end
  local bt=require('boot_timeline')
  -- CI 12.11.2026: the Telegram round runs no command: only the frozen cached timeline of this boot (Python twin the same)
  local okc,cache=pcall(function() return R.cache_load(io_.read(io_.runtime..'/'..R.CACHE)) end)
  if not okc or type(cache)~='table' or cache.frozen~=true then return state end
  local seconds=bt.devices_online(cache.rows)
  if seconds==nil then return with(state,{boot_online_id=boot_id}) end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  local text=M.limited_text(M.online_text(seconds,okl and lang or nil))
  d.lock(function()
    local fresh=M.load_state(d)
    if is_dict(fresh) and fresh.boot_online_id==boot_id and fresh.config_fingerprint==state.config_fingerprint then state=with(state,{boot_online_id=boot_id});return end
    local sent,err=pcall(d.send,config,text)
    if sent then
      state=with(state,{boot_online_id=boot_id,last_code='TELEGRAM-DELIVERED'})
      pcall(M.save_state,d,state)
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- a12-59 (owner 19.11.2026): the notices of wg_endpoint_fix (pool address with one server's key found / corrected / not proven / rolled
-- back), ONE message per round, marked sent in that module's RAM ring after a confirmed send. Twin: telegram_report.wg_endpoint_notice.
-- a12-103: the text follows the mode; in a transition nothing is sent (FW3-TUNNEL-ZONE-MISSING dropped, the others wait). Twin: the same.
function M.wg_endpoint_notice(d,config,state,now,facts)
  local wef=require('wg_endpoint_fix')
  local index,item=wef.pending_notice()
  if index==nil then return state end
  local mode=M.mode_class_of(facts)
  if mode=='transition' then
    if item.code=='FW3-TUNNEL-ZONE-MISSING' then pcall(wef.mark_sent,index,item) end
    return state
  end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  if not okl or (lang~='en' and lang~='ru') then lang=nil end
  local okc,errdb=pcall(require,'errdb')
  local text=wef.telegram_text(item,lang,okc and errdb.code_line or nil,mode)
  if not text then return state end
  d.lock(function()
    local sent,err=pcall(d.send,config,M.limited_text(text))
    if sent then
      pcall(wef.mark_sent,index,item)
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- a12-19 free route: ONE Telegram message per lane country change (status.lanes.apply DONE with country_change); ledger
-- state.lane_country_told '<lane>:<time>'. Twin: telegram_report.lane_country_notice.
function M.lane_country_notice(d,config,state,now)
  local lanes=type(d.status)=='table' and d.status.lanes or nil
  local apply=is_dict(lanes) and lanes.apply or nil
  if not is_dict(apply) or apply.phase~='DONE' or not is_dict(apply.country_change) then return state end
  local lane,stamp=apply.lane_id,((type(apply.time)=='number' or canon.is_float(apply.time)) and num(apply.time) or nil)
  if type(lane)~='number' or lane~=math.floor(lane) or stamp==nil or stamp<0 or stamp>=1e12 then return state end
  local key=string.format('%d:%d',lane,math.floor(stamp))
  if state.lane_country_told==key then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  local line=type(apply.server_line)=='string' and apply.server_line or ''
  local purpose=type(apply.purpose)=='string' and apply.purpose or ''  -- the wizard's lane name (owner 12.11.2026)
  local text=M.limited_text(require('lane_free').telegram_text(lane,purpose,apply.country_change,line,okl and lang or nil))
  d.lock(function()
    local fresh=M.load_state(d)
    if is_dict(fresh) and fresh.lane_country_told==key and fresh.config_fingerprint==state.config_fingerprint then state=with(state,{lane_country_told=key});return end
    local sent,err=pcall(d.send,config,text)
    if sent then
      state=with(state,{lane_country_told=key,last_code='TELEGRAM-DELIVERED'})
      pcall(M.save_state,d,state)
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end
-- a12-66 (owner 21.11.2026 «мёртвые серверы … и коды ошибок»): ONE message per dead server, at most once a day per server
-- (server_health.notice on status.server_health; the stamp `notified` lives in server-health.json and is written only after a
-- confirmed send; the file is re-read before the send, the page view may be one pass old). Every line: code + numeric code +
-- decoding. Twin: telegram_report.dead_server_notice.
function M.dead_server_notice(d,config,state,now)
  local H=require('server_health')
  local view=type(d.status)=='table' and d.status.server_health or nil
  local t,item=H.notice(view,now)
  if t==nil then return state end
  local io_={runtime=d.runtime,persist=d.persist,read=function(path) return d.read(path) end,write=function(path,text) d.write(path,text);return true end}
  if not H.still_due(io_,t.tunnel_id,item.profile,now) then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  if not okl or (lang~='en' and lang~='ru') then lang=nil end
  local text=M.limited_text(H.telegram_text(t,item,lang))
  d.lock(function()
    local sent,err=pcall(d.send,config,text)
    if sent then
      pcall(H.mark_notified,io_,t.tunnel_id,item.profile,now)
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end
-- a12-70 (telegram_report.account_notice: the meaning): ONE message per ACCOUNT-SESSION-LIMIT-SUSPECTED, marker = its 'since' in RAM
M.ACCOUNT_MARK='account-notified'
function M.account_notice(d,config,state,now)
  local picked=type(d.status)=='table' and d.status.server_pick or nil
  local limit=type(picked)=='table' and picked.account_limit or nil
  local since=type(limit)=='table' and num(limit.since) or nil
  if since==nil then return state end
  local mark=d.runtime..'/'..M.ACCOUNT_MARK
  local okm,old=pcall(d.read,mark)
  if okm and type(old)=='string' and old:match('^%s*(%d+)')==string.format('%d',math.floor(since)) then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  if not okl or (lang~='en' and lang~='ru') then lang=nil end
  local okc,errdb=pcall(require,'errdb')
  local text=M.limited_text(require('server_pick').account_text(limit,picked.accounts,lang,okc and errdb.code_line or nil))
  d.lock(function()
    local sent,err=pcall(d.send,config,text)
    if sent then
      pcall(d.write,mark,string.format('%d\n',math.floor(since)))
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end
-- a12-70/-71 (telegram_report.ext_notice: the meaning): ONE message per active finding of status.external_causes, at most once a
-- day per pattern (stamps in RAM EXT_MARK, written after a confirmed send); code + numeric code + decoding (ext_detect.telegram_text)
M.EXT_MARK='ext-notified.json'
function M.ext_notice(d,config,state,now)
  local block=type(d.status)=='table' and d.status.external_causes or nil
  if not is_dict(block) then return state end
  local X=require('ext_detect')
  local mark=d.runtime..'/'..M.EXT_MARK
  local function due()
    local okm,old=pcall(d.read,mark)
    local okd,stamps=pcall(canon.decode,okm and type(old)=='string' and old or '{}')
    if not okd or not is_dict(stamps) then stamps=canon.object({}) end
    local clean={};for k,v in pairs(stamps) do if type(k)=='string' and type(v)=='number' then clean[k]=v end end
    for _,f in ipairs(canon.is_array(block.active) and block.active or {}) do
      if is_dict(f) and type(f.pattern)=='string' and X.notice_due({notified=clean},f,now) then return clean,f end
    end
    return clean,nil
  end
  -- Nano a17bf2d4 #2: no stamp read outside the lock; the cheap pre-check looks only at status (any active pattern at all)
  local any=false
  for _,f in ipairs(canon.is_array(block.active) and block.active or {}) do
    if is_dict(f) and type(f.pattern)=='string' then any=true;break end
  end
  if not any then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  if not okl or (lang~='en' and lang~='ru') then lang=nil end
  d.lock(function()
    local clean,found=due()  -- Nano 06bfd8c3 X1 + a17bf2d4 #2: the stamps are read only here, under the lock
    if found==nil then return end
    local text=M.limited_text(X.telegram_text(found,lang))
    local sent,err=pcall(d.send,config,text)
    if sent then
      local out=canon.object({});for k,v in pairs(clean) do out[k]=v end;out[found.pattern]=math.floor(now)
      pcall(d.write,mark,canon.encode(out))
      state=with(state,{last_code='TELEGRAM-DELIVERED'})
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end
-- own VPN module (stage Б part 5, coordinator 22.11): the key events of «Own VPN» («Свой VPN») from its RAM ring
-- <ram>/notices.json (the module writes it, at most one per kind per hour; this side only reads), ONE message per round, ledger
-- state.ownvpn_told '<t>:<n>'. Twin: telegram_report.ownvpn_pending / ownvpn_text / ownvpn_notice.
M.OWNVPN_NOTICES='/var/run/homensai-ov/notices.json'
M.OWNVPN_MAX_AGE=21600
M.OWNVPN_TEXT={
  ["fw-changed"]={"The router firmware was updated and the new firmware is in the compatibility list of this HomenS.AI version: «Own VPN» works as usual. When «Own VPN» was on before the upgrade, control went back to GL before the flash - turn it on again on the page when you want.",
    "Прошивка роутера обновлена, и новая прошивка есть в списке совместимости этой версии HomenS.AI: «Свой VPN» работает как обычно. Если «Свой VPN» был включён до обновления, управление перед перепрошивкой вернулось GL - включите его снова на странице, когда захотите."},  -- a12-108 fw
  ["fw-incompatible"]={"This router firmware is not verified for this HomenS.AI version (%(reason)s): «Own VPN» does not work on it and stays off; GL runs VPN with its own settings and its own Kill Switch, nothing goes directly past the VPN, the enable is refused. What to do: install a HomenS.AI version whose list has this firmware, or go back to the previous GL firmware keeping the settings; then press «Check again» on the page.",
    "Эта прошивка роутера не проверена для этой версии HomenS.AI (%(reason)s): «Свой VPN» на ней не работает и остаётся выключенным; VPN ведёт GL своими настройками и своим Kill Switch, напрямую мимо VPN ничего не идёт, включение отклоняется. Что делать: установить версию HomenS.AI, в списке которой есть эта прошивка, или вернуть прежнюю прошивку GL с сохранением настроек; затем нажать «Проверить снова» на странице."},  -- a12-108 fw
  ["fw-upgrade"]={"The router firmware was upgraded. Before the flash: %(reason)s. A firmware upgrade removes the HomenS.AI program (its settings stay on the router); this message comes from the package installed again.",
    "Прошивка роутера обновлена. Перед перепрошивкой: %(reason)s. Обновление прошивки удаляет программу HomenS.AI (её настройки остаются на роутере); это сообщение - от снова установленного пакета."},  -- a12-108 fw
  ['enabled']={'«Own VPN» is ON: the GL VPN client is off by its own settings, the module runs the tunnels. «Give control back to GL» is on the page.',
    '«Свой VPN» включён: VPN-клиент GL выключен его же настройками, туннелями управляет модуль. «Вернуть управление GL» — на странице.'},
  ['gl-returned']={'Control of VPN is back with GL (the owner\'s command). The GL VPN client runs with its own settings again.',
    'Управление VPN возвращено GL (команда владельца). VPN-клиент GL снова работает со своими настройками.'},
  ['auto-return']={'The module handed VPN back to GL by itself after a failure (reason: %(reason)s). GL runs VPN as before; turn «Own VPN» on again on the page after a check.',
    'Модуль сам вернул управление VPN GL после сбоя (причина: %(reason)s). VPN снова ведёт GL; включить «Свой VPN» снова — на странице, после проверки.'},
  ['account-suspect']={'Even the last working VPN server is silent. If the router is not being checked right now: the VPN account, the key or the WAN is the likely cause, not the servers. Check the subscription and the keys with the provider.',  -- a12-100 (see py)
    'Молчит и последний рабочий VPN-сервер. Если сейчас не идёт проверка роутера: вероятно, причина в аккаунте VPN, ключе или WAN, а не в серверах. Проверьте подписку и ключи у провайдера.'},
  ['hold-wait']={'Holding the country (%(reason)s): no VPN server of the held country answers in this line. Its traffic waits without internet - the Kill Switch holds it, never outside the VPN, never through another country - and the servers of that country are tried again calmly. Leaving to other countries only if «after N minutes allow leaving per the list» is on.',
    'Держим страну (%(reason)s): ни один VPN-сервер этой страны в линии не отвечает. Трафик линии ждёт без интернета — Kill Switch держит его, мимо VPN и через другую страну он не идёт, — а серверы страны пробуются снова, спокойно. Уход в другие страны — только если включено «через N минут разрешить уход по списку».'},
  ['hold-left']={'Held country (%(reason)s): after the set minutes of waiting the line left to other countries in the order of its list, per the owner setting. It comes back when a server of the held country answers.',
    'Держим страну (%(reason)s): после заданных минут ожидания линия ушла в другие страны по порядку своего списка — по настройке владельца. Вернётся, когда ответит сервер своей страны.'},
  ['hold-back']={'Back in the held country (%(reason)s): a server of the held country carries the line again.',
    'Снова в своей стране (%(reason)s): линию опять везёт сервер своей страны.'},
  ['needs-owner']={'The automatic return of VPN to GL did not run: no copy of the GL settings reads. The module keeps the Kill Switch and goes on steering the tunnels; for the emergency return press «Give control back to GL» on the page.',
    'Автоматический возврат VPN в GL не выполнен: ни одна копия настроек GL не читается. Модуль держит Kill Switch и продолжает вести туннели; для аварийного возврата нажмите «Вернуть управление GL» на странице.'},
  ['gl-hold']={'VPN is handed back to GL (reason: %(reason)s), but the module keeps its network block until GL\'s own VPN is confirmed (setting «Hold the block until GL\'s VPN»): until then the network has no internet, nothing goes out directly. If GL\'s VPN does not come up, check the GL VPN page or press «Remove the block» on the page.',
    'VPN возвращён GL (причина: %(reason)s), но блокировка сети модуля остаётся до подтверждения собственного VPN GL (настройка «Держать блокировку до VPN GL»): до тех пор у сети нет интернета, напрямую ничего не идёт. Если VPN GL не поднимается — проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'},
  ['all-dead']={'What is happening:\n• If the other protocol answers, the pair moves to it by itself.\n• If nobody answers, there is no internet: the Kill Switch holds the network (nothing goes around the VPN) and the module keeps trying the servers by itself.\nThis message is late: Telegram works only through the VPN and waited until a server answered again.',
    'Что происходит:\n• Если отвечает другой протокол — пара сама перейдёт на него.\n• Если не отвечает никто — интернета нет: Kill Switch держит сеть (мимо VPN ничего не идёт), а модуль сам продолжает перебор серверов.\nСообщение пришло с задержкой: Telegram работает только через VPN и дождался, пока сервер снова ответит.'},
  ['all-dead-end']={'A VPN server answers again: the tunnel carries the traffic, the network has internet through the VPN again.',
    'VPN-сервер снова отвечает: туннель везёт трафик, у сети снова есть интернет через VPN.'},
  ['return-failed']={'The automatic return of VPN to GL did not finish (reason: %(reason)s): GL did not confirm its VPN route in time, the module took the tunnels back and keeps the Kill Switch. After three failed returns in a row the automatic returns pause for 30 minutes. To hand VPN to GL now press «Give control back to GL» on the page.',
    'Автоматический возврат VPN в GL не завершился (причина: %(reason)s): GL не подтвердил маршрут своего VPN вовремя, модуль снова ведёт туннели и держит Kill Switch. После трёх неудачных возвратов подряд автоматические возвраты приостанавливаются на 30 минут. Чтобы отдать VPN GL сейчас — «Вернуть управление GL» на странице.'},
  ['crash-loop']={'The «Own VPN» daemon kept crashing right after its start and the system stopped restarting it: the watchdog hands VPN back to GL. If that return does not finish, the watchdog starts the daemon again (at most 3 times per hour) so the tunnels under the Kill Switch are not left without control. Please pass the journal to the developer.',
    'Демон «Свой VPN» падал сразу после запуска, и система перестала его перезапускать: сторож возвращает VPN в GL. Если возврат не завершится, сторож снова запускает демон (не чаще 3 раз в час), чтобы туннели под Kill Switch не остались без управления. Передайте журнал разработчику.'},
  ['rearm']={'The return to GL did not finish and the «Own VPN» daemon was not running: the watchdog started the module service again (start %(reason)s of at most 3 per hour). The Kill Switch stayed in place all the time.',
    'Возврат в GL не завершился, а демон «Свой VPN» не работал: сторож снова запустил службу модуля (запуск %(reason)s, не больше 3 в час). Kill Switch всё это время оставался на месте.'},
  ['flash']={'The walk memory on the router flash is %(reason)s. The work goes on from RAM, nothing is lost now; after a reboot the walk may start anew. If this repeats, check the free space and the flash of the router.',
    'Память перебора на флеше роутера %(reason)s. Работа продолжается из RAM, сейчас ничего не потеряно; после перезагрузки перебор может начаться заново. Если повторяется — проверьте свободное место и флеш роутера.'},
  ['gl-retaken-fail']={'GL took back a part of its VPN machinery (%(reason)s) and the module could not switch it off again; it retries every minute. If you switched VPN on in the GL pages yourself, press «Give control back to GL».',
    'GL вернул себе часть своей VPN-механики (%(reason)s), и модуль не смог снова её выключить; повторяет раз в минуту. Если вы сами включили VPN на страницах GL — нажмите «Вернуть управление GL».'},
  ['safety-stop']={'A safety rule stopped an action (%(reason)s): the network stays protected, nothing goes around the VPN. Details are on the page «Stops».',
    'Правило безопасности остановило действие (%(reason)s): сеть остаётся защищённой, мимо VPN ничего не идёт. Подробности — на странице «Остановки».'},
  ['gl-hold-end']={'The network block of the module is removed (%(reason)s). The return of control to GL is complete.',
    'Блокировка сети модуля снята (%(reason)s). Возврат управления GL завершён.'},
  ['enable-failed']={'Enabling «Own VPN» was cancelled: no WireGuard server of the pair answered, and the pair\'s OpenVPN (when the pair has one) did not connect within the enable window either (what was tried is in the journal, code VPN-OWN-366). VPN stays with GL or is given back to it; nothing went out directly. Press «Enable» again later or check the servers.',  -- a12-98 (see telegram_report); a12-102
    'Включение «Свой VPN» отменено: ни один сервер WireGuard пары не ответил, а OpenVPN пары (если он есть) тоже не подключился за время включения (что пробовалось - в журнале, код VPN-OWN-366). VPN остаётся у GL или возвращён ему; напрямую ничего не выходило. Нажмите «Включить» позже или проверьте серверы.'},
  ['gl-hold-raise']={'The return to GL is waiting: the module\'s network block stays (no direct internet) until GL\'s own VPN answers. The module raises GL\'s VPN again by itself every 2 minutes; there is no time limit. If GL\'s VPN does not come up, check the GL VPN page or press «Remove the block» on the page.',  -- a12-98 G-02 (VPN-OWN-370)
    'Возврат в GL ждёт: блокировка сети модуля остаётся (напрямую в интернет сеть не выходит), пока не ответит собственный VPN GL. Модуль сам снова поднимает VPN GL каждые 2 минуты, ограничения по времени нет. Если VPN GL не поднимается — проверьте страницу VPN в GL или нажмите «Снять блокировку» на странице.'},
  ['boot']={'The internet through «Own VPN» is back after the router boot (the first probe through the carrier of the pair answered).',  -- a12-108 tg (VPN-OWN-491)
    'Интернет через «Свой VPN» после загрузки роутера восстановлен (первая проверка через канал-носитель пары прошла).'},
  ['power-cut']={'A power loss (or a reboot) cut a transition of «Own VPN» (the transition journal on the router flash kept its start); after the power came back the module %(reason)s. The record stays in the transition journal on the page, marked «cut by a power loss».',  -- a12-103 flash (VPN-OWN-380)
    'Отключение питания (или перезагрузка) прервало переход «Свой VPN» (журнал переходов на флеше роутера сохранил его начало); после включения модуль %(reason)s. Запись осталась в журнале переходов на странице с отметкой «прервано отключением питания».'},
  ['flash-ro']={'The router flash became read-only (%(reason)s): the filesystem of the router is damaged. «Own VPN» keeps running from memory and nothing goes direct past the VPN: with the mode on the Kill Switch and the tunnels stay and the servers are still walked; after a power cut during an enable or a return the network waits without internet until the VPN of GL answers, then the module lifts its block in memory if it took nothing of GL (else the block stays until the flash is repaired). Settings cannot be saved, the return of control to GL and the enable are refused until the flash is repaired (code VPN-OWN-389). Repair: reflash the same firmware keeping the settings (no factory reset); the steps are in the error database (VPN-OWN-388).',  -- a12-107 (VPN-OWN-388)
    'Флеш роутера стал доступен только для чтения (%(reason)s): файловая система роутера повреждена. «Свой VPN» продолжает работать из памяти, напрямую мимо VPN ничего не идёт: при включённом режиме Kill Switch и туннели остаются и перебор серверов идёт; после обрыва питания во время включения или возврата сеть ждёт без интернета, пока не ответит VPN GL, затем модуль снимает свою блокировку в памяти, если ничего не забрал у GL (иначе блокировка остаётся до ремонта флеша). Сохранить настройки нельзя, возврат управления GL и включение отклоняются, пока флеш не исправлен (код VPN-OWN-389). Ремонт: перезаписать ту же прошивку с сохранением настроек (без сброса к заводским); шаги - в базе ошибок (VPN-OWN-388).'},
  ['usb-absent']={'The «Logs on a USB stick» of «Own VPN» are switched on, but no USB stick has worked for more than 6 hours (VPN-OWN-409 (005-015-409): the chosen stick is missing, full or failing). The logs are written to the router only, VPN works as usual. Plug a stick in or replace it, or switch «Logs on a USB stick» off; the reason is in the line «Logs» of the settings. This reminder comes at most once a day.',
    '«Журналы на USB-флешку» модуля «Свой VPN» включены, но ни одна флешка не работает уже больше 6 часов (VPN-OWN-409 (005-015-409): выбранной флешки нет, она заполнена или сбоит). Журналы пишутся только в роутер, VPN работает как обычно. Вставьте или замените флешку либо выключите «Журналы на USB-флешку»; причина видна в строке «Журналы» в настройках. Напоминание приходит не чаще раза в сутки.'},
  ['usb-lost']={'The USB stick with the «Own VPN» logs stopped working (%(reason)s). The logs go to the router at once, VPN works as usual. The module checks the stick again by itself (after 15 s, 60 s, then every 5 minutes, and at once when it is plugged in again) and tells when it works again. Check the stick, the USB port and the power.',  -- a12-109 (VPN-OWN-397 / VPN-OWN-494)
    'USB-флешка с журналами «Свой VPN» перестала работать (%(reason)s). Журналы сразу пишутся в роутер, VPN работает как обычно. Модуль сам проверяет флешку снова (через 15 с, 60 с, затем каждые 5 минут и сразу после повторной вставки) и сообщит, когда она снова заработает. Проверьте флешку, USB-порт и питание.'},
  ["flash-wear"]={"The router flash wear reached %(reason)s of its estimated endurance: the most worn block of the flash (the UBI erase counters) against the erase cycles set on the page (30 000 by default, an estimate); UBI spreads the wear over all blocks. The router works as before. Keep the logs on a USB stick (fewer writes to the router) and plan a spare router when it reaches 90 %.",
    "Износ флеш-памяти роутера достиг %(reason)s от оценочного ресурса: самый изношенный блок флеш-памяти (счётчики стираний UBI) против числа циклов стирания из настроек (по умолчанию 30 000, оценка); UBI распределяет износ по всем блокам. Роутер работает как раньше. Держите журналы на USB-флешке (меньше записей в роутер) и подготовьте запасной роутер, когда износ дойдёт до 90 %."},  -- a12-111 wear
  ["provider"]={"The network moved to the reserve VPN provider (%(reason)s). The kill switch was never lifted: nothing went around the VPN. The main provider is tested all the time; the network goes back to it by itself once its server answers steadily (2 minutes by default).",
    "Сеть перешла на резервного VPN-провайдера (%(reason)s). Kill Switch не снимался ни на миг: мимо VPN ничего не шло. Основной провайдер проверяется постоянно; сеть вернётся на него сама, когда его сервер стабильно ответит (по умолчанию 2 минуты)."},  -- a12-111 item 31
  ["provider-bridge"]={"There was no internet for 3 minutes while every server of the main VPN provider was still being tried: the network goes through the kept-up reserve provider for now (the reserve as a bridge). The walk of the main provider goes on behind it; a live server found - the network goes back at once.",
    "Интернета не было 3 минуты, а перебор серверов основного VPN-провайдера ещё шёл: сеть пока идёт через поднятый резервный провайдер (резерв как мост). Перебор основного продолжается за ним; нашёлся живой сервер - сеть сразу вернётся."},  -- a12-111 item 31
  ["provider-return"]={"The network is back on the main VPN provider (%(reason)s). The reserve provider stays up without your traffic, ready again.",
    "Сеть вернулась на основного VPN-провайдера (%(reason)s). Резервный провайдер остаётся поднятым без вашего трафика и снова готов."},  -- a12-111 item 31
  ["provider-flap"]={"The main VPN provider failed again right after the return: the network is on the reserve provider again at once. The next way back waits twice as long for steady answers.",
    "Основной VPN-провайдер снова упал сразу после возврата: сеть сразу снова на резервном провайдере. Следующий возврат ждёт устойчивых ответов вдвое дольше."},  -- a12-111 item 31
  ["provider-dead"]={"Neither the main nor the reserve VPN provider answers: the network waits without internet - never directly, the kill switch holds it. Both are tested all the time; the first one to answer takes the network at once.",
    "Не отвечает ни основной, ни резервный VPN-провайдер: сеть ждёт без интернета - никогда напрямую, её держит Kill Switch. Оба проверяются постоянно; первый ответивший сразу возьмёт сеть."},  -- a12-111 item 31
  ["ovpn-sessions"]={"«Own VPN»: an OpenVPN account needs more simultaneous sessions than allowed (%(reason)s): the pair carries first, the other lines wait without internet (the kill switch). Raise the account's «Simultaneous OpenVPN sessions» on the page «Servers and lines» if the provider plan allows it, or move the line to WireGuard.",
    "«Свой VPN»: аккаунту OpenVPN нужно больше одновременных сессий, чем разрешено (%(reason)s): сначала несёт пара, остальные линии ждут без интернета (Kill Switch). Увеличьте у аккаунта «Одновременных сессий OpenVPN» на странице «Серверы и линии», если тариф поставщика позволяет, или переведите линию на WireGuard."},  -- a12-111 onesession (VPN-OWN-587)
  ["provider-limit"]={"The reserve VPN provider refused the connection: the account's connection limit is reached (it is connected elsewhere, for example from a phone). The reserve's logins pause. Do not use this account on other devices: the reserve needs its one connection.",
    "Резервный VPN-провайдер отказал в подключении: достигнут предел подключений аккаунта (он подключён где-то ещё, например с телефона). Входы резерва на паузе. Не используйте этот аккаунт на других устройствах: резерву нужно его единственное подключение."},  -- a12-111 item 31
  ["provider-off"]={"You switched the reserve VPN provider off while it carried the network: it was released at once. The network is on the main provider, or waits for it without internet (the kill switch).",
    "Вы выключили резервного VPN-провайдера, пока он нёс сеть: он отпущен сразу. Сеть на основном провайдере или ждёт его без интернета (Kill Switch)."},  -- a12-111 item 31
  ["dns-restart"]={"DNS watchdog: the router DNS server (dnsmasq) did not answer for about 1.5 minutes while the VPN worked - the module restarted it. Sites should open again in a few seconds. Nothing to do.",
    "DNS-сторож: DNS-сервер роутера (dnsmasq) не отвечал около 1,5 минуты, хотя VPN работал, - модуль перезапустил его. Сайты должны снова открываться через несколько секунд. Делать ничего не нужно."},  -- a12-111 rc4 DNS watchdog (VPN-OWN-694)
  ["dns-no-help"]={"DNS watchdog: the restart of the router DNS did not help - it still does not answer. It is not restarted again until it answers once. If sites do not open, reboot the router.",
    "DNS-сторож: перезапуск DNS роутера не помог - он по-прежнему не отвечает. Больше он не перезапускается, пока не ответит хотя бы раз. Если сайты не открываются, перезагрузите роутер."},  -- a12-111 rc4 DNS watchdog (VPN-OWN-695)
  ["dns-paused"]={"DNS watchdog paused: the router DNS still does not answer after 3 restarts in an hour; no more restarts this hour. Reboot the router; if it repeats, switch «DNS watchdog» off in the settings and write to support.",
    "DNS-сторож на паузе: DNS роутера не отвечает и после 3 перезапусков за час; в этот час перезапусков больше не будет. Перезагрузите роутер; если повторяется - выключите «DNS-сторож» в настройках и напишите в поддержку."},  -- a12-111 rc4 DNS watchdog (VPN-OWN-696)
  ["autopool"]={"Provider auto-pool: the module refreshed its NordVPN servers of the cities and protocols you use (%(reason)s: added / removed - dead or retired by NordVPN). They are walked after your servers; GL is not changed. Nothing to do.",
    "Автопул провайдера: модуль обновил свои серверы NordVPN для городов и протоколов, которыми вы пользуетесь (%(reason)s: добавлено / убрано - мёртвые или выведенные NordVPN). Они идут в перебор после ваших серверов; GL не меняется. Делать ничего не нужно."},  -- a12-111 nordpool (VPN-OWN-684)
  ["provider-hold"]={"The reserve VPN provider is not used: «hold the country» is on (%(reason)s) and the reserve has no server there. The network waits for a server of that country.",
    "Резервный VPN-провайдер не используется: включено «Держать страну» (%(reason)s), а у резерва там нет сервера. Сеть ждёт сервер этой страны."},  -- a12-111 item 31
  ["flash-bad"]={"The router flash has more bad blocks: UBI took replacement blocks from its reserve. The router works as before; if it repeats, the flash is getting old - keep the logs on a USB stick and plan a spare router.",
    "На флеш-памяти роутера стало больше плохих блоков: UBI взял замену из резерва. Роутер работает как раньше; если это повторяется, флеш-память стареет — держите журналы на USB-флешке и подготовьте запасной роутер."},  -- a12-111 wear
  ['usb-back']={'The USB stick with the «Own VPN» logs works again: the write test passed, the logs go to it again.',  -- a12-109 (VPN-OWN-492)
    'USB-флешка с журналами «Свой VPN» снова работает: проверка записи прошла, журналы снова пишутся на неё.'},
  ['usb-unknown']={"An unknown USB stick is plugged into the router: «Own VPN» does not write its logs to it until you choose on the page «Settings» («Use this stick» or «Do not use»). The logs go to the router meanwhile, VPN works as usual.",  -- 30.11 a12-110 (VPN-OWN-413)
    "В роутер вставлена неизвестная USB-флешка: «Свой VPN» не пишет на неё журналы, пока вы не выберете на странице «Настройки» («Использовать эту флешку» или «Не использовать»). Журналы пока пишутся в роутер, VPN работает как обычно."},
  ['quality']={'The «Own VPN» tunnel %(reason)s is alive, but its quality is bad: the losses or the latency are above the threshold. With the setting «Change the server on bad quality» on, the module walks to another server by the golden rule (never outside the VPN); otherwise it only reports. The details are in the journal.',
    'Туннель «Свой VPN» %(reason)s жив, но качество плохое: потери или задержка выше порога. При включённой настройке «Менять сервер при плохом качестве» модуль переходит на другой сервер по золотому правилу (никогда мимо VPN); иначе только сообщает. Подробности — в журнале.'},  -- a12-110
  ['slow']={'The «Own VPN» tunnel %(reason)s answers the ping, but almost no traffic passes (the speed check through the tunnel, twice in a row). This counts as a server failure: the module moves this tunnel to its next server by the golden rule when one is left to try (never outside the VPN). The details are in the journal.',
    'Туннель «Свой VPN» %(reason)s отвечает на пинг, но трафик почти не идёт (проверка скорости через туннель, дважды подряд). Это засчитано как отказ сервера: модуль переводит туннель на следующий сервер по золотому правилу, если есть ещё не проверенный (никогда мимо VPN). Подробности — в журнале.'},  -- a12-110; critic -110 M-3 (see py)
  ['slow-held']={'The «Own VPN» tunnel %(reason)s answers the ping, but almost no traffic passes (the speed check through the tunnel, twice in a row). The server was NOT changed: the hourly limit of server changes by quality / speed signals is spent (setting «Quality and speed failure signals per hour», VPN-OWN-525). The tunnel keeps carrying; the next check decides again.',
    'Туннель «Свой VPN» %(reason)s отвечает на пинг, но трафик почти не идёт (проверка скорости через туннель, дважды подряд). Сервер НЕ менялся: часовой лимит смен сервера по сигналам качества и скорости исчерпан (настройка «Сигналов отказа по качеству и скорости в час», VPN-OWN-525). Туннель продолжает работать; следующая проверка решит заново.'},  -- critic -110 M-3: the signal was held (see py)
  ['alert-sum']={'The Telegram limit folded %(reason)s «Own VPN» notices of the last hour (setting «Telegram notices per hour»; the safety notices are never held). The journal keeps every event. Codes and counts:',
    'Лимит Telegram свернул %(reason)s уведомлений «Свой VPN» за последний час (настройка «Уведомлений Telegram в час»; уведомления безопасности не задерживаются). Журнал хранит каждое событие. Коды и число повторов:'},  -- a12-110: + quality, slow, alert-sum  -- a12-107 usb (matrix M-001, VPN-OWN-409)
  ["usb-ask"]={"A new or another USB stick is plugged into the router: %(stick)s. «Own VPN» does not write to it until you decide. Use it? REPLY to THIS message (Reply) with your stick PIN (4 digits) to use it, or «no» to refuse it. Only a reply to this message counts, within one hour; every message with a PIN is deleted from the chat. You can also decide on the page «Settings › USB stick».",
    "В роутер вставлена новая или другая USB-флешка: %(stick)s. «Свой VPN» не пишет на неё, пока вы не решите. Использовать её? ОТВЕТЬТЕ на ЭТО сообщение (Ответить) PIN-кодом флешки (4 цифры) - использовать, или «нет» - не использовать. Принимается только ответ на это сообщение, в течение часа; каждое сообщение с PIN-кодом удаляется из чата. Решить можно и на странице «Настройки › Флешка»."},  -- a12-111 stick
  ["usb-answer"]={"Your answer about the USB stick: %(reason)s.",
    "Ваш ответ о USB-флешке: %(reason)s."},  -- a12-111 stick
  ["pin-reset"]={"The one-time code to reset the stick PIN: %(code)s. Type it on the page «Settings › USB stick» together with the new PIN within 15 minutes; it works once. If you did not ask for it, ignore this message: the PIN stays as it is.",
    "Одноразовый код сброса PIN-кода флешки: %(code)s. Введите его на странице «Настройки › Флешка» вместе с новым PIN-кодом в течение 15 минут; код действует один раз. Если вы его не запрашивали - не обращайте внимания: PIN-код не изменится."},  -- a12-111 stick
  ["pin-set"]={"The stick PIN on the router was %(reason)s. If it was not you, set a new PIN on the page «Settings › USB stick» and check who has access to the router page.",
    "PIN-код флешки на роутере %(reason)s. Если это были не вы - задайте новый PIN-код на странице «Настройки › Флешка» и проверьте, у кого есть доступ к странице роутера."},  -- a12-111 stick
  ["pin-locked"]={"Too many wrong stick PINs (%(reason)s): the stick actions are paused for 15 minutes, every next pause twice as long, up to 6 hours. VPN works as usual. If it was not you, check who has access to the router page.",
    "Слишком много неверных PIN-кодов флешки (%(reason)s): действия с флешкой на паузе 15 минут, каждая следующая пауза вдвое дольше, до 6 часов. VPN работает как обычно. Если это были не вы - проверьте, у кого есть доступ к странице роутера."},  -- a12-111 stick
  ["usb-swapped"]={"The USB stick in use was replaced while the router worked: «Own VPN» stopped writing to it at once; the logs go to the router, VPN and the network are not touched. The new stick waits for your decision.",
    "USB-флешку заменили во время работы роутера: «Свой VPN» сразу перестал на неё писать; журналы пишутся в роутер, VPN и сеть не затронуты. Новая флешка ждёт вашего решения."},  -- a12-111 stick
  ["trust-mode"]={"The stick trust mode is now %(reason)s.",
    "Режим доверия к флешкам теперь: %(reason)s."},  -- a12-111 stick
  ["tg-foreign"]={"Someone wrote to your bot from another chat: the message was not taken as a command (the module listens only to your own chat).",
    "Вашему боту написали из чужого чата: сообщение не принято как команда (модуль слушает только ваш чат)."},  -- a12-111 stick
  ["usb-trust-auto"]={"A USB stick with the trust mark of this router was plugged in again and is used (trust mode A).",
    "Снова вставлена USB-флешка с меткой доверия этого роутера - она используется (режим доверия A)."},  -- a12-111 stick
  ['update']={'A new version of HomenS.AI Auto VPN is available: %(version)s (channel: %(reason)s). Nothing is installed by itself: on the page the news line shows «Update to …» - a window with the changes, the SHA-256, the signature state and the link; installing needs your own confirmation.',  -- a12-110 news (VPN-OWN-497)
    'Доступна новая версия HomenS.AI Auto VPN: %(version)s (канал: %(reason)s). Сама ничего не устанавливается: на странице в строке новостей кнопка «Обновить до …» открывает окно с изменениями, SHA-256, состоянием подписи и ссылкой; установка только после вашего подтверждения.'}}  -- a12-107 usb (matrix M-001, VPN-OWN-409)
-- a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет»): the internet-loss notice of the module. The real text is built by
-- tg_own.netloss_lines (ownvpn_netloss_text); this short text is only the fallback when that cannot be built. Twin: the same entry in py.
M.OWNVPN_TEXT['net-loss']={'The internet was lost and came back. The details of this loss could not be read now; the journal on the page and on the stick holds them (VPN-OWN-669, VPN-OWN-670).',
  'Интернет пропадал и вернулся. Подробности этой пропажи сейчас не прочитать; они есть в журнале на странице и на флешке (VPN-OWN-669, VPN-OWN-670).'}
-- a12-111 rc2: the setting homensai_vpn.main.telegram_what: 'all' (no option; a new install: 'reliability') | 'loss' (see telegram_report.TELEGRAM_WHAT / OWNVPN_LOSS_KINDS)
M.TELEGRAM_WHAT={'all','normal','reliability','errors','loss'}
M.OWNVPN_LOSS_KINDS={['net-loss']=true,['pin-reset']=true,['usb-ask']=true,['usb-answer']=true,['pin-set']=true,['pin-locked']=true,['trust-mode']=true,['tg-foreign']=true}
function M.telegram_what(config)  -- a12-112: one of the five levels; anything else = 'all' (see py)
  local v=type(config)=='table' and config.telegram_what or nil
  for _,x in ipairs(M.TELEGRAM_WHAT) do if v==x then return x end end
  return 'all'
end
-- a12-112 (owner 02.12.2026 13:35 «несколько вариантов … штук 5»): the five levels of telegram_what; a new install = 'reliability', no option (an update) = 'all' (see py)
-- (see telegram_report.TG_KIND_CLASS / TG_NOTICE_CLASS / TG_LEVELS / TG_REPORT_QUIET / tg_class / tg_item_class / tg_sends - the same tables)
M.TG_KIND_CLASS={
  ['pin-reset']='always',['usb-ask']='always',['usb-answer']='always',['pin-set']='always',['pin-locked']='always',['trust-mode']='always',['tg-foreign']='always',
  ['net-loss']='loss',
  ['all-dead']='error',['return-failed']='error',['crash-loop']='error',['enable-failed']='error',flash='error',['flash-ro']='error',
  ['fw-incompatible']='error',['needs-owner']='error',['gl-retaken-fail']='error',['account-suspect']='error',['safety-stop']='error',
  ['dns-no-help']='error',['dns-paused']='error',['provider-dead']='error',['provider-limit']='error',['ovpn-sessions']='error',
  ['flash-wear']='error',['flash-bad']='error',['usb-lost']='error',['usb-absent']='error',
  ['all-dead-end']='rel',['power-cut']='rel',boot='rel',['auto-return']='rel',
  enabled='normal',['gl-returned']='normal',['gl-hold']='normal',['gl-hold-end']='normal',['gl-hold-raise']='normal',
  provider='normal',['provider-bridge']='normal',['provider-return']='normal',['provider-flap']='normal',['provider-off']='normal',
  ['provider-hold']='normal',['dns-restart']='normal',update='normal',['usb-back']='normal',['usb-unknown']='normal',['usb-swapped']='normal',
  ['usb-trust-auto']='normal',['fw-changed']='normal',['fw-upgrade']='normal',rearm='normal',['alert-sum']='normal',['hold-left']='normal',
  ['hold-back']='normal',
  quality='detail',slow='detail',['slow-held']='detail',['hold-wait']='detail',autopool='detail'}
M.TG_NOTICE_CLASS={vendor_notice='error',writer_notice='error',boot_notice='error',boot_carry_notice='rel',lane_audit_notice='normal',
  wg_endpoint_notice='normal',lane_country_notice='normal',dead_server_notice='error',account_notice='error',
  ext_notice='error',boot_online_notice='rel',outside_notice='normal'}
local function cls_set(l) local o={};for _,k in ipairs(l) do o[k]=true end;return o end
M.TG_LEVELS={loss=cls_set({'always','loss'}),errors=cls_set({'always','error'}),reliability=cls_set({'always','loss','error','rel'}),
  normal=cls_set({'always','loss','error','rel','normal'}),all=cls_set({'always','loss','error','rel','normal','detail'})}
M.TG_CLASS_ORDER={'always','loss','error','rel','normal','detail'}
function M.tg_report_quiet(level,job)
  if level=='loss' or level=='errors' then return true end
  if level=='reliability' then return type(job)=='table' and job.kind=='interval' end
  return false
end
function M.tg_class(kind,reason)
  if kind=='fw-upgrade' then return (type(reason)=='string' and string.sub(reason,1,6)=='failed') and 'error' or 'normal' end
  return M.TG_KIND_CLASS[kind] or 'detail'
end
local function cls_rank(c) for i,x in ipairs(M.TG_CLASS_ORDER) do if x==c then return i end end;return #M.TG_CLASS_ORDER end
function M.tg_item_class(item)
  if type(item)~='table' then return 'detail' end
  if item.kind=='summary' then
    local best=nil
    for _,x in ipairs(type(item.items)=='table' and item.items or {}) do
      if type(x)=='table' and x.kind~='summary' then
        local c=M.tg_item_class(x)
        if best==nil or cls_rank(c)<cls_rank(best) then best=c end
      end
    end
    return best or 'detail'
  end
  return M.tg_class(item.kind,item.reason)
end
function M.tg_sends(config,cls) return M.TG_LEVELS[M.telegram_what(config)][cls]==true end
-- a12-97 E-25 (review ERRDB-96): the reason keys of the module become plain words, never the raw key (see telegram_report.OWNVPN_WHY)
M.OWNVPN_WHY={["fw-upgrade"]={"the router firmware upgrade","обновление прошивки роутера"},['owner']={'the owner\'s command «Give control back to GL»','команда владельца «Вернуть управление GL»'},['setting-off']={'the «Own VPN» setting was turned off','настройка «Свой VPN» выключена'},['watchdog']={'the watchdog found the module daemon silent or gone','сторож нашёл демон модуля молчащим или пропавшим'},['watchdog-crashloop']={'the module daemon kept crashing right after its start','демон модуля падал сразу после запуска'},['watchdog-enabling']={'the watchdog found an interrupted enable','сторож нашёл прерванное включение'},['watchdog-restoring']={'the watchdog found an interrupted return','сторож нашёл прерванный возврат'},['watchdog-unknown']={'the watchdog found an unreadable mode','сторож нашёл нечитаемый режим'},['boot-enabling']={'a reboot interrupted the enable','перезагрузка прервала включение'},['boot-restoring']={'a reboot interrupted the return','перезагрузка прервала возврат'},['boot-unknown']={'the mode could not be read after a reboot','после перезагрузки режим не читается'},['all-dead-setting']={'all servers were silent and the setting hands VPN to GL then','все серверы молчали, а настройка велит тогда отдать VPN GL'},['boot-gate']={'the board, firmware or readiness check failed at the boot','при загрузке не пройдена проверка платы, прошивки или готовности'},['tick-gate']={'the board, firmware or readiness check failed','не пройдена проверка платы, прошивки или готовности'},['boot-no-model']={'the module tunnel settings could not be read at the boot','при загрузке не читаются настройки туннелей модуля'},['tick-no-model']={'the module tunnel settings could not be read','не читаются настройки туннелей модуля'},['enable-daemon-dead']={'the module daemon did not start at the enable','демон модуля не запустился при включении'},['enable-gl-off-failed']={'the GL VPN could not be switched off at the enable','VPN GL не удалось выключить при включении'}}
M.OWNVPN_WHY_ELSE={'a failure of the module','сбой модуля'}
M.OWNVPN_WORDS={["provider:walk"]={"every live server of both protocols of the main provider was tried","у основного испробованы все живые серверы обоих протоколов"},["provider:test"]={"both providers were dead and the reserve answered first","оба провайдера не отвечали, резерв ответил первым"},["provider:from-bridge"]={"the bridge became a full move: the main provider is tried through","мост стал полным переходом: основной перебран весь"},["provider:owner"]={"your choice","ваш выбор"},["provider:flap"]={"the main provider failed right after the return","основной упал сразу после возврата"},["provider-return:steady"]={"its server answered steadily","его сервер стабильно отвечал"},["provider-return:bridge"]={"a live server of it was found behind the bridge","за мостом нашёлся его живой сервер"},["provider-return:reserve-dead"]={"the reserve stopped answering and the main one already answered","резерв перестал отвечать, а основной уже отвечал"},["provider-return:dark"]={"the main one answered first","основной ответил первым"},["provider-return:owner"]={"your choice","ваш выбор"},["provider-return:hold"]={"«hold the country» was switched on","включено «Держать страну»"},["fw-incompatible:board"]={"the router board is not in the list","платы роутера нет в списке"},["fw-incompatible:firmware"]={"this GL firmware version is not in the list","этой версии прошивки GL нет в списке"},["fw-incompatible:vpn-client"]={"the GL VPN client script differs from the verified one","скрипт VPN-клиента GL отличается от проверенного"},["fw-incompatible:tools"]={"wg, nft or the WireGuard protocol is missing","нет wg, nft или протокола WireGuard"},["fw-incompatible:unread"]={"a firmware fact could not be read","не удалось прочитать данные прошивки"},["fw-upgrade:module"]={"«Own VPN» gave VPN control back to GL; the new firmware booted with the GL VPN","«Свой VPN» вернул управление VPN GL; новая прошивка загрузилась с VPN GL"},["fw-upgrade:hold"]={"«Own VPN» gave VPN control back to GL and kept its block until the GL VPN answered","«Свой VPN» вернул управление VPN GL и держал блокировку до ответа VPN GL"},["fw-upgrade:shell"]={"the GL VPN settings were written back from the kept copy; the new firmware booted with the GL VPN","настройки VPN GL записаны обратно из сохранённой копии; новая прошивка загрузилась с VPN GL"},["fw-upgrade:off"]={"«Own VPN» was off, GL ran VPN as before","«Свой VPN» был выключен, VPN вёл GL как раньше"},["fw-upgrade:failed-timeout"]={"the return to GL did not finish in time; at the first boot the kept service gave the GL VPN settings back from the kept copy or kept the network without internet","возврат в GL не уложился во время; при первой загрузке сохранённая служба вернула настройки VPN GL из копии или держала сеть без интернета"},["fw-upgrade:failed-failed"]={"the return to GL failed; at the first boot the kept service gave the GL VPN settings back from the kept copy or kept the network without internet","возврат в GL не удался; при первой загрузке сохранённая служба вернула настройки VPN GL из копии или держала сеть без интернета"},['flash:damaged']={'damaged (it cannot be read)','повреждена (не читается)'},['flash:write-failed']={'not written (the flash refused the write)','не записана (флеш не принял запись)'},['gl-hold-end:confirmed']={'GL\'s own VPN answered','VPN GL ответил'},['gl-hold-end:released']={'removed by the owner without a confirmed GL VPN','снята владельцем без подтверждённого VPN GL'},['gl-retaken-fail:hotplug']={'the GL VPN switching script','скрипт переключения VPN GL'},['gl-retaken-fail:links']={'the GL VPN client autostart','автозапуск VPN-клиента GL'},['gl-retaken-fail:auto']={'the autostart of a GL client','автозапуск клиента GL'},['gl-retaken-fail:clients']={'a GL client that came up','поднятый клиент GL'},['gl-retaken-fail:rules']={'the GL VPN rules','правила VPN GL'},['gl-retaken-fail:rtp']={'the GL routing rules','правила маршрутизации GL'},['gl-retaken-fail:marker']={'the GL boot marker','метка запуска GL'},['gl-retaken-fail:hooks']={'the GL VPN firewall hooks','перехваты VPN GL в сетевом экране'},['gl-retaken-fail:fwrule']={'a GL VPN firewall rule','правило сетевого экрана VPN GL'},['gl-retaken-fail:cron']={'a GL scheduled job','задание GL по расписанию'},['gl-retaken-fail:services']={'a GL VPN service','служба VPN GL'},['gl-retaken-fail:leftovers']={'DNS leftovers of a GL client','остатки DNS клиента GL'},['safety-stop:no-leak']={'no traffic around the VPN','нет трафика мимо VPN'},['safety-stop:restore-rollback']={'the rollback of a return to GL that GL did not confirm','откат возврата в GL, который GL не подтвердил'},['safety-stop:gate-confirm']={'the board, firmware and readiness check','проверка платы, прошивки и готовности'},['power-cut:return-gl']={'finished the return of control to GL (an interrupted enable or return goes back to GL)','довёл возврат управления GL (прерванное включение или возврат откатываются к GL)'},['power-cut:continue']={'brought «Own VPN» up again from the state kept on flash and goes on from where it stopped','снова поднял «Свой VPN» из состояния на флеше и продолжает с того места, где остановился'},['power-cut:none']={'found the mode off: GL works as before','нашёл режим выключенным: GL работает как раньше'},['power-cut:unknown']={'could not read the mode and keeps its network block','не смог прочитать режим и держит блокировку сети'},['power-cut:later']={'found it later, not at the boot','нашёл его позже, не при загрузке'},['flash-ro:mount']={'the mount table shows /overlay read-only','таблица монтирования показывает /overlay только для чтения'},['flash-ro:marker']={'another process of the module found it','обнаружил другой процесс модуля'},['flash-ro:write']={'a write was refused with error 30','запись отклонена с ошибкой 30'},['flash-ro:rename']={'a rename was refused with error 30','переименование отклонено с ошибкой 30'},['flash-ro:remove']={'a removal was refused with error 30','удаление отклонено с ошибкой 30'},['flash-ro:tick']={'the daemon met error 30 while working','демон получил ошибку 30 в работе'},['flash-ro:boot']={'the daemon met error 30 at its start','демон получил ошибку 30 при запуске'},['usb-lost:gone']={'the stick left the system: pulled out, a loose contact or not enough power','флешка пропала из системы: вынута, отошёл контакт или не хватило питания'},['usb-lost:offline']={'the kernel took the stick offline','ядро отключило флешку'},['usb-lost:io']={'the test write or read of the watchdog failed','проверочная запись или чтение сторожа не прошли'},['usb-lost:look']={'the stick refused the write test','флешка не прошла проверку записи'},['usb-lost:write']={'a write of the logs failed','запись журналов не прошла'},['update:stable']={'stable','стабильный'},['update:alpha']={'alpha, the test versions','альфа, тестовые версии'},["flash-wear:70"]={"70 % (a warning)","70 % (предупреждение)"},["flash-wear:90"]={"90 % (critical)","90 % (критично)"},["usb-answer:accept"]={"the PIN is right - the stick is used now","PIN-код верный - флешка используется"},["usb-answer:refuse"]={"the stick is not used until it is removed","флешка не используется, пока её не вынут"},["usb-answer:wrong"]={"the PIN is wrong - nothing changed, you may answer again","PIN-код неверный - ничего не изменено, можно ответить ещё раз"},["usb-answer:stale"]={"no stick waits for this answer any more - nothing changed","этого ответа уже не ждёт ни одна флешка - ничего не изменено"},["usb-answer:locked"]={"too many wrong PINs - the stick actions are paused, try later","слишком много неверных PIN-кодов - действия с флешкой на паузе, попробуйте позже"},["usb-answer:busy"]={"the router was checking another PIN at that moment - your answer was not counted, answer again","роутер в этот момент проверял другой PIN-код - ваш ответ не засчитан, ответьте ещё раз"},["usb-answer:unbound"]={"your message was not a reply to the open question of the bot - nothing changed; reply (Reply) to the question message itself; a message with a PIN is deleted anyway","ваше сообщение не было ответом на открытый вопрос бота - ничего не изменено; ответьте (Ответить) именно на сообщение с вопросом; сообщение с PIN-кодом всё равно удалено"},["pin-set:set"]={"set","задан"},["pin-set:change"]={"changed","изменён"},["pin-set:reset"]={"set again with the reset code","задан заново по коду сброса"},["pin-set:clear"]={"removed","снят"},["pin-locked:page"]={"on the router page","на странице роутера"},["pin-locked:telegram"]={"in Telegram","в Telegram"},["trust-mode:a"]={"A - a stick with the mark of this router is taken by itself, the others wait for you","A - флешка с меткой этого роутера принимается сама, остальные ждут вашего решения"},["trust-mode:c"]={"C - every new or other stick waits for your decision","C - каждая новая или другая флешка ждёт вашего решения"}}  -- a12-103 flash: + power-cut; a12-107: + flash-ro
M.OWNVPN_ELSE={["ovpn-sessions"]={"more lines carry over OpenVPN than the account may hold","линий через OpenVPN больше, чем может держать аккаунт"},["provider"]={"the main provider did not answer","основной провайдер не отвечал"},["provider-return"]={"it answers again","он снова отвечает"},["provider-hold"]={"the held country","удерживаемая страна"},['quality']={'one of the tunnels','один из туннелей'},['slow']={'one of the tunnels','один из туннелей'},['slow-held']={'one of the tunnels','один из туннелей'},['alert-sum']={'several','несколько'},["fw-incompatible"]={"not in the list","нет в списке"},["fw-upgrade"]={"handled by the module","обработано модулем"},['flash']={'damaged or not written','повреждена или не записана'},['gl-hold-end']={'the block ended','блокировка закончена'},['gl-retaken-fail']={'a part of the GL VPN','часть VPN GL'},['safety-stop']={'a safety rule','правило безопасности'},['rearm']={'another','очередной'},['hold']={'one of the lines','одна из линий'},['power-cut']={'handled it','обработал его'},['flash-ro']={'found by the module','обнаружено модулем'},['usb-lost']={'the stick is gone or refuses writes','флешка пропала или не принимает запись'},['update']={'unknown','неизвестен'},["flash-wear"]={"the warning level","уровня предупреждения"},["usb-answer"]={"taken","принят"},["pin-set"]={"changed","изменён"},["pin-locked"]={"somewhere","где-то"},["trust-mode"]={"changed","изменён"}}  -- a12-103 flash; a12-107; a12-109
M.OWNVPN_HOLD={'country %(country)s, line %(line)s','страна %(country)s, линия %(line)s'}
M.OWNVPN_RESET_TTL=900  -- a12-111 (see py)
-- a12-97 T4: the important kinds older than OWNVPN_MAX_AGE are not dropped any more - they go as ONE summary (see telegram_report)
M.OWNVPN_IMPORTANT={['auto-return']=true,['account-suspect']=true,['needs-owner']=true,['gl-hold']=true,['hold-wait']=true,
  ['hold-left']=true,['all-dead']=true,['return-failed']=true,['crash-loop']=true,['rearm']=true,['flash']=true,['gl-retaken-fail']=true,
  ['safety-stop']=true,['enable-failed']=true,['power-cut']=true,['flash-ro']=true,['usb-absent']=true,['fw-incompatible']=true,['fw-upgrade']=true,['boot']=true,['usb-lost']=true,['flash-wear']=true,['flash-bad']=true,['provider']=true,['provider-flap']=true,['provider-dead']=true,['provider-limit']=true}  -- a12-108 tg: + boot; a12-108 fw: + fw-incompatible, fw-upgrade; a12-103 flash: + power-cut; a12-107: + flash-ro, usb-absent
M.OWNVPN_SUMMARY={'Summary of %d important «Own VPN» events older than 6 hours (Telegram could not send them earlier: it goes only through the VPN):',
  'Сводка: %d важных событий «Свой VPN» старше 6 часов (Telegram не мог отправить их раньше: он идёт только через VPN):'}
local function ownvpn_told(state)
  local t,n=string.match(type(state.ownvpn_told)=='string' and state.ownvpn_told or '','^(%d+):(%d+)$')
  if t and #t<=12 and #n<=10 then return tonumber(t),tonumber(n) end
  return -1,-1
end
local function after(t,n,tt,tn) return t>tt or (t==tt and n>tn) end
function M.ownvpn_pending(state,now,path,reader)
  local okr,text=pcall(reader or function(p) local f=io.open(p,'rb');if not f then return nil end;local s=f:read('*a');f:close();return s end,path or M.OWNVPN_NOTICES)
  if not okr or type(text)~='string' then return nil end
  local okd,data=pcall(canon.decode,text)
  if not okd or not is_dict(data) or not is_list(data.items) then return nil end
  local tt,tn=ownvpn_told(state)
  local old={}
  local function summary() local last=old[#old];return {kind='summary',t=num(last.t),n=num(last.n),key=last.key,items=old} end
  for _,item in ipairs(data.items) do
    if is_dict(item) and M.OWNVPN_TEXT[item.kind]~=nil then
      local t,n,key=num(item.t),num(item.n),item.key
      if t and n and t==math.floor(t) and n==math.floor(n) and t>=0 and t<1e12 and n>0 and n<1e10 and type(key)=='string'
        and #key<=64 and string.find(key,'^OWN%-[A-Z0-9%-]+$') and after(t,n,tt,tn) and t<=now+300 then
        if item.kind=='pin-reset' and now-t>M.OWNVPN_RESET_TTL then  -- a12-111: an expired reset code is never sent (see py)
        elseif now-t<=M.OWNVPN_MAX_AGE or item.kind=='net-loss' then  -- a12-111 rc2: a loss is queued only after the recovery - never dropped for its age
          if #old>0 then return summary() end  -- a12-97 T4: the old important ones first, as one message
          return item
        elseif M.OWNVPN_IMPORTANT[item.kind] then old[#old+1]=item end
      end
    end
  end
  if #old>0 then return summary() end
  return nil
end
local OWNVPN_RETURN={['auto-return']=true,['gl-hold']=true,['needs-owner']=true,['return-failed']=true}
local OWNVPN_HOLDS={['hold-wait']=true,['hold-left']=true,['hold-back']=true}
-- a12-97 E-25: the plain words of a notice reason in the message language ('' = the kind names no reason). Twin: telegram_report.ownvpn_words.
-- a12-110 news: the version an update notice names (item ver), '?' when missing (see telegram_report.ownvpn_ver)
function M.ownvpn_ver(item)
  local v=type(item)=='table' and item.ver or nil
  if type(v)=='string' and #v>=1 and #v<=40 and string.match(v,'^[%w%.%-]+$') then return v end
  return '?'
end
-- a12-111: which stick a question names / the one-time PIN reset code (see py ownvpn_stick / ownvpn_rc)
function M.ownvpn_stick(item)
  local v=type(item)=='table' and item.stick or nil
  if type(v)=='string' and #v>=1 and #v<=60 and string.match(v,'^[%w %._%-]+$') then return v end
  return '?'
end
function M.ownvpn_rc(item)
  local v=type(item)=='table' and item.rc or nil
  local A='[A-HJ-NP-Z2-9]'
  if type(v)=='string' and #v==9 and string.match(v,'^'..A..A..A..A..'%-'..A..A..A..A..'$') then return v end
  return '?'
end
local function own_fill(item,text,why)
  local subs={reason=why,version=M.ownvpn_ver(item),stick=M.ownvpn_stick(item),code=M.ownvpn_rc(item)}
  return (string.gsub(text,'%%%((%a+)%)s',function(k) if subs[k]~=nil then return subs[k] end end))
end
M.own_fill=own_fill
function M.ownvpn_words(kind,reason,lang)
  local i=lang=='en' and 1 or 2
  local r=reason
  if type(r)~='string' or #r<1 or #r>40 or not string.find(r,'^[a-z0-9%-]+$') then r='' end
  if OWNVPN_RETURN[kind] then return (M.OWNVPN_WHY[r] or M.OWNVPN_WHY_ELSE)[i] end
  if OWNVPN_HOLDS[kind] then
    local country,line=string.match(r,'^([a-z][a-z])%-([a-z0-9][a-z0-9%-]*)$')
    if country and #line<=31 and country~='no' and country~='ni' and line~='none' and line~='nil' then
      return (string.gsub(string.gsub(M.OWNVPN_HOLD[i],'%%%(country%)s',function() return string.upper(country) end),'%%%(line%)s',function() return line end))
    end
    return M.OWNVPN_ELSE['hold'][i]
  end
  if kind=='rearm' then
    if string.find(r,'^[1-9]$') then return r end
    return M.OWNVPN_ELSE['rearm'][i]
  end
  if kind=='quality' or kind=='slow' or kind=='slow-held' then  -- a12-110: the tunnel (see py)
    if r~='' then return r end
    return M.OWNVPN_ELSE[kind][i]
  end
  if kind=='alert-sum' then  -- a12-110: the folded count
    if string.find(r,'^[1-9]%d?%d?%d?%d?%d?$') then return r end
    return M.OWNVPN_ELSE[kind][i]
  end
  local w=M.OWNVPN_WORDS[tostring(kind)..':'..r]
  if w then return w[i] end
  local e=M.OWNVPN_ELSE[kind]
  return e and e[i] or ''
end
-- a12-100: the mark of a notice told during a stand test (item test=true). Twin: telegram_report.OWNVPN_TEST / _ownvpn_test.
M.OWNVPN_TEST={'[test] ','[тест] '}
local function test_mark(x,l)
  if type(x)=='table' and x.test==true then return M.OWNVPN_TEST[l=='en' and 1 or 2] end
  return ''
end
-- a12-97 T4: one line per old event: local time, code + numeric code + title (errdb.code_line), the reason in words
local function summary_block(item,l,code_line)
  local lines={string.format(M.OWNVPN_SUMMARY[l=='en' and 1 or 2],#item.items)}
  for _,x in ipairs(item.items) do
    local line=x.key
    if code_line then local ok,v=pcall(code_line,x.key,l);if ok and type(v)=='string' then line=v end end
    local why=M.ownvpn_words(x.kind,x.reason,l)
    lines[#lines+1]=os.date('%d.%m %H:%M',num(x.t))..' '..test_mark(x,l)..line..(why~='' and ' ('..why..')' or '')
  end
  return table.concat(lines,'\n')
end
-- a12-110: the folded codes of a summary item {{key, count}} (valid rows only, at most 32; see py ownvpn_held)
function M.ownvpn_held(item)
  local o={}
  if type(item)~='table' or type(item.held)~='table' then return o end
  for _,x in ipairs(item.held) do
    if #o>=32 then break end
    if type(x)=='table' and type(x[1])=='string' and #x[1]<=64 and string.find(x[1],'^OWN%-[A-Z0-9%-]+$') and type(x[2])=='number'
      and x[2]==math.floor(x[2]) and x[2]>0 and x[2]<1e9 then o[#o+1]={x[1],x[2]} end
  end
  return o
end
function M.ownvpn_text(item,lang,code_line)
  local function block(l)
    if item.kind=='summary' then return summary_block(item,l,code_line) end
    local line=item.key
    if code_line then local ok,v=pcall(code_line,item.key,l);if ok and type(v)=='string' then line=v end end
    local why=M.ownvpn_words(item.kind,item.reason,l)
    local text=test_mark(item,l)..line..'\n'..own_fill(item,M.OWNVPN_TEXT[item.kind][l=='en' and 1 or 2],why)  -- a12-110 news: + %(version)s; a12-111: + %(stick)s, %(code)s
    if item.kind=='alert-sum' then  -- a12-110: one line per folded code (see py)
      for _,x in ipairs(M.ownvpn_held(item)) do
        local cl=x[1]
        if code_line then local ok,v=pcall(code_line,x[1],l);if ok and type(v)=='string' then cl=v end end
        text=text..'\n'..cl..' ×'..string.format('%d',x[2])
      end
    end
    return text
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
-- a12-108 tg: the facts tg_own needs (see py own_context): wall clock, uptime, kernel boot id, local offset, boot cause, internet
local function tzoff(t)
  local l,u=os.date('*t',t),os.date('!*t',t)
  l.isdst=false;u.isdst=false
  return os.time(l)-os.time(u)
end
function M.own_context(d,now,facts)
  local up=nil
  local okc,c=pcall(function() return d.clock and d.clock() or nil end)
  if okc then up=num(c) end
  local okb,b=pcall(d.read,'/proc/sys/kernel/random/boot_id')
  local boot=okb and type(b)=='string' and string.match(b,'^%s*(%S+)') or nil
  local okt,tz=pcall(tzoff,math.floor(now))
  local okk,kind=pcall(function() return require('boot_cause').read_kind(d.runtime,d.read) end)
  return {now=now,up=up,boot=boot,tz=okt and tz or 0,kind=okk and kind or nil,internet=type(facts)=='table' and facts.internet or nil}
end
local function own_line(key,lang)
  local ok,errdb=pcall(require,'errdb')
  if not ok then return key end
  local okl,v=pcall(errdb.code_line,key,lang)
  if okl and type(v)=='string' then return v end
  return key
end
local function own_reader(d) return function(p) local ok,t=pcall(d.read,p);if ok then return t end;return nil end end
function M.ownvpn_timeline_text(d,item,lang,ctx,layout,facts)
  local O,tm=require('tg_own'),require('tg_mode')
  local function block(l)
    local extra={}
    local why=M.ownvpn_words(item.kind,item.reason,l)
    if item.kind=='power-cut' then extra[1]=(l=='ru' and 'Загрузка: ' or 'The boot: ')..why
    elseif item.kind~='boot' then
      extra[1]=own_fill(item,M.OWNVPN_TEXT[item.kind][l=='en' and 1 or 2],why)
    end
    local lines=O.notice_lines(own_reader(d),ctx,l,layout,own_line,item.key,extra)
    if #lines>0 then lines[1]=test_mark(item,l)..lines[1] end
    lines[#lines+1]=tm.mode_line(facts,l)
    return table.concat(lines,'\n')
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
-- a12-111 rc2: the `net-loss` notice: the code line of its key, then tg_own.netloss_lines; the mode line is added by send_message
-- (mode_framed), like for every notice. Twin: telegram_report.ownvpn_netloss_text.
function M.ownvpn_netloss_text(d,item,lang,ctx)
  local O=require('tg_own')
  local fit=(lang=='ru' or lang=='en') and O.NL_FIT or math.floor(O.NL_FIT/2)  -- both languages in one message: half of the room each
  local function block(l)
    local lines=O.netloss_lines(own_reader(d),ctx,l,item.reason,own_line,item.key,fit)
    if #lines>0 then lines[1]=test_mark(item,l)..lines[1] end
    return table.concat(lines,'\n')
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end
-- a12-111: the owner's answers about a waiting USB stick (see telegram_report.ownvpn_inbox: only while the moduleasks, only through the
-- VPN carrier, only the owner chat, the PIN message deleted; <ram>/tg-in.json 0600 for the daemon; never a PIN check, never a text logged)
M.OWNVPN_ASK='/var/run/homensai-ov/tg-ask.json'
M.OWNVPN_INBOX='/var/run/homensai-ov/tg-in.json'
M.OWNVPN_INSTATE='/var/run/homensai-ov/tg-in-state.json'
-- security review 111 L-1 / L-2 / L-3 (see telegram_report.OWNVPN_ASKQ): only a reply to the question message, only the owner (sender id ==
-- the private chat id), the window by the module's monotonic clock, every PIN-like message deleted (read every INBOX_IDLE s with a PIN set)
M.OWNVPN_ASKQ='/var/run/homensai-ov/tg-ask-q.json'
M.OWNVPN_PIN='/etc/homensai-ov/usb-pin.json'
M.INBOX_EVERY=20
M.INBOX_IDLE=300
M.INBOX_NO={['no']=true,['нет']=true,['не']=true,['refuse']=true,['отказ']=true,['не использовать']=true}
local function lower_ru(s)  -- string.lower + the Cyrillic capitals of the words above (UTF-8)
  s=string.lower(s)
  local map={['Н']='н',['Е']='е',['Т']='т',['О']='о',['К']='к',['А']='а',['З']='з',['И']='и',['С']='с',['П']='п',['Л']='л',['Ь']='ь',['В']='в',['Ф']='ф',['Ш']='ш'}
  return (string.gsub(s,'\208[\144-\175]',function(c) return map[c] or c end))
end
function M.inbox_text(text)
  if type(text)~='string' or #text>64*2 then return nil end
  local s=lower_ru(string.match(text,'^%s*(.-)%s*$'))
  for _,w in ipairs({'stick','флешка','pin','пин'}) do
    local a=string.match(s,'^/?'..w..'(.*)$')
    if a then
      a=string.gsub(a,'^@[a-z0-9_]+','')
      s=string.match(string.gsub(a,'^[ :_%-]*',''),'^%s*(.-)%s*$')
      break
    end
  end
  if string.sub(s,1,1)=='/' then s=string.sub(s,2) end
  if string.match(s,'^%d%d%d%d$') then return {'pin',s} end
  if M.INBOX_NO[s] then return {'no',nil} end
  return nil
end
local function intnum(v) local n=num(v);if n~=nil and n==math.floor(n) then return n end;return nil end
function M.inbox_parse(body,chat,qmid)  -- security review 111 L-1 / L-2 / L-3 (see py inbox_parse)
  local items,dels,foreign,unbound,off={},{},0,0,nil
  local res=(is_dict(body) and body.ok==true) and body.result or nil
  local function idnum(v) local n=intnum(v);if n and n>-2^52 and n<2^52 then return n end;return nil end
  for _,u in ipairs(is_list(res) and res or {}) do
    local uid=is_dict(u) and intnum(u.update_id) or nil
    if uid and uid>=0 and uid<2^52 then
      if off==nil or uid+1>off then off=uid+1 end
      local m=u.message
      if is_dict(m) then
        local cid=is_dict(m.chat) and idnum(m.chat.id) or nil
        local fid=is_dict(m.from) and idnum(m.from.id) or nil
        if cid==nil or string.format('%d',cid)~=chat or fid==nil or string.format('%d',fid)~=chat then foreign=foreign+1
        else
          local p=M.inbox_text(m.text)
          if p then
            local mid=idnum(m.message_id)
            if p[2]~=nil and mid and mid>0 then dels[#dels+1]=mid end
            local rid=is_dict(m.reply_to_message) and idnum(m.reply_to_message.message_id) or nil
            if qmid==nil or rid~=qmid then unbound=unbound+1
            else
              local t=intnum(m.date)
              local it={u=uid,t=(t and t>=0 and t<1e12) and t or 0,cmd=p[1]}
              if p[2]~=nil then it.pin=p[2] end
              items[#items+1]=it
            end
          end
        end
      end
    end
  end
  while #items>8 do table.remove(items,1) end
  while #dels>10 do table.remove(dels,1) end
  return items,off,dels,foreign,unbound
end
local function qtoken_ok(v) return type(v)=='string' and #v>=1 and #v<=24 and string.match(v,'^%w+$')~=nil end
local function inbox_item_json(it)
  return string.format('{"u":%d,"t":%d,"cmd":"%s"%s%s}',it.u,it.t,it.cmd=='pin' and 'pin' or 'no',
    (it.cmd=='pin' and type(it.pin)=='string' and string.match(it.pin,'^%d%d%d%d$')) and (',"pin":"'..it.pin..'"') or '',
    qtoken_ok(it.k) and (',"k":"'..it.k..'"') or '')
end
function M.tg_call(d,config,method,payload)
  local token=config.telegram_token
  if not token_ok(token) or type(method)~='string' or not string.match(method,'^%a+$') or #method>32 then error(delivery_error('TELEGRAM-CONFIG'),0) end
  local okb,binding=pcall(function() return d.carrier and d.carrier() or nil end)
  if not okb or type(binding)~='table' then error(M.vpn_wait(),0) end
  local base=d.runtime..'/.telegram-'..canon.unique()
  local cfg,pl,body,code=base..'.cfg',base..'.json',base..'.body',base..'.code'
  local ok,res=pcall(function()
    local address=M.resolve_through(d,binding,base)
    d.write_private(cfg,'url = "https://api.telegram.org/bot'..token..'/'..method..'"\n')
    d.write_private(pl,payload)
    local exit=d.exec_curl({d.curl or M.CURL,'-q','-s','--proto','=https','--max-redirs','0','--connect-timeout','10','-m','15',
      '--max-filesize','65536','--interface',binding.device,'--resolve',M.API_HOST..':443:'..address,
      '-K',cfg,'-H','Content-Type: application/json','--data-binary','@'..pl,'-o',body,'-w','%{http_code}'},code)
    local http=tonumber(string.match(d.read(code) or '','^(%d%d%d)'))
    if exit~=0 or http==nil or http<200 or http>=300 then error(delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true),0) end
    return d.read(body)
  end)
  for _,path in ipairs({cfg,pl,body,code}) do pcall(d.remove,path) end
  if not ok then error(res,0) end
  local okd,data=pcall(canon.decode,res or '')
  if not okd then error(delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true),0) end
  return data
end
-- a12-112 (owner 02.12.2026): «Найти мой чат» (see telegram_report.find_chat_in / find_chat)
local function masked(v)
  if #v<8 then return '\226\128\166' end  -- the same rule as agent.masked_destination (digits only here)
  return string.sub(v,1,2)..'\226\128\166'..string.sub(v,-2)
end
function M.find_chat_in(body)
  local res=(type(body)=='table' and body.ok==true) and body.result or nil
  local bu,bc,bn
  local ids,nids={},0  -- critic B4 T-1: distinct private chat ids
  for _,u in ipairs(canon.is_array(res) and res or {}) do
    local m=type(u)=='table' and u.message or nil
    local chat=type(m)=='table' and m.chat or nil
    local frm=type(m)=='table' and m.from or nil
    if type(chat)=='table' and chat.type=='private' and not (type(frm)=='table' and frm.is_bot==true) then
      local cid,uid=canon.number(chat.id),canon.number(u.update_id)
      local valid=type(cid)=='number' and cid==math.floor(cid) and cid>0 and cid<1e20 and type(uid)=='number' and uid==math.floor(uid)
      if valid then local k=string.format('%.0f',cid);if not ids[k] then ids[k]=true;nids=nids+1 end end
      if valid and (bu==nil or uid>bu) then
        local name=chat.first_name
        if type(name)~='string' or select(2,name:gsub('[^\128-\191]',''))<1 or select(2,name:gsub('[^\128-\191]',''))>64 or string.find(name,'[%z\1-\31<>&"\']') then name='' end  -- a12-116 (review A LOW-4): 64 CHARACTERS like py, not bytes
        bu,bc,bn=uid,string.format('%.0f',cid),name
      end
    end
  end
  if bu==nil then return canon.object({found=false}) end
  if nids>1 then return canon.object({found=false,multiple=nids}) end  -- critic B4 T-1: never pick among several people
  return canon.object({found=true,chat=bc,masked=masked(bc),name=bn})
end
function M.find_chat(d)
  if d.allow and not d.allow('telegram_find_chat',5,d.wall()) then return canon.object({found=false,code='RPC-RATE-LIMIT'}) end  -- critic B4 T-3: the time, like telegram_retry (without it setup.allow failed open)
  local okc,config=pcall(d.config)
  if not okc or type(config)~='table' then return canon.object({found=false,code='TELEGRAM-CONFIG'}) end
  if not token_ok(config.telegram_token) then return canon.object({found=false,code='TELEGRAM-TOKEN-REQUIRED'}) end
  local ok,body=pcall(M.tg_call,d,config,'getUpdates','{"timeout":0,"limit":100,"allowed_updates":["message"]}')
  if not ok then
    if M.is_delivery_error(body) then return canon.object({found=false,code=body.code}) end
    return canon.object({found=false,code='TELEGRAM-DELIVERY-UNKNOWN'})
  end
  return M.find_chat_in(body)
end
local function inbox_read(d,path)
  local okr,text=pcall(d.read,path)
  if not okr or type(text)~='string' or #text>65536 then return nil end
  local okd,x=pcall(canon.decode,text)
  if okd then return x end
  return nil
end
function M.ownvpn_ask_open(ask,up)  -- security review 111 L-1 (see py ownvpn_ask_open)
  if not is_dict(ask) or intnum(ask.v)~=1 or not qtoken_ok(ask.token) then return false end
  local e=intnum(ask.e)
  if e==nil or e<1 then return false end
  return up==nil or up<=e
end
function M.ownvpn_ask_bind(d,item,mid,path,ask_path)  -- security review 111 L-1 (see py ownvpn_ask_bind)
  local k=type(item)=='table' and item.q or nil
  if not qtoken_ok(k) or type(mid)~='number' or mid~=math.floor(mid) or mid<=0 or mid>=2^52 then return false end
  local ask=inbox_read(d,ask_path or M.OWNVPN_ASK)
  if not is_dict(ask) or ask.token~=k then return false end
  d.write_private(path or M.OWNVPN_ASKQ,string.format('{"v":1,"k":"%s","mid":%d}',k,mid))
  return true
end
local function uptime(d)
  local okr,t=pcall(d.read,'/proc/uptime')
  return (okr and type(t)=='string') and tonumber(string.match(t,'^(%d+%.?%d*)')) or nil
end
function M.ownvpn_inbox(d,config,now,call,ask_path,in_path,state_path,q_path,up,pin_path)
  if up==nil then up=uptime(d) elseif up==false then up=nil end
  local ask=inbox_read(d,ask_path or M.OWNVPN_ASK)
  local asking=M.ownvpn_ask_open(ask,up)
  if not asking then  -- L-3: no question and no PIN - nothing to read
    local okp,pt=pcall(d.read,pin_path or M.OWNVPN_PIN)
    if not okp or type(pt)~='string' then return nil end
  end
  local chat=config.telegram_chat
  if type(chat)~='string' or #chat>20 or not string.match(chat,'^[1-9]%d*$') then return nil end  -- L-2: the owner's private chat only
  local sp=state_path or M.OWNVPN_INSTATE
  local st=inbox_read(d,sp)
  st=is_dict(st) and st or {}
  local last=intnum(st.t)
  if last and now-last>=0 and now-last<(asking and M.INBOX_EVERY or M.INBOX_IDLE) then return nil end
  local off=intnum(st.off)
  if off==nil or off<0 then off=0 end
  local qmid=nil
  if asking then
    local q=inbox_read(d,q_path or M.OWNVPN_ASKQ)
    if is_dict(q) and intnum(q.v)==1 and q.k==ask.token and intnum(q.mid) then qmid=intnum(q.mid) end
  end
  call=call or function(c,m,p) return M.tg_call(d,c,m,p) end
  local okc,body=pcall(function()
    d.write_private(sp,string.format('{"v":1,"off":%d,"t":%d}',off,math.floor(now)))
    return call(config,'getUpdates',string.format('{"offset":%d,"timeout":0,"limit":10,"allowed_updates":["message"]}',off))
  end)
  if not okc then return 'error' end
  local items,noff,dels,foreign,unbound=M.inbox_parse(body,chat,qmid)
  for _,it in ipairs(items) do it.k=ask.token end  -- bound to the question it replied to
  local okw=pcall(function()
    if #items>0 or foreign>0 or unbound>0 then
      local ip=in_path or M.OWNVPN_INBOX
      local cur=inbox_read(d,ip)
      local all={}
      if is_dict(cur) and is_list(cur.items) then
        for _,x in ipairs(cur.items) do
          if is_dict(x) and intnum(x.u) and intnum(x.t) and (x.cmd=='pin' or x.cmd=='no') then all[#all+1]={u=intnum(x.u),t=intnum(x.t),cmd=x.cmd,pin=x.pin,k=x.k} end
        end
      end
      for _,x in ipairs(items) do all[#all+1]=x end
      while #all>8 do table.remove(all,1) end
      local parts={}
      for i,x in ipairs(all) do parts[i]=inbox_item_json(x) end
      local function cnt(k) local v=is_dict(cur) and intnum(cur[k]) or nil;return (v and v>=0) and v or 0 end
      d.write_private(ip,'{"v":1,"items":['..table.concat(parts,',')..'],"foreign":'..string.format('%d',cnt('foreign')+foreign)..
        ',"unbound":'..string.format('%d',cnt('unbound')+unbound)..'}')
    end
    if noff~=nil then d.write_private(sp,string.format('{"v":1,"off":%d,"t":%d}',noff,math.floor(now))) end
  end)
  if not okw then return 'error' end
  for _,mid in ipairs(dels) do pcall(call,config,'deleteMessage',string.format('{"chat_id":"%s","message_id":%d}',chat,mid)) end
  return 'read'
end
function M.ownvpn_notice(d,config,state,now,facts)
  local item=M.ownvpn_pending(state,now,d.ownvpn_path,d.ownvpn_read)
  -- a12-111 rc2 (telegram_what = loss) / a12-112 (the five levels): every notice whose class the owner's level does not send is passed over -
  -- its ledger advances, nothing is sent now and nothing later in a burst when the owner switches back to «all» (see py ownvpn_notice)
  local skipped=0
  while item~=nil and not M.tg_sends(config,M.tg_item_class(item)) and skipped<512 do
    state=with(state,{ownvpn_told=string.format('%d:%d',num(item.t),num(item.n))})
    item=M.ownvpn_pending(state,now,d.ownvpn_path,d.ownvpn_read);skipped=skipped+1
  end
  if item==nil then return state end
  local key=string.format('%d:%d',num(item.t),num(item.n))
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  if not okl or (lang~='en' and lang~='ru') then lang=nil end
  local okc,errdb=pcall(require,'errdb')
  local text=nil
  local okt,res=pcall(function()  -- a12-108 tg: the timeline notices (tg_own); any failure falls back to the plain text (see py)
    local O=require('tg_own')
    if type(facts)~='table' then facts=M.mode_facts(d) end
    local ctx=M.own_context(d,now,facts)
    if O.waits(own_reader(d),ctx,item) then return 'wait' end
    if O.timeline_item(item,ctx) then return M.limited_text(M.ownvpn_timeline_text(d,item,lang,ctx,O.layout_of(config.telegram_layout),facts)) end
    if item.kind=='net-loss' then return M.limited_text(M.ownvpn_netloss_text(d,item,lang,ctx)) end  -- a12-111 rc2: the internet-loss message
    return nil
  end)
  if okt and res=='wait' then return state end  -- this boot's internet milestone is not known yet (<= tg_own.BOOT_WAIT s)
  if okt and type(res)=='string' then text=res end
  if text==nil then text=M.limited_text(M.ownvpn_text(item,lang,okc and errdb.code_line or nil)) end
  d.lock(function()
    local fresh=M.load_state(d)
    if is_dict(fresh) and fresh.config_fingerprint==state.config_fingerprint then
      local ft,fn=ownvpn_told(fresh)
      if not after(num(item.t),num(item.n),ft,fn) then state=with(state,{ownvpn_told=fresh.ownvpn_told});return end
    end
    local sent,err=pcall(d.send,config,text)
    if sent then
      if item.kind=='usb-ask' then pcall(M.ownvpn_ask_bind,d,item,err) end  -- security review 111 L-1: answers must reply to THIS message
      state=with(state,{ownvpn_told=key,last_code='TELEGRAM-DELIVERED'})
      pcall(M.save_state,d,state)
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end
-- boot_carry_notice(d, config, state, now) -> state
function M.boot_carry_notice(d,config,state,now)
  local bc=require('boot_cause')
  local okk,kind=pcall(bc.read_kind,d.runtime,d.read)
  if not okk or kind~=bc.KIND_POWER_CUT then return state end
  local marker=M.boot_carry_marker(d)
  if marker==nil or state.boot_carry_id==marker.boot_id then return state end
  local okl,lang=pcall(function() return d.language and d.language() or nil end)
  marker.lines=M.boot_carry_lines(d,marker)
  local text=M.limited_text(M.boot_carry_text(marker,okl and lang or nil))
  d.lock(function()
    local fresh=M.load_state(d)  -- a second runner may have told it while this one waited
    if is_dict(fresh) and fresh.boot_carry_id==marker.boot_id and fresh.config_fingerprint==state.config_fingerprint then
      state=with(state,{boot_carry_id=marker.boot_id});return
    end
    local sent,err=pcall(d.send,config,text)
    if sent then
      state=with(state,{boot_carry_id=marker.boot_id,last_code='TELEGRAM-DELIVERED'})
      pcall(M.save_state,d,state)  -- at once: a kill later in the round must not repeat the message
    else
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      local counter=M.failure_counter(err)
      state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
      if counter then state[counter]=fnum(get(state,counter,0))+1 end
    end
  end,d.runtime..'/telegram-control')
  return state
end

-- Owner decision 07.11.2026: a HOLD or an automatic ADOPT of a change made outside the app is told. The pair records every
-- decision when it is made in a bounded RAM ring (outside_push; the last OUTSIDE_KEEP, deduplicated by class, trigger and
-- time), so a seconds-long ADOPT (ARMED) is not lost before this round. Gated exactly like the VENDOR-BUSY notice (only
-- from deliver: Telegram on, valid chat and token; the usual backoff holds it). At most one message per class every
-- OUTSIDE_INTERVAL s: decisions within the window are told together afterwards (the newest and how many before it).
-- Older than OUTSIDE_MAX_AGE: marked, not sent. Text: class, trigger, reason and package NAMES only, EN then RU.
-- Twins: telegram_state.outside_entry/outside_items/outside_push, telegram_report.outside_notice (same files, same text).
M.OUTSIDE_FILE='telegram-outside-change.json'
M.OUTSIDE_SEEN='telegram-outside-notice.json'
M.OUTSIDE_KEEP=16
M.OUTSIDE_CLASSES={'HOLD','ADOPT','RELEASE'}
M.OUTSIDE_RELEASES={STOP=true,START=true}  -- RELEASE (owner decision 07.11.2026): the owner's Stop / Start ended an outside-change HOLD
M.OUTSIDE_PACKAGES=12
M.OUTSIDE_INTERVAL=600
M.OUTSIDE_MAX_AGE=21600
local function package_name(v) return type(v)=='string' and #v>=1 and #v<=32 and string.find(v,'^[a-z0-9][a-z0-9_%.%-]*$')~=nil end
-- BH-05 (bug hunt 07.11.2026): 'mono' = monotonic seconds (/proc/uptime) when the decision was recorded; the RAM ring never
-- crosses a boot, so the sender ages an item by it and a wall-clock step (boot before NTP) does not drop a fresh HOLD.
local function mono_ok(v)
  if type(v)=='boolean' then return nil end
  local x=num(v)
  if x==nil or not finite(x) or x<0 then return nil end
  return x
end
M.outside_mono=mono_ok
function M.outside_entry(verdict)
  if not is_dict(verdict) then return nil end
  local decision,trigger,why=verdict.decision,verdict.trigger,verdict.why
  if (decision~='HOLD' and decision~='ADOPT' and decision~='RELEASE') or not codeword(trigger) then return nil end
  local release=verdict.release
  if decision=='RELEASE' and not (type(release)=='string' and M.OUTSIDE_RELEASES[release]) then return nil end
  local stamp=num(verdict.time)
  if not finite(stamp) or stamp<=0 then return nil end
  if not codeword(why) then why='UNCLASSIFIED' end
  local names={}
  if is_list(verdict.packages) then
    for _,x in ipairs(verdict.packages) do if #names<M.OUTSIDE_PACKAGES and package_name(x) then names[#names+1]=x end end
  end
  local item=canon.object({key=string.format('%s:%s:%.3f',decision,trigger,stamp),decision=decision,trigger=trigger,why=why,
    packages=canon.array(names),time=canon.float(stamp)})
  if decision=='RELEASE' then item.key=string.format('RELEASE-%s:%s:%.3f',release,trigger,stamp);item.release=release end
  local mono=mono_ok(verdict.mono)
  if mono~=nil then item.mono=canon.float(mono) end
  return item
end
function M.outside_items(ring)
  local rows=is_dict(ring) and ring.items or nil
  local out,keys={},{}
  if is_list(rows) then
    for _,row in ipairs(rows) do
      local item=M.outside_entry(row)
      if item and not keys[item.key] then keys[item.key]=true;out[#out+1]=item end
    end
  end
  local kept={}
  for i=math.max(1,#out-M.OUTSIDE_KEEP+1),#out do kept[#kept+1]=out[i] end
  return kept
end
function M.outside_push(ring,verdict,mono)
  local items=M.outside_items(ring)
  local item=M.outside_entry(verdict)
  if item and item.mono==nil and mono_ok(mono)~=nil then item.mono=canon.float(mono_ok(mono)) end
  if item then
    local known=false
    for _,x in ipairs(items) do if x.key==item.key then known=true end end
    if not known then items[#items+1]=item end
  end
  local kept={}
  for i=math.max(1,#items-M.OUTSIDE_KEEP+1),#items do kept[#kept+1]=items[i] end
  return canon.object({items=canon.array(kept)})
end
M.OUTSIDE_HEAD={
  HOLD={'Auto found a configuration change made outside the app and HOLDS it: the change was not adopted, Auto is blocked and makes no switch.',
        'Auto обнаружил изменение настроек, сделанное вне приложения, и УДЕРЖИВАЕТ его: изменение не принято, Auto заблокирован и не переключает каналы.'},
  ADOPT={'Auto found a configuration change made outside the app and adopted it by itself: only Wi-Fi, DHCP, the GL DNS page or the network interface class changed. Auto continues.',
         'Auto обнаружил изменение настроек, сделанное вне приложения, и принял его сам: изменились только Wi-Fi, DHCP, страница GL DNS или класс сетевых интерфейсов. Auto продолжает работу.'},
  -- owner decision 07.11.2026: the hold ended by the owner (class RELEASE; the variant is item.release, see outside_variant)
  ['RELEASE_STOP']={'The outside-change hold ended: owner Stop. The change was not adopted and Auto is stopped.',
        'Удержание изменения, сделанного вне приложения, завершено: «Стоп» владельца. Изменение не принято, Auto остановлен.'},
  ['RELEASE_START']={'The outside-change hold ended: owner Start, new configuration accepted. Auto starts a new session with it, after the usual start checks.',
        'Удержание изменения, сделанного вне приложения, завершено: «Старт» владельца, новая конфигурация принята. Auto начинает новую сессию с ней, после обычных проверок запуска.'}}
M.OUTSIDE_TODO={
  HOLD={'What to do: check the change. If it is yours, press Stop, then Start: Start adopts the current configuration. Until then Auto stays blocked.',
        'Что сделать: проверьте изменение. Если оно ваше, нажмите «Стоп», затем «Старт»: «Старт» примет текущую конфигурацию. До этого Auto остаётся заблокированным.'},
  ADOPT={'Nothing to do.','Ничего делать не нужно.'},
  ['RELEASE_STOP']={'What to do: press Start when you want Auto to run again; Start takes the current configuration.',
        'Что сделать: когда нужно снова запустить Auto, нажмите «Старт»: «Старт» примет текущую конфигурацию.'},
  ['RELEASE_START']={'Nothing to do.','Ничего делать не нужно.'}}
M.OUTSIDE_CODE={HOLD='PAIR-OUTSIDE-CHANGE-HELD',ADOPT='PAIR-OUTSIDE-CHANGE-ADOPTED',RELEASE='PAIR-OUTSIDE-CHANGE-RELEASED'}
local function outside_variant(item) return item.decision=='RELEASE' and ('RELEASE_'..tostring(item.release)) or item.decision end
function M.outside_text(item,more,since)
  local code=M.OUTSIDE_CODE[item.decision]
  local function stamp(t) return os.date('%d.%m.%Y %H:%M',math.floor(fnum(t))) end
  local when=stamp(item.time)
  local first=stamp(since~=nil and since or item.time)
  local list={};for _,x in ipairs(item.packages) do list[#list+1]=x end
  local names=#list>0 and table.concat(list,' ') or '-'
  local head,todo=M.OUTSIDE_HEAD[outside_variant(item)],M.OUTSIDE_TODO[outside_variant(item)]
  local en={'HomenSAI Auto VPN notice: '..code_line(code,'en'),head[1],'Time: '..when,'Trigger: '..item.trigger,'Changed packages: '..names,'Class: '..item.why,todo[1]}
  local ru={'Уведомление HomenSAI Auto VPN: '..code_line(code,'ru'),head[2],'Время: '..when,'Причина: '..item.trigger,'Изменённые пакеты: '..names,'Класс: '..item.why,todo[2]}
  if more and more>0 then
    en[#en+1]=string.format('%d earlier decision(s) of this class since %s were not sent separately (at most one message per class every 10 min).',more,first)
    ru[#ru+1]=string.format('Ещё решений этого класса с %s, не отправленных отдельно: %d (не чаще одного сообщения на класс в 10 минут).',first,more)
  end
  return table.concat(en,'\n')..'\n\n'..table.concat(ru,'\n')
end
-- outside_notice(d, config, state, now) -> state
function M.outside_notice(d,config,state,now)
  local okr,ring=pcall(read_json,d,d.runtime..'/'..M.OUTSIDE_FILE,canon.object())
  local items=M.outside_items(okr and ring or nil)
  local seen_path=d.runtime..'/'..M.OUTSIDE_SEEN
  local oks,seen=pcall(read_json,d,seen_path,canon.object())
  if not oks or not is_dict(seen) then seen=canon.object() end
  local keys={};for _,x in ipairs(items) do keys[x.key]=true end
  local told=is_list(seen.done) and seen.done or {}
  local old_done={};for _,k in ipairs(told) do if type(k)=='string' and keys[k] then old_done[#old_done+1]=k end end  -- bounded by the ring
  local last=is_dict(seen.last) and seen.last or canon.object()
  local old_last={}
  for _,c in ipairs(M.OUTSIDE_CLASSES) do local v=last[c];if type(v)~='boolean' and finite(v) then old_last[c]=num(v) end end
  local done,isdone={},{}
  for _,k in ipairs(old_done) do done[#done+1]=k;isdone[k]=true end
  local stamps={};for c,v in pairs(old_last) do stamps[c]=v end
  local pending={}
  for _,x in ipairs(items) do if not isdone[x.key] then pending[#pending+1]=x end end
  -- BH-05: the age by the monotonic clock when the item has it (same boot: the ring is RAM), else by the wall clock
  local okc,clock=pcall(function() return d.clock and d.clock() or nil end)
  local mono_now=okc and mono_ok(clock) or nil
  local function age(x)
    local m=x.mono~=nil and num(x.mono) or nil
    if mono_now~=nil and m~=nil and mono_now>=m then return mono_now-m end
    return now-num(x.time)
  end
  for _,x in ipairs(pending) do if age(x)>M.OUTSIDE_MAX_AGE then done[#done+1]=x.key;isdone[x.key]=true end end
  local function store()
    local same=#done==#told
    if same then for i,k in ipairs(done) do if told[i]~=k then same=false end end end
    for _,c in ipairs(M.OUTSIDE_CLASSES) do if stamps[c]~=old_last[c] then same=false end end
    if same then return end
    local out=canon.object();for c,v in pairs(stamps) do out[c]=canon.float(v) end
    pcall(d.write,seen_path,canon.encode(canon.object({done=canon.array(done),last=out})))
  end
  local sent,failed=false,nil
  for _,cls in ipairs(M.OUTSIDE_CLASSES) do
    if failed then break end
    local group={}
    local at={}
    for i,x in ipairs(pending) do if x.decision==cls and not isdone[x.key] then group[#group+1]=x;at[x]=i end end
    -- BH2-05: equal times keep the ring (insertion) order, like Python's stable sorted(): the last recorded is the newest
    table.sort(group,function(a,b) if num(a.time)~=num(b.time) then return num(a.time)<num(b.time) end;return at[a]<at[b] end)
    local previous=stamps[cls]
    if #group>0 and not (previous~=nil and now-previous>=0 and now-previous<M.OUTSIDE_INTERVAL) then
      if sent then d.sleep(1.05) end
      d.lock(function()
        local okm,err=pcall(d.send,config,M.limited_text(M.outside_text(group[#group],#group-1,group[1].time)))
        if okm then
          for _,x in ipairs(group) do done[#done+1]=x.key;isdone[x.key]=true end
          stamps[cls]=now;sent=true
          state=with(state,{last_code='TELEGRAM-DELIVERED'})
        else
          if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
          local counter=M.failure_counter(err)
          state=with(state,{attempt=canon.float(now),last_code=err.code,retry_after=err.retry_after})
          if counter then state[counter]=fnum(get(state,counter,0))+1 end
          failed=true
        end
      end,d.runtime..'/telegram-control')
    end
  end
  store()
  return state
end

-- a12-111 rc2 (owner 01.12.2026 «ТОЛЬКО когда исчезает интернет. Когда всё работает - тишина»; telegram_what = loss): the notices of deliver run
-- SILENTLY - each one builds its text, its d.send returns at once and its ledger advances exactly as after a sent one, so nothing of this time
-- is told later in a burst; they stay in the journal, on the page and on the stick. last_code is put back (nothing was delivered). Then the
-- owner's interactive replies (ownvpn_inbox) and the module notices, where only the internet-loss ones (and OWNVPN_LOSS_KINDS) are really
-- sent. Keep the list in step with the `all` branch of deliver (a test compares the two). Twin: telegram_report._loss_round.
function M.loss_round(d,config,status,state,now,facts)
  -- a12-112: every level but «all»: the notices the level sends run as in the `all` branch (not right after a failed send), the others
  -- run silently with last_code put back (see py _loss_round)
  local function step(name,fn)
    if M.tg_sends(config,M.TG_NOTICE_CLASS[name]) then
      if num(get(state,'attempt',0))~=now then state=fn() end
      return
    end
    local before=state.last_code
    local real=d.send
    d.send=function() return nil end
    local ok,res=pcall(fn)
    d.send=real
    if not ok then error(res,0) end
    state=copy(res)
    state.last_code=before
  end
  if M.auto_advice(facts) then step('vendor_notice',function() return M.vendor_notice(d,config,status,state,now) end) end
  step('writer_notice',function() return M.writer_notice(d,config,status,state,now) end)
  if M.auto_advice(facts) then step('boot_notice',function() return M.boot_notice(d,config,state,now) end) end
  step('boot_carry_notice',function() return M.boot_carry_notice(d,config,state,now) end)
  if M.gl_only(facts) then step('lane_audit_notice',function() return M.lane_audit_notice(d,config,state,now) end) end
  step('wg_endpoint_notice',function() return M.wg_endpoint_notice(d,config,state,now,facts) end)
  if M.gl_only(facts) then step('lane_country_notice',function() return M.lane_country_notice(d,config,state,now) end) end
  if M.gl_only(facts) then step('dead_server_notice',function() return M.dead_server_notice(d,config,state,now) end) end
  if M.gl_only(facts) then step('account_notice',function() return M.account_notice(d,config,state,now) end) end
  step('ext_notice',function() return M.ext_notice(d,config,state,now) end)
  step('boot_online_notice',function() return M.boot_online_notice(d,config,state,now) end)
  if M.auto_advice(facts) then step('outside_notice',function() return M.outside_notice(d,config,state,now) end) end
  state=copy(state)
  if num(get(state,'attempt',0))==now then return state end  -- a sent notice failed: the rest waits for the next round
  pcall(M.ownvpn_inbox,d,config,now)
  return M.ownvpn_notice(d,config,state,now,facts)
end

function M.deliver(d,status,saved,now)
  d.status=status  -- the carrying tunnel is chosen from this round's profiles (d.carrier)
  if not M.valid(saved) then return canon.object({enabled=true,code='TELEGRAM-STATE-CORRUPT'}),saved,false end
  local okc,config=pcall(d.config)
  if not okc or type(config)~='table' then return canon.object({enabled=true,code='TELEGRAM-CONFIG'}),saved,false end
  if config.telegram_enabled~='1' then return canon.object({enabled=false}),saved,false end
  if not chat_ok(config.telegram_chat) or not token_ok(config.telegram_token) then return canon.object({enabled=true,code='TELEGRAM-CONFIG'}),saved,false end
  local fingerprint=d.sha256(config.telegram_chat)
  local state=copy(saved)
  if state.config_fingerprint~=nil and state.config_fingerprint~=fingerprint then state=canon.object() end
  state.config_fingerprint=fingerprint
  local okr,request=pcall(read_json,d,d.runtime..'/telegram-retry.json',canon.object())
  if not okr then error(request,0) end
  if is_dict(request) and truthy(request.id) and request.id~=state.retry_nonce then
    state.uncertain=canon.object();state.retry_nonce=request.id;state.retry_handled=canon.float(now)
  end
  local okp,jobs,prepared,public=pcall(M.prepare,config,state,now)
  if not okp then return canon.object({enabled=true,code='TELEGRAM-CONFIG'}),state,false end
  state=prepared
  public.enabled=true;public.last_sent=get(state,'confirmed_at',get(state,'sent',0));public.uncertain_reports=count(dict(get(state,'uncertain',canon.object())))
  if fnum(get(state,'sent',0))>now+5 then return with(public,{code='TELEGRAM-CLOCK-BACKWARD'}),state,false end
  local remaining=fnum(get(state,'retry_after',300))-(now-fnum(get(state,'attempt',0)))
  if remaining>0 and truthy(get(state,'attempt',0)) then
    return with(public,{code=get(state,'last_code','TELEGRAM-RETRY'),retry_in=math.ceil(remaining)}),state,false
  end
  -- a12-103 (owner 28.11.2026 «Telegram по режиму»): the mode of this round decides which notices fit it (twin of telegram_report.deliver)
  local facts=M.mode_facts(d)
  local level=M.telegram_what(config)
  local loss=level~='all'
  if loss then state=M.loss_round(d,config,status,state,now,facts)  -- a12-111 rc2 / a12-112: the owner's level sends only its classes
  else
  if M.auto_advice(facts) then state=M.vendor_notice(d,config,status,state,now) end
  if num(get(state,'attempt',0))~=now then state=M.writer_notice(d,config,status,state,now) end  -- R3; not right after a failed notice
  if num(get(state,'attempt',0))~=now and M.auto_advice(facts) then state=M.boot_notice(d,config,state,now) end  -- ROADMAP 21; not right after a failed notice
  if num(get(state,'attempt',0))~=now then state=M.boot_carry_notice(d,config,state,now) end
  if num(get(state,'attempt',0))~=now and M.gl_only(facts) then state=M.lane_audit_notice(d,config,state,now) end  -- a12-18: one message per new lanes finding
  if num(get(state,'attempt',0))~=now then state=M.wg_endpoint_notice(d,config,state,now,facts) end  -- a12-59: pool end_point of a GL WireGuard peer
  if num(get(state,'attempt',0))~=now and M.gl_only(facts) then state=M.lane_country_notice(d,config,state,now) end  -- a12-19: one message per lane country change
  if num(get(state,'attempt',0))~=now and M.gl_only(facts) then state=M.dead_server_notice(d,config,state,now) end  -- a12-66: one message per dead server, once a day
  if num(get(state,'attempt',0))~=now and M.gl_only(facts) then state=M.account_notice(d,config,state,now) end  -- a12-70: one message per account session limit suspicion
  if num(get(state,'attempt',0))~=now then state=M.ext_notice(d,config,state,now) end  -- a12-70/-71: external causes, once a day per pattern
  if num(get(state,'attempt',0))~=now then pcall(M.ownvpn_inbox,d,config,now) end  -- a12-111: the owner's answers about a waiting USB stick
  if num(get(state,'attempt',0))~=now then state=M.ownvpn_notice(d,config,state,now,facts) end  -- own VPN stage Б part 5: «Own VPN» («Свой VPN») events
  if num(get(state,'attempt',0))~=now then state=M.boot_online_notice(d,config,state,now) end  -- a12-18: internet for the devices N s after power-on  -- alpha12-8: ONE message per power-cut boot; not right after a failed notice
  if num(get(state,'attempt',0))~=now and M.auto_advice(facts) then state=M.outside_notice(d,config,state,now) end  -- not right after a failed VENDOR-BUSY notice
  end
  local keep,quiet={},{}
  for _,job in ipairs(jobs) do if M.tg_report_quiet(level,job) then quiet[#quiet+1]=job else keep[#keep+1]=job end end
  if #quiet>0 then  -- a12-111 rc2 / a12-112: the reports the level does not send stay silent - their schedule advances (no burst after a switch back)
    local keys=copy(dict(get(state,"period_keys",canon.object())))
    for _,job in ipairs(quiet) do
      keys[job.kind]=job.key
      if job.kind=="interval" then state.sent=canon.float(now) end
    end
    state.period_keys=keys
    jobs=keep
  end
  if #jobs==0 then
    if truthy(state.uncertain) then public.code='TELEGRAM-DELIVERY-UNKNOWN' end
    return public,state,false
  end
  local sent=false
  local items=M.parse_items(config.telegram_items)
  local result
  d.lock(function()
    for index,job in ipairs(jobs) do
      if index>1 then d.sleep(1.05) end
      state=with(state,{attempt=canon.float(now)})
      local okf,text=pcall(function()
        local body
        if job.kind=='interval' then
          -- a12-32: the UI language is asked only when the error table is on the router (Python: report_language)
          local okl,lang=pcall(function() return require('errdb').available() and d.language and d.language() or nil end)
          local own=nil
          if M.mode_class_of(facts)=='own' then  -- a12-108 tg: the «Own VPN» section (tg_own, the owner's layout; see py deliver)
            local oko,lines=pcall(function()
              local O=require('tg_own')
              return O.report_lines(own_reader(d),M.own_context(d,now,facts),(okl and lang) or 'en',O.layout_of(config.telegram_layout),own_line,job.minutes)
            end)
            if oko and type(lines)=='table' then own=lines end
          end
          body=M.format_report(status,job.minutes,now,items,okl and lang or nil,own)
          if items.delta then body=body..'\n'..table.concat(M.delta_lines(status,state,now),'\n') end
          body='Report id: '..job.key..'\n'..body
        else body=M.format_period(status,job,now,items) end
        return M.mode_framed(d,body,facts,true)  -- a12-103: the mode line + the note that the GL lines are not the current VPN
      end)
      if not okf then
        state.last_code='TELEGRAM-FORMAT-FAILED'
        result={with(public,{code='TELEGRAM-FORMAT-FAILED'}),state,sent};return
      end
      local oks,err=pcall(d.send,config,M.limited_text(text))
      if not oks then
        if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
        state.last_code=err.code;state.retry_after=err.retry_after
        local counter=M.failure_counter(err)
        if counter then state[counter]=fnum(get(state,counter,0))+1 end
        if err.uncertain then
          local uncertain=copy(dict(get(state,'uncertain',canon.object())));uncertain[job.key]=canon.float(now)
          state.uncertain=sort_uncertain(uncertain)
        end
        result={with(public,{code=err.code,last_sent=get(state,'sent',0),uncertain_reports=count(dict(get(state,'uncertain',canon.object())))}),state,sent};return
      end
      local keys=copy(dict(get(state,'period_keys',canon.object())));keys[job.kind]=job.key;state.period_keys=keys
      local confirmed=canon.float(d.wall())
      state.sent=confirmed;state.confirmed_at=confirmed;state.last_code='TELEGRAM-DELIVERED';state.retry_after=300
      state.snapshot=M.traffic_snapshot(status,now)
      state.confirmed_reports=fnum(get(state,'confirmed_reports',0))+1;sent=true
    end
  end,d.runtime..'/telegram-control')
  if result then return result[1],result[2],result[3] end
  return with(public,{last_sent=get(state,'confirmed_at',now),uncertain_reports=count(dict(get(state,'uncertain',canon.object())))}),state,sent
end

------------------------------------------------------------------------------------------------------
-- rpc telegram_retry / telegram_test
------------------------------------------------------------------------------------------------------
-- retry_unknown(d) -> reply, or nil when the (non-blocking) control lock was busy
function M.retry_unknown(d)
  if not d.allow('telegram_retry',10,d.wall()) then return canon.object({queued=false,code='RPC-RATE-LIMIT'}) end
  local locked=d.lock(function()
    d.write(d.runtime..'/telegram-retry.json',canon.encode(canon.object({id=d.uuid(),time=canon.float(d.wall())})))
  end,d.runtime)
  if not locked then return nil end
  return canon.object({queued=true,may_duplicate_uncertain_delivery=true})
end

function M.send_test(d)
  local _,reply=d.lock(function()
    local now=d.wall();local path=d.runtime..'/telegram-test.json'
    local old=read_json(d,path,canon.object())
    if now-fnum(get(dict(old),'attempt',0))<60 then return canon.object({delivered=false,code='TELEGRAM-TEST-RATE-LIMIT'}) end
    local okc,config=pcall(d.config)
    if not okc or type(config)~='table' then return canon.object({delivered=false,code='TELEGRAM-CONFIG'}) end
    d.write(path,canon.encode(canon.object({attempt=canon.float(now)})))
    local lang=config.appearance_language  -- a12-112: the page language from the same config snapshot (see py send_test)
    if M.TEST_TEXTS[lang]==nil then lang='en' end
    local oks,err=pcall(d.send,config,M.TEST_TEXTS[lang]..'\n'..code_line('TELEGRAM-TEST-DELIVERED',lang))
    if not oks then
      if not M.is_delivery_error(err) then err=delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true) end
      return canon.object({delivered=false,code=err.code,uncertain=err.uncertain})
    end
    d.write(path,canon.encode(canon.object({attempt=canon.float(now),confirmed=canon.float(d.wall())})))
    return canon.object({delivered=true,code='TELEGRAM-TEST-DELIVERED'})
  end,d.runtime..'/telegram-control')
  return reply
end

------------------------------------------------------------------------------------------------------
-- the sender: curl with the bot URL in a 0600 config file (never on a command line), JSON body from a file
------------------------------------------------------------------------------------------------------
-- curl exit codes of a certificate that cannot be verified (Python: SSLCertVerificationError -> TELEGRAM-TLS)
M.CURL_CERT={[51]=true,[60]=true}
M.CURL_DNS={[6]=true}
function M.classify(exit,http,body)
  if M.CURL_CERT[exit] then error(delivery_error('TELEGRAM-TLS'),0) end
  if M.CURL_DNS[exit] then error(delivery_error('TELEGRAM-DNS'),0) end
  if exit~=0 or not http then error(delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true),0) end
  if http<200 or http>=300 then error(M.rejection(http),0) end
  if body==nil or #body>65536 then error(delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true),0) end
  local ok,result=pcall(canon.decode,body)
  if not ok or not is_dict(result) then error(delivery_error('TELEGRAM-DELIVERY-UNKNOWN',true),0) end
  if result.ok~=true then
    local parameters=result.parameters
    local delay=is_dict(parameters) and parameters.retry_after or 300
    if delay==nil then delay=300 end
    local code=result.error_code
    error(M.rejection(type(code)=='number' and code or -1,(type(delay)=='number' and delay%1==0) and delay or 300),0)
  end
  local r=result.result  -- security review 111 L-1: the id of the sent message (see py send_message)
  local mid=is_dict(r) and num(r.message_id) or nil
  if mid~=nil and mid==math.floor(mid) and mid>0 and mid<2^52 then return true,mid end
  return true
end

-- Egress (owner decision 10.11.2026): the carrying tunnel and the name lookup. Twin: telegram_report.carrier / resolve.
-- The pair's kernel role (selected_policy.role of pair-auto-state.json) is only the PREFERENCE; whichever profile is chosen,
-- it must be active (an interface), without a probe code, and probe.route_binding must return a valid device (+fwmark)
-- right now. No such tunnel -> nil -> TELEGRAM-VPN-WAIT. The lookup is DNS over HTTPS to dns.google (8.8.8.8, pinned like
-- the probes' DoH target) through the same device: the system resolver is never asked.
M.DOH_HOST='dns.google';M.DOH_ADDRESS='8.8.8.8'
M.API_HOST='api.telegram.org'
function M.carrier_order(profiles,role)
  local first,rest={},{}
  for _,p in ipairs(profiles) do
    if is_dict(p) and truthy(get(p,'interface')) and not truthy(get(p,'code')) then
      if role~=nil and p.role==role then first[#first+1]=p else rest[#rest+1]=p end
    end
  end
  for _,p in ipairs(rest) do first[#first+1]=p end
  return first
end
-- pick_carrier(profiles, role, route_binding) -> {device=,mark=} | nil
function M.pick_carrier(profiles,role,route_binding)
  for _,p in ipairs(M.carrier_order(profiles,role)) do
    local ok,binding=pcall(route_binding,p.interface)
    if ok and type(binding)=='table' and (binding.code==nil or binding.code==NULL) and type(binding.device)=='string'
       and string.find(binding.device,'^[A-Za-z0-9_.:-]+$') and #binding.device<=15 then
      return {device=binding.device,mark=num(binding.mark),profile=p.id}
    end
  end
  return nil
end
-- a12-97 T1 (owner rule 10.11 stays: only through a VPN tunnel, never the WAN): in «Свой VPN» the GL profiles are down and the module's
-- devices are unknown to netifd, so pick_carrier found nothing and every message waited (TELEGRAM-VPN-WAIT) until a return to GL. The
-- module writes <ram>/egress.json every tick ({v, up, devs: [{dev, tunnel, role, ok}]}, up/ok = /proc/uptime): a device is used only
-- when its name is a module tunnel (ovwN WireGuard, ovoN OpenVPN), the file and its ok stamp are at most EGRESS_FRESH s old by this
-- router's uptime (a stamp from the future by more than 5 s is refused). Twin: telegram_report.egress_carrier.
M.OWNVPN_EGRESS='/var/run/homensai-ov/egress.json'
M.EGRESS_FRESH=90
function M.egress_dev(dev)
  return type(dev)=='string' and (string.find(dev,'^ovw%d%d?$')~=nil or string.find(dev,'^ovo%d%d?$')~=nil)
end
local function fresh_up(v,now) return finite(v) and num(v)<=now+5 and now-num(v)<=M.EGRESS_FRESH end
-- egress_carrier(text, now uptime) -> {device=, mark=0, profile='own:<tunnel>'} | nil
function M.egress_carrier(text,now)
  if type(text)~='string' or #text>16384 or not finite(now) then return nil end
  now=num(now)
  local ok,data=pcall(canon.decode,text)
  if not ok or not is_dict(data) or not canon.is_array(data.devs) or not fresh_up(data.up,now) then return nil end
  for _,e in ipairs(data.devs) do
    if is_dict(e) and M.egress_dev(e.dev) and fresh_up(e.ok,now) then
      local tunnel=type(e.tunnel)=='string' and string.find(e.tunnel,'^[A-Za-z0-9_.-]+$') and #e.tunnel<=31 and e.tunnel or '?'
      return {device=e.dev,mark=0,profile='own:'..tunnel}
    end
  end
  return nil
end
-- a public unicast IPv4 (the lookup result must never steer the message to a local or special address)
function M.public_ipv4(text)
  if type(text)~='string' then return false end
  local a,b,c,e=string.match(text,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
  if not a then return false end
  a,b,c,e=tonumber(a),tonumber(b),tonumber(c),tonumber(e)
  if a>255 or b>255 or c>255 or e>255 then return false end
  if a==0 or a==10 or a==127 or a>=224 or (a==169 and b==254) or (a==172 and b>=16 and b<=31) or (a==192 and b==168)
     or (a==100 and b>=64 and b<=127) then return false end
  return true
end
-- the first A record of a dns.google JSON answer, or nil
function M.doh_address(body)
  if type(body)~='string' or #body>32768 then return nil end
  local ok,result=pcall(canon.decode,body)
  if not ok or not is_dict(result) or result.Status~=0 or not is_list(result.Answer) then return nil end
  for _,answer in ipairs(result.Answer) do
    if is_dict(answer) and answer.type==1 and M.public_ipv4(answer.data) then return answer.data end
  end
  return nil
end
function M.resolve_through(d,binding,base)
  local body,code=base..'.dns',base..'.dnscode'
  local ok,address=pcall(function()
    local argv={d.curl or M.CURL,'-q','-s','--http1.1','--proto','=https','--max-redirs','0','--connect-timeout','5','-m','8',
      '--max-filesize','32768','--interface',binding.device,'--resolve',M.DOH_HOST..':443:'..M.DOH_ADDRESS,
      '-H','Accept: application/dns-json','-o',body,'-w','%{http_code}',
      'https://'..M.DOH_HOST..'/resolve?name='..M.API_HOST..'&type=A'}
    local exit=d.exec_curl(argv,code)
    local http=tonumber(string.match(d.read(code) or '','^(%d%d%d)'))
    if exit~=0 or http~=200 then return nil end
    return M.doh_address(d.read(body))
  end)
  for _,path in ipairs({body,code}) do d.remove(path) end
  if not ok or not address then error(delivery_error('TELEGRAM-DNS'),0) end
  return address
end

-- a12-103 (owner 28.11.2026 23:00 «Telegram по режиму»): every message names the mode that runs now (tg_mode), right after its code line;
-- a text that already carries a mode line is left as it is; never fails the send. Twin of telegram_report.mode_framed / mode_facts /
-- gl_only / auto_advice.
function M.mode_facts(d)
  local ok,f=pcall(function() return require('tg_mode').current(d) end)
  if ok then return f end
  return nil
end
function M.mode_framed(d,text,facts,report)
  local ok,out=pcall(function() return require('tg_mode').frame(text,facts or M.mode_facts(d),report) end)
  if ok and type(out)=='string' then return out end
  return text
end
function M.mode_class_of(facts)
  local ok,c=pcall(function() return require('tg_mode').mode_class(facts) end)
  if ok then return c end
  return nil
end
function M.gl_only(facts) local c=M.mode_class_of(facts);return c=='gl' or c==nil end
function M.auto_advice(facts) return M.gl_only(facts) and not (type(facts)=='table' and facts.auto=='off') end

function M.send_message(d,config,text)
  local token,chat=config.telegram_token,config.telegram_chat
  if not token_ok(token) or not chat_ok(chat) then error(delivery_error('TELEGRAM-CONFIG'),0) end
  -- no carrying tunnel: not one process, not one packet (no curl, no lookup)
  local okb,binding=pcall(function() return d.carrier and d.carrier() or nil end)
  if not okb or type(binding)~='table' then error(M.vpn_wait(),0) end
  local base=d.runtime..'/.telegram-'..canon.unique()
  local cfg,payload,body,code=base..'.cfg',base..'.json',base..'.body',base..'.code'
  local ok,err=pcall(function()
    local address=M.resolve_through(d,binding,base)
    d.write_private(cfg,'url = "https://api.telegram.org/bot'..token..'/sendMessage"\n')
    d.write_private(payload,canon.encode(canon.object({chat_id=chat,text=M.limited_text(M.mode_framed(d,text))})))
    local exit=d.exec_curl({d.curl or M.CURL,'-q','-s','--proto','=https','--max-redirs','0','--connect-timeout','10','-m','15',
      '--max-filesize','65536','--interface',binding.device,'--resolve',M.API_HOST..':443:'..address,
      '-K',cfg,'-H','Content-Type: application/json','--data-binary','@'..payload,'-o',body,'-w','%{http_code}'},code)
    local http=tonumber(string.match(d.read(code) or '','^(%d%d%d)'))
    if http==0 then http=nil end
    local _,mid=M.classify(exit,http,d.read(body))
    return mid
  end)
  for _,path in ipairs({cfg,payload,body,code}) do d.remove(path) end
  if not ok then error(err,0) end
  return err  -- security review 111 L-1: the sent message id (nil when unknown)
end

------------------------------------------------------------------------------------------------------
-- router deps and the command line
------------------------------------------------------------------------------------------------------
M.CONFIG_KEYS={'telegram_enabled','telegram_token','telegram_chat','telegram_interval','telegram_schedule','telegram_hour',
  'telegram_weekly','telegram_monthly','telegram_items','telegram_layout','telegram_what','appearance_language'}  -- a12-108 tg: + the message layout; a12-111 rc2: + what is sent (all | loss)
local function quote(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('telegram: unsafe command argument',0) end
  return "'"..arg.."'"
end
function M.router(options)
  options=options or {}
  local pause=require('speed_pause')
  local mio=options.io or require('monitor_io')
  local d=pause.router({runtime=options.runtime,persist=options.persist,io=mio})
  -- the control lock of a directory (RUNTIME or RUNTIME/telegram-control), blocking like Python's control_lock
  d.lock=options.lock or function(fn,directory)
    os.execute('mkdir -p '..quote(directory)..' && chmod 700 '..quote(directory))
    local results={require('control').lock(fn,directory)};return true,unpack(results)
  end
  -- telegram_private.lua in this process: the credentials stay in memory, never in a reply
  d.config=options.config or function()
    local c=require('uci').cursor()
    local s=c:get_all('homensai_vpn','main') or {}
    local out={}
    for _,key in ipairs(M.CONFIG_KEYS) do local v=s[key];out[key]=type(v)=='string' and v or '' end
    return out
  end
  -- created 0600 before anything is written into it (umask in the creating shell)
  function d.write_private(path,text)
    os.execute('umask 077 && : >'..quote(path))
    local f=assert(io.open(path,'wb'))
    assert(f:write(text));f:close()
  end
  function d.exec_curl(argv,output)
    local parts={};for i,a in ipairs(argv) do parts[i]=quote(a) end
    local status=output..'.st'
    os.execute(table.concat(parts,' ')..' >'..output..' 2>/dev/null </dev/null'..require('speed').closing(mio)..'; echo $? >'..status)
    local text=d.read(status);os.remove(status)
    return tonumber(string.match(text or '','^(%d+)')) or 255
  end
  -- the carrying tunnel: the verified binding of a working profile (status of this round, else the monitor's status.json)
  d.kernel_role=options.kernel_role or function()
    local okr,text=pcall(d.read,d.persist..'/pair-auto-state.json')
    if not okr or type(text)~='string' then return nil end
    local okd,envelope=pcall(canon.decode,text)
    local data=okd and is_dict(envelope) and envelope.data or nil
    local selected=is_dict(data) and data.selected_policy or nil
    local role=is_dict(selected) and selected.role or nil
    return (role=='source' or role=='target') and role or nil
  end
  -- a12-97 T1: the module's live tunnel of «Свой VPN» (its egress file, uptime-fresh), nil when the module does not carry
  d.own_egress=options.own_egress or function()
    local okr,text=pcall(d.read,M.OWNVPN_EGRESS)
    if not okr or type(text)~='string' then return nil end
    local okc,now=pcall(d.clock)
    if not okc then return nil end
    return M.egress_carrier(text,now)
  end
  d.carrier=options.carrier or function()
    local oko,own=pcall(d.own_egress)  -- a12-97 T1: «Свой VPN» carries -> its tunnel (GL's profiles are down then)
    if oko and type(own)=='table' then return own end
    local status=d.status
    if not is_dict(status) then
      local okr,text=pcall(d.read,d.runtime..'/status.json')
      local okd,decoded=false,nil
      if okr and type(text)=='string' then okd,decoded=pcall(canon.decode,text) end
      status=okd and is_dict(decoded) and decoded or canon.object()
    end
    local profiles=get(status,'profiles',{})
    if not is_list(profiles) then return nil end
    local okk,role=pcall(d.kernel_role)
    return M.pick_carrier(profiles,okk and role or nil,function(logical) return require('probe').route_binding(mio,logical) end)
  end
  d.send=options.send or function(config,text) return M.send_message(d,config,text) end
  -- the UI language the owner chose (uci appearance_language, setup_config): 'en', 'ru' or nil (unset: both languages are sent)
  d.language=options.language or function()
    local v=require('uci').cursor():get('homensai_vpn','main','appearance_language');return (v=='en' or v=='ru') and v or nil
  end
  d.clock=options.clock or function() return require('runner').clock() end  -- BH-05: /proc/uptime
  function d.uuid() return require('auto_control').uuid_hex() end
  function d.allow(key,interval,now)
    return require('setup').allow({runner=mio,runtime=d.runtime},key,interval,now)
  end
  for key,value in pairs(options.overrides or {}) do d[key]=value end
  return d
end

-- `lua telegram.lua deliver <input.json> <output.json>`: one delivery round of the monitor, in a child process.
-- `lua telegram.lua call telegram_test|telegram_retry`: the rpcd dispatcher's Lua path (prints one JSON line).
-- One round on the monitor's job files: the child saves a changed sender state itself (agent.py's telegram_collect
-- did it in the monitor), so a monitor restart during a send never loses a confirmed delivery.
-- stored: true (saved), false (TELEGRAM-STATE-WRITE-FAILED), null (unchanged).
function M.deliver_files(d,input_path,output_path)
  local job='^'..string.gsub(d.runtime,'[%-%.]','%%%0')..'/telegram%-job%-[0-9a-f-]+%.'
  if not string.find(input_path,job..'in%.json$') or not string.find(output_path,job..'out%.json$') then return false end
  local input=canon.decode(d.read(input_path) or 'null')
  local public,saved,sent=M.deliver(d,input.status,input.saved,num(input.now))
  local stored=NULL
  if not require('speed_pause').equal(saved,input.saved) then stored=pcall(M.save_state,d,saved) end
  d.write(output_path,canon.encode(canon.object({public=public,saved=saved,sent=sent and true or false,stored=stored})))
  return true
end

function M.main(argv)
  local okn,nixio=pcall(require,'nixio')
  if okn and type(nixio)=='table' and nixio.setenv then nixio.setenv('TZ',require('monitor_io').TZ) end
  local d=M.router({})
  if argv[1]=='deliver' and argv[2] and argv[3] then return M.deliver_files(d,argv[2],argv[3]) and 0 or 2 end
  if argv[1]=='call' and (argv[2]=='telegram_test' or argv[2]=='telegram_retry' or argv[2]=='telegram_find_chat') then
    local text=io.read('*a') or ''
    local ok,arguments=pcall(require('rpc').decode_request,text)
    local reply
    if not ok then reply=canon.object({error=require('rpc').code_of(arguments)})
    elseif next(arguments)~=nil then reply=canon.object({error='RPC-UNEXPECTED-ARGS'})
    elseif argv[2]=='telegram_test' then reply=M.send_test(d)
    elseif argv[2]=='telegram_find_chat' then reply=M.find_chat(d)  -- a12-112
    else reply=M.retry_unknown(d) end
    io.write(canon.encode(reply),'\n')
    return 0
  end
  return 2
end

if arg and arg[0] and string.find(arg[0],'telegram%.lua$') and arg[1] then os.exit(M.main(arg)) end

return M
