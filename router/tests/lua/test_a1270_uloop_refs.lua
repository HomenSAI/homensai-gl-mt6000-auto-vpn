-- a12-70 F-H1 (Fable review 22.11): every monitor_io uloop object leaves libubox's global __uloop_cb once it is done.
-- A timer that fired by itself kept its callback in __uloop_cb for ever (libubox unrefs only in cancel/__gc, and the
-- callback -> handle -> handle.cancel -> timer userdata cycle kept __gc from ever running), together with everything
-- the callback captured (the pass ctx of monitor.lua spread_timer). The uloop stub follows libubox lua/uloop.c.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local stub=require('uloop_libubox_stub')

local function heap() collectgarbage('collect');collectgarbage('collect');return collectgarbage('count') end

-- a fresh monitor_io with the given nixio (or none) attached to a fresh stub loop
local function fresh(nixio)
  local saved={nixio=package.loaded['nixio'],mio=package.loaded['monitor_io']}
  package.loaded['nixio']=nixio or false
  package.loaded['monitor_io']=nil
  local m=require('monitor_io')
  package.loaded['nixio'],package.loaded['monitor_io']=saved.nixio,saved.mio
  local U=stub.new()
  m.attach_loop(U)
  return m,U
end

t.test('F-H1: 300 self-fired timers leave nothing in __uloop_cb and the heap stays flat',function()
  local m,U=fresh()
  local base=heap()
  local fired=0
  for i=1,300 do
    local payload=string.rep(string.char(65+i%26),10000)..i  -- 10 KB the callback captures (a pass ctx stands here)
    m.after(5+i%7,function() if #payload>0 then fired=fired+1 end end)  -- the handle is dropped, as monitor.lua drops spread_timer
  end
  t.eq(U.cb_count(),300,'armed: one callback each')
  t.eq(m.live_count(),300)
  U.advance(100)
  t.eq(fired,300,'all fired')
  local grown=heap()-base
  print(string.format('  after 300 fires: __uloop_cb %d, live %d, heap +%.0f KB',U.cb_count(),m.live_count(),grown))
  t.eq(U.cb_count(),0,'no callback left in __uloop_cb')
  t.eq(m.live_count(),0)
  t.truthy(grown<300,'heap flat after the fires: +'..math.floor(grown)..' KB (3000 KB of payload)')
end)

t.test('a cancelled timer, a cancel after the fire and a second cancel never unref twice',function()
  local m,U=fresh()
  local n=0
  local a=m.after(10,function() n=n+1 end)
  a.cancel();a.cancel()
  local b=m.after(10,function() n=n+10 end)
  U.advance(20)
  b.cancel();b.cancel()  -- the stub raises 'double unref' if the slot is released twice
  t.eq(n,10)
  t.eq(U.cb_count(),0);t.eq(m.live_count(),0)
  -- the freed slots are reused cleanly: a new timer gets its own callback
  local c=0
  m.after(1,function() c=c+1 end);m.after(2,function() c=c+2 end)
  U.advance(5)
  t.eq(c,3);t.eq(U.cb_count(),0)
end)

t.test('a timer cancelled from inside its own callback (datagram finish -> guard.cancel) is released once',function()
  local m,U=fresh()
  local h
  h=m.after(10,function() h.cancel() end)
  U.advance(20)
  t.eq(U.cb_count(),0);t.eq(m.live_count(),0)
end)

t.test('Codex B: timer:set raising leaves no live entry and no __uloop_cb callback',function()
  local m,U=fresh()
  U.fail_set=true
  local ok,err=pcall(m.after,10,function() end)
  U.fail_set=false
  t.eq(ok,false);t.truthy(string.find(tostring(err),'invalid arg list',1,true),tostring(err))
  heap()
  t.eq(U.cb_count(),0);t.eq(m.live_count(),0)
end)

t.test('a throwing callback still releases its timer',function()
  local m,U=fresh()
  m.after(5,function() error('boom') end)
  t.eq(pcall(U.advance,10),false)
  t.eq(U.cb_count(),0);t.eq(m.live_count(),0)
end)

local function fake_nixio(answer)
  local socks={}
  local nixio={const={EAGAIN=11}}
  function nixio.socket()
    local s={fd=#socks+20,closed=false}
    socks[#socks+1]=s
    function s:setopt() return true end
    function s:setblocking() return true end
    function s:connect() return true end
    function s:sendto(p) return #p end
    function s:send(p) return #p end
    function s:fileno() return self.fd end
    function s:recvfrom() if answer then return 'pong','1.1.1.1' end;return false end
    function s:close() self.closed=true end
    return s
  end
  return nixio,socks
end

t.test('datagram: timeouts and answers both release the fd watch and the guard timer',function()
  local nixio,socks=fake_nixio(false)
  local m,U=fresh(nixio)
  local results={}
  for i=1,50 do m.datagram('icmp','wgclient1','1.1.1.1',0,'ping'..i,1,function() return true end,function(d,kind) results[#results+1]=kind end) end
  t.eq(U.cb_count(),100,'one fd watch + one guard each')
  U.advance(1500)
  heap()
  t.eq(#results,50);t.eq(results[1],'timeout')
  t.eq(U.cb_count(),0,'timeouts released everything');t.eq(m.live_count(),0)
  for _,s in ipairs(socks) do t.truthy(s.closed) end
  local nixio2,socks2=fake_nixio(true)
  local m2,U2=fresh(nixio2)
  local got
  m2.datagram('icmp','wgclient1','1.1.1.1',0,'ping',1,function() return true end,function(d) got=d end)
  U2.ready(socks2[1].fd)
  t.eq(got,'pong');t.eq(U2.cb_count(),0);t.eq(m2.live_count(),0)
end)

t.test('spawn: a normal exit and a deadline kill both release the process callback and the guard',function()
  local killed={}
  local m,U=fresh({kill=function(pid,sig) killed[#killed+1]=pid end})
  local codes={}
  m.spawn({'/bin/true'},2,function(code,kind) codes[#codes+1]=kind or code end)
  local pid=U.pids()[1]
  U.exit(pid,0)
  t.eq(codes,{0});t.eq(U.cb_count(),0,'exit: nothing left');t.eq(m.live_count(),0)
  m.spawn({'/bin/sleep','9'},1,function(code,kind) codes[#codes+1]=kind or code end)
  local pid2=U.pids()[1]
  U.advance(2000)
  t.eq(codes[2],'timeout');t.eq(killed,{pid2})
  U.exit(pid2,9)  -- the killed child is reaped later: once() keeps the callback silent
  heap()
  t.eq(#codes,2);t.eq(U.cb_count(),0,'deadline: nothing left');t.eq(m.live_count(),0)
end)

t.test('beat_socket: close() and the wake limit release the fd watch',function()
  local nixio=fake_nixio(false)
  local m,U=fresh(nixio)
  local h=m.beat_socket('wgclient1')
  h:send('1.1.1.1','pkt')
  t.eq(U.cb_count(),1)
  h:close()
  t.eq(U.cb_count(),0)
end)

-- the REAL monitor, 5000 passes, its runner.after = the real monitor_io.after on the libubox stub (the lab fake runner
-- has no after(), so the phase spread timers never ran there - why A70-LEAK did not see the growth)
t.test('monitor: passes (1500; FH1_PASSES=5000 for the long run) with probe_spread on the libubox stub keep __uloop_cb and the heap flat',function()
  local monitor=require('monitor')
  local mio,U=fresh()
  local settings={enabled=true,interval=10,probe_level=5,checkpoint=900,probe_limit=16,live_log_limit=2000,history_days=7,
    plan_source='wireguard:peer_7',plan_target='wireguard:peer_8',plan_source_tunnel='wireguard:wgclient',plan_target_tunnel='wireguard:wgclient2',
    failure_model='hmm',recovery_failures=3,recovery_successes=2,probe_spread=true}
  local inventory=t.inventory()
  for k,v in pairs(settings) do inventory.settings[k]=v end
  local R=t.fake_runner({inventory=inventory})
  local native='/run/hv/native-status.json'
  local armed,fired,done=0,0,0
  R.after=function(ms,fn) armed=armed+1;return mio.after(ms,function() fired=fired+1;fn() end) end
  R.live_count=mio.live_count
  local m=monitor.new(R)
  local mid_heap,mid_cb
  local PASSES=tonumber(os.getenv('FH1_PASSES') or '') or 1500
  for pass=1,PASSES do
    R.files[native]=t.canon.encode(t.canon.object({state='OBSERVING',mode='continuous-pair',time=R.now-1}))
    m:start_pass(function() done=done+1 end)
    for _=1,10 do R.advance(1);U.advance(1000) end
    R.logs={};R.writes={};R.commands_log={}
    if pass==math.floor(PASSES/2) then mid_heap=heap();mid_cb=U.cb_count() end
  end
  local final=heap()
  print(string.format('  %d passes (%d ended): %d timers armed, %d fired by themselves, __uloop_cb %d -> %d, live %d, heap %.0f -> %.0f KB',
    PASSES,done,armed,fired,mid_cb,U.cb_count(),mio.live_count(),mid_heap,final))
  t.truthy(done>=PASSES-1,'every pass ended: '..done)
  t.truthy(fired>=PASSES/2,'the phase spread timers fired by themselves (the F-H1 path): '..fired)
  t.truthy(U.cb_count()<=4,'no callback piles up in __uloop_cb: '..U.cb_count())
  t.truthy(U.cb_count()<=mid_cb+1,'__uloop_cb does not grow in the second half')
  -- the leaking after() added ~16 KB per pass here (a ctx per spread pass); the rest, ~2.5 KB per pass, is the monitor's
  -- own time windows over the virtual hours (not __uloop_cb: it stays 0) and is measured separately (FABLE-FIX-70)
  local per=(final-mid_heap)/(PASSES-math.floor(PASSES/2))
  t.truthy(per<6,string.format('second half under 6 KB per pass: %.1f KB',per))
end)

t.run()
