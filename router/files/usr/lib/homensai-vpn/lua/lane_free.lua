-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- lane_free.lua: Lanes, the free route BEHAVIOUR glue (a12-19, owner spec 12.11.2026). Lua twin of lane_free.py (shared
-- cases router/tests/lane_free_cases.json; the rules are documented there). Pure logic, no I/O: the free route settings of
-- a lane, its any-country pool, the level-1 server move inside its own tunnel (applied only through lane_dispatch ->
-- lane_apply -> the Auto supervisor), the level-2 donor DECISION (FREE-ROUTE-L2-PENDING, nothing applied), the check
-- address command and verdict, the journal line and the Telegram text.
local canon=require('canon')
local fr=require('free_route')
local frb=require('free_route_borrow')
local M={}
local NULL=canon.null
M.L2_PENDING=fr.L2_PENDING
M.COUNTRY_CHANGED='LANE-COUNTRY-CHANGED'
M.CHECK_BLOCKED='LANE-CHECK-BLOCKED'
M.URL_MAX=200;M.CHECK_SECONDS=8;M.CHECK_MAX_BYTES=65536;M.SMALL_BODY=256
M.BLOCK_WORDS={'not available in your country','not available in your region','unavailable in your country',
  'unavailable in your region','not available in your location','blocked in your country','geo-restricted',
  'geoblocked','access denied','недоступен в вашей стране','недоступно в вашей стране','доступ ограничен'}
local TELEGRAM={ru={'HomenSAI Auto VPN: полоса {n}: страна выхода сменилась {a} → {b} (свой сервер недоступен)','Сервер: {s}','Код {k}.'},
  en={'HomenSAI Auto VPN: lane {n}: the exit country changed {a} → {b} (own server unavailable)','Server: {s}','Code {k}.'}}

local function is_dict(v) return type(v)=='table' and v~=NULL and not canon.is_array(v) and not canon.is_float(v) and (canon.is_object(v) or next(v)~=nil) end
local function dict(v) if is_dict(v) then return v end;return {} end
local function list(v) if type(v)=='table' and v~=NULL and not canon.is_float(v) and not canon.is_object(v) then return v end;return {} end
local function int(v) if type(v)=='number' and v==math.floor(v) and v>-2^53 and v<2^53 then return v end;return nil end
local function str(v) return type(v)=='string' end
local function show(v) if v==nil or v==NULL then return 'None' end;if type(v)=='number' and v==math.floor(v) then return string.format('%d',v) end;return tostring(v) end
local function fill(t,f) return (string.gsub(t,'{(%a)}',function(k) return f[k] end)) end

-- the check address grammar of lane_free.py (_URL): http(s)://host[:port][/printable ASCII]
local function url_ok(u)
  if not str(u) or #u>M.URL_MAX then return false end
  local rest=string.match(u,'^https?://(.*)$')
  if rest==nil then return false end
  local host,tail=string.match(rest,'^([A-Za-z0-9%.%-]+)(.*)$')
  if host==nil then return false end
  local port,after=string.match(tail,'^:(%d+)(.*)$')
  if port~=nil then if #port>5 then return false end;tail=after end
  if tail=='' then return true end
  return string.find(tail,'^/[!-~]*$')~=nil
end

function M.free_settings(settings,lane_id)
  local ld=require('lane_dispatch')
  settings=dict(settings)
  local level,url,purpose=0,'',''
  for i,row in ipairs(list(settings.lanes_config)) do
    if i>64 then break end
    if is_dict(row) and int(row.lane_id)~=nil and show(row.lane_id)==tostring(lane_id) then
      local f=int(row.free_route);if f==0 or f==1 or f==2 then level=f end
      if url_ok(row.check_url) then url=row.check_url end
      purpose=M.purpose(row.purpose)
      break
    end
  end
  return {free_route=level,stable_confirmed=level>0,character=ld.character(settings,lane_id),check_url=url,purpose=purpose}
end

-- the owner's lane name of the wizard (at most 160 bytes, no control characters), else '' (lane_free._purpose)
function M.purpose(v)
  if not str(v) or #v>160 or string.find(v,'[%z\1-\31\127]') then return '' end
  return v
end

-- the lanes view with each lane's purpose from settings.lanes_config (lane_free.name_purposes); in place
function M.name_purposes(view,settings)
  local names={}
  for i,row in ipairs(list(dict(settings).lanes_config)) do
    if i>64 then break end
    if is_dict(row) and int(row.lane_id)~=nil and M.purpose(row.purpose)~='' and names[row.lane_id]==nil then names[row.lane_id]=row.purpose end
  end
  for _,lane in ipairs(list(dict(view).lanes)) do
    if is_dict(lane) and int(lane.lane_id)~=nil and names[lane.lane_id]~=nil then lane.purpose=names[lane.lane_id] end
  end
  return view
end

function M.pool_of(lanes,lane_id)
  local out={wireguard={},openvpn={}}
  for _,lane in ipairs(list(lanes)) do
    if is_dict(lane) and show(lane.lane_id)~=tostring(lane_id) then
      for _,p in ipairs(list(lane.protocols)) do
        if is_dict(p) and out[p.protocol or ''] then
          for _,s in ipairs(list(p.servers)) do if is_dict(s) then local t=out[p.protocol];t[#t+1]=s end end
        end
      end
    end
  end
  return out
end

function M.free_move(lane,lanes,frs,carrying,now,skip_country)
  if not is_dict(lane) or not is_dict(carrying) or (dict(frs).free_route or 0)<1 then return nil end
  local l={};for k,v in pairs(lane) do l[k]=v end;l.pool=M.pool_of(lanes,lane.lane_id)
  local plan=fr.plan(l,nil,frs,now)
  if plan.level<1 then return nil end
  local cur=nil
  for _,s in ipairs(list(carrying.servers)) do if is_dict(s) and s.current==true then cur=s;break end end
  if cur==nil or not str(cur.profile) then return nil end
  local chain={};for _,r in ipairs(plan.order) do if r.source=='chain' then chain[#chain+1]=r end end
  local home=fr.lane_country(frs,lane,chain)
  for _,r in ipairs(plan.order) do
    if r.alive==true and r.protocol==carrying.protocol and str(r.profile) and r.profile~='' and r.profile~=cur.profile
       and not (skip_country and skip_country~='' and r.country==skip_country) then
      local change=NULL
      if home~='' and r.country~='' and r.country~=home then change=canon.object({from=home,to=r.country}) end
      return {from=cur.profile,to=r.profile,country_change=change,free_route=plan.level}
    end
  end
  return nil
end

function M.borrow(view,settings,now)
  local ld=require('lane_dispatch')
  local lanes={};for _,l in ipairs(list(dict(view).lanes)) do if is_dict(l) then lanes[#lanes+1]=l end end
  local own,any=canon.object({}),false
  for _,lid in ipairs(ld.chosen(settings)) do
    local f=M.free_settings(settings,lid)
    own[lid]=canon.object({free_route=f.free_route,stable_confirmed=f.stable_confirmed,character=f.character})
    if f.free_route==2 then any=true end
  end
  if not any then return nil end
  for _,l in ipairs(lanes) do
    local lid=show(l.lane_id)
    if own[lid]==nil then own[lid]=canon.object({free_route=0,character=ld.character(settings,lid)}) end
  end
  local out=frb.borrow(canon.array(lanes),canon.object({measured=NULL,rows=canon.array({})}),canon.object({lanes=own}),now)
  out.applied=M.L2_PENDING
  return out
end

function M.check_argv(url,device)
  if not url_ok(url) or not str(device) or #device<1 or #device>15 or not string.find(device,'^[A-Za-z0-9_%.%-]+$') then return nil end
  return {'curl','-q','-s','--proto','=http,https','--max-redirs','0','--interface',device,'--connect-timeout','4',
    '-m',tostring(M.CHECK_SECONDS),'-r','0-'..tostring(M.CHECK_MAX_BYTES-1),'-A','HomenSAI-AutoVPN-check','-w','\\n%{http_code} %{size_download}',url}
end

function M.check_verdict(text)
  if not str(text) then return {state='unknown',http=NULL,bytes=NULL} end
  local at=nil;local i=0
  while true do local j=string.find(text,'\n',i+1,true);if not j then break end;at=j;i=j end
  local body,tail
  if at then body,tail=string.sub(text,1,at-1),string.sub(text,at+1) else body,tail='',text end
  local code,size=string.match(tail,'^%s*(%d%d%d) (%d+)%s*$')
  if not code or #size>10 then return {state='unknown',http=NULL,bytes=NULL} end
  code,size=tonumber(code),tonumber(size)
  local low=string.lower(body)
  local state
  if code==403 or code==451 then state='blocked'
  elseif code>=200 and code<300 then
    state='ok'
    if size<M.SMALL_BODY then state='blocked' else for _,w in ipairs(M.BLOCK_WORDS) do if string.find(low,w,1,true) then state='blocked';break end end end
  elseif code>=300 and code<400 then state='ok'
  else state='unknown' end
  return {state=state,http=code,bytes=size}
end

local function name(lane_id,purpose) if str(purpose) and purpose~='' then return '«'..purpose..'»' end;return show(lane_id) end

function M.log_line(lane_id,change,server_line,check,purpose)
  change=dict(change)
  local function q(v) if str(v) and v~='' then return v end;return '?' end
  local named=M.purpose(purpose)~='' and (' «'..purpose..'»') or ''
  local line=M.COUNTRY_CHANGED..': lane '..show(lane_id)..named..': exit country '..q(change.from)..' -> '..q(change.to)..' (own servers unavailable), server '..q(server_line)
  if is_dict(check) and check.state=='blocked' then
    line=line..'; '..M.CHECK_BLOCKED..': the check address is blocked in '..q(change.to)..' (HTTP '..show(check.http)..', '..show(check.bytes)..' bytes)'
  end
  return line
end

-- a12-54: the code as the database line (errdb.code_line); the bare code when the table is not on this machine.
local function code_line(code,lang)
  local ok,out=pcall(function() return require('errdb').code_line(code,lang) end)
  if ok then return out end
  return code
end

function M.telegram_text(lane_id,purpose,change,server_line,lang)
  change=dict(change)
  local function q(v) if str(v) and v~='' then return v end;return '?' end
  local function block(l)
    local t=TELEGRAM[l]
    return fill(t[1],{n=name(lane_id,purpose),a=q(change.from),b=q(change.to)})..'\n'..fill(t[2],{s=q(server_line)})..'\n'..fill(t[3],{k=code_line(M.COUNTRY_CHANGED,l)})
  end
  if lang=='ru' or lang=='en' then return block(lang) end
  return block('en')..'\n\n'..block('ru')
end

-- the server display line (server_place.id_line, EN) of a profile line of the lane's protocol (lane_free.server_line)
function M.server_line(io_,protocol,line)
  if not str(line) or (protocol~='openvpn' and protocol~='wireguard') then return '' end
  local _,g,p=string.match(line,'^(([0-9]+)_([0-9]+))$')
  if not g or #g>9 or #p>9 then return '' end
  local pid=protocol=='openvpn' and ('openvpn:'..g..'_'..p) or ('wireguard:peer_'..p)
  local sp=require('server_place')
  local okp,pick=pcall(function() return canon.decode(io_.read(io_.runtime..'/server-pick.json') or 'null') end)
  if not okp then pick=nil end
  local okl,places=pcall(sp.places)
  return sp.id_line(okl and places or nil,pick,pid,'en')
end

-- after a verified (DONE) free-route server move with a country change: the check address once and the journal line
function M.after_apply(io_,done,row,verify)
  local change=is_dict(row) and row.country_change or nil
  if not is_dict(done) or done.phase~='DONE' or not is_dict(change) then return done,nil end
  verify=dict(verify)
  local line=M.server_line(io_,verify.protocol,row.to)
  local check=nil
  local argv=(str(row.check_url) and row.check_url~='') and M.check_argv(row.check_url,verify.interface) or nil
  if argv~=nil then
    local ok,_,out=pcall(io_.exec,argv,M.CHECK_SECONDS+4)
    local v=M.check_verdict(ok and out or nil)
    check=canon.object({state=v.state,http=v.http,bytes=v.bytes,country=str(change.to) and change.to or ''})
  end
  local rec=canon.object({});for k,v in pairs(done) do rec[k]=v end
  local purpose=M.purpose(row.purpose)
  rec.country_change=change;rec.server_line=line;rec.purpose=purpose
  if check~=nil then rec.check=check end
  return rec,M.log_line(row.lane_id,change,line,check,purpose)
end

return M
