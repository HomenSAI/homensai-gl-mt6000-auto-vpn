-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- writer_alarm.lua: the writer-ownership alarm (R3, 2.1.0-alpha12). Python twin: writer_alarm.py (same rules, same field).
-- backend.lua records a dispatched policy writer on flash (PERSIST/writer-pending.json) before it starts and leaves a RAM
-- marker (RUNTIME/writer-unresolved) when its exit could not be established; recovery waits while either stays
-- (WRITER-UNRESOLVED, pending, never a rollback failure). A wait older than ALARM_AFTER seconds in the same boot, or a
-- record that cannot be read back, is an alarm: status.writer_alarm (page warning, one Telegram notice). A finished writer
-- (its status file exists) or a record of another boot is not. The owner's manual clear is the RPC writer_clear, answered
-- by agent.py (writer_alarm.clear: control lock, refused while the recorded writer process runs).
local canon=require('canon')

local M={}
M.RECORD='writer-pending.json'
M.MARKER='writer-unresolved'
M.BOOT_ID='/proc/sys/kernel/random/boot_id'
M.ALARM_AFTER=300
M.CODE='WRITER-UNRESOLVED-ALARM'

-- read(path, limit) -> readable, text (nil for a missing file)
local function read(path,limit)
  local f,_,errno=io.open(path,'rb')
  if not f then return errno==2,nil end
  local ok,text=pcall(f.read,f,limit)
  f:close()
  if not ok then return false,nil end
  return true,text or ''
end
local function trim(s) return (string.gsub(s,'^%s*(.-)%s*$','%1')) end
local function mtime(path)
  local ok,st=pcall(function() return require('sys').lstat(path) end)
  return ok and type(st)=='table' and tonumber(st.mtime) or nil
end
local function exists(path) local f=io.open(path,'rb');if f then f:close();return true end;return false end
-- the writer's status file, only one of ours in RUNTIME
local function status_path(handle,runtime)
  if type(handle)~='string' then return nil end
  local dir,name=string.match(handle,'^(.*)/([^/]*)$')
  if dir~=runtime or not name or #name>80 or not string.find(name,'^%.spawn%-[A-Za-z0-9_%-]+%.status$') then return nil end
  return handle
end
local function command_name(argv)
  if type(argv)~='table' or type(argv[1])~='string' then return nil end
  local name=string.match(argv[1],'([^/]*)$')
  if name=='timeout' and type(argv[3])=='string' then name=string.match(argv[3],'([^/]*)$') end
  if name and #name>=1 and #name<=32 and string.find(name,'^[A-Za-z0-9_.%-]+$') then return name end
  return nil
end

-- inspect(persist, runtime, boot_path) -> nil or {since, command, damaged, status}
function M.inspect(persist,runtime,boot_path)
  local record_ok,record=read(persist..'/'..M.RECORD,65536)
  local marker_ok,marker=read(runtime..'/'..M.MARKER,4096)
  local handle=(marker_ok and marker) and trim(marker) or ''
  if record_ok and marker_ok and record==nil and handle=='' then return nil end
  local damaged=not record_ok or not marker_ok
  local since,command=nil,nil
  if record~=nil then
    local ok,value=pcall(canon.decode,record)
    if not ok or not canon.is_object(value) then damaged=true
    else
      local recorded=value.boot_id
      if type(recorded)=='string' and recorded~='' then
        local bok,now_boot=read(boot_path or M.BOOT_ID,256)
        if bok and now_boot and trim(now_boot)~='' and trim(now_boot)~=recorded then return nil end
      end
      local stamp=canon.number(value.time)
      if stamp and stamp==stamp and stamp>0 and stamp~=math.huge then since=stamp end
      command=command_name(value.argv)
      if handle=='' and type(value.status)=='string' then handle=value.status end
    end
  end
  if since==nil then since=mtime(persist..'/'..M.RECORD) or mtime(runtime..'/'..M.MARKER) end
  return {since=since,command=command,damaged=damaged,status=status_path(handle,runtime)}
end

-- alarm(now, persist, runtime, boot_path) -> the status field writer_alarm, or nil
function M.alarm(now,persist,runtime,boot_path)
  local found=M.inspect(persist,runtime,boot_path)
  if found==nil then return nil end
  if found.status and not found.damaged and exists(found.status) then return nil end
  local age=found.since and math.max(0,math.floor(now-found.since)) or nil
  if not found.damaged and age~=nil and age<M.ALARM_AFTER then return nil end
  return canon.object({code=M.CODE,since=found.since and canon.float(found.since) or canon.null,age=age or canon.null,
    command=found.command or canon.null,damaged=found.damaged})
end

return M
