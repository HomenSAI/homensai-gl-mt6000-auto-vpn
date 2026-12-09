-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- mem_watch.lua (a12-70 A70-LEAK): the monitor daemon watches its own memory.
-- Stand 22.11.2026 (MT3000, -69): monitor.lua RSS grew 20 -> 80 MB in ~2 h (sawtooth, ~2 MB/min, also with Auto stopped),
-- MemAvailable fell to 45 MB, three hard hangs 1.5-3 h after boot. A fresh process (procd respawn) was back at 20 MB.
-- What this module does, every CHECK_EVERY seconds from the monitor's 1 s watcher:
--  * reads the Lua heap (collectgarbage 'count') and the process RSS (/proc/self/status VmRSS);
--  * on request (touch <runtime>/lua-monitor-mem.request) writes <runtime>/lua-monitor-mem.json: heap, RSS, the uloop
--    objects held, and a census of the largest reachable tables by path (names the growing table on a live router);
--  * self-watch (option monitor_self_watch, default '1'): when the heap after a full collection, or the RSS, stays above
--    its limit (option monitor_heap_limit_mb, default 40; option monitor_rss_limit_mb, default 64) for STRIKES checks in a
--    row, it logs VPN-MON-080 MONITOR-SELF-RESTART and asks the caller to end the process; procd starts a fresh one.
--    a12-71 OPA-4 (Opus review 22.11): above the limit is no leak by itself - the stand's monitor climbs to a BOUNDED shelf of 78-110 MB
--    (time windows, caches, allocator fragmentation) and would restart every hour for nothing. The restart now needs a sustained
--    GROWTH above the limit: the mean of the last WINDOW_S seconds against the mean of the WINDOW_S before it, per hour, at least
--    option monitor_growth_mb_h (default 16), and only after SETTLE_S seconds of process age (the ramp to the shelf is over). Memory
--    above a hard CEILING (option monitor_rss_ceiling_mb default 128, monitor_heap_ceiling_mb default 80) restarts at once as before.
--    Nothing of the tunnels, routes, firewall or Auto is touched: only this monitor process restarts (a few seconds without
--    a fresh status). A heap above 3/4 of the limit is logged once per run as VPN-MON-081 MONITOR-HEAP-HIGH.
--  * the collector pause (option monitor_gc_pause, default 110 instead of Lua's 200): the heap no longer doubles between
--    cycles, which is most of the monitor's RSS (lab: natural peak 18.6 -> 11.5 MB at 2.2 h).
-- The Python twin: memwatch.py (the same rules for agent.py's monitor loop).
local M={}
M.CHECK_EVERY=60
M.STRIKES=3
M.HEAP_LIMIT_MB=40
M.RSS_LIMIT_MB=64
M.GC_PAUSE=110  -- Lua's default 200 lets the heap double before a cycle; lab A70-LEAK: natural peak 18.6 -> 11.5 MB, CPU +7 %
M.MIN_LIMIT_MB=32  -- Nano X3: above a fresh monitor's natural RSS (~20 MB), a limit can never loop restarts
M.GROWTH_KB=4096  -- Nano 2cc5c06e X1: growth beyond the last self-restart that ends the hour's pause
M.WINDOW_S=1800  -- a12-71 OPA-4: the two mean windows of the growth slope (the last 30 min against the 30 min before)
M.SETTLE_S=9000  -- a12-71 OPA-4: process age before a growth restart (stand: the ramp to the shelf takes ~70 min, plus two windows)
M.GROWTH_MB_H=16;M.MAX_GROWTH_MB_H=512  -- option monitor_growth_mb_h: growth per hour that is a leak, not a shelf
M.RSS_CEILING_MB=128;M.HEAP_CEILING_MB=80  -- options monitor_rss_ceiling_mb / monitor_heap_ceiling_mb: restart at once above
M.MAX_CEILING_MB=800
M.SAMPLES=130  -- the ring of checks kept in RAM (2 h of CHECK_EVERY)
M.RESTART_GAP=3600  -- Nano X3: at most one self-restart per hour (the record in RAM survives the restart)
M.MAX_LIMIT_MB=400
M.REQUEST='lua-monitor-mem.request'
M.REPORT='lua-monitor-mem.json'
M.RECORD='monitor-self-restart.json'
M.CODE_RESTART='MONITOR-SELF-RESTART'
M.NUMBER_RESTART='VPN-MON-'..'080'
M.CODE_HIGH='MONITOR-HEAP-HIGH'
M.NUMBER_HIGH='VPN-MON-'..'081'
M.TEXT={
  [M.CODE_RESTART]={ru='монитор перезапускает сам себя: его память выше предела; туннели и Auto не затронуты',
    en='the monitor restarts itself: its memory is above the limit; tunnels and Auto are not touched'},
  [M.CODE_HIGH]={ru='память монитора выше 3/4 предела самоконтроля',en='the monitor memory is above 3/4 of the self-watch limit'},
}

local function opt(config,name)
  if type(config)~='string' then return nil end
  for line in string.gmatch(config,'[^\n]+') do
    local k,v=string.match(line,"^%s*option%s+([%w_]+)%s+'([^']*)'")
    if not k then k,v=string.match(line,'^%s*option%s+([%w_]+)%s+"([^"]*)"') end
    if not k then k,v=string.match(line,'^%s*option%s+([%w_]+)%s+(%S+)') end
    if k==name then return v end
  end
  return nil
end
-- settings from the text of /etc/config/homensai-vpn (only config main 'main' carries these options)
function M.settings(config)
  local function mb(name,default)
    local v=tonumber(opt(config,name))
    if v and v%1==0 and v>=M.MIN_LIMIT_MB and v<=M.MAX_LIMIT_MB then return v end
    return default
  end
  local on=opt(config,'monitor_self_watch')
  local pause=tonumber(opt(config,'monitor_gc_pause'))
  if not (pause and pause%1==0 and pause>=100 and pause<=200) then pause=M.GC_PAUSE end
  -- a12-71 OPA-4: the growth that makes it a leak (MB per hour) and the hard ceilings (never below the limit of the same metric)
  local growth=tonumber(opt(config,'monitor_growth_mb_h'))
  if not (growth and growth%1==0 and growth>=1 and growth<=M.MAX_GROWTH_MB_H) then growth=M.GROWTH_MB_H end
  local function ceiling(name,default,limit)
    local v=tonumber(opt(config,name))
    if not (v and v%1==0 and v>=M.MIN_LIMIT_MB and v<=M.MAX_CEILING_MB) then v=default end
    return math.max(v,limit)
  end
  local heap_mb,rss_mb=mb('monitor_heap_limit_mb',M.HEAP_LIMIT_MB),mb('monitor_rss_limit_mb',M.RSS_LIMIT_MB)
  return {enabled=on~='0' and on~='off' and on~='false',heap_mb=heap_mb,rss_mb=rss_mb,gc_pause=pause,growth_kb_h=growth*1024,
    heap_ceiling_mb=ceiling('monitor_heap_ceiling_mb',M.HEAP_CEILING_MB,heap_mb),rss_ceiling_mb=ceiling('monitor_rss_ceiling_mb',M.RSS_CEILING_MB,rss_mb)}
end

-- a12-71 OPA-4: growth per hour (KB/h) of a metric over the ring of checks: the mean of the samples of the last WINDOW_S seconds
-- against the mean of the WINDOW_S before them (centres WINDOW_S apart), nil when either window holds fewer than 2/3 of the checks
-- it should (a gap, a young process). rows: {{t,heap_kb,rss_kb},...}
function M.growth(rows,now,index)
  local a,na,b,nb=0,0,0,0
  for _,r in ipairs(rows) do
    local v=r[index]
    if v~=nil then
      local age=now-r[1]
      if age>=0 and age<M.WINDOW_S then a=a+v;na=na+1
      elseif age>=M.WINDOW_S and age<2*M.WINDOW_S then b=b+v;nb=nb+1 end
    end
  end
  local need=math.floor(M.WINDOW_S/M.CHECK_EVERY*2/3)
  if na<need or nb<need then return nil end
  return (a/na-b/nb)*3600/M.WINDOW_S
end

function M.rss_kb(read)
  local text=read and read('/proc/self/status')
  if type(text)~='string' then return nil end
  return tonumber(string.match(text,'VmRSS:%s*(%d+)'))
end

-- census(roots, limit): entries of every reachable table and closure upvalue, attributed to the first two path parts
function M.census(roots,limit)
  local seen,acc={},{}
  local stack={}
  seen[seen]=true;seen[acc]=true;seen[stack]=true
  local function push(v,label)
    local t=type(v)
    if (t=='table' or t=='function') and not seen[v] then seen[v]=true;stack[#stack+1]=v;stack[#stack+1]=label end
  end
  for _,r in ipairs(roots) do push(r[1],r[2]) end
  local tables=0
  while #stack>0 do
    local label=table.remove(stack);local v=table.remove(stack)
    local _,depth=string.gsub(label,'%.','')
    if type(v)=='table' then
      tables=tables+1
      local n=0
      for k,x in pairs(v) do
        n=n+1
        if type(x)=='string' then n=n+#x/64 end
        push(x,depth<2 and (label..'.'..tostring(k)) or label)
        if type(k)=='table' then push(k,label) end
      end
      acc[label]=(acc[label] or 0)+n
      local mt=getmetatable(v);if type(mt)=='table' then push(mt,label) end
    else
      local i=1
      while true do
        local name,x=debug.getupvalue(v,i)
        if not name then break end
        push(x,depth<2 and (label..'.^'..name) or label);i=i+1
      end
    end
  end
  local rows={}
  for k,v in pairs(acc) do rows[#rows+1]={k,math.floor(v)} end
  table.sort(rows,function(a,b) return a[2]>b[2] end)
  local out={}
  for i=1,math.min(limit or 25,#rows) do out[i]=rows[i] end
  return out,tables
end

local W={};W.__index=W
-- new{runtime, read(path), exists(path), remove(path), write(path,text), log(line), clock(), wall(), config(), roots(), live()}
function M.new(d)
  local self=setmetatable({d=d,next_at=nil,strikes=0,high_logged=false,restart=nil,pause=nil,started=nil,ring={}},W)
  pcall(self.apply_gc,self,M.settings(d.config and d.config() or nil))
  return self
end
-- option monitor_gc_pause (100..200, default GC_PAUSE): the collector's pause, applied at start and when it changes
function W:apply_gc(s)
  if self.pause~=s.gc_pause then collectgarbage('setpause',s.gc_pause);self.pause=s.gc_pause end
end

function W:report(heap,rss)
  local d=self.d
  local canon=require('canon')
  local rows,tables=M.census(d.roots and d.roots() or {{package.loaded,'pkg'},{debug.getregistry(),'reg'}},30)
  local census=canon.array()
  for _,r in ipairs(rows) do census[#census+1]=canon.array({r[1],r[2]}) end
  local live=nil;if d.live then pcall(function() live=d.live() end) end
  -- a12-70: live references held in _G.__uloop_cb (the callback anchor table of libubox); null when the table does not exist.
  -- a12-71 OP-L6: luaL_unref does not remove the key of a freed slot, it stores the next free index (a NUMBER) in it and keeps key 0 as the
  -- head of the free list - so only the values that are not numbers are live callbacks (counting keys would show the peak of the process)
  local cb=nil;pcall(function() local g=_G.__uloop_cb;if type(g)=='table' then cb=0;for _,v in pairs(g) do if v~=nil and type(v)~='number' then cb=cb+1 end end end end)
  d.write(d.runtime..'/'..M.REPORT,canon.encode(canon.object({time=canon.float(d.wall()),heap_kb=math.floor(heap),
    rss_kb=rss or canon.null,uloop_live=live or canon.null,uloop_cb=cb or canon.null,tables=tables,census=census})))
end

-- tick(now): returns a restart reason (string) when the process should end now, else nil
function W:tick(now)
  if self.next_at~=nil and now<self.next_at then return nil end
  self.next_at=now+M.CHECK_EVERY
  local d=self.d
  local s=M.settings(d.config and d.config() or nil)
  self:apply_gc(s)
  local heap=collectgarbage('count')
  local rss=M.rss_kb(d.read)
  if d.exists(d.runtime..'/'..M.REQUEST) then
    pcall(d.remove,d.runtime..'/'..M.REQUEST)
    -- Codex L2 (memwatch.py: the meaning): heap and RSS both after the same full collection, never RSS from before it
    collectgarbage('collect');heap=collectgarbage('count');rss=M.rss_kb(d.read)
    local ok,err=pcall(self.report,self,heap,rss)
    if not ok and d.log then d.log('mem watch report: '..tostring(err)) end
  end
  local over=heap>s.heap_mb*1024 or (rss~=nil and rss>s.rss_mb*1024)
  if over then
    -- the sawtooth of the incremental collector is no growth: measure again after a full collection
    collectgarbage('collect');heap=collectgarbage('count');rss=M.rss_kb(d.read)
    over=heap>s.heap_mb*1024 or (rss~=nil and rss>s.rss_mb*1024)
  end
  if not self.high_logged and heap>s.heap_mb*1024*3/4 then
    self.high_logged=true
    if d.log then d.log(string.format('%s (%s): %s / %s; heap %d KB, RSS %s KB, limit %d MB',M.CODE_HIGH,M.NUMBER_HIGH,
      M.TEXT[M.CODE_HIGH].ru,M.TEXT[M.CODE_HIGH].en,math.floor(heap),tostring(rss),s.heap_mb)) end
  end
  -- a12-71 OPA-4: the ring of checks (after the full collection above, so a sawtooth peak is not in it)
  self.started=self.started or now
  local ring=self.ring
  ring[#ring+1]={now,heap,rss}
  while #ring>M.SAMPLES do table.remove(ring,1) end
  if not over then self.strikes=0;return nil end
  self.strikes=self.strikes+1
  if not s.enabled or self.strikes<M.STRIKES then return nil end
  -- a12-71 OPA-4: only a hard ceiling or a sustained growth is a leak; a bounded shelf above the limit is left alone
  local reason,slope=nil,nil
  if heap>s.heap_ceiling_mb*1024 or (rss~=nil and rss>s.rss_ceiling_mb*1024) then reason='ceiling'
  elseif now-self.started>=M.SETTLE_S then
    local gh=heap>s.heap_mb*1024 and M.growth(ring,now,2) or nil
    local gr=(rss~=nil and rss>s.rss_mb*1024) and M.growth(ring,now,3) or nil
    slope=math.max(gh or -math.huge,gr or -math.huge)
    if slope~=-math.huge and slope>=s.growth_kb_h then reason='growth' else slope=(slope~=-math.huge) and slope or nil end
  end
  if reason==nil then
    if not self.shelf_logged and d.log then
      self.shelf_logged=true
      pcall(d.log,string.format('%s (%s) not needed: the monitor is above its limit but not growing (a bounded working set; heap %d KB, RSS %s KB, growth %s KB/h, restart at %d KB/h or above heap %d / RSS %d MB, after %d s of age)',
        M.CODE_RESTART,M.NUMBER_RESTART,math.floor(heap),tostring(rss),slope and string.format('%d',math.floor(slope)) or 'unknown',
        s.growth_kb_h,s.heap_ceiling_mb,s.rss_ceiling_mb,M.SETTLE_S))
    end
    return nil
  end
  -- Nano X3: a fresh process that is itself above the limit must not restart every 3 minutes
  local last,last_heap,last_rss=nil,nil,nil
  pcall(function()
    local canon=require('canon');local r=canon.decode(d.read(d.runtime..'/'..M.RECORD))
    last=canon.number(r.time);last_heap=canon.number(r.heap_kb);last_rss=canon.number(r.rss_kb)
  end)
  local wall=d.wall()
  -- Nano 2cc5c06e X1: the hour's pause holds only while the process is no bigger than at the last self-restart (+GROWTH_KB);
  -- a monitor that leaks again grows past it and restarts at once, a fresh one that merely starts above the limit does not loop
  local grown=(last_heap~=nil and heap>last_heap+M.GROWTH_KB) or (last_rss~=nil and rss~=nil and rss>last_rss+M.GROWTH_KB)
  if last and wall>=last and wall-last<M.RESTART_GAP and not grown then
    if not self.deferred_logged and d.log then
      self.deferred_logged=true
      pcall(d.log,string.format('%s (%s) deferred: the last self-restart was %d s ago (at most one per %d s); heap %d KB, RSS %s KB',
        M.CODE_RESTART,M.NUMBER_RESTART,math.floor(wall-last),M.RESTART_GAP,math.floor(heap),tostring(rss)))
    end
    return nil
  end
  local line=string.format('%s (%s): %s / %s; heap %d KB (limit %d MB), RSS %s KB (limit %d MB), %s',M.CODE_RESTART,M.NUMBER_RESTART,
    M.TEXT[M.CODE_RESTART].ru,M.TEXT[M.CODE_RESTART].en,math.floor(heap),s.heap_mb,tostring(rss),s.rss_mb,
    reason=='ceiling' and string.format('above the ceiling (heap %d / RSS %d MB)',s.heap_ceiling_mb,s.rss_ceiling_mb)
      or string.format('sustained growth %d KB/h (limit %d KB/h)',math.floor(slope),s.growth_kb_h))
  if d.log then pcall(d.log,line) end
  pcall(function()
    local canon=require('canon')
    d.write(d.runtime..'/'..M.RECORD,canon.encode(canon.object({time=canon.float(d.wall()),code=M.CODE_RESTART,number=M.NUMBER_RESTART,
      heap_kb=math.floor(heap),rss_kb=rss or canon.null,heap_limit_mb=s.heap_mb,rss_limit_mb=s.rss_mb,reason=reason,
      growth_kb_h=slope and math.floor(slope) or canon.null})))
  end)
  self.restart=line
  return line
end

return M
