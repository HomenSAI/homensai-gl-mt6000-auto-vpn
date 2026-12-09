-- a12-72d (stand 24.11.2026 test of -72c, Auto only; private/ownvpn/stage-v-72c/REPORT.ru.md "Ошибки Auto -72c"). Python twin: tests/test_a1272d_auto.py (shared cases: tests/a1272d_cases.json).
--   A1 the diagnostic line of the failure walk used string.format('%d') on a fractional age: the router's Lua raised (3 crashes, LUA-AUTO-FALLBACK). Every test of this
--      file runs under the Lua 5.3 string.format emulation (tests/lua/strict_fmt.lua), the test image's Lua 5.1 would swallow the fraction
--   A3 a hand-off row of the monitor whose `from` is not the server the tunnel has now can never be claimed: it is no hand-off (server_pick.stale_row)
--   A2 an episode that has begun (the walk waits for its hand-off) releases the waiting blockers (pair.server_first_tried)
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
package.preload['sys']=package.preload['sys'] or function() return {} end
local SF=dofile(t.here..'/strict_fmt.lua')
local canon=require('canon')
local S=require('server_pick')
local pair=require('pair')
local T=require('transaction')
local H=require('server_health')
local ctl=require('auto_control')
local dl=require('durable')
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../a1272d_cases.json'))

local SOURCE='wireguard:peer_2002'
local IFACE='wgclient1'
local clock,files,logs,claims

local function setup()
  clock=100;files={};logs={};claims={}
  pair.server_first_reset();pair.GAP_STARVE={}
  dl.log=function(line) logs[#logs+1]=line end
end
local function env_new(uci_rc)
  local io_={runtime='/run',persist='/etc/hv',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv) if argv[1]=='uci' then return uci_rc or 0,CASES.uci end;return 1,'' end,log=function(line) logs[#logs+1]=line end}
  return {run={wall=function() return clock end},runtime='/run',server_io=io_,
    backend={attest_policy=function() return canon.object({verified=true,role='source'}) end,order=function() return {'a','b'},'h' end,
      health=function() return false end}}
end
local function stub()
  local keep={}
  local function set(tbl,name,fn) keep[#keep+1]={tbl,name,tbl[name]};tbl[name]=fn end
  set(S,'wan_ok',function() return true end)
  set(T,'key_unaccepted',function() return nil end);set(T,'publish',function() end)
  set(pair,'server_interfaces',function() return IFACE,'ovpnclient1',{[IFACE]=true,ovpnclient1=true} end)
  set(pair,'server_first_refusal',function() return nil end)
  set(pair,'server_start',function(env,state,settings,revision,value,down,first)
    for _,r in ipairs(S.hand_rows(files['/run/'..S.CHANGE])) do
      if r.interface==first then claims[#claims+1]=S.claim(env.server_io,r,100)~=nil end
    end
    return false
  end)
  SF.install()
  return function() SF.restore();for i=#keep,1,-1 do keep[i][1][keep[i][2]]=keep[i][3] end end
end
local function with_stub(fn) return function() setup();local undo=stub();local ok,err=pcall(fn);undo();if not ok then error(err,0) end end end
local function state_new() return {id='s1',phase='RUNNING',policy_roles=canon.object({source_id=SOURCE,target_id='openvpn:40354_2037'})} end
local SETTINGS=canon.object({server_pick='1'})
local function step(env,state,now) clock=now;return pair.server_first_step(env,state,SETTINGS,1,canon.object({}),SOURCE,IFACE,now) end
local function line_with(text) local found;for _,l in ipairs(logs) do if string.find(l,text,1,true) then found=l end end;return found end
local RESULT='{"time":99,"tunnels":[{"tunnel_id":5841,"protocol":"wireguard","interface":"wgclient1","current":"10004_2002","candidates":['
  ..'{"profile":"10004_2002","alive":false},{"profile":"10004_2000","alive":true,"latency_ms":20},{"profile":"10004_2003","alive":true,"latency_ms":30}]}]}'
local function stale_row_text() return canon.encode(canon.object({rows=canon.object({['5841']=CASES.stale_row[2].row})})) end

t.test('A1: the strict emulation raises like the router Lua',function()
  SF.install()
  local ok,err=pcall(string.format,'%d s old',117.4)
  SF.restore()
  t.truthy(not ok and tostring(err):find('no integer representation',1,true),'the emulation must raise on a fractional %d')
  t.eq(SF.real('%d',3.0),'3');t.eq(string.format('%d',3.0),'3')
end)

t.test('A1: the lapse line is built with fractional times (monitor round, wall clock) without raising',with_stub(function()
  for _,case in ipairs(CASES.diag_age) do
    setup()
    local env,state=env_new(),state_new()
    files['/run/'..S.RESULT]='{"time":'..SF.real('%.6f',canon.number(case.round))..',"tunnels":[]}'
    local ok,first=pcall(step,env,state,canon.number(case.now)-4)
    t.truthy(ok,'the first pass raised: '..tostring(first))
    local ok2,second=pcall(step,env,state,canon.number(case.now))
    t.truthy(ok2,'the lapse pass raised: '..tostring(second))
    t.eq(first,true);t.eq(second,false)
    local line=line_with('no hand-off of the monitor')
    t.truthy(line and string.find(line,'[saw: '..case.text..';',1,true),tostring(line))
  end
end))

t.test('A1: a walk with a live round and fractional times builds its hand-off (first_next count) without raising',with_stub(function()
  local env,state=env_new(),state_new()
  files['/run/'..S.RESULT]=RESULT
  local ok,got=pcall(step,env,state,99.75)
  t.truthy(ok,tostring(got));t.eq(got,true)
  t.eq(S.hand_rows(files['/run/'..S.CHANGE])[1].to,'10004_2000')
end))

t.test('A3: a stale hand-off row is replaced by the walk\'s own and can be claimed',with_stub(function()
  local env,state=env_new(),state_new()
  files['/run/'..S.CHANGE]=stale_row_text();files['/run/'..S.RESULT]=RESULT
  t.eq(step(env,state,100),true)
  t.eq(#claims,1);t.truthy(claims[1],'the row the walk starts from is claimable')
  local row=S.hand_rows(files['/run/'..S.CHANGE])[1]
  t.eq(row.from..'>'..row.to,'10004_2002>10004_2000','built from the last round: the live one with the lowest latency')
end))

t.test('A3: a stale row alone does not keep the walk waiting for the whole limit',with_stub(function()
  local env,state=env_new(),state_new()
  files['/run/'..S.CHANGE]=stale_row_text()
  t.eq(step(env,state,100),true);t.eq(step(env,state,102.9),true)
  t.eq(step(env,state,103),false,'no hand-off proves a change possible: the pair does not wait 25 s for a row nobody can claim')
  local line=line_with('no hand-off of the monitor')
  t.truthy(line and string.find(line,'1 stale hand-off row ignored',1,true),tostring(line))
end))

t.test('A3: a claimable row is left alone; an unreadable uci keeps the old behaviour',with_stub(function()
  local env,state=env_new(),state_new()
  files['/run/'..S.CHANGE]=canon.encode(canon.object({rows=canon.object({['5841']=CASES.stale_row[1].row})}));files['/run/'..S.RESULT]=RESULT
  t.eq(step(env,state,100),true)
  t.eq(S.hand_rows(files['/run/'..S.CHANGE])[1].to,'10004_2003','the monitor\'s row stays')
  t.truthy(#claims>=1 and claims[1])
  setup()
  local env2,state2=env_new(1),state_new()
  files['/run/'..S.CHANGE]=stale_row_text();files['/run/'..S.RESULT]=RESULT
  t.eq(step(env2,state2,100),true)
  t.eq(S.hand_rows(files['/run/'..S.CHANGE])[1].from,'10004_2001','not known: the row counts, nothing is replaced')
end))

t.test('A3: stale_row shared cases',function()
  for _,case in ipairs(CASES.stale_row) do
    local io_={exec=function() return case.rc,CASES.uci end}
    t.eq(S.stale_row(io_,case.row,canon.number(case.now)),case.stale,case.name)
  end
end)

t.test('A2: an episode that has begun (the walk waits for its hand-off) is an episode',with_stub(function()
  local env,state=env_new(),state_new()
  t.eq(pair.server_first_tried(100),false)
  t.eq(step(env,state,100),true)  -- no proof: "waiting up to 3 s"
  t.eq(pair.server_first_tried(101),true);t.eq(pair.server_first_tried(149),true)
  t.eq(pair.server_first_tried(151),false,'forgotten after 2 * wait without a pass')
  pair.server_first_reset();t.eq(pair.server_first_tried(100),false)
end))

-- ---- A4 (Python twin: A4PreWait / A4Names / A4Holders): the vendor worker is busy for minutes after a boot
local function world_a4(case)
  local w={wall=1761830400,clock=1000,runtime='/run/hv',files={['/proc/locks']=''},dirs={['/var/run']={},['/proc']={}},ubus={},commands={},scripts={},chunks={},mtimes={}}
  for _,p in ipairs(case.procs) do
    local pid=tostring(math.floor(canon.number(p[1])))
    local dir=w.dirs['/proc'];dir[#dir+1]=pid
    w.files['/proc/'..pid..'/stat']=pid..' ('..p[2]..') S 1 1 1 0 -1 4194560 '..string.rep('0 ',13)..'0'
    local parts={};for _,a in ipairs(p[3]) do parts[#parts+1]=a end
    w.files['/proc/'..pid..'/cmdline']=table.concat(parts,'\0')..'\0'
    w.files['/proc/'..pid..'/wchan']='do_wait'
  end
  for _,name in ipairs(case.run_files or {}) do local d=w.dirs['/var/run'];d[#d+1]=name end
  return w
end

t.test('A4: platform.busy_names / process_walk shared cases',function()
  local platform=require('platform');local fake=require('backend_fake')
  for _,case in ipairs(CASES.busy_names) do
    local w=world_a4(case);local sys=fake.new(w)
    local names=platform.busy_names(sys,sys.clock()+2)
    t.eq(canon.encode(canon.array(names)),canon.encode(case.names),case.name)
    t.eq(platform.process_walk(sys),canon.number(case.busy),case.name)
  end
end)

t.test('A4: vendor_busy_seen names the holders when it scans',function()
  local platform=require('platform');local fake=require('backend_fake')
  local w=world_a4(CASES.busy_names[1]);local sys=fake.new(w)
  local row=platform.vendor_busy_seen(sys,true)
  t.eq(row.holders,{'ovpnclient.sh'});t.eq(row.workers,1)
  t.eq(platform.vendor_busy_seen(sys,false).holders,nil,'a plain tick scans nothing')
end)

t.test('A4: the holders travel to the log line of the observed busy',function()
  local lines={};local keep=dl.log;dl.log=function(l) lines[#lines+1]=l end
  local env={run={clock=function() return env_clock end},backend={vendor_busy_seen=function() return {kind='workers',mark='no-file',workers=1,holders={'ovpnclient.sh','hotplug-call'}} end}}
  local ok,err=pcall(function()
    for now=0,140,20 do env_clock=now;pair.busy_fields(env,{'VENDOR-WORKER-BUSY'},canon.object({})) end
  end)
  dl.log=keep
  t.truthy(ok,tostring(err))
  local found;for _,l in ipairs(lines) do if string.find(l,'vendor workers seen 1 (ovpnclient.sh, hotplug-call); observed only',1,true) then found=true end end
  t.truthy(found,table.concat(lines,' | '))
end)

t.test('A4: pre_quiet waits for a busy worker before anything is acquired, names it once, and a quiet worker costs one read',function()
  local platform=require('platform');local fake=require('backend_fake');local netmod=require('net')
  local lines={};local keep=dl.log;dl.log=function(l) lines[#lines+1]=l end
  local published={}
  local keep_pub=T.publish;T.publish=function(env,v) published[#published+1]=v end
  local case=CASES.busy_names[1]
  local w=world_a4(case);local sys=fake.new(w)
  local n=netmod.new({},sys)
  local ok,err=pcall(function()
    local failed,got=pcall(n.pre_quiet,nil)
    t.truthy(not failed,'a busy worker refuses the Start before it acquires anything')
    t.truthy(type(got)=='table' and got.code=='VENDOR-WORKER-BUSY' or tostring(got):find('VENDOR%-WORKER%-BUSY'),tostring(got))
    t.eq(published[1].reason,'PAIR-WAITING-VENDOR');t.eq(published[1].state,'ARMED')
    local named;for _,l in ipairs(lines) do if string.find(l,'the Start waits before it acquires anything',1,true) and string.find(l,'ovpnclient.sh',1,true) and string.sub(l,1,59)=='PAIR-WAITING-VENDOR VPN-PAIR-163 (005-001-163): the GL vend' then named=true end end
    t.truthy(named,table.concat(lines,' | '))
    local before=#lines
    pcall(n.pre_quiet,nil)
    t.eq(#lines,before,'one log line per minute, not per tick')
    local quiet=world_a4(CASES.busy_names[4]);local qsys=fake.new(quiet);local qn=netmod.new({},qsys)
    t.truthy(pcall(qn.pre_quiet,nil),'a quiet worker passes at once');t.eq(quiet.clock,1000,'and costs no wait')
  end)
  T.publish=keep_pub;dl.log=keep
  if not ok then error(err,0) end
end)

t.test('A4: pair.begin calls pre_quiet before the session record is first saved',function()
  local text=read_file(t.here..'/../../files/usr/lib/homensai-vpn/lua/pair.lua')
  local from=text:find('function M.begin(env,settings,request)',1,true)
  local pre=text:find('n.pre_quiet(request.revision)',from,true)
  local save=text:find('M.save(env,state)',from,true)
  t.truthy(from and pre and save and pre<save,'pre_quiet must come before the first M.save of begin')
end)

t.run()
