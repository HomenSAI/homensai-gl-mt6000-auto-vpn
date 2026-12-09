-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-70 A70-HANG A: the events-workqueue canary of the owner option net_freeze_reboot on a kernel without hung_task_panic
-- (net_canary.lua, Monitor:net_canary_step). Python twin: tests/test_a1270_canary.py (shared cases: tests/net_canary_cases.json).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local monitor=require('monitor')
local nc=require('net_canary')
local nf=require('net_freeze')
local NULL=canon.null
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../net_canary_cases.json'))

t.test('shared cases: constants and decisions',function()
  t.eq({nc.EVERY,nc.STUCK,nc.BOOT_GRACE,nc.LOOP_GUARD},{CASES.constants.EVERY,CASES.constants.STUCK,CASES.constants.BOOT_GRACE,CASES.constants.LOOP_GUARD})
  for _,c in ipairs(CASES.cases) do
    local s={};for k,v in pairs(c['in']) do if v==false then s[k]=false else s[k]=(v~=NULL) and (canon.number(v) or v) or nil end end
    local d=nc.decide(s)
    t.eq(d.action,c.action,c.name)
    if c.stuck~=nil then t.eq(d.stuck,c.stuck,c.name) end
    t.eq(d.code,c.code==nil and NULL or c.code,c.name)
  end
  for _,row in ipairs(CASES.pids) do local v=nc.parse_pid(row[1]);local want=row[2]~=NULL and canon.number(row[2]) or NULL;t.eq(v==nil and NULL or v,want,tostring(row[1])) end
  local script=nc.child_script('/r/s','/r/d','/r/p')
  t.eq(script:sub(1,40),"cut -d' ' -f4 /proc/self/stat > '/r/p'; ")
  t.eq(string.find(nc.child_script('/r/s','/r/d'),'/proc/self/stat',1,true),nil)
  for _,row in ipairs(CASES.stamps) do local v=nc.parse_stamp(row[1]);local want=row[2]~=NULL and canon.number(row[2]) or NULL;t.eq(v==nil and NULL or v,want,tostring(row[1])) end
end)

-- a monitor with the canary's io faked: files in memory, spawn recorded, uptime and wall set by the test
local function fake()
  local files,spawned,logs={},{},{}
  local clock={up=400,wall=1795341860,trigger=true}
  local m=setmetatable({runner={wall=function() return clock.wall end},persist='/etc/hv',runtime='/run/hv'},{__index=monitor.Monitor})
  m.net_canary_io={read=function(p) return files[p] end,write=function(p,text) files[p]=text;return true end,
    exists=function(p) return p==nc.TRIGGER and clock.trigger end,spawn=function(script) spawned[#spawned+1]=script;return true end,
    uptime=function() return clock.up end,wall=function() return clock.wall end,log=function(line) logs[#logs+1]=line end}
  return m,files,spawned,logs,clock
end
local UNSUPPORTED=canon.object({code=nf.UNSUPPORTED})

t.test('option off, or the hung-task reboot armed: nothing spawned or written',function()
  local m,files,spawned=fake()
  t.eq(m:net_canary_step({},UNSUPPORTED),nil);t.eq(m:net_canary_step({net_freeze_reboot=false},UNSUPPORTED),nil)
  local s=m:net_canary_step({net_freeze_reboot=true},canon.object({code=nf.ARMED}))  -- NETWD: only the TX-hang watch (no probe = WAN down)
  t.eq({s.action,s.tx.action},{'tx-only','down'})
  t.eq(#spawned,0);t.eq(next(files),nil)
end)

t.test('on without hung_task_panic: the canary is spawned, a stuck child reboots once with the record, then the loop guard holds',function()
  local m,files,spawned,logs,clock=fake()
  local on={net_freeze_reboot=true}
  local s=m:net_canary_step(on,UNSUPPORTED)
  t.eq({s.armed,s.code,s.action},{true,nc.ARMED,'spawn'});t.eq(#spawned,1)
  t.truthy(string.find(spawned[1],nc.TRIGGER,1,true),spawned[1])
  files['/run/hv/'..nc.START]='400.00\n'
  clock.up=460;t.eq(m:net_canary_step(on,UNSUPPORTED).action,'wait');t.eq(#spawned,1)
  clock.up=491;s=m:net_canary_step(on,UNSUPPORTED)
  t.eq(s.action,'reboot');t.eq(spawned[#spawned],nc.REBOOT_SCRIPT)
  local rec=canon.decode(files['/etc/hv/'..nc.RECORD]);t.eq({rec.stuck,rec.told},{91,false})
  t.truthy(string.find(logs[#logs],nc.REBOOT..': the events queue did not run for 91 s',1,true),logs[#logs])
  -- the next boot names it once; a new freeze within the loop guard is held, not rebooted again
  local m2,files2,spawned2,logs2,clock2=fake()
  files2['/etc/hv/'..nc.RECORD]=files['/etc/hv/'..nc.RECORD]
  clock2.wall=clock.wall+600
  m2:net_canary_step(on,UNSUPPORTED)
  t.truthy(string.find(logs2[1],nc.REBOOTED..': the router was rebooted by the network freeze canary: the events queue was stuck 91 s',1,true),logs2[1])
  t.eq(canon.decode(files2['/etc/hv/'..nc.RECORD]).told,true)
  files2['/run/hv/'..nc.START]='400\n';clock2.up=600
  t.eq(m2:net_canary_step(on,UNSUPPORTED).action,'held');t.eq(spawned2[#spawned2]~=nc.REBOOT_SCRIPT,true)
  m2:net_canary_step(on,UNSUPPORTED)
  local held=0;for _,l in ipairs(logs2) do if string.find(l,nc.HELD,1,true) then held=held+1 end end
  t.eq(held,1,'one HELD line')
end)

t.test('no stat_refresh: unsupported, named once, nothing spawned',function()
  local m,files,spawned,logs,clock=fake()
  clock.trigger=false
  local s=m:net_canary_step({net_freeze_reboot=true},UNSUPPORTED)
  t.eq({s.armed,s.code,s.action},{false,nf.UNSUPPORTED,'unsupported'});t.eq(#spawned,0)
  m:net_canary_step({net_freeze_reboot=true},UNSUPPORTED)
  local n=0;for _,l in ipairs(logs) do if string.find(l,'canary unsupported',1,true) then n=n+1 end end
  t.eq(n,1)
end)

t.test('NANO-A: a killed child (its pid gone from /proc) is spawned again, a live one in the write reboots',function()
  local m,files,spawned,logs,clock=fake()
  local on={net_freeze_reboot=true}
  m:net_canary_step(on,UNSUPPORTED)
  t.truthy(string.find(spawned[1],"/proc/self/stat > '/run/hv/"..nc.PID.."'",1,true),spawned[1])
  files['/run/hv/'..nc.PID]='4321';files['/run/hv/'..nc.START]='400.00';clock.up=600
  local alive=false
  local exists=m.net_canary_io.exists
  m.net_canary_io.exists=function(p) if p=='/proc/4321/stat' then return alive end;return exists(p) end
  t.eq(m:net_canary_step(on,UNSUPPORTED).action,'spawn')
  for _,sc in ipairs(spawned) do t.truthy(sc~=nc.REBOOT_SCRIPT,'no reboot for a lost child') end
  alive=true
  t.eq(m:net_canary_step(on,UNSUPPORTED).action,'reboot')
end)

-- a12-70 NETWD: the shared boot-loop guard (Codex M7), the TX-hang decision and its parsers (cases shared with the Python twin)
local function plain(v)  -- the decoded JSON as plain Lua values (wrapped floats -> numbers, null -> nil)
  if v==NULL then return nil end
  if canon.is_float(v) then return v.value end
  if type(v)=='table' then local o={};for k,x in pairs(v) do o[k]=plain(x) end;return o end
  return v
end
local function N(v) return v==nil and NULL or v end

t.test('NETWD shared: constants, guard (M7), TX decisions, parsers',function()
  local c=CASES.netwd
  t.eq({nc.FROZEN,nc.MAX_PER_HOUR,nc.HOUR,nc.REBOOT_WAIT,nc.TXHANG},{canon.number(c.FROZEN),canon.number(c.MAX_PER_HOUR),canon.number(c.HOUR),canon.number(c.REBOOT_WAIT),c.TXHANG})
  t.eq({nc.CONFIRM_S,nc.CONFIRM_MAX,nc.CONFIRM_WINDOW,nc.FROZEN_MAX,nc.ACTIVE_MIN,nc.ACTIVE_WINDOW,nc.RECORD_FAILED,nc.NOT_FOR_DEVICE},
    {canon.number(c.CONFIRM_S),canon.number(c.CONFIRM_MAX),canon.number(c.CONFIRM_WINDOW),canon.number(c.FROZEN_MAX),canon.number(c.ACTIVE_MIN),canon.number(c.ACTIVE_WINDOW),c.RECORD_FAILED,c.NOT_FOR_DEVICE})
  for _,g in ipairs(CASES.guard) do t.eq(nc.guard_held(plain(g['in'])),g.held,g.name) end
  for _,x in ipairs(CASES.tx) do
    local d,mem=nc.decide_tx(plain(x['in']),plain(x.mem))
    t.eq({d.action,d.reason,d.code},{x.action,x.reason==NULL and NULL or x.reason,x.code==NULL and NULL or x.code},x.name)
    if x.since~=nil then t.eq(mem.since,canon.number(x.since),x.name) end
    if x.pending~=nil then t.eq(d.pending,x.pending,x.name) end
    if x.mv_n~=nil then t.eq(mem.mv_n,canon.number(x.mv_n),x.name) end
  end
  for _,row in ipairs(CASES.boards) do t.eq(nc.tx_supported(row[1]~=NULL and row[1] or nil),row[2],tostring(row[1])) end
  for _,row in ipairs(CASES.settings) do
    local f=row[1]=='confirm' and nc.confirm_s or nc.frozen_s
    local v=row[2];if v==NULL then v=nil end
    t.eq(f(v),canon.number(row[3]),row[1]..' '..tostring(row[2]))
  end
  for _,row in ipairs(CASES.kmsg) do
    local hit,top=nc.parse_tx_timeout(row[1],plain(row[2]))
    t.eq({N(hit),top},{row[3],canon.number(row[4])},row[1])
  end
  for _,row in ipairs(CASES.routes) do t.eq(nc.has_default_route(row[1]),row[2]) end
  for _,row in ipairs(CASES.arp) do t.eq(nc.lan_clients(row[1]),canon.number(row[2])) end
end)

t.test('NETWD M7: the canary reboots after 2 h of uptime with the clock behind the record, holds at 600 s',function()
  local s={enabled=true,supported=true,uptime=7200,started=7080,history={{wall=1795340000,uptime=500,boot='a'}},wall=1700000000,boot='b'}
  t.eq(nc.decide(s).action,'reboot')
  s.uptime=600;s.started=480
  t.eq(nc.decide(s).action,'held')
end)

t.test('NETWD: the evidence script is bounded, then reboot -f, then sysrq b',function()
  local sc=nc.txhang_script('/etc/hv/net-txhang-evidence')
  for _,part in ipairs({"head -c 65536 > '/etc/hv/net-txhang-evidence'/dmesg.txt","head -c 16384 /proc/meminfo","tc -s qdisc 2>&1 | head -c 32768",
    "mv '/etc/hv/net-txhang-evidence' '/etc/hv/net-txhang-evidence.1'"}) do t.truthy(string.find(sc,part,1,true),part) end
  t.truthy(string.find(sc,'dmesg.txt',1,true)<string.find(sc,'reboot -f',1,true))
  t.eq(sc:sub(-#'reboot -f & sleep 10; echo b > /proc/sysrq-trigger'),'reboot -f & sleep 10; echo b > /proc/sysrq-trigger')
end)

local ARMED=canon.object({code=nf.ARMED})
local function netwd()
  local m,files,spawned,logs,clock=fake()
  local probe={carrier=true,route=true,clients=2,tx=100,ct=50,kmsg=''}
  local calls={n=0}
  local board={text='glinet,mt3000-snand\n'}
  m.net_canary_io.txprobe=function() calls.n=calls.n+1;local o={};for k,v in pairs(probe) do o[k]=v end;return o end
  m.net_canary_io.boot=function() return clock.boot end
  m.net_canary_io.board=function() return board.text end
  local kmem={ma_kb=100*1024,su_kb=48*1024,load=1.0}  -- a12-71 KMEM: a normal hour
  m.net_canary_io.kmem=function() local o={};for k,v in pairs(kmem) do o[k]=v end;return o end
  local function reboots() local r={};for _,sc in ipairs(spawned) do if string.find(sc,'reboot -f & sleep',1,true) then r[#r+1]=sc end end;return r end
  return m,files,spawned,logs,clock,probe,reboots,calls,board,kmem
end
local function starts(list,prefix) for _,l in ipairs(list) do if l:sub(1,#prefix)==prefix then return true end end;return false end
-- a live path (eth0 TX moves in 4 passes), then frozen counters: -> the uptime where the counters stopped
local function drive_frozen(m,probe,clock,on,start)
  local up=start or 1000
  for i=0,3 do probe.tx=100+i;clock.up=up;m:net_canary_step(on,ARMED);up=up+10 end
  probe.tx=103
  return up-10
end

t.test('NETWD OPA-2a: a kernel line needs a repeat 15 s later and a silent eth0 (an old line of this boot never fires)',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true};clock.up=1000
  local old='[  900.000000] mtk_soc_eth 15100000.ethernet eth0: transmit timed out\n'
  probe.kmsg=old
  t.eq(m:net_canary_step(on,ARMED).tx.action,'watch')
  local lines=old
  local s
  for _,row in ipairs({{1010,905,'watch',true},{1020,915,'watch',true},{1030,925,'reboot',false}}) do
    lines=lines..string.format('[  %d.000000] mtk_soc_eth 15100000.ethernet eth0: transmit timed out\n',row[2])
    probe.kmsg=lines;clock.up=row[1]
    s=m:net_canary_step(on,ARMED)
    t.eq({s.tx.action,s.tx.pending},{row[3],row[4]},tostring(row[1]))
  end
  t.eq({s.action,s.code,s.tx.reason},{'reboot',nc.TXHANG,'kmsg'})
  t.eq(#reboots(),1);t.truthy(string.find(reboots()[1],'/etc/hv/'..nc.TXHANG_DIR,1,true))
  local rec=canon.decode(files['/etc/hv/'..nc.RECORD])
  t.eq({rec.kind,rec.reason,rec.iface,rec.told,#rec.history},{'txhang','kmsg','eth0',false,1})
  t.truthy(starts(logs,nc.TXHANG..': the kernel logged "eth0: transmit timed out"'))
end)

t.test('NETWD OPA-2a: one line, then the queue lives (eth0 sends again): never a reboot, no record',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true};clock.up=1000
  local line='[  900.000000] x eth0: transmit timed out\n'
  probe.kmsg=line;m:net_canary_step(on,ARMED)
  for _,row in ipairs({{1010,100},{1020,140},{1030,190},{1100,300}}) do
    probe.kmsg=line..'[  905.000000] x eth0: transmit timed out\n';probe.tx=row[2];clock.up=row[1]
    t.eq(m:net_canary_step(on,ARMED).tx.action,'watch',tostring(row[1]))
  end
  t.eq(#reboots(),0);t.eq(files['/etc/hv/'..nc.RECORD],nil)
end)

t.test('NETWD OPA-2a: option net_freeze_confirm_s = 0 reboots on the first new line (the old rule)',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true,net_freeze_confirm_s=0};clock.up=1000
  probe.kmsg='[  900.000000] x eth0: transmit timed out\n';m:net_canary_step(on,ARMED)
  probe.kmsg=probe.kmsg..'[  905.000000] x eth0: transmit timed out\n';clock.up=1010
  t.eq(m:net_canary_step(on,ARMED).tx.action,'reboot')
end)

t.test('NETWD Nano X1: eth0 TX and conntrack frozen 60 s AFTER a live path fires (59 s does not)',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true}
  local last=drive_frozen(m,probe,clock,on)
  for _,row in ipairs({{10,'watch'},{30,'watch'},{59,'watch'},{60,'reboot'}}) do
    clock.up=last+row[1];t.eq(m:net_canary_step(on,ARMED).tx.action,row[2],tostring(row[1]))
  end
  t.eq(#reboots(),1)
  t.truthy(starts(logs,nc.TXHANG..': eth0 TX packets and the conntrack count did not change for 60 s'))
end)

t.test('NETWD Nano X1: an idle router whose TX counter never moved is not frozen; net_freeze_frozen_s shortens the time',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true}
  for _,up in ipairs({1000,1100,1200,1400,2000}) do clock.up=up;t.eq(m:net_canary_step(on,ARMED).tx.action,'watch',tostring(up)) end
  t.eq(#reboots(),0)
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2=netwd()
  local on2={net_freeze_reboot=true,net_freeze_frozen_s=30}
  local last=drive_frozen(m2,probe2,clock2,on2)
  clock2.up=last+29;t.eq(m2:net_canary_step(on2,ARMED).tx.action,'watch')
  clock2.up=last+30;t.eq(m2:net_canary_step(on2,ARMED).tx.action,'reboot')
end)

t.test('NETWD OPA-2b: the MT6000 (eth0 = DSA master) and an unknown board: the TX watch is off with its own code, named once',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board=netwd()
  local on={net_freeze_reboot=true}
  board.text='glinet,gl-mt6000\n'
  probe.kmsg='[  905.000000] x eth0: transmit timed out\n';probe.tx=1
  for _,up in ipairs({1000,1010,1020,1030}) do
    clock.up=up;local s=m:net_canary_step(on,ARMED)
    t.eq({s.tx.action,s.tx.code},{'unsupported',nc.NOT_FOR_DEVICE},tostring(up))
  end
  t.eq(#reboots(),0);t.eq(files['/etc/hv/'..nc.RECORD],nil);t.eq(calls.n,0,'the kernel log is not even read')
  local n=0;for _,l in ipairs(logs) do if l:sub(1,#nc.NOT_FOR_DEVICE)==nc.NOT_FOR_DEVICE then n=n+1 end end
  t.eq(n,1,'named once')
  -- an unreadable board is not cached: the next pass reads it again
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2,calls2,board2=netwd()
  board2.text=nil
  t.eq(m2:net_canary_step(on,ARMED).tx.action,'unsupported')
  board2.text='glinet,mt3000-snand\n'
  t.eq(m2:net_canary_step(on,ARMED).tx.action,'watch')
end)

t.test('NETWD OP-M1: no record, no reboot (write fails, or the text does not read back); named once; retried; the canary path too',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true}
  local last=drive_frozen(m,probe,clock,on)
  local write=m.net_canary_io.write
  m.net_canary_io.write=function(p,text) return false,'No space left on device' end
  for k=0,2 do
    clock.up=last+60+k*10
    local s=m:net_canary_step(on,ARMED)
    t.eq({s.tx.action,s.tx.code},{'record-failed',nc.RECORD_FAILED},tostring(k))
  end
  t.eq(#reboots(),0,'no reboot without the record');t.eq(files['/etc/hv/'..nc.RECORD],nil)
  local n=0;for _,l in ipairs(logs) do if l:sub(1,#nc.RECORD_FAILED)==nc.RECORD_FAILED then n=n+1 end end
  t.eq(n,1,'named once')
  -- a write that claims success but does not read back
  m.net_canary_io.write=function(p,text) files[p]=text:sub(1,10);return true end
  clock.up=last+80;t.eq(m:net_canary_step(on,ARMED).tx.action,'record-failed');t.eq(#reboots(),0)
  -- the flash works again
  m.net_canary_io.write=write
  clock.up=last+90;t.eq(m:net_canary_step(on,ARMED).tx.action,'reboot')
  t.eq(#reboots(),1);t.truthy(files['/etc/hv/'..nc.RECORD]~=nil)
  -- the canary path (stat_refresh child stuck): the same rule
  local m2,files2,spawned2,logs2,clock2=fake()
  local one={net_freeze_reboot=true}
  m2:net_canary_step(one,UNSUPPORTED);files2['/run/hv/'..nc.START]='400.00\n';clock2.up=491
  m2.net_canary_io.write=function() return false end
  local s=m2:net_canary_step(one,UNSUPPORTED)
  t.eq({s.action,s.code},{'record-failed',nc.RECORD_FAILED})
  for _,sc in ipairs(spawned2) do t.truthy(sc~=nc.REBOOT_SCRIPT,'no canary reboot without the record') end
  m2.net_canary_io.write=function(p,text) files2[p]=text;return true end
  t.eq(m2:net_canary_step(one,UNSUPPORTED).action,'reboot');t.eq(spawned2[#spawned2],nc.REBOOT_SCRIPT)
end)

t.test('NETWD OPA-2c / Nano X3: the kernel lines come through monitor_io (a RAM-file command), never io.popen in the daemon',function()
  local mio=require('monitor_io')
  t.eq(mio.COMMANDS.kernel_tx_timeouts(),nc.KMSG_COMMAND,'the constant of monitor_io is the one of net_canary')
  local text=read_file(t.here..'/../../files/usr/lib/homensai-vpn/lua/monitor.lua')
  local from=text:find('function M.canary_io',1,true);local to=text:find('local function finite_or_null',1,true)
  t.truthy(from and to and to>from)
  t.eq(text:sub(from,to):find('io.popen',1,true),nil,'no io.popen in the canary io')
  t.truthy(text:sub(from,to):find("runner.command_rc('kernel_tx_timeouts')",1,true),'the command goes through the runner')
end)

t.test('NETWD: the boot-loop guard holds after a reboot (clock behind, no RTC) and opens by uptime (M7)',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true};clock.boot='b1'
  local last=drive_frozen(m,probe,clock,on,1000);clock.up=last+60
  t.eq(m:net_canary_step(on,ARMED).action,'reboot')
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2=netwd()
  files2['/etc/hv/'..nc.RECORD]=files['/etc/hv/'..nc.RECORD]
  clock2.boot='b2';clock2.wall=clock.wall-86400
  local last2=drive_frozen(m2,probe2,clock2,on,400);clock2.up=last2+60
  t.eq(m2:net_canary_step(on,ARMED).tx.action,'held')
  m2:net_canary_step(on,ARMED)
  t.truthy(logs2[1]:sub(1,#(nc.TXHANG..': the router was rebooted by the network freeze watch'))==nc.TXHANG..': the router was rebooted by the network freeze watch',logs2[1])
  local held=0;for _,l in ipairs(logs2) do if l:sub(1,#nc.HELD)==nc.HELD then held=held+1 end end
  t.eq(held,1);t.eq(#reboots2(),0)
  local last3=drive_frozen(m2,probe2,clock2,on,1900)  -- M7: uptime alone proves 30 min since the last reboot, whatever the clock says
  clock2.up=last3+10;t.eq(m2:net_canary_step(on,ARMED).tx.action,'watch')
  clock2.up=last3+60
  t.eq(m2:net_canary_step(on,ARMED).action,'reboot')
  local rec=canon.decode(files2['/etc/hv/'..nc.RECORD])
  t.eq({rec.history[1].boot,rec.history[2].boot},{'b1','b2'})
end)

t.test('NETWD: WAN simply down (no carrier / no default route) never fires',function()
  local m,files,spawned,logs,clock,probe,reboots=netwd()
  local on={net_freeze_reboot=true}
  for _,row in ipairs({{1000,'carrier'},{1030,'carrier'},{1060,'route'},{1100,'route'}}) do
    probe.carrier=true;probe.route=true;probe[row[2]]=false
    probe.kmsg=string.format('[ %d.000000] x eth0: transmit timed out\n',row[1]);clock.up=row[1]
    t.eq(m:net_canary_step(on,ARMED).tx.action,'down')
  end
  t.eq(#reboots(),0);t.eq(files['/etc/hv/'..nc.RECORD],nil)
end)

-- a12-71 KMEM: the kernel memory pressure hang (shared cases: kmem, kmem_replay of the real heartbeat of 22.11, kmem_parse, kmem_options)
t.test('KMEM shared: constants, cases, options and parsers',function()
  local c=CASES.netwd
  t.eq({nc.KMEM,nc.KMEM_GAP,nc.KMEM_RING,nc.KMEM_SU_WINDOW},{c.KMEM,canon.number(c.KMEM_GAP),canon.number(c.KMEM_RING),canon.number(c.KMEM_SU_WINDOW)})
  t.eq({nc.KMEM_LOOP_GUARD,nc.KMEM_MAX_PER_HOUR},{canon.number(c.KMEM_LOOP_GUARD),canon.number(c.KMEM_MAX_PER_HOUR)})
  t.eq({nc.KMEM_HOLD_GROW_S,nc.KMEM_HOLD_LOW_S,nc.KMEM_HOLD_MID_S,nc.KMEM_MARK_FLOOR,nc.KMEM_MARK_MID},
    {canon.number(c.KMEM_HOLD_GROW_S),canon.number(c.KMEM_HOLD_LOW_S),canon.number(c.KMEM_HOLD_MID_S),canon.number(c.KMEM_MARK_FLOOR),canon.number(c.KMEM_MARK_MID)})
  t.eq({nc.KMEM_SU_FLOOR_MB,nc.KMEM_HOLD_SU_S,nc.KMEM_EPISODE_STALE,nc.KMEM_EPISODE_FILE,nc.KMEM_ASH,nc.KMEM_ASH_RECORD,nc.OOM_SCORE_ADJ},
    {canon.number(c.KMEM_SU_FLOOR_MB),canon.number(c.KMEM_HOLD_SU_S),canon.number(c.KMEM_EPISODE_STALE),c.KMEM_EPISODE_FILE,c.KMEM_ASH,c.KMEM_ASH_RECORD,canon.number(c.OOM_SCORE_ADJ)})
  for k,v in pairs(plain(c.KMEM_DEFAULTS)) do t.eq(nc.KMEM_DEFAULTS[k],v,k) end
  for k,v in pairs(plain(c.KMEM_RANGES)) do t.eq(nc.KMEM_RANGES[k],{v[1],v[2]},k) end
  for _,x in ipairs(CASES.kmem) do
    local d=nc.decide_kmem(plain(x['in']),plain(x.mem))
    t.eq({d.action,d.reason,d.code},{x.action,x.reason==NULL and NULL or x.reason,x.code==NULL and NULL or x.code},x.name)
    if x.since~=nil then t.eq(d.since,canon.number(x.since),x.name) end
  end
  for _,row in ipairs(CASES.kmem_episode) do  -- a12-72: the RAM file of the episode
    local want=plain(row.decoded)
    local got=nc.episode_decode(row.text,canon.number(row.up))
    if want==NULL or want==nil then t.eq(got,nil,row.name)
    else
      t.truthy(got~=nil,row.name)
      for _,k in ipairs({'since','last','hsince','hlast'}) do t.eq(got[k],want[k]~=NULL and want[k] or nil,row.name..' '..k) end
      local gr={};for i,e in ipairs(got.ring) do gr[i]={e[1],e[2]} end
      local wr={};for i,e in ipairs(want.ring) do wr[i]={e[1],e[2]} end
      t.eq(gr,wr,row.name..' ring')
    end
    if row.mem~=nil then
      local m=plain(row.mem)
      for _,k in ipairs({'since','last','hsince','hlast'}) do if m[k]==NULL then m[k]=nil end end
      t.eq(nc.episode_encode(m),row.text,row.name)
    end
  end
  for _,row in ipairs(CASES.kmem_parse) do
    if row.meminfo~=nil then
      local ma,su=nc.parse_meminfo(row.meminfo)
      t.eq({N(ma),N(su)},{N(plain(row.ma)),N(plain(row.su))})
    else t.eq(N(nc.parse_loadavg(row.loadavg)),N(plain(row.load)),row.loadavg) end
  end
  for _,row in ipairs(CASES.kmem_options) do
    local out=nc.kmem_opts(plain(row['in']))
    for k,v in pairs(plain(row.out)) do t.eq(out[k],v,k) end
  end
end)

t.test('KMEM: the real heartbeat of the hangs of 22.11 15:50 and 20:37 fires, the normal hours never do',function()
  for _,row in ipairs(CASES.kmem_replay) do
    local mem,fire={},nil
    for i,r in ipairs(row.series) do
      local x=plain(r)
      local d;d,mem=nc.decide_kmem({enabled=true,uptime=x[1],ma_kb=x[2],load=x[3],su_kb=x[4],held=false,opts={}},mem)
      if d.action=='reboot' and fire==nil then fire=i-1 end
    end
    t.eq(fire,plain(row.fire_index),row.name)
    t.eq(fire~=nil and 'reboot' or 'none',row.expect,row.name)
  end
end)

t.test('KMEM: 60 s of memory pressure reboots once with the record and one line; the normal hour and the switch never do',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()
  local on={net_freeze_reboot=true}
  local function kreboots() local r={};for _,sc in ipairs(spawned) do if string.find(sc,nc.KMEM_DIR,1,true) then r[#r+1]=sc end end;return r end
  for _,up in ipairs({1000,1100,2000}) do  -- MemAvailable 47 MB, load 7.8: the worst normal quarter of an hour
    clock.up=up;kmem.ma_kb=47*1024;kmem.su_kb=49*1024;kmem.load=7.8
    t.eq(m:net_canary_step(on,ARMED).kmem.action,'watch')
  end
  t.eq(#kreboots(),0)
  kmem.ma_kb=27*1024;kmem.su_kb=50*1024;kmem.load=14
  local s
  for _,row in ipairs({{3000,'watch'},{3030,'watch'},{3059,'watch'},{3060,'reboot'}}) do
    clock.up=row[1];s=m:net_canary_step(on,ARMED);t.eq(s.kmem.action,row[2],tostring(row[1]))
  end
  t.eq({s.action,s.code,s.kmem.reason},{'reboot',nc.KMEM,'load'})
  t.eq(#kreboots(),1);t.truthy(string.find(kreboots()[1],'reboot -f',1,true))
  local rec=canon.decode(files['/etc/hv/'..nc.RECORD])
  t.eq({rec.kind,rec.reason,rec.told,rec.ma_kb,#rec.history},{'kmem','load',false,27*1024,1})
  local n,line=0,nil;for _,l in ipairs(logs) do if l:sub(1,#nc.KMEM+1)==nc.KMEM..':' then n=n+1;line=l end end
  t.eq(n,1);t.truthy(string.find(line,'MemAvailable 27 MB (below 40 MB)',1,true));t.truthy(string.find(line,'not the product',1,true))
  -- the switch net_freeze_kmem = false and the thresholds
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2,calls2,board2,kmem2=netwd()
  kmem2.ma_kb=27*1024;kmem2.su_kb=50*1024;kmem2.load=14
  local off={net_freeze_reboot=true,net_freeze_kmem=false}
  for _,up in ipairs({1000,1030,1060,1090}) do clock2.up=up;t.eq(m2:net_canary_step(off,ARMED).kmem,NULL) end
  t.eq(files2['/etc/hv/'..nc.RECORD],nil)
  local opt={net_freeze_reboot=true,net_freeze_kmem_hold_s=30,net_freeze_kmem_ma_mb=20}
  kmem2.ma_kb=30*1024
  for _,up in ipairs({1100,1130}) do clock2.up=up;t.eq(m2:net_canary_step(opt,ARMED).kmem.action,'watch') end
  kmem2.ma_kb=15*1024
  for _,row in ipairs({{1140,'watch'},{1169,'watch'},{1170,'reboot'}}) do clock2.up=row[1];t.eq(m2:net_canary_step(opt,ARMED).kmem.action,row[2],tostring(row[1])) end
end)

t.test('KMEM: no record no reboot; after the boot the record is named once; the shared guard holds the next one',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()
  local on={net_freeze_reboot=true}
  kmem.ma_kb=27*1024;kmem.su_kb=50*1024;kmem.load=14
  for _,up in ipairs({1000,1030}) do clock.up=up;m:net_canary_step(on,ARMED) end
  local write=m.net_canary_io.write
  m.net_canary_io.write=function() return false end
  clock.up=1060;local s=m:net_canary_step(on,ARMED)
  t.eq({s.kmem.action,s.kmem.code},{'record-failed',nc.RECORD_FAILED})
  for _,sc in ipairs(spawned) do t.truthy(not string.find(sc,nc.KMEM_DIR,1,true),'no reboot without the record') end
  m.net_canary_io.write=write
  clock.up=1070;t.eq(m:net_canary_step(on,ARMED).kmem.action,'reboot')
  -- the next boot
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2,calls2,board2,kmem2=netwd()
  files2['/etc/hv/'..nc.RECORD]=files['/etc/hv/'..nc.RECORD]
  clock2.wall=clock.wall+300
  kmem2.ma_kb=27*1024;kmem2.su_kb=50*1024;kmem2.load=14
  for _,up in ipairs({400,430,460}) do clock2.up=up;s=m2:net_canary_step(on,ARMED) end
  t.truthy(logs2[1]:sub(1,#(nc.KMEM..': the router was rebooted by the network freeze watch: kernel memory pressure'))==nc.KMEM..': the router was rebooted by the network freeze watch: kernel memory pressure',logs2[1])
  t.eq(s.kmem.action,'held')
  for _,sc in ipairs(spawned2) do t.truthy(not string.find(sc,nc.KMEM_DIR,1,true),'one reboot only: the shared loop guard') end
end)

t.test('KMEM a12-72: su_hard at MemAvailable 55 MB reboots after 30 s; the normal day never does',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()
  local on={net_freeze_reboot=true}
  for i,r in ipairs({{63,50,2.0},{77,49,7.8},{60,47,3.0},{62,50,5.0}}) do
    for k=0,29 do
      clock.up=1000+30*(((i-1)*30)+k);kmem.ma_kb=r[1]*1024;kmem.su_kb=r[2]*1024;kmem.load=r[3]
      t.eq(m:net_canary_step(on,ARMED).kmem.action,'watch')
    end
  end
  t.eq(#spawned,0)
  m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()  -- a fresh monitor: no growth ring (a jump from 50 MB to 92 MB is the 20 s growth branch)
  kmem.ma_kb=55*1024;kmem.su_kb=92*1024;kmem.load=2.0
  local base=1000
  local s
  for _,row in ipairs({{0,'watch'},{15,'watch'},{29,'watch'},{30,'reboot'}}) do clock.up=base+row[1];s=m:net_canary_step(on,ARMED);t.eq(s.kmem.action,row[2],tostring(row[1])) end
  t.eq({s.code,s.kmem.reason},{nc.KMEM,'su_hard'})
  local n=0;for _,sc in ipairs(spawned) do if string.find(sc,nc.KMEM_DIR,1,true) then n=n+1 end end
  t.eq(n,1)
end)

t.test('KMEM a12-72b: su_mid reboots after 60 s at MemAvailable 150 MB, su_ma after 30 s at 65 MB and MemAvailable 39 MB',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()
  local on={net_freeze_reboot=true}
  kmem.ma_kb=150*1024;kmem.su_kb=72*1024;kmem.load=2.0
  local s
  for _,row in ipairs({{1000,'watch'},{1030,'watch'},{1059,'watch'},{1060,'reboot'}}) do clock.up=row[1];s=m:net_canary_step(on,ARMED);t.eq(s.kmem.action,row[2],tostring(row[1])) end
  t.eq({s.code,s.kmem.reason},{nc.KMEM,'su_mid'})
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2,calls2,board2,kmem2=netwd()
  kmem2.ma_kb=39*1024;kmem2.su_kb=66*1024;kmem2.load=2.0
  for _,row in ipairs({{1000,'watch'},{1029,'watch'},{1030,'reboot'}}) do clock2.up=row[1];s=m2:net_canary_step(on,ARMED);t.eq(s.kmem.action,row[2],tostring(row[1])) end
  t.eq(s.kmem.reason,'su_ma')
end)

t.test('KMEM a12-72: the episode survives a monitor respawn through the RAM file, a stale one is ignored',function()
  local m,files,spawned,logs,clock,probe,reboots,calls,board,kmem=netwd()
  local on={net_freeze_reboot=true}
  kmem.ma_kb=55*1024;kmem.su_kb=92*1024;kmem.load=2.0
  for _,up in ipairs({1000,1020}) do clock.up=up;m:net_canary_step(on,ARMED) end
  t.truthy(files[nc.KMEM_EPISODE_FILE] and string.sub(files[nc.KMEM_EPISODE_FILE],1,2)=='2 ')
  m.net_kmem_mem=nil  -- the monitor was killed and respawned: the new process reads the file
  clock.up=1030;t.eq(m:net_canary_step(on,ARMED).kmem.action,'reboot')
  local m2,files2,spawned2,logs2,clock2,probe2,reboots2,calls2,board2,kmem2=netwd()
  kmem2.ma_kb=55*1024;kmem2.su_kb=92*1024;kmem2.load=2.0
  files2[nc.KMEM_EPISODE_FILE]=nc.episode_encode({hsince=100,hlast=110,ring={}})
  clock2.up=2000;t.eq(m2:net_canary_step(on,ARMED).kmem.action,'watch')  -- stale: a new episode, no reboot
end)

t.test('KMEM a12-72: the record of the ash guard is named once after the boot',function()
  local m,files,spawned,logs,clock=netwd()
  local on={net_freeze_reboot=true}
  files['/etc/hv/'..nc.KMEM_ASH_RECORD]='KMEM-ASH wall=1795341000 up=900 su_kb=104448 ma_kb=60000 load=31.2 reason=su_hard hold=30 evidence=/overlay/hv-persist/net-kmem-ash-evidence\n'
  m:net_canary_step(on,ARMED)
  local n=0;for _,l in ipairs(logs) do if l:sub(1,#nc.KMEM_ASH+1)==nc.KMEM_ASH..':' then n=n+1;t.truthy(string.find(l,'independent memory guard',1,true));t.truthy(string.find(l,'su_kb=104448',1,true)) end end
  t.eq(n,1)
  t.eq(string.sub(files['/etc/hv/'..nc.KMEM_ASH_RECORD],1,5),'TOLD ')
  m.net_kmem_ash_told=nil;m:net_canary_step(on,ARMED)
  n=0;for _,l in ipairs(logs) do if l:sub(1,#nc.KMEM_ASH+1)==nc.KMEM_ASH..':' then n=n+1 end end
  t.eq(n,1)
end)

t.test('KMEM a12-72: protect_oom writes -900 and never raises',function()
  local path=(os.getenv('TMPDIR') or '/tmp')..'/hv-oom-test-'..tostring(os.time())
  t.eq(monitor.protect_oom(path),true)
  local f=io.open(path,'rb');local text=f:read('*a');f:close();os.remove(path)
  t.eq(text,'-900')
  t.eq(monitor.protect_oom('/nonexistent-dir-hv/x'),false)
end)

t.test('NETWD: option off reads nothing',function()
  local m,files,spawned,logs,clock,probe,reboots,calls=netwd()
  t.eq(m:net_canary_step({},ARMED),nil);t.eq(calls.n,0)
end)

t.test('NETWD P3: the hook_toggle read (a printk) happens once, again only on a change',function()
  local platform=require('platform')
  platform.forget_acceleration()
  local reads,now,modules=0,1000,{['/sys/module/mtkhnat']=true,['/sys/kernel/debug/hnat/hook_toggle']=true}
  local sys={clock=function() return now end,exists=function(p) return modules[p]==true end,
    read=function(p) if p=='/sys/kernel/debug/hnat/hook_toggle' then reads=reads+1;return 'disabled\n' end;return nil end,
    exec=function() return 0,'' end}
  for _=1,5 do now=now+60;t.eq(platform.acceleration(sys).hnat_runtime,'disabled') end
  t.eq(reads,1,'one hook_toggle read for five minutes of passes')
  modules['/sys/module/mtkhnat']=nil;platform.acceleration(sys);t.eq(reads,2,'a module change reads again')
  now=now+platform.ACCELERATION_TTL;platform.acceleration(sys);t.eq(reads,3,'the safety re-read')
  platform.forget_acceleration()
end)

t.test('NETWD OPA-2d: a changed GL hnat setting file is a new cache key; the safety re-read is 15 min at most',function()
  local platform=require('platform')
  platform.forget_acceleration()
  t.truthy(platform.ACCELERATION_TTL<=900)
  local reads,now,modules,config=0,1000,{['/sys/module/mtkhnat']=true,['/sys/kernel/debug/hnat/hook_toggle']=true},"config mtkhnat 'global'\n\toption enable '1'\n"
  local sys={clock=function() return now end,exists=function(p) return modules[p]==true end,
    read=function(p) if p=='/sys/kernel/debug/hnat/hook_toggle' then reads=reads+1;return 'enabled\n' end;if p==platform.ACCELERATION_CONFIG then return config end;return nil end,
    exec=function() return 0,'' end}
  for _=1,3 do now=now+60;platform.acceleration(sys) end
  t.eq(reads,1)
  config="config mtkhnat 'global'\n\toption enable '0'\n";platform.acceleration(sys);t.eq(reads,2,'a changed setting file reads again at once')
  now=now+platform.ACCELERATION_TTL;platform.acceleration(sys);t.eq(reads,3)
  platform.forget_acceleration()
end)

t.run()
