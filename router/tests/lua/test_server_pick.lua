-- server_pick.lua: the best server inside a channel (2.1.0). The cases are shared with tests/test_server_pick.py
-- (tests/server_pick_cases.json): Lua and Python read, rank, order, plan and publish the same.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local S=require('server_pick')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../server_pick_cases.json'))
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end

-- Lua value (plain tables, nil) against the decoded Python value (canon tables, null)
local function same(a,e,path)
  path=path or '$'
  if e==NULL then if a~=nil and a~=NULL then error(path..': expected null, got '..t.show(a),0) end;return end
  if type(e)=='number' or canon.is_float(e) then
    if type(a)=='boolean' or canon.number(a)~=canon.number(e) then error(path..': expected '..tostring(canon.number(e))..', got '..t.show(a),0) end
    return
  end
  if type(e)~='table' then if a~=e then error(path..': expected '..t.show(e)..', got '..t.show(a),0) end;return end
  if type(a)~='table' or a==NULL then error(path..': expected a table, got '..t.show(a),0) end
  if canon.is_array(e) then
    if #a~=#e then error(path..': length '..#a..' ~= '..#e,0) end
    for i=1,#e do same(a[i],e[i],path..'['..i..']') end
    return
  end
  for k,v in pairs(e) do same(a[k],v,path..'.'..k) end
  for k,v in pairs(a) do if e[k]==nil and v~=NULL then error(path..': unexpected key '..tostring(k),0) end end
end

local function uci_of(text) return S.parse_uci(text) end

t.test('uci_values',function() for _,c in ipairs(CASES.uci_values) do same(S.uci_values(c.raw),c.expect,c.raw) end end)
t.test('parse_profiles',function() for _,c in ipairs(CASES.parse_profiles) do same(S.parse_profiles(plain(c.text)),c.expect) end end)
t.test('tunnels',function() for _,c in ipairs(CASES.tunnels) do same(S.tunnels(uci_of(c.uci)),c.expect) end end)
t.test('candidates',function()
  for _,c in ipairs(CASES.candidates) do
    local tunnel={};for k,v in pairs(c.tunnel) do tunnel[k]=plain(v) end
    same(S.candidates(tunnel,c.profiles,uci_of(c.uci)),c.expect)
  end
end)
t.test('endpoints',function() for i,c in ipairs(CASES.endpoints) do same(S.endpoints(c.protocol,c.section),c.expect,'endpoints '..i) end end)
t.test('pick_uplink',function() for i,c in ipairs(CASES.pick_uplink) do same(S.pick_uplink(plain(c.rows)),c.expect,'uplink '..i) end end)
t.test('parse_ping',function() for i,c in ipairs(CASES.parse_ping) do same(S.parse_ping(plain(c.text)),c.expect,'ping '..i) end end)
t.test('handshake_fresh (CR-10)',function()
  for _,c in ipairs(CASES.handshake_fresh) do t.eq(S.handshake_fresh(plain(c.text),canon.number(c.now)),c.expect,c.name) end
end)
t.test('a12-65 P3: handshake_after (shared cases)',function()
  for _,c in ipairs(CASES.handshake_after) do t.eq(S.handshake_after(plain(c.text),plain(c.since)),c.expect,c.name) end
end)
t.test('a12-65: reject / rejected / exhausted (shared cases)',function()
  local files={}
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,text) files[p]=text;return true end}
  for i,c in ipairs(CASES.reject) do
    local state=canon.decode(files['/run/'..S.STATE] or '{}')
    local a={};for j,x in ipairs(c.args) do a[j]=plain(x) end
    local got
    if c.op=='reject' then got=S.reject(io_,a[1],a[2],a[3]) elseif c.op=='rejected' then got=S.rejected(state,a[1],a[2]) else got=S.exhausted(state,a[1],a[2]) end
    same(got,c.expect,'reject step '..i)
  end
  t.eq(S.record(io_,5841,5000),true)
  local state=canon.decode(files['/run/'..S.STATE])
  t.truthy(state.rejected~=nil,'record keeps the rejected memory')
end)
t.test('rank and decide',function()
  for i,c in ipairs(CASES.rank_decide) do
    local rows={}
    for j,r in ipairs(c.rows) do rows[j]={profile=r.profile,current=r.current,alive=plain(r.alive),latency_ms=plain(r.latency_ms),switchable=plain(r.switchable),
      endpoint_ip=plain(r.endpoint_ip),rejected=plain(r.rejected),same_host=plain(r.same_host)} end  -- a12-65: another host first, rejected never
    local ranked=S.rank(rows);local names={}
    for j,r in ipairs(ranked) do names[j]=r.profile end
    same(names,c.expect_rank,'rank '..i)
    local target=S.decide(ranked)
    same(target and target.profile or nil,c.expect_target,'decide '..i)
  end
end)
t.test('plan_profiles_order',function()
  for i,c in ipairs(CASES.plan_order) do
    local ranked={};for j,r in ipairs(c.ranked) do ranked[j]={profile=r.profile,alive=plain(r.alive)} end
    t.eq(S.plan_profiles_order(c.text,plain(c.current),ranked),c.expect,'order '..i)
  end
end)
t.test('switch_plan',function()
  for i,c in ipairs(CASES.switch_plan) do
    local tunnel={};for k,v in pairs(c.tunnel) do tunnel[k]=plain(v) end
    local p=S.switch_plan(tunnel,c.target,c.enabled,c.auto_on,c.carrying,c.busy,c.left,c.fail==true)
    same(p,c.expect,'plan '..i)
  end
end)
t.test('execute is gated by the owner switch',function()
  local ran=0
  local io_={exec=function() ran=ran+1;return 0,'' end}
  local plan=S.switch_plan({section='cfg1',protocol='wireguard',interface='wgclient1'},{group_id='1',profile_id='2'},true,true,false,false,4)
  t.eq(S.execute(plan,io_,false),'SERVER-PICK-OFF');t.eq(S.execute(plan,io_,'1'),'SERVER-PICK-OFF');t.eq(ran,0)
  t.eq(S.execute(plan,io_,true),'SERVER-PICKED');t.eq(ran,10,'WireGuard: update_provider_config as in tunnel-switch.sh')
  io_.exec=function(argv) if argv[3]=='-q' or argv[2]=='-q' then return 1,'' end;return 0,'' end
  t.eq(S.execute(plan,io_,true),'SERVER-PICKED','an absent option to delete is not a failure')
  io_.exec=function() error('boom') end
  t.eq(S.execute(plan,io_,true),'SERVER-PICK-FAILED')
end)
t.test('switchable (shared cases)',function()
  for _,c in ipairs(CASES.switchable) do t.eq(S.switchable(c.protocol,plain(c.section),uci_of(c.uci)),c.expect,c.name) end
end)
t.test('run_plan tells what a failed change touched',function()
  local plan=S.switch_plan({section='cfg1',protocol='wireguard',interface='wgclient1'},{group_id='1',profile_id='2'},true,true,false,false,4)
  local function outcome(pred,raises)
    local r=S.run_plan(plan,{exec=function(argv) if pred(argv) then if raises then error('sys: unsafe command argument',0) end;return 1,'' end;return 0,'' end},true)
    return {r.code,r.changed,r.committed,r.touched}
  end
  t.eq(outcome(function(a) return a[1]=='uci' and a[2]=='set' end),{'SERVER-PICK-FAILED',false,false,false},'the first uci set: nothing written')
  t.eq(outcome(function(a) return a[1]=='uci' and a[2]=='commit' and a[3]=='route_policy' end),{'SERVER-PICK-FAILED',true,false,false})
  t.eq(outcome(function(a) return a[1]=='sh' end,true),{'SERVER-PICK-FAILED',true,true,false},'MT3000 23:36: provider step raised')
  t.eq(outcome(function(a) return a[1]=='sh' end),{'SERVER-PICK-FAILED',true,true,false})
  t.eq(outcome(function(a) return a[1]=='ifdown' end),{'SERVER-PICK-FAILED',true,true,true})
  t.eq(outcome(function() return false end),{'SERVER-PICKED',true,true,true})
  t.eq(S.run_plan(plan,{exec=function() return 0,'' end},false).code,'SERVER-PICK-OFF')
  t.eq(S.rollback_note(true,{touched=true},{}),'rolled back')
  t.eq(S.rollback_note(false,{touched=false},{committed=true,rebound=true}),'rolled back (the tunnel was not restarted)')
  t.eq(S.rollback_note(false,{touched=true},{committed=true,rebound=true}),'rollback failed')
  t.eq(S.rollback_note(false,{touched=false},{committed=false,rebound=true}),'rollback failed')
  t.eq(S.rollback_note(false,{touched=false},{committed=true,rebound=false}),'rollback failed')
end)
t.test('every step of a WireGuard plan passes the real sys.exec; the provider step sends GL JSON (MT3000 02.11.2026 23:36)',function()
  local sys=require('sys')
  local plan=S.switch_plan({section='cfg0123ab',protocol='wireguard',interface='wgclient1'},{group_id='10004',profile_id='2000'},true,true,false,false,4)
  for _,argv in ipairs(plan.steps) do
    local line={'true'};for _,a in ipairs(argv) do line[#line+1]=a end
    local ok,rc=pcall(sys.exec,line,{timeout=5})
    t.truthy(ok,'sys.exec refused '..argv[1]..': '..tostring(rc));t.eq(rc,0,argv[1])
  end
  -- uci and ubus as shell functions in front of the script (the CI sandbox mounts its temp directories noexec)
  local fake='uci(){ case "$3" in wireguard.group_10004.group_name) echo NordVPN;; wireguard.group_7.group_name) echo Hideme;; esac; };'
    ..'ubus(){ printf "%s|%s|%s\\n" "$2" "$3" "$4"; };'  -- one line: sys.exec refuses a newline in an argument
  local function run(g,p,i)
    return sys.exec({'sh','-c',fake..S.PROVIDER_SCRIPT,'update_provider_config',g,p,i},{timeout=10})
  end
  local rc,out=run('10004','2000','wgclient1')
  t.eq(rc,0);t.eq(out,'gl-session|call|{"module":"wg_client","func":"update_provider_config","params":{"group_id":10004,"peer_id":2000,"update_all":false}}\n')
  rc,out=run('7','12','wgclient2')
  t.eq(out,'gl-session|call|{"module":"wg_client","func":"update_provider_config","params":{"group_id":7,"peer_id":12,"instance":"wgclient2","update_all":false}}\n')
  rc,out=run('8','1','wgclient1');t.eq({rc,out},{0,''},'another provider: nothing, exit 0')
  -- W5 (MT3000 19.11.2026): two WireGuard rules in one NordVPN group: GL's call (no instance) rewrote the pair's tunnel
  local fake2=[=[uci(){ case "$2 $3" in "-q show") ;; esac; case "$3" in route_policy) for x in $RP; do printf "route_policy.%s.group_id=\047%s\047\n" "${x%%:*}" "${x##*:}"; done;; route_policy.ov*.via_type) echo openvpn;; route_policy.*.via_type) echo wireguard;; wireguard.group_10004.group_name) echo NordVPN;; wireguard.group_7.group_name) echo Hideme;; esac; };ubus(){ printf "%s|%s|%s\n" "$2" "$3" "$4"; };]=]
  local function run2(g,p,i,rp)
    return sys.exec({'sh','-c','RP="'..rp..'";'..fake2..S.PROVIDER_SCRIPT,'update_provider_config',g,p,i},{timeout=10})
  end
  local rc2,out2=run2('10004','2009','wgclient2','cfg0392bd:10004 cfg1:10004');t.eq({rc2,out2},{0,''},'two WireGuard rules in the group: the call is skipped')
  rc2,out2=run2('10004','2009','wgclient2','cfg0392bd:10004 cfg1:10004 cfg2:7');t.eq({rc2,out2},{0,''})
  rc2,out2=run2('10004','2009','wgclient2','cfg0392bd:10004 cfg2:7 ovcfg3:10004')
  t.eq(out2,'gl-session|call|{"module":"wg_client","func":"update_provider_config","params":{"group_id":10004,"peer_id":2009,"update_all":false}}\n','one WireGuard rule: the call is made')
  rc2,out2=run2('7','12','wgclient2','cfg0392bd:7 cfg1:7 cfg9:7')
  t.eq(out2,'gl-session|call|{"module":"wg_client","func":"update_provider_config","params":{"group_id":7,"peer_id":12,"instance":"wgclient2","update_all":false}}\n','an instance provider keeps its call')
end)
t.test('due',function() for i,c in ipairs(CASES.due) do t.eq(S.due(plain(c.last),c.previous,c.failed,c.clock),c.expect,'due '..i) end end)
t.test('carrying_retry',function() for i,c in ipairs(CASES.carrying_retry) do t.eq(S.carrying_retry(plain(c.picked),c.previous,c.retried,plain(c.last),c.clock),c.expect,'carrying_retry '..i) end for i,c in ipairs(CASES.carrying_again) do t.eq(S.carrying_retry(plain(c.picked),c.previous,c.retried,plain(c.last),c.clock),c.expect,'carrying_again '..i) end end)
t.test('failed_interfaces',function() for _,c in ipairs(CASES.failed_interfaces) do same(S.failed_interfaces(c.profiles),c.expect) end for _,c in ipairs(CASES.failed_interfaces_model) do same(S.failed_interfaces(c.profiles),c.expect) end end)
t.test('project',function()
  for i,c in ipairs(CASES.project) do
    local got=S.project(c.value)
    if c.expect==NULL then t.eq(got,nil,'project '..i) else t.eq(canon.encode(got),canon.encode(c.expect),'project '..i) end
  end
end)
t.test('events',function() for i,c in ipairs(CASES.events) do t.eq(canon.encode(S.events(c.result,c.seen)),canon.encode(c.expect),'events '..i) end end)

t.test('stage 2: request_valid, claim, gate (shared cases)',function()
  for _,c in ipairs(CASES.request_valid) do t.eq(S.request_valid(plain(c.row),plain(c.now)),c.expect,c.name) end
  for _,c in ipairs(CASES.claim) do
    local ran=canon.array({})
    local io_={exec=function(argv) local a=canon.array({});for i,x in ipairs(argv) do a[i]=x end;ran[#ran+1]=a;return c.rc,c.uci end}
    local got=S.claim(io_,c.row,100100)
    same(got,c.expect,c.name);t.eq(canon.encode(ran),canon.encode(c.exec),c.name)
  end
  for _,c in ipairs(CASES.gate) do
    local ctx={};for k,v in pairs(c.ctx) do ctx[k]=plain(v) end
    t.eq(S.gate(ctx),plain(c.expect),c.name)
  end
  for _,c in ipairs(CASES.defer_reason) do  -- a12-65 P1/P2
    local ctx={};for k,v in pairs(c.ctx) do ctx[k]=plain(v) end
    t.eq(S.gate(ctx),plain(c.gate),c.name);t.eq(S.role_of(ctx),plain(c.role),c.name)
    t.eq(plain(c.gate)==S.DEFERRED and S.defer_reason(ctx) or nil,plain(c.reason),c.name)
  end
  t.eq(S.profile_id('openvpn','40354','2016'),'openvpn:40354_2016');t.eq(S.profile_id('wireguard','10004','2000'),'wireguard:peer_2000')
  t.eq(S.profile_id('openvpn','x','1'),nil)
end)
t.test('stage 2: rebind (shared cases)',function()
  for _,c in ipairs(CASES.rebind) do
    local ok,state,journal=pcall(S.rebind,c.state,c.journal,c.order,plain(c.hash),plain(c.target_id),plain(c.role))
    if c.expect.error then t.eq(ok,false,c.name);t.eq(state,c.expect.error,c.name)
    else
      t.truthy(ok,c.name..': '..tostring(state))
      t.eq(canon.encode(state),canon.encode(c.expect.state),c.name)
      t.eq(canon.encode(journal==nil and NULL or journal),canon.encode(c.expect.journal),c.name)
    end
  end
end)
t.test('stage 2: the job never executes a switch',function()
  for _,c in ipairs(CASES.job) do
    for _,argv in ipairs(c.expect.exec) do t.truthy(argv[1]~='ifdown' and argv[1]~='ifup' and not (argv[1]=='uci' and argv[2]=='set'),c.name) end
    t.eq(c.expect.writes['/run/'..S.STATE],nil,c.name)
  end
end)
t.test('stage 2: record and event once',function()
  local files,logs={},{}
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,text) files[p]=text;return true end,log=function(l) logs[#logs+1]=l end}
  t.eq(S.record(io_,4192,1000),true);t.eq(S.record(io_,4192,1100,canon.object({time=1100,from='1_1',to='1_2'}),false),true)
  local state=canon.decode(files['/run/'..S.STATE])
  t.eq(state.changes,canon.object({['4192']=canon.array({1000})}));t.eq(state.last['4192'].to,'1_2')
  local tunnel={tunnel_id=4192,protocol='openvpn'}
  t.eq(S.event(io_,S.LIMIT,tunnel,1200,nil,999),true);t.eq(S.event(io_,S.LIMIT,tunnel,1210,nil,999),false,'the same refusal once')
  t.eq(S.event(io_,S.FAILED,tunnel,1220,canon.object({from='1_1',to='1_2',from_ms=48,to_ms=NULL}),999,'rolled back'),true)
  t.eq(canon.encode(S.events(canon.decode(files['/run/'..S.EVENT]),1210)),canon.encode(canon.array({canon.object({time=1220,code=S.FAILED,tunnel_id=4192})})))
  t.eq(logs[#logs],'SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn): 1_1 -> 1_2, 48 -> ? ms; rolled back')
  t.eq(#logs,2)
end)

local function world(c)
  local w={files={},writes={},exec=canon.array({}),logs={}}
  for k,v in pairs(c.files) do w.files[k]=v end
  local fail={};for _,p in ipairs(c.write_fail or {}) do fail[p]=true end
  local alive={};for _,p in ipairs(c.alive or {}) do alive[p]=true end
  w.io={runtime='/run',
    read=function(path) return w.files[path] end,
    write=function(path,text) if fail[path] then return false end;w.files[path]=text;w.writes[path]=text;return true end,
    exec=function(argv,seconds)
      if argv[1]=='ubus' and argv[2]=='-t' and argv[3]=='3' and argv[4]=='call' and argv[6]=='status' then  -- a12-62: the OpenVPN interface state (not logged)
        local down=false;for _,x in ipairs(c.down or {}) do if argv[5]=='network.interface.'..x then down=true end end
        return 0,down and '{"up": false}' or '{"up": true}'
      end
      if argv[1]=='wg' and argv[2]=='show' and argv[4]=='latest-handshakes' and not (c.wg and c.wg[argv[3]]) then
        return 0,'PUBDEFAULT=\t'..string.format('%d',plain(c.now)-30)..'\n'  -- a12-62: a fresh handshake unless the case says otherwise (not logged)
      end
      local copy=canon.array({});for i,a in ipairs(argv) do copy[i]=a end;w.exec[#w.exec+1]=copy
      if argv[1]=='uci' and argv[2]=='-q' and argv[3]=='-X' and argv[4]=='show' then
        local text=c.uci[argv[5]];if text then return 0,text end;return 1,''
      end
      if argv[1]=='ping' then
        local text=c.ping[argv[#argv]]
        return (text and string.find(text,'round-trip',1,true)) and 0 or 1,text or ''
      end
      if argv[1]=='wg' and argv[2]=='show' and c.wg and c.wg[argv[3]] then return 0,c.wg[argv[3]] end
      return plain((c.rc or {})[table.concat(argv,' ')]) or 0,''
    end,
    tcp=function(host,port,timeout,device)
      w.exec[#w.exec+1]=canon.array({'tcp',host,tostring(port),device or ''})
      return plain(c.tcp[host..':'..port])
    end,
    alive=function(pid) return alive[pid]==true end,
    wan=function() return plain(c.wan) end,
    active_mark=function() return plain(c.active_mark) end,
    active_marks=c.active_marks and function() return plain(c.active_marks) end or nil,  -- a12-60
    clock=c.clock and function() return plain(c.clock) end or nil,  -- a12-70: the monotonic clock of the tx/rx signal
    log=function(line) w.logs[#w.logs+1]=line end}
  return w
end

for _,c in ipairs(CASES.job) do
  t.test('job: '..c.name,function()
    local w=world(c)
    local result=S.job(w.io,c.request,plain(c.now))
    t.eq(canon.encode(result),canon.encode(c.expect.result),'result')
    local writes=canon.object();for k,v in pairs(w.writes) do writes[k]=v end
    t.eq(canon.encode(writes),canon.encode(c.expect.writes),'writes')
    t.eq(canon.encode(w.exec),canon.encode(c.expect.exec),'commands')
    same(w.logs,c.expect.logs,'logs')
  end)
end

t.test('the published file is the projection input of both monitors',function()
  local c=CASES.job[3]
  local w=world(c)
  S.job(w.io,c.request,plain(c.now))
  local projected=S.project(canon.decode(w.files['/run/server-pick.json']))
  local expect=canon.decode(canon.encode(c.expect.result));expect.round=nil  -- the job's round counter is not status
  t.eq(canon.encode(projected),canon.encode(expect))
end)

t.test('probe_window rotates and keeps the current (shared cases, R3-07)',function()
  for _,c in ipairs(CASES.probe_window) do
    local rows={}
    for i=1,c.n do rows[i]={profile='1_'..i,current=(plain(c.current)==i)} end
    local w=S.probe_window(rows,c.round)
    local got={};for i=1,c.n do if w[i] then got[#got+1]=i end end
    same(got,c.expect,c.name)
  end
  local rows={};for i=1,32 do rows[i]={profile='1_'..i,current=(i==20)} end
  local seen={}
  for r=0,2 do
    local w,count=S.probe_window(rows,r),0
    for i=1,32 do if w[i] then count=count+1;seen[i]=true end end
    t.eq(count,S.MAX_MEASURED,'round '..r);t.eq(w[20],true,'the current (20th) is measured in round '..r)
  end
  local all=0;for _ in pairs(seen) do all=all+1 end
  t.eq(all,32,'32 candidates are all measured within three rounds')
  t.eq(canon.encode(S.probe_window(rows,31)),canon.encode(S.probe_window(rows,0)),'the window is periodic (31 others, steps of 11)')
  t.eq(S.next_round(nil),0);t.eq(S.next_round(canon.object({})),0);t.eq(S.next_round(canon.object({round=5})),6)
  t.eq(S.next_round(canon.object({round=S.ROUND_MAX-1})),S.ROUND_MAX);t.eq(S.next_round(canon.object({round=S.ROUND_MAX})),0)
  t.eq(S.next_round(canon.object({round=true})),0);t.eq(S.next_round(canon.object({round=-1})),0)
  t.eq(S.next_round(canon.decode('{"round":1.5}')),0)
end)

t.test('three rounds find the thirteenth candidate (shared cases, R3-07)',function()
  local wd=CASES.rounds.world
  for _,c in ipairs(CASES.rounds.cases) do
    local w=world(wd)
    local req=canon.object({enabled=true,auto_on=true,failed=wd.request.failed,model=c.model})
    local bests={}
    for k=0,2 do
      local before=#w.exec
      local res=S.job(w.io,req,plain(wd.now)+k*S.MEASURE_EVERY)
      local row=res.tunnels[1]
      local probed,have={},{}
      for i=before+1,#w.exec do
        local x=w.exec[i]
        if x[1]=='tcp' and not have[x[2]] then have[x[2]]=true;probed[#probed+1]=x[2] end
      end
      same({round=res.round,probed=probed,best=plain(row.best),code=plain(row.code)},c.expect[k+1],c.name..' round '..k)
      t.eq(have['10.0.0.14'],true,c.name..': the current is probed in round '..k)
      t.eq(#probed<=S.MAX_MEASURED,true,c.name..': bounded')
      bests[k+1]=plain(row.best)
    end
    same(bests,{'1_14','1_13','1_13'},c.name)
  end
end)

t.test('log_line names a server of the published block by the standard line (owner 12.11.2026)',function()
  local owner={profile='40354_2034',endpoint='de-fra.prod.surfshark.com',endpoint_ip='185.12.34.56',endpoint_more=0,country='de',city='fra',place='host'}
  local other={profile='40354_2020',endpoint='nl1.example.net',endpoint_ip='185.12.34.57',endpoint_more=0,country='nl',city=canon.null,place='provider'}
  local change={from='40354_2034',to='40354_2020',from_location='Frankfurt',to_location='Amsterdam',from_ms=31,to_ms=24}
  local tunnel={tunnel_id=4192,protocol='openvpn'}
  local line=S.log_line(S.REQUESTED,tunnel,change,canon.array({canon.object(owner),canon.object(other)}))
  t.eq(line,S.REQUESTED..': '..S.TEXT[S.REQUESTED]..' (tunnel 4192 openvpn): OpenVPN · Germany, Frankfurt · 185.12.34.56 (40354_2034) -> OpenVPN · Netherlands · 185.12.34.57 (40354_2020), 31 -> 24 ms')
  t.eq(S.log_line(S.REQUESTED,tunnel,change,nil),S.REQUESTED..': '..S.TEXT[S.REQUESTED]..' (tunnel 4192 openvpn): Frankfurt -> Amsterdam, 31 -> 24 ms','no block: as before')
  -- event() reads the published block of its tunnel
  local files={['/run/server-pick.json']=canon.encode(canon.object({tunnels=canon.array({canon.object({tunnel_id=4192,candidates=canon.array({canon.object(owner),canon.object(other)})})})}))}
  local logs={}
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,v) files[p]=v;return true end,log=function(l) logs[#logs+1]=l end}
  S.event(io_,S.REQUESTED,tunnel,1000,change,nil,nil)
  t.eq(logs[1],line,'event: the same line')
end)

-- a12-60 (MT3000 19.11.2026): with lanes the first jump of ROUTE_POLICY is a lane's, not the all-traffic channel's
local kernel=require('kernel')
local MANGLE=table.concat({'*mangle',':PREROUTING ACCEPT [0:0]',':ROUTE_POLICY - [0:0]',':TUNNEL7000_ROUTE_POLICY - [0:0]',':TUNNEL5841_ROUTE_POLICY - [0:0]','-A ROUTE_POLICY -m set --match-set lane dst -j TUNNEL7000_ROUTE_POLICY','-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY','-A TUNNEL7000_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x3000/0xf000','-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j MARK --set-xmark 0x1000/0xf000','COMMIT',''},'\n')
t.test('jump_marks follow the kernel order; active_of takes the first jump of an everything-rule',function()
  t.eq(S.jump_marks((kernel.parse_mangle(kernel.snapshot(MANGLE))),kernel.fields),{0x3000,0x1000})
  t.eq(S.jump_marks({},kernel.fields),nil)
  local uci=S.parse_uci(CASES.job[3].uci.route_policy)
  local io={active_marks=function() return {0x3000,0x1000,0xb000} end,active_mark=function() return 0x3000 end}
  t.eq(S.active_of(io,uci,{}),0x1000,'the lane jump is skipped')
  io.active_marks=function() return {0x3000} end;t.eq(S.active_of(io,uci,{}),nil,'no everything-rule jump: unknown')
  io.active_marks=function() return nil end;t.eq(S.active_of(io,uci,{}),nil)
  t.eq(S.active_of({active_mark=function() return 0x3000 end},uci,{}),0x3000,'an old io: the single mark as before')
end)

t.test('a12-69: the log note of a timed out OpenVPN change (server_pick.py test_timed_out_change_notes)',function()
  t.eq(S.ovpn_change_note(true),'; the tunnel connected, but DNS/HTTPS did not pass through it within 60 s')
  t.eq(S.ovpn_change_note(false),'; the tunnel did not connect within 60 s')
  t.eq(S.ovpn_change_note(nil),'')
  t.eq(S.health_note({code='CHECK-001',dns_ok=false,https=1}),'; last check CHECK-001, DNS failed, HTTPS 1')
  t.eq(S.health_note({dns_ok=true,https=3}),'; last check no code, DNS ok, HTTPS 3')
  t.eq(S.health_note(nil),'');t.eq(S.health_note('x'),'')
  t.eq(S.health_note({code='A\nB',https=true}),'; last check no code, DNS failed, HTTPS 0')
  t.eq(S.health_note({code='\195\164',https=12}),'; last check no code, DNS failed, HTTPS 0')
  -- the probe script opens no session (a12-69) and is the Python bytes (test_server_pick.py checks the equality)
  t.eq(string.find(S.OVPN_PROBE_SCRIPT,'openvpn ',1,true),nil);t.eq(S.OVPN_PROBE_SECONDS,10)
  -- reject_hosts: a sibling profile on a rejected host is rejected, the current row never
  local rows={{profile='1_1',current=true,endpoints={{host='h1'}}},{profile='1_2',rejected=true,endpoints={{host='h2'}}},
    {profile='1_3',endpoints={{host='h2'},{host='h9'}}},{profile='1_4',endpoints={{host='h3'}}},{profile='1_5',rejected=true,current=false,endpoint_ip='h1'}}
  t.eq(S.reject_hosts(rows),1);t.eq(rows[3].rejected,true);t.eq(rows[4].rejected,nil);t.eq(rows[1].rejected,nil)
end)

t.run()
