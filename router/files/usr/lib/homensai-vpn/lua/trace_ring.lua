-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- trace_ring.lua: a12-33 TRACE RING (owner decision 15.11.2026 ~15:50). A per-second trace of what the monitor saw (the heartbeat pulse
-- rtt_watch once a second, the result of every probe pass) lives in a RAM ring under /tmp - two segments of SEGMENT_LINES lines, about
-- the last 10 minutes - and goes to flash ONLY on an event: a channel switch, a channel failure or CHANNEL-CONGESTED-ON, the start of the
-- monitor when a ring of the run before survived (a restart without a reboot; a reboot clears /tmp) and the owner's Stop. One dump is
-- at most DUMP_MAX bytes (the newest lines), at most KEEP dump files are kept, events closer than DUMP_GAP s share one dump (the
-- restart dump is never held back); every dump leaves ONE log line 'TRACE-DUMPED: <reason> <file> <bytes> B (<lines> lines)'.
-- a12-34: the dump file is fsynced before its rename (M.fsync: nixio, else busybox `sync <file>`), as the Python twin.
-- Observation-grade: decides nothing, never raises. Python twin: trace_ring.py (same names, constants, file format and log line).
local canon=require('canon')

local M={}
M.RAM_DIR='/tmp/homensai-vpn-trace'
M.FLASH_DIR='/etc/homensai-vpn/trace'
M.SEGMENT_LINES=300
M.LINE_MAX=512
M.DUMP_MAX=65536
M.KEEP=5
M.DUMP_GAP=60
M.DETAIL_MAX=160  -- a12-34: the failed channels named in the TRACE-DUMPED line (at most 3, cut here)
M.CODE='TRACE-DUMPED'
M.REASONS={switch=true,failure=true,congested=true,restart=true,stop=true}
local CUR,PREV='trace.cur','trace.prev'

local function read(path)
  local f=io.open(path,'rb');if not f then return '' end
  local t=f:read('*a') or '';f:close();return t
end
local function exists(path) return os.rename(path,path)==true end
local function safe_dir(path) return type(path)=='string' and string.match(path,'^/[A-Za-z0-9_./-]+$')~=nil and not string.find(path,'..',1,true) end
-- POSIX single-quote; callers also pass only paths that matched safe_dir (test_shell_quote.lua: every path goes through shq)
local function shq(s) return "'"..(string.gsub(s,"'",[['\'']])).."'" end
local function mkdir(path)
  if exists(path) then return true end
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.mkdirr then return nfs.mkdirr(path)~=nil end
  if not safe_dir(path) then return false end
  return os.execute('mkdir -p '..shq(path)..' 2>/dev/null')==0
end
local function list(path)
  local out={}
  local ok,nfs=pcall(require,'nixio.fs')
  if ok and type(nfs)=='table' and nfs.dir then
    local dok,iter=pcall(nfs.dir,path)
    if dok and iter then for n in iter do out[#out+1]=n end end
    return out
  end
  if not safe_dir(path) then return out end
  local h=io.popen('ls -1A '..shq(path)..' 2>/dev/null')
  if h then for n in h:lines() do out[#out+1]=n end;h:close() end
  return out
end
local function count_lines(text) local _,n=string.gsub(text,'\n','\n');return n end
-- a12-34: fsync of ONE file before its rename (Python: os.fsync of the dump). nixio File:sync on a read descriptor (Linux fsync works on
-- any descriptor), else busybox `sync <file>` (fsync of that file only, busybox >= 1.26; GL 4.x has 1.33). Never the whole-system
-- `sync`: a dump is an event, but it must not flush every dirty page of the router (no wear beyond this file). true when done.
function M.fsync(path)
  local ok,res=pcall(function()
    local nok,nixio=pcall(require,'nixio')
    if nok and type(nixio)=='table' and nixio.open then
      local h=nixio.open(path,'r')
      if h then local s=h:sync();h:close();if s then return true end end
    end
    if not safe_dir(path) then return false end
    return os.execute('sync '..shq(path)..' 2>/dev/null')==0
  end)
  return ok and res==true
end

local Ring={}
Ring.__index=Ring
-- opts: ram, flash, log(text), clock() monotonic, wall(). Python: trace_ring.Ring
function M.new(opts)
  opts=opts or {}
  return setmetatable({ram=opts.ram or M.RAM_DIR,flash=opts.flash or M.FLASH_DIR,log=opts.log,
    clock=opts.clock or os.time,wall=opts.wall or os.time,lines=nil,dumped_at=nil},Ring)
end
function Ring:count()
  if self.lines==nil then self.lines=count_lines(read(self.ram..'/'..CUR)) end
  return self.lines
end
-- one line [wall, kind, row] (canonical JSON, at most LINE_MAX bytes, else dropped); true when written
function Ring:record(kind,row)
  local ok,res=pcall(function()
    local line=canon.encode(canon.array({math.floor(canon.number(self.wall()) or 0),tostring(kind),row==nil and canon.null or row}))..'\n'
    if #line>M.LINE_MAX then return false end
    if not mkdir(self.ram) then return false end
    if self:count()>=M.SEGMENT_LINES then
      os.remove(self.ram..'/'..PREV)
      if not os.rename(self.ram..'/'..CUR,self.ram..'/'..PREV) then return false end
      self.lines=0
    end
    local f=io.open(self.ram..'/'..CUR,'ab');if not f then return false end
    local wrote=f:write(line)~=nil;f:close()
    if wrote then self.lines=self:count()+1 end
    return wrote
  end)
  return ok and res==true
end
-- the ring, oldest first, cut to the newest DUMP_MAX bytes at a line start
function Ring:text()
  local data=read(self.ram..'/'..PREV)..read(self.ram..'/'..CUR)
  if #data>M.DUMP_MAX then
    data=string.sub(data,-M.DUMP_MAX)
    local cut=string.find(data,'\n',1,true)
    data=cut and string.sub(data,cut+1) or ''
  end
  return data
end
function Ring:rotate()
  local names={}
  for _,n in ipairs(list(self.flash)) do
    if string.match(n,'^trace%-%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%-%l+%.log$') or string.match(n,'^trace%-%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%-%l+%-%d+%.log$') then names[#names+1]=n end
  end
  table.sort(names)
  for i=1,#names-M.KEEP do os.remove(self.flash..'/'..names[i]) end
end
-- dump the ring to flash for an event (REASONS) -> the file name or nil
-- a12-34: detail (the failed channels 'id code, ...') ends the log line as ' after <detail>'. Python: Ring.event
function Ring:event(reason,force,detail)
  local ok,res=pcall(function()
    if not M.REASONS[reason] then return nil end
    local now=canon.number(self.clock()) or 0
    if not force and self.dumped_at~=nil and now-self.dumped_at>=0 and now-self.dumped_at<M.DUMP_GAP then return nil end
    local data=self:text()
    if data=='' then return nil end
    if not mkdir(self.flash) then return nil end
    local base='trace-'..os.date('!%Y%m%d-%H%M%S',math.floor(canon.number(self.wall()) or 0))..'-'..reason
    local name=base..'.log';local n=1
    while exists(self.flash..'/'..name) do n=n+1;name=base..'-'..string.format('%d',n)..'.log' end
    local path=self.flash..'/'..name
    local f=io.open(path..'.tmp','wb');if not f then return nil end
    local wrote=f:write(data)~=nil;f:close()
    if wrote then M.fsync(path..'.tmp') end  -- a12-34: on flash before the rename (as Python); no fsync -> the dump still goes
    if not wrote or not os.rename(path..'.tmp',path) then os.remove(path..'.tmp');return nil end
    self.dumped_at=now
    self:rotate()
    local tail=(type(detail)=='string' and detail~='') and (' after '..string.sub(detail,1,M.DETAIL_MAX)) or ''
    if self.log then pcall(self.log,M.CODE..': '..reason..' '..name..' '..string.format('%d',#data)..' B ('..string.format('%d',count_lines(data))..' lines)'..tail) end
    return name
  end)
  if ok then return res end
  return nil
end
-- at the monitor start: a ring of the run before (no reboot in between) goes to flash once ('restart')
function Ring:survived()
  if self:text()~='' then return self:event('restart',true) end
  return nil
end

-- the events of one monitor seen pass by pass (switch / failure / stop). Python: trace_ring.Watch
local Watch={}
Watch.__index=Watch
function M.watch() return setmetatable({active=nil,codes={},requested=nil,detail=nil},Watch) end
-- codes: {id -> code or false (no code)}; -> list of reasons (switch, failure, stop)
function Watch:observe(active,codes,requested)
  local out={}
  if type(active)=='string' and active~='' and type(self.active)=='string' and self.active~='' and active~=self.active then out[#out+1]='switch' end
  if type(active)=='string' and active~='' then self.active=active end
  -- a12-34 (install of -33: two 'failure' dumps while Auto was off after a P4 cut): a failure counts only while the owner's Auto is on
  -- (this pass, else the last known request); self.detail names the failed channels for the log line. Python: Watch.observe
  local wanted=(requested=='on' or requested=='off') and requested or self.requested
  local failed={}
  for id,code in pairs(codes or {}) do
    if self.codes[id]==false and code~=false then failed[#failed+1]=tostring(id)..' '..tostring(code) end
    self.codes[id]=code
  end
  table.sort(failed)
  local shown={};for i=1,math.min(3,#failed) do shown[i]=failed[i] end
  self.detail=#failed>0 and table.concat(shown,', ') or nil
  if #failed>0 and wanted=='on' then out[#out+1]='failure' end
  if self.requested=='on' and requested=='off' then out[#out+1]='stop' end
  if requested=='on' or requested=='off' then self.requested=requested end
  return out
end
return M
