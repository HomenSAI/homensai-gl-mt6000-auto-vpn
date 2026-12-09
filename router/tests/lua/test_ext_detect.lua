-- «Внешние причины» (a12-70/-71): the Lua twins ext_provider.lua + ext_detect.lua replay the shared cases
-- router/tests/ext_provider_cases.json (written by tests/test_ext_detect.py) and must give the Python results byte-for-byte
-- (canonical JSON): group A findings, the check plan, the Telegram / log texts, the slider schedule, the quiet hour, the device
-- of a tunnel without 'interface', the one-shot report. Plus: garbage events, and the bounded memory of the monitor pass over
-- 5000 ticks on «∞» (collectgarbage count; owner rule after the -70 heap leak).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local canon=t.canon
local NULL=canon.null
local P=require('ext_provider')
local D=require('ext_detect')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../ext_provider_cases.json'))
local function same(a,b) t.eq(canon.encode(a),canon.encode(b)) end
local function nn(v) if v==nil then return NULL end;return v end

for _,c in ipairs(CASES.detect) do
  t.test('detect '..c.name,function()
    local st=P.new_state()
    P.observe(st,{kind='pass',t=c.now,auth_recent=c.auth_recent,picked=c.picked,health=c.health,wan_ok=c.wan_ok,settings=canon.object({})})
    same(P.detect(st,c.now),c.findings)
  end)
end

local F=CASES.framework
t.test('check plans',function()
  for _,c in ipairs(F.check_plan) do
    local b=c.budget~=NULL and c.budget or nil
    same(D.check_plan(c.health,c.picked,c.now,b),c.plan)
  end
end)
t.test('telegram and log texts',function()
  for _,c in ipairs(F.telegram) do
    t.eq(D.telegram_text(c.finding,c.lang~=NULL and c.lang or nil),c.text)
    t.eq(D.log_line(c.finding),c.log)
  end
end)
t.test('slider schedule',function()
  for _,c in ipairs(F.schedule) do
    local st=D.new_state();st.last_check=c.last~=NULL and c.last or nil
    local now=c.now~=nil and c.now~=NULL and c.now or 1800000000  -- Codex 22.11 L1: cases inside the hour / over the day boundary
    t.eq(D.due(st,c.mode,now,c.hour,4),c.due)
    t.eq(nn(D.next_check(st,c.mode,now,c.hour,4)),c.next)
  end
end)
t.test('quiet hour',function() for _,c in ipairs(F.quiet) do t.eq(D.quiet_hour(c.hourly~=NULL and c.hourly or nil),c.hour) end end)
t.test('device of a tunnel without interface',function()
  for _,c in ipairs(F.device_of) do t.eq(nn(D.device_of(c.uci,c.tunnel_id,c.protocol)),c.device) end
end)
t.test('one-shot report',function() same(D.check_report(F.report.plan,F.report.results,F.report.now),F.report.report) end)

t.test('the WAN fell during the check: no A5 (Nano 06bfd8c3 X2)',function()
  local plan=F.check_plan[1].plan;local res={}
  for _,s in ipairs(plan.steps) do res[#res+1]={n=s.n,verdict=s.kind=='openvpn' and 'no_connect' or 'silent',t=1800000000+s.at} end
  local function has(rep) for _,a in ipairs(rep.active) do if a.pattern=='PROVIDER-WIDE-OUTAGE' then return true end end;return false end
  t.truthy(has(D.check_report(plan,res,1800000200)));t.truthy(not has(D.check_report(plan,res,1800000200,false)))
end)
t.test('Nano a17bf2d4 #3: WAN re-checked after every step and at the end; lost -> stop, no A5, wan_lost with its code',function()
  local plan=F.check_plan[1].plan;t.truthy(#plan.steps>=3)
  local function run(after)
    local clock=1800000000;local calls=0
    local probe=function(s) calls=calls+1;clock=clock+1;return s.kind=='openvpn' and 'no_connect' or 'silent' end
    local rep=D.check_run(plan,{now=function() return clock end,sleep=function(x) clock=clock+x end,wan_ok=function() return calls<after end},probe)
    return rep,calls
  end
  local rep,calls=run(2)
  t.eq(calls,2,'no login after the WAN fell');t.eq(rep.attempts,2)
  for _,a in ipairs(rep.active) do t.truthy(a.pattern~='PROVIDER-WIDE-OUTAGE','no A5') end
  t.eq(rep.wan_lost.code,'EXT-CHECK-WAN-LOST');t.eq(rep.wan_lost.db,'VPN-EXT-012');t.eq(rep.wan_lost.numeric,'005-016-012')
  t.eq(rep.wan_lost.ru,'WAN пропал во время проверки')
  rep,calls=run(10^6);t.eq(calls,#plan.steps);t.eq(rep.wan_lost,nil)
  t.eq(D.skip_reason(nil,false,nil),'NO-WAN');t.eq(D.CODES['NO-WAN'][1],'VPN-EXT-011');t.eq(D.CODES['EXT-CHECK-REQUEST-FAILED'][2],'005-016-010')
end)
t.test('garbage events are ignored',function()
  local st=P.new_state()
  for _,e in ipairs({1,'x',{},{kind='pass'},{kind='pass',t=-1},{kind='pass',t=true},{kind='nope',t=5},
                     {kind='pass',t=5,status={},health='x',picked=7,auth_recent=canon.object({})},
                     {kind='check_result',t=5,verdict='ok'},{kind='check_result',t=5,verdict='bogus',step={kind='wireguard',tunnel_id=1,profile='1_1'}}}) do
    P.observe(st,e)
  end
  t.eq(#P.detect(st,10),0)
end)

t.test('check run: one step at a time, OpenVPN 30 s apart, device derived',function()
  local clock=1800000000;local seen={}
  local sp={probe=function(_,tunnel,target) seen[#seen+1]=tunnel.interface..' '..target.group_id..'_'..target.profile_id;clock=clock+2;return 'auth-failed' end}
  local plan=F.check_plan[1].plan
  local uci={route_policy={r2={tunnel_id='2',via_type='openvpn',group_id='40354',client_id='0'}},network={ovpnclient3={config='40354_0'}}}
  local probe=D.probe_with(sp,{},{[1]={interface='wgclient1'},[2]={interface=NULL}},function() return uci end)
  local rep=D.check_run(plan,{now=function() return clock end,sleep=function(s) clock=clock+s end},probe)
  t.eq(rep.attempts,#plan.steps)
  t.eq(seen[#seen],'ovpnclient3 40354_'..string.match(plan.steps[#plan.steps].profile,'_(%d+)$'))
end)

-- the monitor pass with a fake runner: «∞» feeds the resident watch every pass; memory must stay flat
local function fake(files)
  local runner={log=function() end,wall=function() return 0 end}
  function runner.read_file(path) return files[path] end
  function runner.write_atomic(path,text) files[path]=text;return true end
  runner.write_ram=runner.write_atomic
  function runner.remove(path) files[path]=nil end
  return {runner=runner,runtime='/r',persist='/p'}
end

t.test('button request starts ONE child check; report collected; 1h reverts into uci',function()
  local files={['/r/ext-check.request']='1'};local mon=fake(files);local spawned={};local execs={}
  mon.runner.spawn=function(argv,secs,cb) spawned[#spawned+1]={argv,cb} end
  mon.runner.exec=function(argv) execs[#execs+1]=table.concat(argv,' ');if argv[5]=='get' then return 0,'1h\n' end;return 0,'' end
  local status={server_pick=F.check_plan[1].picked,uplink_observation={state='LINK-UP'}}
  local view=D.monitor_pass(mon,{provider_check='manual'},status,1800000000)
  t.eq(#spawned,1);t.eq(spawned[1][1][4],'/r/ext-check-job.json');t.eq(files['/r/ext-check.request'],nil);t.eq(view.running,true)
  files['/r/ext-check.request']='1'
  D.monitor_pass(mon,{provider_check='manual'},status,1800000005)
  t.eq(#spawned,1)  -- while the check runs, no second one
  local job=canon.decode(files['/r/ext-check-job.json'])
  files['/r/ext-check-report.json']=canon.encode(D.check_report(job.plan,{},1800000100))
  spawned[1][2]()
  local v=D.monitor_pass(mon,{provider_check='manual'},status,1800000110)
  t.eq(#v.checks,1);t.eq(v.checks[1].code,'EXT-CHECK-FINISHED')
  -- 1h stored 49 h ago (persisted): effective day, uci written back
  files['/p/ext-mode.json']=canon.encode(canon.object({mode='1h',mode_since=1800000000-49*3600}))
  local mon2=fake(files);mon2.runner.exec=mon.runner.exec;mon2.runner.spawn=function() end
  local v2=D.monitor_pass(mon2,{provider_check='1h'},{},1800000000)
  t.eq(v2.mode,'day')
  local set=false;for _,line in ipairs(execs) do if string.find(line,'set homensai_vpn.main.provider_check=day',1,true) then set=true end end
  t.truthy(set)
end)

t.test('bounded memory: 5000 monitor passes on «∞»',function()
  local files={};local mon=fake(files)
  local sizes={}
  for i=0,4999 do
    local now=1800000000+i*5
    local auth=canon.array({});for k=0,36,4 do auth[#auth+1]=canon.object({t=now-k,host='h'..((i+k)%97)}) end
    files['/r/server-pick-state.json']=canon.encode(canon.object({auth_recent=auth}))
    local status={server_pick=canon.decode(canon.encode(F.check_plan[1].picked)),uplink_observation=canon.object({state='LINK-UP'})}
    D.monitor_pass(mon,{provider_check='inf'},status,now)
    if i%500==499 then collectgarbage('collect');collectgarbage('collect');sizes[#sizes+1]=collectgarbage('count') end
  end
  local g=mon.ext_state.groups.provider
  t.truthy(#g.auth<=P.AUTH_MAX);t.truthy(#mon.ext_state.history<=D.HISTORY_MAX)
  local lo,hi=math.huge,0;for _,s in ipairs(sizes) do lo=math.min(lo,s);hi=math.max(hi,s) end
  t.truthy(hi<lo*1.5+256)
end)


-- a12-71: status.ext_inputs on «∞» through the monitor runner (list_dir glob, two fixed commands), at most once per EVERY s
local function inputs_fake(files,calls,mem)
  local mon=fake(files);local r=mon.runner;local clock={now=1800000000}
  r.wall=function() return clock.now end
  files['/proc/meminfo']=mem or 'MemTotal:  500000 kB\nMemFree: 1000 kB\nMemAvailable:  120000 kB\n'
  files['/proc/1/status']='Name:\tprocd\nVmRSS:\t 2000 kB\n';files['/proc/1/cmdline']='/sbin/procd'
  files['/proc/2/status']='Name:\tlua\nVmRSS:\t 9000 kB\n';files['/proc/2/cmdline']='/usr/bin/lua /usr/lib/homensai-vpn/lua/monitor.lua'
  files['/sys/class/thermal/thermal_zone0/temp']='61000\n'
  files['/proc/sys/kernel/random/boot_id']='0f1e2d3c-aaaa-bbbb-cccc-0123456789ab\n';files['/proc/uptime']='1234.56 99.0\n'
  files['/r/boot-kind.json']='{"kind":"crash"}'
  function r.list_dir(path)
    if path=='/proc' then return {'1','2','self','meminfo'} end
    if path=='/sys/class/thermal' then return {'thermal_zone0','cooling_device0'} end
    return {}
  end
  function r.command(name)
    calls[#calls+1]=name
    if name=='df_overlay' then return 'Filesystem 1K-blocks Used Available Use% Mounted on\noverlayfs:/overlay 60000 40000 20000 67% /overlay\n' end
    if name=='iwinfo_apcli' then return 'apcli0    ESSID: "up"\n          Access Point: AA:BB:CC:DD:EE:FF\n          Mode: Client  Channel: 6 (2.437 GHz)\n          Signal: -71 dBm  Link Quality: 39/70\n' end
    return nil
  end
  return mon,clock
end

t.test('ext_inputs hook: sampled once per EVERY s on «∞», boot from the product facts, dropped when the watch is off',function()
  local E=require('ext_inputs')
  local files,calls={},{};local mon,clock=inputs_fake(files,calls)
  local status={uplink_observation=canon.object({state='LINK-UP'})}
  D.monitor_pass(mon,{provider_check='inf'},status,clock.now)
  local inp=status.ext_inputs
  t.eq(inp.mem_avail_kb,120000);t.eq(inp.ours_rss_kb,9000);t.eq(inp.foreign_top,'procd');t.eq(inp.overlay_free_kb,20000)
  t.eq(inp.thermal_mc,61000);t.eq(inp.apcli.signal,-71);t.eq(inp.boot.id,'0f1e2d3c-aaaa-bbbb-cccc-0123456789ab')
  t.eq(inp.boot.t,1800000000-1234);t.eq(inp.boot.kind,'crash');t.eq(#calls,2)
  for s=1,E.EVERY-1,7 do
    clock.now=1800000000+s;local st2={};D.monitor_pass(mon,{provider_check='inf'},st2,clock.now);t.truthy(st2.ext_inputs==inp)
  end
  t.eq(#calls,2)
  clock.now=1800000000+E.EVERY;D.monitor_pass(mon,{provider_check='inf'},{},clock.now);t.eq(#calls,4)
  local off={};clock.now=clock.now+E.EVERY;D.monitor_pass(mon,{provider_check='day'},off,clock.now)
  t.truthy(off.ext_inputs==nil);t.truthy(mon.ext_state.inputs==nil);t.eq(#calls,4)
end)

t.test('ext_inputs hook: low memory with our processes small reaches E2 ROUTER-MEMORY-FOREIGN',function()
  local files,calls={},{};local mon,clock=inputs_fake(files,calls,'MemTotal: 500000 kB\nMemAvailable: 10000 kB\n')
  local found={}
  for k=0,4 do
    clock.now=1800000000+k*60
    local view=D.monitor_pass(mon,{provider_check='inf'},{uplink_observation=canon.object({state='LINK-UP'})},clock.now)
    found={};for _,f in ipairs(view.active) do found[f.pattern]=true end
  end
  t.truthy(found['ROUTER-MEMORY-FOREIGN'])
end)

t.test('bounded memory: 5000 monitor passes on «∞» with the ext_inputs hook',function()
  local files,calls={},{};local mon,clock=inputs_fake(files,calls)
  local sizes={}
  for i=0,4999 do
    clock.now=1800000000+i*13
    local status={uplink_observation=canon.object({state='LINK-UP'}),code=(i%7==0) and 'VENDOR-WORKER-BUSY' or nil}
    D.monitor_pass(mon,{provider_check='inf'},status,clock.now)
    if i%500==499 then collectgarbage('collect');collectgarbage('collect');sizes[#sizes+1]=collectgarbage('count') end
  end
  t.truthy(#calls>1500)
  for _,g in pairs(mon.ext_state.groups) do
    for _,v in pairs(g) do if type(v)=='table' and #v>0 then t.truthy(#v<=32) end end
  end
  local lo,hi=math.huge,0;for _,s in ipairs(sizes) do lo=math.min(lo,s);hi=math.max(hi,s) end
  t.truthy(hi<lo*1.5+256)
end)


t.test('Nano b018a509 X1: a failed spawn restores last_check (the scheduled check is not skipped for a whole interval)',function()
  local files={};local mon=fake(files)
  mon.runner.spawn=function() error('ENOMEM') end
  local now=1800000000
  D.monitor_pass(mon,{provider_check='day'},{},now)  -- first sight of the step
  local st=mon.ext_state
  st.last_check=now-2*86400
  local before=st.last_check
  files['/r/'..D.REQUEST]='1'
  D.monitor_pass(mon,{provider_check='day'},{},now+1)
  t.eq(st.last_check,before);t.truthy(st.running==false);t.truthy(st.pending==nil);t.eq(files['/r/'..D.REQUEST],'1')
end)

-- ---- Codex review 22.11 (CODEX-REVIEW-20261122.md): M1 / M2 (Python twin: test_ext_detect.py CodexM1RealPrecheck / CodexM2SpawnContract)
local M1_PLAN=canon.object({started=1800000000,budget=NULL,steps=canon.array({
  canon.object({n=1,kind='wireguard',tunnel_id=1,profile='1_0',host='10.0.0.1',at=0}),
  canon.object({n=2,kind='wireguard',tunnel_id=1,profile='1_1',host='10.0.0.2',at=5}),
  canon.object({n=3,kind='openvpn',tunnel_id=2,profile='40354_7',host='10.1.0.7',at=10})})})
t.test('Codex M1: the real OpenVPN pre-check adapter gives precheck_ok, never a login; no ISP accusation from it',function()
  local S=require('server_pick')
  local calls={}
  local clock=1800000000
  local io_={exec=function(argv,secs)
    calls[#calls+1]={argv[4],argv[3],argv[#argv],secs}
    if argv[4]=='ovpn_probe' then return 0,'' end
    return 12,'hvp w=12 cookie=0 reply=0 all=0 s=6'
  end}
  local probe=D.probe_with(S,io_,{[1]={interface='wgclient1',protocol='wireguard'},[2]={interface='ovpnclient2',protocol='openvpn'}})
  local rep=D.check_run(M1_PLAN,{now=function() return clock end,sleep=function(x) clock=clock+x end},probe)
  local v={};for _,r in ipairs(rep.results) do v[#v+1]=r.verdict end
  t.eq(v,{'silent','silent','precheck_ok'})
  t.eq(calls[3],{'ovpn_probe',S.OVPN_PROBE_SCRIPT,'ovpnclient2',S.OVPN_PROBE_SECONDS})
  t.eq(calls[1][2],S.PROBE_SCRIPT);t.eq(calls[1][3],'0');t.eq(calls[1][4],S.PROBE_SECONDS)
  for _,a in ipairs(rep.active) do t.truthy(a.pattern~='ISP-BLOCKS-VPN-PROTOCOLS','no ISP finding from a pre-check') end
  local control=canon.array({})
  for _,r in ipairs(rep.results) do control[#control+1]=canon.object({n=r.n,verdict=r.verdict=='precheck_ok' and 'ok' or r.verdict,t=1800000000+r.n}) end
  local seen=false;for _,a in ipairs(D.check_report(M1_PLAN,control,1800000020).active) do if a.pattern=='ISP-BLOCKS-VPN-PROTOCOLS' then seen=true end end
  t.truthy(seen,'the control: a fake «login accepted» would blame the ISP')
end)

local function m2_mon(files)
  local mon=fake(files);local logs={}
  mon.runner.log=function(l) logs[#logs+1]=l end
  return mon,logs
end
local function m2_status() return {server_pick=F.check_plan[1].picked,uplink_observation={state='LINK-UP'}} end
t.test('Codex M2: spawn unavailable (callback) -> request restored, last_check kept, code once, retry after a minute',function()
  local files={['/r/ext-check.request']='1'};local mon,logs=m2_mon(files);local n=0
  mon.runner.spawn=function(argv,secs,cb) n=n+1;cb(nil,'unavailable') end
  local now=1800000000
  local v=D.monitor_pass(mon,{provider_check='manual'},m2_status(),now)
  local st=mon.ext_state
  t.eq(n,1);t.eq(files['/r/ext-check.request'],'1');t.truthy(st.running==false);t.truthy(st.pending==nil);t.eq(st.last_check,nil)
  t.eq(v.checks[#v.checks].failed.code,'EXT-CHECK-START-FAILED');t.eq(v.checks[#v.checks].failed.db,'VPN-EXT-013');t.eq(v.checks[#v.checks].failed.kind,'unavailable')
  D.monitor_pass(mon,{provider_check='manual'},m2_status(),now+10)
  t.eq(n,1,'no retry every pass')
  local codes=0;for _,l in ipairs(logs) do if string.find(l,'VPN-EXT-013',1,true) then codes=codes+1 end end;t.eq(codes,1)
  D.monitor_pass(mon,{provider_check='manual'},m2_status(),now+D.START_RETRY)
  t.eq(n,2,'retried after START_RETRY s')
end)
for _,c in ipairs({{'timeout',nil,'timeout'},{'exit',2,'exit 2'},{'clean exit without a report',0,'no report'}}) do
  t.test('Codex M2: child '..c[1]..' -> EXT-CHECK-CHILD-FAILED, rpc stamp removed, no automatic repeat',function()
    local files={['/r/ext-check.request']='1',['/r/ext-check.last']='1800000000'};local mon,logs=m2_mon(files);local cbs={}
    mon.runner.spawn=function(argv,secs,cb) cbs[#cbs+1]=cb end
    local now=1800000000
    D.monitor_pass(mon,{provider_check='manual'},m2_status(),now)
    t.eq(#cbs,1);t.eq(files['/r/ext-check.request'],nil)
    if c[2]==nil then cbs[1](nil,'timeout') else cbs[1](c[2],nil) end
    local v=D.monitor_pass(mon,{provider_check='manual'},m2_status(),now+400)
    local rep=v.checks[#v.checks]
    t.eq(rep.code,'EXT-CHECK-CHILD-FAILED');t.eq(rep.failed.db,'VPN-EXT-014');t.eq(rep.failed.numeric,'005-016-014');t.eq(rep.failed.kind,c[3])
    t.eq(files['/r/ext-check.last'],nil,'the 10-min stamp removed: the button may retry at once')
    t.eq(mon.ext_state.last_check,now,'no automatic repeat of possible logins');t.truthy(mon.ext_state.pending==nil)
    D.monitor_pass(mon,{provider_check='manual'},m2_status(),now+410);t.eq(#cbs,1,'manual: nothing restarts by itself')
    local seen=false;for _,l in ipairs(logs) do if string.find(l,'VPN-EXT-014',1,true) then seen=true end end;t.truthy(seen)
  end)
end

t.run()
