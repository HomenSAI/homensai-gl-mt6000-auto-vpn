-- a12-10 early carry (Python twin: tests/test_early_carry.py): pair.early_carry / carry_watch / early_carry_once / boot_fast_carry wrapper / handover order.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local pair=require('pair')
local canon=require('canon')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local keys={'carry_marker','carry_store','boot_carry','fast_boot_write','read_state','carry_journal_phase','carry_lock','carry_unlock','early_carry_once','carry_busy','fast_carry_release','handover_pending','boot_rebuild_due'}
local orig={}
for _,k in ipairs(keys) do orig[k]=pair[k] end
local orig_boot_resume=package.loaded['boot_resume']
local orig_forward=package.loaded['forward_resume']
local function setup()
  for _,k in ipairs(keys) do pair[k]=orig[k] end
  local ctx={ev={},clock=74,wanted=true,phase=nil,state=nil,marker=nil}
  local b={platform=true,settings={},up={A=true,B=true},probe={A=true,B=true},graph=true,busy=false,first='t1',swap_err=nil,health_calls=0}
  function b.carry_platform() return b.platform end
  function b.policy() return {settings=b.settings} end
  function b.carry_pair() return {{id='A',interface='wgclient1'},{id='B',interface='ovpnclient1'}} end
  function b.tunnel_up(p) return b.up[p.id]==true end
  function b.carry_view()
    if not b.graph then error({code='BOOT-CARRY-GRAPH'},0) end
    return {profiles={'A','B'},tunnels={'t1','t2'},kernel_first=b.first}
  end
  function b.carry_build()
    if b.busy then error({code='VENDOR-WORKER-BUSY'},0) end
    ctx.ev[#ctx.ev+1]={'build'};b.graph=true;b.first='t1';return true
  end
  function b.recheck(id,s) ctx.ev[#ctx.ev+1]={'probe',id,s};return b.probe[id] end
  function b.carry_swap(id)
    ctx.ev[#ctx.ev+1]={'swap',id}
    if b.swap_err then error({code=b.swap_err},0) end
    b.first=(id=='A') and 't1' or 't2'
  end
  function b.health() b.health_calls=b.health_calls+1;error('health must not be called',0) end
  ctx.b=b
  package.loaded['boot_resume']={wanted=function() return ctx.wanted end}
  package.loaded['forward_resume']={marked=function() return false end}
  pair.carry_marker=function() return ctx.marker end
  pair.carry_store=function(_,row)
    local copy={};for k,v in pairs(row) do copy[k]=v end
    ctx.ev[#ctx.ev+1]={'marker',copy};ctx.marker=copy;return copy
  end
  pair.boot_carry=function(_,p,r) ctx.ev[#ctx.ev+1]={'boot_carry',p.id,r} end
  pair.fast_boot_write=function(_,s,c) ctx.ev[#ctx.ev+1]={'fbw',s,c} end
  pair.read_state=function() return ctx.state end
  pair.carry_journal_phase=function() return true,ctx.phase end
  ctx.env={run={clock=function() return ctx.clock end,fs={read=function() return nil end,write_atomic=function() end}},
           runtime='/tmp/hv-test',persist='/tmp/hv-persist',backend=b,
           carry_nap=function() end}  -- the Stop watcher (gl_nudge) polls through env.carry_nap: a no-op instead of a real 'sleep 2' (120 of them took 4 min)
  return ctx
end
local function names(ev) local o={};for _,e in ipairs(ev) do o[#o+1]=e[1] end;return o end
local function index(ev,name) for i,e in ipairs(ev) do if e[1]==name then return i end end;return nil end
local function swaps(ev) local o={};for _,e in ipairs(ev) do if e[1]=='swap' then o[#o+1]=e[2] end end;return o end
local function markers(ev) local o={};for _,e in ipairs(ev) do if e[1]=='marker' then o[#o+1]=e[2] end end;return o end
local function has(ev,name,a,b) for _,e in ipairs(ev) do if e[1]==name and (a==nil or e[2]==a) and (b==nil or e[3]==b) then return true end end;return false end
local function run(ctx,iface) return pair.early_carry(ctx.env,iface) end

test('gate platform first',function() local c=setup();c.b.platform=false;c.clock=9999;eq(run(c),'BOOT-CARRY-PLATFORM') end)
test('gate window',function() local c=setup();c.clock=601;eq(run(c),'WINDOW') end)
test('gate window edge open',function() local c=setup();c.clock=600;eq(run(c),'BOOT-CARRY-SAVED-FIRST') end)
test('gate mode same',function() local c=setup();c.b.settings=canon.object({boot_mode='same'});eq(run(c),'MODE') end)
test('gate not wanted',function() local c=setup();c.wanted=false;eq(run(c),'BOOT-CARRY-NOT-WANTED') end)
test('stop latch does nothing',function() local c=setup();c.wanted=false;run(c);eq(#c.ev,0) end)
test('gate session',function()
  local c=setup()
  local live=pair.carry_session_live
  pair.carry_session_live=function() return true end
  for _,phase in ipairs({'RUNNING','STARTING'}) do c.state=canon.object({phase=phase});eq(run(c),'SESSION') end
  pair.carry_session_live=function() return false end
  c.state=canon.object({phase='RUNNING'})
  if run(c)=='SESSION' then error('a persisted RUNNING of the cut boot is no session') end
  pair.carry_session_live=live
end)
test('gate done',function() local c=setup();c.marker={done=true};eq(run(c),'DONE') end)
test('gate carrying swapped',function() local c=setup();c.marker={swapped=true,done=false};eq(run(c),'CARRYING');eq(#swaps(c.ev),0) end)
test('gate carrying kernel first',function()
  local c=setup();c.marker={carrier='B',swapped=false,done=false};c.b.first='t2';eq(run(c),'CARRYING')
end)
test('transient journal blocks, held does not',function()
  local c=setup();c.phase='APPLYING';eq(run(c),'JOURNAL')
  c.phase='HELD-ON-RESERVE';eq(run(c),'BOOT-CARRY-SAVED-FIRST')
end)
test('not pair',function()
  local c=setup();eq(run(c,'wan'),'NOT-PAIR');eq(#c.ev,0);eq(run(c,'wgclient1'),'BOOT-CARRY-SAVED-FIRST')
end)
test('saved first passes the quick probe',function()
  local c=setup();eq(run(c),'BOOT-CARRY-SAVED-FIRST');eq(#swaps(c.ev),0)
  eq(has(c.ev,'probe','A',1),true);eq(has(c.ev,'probe','B'),false)
  eq(markers(c.ev)[1].done,true);eq(has(c.ev,'boot_carry','A','source'),true);eq(has(c.ev,'fbw','carrying','A'),true)
end)
test('other when the saved first fails the quick probe',function()
  local c=setup();c.b.probe.A=false;eq(run(c),'CARRY')
  eq(swaps(c.ev)[1],'B');eq(#swaps(c.ev),1)
  local m=markers(c.ev)[1]
  eq(m.carrier,'B');eq(m.primary,'A');eq(m.swapped,true);eq(m.used,true);eq(m.done,false);eq(m.early,true)
  eq(has(c.ev,'boot_carry','B','target'),true);eq(has(c.ev,'fbw','carrying','B'),true)
end)
test('marker is written before the swap',function()
  local c=setup();c.b.probe.A=false;run(c);eq(index(c.ev,'marker')<index(c.ev,'swap'),true)
end)
test('only the other exists',function()
  local c=setup();c.b.up.A=false;eq(run(c),'CARRY');eq(has(c.ev,'probe','A'),false);eq(swaps(c.ev)[1],'B')
end)
test('none exists waits and touches nothing',function()
  local c=setup();c.b.up.A=false;c.b.up.B=false;eq(run(c),'WAIT');eq(#c.ev,0)
end)
test('exists but fails the quick probe waits',function()
  local c=setup();c.b.probe.A=false;c.b.probe.B=false;eq(run(c),'WAIT');eq(#swaps(c.ev),0);eq(#markers(c.ev),0)
end)
test('unrouted builds before the probe, then swaps',function()
  local c=setup();c.b.graph=false;c.b.probe.A=false;eq(run(c),'CARRY')
  eq(index(c.ev,'build')<index(c.ev,'probe'),true);eq(index(c.ev,'probe')<index(c.ev,'swap'),true)
  eq(has(c.ev,'fbw','waiting-vpn'),true)
end)
test('vendor lock busy returns BUSY without waiting',function()
  local c=setup();c.b.graph=false;c.b.busy=true;eq(run(c),'BUSY');eq(#c.ev,0)
end)
test('swap refused busy resets the marker and retries',function()
  local c=setup();c.b.probe.A=false;c.b.swap_err='VENDOR-WORKER-BUSY';eq(run(c),'BUSY')
  local m=markers(c.ev);eq(m[#m].swapped,false);c.b.swap_err=nil;eq(run(c),'CARRY')
end)
test('never calls health',function()
  local c=setup();c.b.probe.A=false;run(c);c.marker=nil;run(c);eq(c.b.health_calls,0)
end)
test('carry_watch ends on CARRY',function()
  local c=setup();c.b.up.A=false;c.b.up.B=false;c.b.probe.A=false
  pair.carry_lock=function() return 'tok' end
  local unlocked=false;pair.carry_unlock=function() unlocked=true end
  local n=0
  local status=pair.carry_watch(c.env,'wan',function() n=n+1;if n==2 then c.b.up.B=true end end)
  eq(status,'CARRY');eq(n,2);eq(swaps(c.ev)[1],'B');eq(unlocked,true)
end)
test('carry_watch ends on a Stop latch set during the loop',function()
  local c=setup();c.b.up.A=false;c.b.up.B=false
  pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  local n=0
  local status=pair.carry_watch(c.env,'wan',function() n=n+1;if n==2 then c.wanted=false;c.b.up.B=true end end)
  eq(status,'BOOT-CARRY-NOT-WANTED');eq(#swaps(c.ev),0)
end)
test('carry_watch ends when the window is over',function()
  local c=setup();c.b.up.A=false;c.b.up.B=false
  pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  eq(pair.carry_watch(c.env,'wan',function() c.clock=c.clock+200 end),'WINDOW')
end)
test('carry_watch locked does nothing',function()
  local c=setup();pair.carry_lock=function() return nil end
  eq(pair.carry_watch(c.env,'wan',function() end),'LOCKED');eq(#c.ev,0)
end)
test('early_carry_once and the boot_fast_carry wrapper',function()
  local c=setup()
  pair.carry_lock=function() return nil end
  eq(pair.early_carry_once(c.env),'LOCKED');eq(#c.ev,0);eq(pair.boot_fast_carry(c.env),false)
  pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  eq(pair.early_carry_once(c.env),'BOOT-CARRY-SAVED-FIRST')
  c=setup();pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  eq(pair.boot_fast_carry(c.env),true)
end)
test('fast_carry_tick never swaps again on an early marker',function()
  local c=setup();c.marker={early=true,swapped=false,done=false,carrier='A'}
  pair.carry_reset();eq(pair.fast_carry_tick(c.env),'DONE');eq(#swaps(c.ev),0);eq(c.b.health_calls,0)
end)
test('held-journal handover undoes the swap first',function()
  local c=setup();local calls={};local rebuilt=0
  c.b.boot_rebuild=function() rebuilt=rebuilt+1 end
  pair.fast_carry_release=function() calls[#calls+1]='release';return false end
  pair.handover_pending=function() return true,100,nil end
  local ok,res=pcall(pair.boot_handover,c.env,{},{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
  eq(calls[1],'release');eq(#calls,1);eq(rebuilt,0);eq(ok and res or false,false)
end)

-- a12-13 (plug 12.11.2026 alpha12-11 P3: the handover waited for the own carry's hand-off to GL, whose graph comes only with the
-- handover -> held 3.7 h): wait at most pair.OWN_HANDOVER_WAIT s from the carry start, then release it and go on (Python twin:
-- tests/test_early_carry.py HandoverTests test_a1213_*)
local function own_handover(age,released_ok)
  local c=setup();local calls={};local released={};local orig=pair.own_release
  c.marker={own=true,dev='wgclient1',own_at=(age~=nil) and (c.clock-age) or nil}
  pair.own_release=function(env,m,reason) released[#released+1]=reason;return released_ok end
  pair.fast_carry_release=function() calls[#calls+1]='release';return false end
  pair.handover_pending=function() return true,100,nil end
  local ok,res=pcall(pair.boot_handover,c.env,{},{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
  pair.own_release=orig
  return released,calls,(ok and res or false)
end
test('a1213 handover: a fresh own carry waits',function()
  local released,calls,res=own_handover(5,true);eq(#released,0);eq(#calls,0);eq(res,false)
end)
-- a12-19: the real marker comes from the JSON decode, where own_at is a canon.float box (plug alpha12-18 P3 released it at once)
test('a1219 handover: a fresh own carry with a decoded (boxed) own_at waits',function()
  local c=setup();local released={};local orig=pair.own_release
  c.marker={own=true,dev='wgclient1',own_at=canon.float(c.clock-5.5)}
  pair.own_release=function(env,m,reason) released[#released+1]=reason;return true end
  pair.fast_carry_release=function() return false end
  pair.handover_pending=function() return true,100,nil end
  pcall(pair.boot_handover,c.env,{},{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
  pair.own_release=orig;eq(#released,0)
end)
-- a12-19 (plug 12.11.2026 alpha12-18 P3): past the wait the handover goes on WITHOUT releasing the own carry (Python twin:
-- tests/test_early_carry.py HandoverTests test_a1219_*)
test('a1219 handover: the own carry stays after the wait and the handover goes on',function()
  local released,calls,res=own_handover(pair.OWN_HANDOVER_WAIT+1,true);eq(#released,0);eq(calls[1],'release');eq(res,false)
end)
test('a1219 handover: an unknown carry start is kept and the handover goes on',function()
  local released,calls=own_handover(nil,true);eq(#released,0);eq(calls[1],'release')
end)
test('a1219 handover: stay on the primary is refused before any change (and before the own wait)',function()
  for _,age in ipairs({pair.OWN_HANDOVER_WAIT+1,1}) do
    local c=setup();local calls={};local released={};local orig=pair.own_release
    c.marker={own=true,dev='wgclient1',own_at=canon.float(c.clock-age),stay=true,swapped=true}
    pair.own_release=function(env,m,reason) released[#released+1]=reason;return true end
    pair.fast_carry_release=function() calls[#calls+1]='release';return true end
    pair.handover_pending=function() return true,100,nil end
    pcall(pair.boot_handover,c.env,{},{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
    pair.own_release=orig;eq(#released,0);eq(#calls,0)
  end
end)
local function bound(reason,age,graph,own_at_known,routes)
  local c=setup();local released={};local orig={pair.own_release,pair.own_gl_first}
  c.marker={own=true,dev='wgclient1',carrier='A',own_at=(own_at_known~=false) and canon.float(c.clock-age) or nil}
  c.b.graph=graph
  pair.own_release=function(env,m,why) released[#released+1]=why;return true end
  pair.own_gl_first=function() if routes==true then return {id='A',interface='wgclient1'} end;return nil end
  local r=pair.own_handover_bound(c.env,reason)
  pair.own_release,pair.own_gl_first=orig[1],orig[2]
  return released,r
end
test('a1219 bound: only a lasting KERNEL refusal with the stock graph releases the own carry',function()
  local B=pair.OWN_HANDOVER_BOUND
  local K='KERNEL KERNEL-POLICY-UNVERIFIED@rules-source-prior:5000'
  local r,ok=bound(K,B,true);eq(#r,0)  -- a12-19 review: at the bound only when GL routes the LAN
  r,ok=bound(K,B,true,nil,true);eq(r[1],'HANDOVER');eq(ok,true)
  r=bound(K,B-1,true,nil,true);eq(#r,0)
  -- a12-20 (owner 12.11.2026: no interruption once online): the a12-19 hard bound (a stock graph merely existing) is gone; only GL's
  -- path proven for the LAN (pair.own_gl_first) takes the carry; OWN_SESSION_CEILING bounds the hold. Python twin: test_early_carry.py
  r=bound(K,2*B,true);eq(#r,0,'a stock graph alone never takes the LAN')
  r=bound(K,9*B,true,nil,true);eq(r[1],'HANDOVER')
  r=bound(K,2*B,false);eq(#r,0)  -- no stock graph: the carry is the only route
  r=bound('RESERVE-HEALTH false',2*B,true,nil,true);eq(#r,0)
  r=bound('KERNEL-ROLE source',B,true,false);eq(#r,0,'unknown carry start, GL not proven: kept')
  r=bound('KERNEL-ROLE source',B,true,false,true);eq(r[1],'HANDOVER')
end)
test('a1219 bound: boot_handover applies it to an own carry on a refused check',function()
  local c=setup();local released={};local orig={pair.own_release,pair.handover_check,pair.own_gl_first}
  c.marker={own=true,dev='wgclient1',carrier='A',own_at=canon.float(c.clock-2*pair.OWN_HANDOVER_BOUND)}
  pair.own_release=function(env,m,why) released[#released+1]=why;return true end
  pair.own_gl_first=function() return {id='A',interface='wgclient1'} end  -- a12-20: GL's path proven for the LAN
  pair.fast_carry_release=function() return true end
  pair.handover_pending=function() return true,100,nil end
  pair.boot_rebuild_due=function() return false end
  pair.handover_check=function() return 'KERNEL KERNEL-POLICY-UNVERIFIED@x' end
  local ok,res=pcall(pair.boot_handover,c.env,{},{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
  pair.own_release,pair.handover_check,pair.own_gl_first=orig[1],orig[2],orig[3]
  eq(ok,true);eq(res,false);eq(released[1],'HANDOVER')
end)

-- a12-19 (plug 12.11.2026 alpha12-18 P3: own carry on at 70 s, released HANDOVER at 72 s, the boot rebuild failed VENDOR-WORKER-BUSY
-- at 118 s and was never tried again -> no LAN route for 41.5 s): the carry stays while the rebuild is refused busy, the rebuild is
-- tried again every BOOT_REBUILD_EVERY s (at most BOOT_REBUILD_TRIES) and the handover then goes on with the carry still on.
-- Python twin: tests/test_early_carry.py BootRebuildRetryTests
local function retry_world()
  local c=setup();local files={};local steps={};local world={rebuilds={},released={},busy=true,graph=false,err='VENDOR-WORKER-BUSY'}
  c.env.run.fs={read=function(p) return files[p] end,write_atomic=function(p,text) files[p]=text end}
  c.env.run.wall=function() return 1762970000 end
  c.marker={own=true,dev='wgclient1',own_at=canon.float(70),carrier='A'}
  world.orig={pair.own_release,pair.handover_check,pair.save,package.loaded['durable']}
  pair.own_release=function(env,m,why) world.released[#world.released+1]=why;return true end
  pair.fast_carry_release=function() return true end
  pair.handover_pending=function() return true,c.clock,nil end
  pair.boot_rebuild_due=function() return not world.graph end
  pair.handover_check=function() if world.graph then return nil,{} end;return 'KERNEL KERNEL-POLICY-UNVERIFIED@prerouting' end
  pair.save=function() end
  package.loaded['durable']={boot_step=function(now,step) steps[#steps+1]=step end}
  c.b.graph=false
  c.b.boot_rebuild=function()
    world.rebuilds[#world.rebuilds+1]=c.clock
    if world.busy then error({code=world.err},0) end
    world.graph=true
  end
  c.b.guard=function() end
  c.b.devices=function() return {'wgclient1'} end
  world.c=c;world.steps=steps;world.files=files
  world.state=canon.object({order=canon.array({'a','b'}),policy_hash='h',owned=canon.array({})})
  function world.run(at)
    c.clock=at;pair.handover_log_reset()
    local ok,res=pcall(pair.boot_handover,c.env,world.state,{phase='HELD-ON-RESERVE',tx='tx1'},{},nil)
    if not ok then error(res,0) end
    return res
  end
  function world.marker() return canon.decode(files[c.env.runtime..'/'..pair.HANDOVER_FILE]) end
  function world.done() pair.own_release,pair.handover_check,pair.save,package.loaded['durable']=world.orig[1],world.orig[2],world.orig[3],world.orig[4] end
  return world
end
local function has(list,item) for _,x in ipairs(list) do if x==item then return true end end;return false end
test('a1219 P3: a busy rebuild keeps the own carry and is tried again until it works, then the handover goes on',function()
  local w=retry_world()
  local ok,err=pcall(function()
    eq(w.run(118),false)
    local m=w.marker();eq(m.rebuild_tries,1);eq(m.rebuild_busy,true);eq(canon.number(m.rebuilt),118)
    eq(has(w.steps,'pair cleanup kernel rebuild failed VENDOR-WORKER-BUSY (try 1 of 3)'),true)
    eq(w.run(125),false);eq(#w.rebuilds,1)
    w.busy=false
    eq(w.run(128),true);eq(#w.rebuilds,2);eq(w.rebuilds[2],128)
    eq(has(w.steps,'pair cleanup rebuilt the missing kernel route policy on the reserve'),true)
    eq(#w.released,0,'the own carry stays through the busy rebuild and the handover')
    eq(w.state.phase,'STOPPED');eq(w.marker().state,'handed')
  end)
  w.done();if not ok then error(err,0) end
end)
test('a1219 P3: at most three tries, the carry still stays without a stock graph',function()
  local w=retry_world()
  local ok,err=pcall(function()
    for _,at in ipairs({118,128,138,148,158}) do eq(w.run(at),false) end
    eq(#w.rebuilds,3);eq(w.rebuilds[3],138);eq(w.marker().rebuild_tries,3);eq(#w.released,0)
  end)
  w.done();if not ok then error(err,0) end
end)
test('a1219 P3: another rebuild failure is not tried again',function()
  local w=retry_world();w.err='RTP-BOOT-PRECONDITION-UNVERIFIED'
  local ok,err=pcall(function()
    for _,at in ipairs({118,128,138}) do eq(w.run(at),false) end
    eq(#w.rebuilds,1);eq(w.marker().rebuild_busy,nil)
  end)
  w.done();if not ok then error(err,0) end
end)
test('a1219 P3: the marker is written before the rebuild',function()
  local w=retry_world();local seen=nil
  local ok,err=pcall(function()
    w.c.b.boot_rebuild=function() seen=w.marker();error({code='VENDOR-WORKER-BUSY'},0) end
    w.run(118)
    eq(canon.number(seen.rebuilt),118);eq(seen.rebuild_tries,1);eq(seen.rebuild_busy,nil)
  end)
  w.done();if not ok then error(err,0) end
end)
test('a1219 boot_rebuild_open',function()
  local o=pair.boot_rebuild_open
  eq(o(canon.object({}),100),true);eq(o(nil,100),false)
  eq(o(canon.object({rebuilt=canon.float(100)}),200),false)
  eq(o(canon.object({rebuilt=canon.float(100),rebuild_busy=true,rebuild_tries=1}),109),false)
  eq(o(canon.object({rebuilt=canon.float(100),rebuild_busy=true,rebuild_tries=1}),110),true)
  eq(o(canon.object({rebuilt=canon.float(100),rebuild_busy=true}),110),true)
  eq(o(canon.object({rebuilt=canon.float(100),rebuild_busy=true,rebuild_tries=3}),200),false)
end)

-- a12-14 A1 (owner 12.11.2026): the watcher brings the pair tunnels up before its carry loop (Python: WatcherStartsTunnelsTests)
test('a12-14 A1: the watcher starts the tunnels before the first carry step, a failing start never stops it',function()
  for _,boot in ipairs({function() return 'STARTED' end,function() error('boom') end}) do
    local c=setup();local calls={}
    local saved={pair.carry_lock,pair.carry_unlock,pair.own_boot_start,pair.own_then_early}
    pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
    pair.own_boot_start=function() calls[#calls+1]='boot';return boot() end
    pair.own_then_early=function() calls[#calls+1]='step';return 'HANDED' end
    local status=pair.carry_watch(c.env,'wwan',function() end)
    pair.carry_lock,pair.carry_unlock,pair.own_boot_start,pair.own_then_early=saved[1],saved[2],saved[3],saved[4]
    eq(status,'HANDED');eq(calls[1],'boot');eq(calls[2],'step')
  end
end)


-- a12-21 (T_lan): the watcher's pause is CARRY_WAIT_SLICES x CARRY_WAIT_SLICE s and ends at once on the RAM kick file of the ifup
-- hotplug (61-homensai-carry: tmp + mv). Python twin: test_early_carry.py CarryKickTests
local function kick_dir()
  local dir=(os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp')..'/hv-kick-'..tostring(os.time())..'-'..tostring(math.random(1,1e6))
  os.execute("mkdir -p '"..dir.."'")
  return dir
end
local function touch(path) local f=assert(io.open(path,'w'));f:write('71 wgclient1\n');f:close() end
local function exists(path) local f=io.open(path,'r');if f then f:close();return true end;return false end
test('a1221 kick: the slices add up to the old second',function()
  eq(pair.CARRY_KICK_FILE,'carry.kick');eq(pair.CARRY_WAIT_SLICE,0.25);eq(pair.CARRY_WAIT_SLICES,4)
  local naps={};local env={runtime=kick_dir()}
  eq(pair.carry_wait(env,function(s) naps[#naps+1]=s end),'SLEPT');eq(#naps,4);eq(naps[4],0.25)
  os.execute("rm -rf '"..env.runtime.."'")
end)
test('a1221 kick: a waiting kick ends the pause at once and is consumed',function()
  local env={runtime=kick_dir()};local naps=0
  touch(env.runtime..'/carry.kick')
  eq(pair.carry_wait(env,function() naps=naps+1 end),'KICK');eq(naps,0);eq(exists(env.runtime..'/carry.kick'),false)
  eq(pair.carry_wait(env,function() naps=naps+1 end),'SLEPT');eq(naps,4)
  os.execute("rm -rf '"..env.runtime.."'")
end)
test('a1221 kick: a kick during the pause wakes after one slice',function()
  local env={runtime=kick_dir()};local naps=0
  eq(pair.carry_wait(env,function() naps=naps+1;if naps==1 then touch(env.runtime..'/carry.kick') end end),'KICK');eq(naps,1)
  os.execute("rm -rf '"..env.runtime.."'")
end)
test('a1221 kick: no runtime is no kick',function()
  eq(pair.carry_kicked({runtime='/nonexistent/hv-kick'}),false)
end)
test('a1221 kick: the watcher waits by carry_wait with env.carry_nap, a test sleep replaces it',function()
  local c=setup();pair.carry_lock=function() return 'tok' end;pair.carry_unlock=function() end
  local own_then,wait=pair.own_then_early,pair.carry_wait
  local steps={'WAIT','WAIT','HANDED'};local n,waits,naps=0,0,nil
  pair.own_then_early=function() n=n+1;return steps[n] end
  local nap=function() end
  pair.carry_wait=function(env,f) waits=waits+1;naps=f end
  c.env.carry_nap=nap
  local ok,status=pcall(pair.carry_watch,c.env,'wgclient1')
  pair.own_then_early,pair.carry_wait=own_then,wait
  eq(ok,true);eq(status,'HANDED');eq(waits,2);eq(naps,nap)
end)

package.loaded['boot_resume']=orig_boot_resume
package.loaded['forward_resume']=orig_forward
print('test_early_carry.lua: '..count..' tests OK')
