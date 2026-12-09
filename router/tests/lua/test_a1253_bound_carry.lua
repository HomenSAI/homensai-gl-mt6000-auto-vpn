-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local pair=require('pair')
local count=0
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(err),0) end
  count=count+1
end
local TMP=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'
local keys={'carry_marker','carry_store','boot_carry','fast_boot_write','read_state','carry_journal_phase','carry_session_live','carry_lock','carry_unlock','carry_busy','carry_rollback_live','boot_rebuild_pending','own_revision','boot_keeps_carry'}
local orig={}
for _,k in ipairs(keys) do orig[k]=pair[k] end
local orig_br=package.loaded['boot_resume']
local orig_durable=package.loaded['durable']
local function world(profiles,devs)
  for _,k in ipairs(keys) do pair[k]=orig[k] end
  profiles=profiles or {'A','B'};devs=devs or {'wgclient1','ovpnclient1'}
  local c={ev={},clock=74,wanted=true,phase=nil,marker=nil,logs={}}
  local b={up={},probe={},graph=false,first='t1',ready=false,present=false}
  for _,p in ipairs(profiles) do b.up[p]=true;b.probe[p]=true end
  function b.carry_platform() return true end
  function b.policy() return {settings={}} end
  function b.carry_pair() local o={};for i,p in ipairs(profiles) do o[i]={id=p,interface=devs[i]} end;return o end
  function b.tunnel_up(m) return b.up[m.id]==true end
  function b.tunnel_device(m) return m.interface end
  function b.recheck(id) c.ev[#c.ev+1]={'probe',id};return b.probe[id] end
  function b.carry_view()
    c.ev[#c.ev+1]={'view'}
    if not b.graph then error({code='BOOT-CARRY-GRAPH'},0) end
    return {profiles={profiles[1],profiles[2]},tunnels={'t1','t2'},kernel_first=b.first}
  end
  function b.carry_build() c.ev[#c.ev+1]={'build'};error({code='VENDOR-WORKER-BUSY'},0) end
  function b.carry_swap(id) c.ev[#c.ev+1]={'swap',id};b.first=(id==profiles[1]) and 't1' or 't2' end
  b.refuse={}
  function b.own_install(dev)
    c.ev[#c.ev+1]={'install',dev}
    if b.refuse[dev] then error({code='OWN-CARRY-IPTABLES'},0) end
    b.present=true;return '1001'
  end
  function b.own_remove() c.ev[#c.ev+1]={'remove'};if b.stuck then return false end;b.present=false;return true end
  function b.own_present() return b.present end
  function b.own_ready(dev) c.ev[#c.ev+1]={'ready',dev};return b.ready end
  function b.flow_reset(old,new) c.ev[#c.ev+1]={'reset',old,new};return {code='FLOW-RESET-DONE',deleted=3} end
  function b.health() error('health is never called by the own carry',0) end
  c.b=b
  package.loaded['boot_resume']={wanted=function() return c.wanted end}
  package.loaded['durable']={log=function(text) c.logs[#c.logs+1]=text end,boot_step=function() end}
  pair.carry_marker=function() return c.marker end
  pair.carry_store=function(_,row) local copy={};for k,v in pairs(row) do copy[k]=v end;c.marker=copy;return copy end
  pair.boot_carry=function() end
  pair.fast_boot_write=function() end
  pair.read_state=function() return nil end
  pair.carry_journal_phase=function() return true,c.phase end
  pair.carry_session_live=function() return false end
  -- a12-24 review G1: a RAM file system (the session run mark) and this boot's id; E2: the uptime memo per world
  c.files={};c.boot='b1'
  c.env={run={clock=function() return c.clock end,fs={read=function(path) if path=='/proc/sys/kernel/random/boot_id' then return c.boot..string.char(10) end;return c.files[path] end,
    write_atomic=function(path,text) c.files[path]=text end}},runtime=TMP,persist=TMP,backend=b}
  pair.own_uptime_reset()
  return c
end
local function has(ev,name,a) for _,e in ipairs(ev) do if e[1]==name and (a==nil or e[2]==a) then return true end end;return false end
local function resets(ev) local o={};for _,e in ipairs(ev) do if e[1]=='reset' then o[#o+1]=e[2]..'>'..e[3] end end;return table.concat(o,',') end

-- a12-53 X1 (independent review private/A1252-X1-REVIEW.ru.md): after the cleanup bound with the own carry on the healthy primary
-- (rollback.release_unready_reserve, carrier 'source', journal field bound_carry) GL routes reserve-first by the reserve that is not
-- connected; the gate releases (Stop / mode) and the OWN_SESSION_CEILING keep the carry while GL's first is not proven and release only
-- via own_release_to_gl once it is. Python twin: tests/test_a1253_bound_carry.py
local T=require('transaction')
local orig_jr=T.journal_read
local function bound_world()
  local c=world();eq(pair.own_step(c.env),'OWN-ON');eq(c.marker.carrier,'A')
  c.journal={phase='ROLLED-BACK',reason='PAIR-CLEANUP-BOUND',source='A',target='B',bound_carry='A'}
  T.journal_read=function() return c.journal end
  c.b.graph=true;c.b.first='t2';c.b.up.B=false;c.b.ready=true
  c.ev={};c.logs={}
  return c
end
local function kept_lines(c,prefix) local n=0;for _,l in ipairs(c.logs) do if string.sub(l,1,#prefix)==prefix then n=n+1 end end;return n end
local function done() T.journal_read=orig_jr end
local function btest(name,fn) test(name,function() local ok,err=pcall(fn);done();if not ok then error(err,0) end end) end

btest('a12-53: the flag reads only the explicit journal field',function()
  local c=bound_world();local m={own=true,carrier='A'}
  eq(pair.bound_keeps_carry(c.env,m),true)
  c.journal.bound_carry=nil;eq(pair.bound_keeps_carry(c.env,m),false,'no field (-50..-52 journal)')
  c.journal.bound_carry='A';c.journal.reason='OWNER-RECOVERY';eq(pair.bound_keeps_carry(c.env,m),false,'another reason')
  c.journal.reason='PAIR-CLEANUP-BOUND';c.journal.phase='COMMITTED';eq(pair.bound_keeps_carry(c.env,m),false,'a new journal')
  c.journal.phase='ROLLED-BACK';c.journal.bound_carry='B';eq(pair.bound_keeps_carry(c.env,m),false,'field not the source')
  c.journal.bound_carry='A'
  eq(pair.bound_keeps_carry(c.env,{own=true,carrier='B'}),false,'another carrier')
  eq(pair.bound_keeps_carry(c.env,{own=false,carrier='A'}),false,'no active carry')
  T.journal_read=function() error({code='JOURNAL'},0) end
  eq(pair.bound_keeps_carry(c.env,m),false,'never raises')
end)

btest('a12-53: owner Stop keeps the carry while GL first is dead',function()
  local c=bound_world();c.wanted=false;c.clock=300
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED','the status stays the gate reason')
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true);eq(c.marker.carrier,'A')
  eq(kept_lines(c,'BOOT-CARRY-BOUND-KEPT: BOOT-CARRY-NOT-WANTED, own carry kept on A at 300 s'),1)
  eq(has(c.ev,'install','wgclient1'),true,'the read-first repair')
  for _,clock in ipairs({301,306,900,74+pair.OWN_SESSION_CEILING+10}) do c.clock=clock;eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED',tostring(clock)) end
  eq(has(c.ev,'remove'),false);eq(kept_lines(c,'BOOT-CARRY-BOUND-KEPT'),1,'one line per carry')
end)

btest('a12-53: the mode gate is held too, never the platform gate',function()
  local c=bound_world()
  local bm=pair.boot_mode;pair.boot_mode=function() return 'calm' end
  c.clock=300;local st=pair.own_step(c.env);pair.boot_mode=bm
  eq(st,'MODE');eq(has(c.ev,'remove'),false);eq(c.marker.own,true)
  c.b.carry_platform=function() return false end
  c.clock=301;eq(pair.own_step(c.env),'BOOT-CARRY-PLATFORM')
  eq(has(c.ev,'remove'),true);eq(c.marker.released,'BOOT-CARRY-PLATFORM')
end)

btest('a12-53: the ceiling keeps the carry while GL first is dead',function()
  local c=bound_world();pair.carry_session_live=function() return true end
  c.clock=74+pair.OWN_SESSION_CEILING;eq(pair.own_step(c.env),'OWN-SESSION-WAIT')
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true)
  eq(kept_lines(c,'BOOT-CARRY-BOUND-KEPT: SESSION-BOUND, own carry kept on A'),1)
  c.clock=c.clock+7200;eq(pair.own_step(c.env),'OWN-SESSION-WAIT');eq(has(c.ev,'remove'),false)
end)

btest('a12-53: the gate release goes via own_release_to_gl once proven',function()
  local c=bound_world();c.wanted=false;c.clock=300
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(has(c.ev,'remove'),false)
  c.b.up.B=true;c.clock=302
  eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED');eq(has(c.ev,'remove'),false,'paced: OWN_CHECK_EVERY')
  local calls={};local real=pair.own_release_to_gl
  pair.own_release_to_gl=function(env,m,reason,final) calls[#calls+1]=reason;return real(env,m,reason,final) end
  c.clock=305;local st=pair.own_step(c.env);pair.own_release_to_gl=real
  eq(st,'BOOT-CARRY-NOT-WANTED');eq(table.concat(calls,','),'BOOT-CARRY-NOT-WANTED')
  eq(has(c.ev,'remove'),true);eq(c.marker.own,false);eq(c.marker.released,'BOOT-CARRY-NOT-WANTED')
  eq(resets(c.ev),'A>B','the LAN moved onto the proven reserve: the carrier flows go')
end)

btest('a12-53: the ceiling release goes via own_release_to_gl once proven',function()
  local c=bound_world();pair.carry_session_live=function() return true end;c.b.up.B=true
  local calls={};local real=pair.own_release_to_gl
  pair.own_release_to_gl=function(env,m,reason,final) calls[#calls+1]=reason;return real(env,m,reason,final) end
  c.clock=74+pair.OWN_SESSION_CEILING;local st=pair.own_step(c.env);pair.own_release_to_gl=real
  eq(st,'OWN-SESSION-BOUND');eq(table.concat(calls,','),'SESSION-BOUND');eq(c.marker.released,'SESSION-BOUND')
end)

btest('a12-53: a failure inside the hold keeps the carry (fail-closed)',function()
  local c=bound_world();c.wanted=false;c.clock=300
  local real=pair.own_release_to_gl
  pair.own_release_to_gl=function() error('backend',0) end
  local ok,st=pcall(pair.own_step,c.env)
  pair.carry_session_live=function() return true end;c.wanted=true;c.clock=74+pair.OWN_SESSION_CEILING
  local ok2,st2=pcall(pair.own_step,c.env)
  pair.own_release_to_gl=real
  eq(ok,true);eq(st,'BOOT-CARRY-NOT-WANTED');eq(ok2,true);eq(st2,'OWN-SESSION-WAIT')
  eq(has(c.ev,'remove'),false);eq(c.marker.own,true)
end)

btest('a12-53: a target close (no bound_carry) and another named carrier release as before',function()
  for _,case in ipairs({{nil,'A'},{'B','B'}}) do
    local c=bound_world();c.journal.bound_carry=case[1];c.journal.source=case[2]
    c.wanted=false;c.clock=300
    eq(pair.own_step(c.env),'BOOT-CARRY-NOT-WANTED')
    eq(has(c.ev,'remove'),true,tostring(case[1]));eq(c.marker.released,'BOOT-CARRY-NOT-WANTED')
    eq(kept_lines(c,'BOOT-CARRY-BOUND-KEPT'),0)
    done()
  end
end)

for _,k in ipairs(keys) do pair[k]=orig[k] end
package.loaded['boot_resume']=orig_br
package.loaded['durable']=orig_durable
print('test_a1253_bound_carry.lua: '..count..' tests OK')
