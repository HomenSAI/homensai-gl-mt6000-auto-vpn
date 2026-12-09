-- a12-41 takeover journal: the same cases as tests/test_takeover_journal.py (gate, events with both clocks, window, sampler bounds, export).
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
local T=require('takeover_journal')
local count=0
local function test(name,fn) local ok,err=pcall(fn);if not ok then error('FAIL '..name..': '..tostring(err),0) end;count=count+1 end
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local BASE=(os.getenv('TMPDIR') or '/tmp')..'/takeover-lua-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))
local function read(p) local f=io.open(p,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local function lines(t) local o={};for l in string.gmatch(t or '','[^\n]+') do o[#o+1]=l end;return o end
local function size(p) local f=io.open(p,'rb');if not f then return nil end;local n=f:seek('end');f:close();return n end
local n=0
local function world(flag)
  n=n+1
  local base=BASE..'/'..n
  os.execute("rm -rf '"..base.."'; mkdir -p '"..base.."'")
  local c={t=1000000,base=base,flag=base..'/on',spawned={}}
  if flag then local f=io.open(c.flag,'wb');f:write(flag);f:close() end
  c.dir=base..'/j'
  c.j=T.new({dir=c.dir,mono=function() return c.t end,wall=function() return 1794744000000+(c.t-1000000) end,flags={c.flag},
    spawn=function(l) c.spawned[#c.spawned+1]=l end,pid=77})
  function c.advance(ms) c.t=c.t+ms;c.j.flag_at=nil end
  function c.read(name) return read(c.dir..'/'..name) end
  return c
end

test('gate off writes nothing',function()
  local c=world()
  eq(c.j:enabled(),false);eq(c.j:t0(),nil)
  eq(c.j:event('x',{a=1}),false);eq(c.j:cmd({'ip','-4','rule','add'},0,{1,1}),false)
  eq(c.j:phase('APPLYING'),false);eq(c.j:window_start('t'),false);eq(c.j:window_commit(),false)
  eq(os.rename(c.dir,c.dir),nil);eq(#c.spawned,0)
end)
test('flag modes and cache',function()
  local c=world('on');eq(c.j:mode(),'on')
  local f=io.open(c.flag,'wb');f:write('full\n');f:close();c.advance(2000);eq(c.j:mode(),'full')
  os.remove(c.flag);c.t=c.t+500;eq(c.j:mode(),'full','cached');c.t=c.t+600;eq(c.j:mode(),nil)
end)
test('event both clocks, exact bytes',function()
  local c=world('on')
  ok(c.j:event('probe',{n=3,s='a\195\169"b'}))
  eq(c.read('events.jsonl'),'{"d":{"n":3,"s":"a??\\"b"},"k":"probe","m":1000000,"p":77,"w":1794744000000}\n')
end)
test('cmd filter and duration',function()
  local c=world('on');local s=c.j:t0();c.advance(250)
  ok(c.j:cmd({'ip','-4','rule','del','prio','5000'},0,s))
  eq(c.j:cmd({'ip','-4','rule','show'},0,s),false)
  eq(c.j:cmd({'iptables-save','-t','nat'},0,s),false)
  eq(c.j:cmd({'nft','list','table','inet','x'},0,s),false)
  ok(c.j:cmd({'killall','-HUP','dnsmasq'},0,s))
  ok(c.j:cmd({'conntrack','-D','-m','0x1000/0xf000'},1,s))
  ok(c.j:cmd({'/etc/init.d/dnsmasq','restart'},0,s))
  ok(c.j:cmd({'ubus','-t','3','call','network.interface.wgclient1','down'},0,s))
  eq(c.j:cmd({'ubus','call','network.interface.wgclient1','status'},0,s),false)
  local rows=lines(c.read('events.jsonl'));eq(#rows,5)
  eq(rows[1],'{"d":{"a":"ip -4 rule del prio 5000","c":"ip","ms":250,"rc":0},"k":"cmd","m":1000000,"p":77,"w":1794744000000}')
end)
test('secrets never logged',function()
  eq(T.argv_text({'wg','set','wg0','private-key','SECRET','peer','x'}),'wg set wg0 private-key <hidden> peer x')
end)
test('events bounded and flagged',function()
  local c=world('on');local old=T.EVENTS_MAX_BYTES;T.EVENTS_MAX_BYTES=400
  local any_false=false
  for i=1,30 do if not c.j:event('e',{i=i}) then any_false=true end end
  T.EVENTS_MAX_BYTES=old
  ok(any_false);ok(size(c.dir..'/events.jsonl')<=400)
  ok(string.find(c.j:export(),'"events_truncated":true',1,true))
end)
test('window once, commit sets end, one sampler',function()
  local c=world('on')
  c.j:phase('SETTLING');eq(c.read('window.json'),nil)
  c.advance(1000);c.j:phase('APPLYING');eq(#c.spawned,1)
  ok(string.find(c.spawned[1],'takeover_journal',1,true))
  eq(c.read('window.json'),'{"e_m":null,"r":"APPLYING","s_m":1001000,"s_w":1794744001000}')
  c.advance(1000);eq(c.j:window_start('again'),false);eq(#c.spawned,1)
  c.advance(60000);c.j:phase('COMMITTED')
  eq(c.read('window.json'),'{"c_m":1062000,"c_w":1794744062000,"e_m":1092000,"r":"APPLYING","s_m":1001000,"s_w":1794744001000}')
  eq(c.j:window_commit(),false)
  local kinds={}
  for _,l in ipairs(lines(c.read('events.jsonl'))) do kinds[#kinds+1]=string.match(l,'"k":"([^"]*)"') end
  eq(table.concat(kinds,','),'phase,phase,window-start,window-again,phase,window-commit')
end)
test('sampler ends at the window, records changes only',function()
  local c=world('on');c.j:window_start('t');c.j:window_commit()
  local i=0
  local rec=c.j:sample_loop({sleep=function(s) c.advance(s*1000) end,state_fn=function() i=i+1;return {a=(i<=5) and 1 or ((i<=10) and 2 or 3)} end})
  eq(rec.stop,'window');eq(rec.ticks,300);eq(rec.written,3);eq(rec.tick_ms,100);ok(rec.max_gap_ms<=101)
  eq(#lines(c.read('samples.jsonl')),3)
  eq(os.rename(c.dir..'/sampler.pid',c.dir..'/sampler.pid'),nil)
end)
test('sampler full mode and bounds',function()
  local c=world('full');c.j:window_start('t');c.j:window_commit()
  local rec=c.j:sample_loop({sleep=function(s) c.advance(s*1000) end,state_fn=function() return {a=1} end})
  eq(rec.written,rec.ticks);eq(rec.ticks,300)
  local d=world('on');d.j:window_start('t')  -- never committed
  rec=d.j:sample_loop({sleep=function(s) d.advance(s*1000) end,state_fn=function() return {a=1} end})
  ok(rec.stop=='max-window' or rec.stop=='max-ticks');ok(rec.ticks<=T.MAX_TICKS)
  local e=world('full');e.j:window_start('t');e.j:window_commit()
  local old=T.SAMPLES_MAX_BYTES;T.SAMPLES_MAX_BYTES=700;local k=0
  rec=e.j:sample_loop({sleep=function(s) e.advance(s*1000) end,state_fn=function() k=k+1;return {a=k} end})
  T.SAMPLES_MAX_BYTES=old
  eq(rec.stop,'max-bytes');ok(size(e.dir..'/samples.jsonl')<=700)
end)
test('sampler stops when the flag goes',function()
  local c=world('on');c.j:window_start('t');local k=0
  local rec=c.j:sample_loop({sleep=function(s) c.advance(s*1000);k=k+1;if k==3 then os.remove(c.flag) end end,state_fn=function() return {a=1} end})
  eq(rec.stop,'flag-off')
end)
test('state reader shape',function()
  local c=world('on')
  local out={['ip -4 rule show']='0:\tfrom all lookup local\n5000:\tfrom all iif br-lan lookup 5100\n',
    ['ip -4 route show table 5100']='default dev wgclient1\nblackhole default metric 65535\n',
    ['iptables-save -t mangle']='-A R -j MARK --set-mark 0x1000\n-A R -j ACCEPT\n'}
  local st=c.j:sample_state(function(argv) return out[table.concat(argv,' ')] or '' end)
  local keys={};for k in pairs(st) do keys[#keys+1]=k end;table.sort(keys)
  eq(table.concat(keys,','),'def,dns,links,mark,rules,t5100')
  ok(string.match(st.rules,'^2:'));ok(string.match(st.mark,'^1:'))
  eq(st.t5100,'default dev wgclient1 | blackhole default metric 65535')
end)
test('export is one JSON',function()
  local c=world('on');c.j:window_start('t');c.advance(1000);c.j:event('late');c.j:window_commit()
  c.j:sample_loop({sleep=function(s) c.advance(s*1000) end,state_fn=function() return {a=1} end})
  local doc=canon.decode(c.j:export())
  ok(canon.is_object(doc))
  for _,key in ipairs({'events','events_truncated','head','samples','samples_truncated','sampler','window'}) do ok(doc[key]~=nil,key) end
  eq(doc.head.v,1);eq(doc.head.runtime,'lua');eq(doc.head.mode,'on')
  ok(#doc.events>=3);local prev=-1
  for _,e in ipairs(doc.events) do ok(e.m>=prev);prev=e.m end
  eq(doc.sampler.stop,'window');eq(doc.events_truncated,false)
  local empty=canon.decode(world('on').j:export());eq(#empty.events,0);eq(#empty.samples,0)
  local t=world('on');os.execute("mkdir -p '"..t.dir.."'")
  local f=io.open(t.dir..'/events.jsonl','wb');f:write('{"k":"a","m":1}\n{"k":"torn","m"');f:close()
  eq(#canon.decode(t.j:export()).events,1)
end)
-- a12-42: the router's Lua raised in string.format('%d') on the real clocks (fractional /proc/uptime ms, wall ms > 2^31) and the
-- pcalls swallowed it: the journal stayed empty. Fractional float clocks must write events, window, sampler and export.
test('float clocks write the journal',function()
  local c=world('on')
  c.j.mono=function() return c.t+0.789 end
  c.j.wall=function() return 1794744000000.0+(c.t-1000000)+0.5 end
  ok(c.j:event('probe',{n=3.7,ms=12.5}));ok(c.j:window_start('own-handoff'))
  ok(size(c.dir..'/events.jsonl')>0,'events.jsonl non-empty');ok(size(c.dir..'/window.json')>0,'window.json non-empty')
  c.advance(300);ok(c.j:window_commit())
  local doc=canon.decode(c.j:export());ok(#doc.events>=2,'export has events');ok(doc.head.exported_w>1700000000000)
  for _,l in ipairs(lines(c.read('events.jsonl'))) do ok(not l:find('%.'),'whole numbers only: '..l) end
end)
test('a failing journal is not silent',function()
  local c=world('on');local logged={}
  package.loaded.durable={log=function(line) logged[#logged+1]=line end}
  c.j.wall=function() return 'not a number' end
  local before=T.failures
  eq(c.j:event('probe',{}),false)
  ok(T.failures>before,'failure counted')
  ok(#logged>=1 or before>0,'one TAKEOVER-JOURNAL-FAILED line (first failure of the process)')
  if #logged>=1 then ok(logged[1]:find('TAKEOVER-JOURNAL-FAILED',1,true)) end
  package.loaded.durable=nil
end)
os.execute("rm -rf '"..BASE.."'")
print('test_takeover_journal.lua: '..count..' tests OK')
