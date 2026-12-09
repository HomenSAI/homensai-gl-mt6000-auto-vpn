-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- platform.lua: the platform guards of the Python Auto for the Lua supervisor (2.0.0-lua line).
-- Ports: native_platform (PINS, assess, wait_quiet); mt3000_manual_platform (_read, _zones, _held_firewall_locks,
-- _workers); native_switch Linux.acceleration (+ fresh_hook_state, appended_hook_state) and slot_contract_verified;
-- preparation_control.auto_blocker (records, boot_id); rollback_recovery vendor_lock_pid / rtp_lock_busy;
-- rtp_boot (assess, ready, prepare). Every function takes the sys table (sys.lua or a test fake).
-- A file hash and the fw3.state zones are cached by the file's (type, inode, size, mtime, ctime) with the racy and
-- age rules of cached_file(): re-read only when the file changed, was written within 2 s of the read, or 30 s passed.
local canon=require('canon')
local py=require('py')
local identity=require('identity')

local M={}
local NULL=canon.null
local function value_error(code) identity.value_error(code) end

M.PINS={
  ['/etc/init.d/firewall']='dbc6e31653ba3d7e57534386cf1a83523318ed9dbb0d793f7947520e33b0e776',
  ['/etc/rc.common']='ebeeedc132a75942ce876465e4636a75f745e468c573fdf9ad058e57e58a0341',
  ['/etc/init.d/dnsmasq']='63cb5858ced4dee214f2cceb8a0de986e344607440fff5bf4eae21af381c9936',
  ['/usr/bin/gl_block_wan_access_exit']='a02a43b46c6722b012745fd5f960f35414b34e011379181cc5c52d98135926ce',
}
M.RTP_LOCK='/tmp/run/rtp2.lock'
M.FIREWALL_LOCKS={'/tmp/run/fw3.lock','/tmp/lock/procd_firewall.lock'}
M.ALLOWED_STALE_LOCK=nil  -- set only while a vendor-rebuild proof reads diagnostics (rollback_recovery)

------------------------------------------------------------------------------------------------------
-- files
------------------------------------------------------------------------------------------------------
-- _read(): a regular file (not a symlink) of at most maximum bytes
function M.read_limited(sys,path,maximum)
  maximum=maximum or 131072
  local st=sys.lstat(path)
  if not st or st.type~='reg' then value_error('UNVERIFIED-FILE') end
  local text=sys.read(path,maximum)
  if text==nil then value_error('UNVERIFIED-FILE') end
  return text
end

------------------------------------------------------------------------------------------------------
-- derived-value cache by file fingerprint (TODO-PERF 4.1). The same rules in native_platform.cached_file (Python)
-- and the C core: see docs/architecture/DIAGNOSTIC-CACHE-2026-11-01.ru.md.
--   key      = type:inode:size:mtime:ctime of lstat(path) taken BEFORE the read; no entry for a missing file;
--   trusted  = the newest of mtime/ctime is at least CACHE_RACY seconds older than the wall clock at the read
--              (stat times have one-second steps here: a rewrite of the same size within the same second keeps
--              the key, so such a young file is read again next time - the "racy" rule of git's index);
--   reused   = same key, trusted, and computed less than CACHE_MAX_AGE seconds ago (monotonic clock): even a
--              clock step that recreated an old key is bounded;
--   a compute() that raises leaves no entry (the next call repeats the read and raises again).
------------------------------------------------------------------------------------------------------
M.CACHE_RACY=2
M.CACHE_MAX_AGE=30
-- per sys table (the router has one; every test fake gets its own): name -> {key=, value=, trusted=, time=}
local derived=setmetatable({},{__mode='k'})
local function rows_of(sys) local rows=derived[sys];if not rows then rows={};derived[sys]=rows end;return rows end
local function stat_key(st)
  return table.concat({tostring(st.type),tostring(st.ino),tostring(st.size),tostring(st.mtime),tostring(st.ctime)},':')
end
M.stat_key=stat_key
-- cache_reusable(row, st, clock): true when the cached row may answer for the file described by st
function M.cache_reusable(row,st,clock)
  if not row or not st or not row.trusted then return false end
  if row.key~=stat_key(st) then return false end
  local age=clock-row.time
  return age>=0 and age<M.CACHE_MAX_AGE
end
function M.cache_trusted(st,wall)
  local newest=math.max(tonumber(st.mtime) or math.huge,tonumber(st.ctime) or math.huge)
  return newest+M.CACHE_RACY<=wall
end
-- cached_file(sys, name, path, compute): compute() reads path itself and returns the derived value; callers must
-- not change the returned value (it is shared by later calls)
function M.cached_file(sys,name,path,compute)
  local rows=rows_of(sys)
  local st=sys.lstat(path)
  local row=rows[name]
  if st and M.cache_reusable(row,st,sys.clock()) then return row.value,false end
  rows[name]=nil
  local value=compute()
  if st then rows[name]={key=stat_key(st),value=value,trusted=M.cache_trusted(st,sys.wall()),time=sys.clock()} end
  return value,true
end
function M.forget_derived(sys,name)
  if sys==nil then derived=setmetatable({},{__mode='k'}) elseif name then rows_of(sys)[name]=nil else derived[sys]=nil end
end

------------------------------------------------------------------------------------------------------
-- idle view (TODO-PERF 4.2 + 4.3, owner decision 08.11.2026). The same rules in native_platform.view (Python), shared
-- cases view_cache in tests/test_lua_backend.py; docs/architecture/DIAGNOSTIC-CACHE-2026-11-01.ru.md, section 08.11.
-- Two live kernel views are expensive on the MT3000: the route/rule tables (`ip -4 -j route show table all`, up to
-- 3.4 s) and the walk over /proc for vendor workers. Only an IDLE diagnostic (pair.tick, the page) may reuse them:
--   mode 'fresh' (the default of every caller): always read; the result also becomes the cached view;
--   mode 'idle': reuse the cached view while ALL of
--     * it was read less than VIEW_MAX_AGE s ago (monotonic clock; a clock that went back is no reuse), so a foreign
--       change is seen by every decision taken VIEW_MAX_AGE s or later after it (the Auto pass runs every 2-5 s:
--       within 60 s, the owner's bound);
--     * the event file VIEW_EVENTS (appended by /etc/hotplug.d/iface|net/60-homensai-view on every netifd interface
--       event and every network device add/remove) has the same type:inode:size:mtime:ctime as before the read, and
--       that key was trusted (older than CACHE_RACY s at the read, the cached_file rule);
--     * no own write happened since (backend.invalidate -> forget_view);
--     * keep(value) accepted it when it was stored (a /proc walk is kept only when quiet, see workers()).
-- Every decision that writes the kernel runs a fresh diagnostic (transaction.assert_selection/apply_steps, the
-- pre-write diagnostic of pair.tick, wait_quiet), so a write never uses a cached view.
------------------------------------------------------------------------------------------------------
M.VIEW_MAX_AGE=50
M.VIEW_EVENTS_NAME='view-events'
function M.view_events_path(sys) return (sys.RUNTIME or '/var/run/homensai-vpn')..'/'..M.VIEW_EVENTS_NAME end
-- view_events_key(st, wall) -> key, trusted: the event file's fingerprint ('-' for none: no event yet or no hotplug)
function M.view_events_key(st,wall)
  if not st then return '-',true end
  return stat_key(st),M.cache_trusted(st,wall)
end
-- view_reusable(row, events, clock): the shared decision (Python native_platform.view_reusable)
function M.view_reusable(row,events,clock)
  if not row or not row.trusted or row.events~=events then return false end
  local age=clock-row.time
  return age>=0 and age<M.VIEW_MAX_AGE
end
-- per sys table: the number of fresh reads of each view (bench_diag_view.lua, tests) and of reuses (backend.view_reused)
M.view_reads=setmetatable({},{__mode='k'})
M.view_hits=setmetatable({},{__mode='k'})
function M.view_hit_count(sys) return M.view_hits[sys] or 0 end
-- view(sys, name, mode, compute, keep) -> value, computed. The event key is taken BEFORE compute(); a compute() that
-- raises leaves no entry. Callers must not change the returned value (it is shared by later calls).
function M.view(sys,name,mode,compute,keep)
  local rows=rows_of(sys)
  local slot='view:'..name
  local events,trusted=M.view_events_key(sys.lstat(M.view_events_path(sys)),sys.wall())
  local row=rows[slot]
  if mode=='idle' and M.view_reusable(row,events,sys.clock()) then M.view_hits[sys]=(M.view_hits[sys] or 0)+1;return row.value,false end
  rows[slot]=nil
  local value=compute()
  local reads=M.view_reads[sys];if not reads then reads={};M.view_reads[sys]=reads end
  reads[name]=(reads[name] or 0)+1
  if keep==nil or keep(value) then rows[slot]={events=events,trusted=trusted,time=sys.clock(),value=value} end
  return value,true
end
-- forget_view(sys): every own write (backend.invalidate) drops both views
function M.forget_view(sys)
  local rows=derived[sys]
  if not rows then return end
  for name in pairs(rows) do if string.sub(name,1,5)=='view:' then rows[name]=nil end end
end

function M.sha_file(sys,path,maximum)
  return (M.cached_file(sys,'sha:'..tostring(maximum or '-')..':'..path,path,function()
    local text=maximum and M.read_limited(sys,path,maximum) or sys.read(path)
    if text==nil then value_error('UNVERIFIED-FILE') end
    return canon.sha256(text)
  end))
end
function M.forget_hashes() M.forget_derived() end

-- fw3_zones(): the zone set of /var/run/fw3.state (read, UTF-8, M.zones), cached by the file's fingerprint
M.FW3_STATE='/var/run/fw3.state'
function M.fw3_zones(sys)
  return (M.cached_file(sys,'fw3-zones',M.FW3_STATE,function()
    local text=M.read_limited(sys,M.FW3_STATE,65536)
    if not canon.valid_utf8(text) then value_error('STATE-UTF8') end
    return M.zones(text)
  end))
end

------------------------------------------------------------------------------------------------------
-- _zones(): the fw3 runtime state (shlex.split with comments, POSIX)
------------------------------------------------------------------------------------------------------
local WHITE={[' ']=true,['\t']=true,['\r']=true,['\n']=true}
function M.shlex_comments(line)
  local tokens,buf,state,have={},{},' ',false
  local i,n=1,#line
  while i<=n do
    local c=string.sub(line,i,i)
    if state==' ' then
      if WHITE[c] then
        if have then tokens[#tokens+1]=table.concat(buf);buf={};have=false end
      elseif c=='#' then break
      elseif c=='\\' then
        if i==n then return nil end
        buf[#buf+1]=string.sub(line,i+1,i+1);have=true;i=i+1
      elseif c=="'" then state="'";have=true
      elseif c=='"' then state='"';have=true
      else buf[#buf+1]=c;have=true end
    elseif state=="'" then
      if c=="'" then state=' ' else buf[#buf+1]=c end
    else
      if c=='"' then state=' '
      elseif c=='\\' then
        if i==n then return nil end
        local d=string.sub(line,i+1,i+1)
        if d=='"' or d=='\\' or d=='$' or d=='`' or d=='\n' then buf[#buf+1]=d else buf[#buf+1]='\\'..d end
        i=i+1
      else buf[#buf+1]=c end
    end
    i=i+1
  end
  if state~=' ' then return nil end
  if have then tokens[#tokens+1]=table.concat(buf) end
  return tokens
end

function M.zones(text)
  if type(text)~='string' or #text==0 or #text>65536 then value_error('STATE-SIZE') end
  local zones,defaults,section,options,named,package,count={},0,nil,{},{},false,0
  local seen={}
  local function finish()
    if section=='zone' then
      local name=options.name
      if type(name)~='string' or #name<1 or #name>64 or not string.find(name,'^[A-Za-z0-9_.-]+$') then value_error('STATE-ZONE-NAME') end
      zones[#zones+1]=name
    end
  end
  for _,line in ipairs(require('fast_policy').splitlines(text)) do
    local words=M.shlex_comments(line)
    if words==nil then value_error('STATE-SYNTAX') end
    if #words>0 then
      if words[1]=='package' then
        if not (#words==2 and words[2]=='fw3_state') or package or section~=nil then value_error('STATE-PACKAGE') end
        package=true
      elseif words[1]=='config' then
        finish()
        count=count+1
        if not package or #words<2 or #words>3 or not (words[2]=='defaults' or words[2]=='zone' or words[2]=='ipset') or count>1024 then value_error('STATE-SECTION') end
        if #words==3 then
          if named[words[3]] then value_error('STATE-DUPLICATE-SECTION') end
          named[words[3]]=true
        end
        section,options=words[2],{}
        if section=='defaults' then defaults=defaults+1 end
      else
        if section==nil or #words~=3 or not (words[1]=='option' or words[1]=='list') then value_error('STATE-OPTION') end
        if words[1]=='option' then
          if options[words[2]]~=nil then value_error('STATE-DUPLICATE') end
          options[words[2]]=words[3]
        else
          if options[words[2]]~=nil and type(options[words[2]])~='table' then value_error('STATE-MIXED-OPTION') end
          options[words[2]]=options[words[2]] or {}
          table.insert(options[words[2]],words[3])
        end
      end
    end
  end
  finish()
  local set={}
  for _,z in ipairs(zones) do if set[z] then value_error('STATE-ZONES') end;set[z]=true end
  if defaults~=1 or not set.lan or not set.wan then value_error('STATE-ZONES') end
  return set
end

------------------------------------------------------------------------------------------------------
-- workers: held firewall locks and vendor processes (two sampled reads per process)
------------------------------------------------------------------------------------------------------
local function band(a,b) return require('attest').band(a,b) end
local function device_numbers(dev)
  local major=(math.floor(dev/256)%4096)+(math.floor(dev/2^32)-math.floor(dev/2^32)%4096)
  local high=math.floor(dev/4096)
  local minor=(dev%256)+(high-high%256)
  return major,minor
end
M.device_numbers=device_numbers

function M.held_firewall_locks(sys)
  local targets={}
  for _,path in ipairs(M.FIREWALL_LOCKS) do
    local link=sys.lstat(path)
    if link and link.type=='lnk' then value_error('UNVERIFIED-LOCK-PATH') end
    local st=sys.stat(path)
    if st then
      if st.type~='reg' then value_error('UNVERIFIED-LOCK-FILE') end
      local major,minor=device_numbers(st.dev)
      targets[string.format('%d:%d:%d',major,minor,st.ino)]=true
    end
  end
  local held=0
  local text=M.read_limited(sys,'/proc/locks',131072)
  if string.find(text,'[\128-\255]') then value_error('UNVERIFIED-LOCK-RECORD') end
  for _,line in ipairs(require('fast_policy').splitlines(text)) do
    local words={}
    for w in string.gmatch(line,'%S+') do words[#words+1]=w end
    local offset=(#words>1 and words[2]=='->') and 2 or 1
    local kind=words[offset+1]
    if #words~=offset+7 or not (kind=='FLOCK' or kind=='POSIX' or kind=='OFDLCK' or kind=='LEASE') then value_error('UNVERIFIED-LOCK-RECORD') end
    local a,b,c=string.match(words[offset+5],'^([^:]*):([^:]*):([^:]*)$')
    local x,y,z=py.int_auto('0x'..(a or '')),py.int_auto('0x'..(b or '')),py.int(c or '')
    if not (a and string.find(a,'^%x+$') and string.find(b,'^%x+$') and string.find(c,'^%d+$')) or not x or not y or not z then value_error('UNVERIFIED-LOCK-IDENTITY') end
    if targets[string.format('%d:%d:%d',x,y,z)] then held=held+1 end
  end
  return held
end

local function basename(arg)
  local s=string.gsub(arg,'/+$','')
  return string.match(s,'([^/]*)$') or ''
end
local WORKERS={fw3=true,['rtp2.sh']=true,gl_block_wan_access_exit=true,['tunnel-switch.sh']=true,['vpn-failover-trigger.sh']=true,
  ['vpn-failover-watcher.sh']=true,['wgclient.sh']=true,['hotplug-call']=true,['ovpnclient.sh']=true}
local INIT={['/etc/init.d/firewall']=true,['/etc/init.d/dnsmasq']=true,['/etc/init.d/network']=true}

local function tunnel_switch_locks(sys)
  for _,name in ipairs(sys.dir('/var/run') or {}) do
    if string.sub(name,1,13)=='tunnel-switch' and string.sub(name,-5)=='.lock' then return true end
  end
  return false
end
M.tunnel_switch_locks=tunnel_switch_locks

local function stat_tail(raw)
  local last=nil
  local start=1
  while true do local i=string.find(raw,') ',start,true);if not i then break end;last=i;start=i+1 end
  if not last then value_error('PROCESS-IDENTITY') end
  local tail={}
  for w in string.gmatch(string.sub(raw,last+2),'%S+') do tail[#tail+1]=w end
  return tail
end

-- process_walk(deadline): the number of busy vendor processes in /proc (two sampled reads per process); raises when a
-- live process could not be read. names (a12-72d, A4; Python: mt3000_manual_platform._process_walk): a table that collects WHAT the busy
-- processes are (vendor script base names, init script paths, 'locks_lock_inode_wait'); it changes no count
function M.process_walk(sys,deadline,names)
  local busy=0
  local entries=sys.dir('/proc')
  if not entries then value_error('PROCESS-LIST') end
  if #entries>4096 then value_error('PROCESS-LIMIT') end
  for _,name in ipairs(entries) do
    if deadline and sys.clock()>=deadline then value_error('MT3000-COLLECTION-DEADLINE') end
    if string.find(name,'^%d+$') then
      local base='/proc/'..name
      local ok,counted=pcall(function()
        local raw=sys.read(base..'/stat',8192)
        if not raw then value_error('PROCESS-READ') end
        local tail=stat_tail(raw)
        if string.match(raw,'^(%S*)')~=name or #tail<20 then value_error('PROCESS-IDENTITY') end
        local flags=tonumber(tail[7])
        if not flags then value_error('PROCESS-IDENTITY') end
        if tail[1]=='Z' or tail[1]=='X' or band(flags,0x00200000)~=0 then return 0 end
        local command=sys.read(base..'/cmdline',8192)
        if not command or command=='' or string.sub(command,-1)~='\0' then value_error('PROCESS-COMMAND') end
        local args={}
        for a in string.gmatch(string.sub(command,1,-2)..'\0','([^%z]*)%z') do args[#args+1]=require('kernel').decode(a) end
        local wchan=sys.read(base..'/wchan',256)
        if wchan==nil then value_error('PROCESS-READ') end
        wchan=string.match(wchan,'^%s*(.-)%s*$')
        local after=sys.read(base..'/stat',8192)
        if not after then value_error('PROCESS-READ') end
        local after_tail=stat_tail(after)
        if #after_tail<20 or after_tail[20]~=tail[20] or after_tail[2]~=tail[2] then value_error('PROCESS-IDENTITY-CHANGED') end
        local hit=false
        for _,a in ipairs(args) do
          if WORKERS[basename(a)] then hit=true;if names then names[basename(a)]=true end end
          if INIT[a] then hit=true;if names then names[a]=true end end
        end
        if hit or wchan=='locks_lock_inode_wait' then
          if not hit and names then names.locks_lock_inode_wait=true end
          return 1
        end
        return 0
      end)
      if ok then busy=busy+counted
      elseif sys.exists(base) then value_error('PROCESS-READ-UNVERIFIED') end
    end
  end
  return busy
end

local function quiet_walk(count) return count==0 end
-- a12-72d (A4; Python: mt3000_manual_platform.busy_names): the names of what makes the vendor worker busy right now, sorted, at most 8. Read-only, never raises.
function M.busy_names(sys,deadline)
  local set={}
  pcall(M.process_walk,sys,deadline,set)
  pcall(function()
    if M.tunnel_switch_locks(sys) then set['tunnel-switch.lock']=true end
    local lock=sys.lstat(M.RTP_LOCK)
    if lock then set['rtp2-lock']=true end
    if M.held_firewall_locks(sys)>0 then set['firewall-lock-held']=true end
  end)
  local list={}
  for k in pairs(set) do list[#list+1]=k end
  table.sort(list)
  while #list>8 do table.remove(list) end
  return list
end
-- _workers(deadline): {time, busy, verified=true}; raises when a live process could not be read
-- ignore_lock: the vendor lock FILE does not count (vendor_busy_seen asks what runs besides it)
-- mode 'idle' (R11, owner decision 08.11.2026): the /proc walk may come from the idle view (M.view): only a QUIET walk
-- is kept, so a busy worker is walked again on every call and the cache never invents work. The held firewall locks
-- (/proc/locks, one read), the RTP lock and the tunnel-switch locks are read live in every mode.
function M.workers(sys,deadline,ignore_lock,mode)
  if deadline and sys.clock()>=deadline then value_error('MT3000-COLLECTION-DEADLINE') end
  local busy=M.held_firewall_locks(sys)
  busy=busy+M.view(sys,'proc',mode,function() return M.process_walk(sys,deadline) end,quiet_walk)
  local lock=sys.lstat(M.RTP_LOCK)
  if tunnel_switch_locks(sys) or (lock and lock.type=='lnk') or (lock and not ignore_lock and M.mt3000_rtp_lock_busy(sys)) then busy=busy+1 end
  return {time=sys.wall(),busy=busy,verified=true}
end

------------------------------------------------------------------------------------------------------
-- rollback_recovery: the vendor RTP lock
------------------------------------------------------------------------------------------------------
function M.vendor_lock_pid(sys)
  if tunnel_switch_locks(sys) then value_error('VENDOR-WORKER-BUSY') end
  local st=sys.lstat(M.RTP_LOCK)
  if st and st.type=='lnk' then value_error('VENDOR-WORKER-BUSY') end
  if not st then return nil end
  local raw=sys.read(M.RTP_LOCK)
  if raw==nil then return nil end
  local text=#raw<=32 and string.match(raw,'^%s*(.-)%s*$') or ''
  if not string.find(text,'^[1-9]%d*$') or #text>10 then value_error('VENDOR-WORKER-BUSY') end
  local command=sys.read('/proc/'..text..'/cmdline')
  if command==nil then return tonumber(text) end  -- dead pid: its EXIT trap never ran
  if string.find(command,'rtp2',1,true) then value_error('VENDOR-WORKER-BUSY') end
  return tonumber(text)
end
-- Any vendor lock is busy, except the one stale lock a rebuild proof has just proved.
function M.rtp_lock_busy(sys)
  if not sys.lstat(M.RTP_LOCK) then return false end
  local allowed=M.ALLOWED_STALE_LOCK
  if allowed==nil then return true end
  local ok,pid=pcall(M.vendor_lock_pid,sys)
  if not ok then return true end
  return pid~=allowed
end
-- mt3000_manual_platform._rtp_lock_busy
function M.mt3000_rtp_lock_busy(sys)
  if M.ALLOWED_STALE_LOCK==nil then return true end
  return M.rtp_lock_busy(sys)
end

local function queues_busy(sys)
  for _,name in ipairs({'gl_reload_service','gl_restart_service'}) do
    local path='/var/run/'..name
    local link=sys.lstat(path)
    if link then
      if link.type=='lnk' then return true end
      local entries=sys.dir(path)
      if link.type~='dir' or entries==nil or #entries>0 then return true end
    end
  end
  return false
end
M.queues_busy=queues_busy

-- vendor_busy_seen(sys, scan) -> {kind=, mark=, pid=, workers=}: what can be seen of a VENDOR-WORKER-BUSY right now, for a
-- status code only. It changes no decision: rtp_lock_busy stays true for the same lock and nothing here removes anything.
-- A row is an observation, not a proof (lock study 05.11.2026, REPORT.ru.html): a dead holder does not mean the work ended
-- (a SIGKILLed rtp2 leaves its child running) and no file does not mean GL is quiet (a first run can erase the mark of a
-- second). Only 'no such /proc/<pid>' or a process that is not rtp2 counts as a dead holder; a failed read does not.
--   kind 'rtp-lock-dead' 'rtp-lock-live' 'tunnel-switch' 'workers' 'unidentified'; mark: the same file (inode, pid) or state
--   scan true: also count the workers (the whole of /proc, not on every tick); workers nil = not read
function M.vendor_busy_seen(sys,scan)
  local row={kind='unidentified',mark='no-file'}
  local st=sys.lstat(M.RTP_LOCK)
  if st then
    row.mark='rtp-lock:'..tostring(st.ino)
    local raw=st.type=='reg' and sys.read(M.RTP_LOCK) or nil
    local text=raw and #raw<=32 and string.match(raw,'^%s*(.-)%s*$') or ''
    if string.find(text,'^[1-9]%d*$') and #text<=10 then
      local pid=tonumber(text)
      row.pid=pid
      row.mark=row.mark..':'..text
      local base='/proc/'..text
      if not sys.exists(base) then row.kind='rtp-lock-dead'
      else
        local command=sys.read(base..'/cmdline')
        if command~=nil then row.kind=string.find(command,'rtp2',1,true) and 'rtp-lock-live' or 'rtp-lock-dead' end
      end
    end
  elseif M.tunnel_switch_locks(sys) then row.kind='tunnel-switch';row.mark='tunnel-switch' end
  if scan then
    local ok,seen=pcall(M.workers,sys,sys.clock()+2,true)
    if ok and seen.verified==true then row.workers=seen.busy end
    if row.mark=='no-file' and ((row.workers or 0)>0 or M.queues_busy(sys)) then row.kind='workers' end
    local okh,holders=pcall(M.busy_names,sys,sys.clock()+2)  -- a12-72d (A4): WHAT is busy, by name (read-only)
    if okh and type(holders)=='table' and #holders>0 then row.holders=holders end
  end
  return row
end

------------------------------------------------------------------------------------------------------
-- native_platform.assess(board, data)
------------------------------------------------------------------------------------------------------
-- mode 'idle': the /proc walk may come from the idle view (workers); nil/'fresh' = a full walk (every caller before a write)
function M.assess(sys,board,data,mode)
  local name=canon.is_object(board) and board.board_name or nil
  if name=='glinet,gl-mt6000' then return {} end
  if name~='glinet,mt3000-snand' then return {'UNSUPPORTED-BOARD'} end
  local errors={}
  local release=board.release
  if not canon.is_object(release) then release=canon.object({}) end
  if board.model~='GL.iNet GL-MT3000' or board.kernel~='5.4.211' or release.target~='mediatek/mt7981' or sys.machine()~='aarch64' then
    errors[#errors+1]='MT3000-FIRMWARE-UNVERIFIED'
  end
  local include=data.firewall_include
  if include==nil then include=canon.object({}) end
  if not canon.is_object(include) or include.path~='/usr/bin/rtp2.sh' or include.type~='script' or include.reload~='0'
     or not (include.enabled==nil or include.enabled==NULL or include.enabled=='1') then
    errors[#errors+1]='FW3-INCLUDE-CONTRACT-UNVERIFIED'
  end
  local ok=pcall(function()
    if sys.exists('/sbin/fw4') or sys.exists('/usr/sbin/fw4') then errors[#errors+1]='MT3000-FIREWALL-UNVERIFIED' end
    local zones=M.fw3_zones(sys)
    local settings=data.settings;if settings==nil then settings=canon.object({}) end
    local roles=identity.roles(settings)
    local unverified={}
    for _,zone in pairs(roles) do if not zones[zone] then unverified[#unverified+1]=zone end end
    table.sort(unverified)
    if #unverified>0 then
      -- a12-63 (F2): a zone absent from GL's own firewall config is a different, actionable fact (fw_zone_restore); a zone that is in the
      -- config but not loaded yet (the tunnel is down) stays FW3-SELECTED-ZONE-UNVERIFIED. Python: native_platform.assess
      local gone={}
      pcall(function() gone=require('fw_zone_restore').uci_missing(unverified) end)
      if #gone>0 then errors[#errors+1]='FW3-TUNNEL-ZONE-MISSING' end
      if #gone<#unverified then errors[#errors+1]='FW3-SELECTED-ZONE-UNVERIFIED' end
    end
  end)
  if not ok then errors[#errors+1]='FW3-RUNTIME-STATE-UNVERIFIED' end
  local pinned=pcall(function()
    for _,path in ipairs({'/etc/init.d/firewall','/etc/rc.common','/etc/init.d/dnsmasq','/usr/bin/gl_block_wan_access_exit'}) do
      if M.sha_file(sys,path,262144)~=M.PINS[path] then errors[#errors+1]='VENDOR-CODE-CHANGED' end
    end
  end)
  if not pinned then errors[#errors+1]='VENDOR-CODE-UNVERIFIED' end
  local quiet=pcall(function()
    if M.workers(sys,sys.clock()+2,nil,mode).busy>0 then errors[#errors+1]='VENDOR-WORKER-BUSY' end
    if queues_busy(sys) then errors[#errors+1]='VENDOR-WORKER-BUSY' end
  end)
  if not quiet then errors[#errors+1]='VENDOR-WORKER-QUIET-UNVERIFIED' end
  return py.unique(errors)
end

-- wait_quiet(): RTP backgrounds DNS restart and firewall reload; command exit is not done.
function M.wait_quiet(sys,seconds,sample,stopped)
  seconds=seconds or 20
  sample=sample or function(end_) return M.workers(sys,end_) end
  local clock=sys.clock
  local end_=clock()+seconds
  local quiet,count,unverified=nil,0,false
  while clock()<end_ do
    local ok,row=pcall(sample,end_)
    local busy,queues
    if ok then
      ok=type(row)=='table' and row.verified==true and type(row.busy)=='number' and row.busy%1==0 and row.busy>=0 and row.busy<=16
      if ok then busy=row.busy;queues=queues_busy(sys) end
    end
    if not ok then
      if type(row)=='table' and type(row.code)=='string' and not row.value_error then error(row,0) end  -- Stop/revision: not a busy worker
      quiet=nil;count=0;unverified=true
      sys.sleep(math.min(0.75,math.max(0,end_-clock())))
    else
      if clock()>=end_ then break end
      if busy>0 or queues then quiet=nil;count=0
      else
        quiet=quiet or clock();count=count+1
        if clock()-quiet>=3 and count>=4 then return end
      end
      sys.sleep(math.min(0.75,math.max(0,end_-clock())))
    end
  end
  value_error(unverified and 'VENDOR-WORKER-QUIET-UNVERIFIED' or 'VENDOR-WORKER-BUSY')
end

------------------------------------------------------------------------------------------------------
-- acceleration (Linux.acceleration: one read per process and on a change (a12-70 NETWD), like Python's ACCELERATION_CACHE)
------------------------------------------------------------------------------------------------------
local function lower(s) return string.lower(s) end
local function hook_message(message)  -- fullmatch (?:hnat[ _]*)?hook(?:_toggle)?\s*(?:(?:is|state|status|currently|:|=)\s*)*(enabled|disabled)[ !.]*
  local s=message
  if string.sub(s,1,4)=='hnat' then s=(string.gsub(string.sub(s,5),'^[ _]*','')) end
  if string.sub(s,1,4)~='hook' then return nil end
  s=string.sub(s,5)
  if string.sub(s,1,7)=='_toggle' then s=string.sub(s,8) end
  s=string.match(s,'^%s*(.*)$')
  while true do
    local moved=false
    for _,w in ipairs({'currently','status','state','is',':','='}) do
      if string.sub(s,1,#w)==w then s=string.match(string.sub(s,#w+1),'^%s*(.*)$');moved=true;break end
    end
    if not moved then break end
  end
  return string.match(s,'^(enabled)[ !%.]*$') or string.match(s,'^(disabled)[ !%.]*$')
end
M.hook_message=hook_message

function M.fresh_hook_state(lines,after)
  local list=require('fast_policy').splitlines(lines)
  for index=#list,1,-1 do
    local line=list[index]
    local stamp,message=string.match(line,'^%[%s*([%d%.]+)%]%s*(.*)$')
    local valid=stamp and (string.find(stamp,'^%d+$') or string.find(stamp,'^%d+%.%d+$'))
    if valid and tonumber(stamp)>=after then
      message=lower(message)
      if not string.find(message,'going to',1,true) then
        local v,state=string.match(message,'^value=([01]), hook is (%a+) now!$')
        if v and state==(v=='0' and 'disabled' or 'enabled') then return state end
        local m=hook_message(message)
        if m then return m end
      end
    end
  end
  return 'unknown'
end
function M.appended_hook_state(before,after)
  if not before or before=='' then return 'unknown' end
  local fp=require('fast_policy')
  local blines=fp.splitlines(before)
  local marker=blines[#blines]
  local lines=fp.splitlines(after)
  local index,count=nil,0
  for i,l in ipairs(lines) do if l==marker then count=count+1;index=index or i end end
  if count~=1 then return 'unknown' end
  local rest={}
  for i=index+1,#lines do rest[#rest+1]=lines[i] end
  return M.fresh_hook_state(table.concat(rest,'\n'),0)
end

local function is_mount(sys,path)
  local text=sys.read('/proc/self/mounts')
  if not text then return false end
  for line in string.gmatch(text,'[^\n]+') do
    local _,point=string.match(line,'^(%S+)%s+(%S+)')
    if point==path then return true end
  end
  return false
end

-- a12-70 NETWD (ROOT-CAUSE §7 P3; Python: native_switch.ACCELERATION_TTL/acceleration_key): the hook_toggle read printks a line into
-- the kernel ring every time; it was re-read every 60 s. Now once per process and again only on a change (the loaded acceleration
-- modules or the hook file appear/vanish; the writers call forget_acceleration) - a 6 h safety re-read.
-- a12-71 OPA-2d (Opus review 22.11): the cached hnat_runtime is the input of the HARDWARE-ACCELERATOR-UNVERIFIED / PAIR-PREPARATION-REQUIRED
-- safety checks, so a hook switched without a module change must not stay hidden for 6 h: the key also holds the text of the GL setting
-- file /etc/config/mtkhnat (a changed hnat setting reads again at once) and the safety re-read is ACCELERATION_TTL = 15 min (one printk line
-- per 15 min instead of per minute).
M.ACCELERATION_TTL=900
M.ACCELERATION_CONFIG='/etc/config/mtkhnat'
local accel_cache=nil
function M.acceleration_key(sys)
  local loaded={}
  for _,m in ipairs({'mtkhnat','mtk_hnat','shortcut_fe','fast_classifier'}) do if sys.exists('/sys/module/'..m) then loaded[#loaded+1]=m end end
  -- a12-72c (E9): the config is only a cache key (Python twin: read_text()[:4096]): a file longer than 4096 bytes is cut, never an error
  -- (sys.read raised OVERSIZE-FILE, nothing caught it: the Lua supervisor crashed three times and fell back to Python)
  local reader=sys.read_head or sys.read
  local rok,config=pcall(reader,M.ACCELERATION_CONFIG,4096)
  if not rok then config=nil end
  return table.concat(loaded,',')..'|'..(sys.exists('/sys/kernel/debug/hnat/hook_toggle') and '1' or '0')..'|'..(type(config)=='string' and config or '')
end
function M.acceleration(sys)
  local key=M.acceleration_key(sys)  -- no printk; a change of modules or of the hook file reads again
  if accel_cache and accel_cache.key==key and sys.clock()-accel_cache.time>=0 and sys.clock()-accel_cache.time<M.ACCELERATION_TTL then return py.copy(accel_cache.value) end
  local loaded={}
  for _,m in ipairs({'mtkhnat','mtk_hnat','shortcut_fe','fast_classifier'}) do if sys.exists('/sys/module/'..m) then loaded[#loaded+1]=m end end
  local rc,before=sys.exec({'dmesg'})
  if rc~=0 then before=nil else before=require('kernel').decode(before) end
  local runtime=sys.read('/sys/kernel/debug/hnat/hook_toggle',257)
  if runtime==nil then runtime='unknown' else runtime=string.match(runtime,'^%s*(.-)%s*$') end
  local hook_log={}
  if runtime=='' then
    local rc2,kernel_text=sys.exec({'dmesg'})
    if rc2==0 then
      kernel_text=require('kernel').decode(kernel_text)
      runtime=M.appended_hook_state(before,kernel_text)
      local lines={}
      for _,line in ipairs(require('fast_policy').splitlines(kernel_text)) do
        local l=lower(line)
        if string.find(l,'hook',1,true) and (string.find(l,'hnat',1,true) or string.find(l,'toggle',1,true)) then
          lines[#lines+1]=#line>200 and string.sub(line,-200) or line
        end
      end
      for i=math.max(1,#lines-2),#lines do hook_log[#hook_log+1]=lines[i] end
    end
  end
  local value=canon.object({loaded=canon.array(loaded),hnat_runtime=(runtime=='enabled' or runtime=='disabled') and runtime or 'unknown',
    hnat_state_text=py.prefix(runtime,256),hook_log=canon.array(hook_log),debugfs_mounted=is_mount(sys,'/sys/kernel/debug'),
    hook_exists=sys.exists('/sys/kernel/debug/hnat/hook_toggle')})
  accel_cache={value=py.copy(value),time=sys.clock(),key=key}
  return value
end
function M.forget_acceleration() accel_cache=nil end

------------------------------------------------------------------------------------------------------
-- preparation_control.auto_blocker
------------------------------------------------------------------------------------------------------
local BOOT='^%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x$'
local function lower_hex(s) return not string.find(s,'[A-F]') end
local ACTIONS={['wg-autostart']=true,['ovpn-autostart']=true,['source-autostart']=true,['target-autostart']=true,['vpn-boot']=true,
  ['sfe-boot']=true,hnat=true,['flow-offload']=true,['sfe-autoload']=true}
function M.preparation_records(sys,persist)
  local directory=persist..'/preparation-changes'
  local st=sys.lstat(directory)
  if st and st.type=='lnk' then value_error('PREPARATION-BACKUP-UNVERIFIED') end
  if not st then return {} end
  if st.type~='dir' then value_error('PREPARATION-BACKUP-UNVERIFIED') end
  local names=sys.dir(directory) or {}
  if #names>64 then value_error('PREPARATION-HISTORY-LIMIT') end
  local rows={}
  for _,name in ipairs(names) do
    local path=directory..'/'..name
    local fst=sys.lstat(path)
    if not string.find(name,'^%x+%.json$') or #name~=37 or not lower_hex(name) or not fst or fst.type~='reg' or fst.size>65536 then
      value_error('PREPARATION-BACKUP-UNVERIFIED')
    end
    local text=sys.read(path,4*1024*1024)
    local ok,envelope=pcall(canon.decode,text or '')
    if not ok then value_error('PREPARATION-RECOVERY-REQUIRED') end
    local data=canon.is_object(envelope) and envelope.data or nil
    local function stamp(v) local x=canon.number(v);return x~=nil and type(v)~='boolean' and x>0 and x<1e12 end
    if not canon.is_object(data) or envelope.sha256~=canon.digest(data) or type(data.action)~='string' or not ACTIONS[data.action]
       or data.state~='VERIFIED' or type(data.restart_required)~='boolean' or type(data.boot_id)~='string'
       or not string.find(data.boot_id,BOOT) or not lower_hex(data.boot_id) or not stamp(data.time) or not stamp(data.verified_at)
       or not canon.is_object(data.before) or not (data.board=='mt3000' or data.board=='mt6000')
       or type(data.revision)~='string' or #data.revision~=64 or not string.find(data.revision,'^[a-f0-9]+$') then
      value_error('PREPARATION-RECOVERY-REQUIRED')
    end
    rows[#rows+1]=data
  end
  return rows
end
function M.boot_id(sys)
  local text=M.read_limited(sys,'/proc/sys/kernel/random/boot_id',128)
  local value=string.match(text,'^%s*(.-)%s*$')
  if not string.find(value,BOOT) or not lower_hex(value) then value_error('PREPARATION-PLATFORM-UNVERIFIED') end
  return value
end
function M.auto_blocker(sys,persist)
  local ok,result=pcall(function()
    local rows=M.preparation_records(sys,persist)
    if #rows>0 then
      local boot=nil
      for _,row in ipairs(rows) do
        if row.restart_required then
          boot=boot or M.boot_id(sys)
          if row.boot_id==boot then return 'PREPARATION-RESTART-REQUIRED' end
        end
      end
    end
    return nil
  end)
  if not ok then return 'PREPARATION-RECOVERY-REQUIRED' end
  return result
end

-- preparation_status.snapshot(settings): the persistent MT3000 preparation checks
M.AUTOLOAD_SHA='8aad0842bbf4de46c61719fba3237d3127cee632f4312807ff3b591d388b2f49'
function M.preparation_snapshot(sys,settings)
  local checks={}
  local function add(code,state) checks[#checks+1]={code=code,state=state} end
  local function flag(name,expected)
    local rc,out=sys.exec({'uci','-q','get',name},{timeout=2})
    if rc==1 then return 'fail' end
    if rc~=0 or #out>128 or string.find(out,'[\128-\255]') then return 'unknown' end
    return string.match(out,'^%s*(.-)%s*$')==expected and 'pass' or 'fail'
  end
  local board=nil
  local st=sys.lstat('/tmp/sysinfo/board_name')
  if st and st.type~='lnk' and st.size<=128 then
    local text=sys.read('/tmp/sysinfo/board_name',128)
    if text and not string.find(text,'[\128-\255]') then board=string.match(text,'^%s*(.-)%s*$') end
  end
  if board~='glinet,mt3000-snand' then
    return {scope='persistent-mt3000-preparation',state=(board and board~='') and 'unsupported' or 'unknown',checks={},native_permission=false,external_lan_verified=false}
  end
  add('PREP-HNAT-CONFIG',flag('mtkhnat.global.enable','0'))
  local ok,selected=pcall(identity.roles,settings or canon.object({}))
  if not ok then selected={} end
  for _,role in ipairs({'source','target'}) do
    local name=selected[role]
    add('PREP-'..string.upper(role)..'-AUTOSTART',name and flag('network.'..name..'.auto','0') or 'unknown')
  end
  for _,pair_ in ipairs({{'vpn-client','PREP-STOCK-VPN-BOOT'},{'shortcut-fe','PREP-SFE-BOOT'}}) do
    local links=sys.dir('/etc/rc.d')
    if not links then add(pair_[2],'unknown')
    else
      local active=false
      for _,name in ipairs(links) do
        if string.sub(name,1,1)=='S' and string.find(string.sub(name,2,3),'^%d%d$') and string.sub(name,4)==pair_[1] then active=true end
      end
      add(pair_[2],active and 'fail' or 'pass')
    end
  end
  local autoload='/etc/modules.d/09-shortcut-fe'
  local saved='/etc/homensai-vpn/disabled-module-autoload/09-shortcut-fe'
  local state
  if sys.lstat(autoload) then state='fail'
  else
    local s=sys.lstat(saved)
    if not s or s.type~='reg' or s.size>4096 then state='unknown'
    else
      local text=sys.read(saved,4096)
      state=(text and canon.sha256(text)==M.AUTOLOAD_SHA) and 'pass' or 'unknown'
    end
  end
  add('PREP-SFE-AUTOLOAD',state)
  local mok,modules=pcall(function()
    local s=sys.lstat('/proc/modules')
    if not s or s.type=='lnk' or s.size>262144 then value_error('MODULES') end
    local text=sys.read('/proc/modules',262144)
    if not text or string.find(text,'[\128-\255]') then value_error('MODULES') end
    local set={}
    for line in string.gmatch(text,'[^\n]+') do local first=string.match(line,'^%s*(%S+)');if first then set[first]=true end end
    return set
  end)
  if not mok then add('PREP-SFE-RUNTIME','unknown')
  else add('PREP-SFE-RUNTIME',(modules.shortcut_fe or modules.shortcut_fe_ipv6 or modules.fast_classifier) and 'fail' or 'pass') end
  local all=true
  for _,c in ipairs(checks) do if c.state~='pass' then all=false end end
  return {scope='persistent-mt3000-preparation',state=all and 'pass' or 'incomplete',checks=checks,native_permission=false,external_lan_verified=false}
end

------------------------------------------------------------------------------------------------------
-- the pinned stock programs
------------------------------------------------------------------------------------------------------
function M.audit_pins(sys,lib)
  local text=sys.read((lib or '/usr/lib/homensai-vpn')..'/native-audit-hashes.json')
  if not text then value_error('VENDOR-CODE-UNVERIFIED') end
  local value=canon.decode(text)
  if not canon.is_object(value) then value_error('VENDOR-CODE-UNVERIFIED') end
  return value
end
function M.slot_contract_verified(sys,lib)
  local ok,result=pcall(function()
    local pins=M.audit_pins(sys,lib)
    for _,name in ipairs({'/usr/bin/rtp2.sh','/usr/bin/setup_instance'}) do
      if pins[name]==nil or M.sha_file(sys,name)~=pins[name] then return false end
    end
    return true
  end)
  return ok and result==true
end

------------------------------------------------------------------------------------------------------
-- rtp_boot: the exact pinned stock boot prefix (empty runtime directories and the zero-byte RTP gate)
------------------------------------------------------------------------------------------------------
M.RTP_BOOT_PINS={['/etc/init.d/vpn-client']='3b751f0691202bc930b8113d7b55d0a38003369c015c672d0797723f1aa79e9a',
  ['/usr/bin/rtp2.sh']='d6863630241e0bc68f56cc1eb8ccca45006083c1166e742e8500b28b5e2a544e'}
local RTP_CODE='RTP-BOOT-PRECONDITION-UNVERIFIED'
local function rtp_refuse() value_error(RTP_CODE) end

local euid=nil
function M.rtp_checked(sys,path,opts)
  opts=opts or {}
  local info=sys.lstat_exact(path)
  if not info then if opts.optional then return nil end;rtp_refuse() end
  euid=euid or sys.euid()
  local kind_ok=(opts.directory and info.type=='dir') or ((not opts.directory) and info.type=='reg')
  local writable=math.floor(info.mode/2)%2==1 or math.floor(info.mode/16)%2==1  -- st_mode & 0o022
  if info.type=='lnk' or info.uid~=euid or not kind_ok or (writable and not opts.temporary_root)
     or ((not opts.directory) and info.size~=0) then rtp_refuse() end
  if opts.temporary_root and info.mode%4096~=1023 then rtp_refuse() end  -- S_IMODE == 0o1777
  return info
end
function M.rtp_contract(sys)
  for name,sha in pairs(M.RTP_BOOT_PINS) do
    local st=sys.lstat(name)
    if not st or st.type~='reg' or st.size>262144 or M.sha_file(sys,name)~=sha then rtp_refuse() end
  end
  for _,pair_ in ipairs({{'/tmp/sysinfo/board_name','glinet,mt3000-snand'},{'/etc/glversion','4.11.0'}}) do
    local st=sys.lstat(pair_[1])
    local text=st and st.type=='reg' and st.size<=128 and sys.read(pair_[1],128) or nil
    if not text or string.match(text,'^%s*(.-)%s*$')~=pair_[2] then rtp_refuse() end
  end
  M.rtp_checked(sys,'/tmp',{directory=true,temporary_root=true})
  M.rtp_checked(sys,'/tmp/run',{directory=true})
end
function M.rtp_ready(sys)
  M.rtp_contract(sys)
  for _,name in ipairs({'/tmp/resolv.conf.d','/tmp/hosts.vpn'}) do M.rtp_checked(sys,name,{directory=true}) end
  M.rtp_checked(sys,'/tmp/run/vpn-client-booted')
  return true
end
function M.rtp_assess(sys)
  M.rtp_contract(sys)
  local ready=true
  for _,name in ipairs({'/tmp/resolv.conf.d','/tmp/hosts.vpn'}) do if M.rtp_checked(sys,name,{directory=true,optional=true})==nil then ready=false end end
  if M.rtp_checked(sys,'/tmp/run/vpn-client-booted',{optional=true})==nil then ready=false end
  return {safe=true,ready=ready,kernel_verified=false}
end
-- Boot recovery (soak trial 31.10.2026, alpha11 evidence): after a power cut the stock boot prefix (tmpfs) is gone and
-- with Auto off nothing recreates it, so every rollback refused RTP-BOOT-PRECONDITION-UNVERIFIED until
-- ROLLBACK-GIVEN-UP, and Start then refused TRANSACTION-IN-PROGRESS: a dead end only a reinstall could open.
-- The supervisor's own recovery recreates exactly the prefix stock boot creates (two empty directories, the
-- zero-byte gate) with the same checks as prepare(), without an Auto intent: it is no Auto start and no consent.
function M.rtp_recovery_prefix(sys)
  M.rtp_contract(sys)
  for _,path in ipairs({'/tmp/resolv.conf.d','/tmp/hosts.vpn'}) do
    if M.rtp_checked(sys,path,{directory=true,optional=true})==nil then sys.mkdir(path,493) end
  end
  if M.rtp_checked(sys,'/tmp/run/vpn-client-booted',{optional=true})==nil then sys.create_exclusive('/tmp/run/vpn-client-booted','') end
  return M.rtp_ready(sys)
end
-- rtp_boot.prepare(revision): under the control lock, only for the running pair session of this revision
function M.rtp_prepare(env,sys,revision)
  local ctl=require('auto_control')
  local T=require('transaction')
  local pair=require('pair')
  local ok,result=pcall(function()
    return env.run.lock(function()
      T.require_control_revision(env,revision)
      local requested=pair.intent(env);local state=pair.read_state(env)
      if requested.mode~='on' or requested.revision~=revision or not py.eq(requested.id,state.id) or state.revision~=revision
         or not (state.phase=='STARTING' or state.phase=='RUNNING' or state.phase=='HELD') then ctl.refuse('CLIENT-STOP') end
      M.rtp_assess(sys)
      local dirs={'/tmp/resolv.conf.d','/tmp/hosts.vpn'}
      local marker='/tmp/run/vpn-client-booted'
      local before_dirs={}
      for i,path in ipairs(dirs) do before_dirs[i]=M.rtp_checked(sys,path,{directory=true,optional=true})~=nil end
      local before_marker=M.rtp_checked(sys,marker,{optional=true})~=nil
      if before_dirs[1] and before_dirs[2] and before_marker then M.rtp_ready(sys);return {prepared=true,changed=false,kernel_verified=false} end
      local record=canon.object({revision=revision,state='PREPARED',before=canon.object({directories=canon.array(before_dirs),marker=before_marker})})
      ctl.write_json(env.run,env.runtime..'/rtp-boot-preparation.json',record)
      for _,path in ipairs(dirs) do
        T.require_control_revision(env,revision)
        if M.rtp_checked(sys,path,{directory=true,optional=true})==nil then sys.mkdir(path,493) end
        M.rtp_checked(sys,path,{directory=true})
      end
      T.require_control_revision(env,revision)
      if M.rtp_checked(sys,marker,{optional=true})==nil then sys.create_exclusive(marker,'') end
      M.rtp_ready(sys)
      T.require_control_revision(env,revision)
      record.state='VERIFIED';ctl.write_json(env.run,env.runtime..'/rtp-boot-preparation.json',record)
      return {prepared=true,changed=true,kernel_verified=false}
    end,env.runtime)
  end)
  if ok then return result end
  if type(result)=='table' and result.code=='CLIENT-STOP' then error(result,0) end
  if type(result)=='table' and result.code and not result.value_error and result.code~=RTP_CODE then error(result,0) end
  ctl.refuse(RTP_CODE)
end

return M
