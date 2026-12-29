-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- boot_timeline_rpc.lua: RPC boot_timeline {} (read ACL), «Загрузка по секундам / Boot by seconds» of the Log tab
-- (owner spec 12.11.2026). Twin of boot_timeline_rpc.py (shared cases router/tests/boot_timeline_rpc_cases.json). The
-- rpcd dispatcher runs `lua boot_timeline_rpc.lua call boot_timeline`; no answer -> agent.py with the same request.
-- Built once per boot and cached in RAM (boot-timeline.json): rebuilt at most once per minute while the uptime is
-- below 900 s, then frozen. Inputs: logread, /proc/uptime, time() and two file mtimes; no iptables/ip. Servers are named
-- by the standard line (server_place.id_line) at every answer. Never raises.
if arg and arg[0] and string.find(arg[0],'boot_timeline_rpc%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local canon=require('canon')
local NULL=canon.null

local M={}
M.CACHE='boot-timeline.json'
M.SCHEMA=1
M.REBUILD_SECONDS=60
M.FREEZE_UPTIME=900
M.LOGREAD_SECONDS=10
M.FILES={{'vpn_client_booted_mtime','/tmp/run/vpn-client-booted'},{'fw3_state_mtime','/var/run/fw3.state'}}
M.FIELDS_CODE='BOOT-TL-FIELDS'
local ROW_KEYS={'t','who','code','text_ru','text_en','detail'}

local function number(v)
  if canon.is_float(v) then v=canon.number(v) end
  if type(v)~='number' or v~=v or v==math.huge or v==-math.huge then return nil end
  return v
end

-- the first field of /proc/uptime -> seconds, or nil (boot_timeline_rpc.uptime_of)
function M.uptime_of(text)
  if type(text)~='string' then return nil end
  local head=string.match(text,'^([^ ]*)') or ''
  head=string.match(head,'^%s*(.-)%s*$')
  local whole,frac=string.match(head,'^([0-9]+)(%.?[0-9]*)$')
  if not whole or #whole>10 or (frac~='' and (#frac<2 or #frac>7)) then return nil end
  return tonumber(head)
end

local function rows_ok(rows)
  if not canon.is_array(rows) or #rows>200 then return false end
  for _,r in ipairs(rows) do
    if not canon.is_object(r) then return false end
    local n=0;for _ in pairs(r) do n=n+1 end
    if n~=#ROW_KEYS then return false end
    if type(r.t)~='number' or r.t~=math.floor(r.t) then return false end
    for i=2,#ROW_KEYS do if type(r[ROW_KEYS[i]])~='string' then return false end end
  end
  return true
end

-- the cache file -> {built, frozen, rows} or nil (missing, damaged or foreign)
function M.cache_load(text)
  if type(text)~='string' then return nil end
  local ok,value=pcall(canon.decode,text)
  if not ok or not canon.is_object(value) or value.schema~=M.SCHEMA then return nil end
  local built=value.built
  if type(built)~='number' or built~=math.floor(built) or built<0 then return nil end
  if type(value.frozen)~='boolean' or not rows_ok(value.rows) then return nil end
  return {built=built,frozen=value.frozen,rows=value.rows}
end

function M.due(cache,uptime)
  if cache==nil or uptime==nil then return true end
  if cache.built>uptime+1 then return true end
  return not cache.frozen and uptime-cache.built>=M.REBUILD_SECONDS
end

-- every pair profile id of the texts (openvpn:40354_2034) -> the standard server line (boot_timeline_rpc.named)
function M.named(rows,places,pick)
  local sp=require('server_place')
  local out=canon.array({})
  for i,r in ipairs(rows) do
    local row=canon.object({})
    for k,v in pairs(r) do row[k]=v end
    for _,pair in ipairs({{'text_ru','ru'},{'text_en','en'}}) do
      row[pair[1]]=(string.gsub(row[pair[1]],'([%w_]+):([%w_]+)',function(protocol,gid)
        if sp.PROTOCOLS[protocol]==nil then return nil end
        local line=sp.id_line(places,pick,protocol..':'..gid,pair[2])
        if line=='' then return nil end
        return line
      end))
    end
    out[i]=row
  end
  return out
end

local function canon_rows(rows)
  local out=canon.array({})
  for i,r in ipairs(rows) do out[i]=canon.object({t=r.t,who=r.who,code=r.code,text_ru=r.text_ru,text_en=r.text_en,detail=r.detail}) end
  return out
end

-- io: read(path), logread(), mtime(path), wall(), write(path,text), runtime, places() -> the reply (never raises)
function M.answer(arguments,io_)
  local bt=require('boot_timeline')
  local empty=arguments==nil or arguments==NULL or (type(arguments)=='table' and next(arguments)==nil)
  if not empty then
    return canon.object({rows=canon.array({}),lines=canon.object({ru=canon.array({}),en=canon.array({})}),built=NULL,frozen=false,code=M.FIELDS_CODE})
  end
  local function safe(fn,...)
    local ok,v=pcall(fn,...)
    if ok then return v end
    return nil
  end
  local uptime=M.uptime_of(safe(io_.read,'/proc/uptime'))
  local path=io_.runtime..'/'..M.CACHE
  local cache=M.cache_load(safe(io_.read,path))
  if M.due(cache,uptime) then
    local wall=number(safe(io_.wall))
    local files={}
    for _,f in ipairs(M.FILES) do files[f[1]]=number(safe(io_.mtime,f[2])) end
    local text=safe(io_.logread)
    local rows=canon_rows(bt.build(type(text)=='string' and text or '',uptime,wall,files))
    cache={built=uptime and math.floor(uptime) or 0,frozen=uptime~=nil and uptime>=M.FREEZE_UPTIME,rows=rows}
    safe(io_.write,path,canon.encode(canon.object({built=cache.built,frozen=cache.frozen,rows=rows,schema=M.SCHEMA})))
  end
  local places=safe(io_.places)
  local okp,pick=pcall(function() return canon.decode(io_.read(io_.runtime..'/server-pick.json') or 'null') end)
  if not okp then pick=nil end
  local okn,rows=pcall(M.named,cache.rows,places,pick)
  if not okn then rows=cache.rows end
  local function lines(lang)
    local out=canon.array({})
    for i,l in ipairs(bt.format_rows(rows,lang)) do out[i]=l end
    return out
  end
  return canon.object({rows=rows,lines=canon.object({ru=lines('ru'),en=lines('en')}),built=cache.built,frozen=cache.frozen})
end

-- the router's io: RAM runtime, `logread` with a timeout, stat mtimes
function M.router_io()
  local sys=require('sys')
  local sp=require('server_place')
  return {
    read=function(path) return sys.read(path) end,
    logread=function()
      local rc,out=sys.exec({'logread'},{timeout=M.LOGREAD_SECONDS})
      if type(out)~='string' then return nil end
      return string.sub(out,1,4*1024*1024)
    end,
    mtime=function(path) local st=sys.stat(path);return st and st.mtime or nil end,
    wall=function() return sys.wall() end,
    write=function(path,text) return sys.write_private(path,text) end,
    runtime=sys.RUNTIME,
    places=function() return sp.places() end}
end

function M.rpc(arguments)
  local ok,reply=pcall(function() return M.answer(arguments,M.router_io()) end)
  if ok then return reply end
  return canon.object({rows=canon.array({}),lines=canon.object({ru=canon.array({}),en=canon.array({})}),built=NULL,frozen=false})
end

function M.main(argv)
  if argv[1]=='call' and argv[2]=='boot_timeline' then
    local text=io.read('*a') or ''
    local rpc=require('rpc')
    local ok,arguments=pcall(rpc.decode_request,text)
    local reply
    if not ok then reply=canon.object({rows=canon.array({}),lines=canon.object({ru=canon.array({}),en=canon.array({})}),built=NULL,frozen=false,code=rpc.code_of(arguments)})
    else reply=M.rpc(arguments) end
    io.write(canon.encode(reply),'\n')
    return 0
  end
  return 2
end

if arg and arg[0] and string.find(arg[0],'boot_timeline_rpc%.lua$') and arg[1] then os.exit(M.main(arg)) end

return M
