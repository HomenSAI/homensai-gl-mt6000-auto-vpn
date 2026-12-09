-- a12-67: the cached 'status' answer (status_cache.lua) and the monitor's snapshot step (Monitor:status_snapshot_tick).
-- Python twin: tests/test_status_cache.py (shared cases tests/status_cache_cases.json; it also runs the rpcd plugin).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local sc=require('status_cache')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../status_cache_cases.json'))
local function plain(v) if v==NULL then return nil end;if canon.is_float(v) then return v.value end;return v end

t.test('part: shared cases',function()
  for _,c in ipairs(CASES.part) do t.eq(sc.part(c.text),plain(c.part),c.text) end
end)

t.test('file: shared cases (stamp line, then the part)',function()
  for _,c in ipairs(CASES.file) do t.eq(sc.file(c.part,plain(c.uptime),plain(c.wall)),c.out) end
end)

t.test('due: shared cases',function()
  for _,c in ipairs(CASES.due) do
    t.eq(sc.due(plain(c.now),plain(c.last),c.want,c.has_part,c.published),c.due,c.why)
  end
end)

t.test('code: shared cases',function()
  for _,c in ipairs(CASES.code) do t.eq(sc.code(plain(c.age)),plain(c.code),tostring(plain(c.age))) end
end)

t.test('serve and busy: shared cases',function()
  for _,c in ipairs(CASES.serve) do t.eq(sc.serve(c.part,plain(c.server_time),plain(c.age)),c.out,c.part) end
  for _,c in ipairs(CASES.busy) do t.eq(sc.busy(plain(c.published),plain(c.server_time)),c.out,tostring(plain(c.published))) end
end)

t.test('snapshot: shared cases (server_time dropped, snapshot_ms added, canonical)',function()
  for _,c in ipairs(CASES.snapshot) do t.eq(sc.snapshot(c.reply,plain(c.cost_ms)),c.part) end
end)

-- the monitor step with a fake runner (files in memory) and a counting status_reply
local Monitor=require('monitor').Monitor
local function fake(clock)
  local files={}
  local runner={clock=function() return clock.now end,wall=function() return 1794000000+clock.now end,
    exists=function(p) return files[p]~=nil end,remove=function(p) files[p]=nil end,
    write_ram=function(p,text) files[p]=text end}
  local builds=0
  local self={runner=runner,runtime='/run',status=nil,
    rpc={status_reply=function() builds=builds+1;return canon.object({version='v',server_time=canon.float(clock.now),n=builds}) end}}
  return self,files,function() return builds end
end

t.test('monitor: nothing before the first pass, first snapshot at once, then only on demand and at most every 1 s',function()
  local clock={now=100}
  local self,files,builds=fake(clock)
  t.eq(Monitor.status_snapshot_tick(self),false,'no published pass')
  self.status=canon.object({time=1})
  t.eq(Monitor.status_snapshot_tick(self),true,'first snapshot without being asked')
  t.eq(files['/run/'..sc.PART],'100 1794000100'..string.char(10)..'{"n":1,"snapshot_ms":0,"version":"v",')
  clock.now=105
  t.eq(Monitor.status_snapshot_tick(self),false,'nobody asked: no work')
  files['/run/'..sc.WANT]=''
  t.eq(Monitor.status_snapshot_tick(self),true,'asked')
  t.eq(files['/run/'..sc.WANT],nil,'marker consumed before the build')
  files['/run/'..sc.WANT]=''
  clock.now=105.4
  t.eq(Monitor.status_snapshot_tick(self),false,'rate limit')
  t.eq(files['/run/'..sc.WANT],'','the request stays for the next second')
  clock.now=106.1
  t.eq(Monitor.status_snapshot_tick(self),true)
  t.eq(builds(),3,'three builds for many polls')
end)

t.test('monitor: a failing build leaves the old snapshot and asks nothing twice in the same second',function()
  local clock={now=10}
  local self,files=fake(clock)
  self.status=canon.object({time=1})
  Monitor.status_snapshot_tick(self)
  local old=files['/run/'..sc.PART]
  self.rpc.status_reply=function() error('boom') end
  files['/run/'..sc.WANT]='';clock.now=12
  t.eq(pcall(Monitor.status_snapshot_tick,self),false)
  t.eq(files['/run/'..sc.PART],old,'old snapshot kept (served with its age)')
  t.eq(Monitor.status_snapshot_tick(self),false,'no retry storm inside the same second')
end)

t.run()
