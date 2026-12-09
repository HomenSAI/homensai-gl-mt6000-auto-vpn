-- a12-33 trace ring (owner decision 15.11.2026 ~15:50): the same cases as tests/test_trace_ring.py.
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
local canon=require('canon')
local T=require('trace_ring')
local count=0
local function test(name,fn) local ok,err=pcall(fn);if not ok then error('FAIL '..name..': '..tostring(err),0) end;count=count+1 end
local function eq(a,b,msg) if a~=b then error((msg or 'eq')..': expected '..tostring(b)..' got '..tostring(a),2) end end
local function ok(v,msg) if not v then error(msg or 'expected true',2) end end
local BASE=(os.getenv('TMPDIR') or '/tmp')..'/trace-ring-lua-'..tostring(os.time())..'-'..tostring(math.random(100000,999999))
local function read(p) local f=io.open(p,'rb');if not f then return nil end;local t=f:read('*a');f:close();return t end
local function lines(t) local o={};for l in string.gmatch(t or '','[^\n]+') do o[#o+1]=l end;return o end
local function listing(dir) local o={};local h=io.popen("ls -1A '"..dir.."' 2>/dev/null");if h then for n in h:lines() do o[#o+1]=n end;h:close() end;table.sort(o);return o end
local function world()
  os.execute("rm -rf '"..BASE.."'")
  local c={t=1000,wall=1794744000,logs={}}
  c.ram,c.flash=BASE..'/ram',BASE..'/flash'
  c.ring=T.new({ram=c.ram,flash=c.flash,log=function(s) c.logs[#c.logs+1]=s end,clock=function() return c.t end,wall=function() return c.wall end})
  function c.fill(n) for i=1,n do ok(c.ring:record('beat',canon.array({canon.object({id='wireguard:peer_1',lost=0,n=i-1})})));c.wall=c.wall+1 end end
  return c
end
test('two segments, about ten minutes',function()
  local c=world();c.fill(T.SEGMENT_LINES*2+50)
  eq(#lines(read(c.ram..'/trace.prev')),T.SEGMENT_LINES);eq(#lines(read(c.ram..'/trace.cur')),50)
  eq(#listing(c.flash),0,'nothing on flash without an event')
end)
test('event dump bounded, named and logged once; DUMP_GAP',function()
  local c=world();c.fill(T.SEGMENT_LINES*2)
  local name=c.ring:event('switch')
  ok(string.match(name,'^trace%-%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%-switch%.log$'),tostring(name))
  local data=read(c.flash..'/'..name)
  ok(#data<=T.DUMP_MAX);eq(string.sub(data,-1),'\n')
  for _,l in ipairs(lines(data)) do ok(pcall(canon.decode,l),'whole lines only') end
  eq(#c.logs,1);eq(c.logs[1],'TRACE-DUMPED: switch '..name..' '..tostring(#data)..' B ('..tostring(#lines(data))..' lines)')
  c.t=c.t+T.DUMP_GAP-1;eq(c.ring:event('failure'),nil,'inside DUMP_GAP')
  c.t=c.t+2;c.wall=c.wall+5;ok(c.ring:event('failure')~=nil)
end)
test('keep rotation and an unknown reason',function()
  local c=world();c.fill(3)
  for _=1,T.KEEP+3 do c.t=c.t+T.DUMP_GAP;c.wall=c.wall+1;ok(c.ring:event('stop')~=nil) end
  eq(#listing(c.flash),T.KEEP);eq(c.ring:event('reboot-now'),nil)
end)
test('a surviving ring is dumped once, an empty one never',function()
  local c=world();eq(c.ring:survived(),nil);c.fill(5)
  local again=T.new({ram=c.ram,flash=c.flash,log=function(s) c.logs[#c.logs+1]=s end,clock=function() return c.t end,wall=function() return c.wall end})
  ok(string.match(again:survived() or '','%-restart%.log$'));eq(again:event('switch'),nil,'the restart dump starts the gap')
end)
test('an oversized line and an unwritable RAM directory never raise',function()
  local c=world();eq(c.ring:record('beat',string.rep('x',T.LINE_MAX)),false)
  local broken=T.new({ram='/proc/definitely/not/writable',flash=c.flash})
  eq(broken:record('beat',canon.array({})),false);eq(broken:event('switch'),nil)
end)
test('watch events',function()
  local w=T.watch()
  local function r(...) return table.concat(w:observe(...),',') end
  eq(r('A',{A=false,B=false},'on'),'');eq(r('A',{A=false,B=false},'on'),'')
  eq(r('B',{A='VPN-003',B=false},'on'),'switch,failure');eq(r('B',{A='VPN-003',B=false},'on'),'')
  eq(r(nil,{},'off'),'stop');eq(r('B',{},'off'),'')
end)
test('monitor wiring: pass events and the congestion hook of the pulse',function()
  local c=world()
  local Mon=require('monitor').Monitor
  local files={['/run/native-status.json']=canon.object({active='A'}),['/run/pair-auto-control.json']=canon.object({mode='on'})}
  local m=setmetatable({trace=c.ring,trace_watch=T.watch(),runtime='/run',fast={active=false,order={},channels={}},
    read_json=function(_,path,default) return files[path] or default end},{__index=Mon})
  m:trace_pass({{id='A',rtt_ms=40.5,https_success=3},{id='B',rtt_ms=50,https_success=3}})
  eq(#listing(c.flash),0,'first pass: nothing')
  files['/run/native-status.json']=canon.object({active='B'})
  c.t=c.t+1;m:trace_pass({{id='A',code='VPN-003'},{id='B',rtt_ms=50,https_success=3}})
  local d=listing(c.flash);eq(#d,1);ok(string.match(d[1],'%-switch%.log$'),d[1])
  eq(#lines(read(c.ram..'/trace.cur')),2,'one pass line each')
  m.trace=nil;m:trace_pass({});m:trace_tick()  -- no ring (a test monitor): nothing, no error
  local fd=require('fast_detect')
  local p=fd.Pulse({log=function() end,random=function() return 0.5 end,clock=function() return 1 end,wall=function() return 1 end},function() return false end)
  local got={};p.on_event=function(r) got[#got+1]=r end
  local ch={id='A'};p:congestion(ch,true);p:congestion(ch,true);p:congestion(ch,false);p:congestion(ch,true)
  eq(table.concat(got,','),'congested,congested','on each way up only')
end)
test('a1234 failure only with Auto on and named in the line',function()
  local w=T.watch()
  local function r(...) return table.concat(w:observe(...),',') end
  eq(r('A',{A=false,B=false},'off'),'');eq(r('A',{A='VPN-001',B=false},'off'),'','Auto off: no failure dump');eq(w.detail,'A VPN-001')
  eq(r('A',{A=false,B=false},nil),'');eq(r('A',{A='VPN-001',B=false},nil),'','unknown request: the last known (off)')
  eq(r('A',{A=false,B=false},'on'),'');eq(r('A',{A='VPN-002',B='VPN-003'},'on'),'failure');eq(w.detail,'A VPN-002, B VPN-003')
  local c=world();c.fill(3)
  local name=c.ring:event('failure',nil,w.detail)
  ok(string.find(c.logs[#c.logs],'lines) after A VPN-002, B VPN-003',1,true),c.logs[#c.logs]);ok(string.find(c.logs[#c.logs],name,1,true))
  c.t=c.t+T.DUMP_GAP;c.wall=c.wall+1;c.ring:event('switch')
  eq(string.sub(c.logs[#c.logs],-6),'lines)','no detail: the old line')
end)
test('a1234 the dump is fsynced before its rename; a failed fsync still dumps',function()
  local c=world();c.fill(3)
  local orig=T.fsync;local seen={}
  T.fsync=function(path) seen[#seen+1]={path,read(path)~=nil,#listing(c.flash)};return true end
  local name=c.ring:event('switch')
  ok(name~=nil);eq(#seen,1)
  eq(seen[1][1],c.flash..'/'..name..'.tmp','the temporary file');ok(seen[1][2],'written before the fsync')
  T.fsync=function() return false end
  c.t=c.t+T.DUMP_GAP;c.wall=c.wall+1;ok(c.ring:event('stop')~=nil,'dump without fsync')
  T.fsync=orig
  -- the real one on this host: nixio or `sync <file>`; never the whole-system sync (no bare 'sync' in the module)
  local f=io.open(c.flash..'/probe','wb');f:write('x');f:close()
  eq(type(T.fsync(c.flash..'/probe')),'boolean');eq(T.fsync("/bad'path"),false)
  local src=read(here..'/../../files/usr/lib/homensai-vpn/lua/trace_ring.lua')
  ok(not string.find(src,"os.execute('sync')",1,true) and not string.find(src,"os.execute(\"sync\")",1,true),'no whole-system sync')
end)
os.execute("rm -rf '"..BASE.."'")
print('test_trace_ring.lua: '..count..' tests OK')
