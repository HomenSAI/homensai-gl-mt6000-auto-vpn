-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- control.lua: auto_control.control_lock and native_switch.require_control_revision for the Lua core.
--
-- Python's control_lock is flock(2) on /var/run/homensai-vpn/auto-control.lock. nixio's File:lock() is
-- lockf(3), i.e. POSIX record locks, which do NOT exclude flock(2) holders, so it cannot be used. The lock
-- is taken with busybox flock(1) on the descriptor this Lua process holds open: a flock belongs to the open
-- file description, so it stays held after flock(1) exits and is released when Lua closes the file -
-- exactly like `os.close(fd)` in Python. Tests check mutual exclusion against the real Python lock.
-- Every command line here is constant apart from the configured directory, which must pass
-- canon.safe_directory (absolute, [A-Za-z0-9_./-], no '..').
local canon=require('canon')

local M={}
-- shell-quote one argument (CWE-78 defence in depth): a name with ' or a newline/NUL is refused, never passed on
local function shq(arg)
  if type(arg)~='string' or string.find(arg,"[%z\n']") then error('control: unsafe command argument',0) end
  return "'"..arg.."'"
end
M.RUNTIME='/var/run/homensai-vpn'

local Refused={}
Refused.__index=Refused
Refused.__tostring=function(e) return e.code end
M.Refused=Refused
local function refuse(code) error(setmetatable({code=code},Refused),0) end
function M.is_refused(e) return type(e)=='table' and getmetatable(e)==Refused end

local held=nil  -- descriptor number of the held lock (children must not inherit it)
function M.held_fd() return held end

-- hv-core only (lua_core_process='1', hv_core.lock_registry): the Auto supervisor runs as a coroutine of the
-- monitor's process and may wait (yield to the event loop) while it holds a flock. The flock helpers of this
-- process then report every lock file the supervisor opens (opened(path) -> token, closed(token)), so the loop's
-- non-blocking try_lock never takes the supervisor's descriptor of the same file as its own (/proc/$$/fd first
-- match). nil in the separate daemons: nothing changes there.
M.inproc=nil
function M.inproc_opened(path) local r=M.inproc;if r then return r.opened(path) end;return nil end
function M.inproc_closed(token) local r=M.inproc;if r and token then r.closed(token) end end

local function directory_of(directory)
  directory=directory or M.RUNTIME
  if not canon.safe_directory(directory) then refuse('CONTROL-LOCK-UNAVAILABLE') end
  local ok,nixio=pcall(require,'nixio.fs')
  if ok and type(nixio)=='table' and nixio.lstat then  -- Python refuses a symlinked control directory
    local st=nixio.lstat(directory)
    if st and st.type=='lnk' then refuse('CONTROL-LOCK-UNAVAILABLE') end
  end
  return directory
end

-- `-ef` compares device and inode, so /var/run -> /tmp/run does not matter.
-- a12-33 R12 (review 15.11): a bounded wait like auto_control.flock_file (busybox flock has no -w): -xn once per second,
-- at most CONTROL_LOCK_SECONDS (= the owner-request staleness pair.OWNER_WAITING_SECONDS / auto_control.py; the longest
-- cooperative holder, the lane verification, is 60 s). A holder that never lets go gives CONTROL-LOCK-TIMEOUT instead
-- of a process that waits forever. Python twin: auto_control.control_lock (same bound, same code).
M.CONTROL_LOCK_SECONDS=120
-- a12-34: ONE poll step in both twins (Python was 0.2 s): busybox sleep is only guaranteed for whole seconds. Python: CONTROL_LOCK_STEP
M.CONTROL_LOCK_STEP=1
local function flock_inherited(path)
  local p=io.popen('for f in /proc/$$/fd/*; do if [ "$f" -ef '..shq(path)..' ]; then i=0; while ! flock -xn "${f##*/}"; do '..
                   'i=$((i+1)); if [ $i -ge '..string.format('%d',math.ceil(M.CONTROL_LOCK_SECONDS/M.CONTROL_LOCK_STEP))..' ]; then echo timeout; exit 0; fi; '..
                   'sleep '..string.format('%d',M.CONTROL_LOCK_STEP)..'; done; echo "${f##*/}"; exit 0; fi; done; exit 97','r')
  if not p then return nil end
  local out=p:read('*a');p:close()
  if out=='timeout\n' then return false end
  return tonumber(string.match(out,'^(%d+)\n$'))
end

function M.lock(fn,directory)
  if held then refuse('CONTROL-LOCK-REENTRY') end  -- a second description of the same file would deadlock
  directory=directory_of(directory)
  local path=directory..'/auto-control.lock'
  local file=io.open(path,'a')
  if not file then  -- directory.mkdir(mode=0o700, parents=True, exist_ok=True), only when missing
    os.execute('mkdir -p '..shq(directory)..' && chmod 700 '..shq(directory))
    file=io.open(path,'a')
  end
  if not file then refuse('CONTROL-LOCK-UNAVAILABLE') end
  local token=M.inproc_opened(path)
  local fd=flock_inherited(path)
  if fd==false then file:close();M.inproc_closed(token);refuse('CONTROL-LOCK-TIMEOUT') end
  if not fd then file:close();M.inproc_closed(token);refuse('CONTROL-LOCK-UNAVAILABLE') end
  held=fd
  local results={pcall(fn)}
  held=nil
  file:close()  -- releases the flock
  M.inproc_closed(token)
  if not results[1] then error(results[2],0) end
  return unpack(results,2)
end

-- require_control_revision(expected): {"revision": <32 hex>} exactly; Stop rotates it.
function M.require_revision(expected,directory)
  if type(expected)~='string' or #expected~=32 or not string.find(expected,'^[a-f0-9]+$') then refuse('CLIENT-STOP') end
  local f=io.open(directory_of(directory)..'/auto-control-revision.json','rb')
  if not f then refuse('CLIENT-STOP') end
  local text=f:read('*a');f:close()
  local ok,record=pcall(canon.decode,text)
  if not ok or not canon.is_object(record) then refuse('CLIENT-STOP') end
  local keys=0
  for _ in pairs(record) do keys=keys+1 end
  if keys~=1 or record.revision~=expected then refuse('CLIENT-STOP') end
end

-- Lock, check the revision, then fn(): every durable or kernel write of the Lua core goes through here.
function M.fenced(expected,fn,directory)
  return M.lock(function()
    M.require_revision(expected,directory)
    return fn()
  end,directory)
end

return M
