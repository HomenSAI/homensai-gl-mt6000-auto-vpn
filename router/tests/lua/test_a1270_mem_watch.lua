-- a12-70 A70-LEAK: mem_watch.lua (settings, census, self-restart after STRIKES checks, collector pause) and the bound of the
-- REAL monitor's Lua heap over 5000 one-second ticks with the stand settings of 22.11 (interval 10, probe level 5, fast pulse,
-- stall sensor, probe_spread, a status poll every second).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local canon=t.canon
local MW=require('mem_watch')

t.test('settings: defaults and owner options',function()
  local s=MW.settings(nil)
  t.eq(s.enabled,true);t.eq(s.heap_mb,40);t.eq(s.rss_mb,64);t.eq(s.gc_pause,110)
  s=MW.settings("config main 'main'\n\toption monitor_self_watch '0'\n\toption monitor_heap_limit_mb '60'\n\toption monitor_rss_limit_mb '5'\n\toption monitor_gc_pause '150'\n")
  t.eq(s.enabled,false);t.eq(s.heap_mb,60);t.eq(s.rss_mb,64,'out of range -> default');t.eq(s.gc_pause,150)
  -- a12-71 OPA-4: the growth that is a leak and the hard ceilings are options (a ceiling is never below the limit of its metric)
  s=MW.settings(nil)
  t.eq({s.growth_kb_h,s.heap_ceiling_mb,s.rss_ceiling_mb},{16*1024,80,128})
  s=MW.settings("config main 'main'\n\toption monitor_growth_mb_h '40'\n\toption monitor_rss_ceiling_mb '200'\n\toption monitor_rss_limit_mb '150'\n")
  t.eq({s.growth_kb_h,s.rss_ceiling_mb,s.rss_mb},{40*1024,200,150})
  s=MW.settings("config main 'main'\n\toption monitor_growth_mb_h '0'\n\toption monitor_rss_ceiling_mb '10'\n\toption monitor_rss_limit_mb '150'\n\toption monitor_heap_ceiling_mb '50'\n\toption monitor_heap_limit_mb '60'\n")
  t.eq({s.growth_kb_h,s.rss_ceiling_mb,s.heap_ceiling_mb},{16*1024,150,60},'bad growth -> default; a ceiling is at least the limit')
  t.eq(MW.settings("config main 'main'\n\toption monitor_growth_mb_h '513'\n").growth_kb_h,16*1024)
end)

local function fake(rss_kb,config)
  local d={runtime='/run',files={},logs={},now=0}
  d.read=function(p) if p=='/proc/self/status' then return 'Name: lua\nVmRSS:\t '..d.rss..' kB\n' end;return d.files[p] end
  d.rss=rss_kb
  d.exists=function(p) return d.files[p]~=nil end
  d.remove=function(p) d.files[p]=nil end
  d.write=function(p,x) d.files[p]=x end
  d.log=function(x) d.logs[#d.logs+1]=x end
  d.wall=function() return 1000 end
  d.config=function() return config end
  return d
end

t.test('self-restart only after 3 checks in a row above the RSS limit, with code + number + RU/EN',function()
  local d=fake(130*1024)
  local w=MW.new(d)
  t.eq(w:tick(0),nil);t.eq(w:tick(30),nil,'not due');t.eq(w:tick(60),nil)
  local why=w:tick(120)
  t.truthy(why and string.find(why,'MONITOR-SELF-RESTART (VPN-MON-080)',1,true),'restart line')
  t.truthy(string.find(why,'туннели',1,true) and string.find(why,'tunnels',1,true),'RU and EN decoding')
  local rec=canon.decode(d.files['/run/'..MW.RECORD]);t.eq({rec.number,rec.reason},{'VPN-MON-080','ceiling'})
  t.truthy(string.find(why,'above the ceiling',1,true))
end)

-- a12-71 OPA-4: a series of checks every 60 s; rss_of(minute) in KB -> the minute of the restart or nil, the watch, the fake
local function series(rss_of,minutes,config)
  local d=fake(rss_of(0),config);local w=MW.new(d)
  for minute=0,minutes do
    d.rss=rss_of(minute)
    if w:tick(minute*60)~=nil then return minute,w,d end
  end
  return nil,w,d
end
t.test('a12-71 OPA-4: a bounded shelf above the limit (stand 22.11: ramp 28 -> 96 MB, then 86-102 MB) never restarts the monitor',function()
  local function shelf(minute)
    if minute<70 then return math.floor((28+68*minute/70)*1024) end
    return math.floor((94+16*(((minute*7)%23)/23-0.5))*1024)
  end
  local minute,w,d=series(shelf,8*60)
  t.eq(minute,nil,'no restart');t.eq(d.files['/run/'..MW.RECORD],nil)
  local n=0;for _,l in ipairs(d.logs) do if string.find(l,'not needed',1,true) then n=n+1 end end
  t.eq(n,1,'named once')
end)
t.test('a12-71 OPA-4: sustained growth above the limit restarts after the settle time; the option is the threshold',function()
  local config="config main 'main'\n\toption monitor_rss_ceiling_mb '400'\n"
  local minute,w,d=series(function(m) return math.floor((20+0.5*m)*1024) end,400,config)  -- +30 MB/h without end
  t.truthy(minute~=nil,'restarted');t.truthy(minute*60>=MW.SETTLE_S,'not before the ramp to a shelf is over')
  local rec=canon.decode(d.files['/run/'..MW.RECORD])
  t.eq(rec.reason,'growth');t.truthy(canon.number(rec.growth_kb_h)>=16*1024)
  t.truthy(string.find(w.restart,'sustained growth',1,true))
  local m2=series(function(m) return math.floor((20+0.5*m)*1024) end,400,config.."\toption monitor_growth_mb_h '40'\n")
  t.eq(m2,nil,'30 MB/h is below a 40 MB/h threshold')
end)
t.test('a12-71 OPA-4: growth() is the mean of the last window against the one before (KB/h); a young process has none',function()
  local rows={};for m=0,120 do rows[#rows+1]={m*60,0,(100+m*0.5)*1024} end
  t.truthy(math.abs(MW.growth(rows,120*60,3)/1024-30)<0.001)
  local young={};for m=0,39 do young[#young+1]=rows[m+1] end
  t.eq(MW.growth(young,39*60,3),nil)
  local flat={};for m=0,120 do flat[#flat+1]={m*60,0,90*1024} end
  t.truthy(math.abs(MW.growth(flat,120*60,3))<0.001)
end)

t.test('a dip below the limit resets the strikes; the owner switch off never restarts',function()
  local d=fake(130*1024);local w=MW.new(d)
  w:tick(0);w:tick(60);d.rss=20*1024;w:tick(120);d.rss=130*1024
  t.eq(w:tick(180),nil);t.eq(w:tick(240),nil);t.truthy(w:tick(300)~=nil)
  d=fake(90*1024,"config main 'main'\n\toption monitor_self_watch '0'\n");w=MW.new(d)
  for i=0,10 do t.eq(w:tick(i*60),nil) end
end)

t.test('Nano X3: at most one self-restart per hour (the record survives the restart)',function()
  local d=fake(130*1024);local w=MW.new(d)
  for i=0,3 do w:tick(i*60) end
  t.truthy(d.files['/run/'..MW.RECORD]~=nil,'first restart recorded')
  local w2=MW.new(d)  -- the fresh process, still above the limit, 10 min later
  d.wall=function() return 1600 end
  for i=0,5 do t.eq(w2:tick(i*60),nil,'deferred') end
  t.truthy(string.find(d.logs[#d.logs],'deferred',1,true),'deferred logged once')
  d.wall=function() return 1000+3601 end
  local w3=MW.new(d);for i=0,1 do w3:tick(i*60) end
  t.truthy(w3:tick(120)~=nil,'allowed again after an hour')
  t.eq(MW.settings("config main 'main'\n\toption monitor_rss_limit_mb '20'\n").rss_mb,64,'below 32 MB -> default')
  -- Nano 2cc5c06e X1: within the hour, growth past the last restart's RSS by more than GROWTH_KB restarts at once
  d.wall=function() return 1000+3601+600 end
  local w4=MW.new(d);d.rss=130*1024+MW.GROWTH_KB+1024
  for i=0,1 do w4:tick(i*60) end
  t.truthy(w4:tick(120)~=nil,'a monitor that leaks again is not deferred')
end)

t.test('census on request names the growing table',function()
  local d=fake(10*1024);local w=MW.new(d)
  local holder={big={}};for i=1,5000 do holder.big[i]={i} end
  d.files['/run/'..MW.REQUEST]=''
  d.roots=function() return {{holder,'h'}} end
  w:tick(0)
  t.eq(d.files['/run/'..MW.REQUEST],nil,'request consumed')
  local rep=canon.decode(d.files['/run/'..MW.REPORT])
  t.eq(rep.census[1][1],'h.big');t.truthy(rep.census[1][2]>=5000)
end)

t.test('Codex L2: the requested report takes heap and RSS after the same full collection (memwatch.py twin)',function()
  local d=fake(30*1024);local w=MW.new(d);local reads=0
  local base=d.read
  d.read=function(p) if p=='/proc/self/status' then reads=reads+1;if reads>=2 then d.rss=12*1024 end end;return base(p) end
  d.files['/run/'..MW.REQUEST]=''
  w:tick(0)
  local rep=canon.decode(d.files['/run/'..MW.REPORT])
  t.eq(rep.rss_kb,12*1024,'RSS re-read after the collection, as the heap')
end)

t.test('collector pause follows the option',function()
  local d=fake(10*1024,"config main 'main'\n\toption monitor_gc_pause '130'\n");local w=MW.new(d)
  t.eq(collectgarbage('setpause',130),130,'applied at start')
  collectgarbage('setpause',200)
end)

-- the REAL monitor, 5000 ticks of 1 s (passes every ~10 s), the page asking for a status snapshot every second
t.test('monitor heap stays bounded over 5000 ticks (A70-LEAK regression)',function()
  local monitor=require('monitor')
  local probe=require('probe')
  local u16=t.u16
  local settings={enabled=true,interval=10,probe_level=5,checkpoint=900,probe_limit=16,live_log_limit=2000,history_days=7,
    plan_source='wireguard:peer_7',plan_target='wireguard:peer_8',plan_source_tunnel='wireguard:wgclient',plan_target_tunnel='wireguard:wgclient2',
    failure_model='hmm',recovery_failures=3,recovery_successes=2,stall_sensor=true,stall_veto=true,probe_spread=true,rtt_watch=true}
  local R=t.fake_runner({config="config main 'main'\n\toption enabled '1'\n\toption lua_fast_detect '1'\n",inventory=t.inventory({settings=settings})})
  function R.beat_socket(device)
    local inbox,h={},{}
    function h:send(target,packet)
      local echo='\0\0'..u16(0)..string.sub(packet,5)
      echo='\0\0'..u16(probe.icmp_checksum(echo))..string.sub(echo,5)
      local a,b,c,e=string.match(target,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
      inbox[#inbox+1]='\69\0'..u16(20+#echo)..u16(1)..u16(0)..'\64\1'..u16(0)..string.char(tonumber(a),tonumber(b),tonumber(c),tonumber(e))..'\10\0\0\2'..echo
      return true
    end
    function h:recv() return table.remove(inbox,1) end
    function h:close() end
    return h
  end
  R.files['/run/hv/native-status.json']=canon.encode(canon.object({state='OBSERVING',mode='continuous-pair',time=R.now-1}))
  local m=monitor.new(R)
  local want=m.runtime..'/'..require('status_cache').WANT
  local function heap() collectgarbage('collect');collectgarbage('collect');return collectgarbage('count') end
  local next_pass,mid=0,nil
  for tick=1,5000 do
    R.counters.wgclient.tx=R.counters.wgclient.tx+5104;R.counters.wgclient.rx=R.counters.wgclient.rx+15000
    R.counters.wgclient2.tx=R.counters.wgclient2.tx+104;R.counters.wgclient2.rx=R.counters.wgclient2.rx+104
    pcall(m.fast_tick,m)
    R.files[want]=''
    pcall(m.status_snapshot_tick,m)
    pcall(m.gl_tick,m)
    if tick>=next_pass then m:pass();m.pass_seconds=1.0;next_pass=tick+1+m:next_delay() end
    R.logs={};R.writes={};R.commands_log={}  -- the harness's own records are not the monitor's memory
    R.advance(1)
    if tick==2500 then mid=heap() end
  end
  local final=heap()
  print(string.format('  heap after 2500 ticks %.0f KB, after 5000 ticks %.0f KB (%.2f KB per 1000 ticks)',mid,final,(final-mid)/2.5))
  t.truthy(final<16*1024,'live heap under 16 MB: '..math.floor(final)..' KB')
  t.truthy(final-mid<1536,'second half grows less than 1.5 MB: '..math.floor(final-mid)..' KB')
end)

t.run()

t.test('a12-70 / a12-71 OP-L6: the memory report carries uloop_cb = LIVE references of _G.__uloop_cb (freed slots hold numbers), null without the table',function()
  local saved=rawget(_G,'__uloop_cb')
  local function rep()
    local d=fake(10*1024);local w=MW.new(d);d.roots=function() return {} end
    w:report(100,10*1024)
    return canon.decode(d.files['/run/'..MW.REPORT])
  end
  local f=function() end
  _G.__uloop_cb={[1]=f,[2]=f,[3]=f}
  t.eq(rep().uloop_cb,3,'3 live callbacks counted')
  -- luaL_unref keeps the key of a freed slot: it holds the next free index (a number), key 0 is the head of the free list
  _G.__uloop_cb={[0]=3,[1]=f,[2]=0,[3]=2,[4]=f}
  t.eq(rep().uloop_cb,2,'freed slots and the free-list head are not references')
  _G.__uloop_cb={[0]=2,[1]=0,[2]=1}
  t.eq(rep().uloop_cb,0,'every slot freed -> 0 live (the peak of the process is not shown)')
  _G.__uloop_cb={}
  t.eq(rep().uloop_cb,0,'empty table -> 0')
  _G.__uloop_cb=nil
  t.eq(rep().uloop_cb,canon.null,'absent table -> null')
  _G.__uloop_cb=saved
end)
