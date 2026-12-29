-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- boot_cause.lua: why the previous boot ended - kernel crash, planned reboot, plain reboot or power cut
-- (GL-SENSORS-2026-11-04.ru.md, item 5). Twin of boot_cause.py (shared cases router/tests/gl_sensors_cases.json).
-- Kernel crash: a dmesg-ramoops-* file still in /sys/fs/pstore, or /tmp/log/crash_log (GL gl_crash_log, START=99, runs
-- before our S99homensai-vpn: procd starts S* scripts one after another in name order; it deletes pstore after the
-- merge) whose fingerprint changed since the previous boot. Planned reboot: gl_timer.reboot matches the local time at
-- shutdown (`lua boot_cause.lua shutdown-reason`, called by the init script's stop on a system shutdown).
if arg and arg[0] and string.find(arg[0],'boot_cause%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local M={}
M.STATE='boot-cause.json'
M.CRASH_LOG='/tmp/log/crash_log'
M.PSTORE='/sys/fs/pstore'
M.MATCH_MINUTES=3
M.LIMIT=1024*1024

function M.fingerprint(data)
  if type(data)~='string' or data=='' then return '' end
  local h,n,byte=0,#data,string.byte
  for i=1,n,256 do  -- 256 bytes per call: one C call instead of 256 (the result is the same byte by byte)
    local chunk={byte(data,i,math.min(i+255,n))}
    for k=1,#chunk do h=(h*31+chunk[k])%4294967296 end
  end
  -- a12-73 lab gl411: the firmware Lua 5.1.5 (LNUM int32) raises on %x of a value >= 2^31 (half of all hashes): two 16-bit halves
  return string.format('%d:%04x%04x',#data,math.floor(h/65536),h%65536)
end

function M.crash_evidence(pstore_names,crash_data,remembered)
  local fp=M.fingerprint(crash_data)
  for _,name in ipairs(pstore_names or {}) do
    if type(name)=='string' and string.find(name,'^dmesg%-ramoops%-%d+$') then return 'crash',fp end
  end
  if type(remembered)~='string' then return 'unknown',fp end
  if fp~='' and fp~=remembered then return 'crash',fp end
  return 'none',fp
end

local function int(v) if type(v)=='string' and string.find(v,'^%d%d?$') then return tonumber(v) end;return nil end

-- timer: {enable=,hour=,min=,week=} strings as uci gives them; wday 0 = Sunday (cron)
function M.planned(timer,wday,hour,minute)
  if type(timer)~='table' or timer.enable~='1' then return false end
  local h,m,week=int(timer.hour),int(timer.min),timer.week
  if h==nil or m==nil or type(week)~='string' then return false end
  local days={}
  for part in string.gmatch(string.gsub(week,',',' '),'%S+') do
    local value=int(part)
    if value==nil then return false end
    days[value==0 and 7 or value]=true
  end
  if not days[wday==0 and 7 or wday] then return false end
  local delta=hour*60+minute-(h*60+m)
  return delta>=0 and delta<=M.MATCH_MINUTES
end

function M.shutdown_reason(timer,wday,hour,minute)
  if M.planned(timer,wday,hour,minute) then return 'planned-reboot' end
  return 'reboot'
end

local function read(path,limit)
  local f=io.open(path,'rb');if not f then return nil end
  local data=f:read(limit or M.LIMIT);f:close();return data
end

local function remembered_fp(persist)
  local text=read(persist..'/'..M.STATE)
  if text==nil then return nil,true end
  local ok,row=pcall(function() return require('canon').decode(text) end)
  if ok and type(row)=='table' and type(row.crash_fp)=='string' then return row.crash_fp,true end
  return nil,false
end

-- evaluate(persist, options): options.list_dir(path)->names, options.write(path,text), options.pstore, options.crash_log
function M.evaluate(persist,options)
  options=options or {}
  local ok,result=pcall(function()
    local names=options.list_dir and options.list_dir(options.pstore or M.PSTORE) or {}
    local remembered=remembered_fp(persist)
    local data=read(options.crash_log or M.CRASH_LOG)
    local verdict,fp=M.crash_evidence(names,data,remembered)
    -- a12-42 (bootcause-empty-fp): a MISSING log never replaces the remembered fingerprint with ''
    if fp~=remembered and options.write and not (data==nil and type(remembered)=='string') then
      pcall(options.write,persist..'/'..M.STATE,require('canon').encode(require('canon').object({crash_fp=fp})))
    end
    return verdict
  end)
  if ok then return result end
  return 'unknown'
end

function M.refresh(persist,options)
  options=options or {}
  local remembered,valid=remembered_fp(persist)
  if not valid or type(remembered)~='string' then return false end
  local fp=M.fingerprint(read(options.crash_log or M.CRASH_LOG))
  if fp==remembered or not options.write then return false end
  return pcall(options.write,persist..'/'..M.STATE,require('canon').encode(require('canon').object({crash_fp=fp})))
end

-- alpha12-8 fast boot (owner decision 11.11.2026): the cause of THIS boot for the Telegram power-cut notice.
-- reason = the stored shutdown reason (planned-reboot|reboot, written by stop_service) of the run that ended, nil when no clean
-- stop was recorded. record_kind writes RAM boot-kind.json once per boot (the first start wins: a later service restart in the same
-- boot sees another reason and must not overwrite it). Only 'power-cut' (no crash evidence, no clean stop) allows the notice.
M.KIND_FILE='boot-kind.json'
M.KIND_POWER_CUT='power-cut'
M.KINDS={['power-cut']=true,reboot=true,crash=true,unknown=true}
function M.boot_kind(verdict,reason)
  if reason=='planned-reboot' or reason=='reboot' then return 'reboot' end
  if verdict=='crash' then return 'crash' end
  if verdict=='none' then return 'power-cut' end
  return 'unknown'
end
-- reader(path) -> text or nil (default: the real file)
function M.read_kind(runtime,reader)
  local path=runtime..'/'..M.KIND_FILE
  local text
  if reader then text=reader(path) else text=read(path,4096) end
  if type(text)~='string' then return nil end
  local ok,row=pcall(function() return require('canon').decode(text) end)
  local kind=ok and type(row)=='table' and row.kind or nil
  if type(kind)=='string' and M.KINDS[kind] then return kind end
  return nil
end
function M.record_kind(runtime,verdict,reason,options)
  options=options or {}
  local existing=M.read_kind(runtime,options.reader)
  if existing then return existing end
  if not options.write then return nil end
  local kind=M.boot_kind(verdict,reason)
  local canon=require('canon')
  local ok=pcall(options.write,runtime..'/'..M.KIND_FILE,canon.encode(canon.object({kind=kind})))
  if ok then return kind end
  return nil
end

-- CLI for the init script: `lua boot_cause.lua shutdown-reason` prints planned-reboot or reboot (never fails).
if arg and arg[0] and string.find(arg[0],'boot_cause%.lua$') and arg[1]=='shutdown-reason' then
  local reason='reboot'
  pcall(function()
    local cursor=require('uci').cursor()
    local timer={enable=cursor:get('gl_timer','reboot','enable'),hour=cursor:get('gl_timer','reboot','hour'),
      min=cursor:get('gl_timer','reboot','min'),week=cursor:get('gl_timer','reboot','week')}
    if type(timer.week)=='table' then timer.week=table.concat(timer.week,' ') end
    local t=os.date('*t')
    reason=M.shutdown_reason(timer,t.wday-1,t.hour,t.min)
  end)
  io.write(reason,'\n')
end

return M
