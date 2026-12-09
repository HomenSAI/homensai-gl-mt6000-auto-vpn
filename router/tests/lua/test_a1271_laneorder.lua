-- a12-71 laneorder (owner 23.11.2026, golden rule; stand -71d test P4, WG lane 676). Twin of tests/test_a1271_laneorder.py.
-- 1. the lane repair walks GL's own list in order (the shared cases are run by test_a1271_lanes_repair.lua); the product's re-sort of the
--    profiles file by latency does not run while the current server of a lane is dead;
-- 2. the pair lamp does not flash BLOCKED while a lane is repaired: the gap continues on the proof the gap published (gap_proof) and a lane under
--    repair (status.lanes.dispatches) or an apply in the journal lifts the bound to LANE_GAP_SECONDS;
-- 3. SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059) reaches the log once per lane episode.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local D=require('lane_dispatch')
local S=require('server_pick')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local function clone(v) return canon.decode(canon.encode(v)) end
local GAP=canon.decode(read_file(t.here..'/../verify_gap_cases.json'))
local SP=canon.decode(read_file(t.here..'/../server_pick_cases.json'))

-- ---- error 3: SERVER-DEAD-NO-ALTERNATIVE in the log once per episode ----
local function decision(lane,code,reason) return canon.object({lane_id=lane,tunnel_id=lane,action='wait',reason=reason or 'no-server',code=code==nil and D.CODE_NO_LIVE or (code or NULL)}) end
t.test('no_live_lines: one line per episode with the numeric code and the meaning',function()
  local lines,seen=D.no_live_lines(canon.array({decision(676)}),nil)
  t.eq(#lines,1)
  t.truthy(string.find(lines[1],'SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059)',1,true),lines[1])
  t.truthy(string.find(lines[1],'lane 676',1,true));t.truthy(string.find(lines[1],'no live server is left in the channel',1,true))
  local again,seen2=D.no_live_lines(canon.array({decision(676)}),seen)
  t.eq(#again,0,'no spam while the lane keeps the code');t.eq(canon.encode(seen2),canon.encode(seen))
  local gone,seen3=D.no_live_lines(canon.array({decision(676,false,'healthy')}),seen2)
  t.eq(#gone,0);t.eq(canon.encode(seen3),'{}','the episode ends when the code is gone')
  local new=D.no_live_lines(canon.array({decision(676)}),seen3)
  t.eq(#new,1,'a new episode logs again')
end)
t.test('no_live_lines: lanes are independent, other codes are not logged',function()
  local lines,seen=D.no_live_lines(canon.array({decision(676),decision(8065,nil,'no-spare'),decision(9231,'LANE-AUTO-NOT-FOUND')}),nil)
  t.eq(#lines,2);t.truthy(seen['676'] and seen['8065'] and not seen['9231'])
  t.truthy(string.find(lines[2],'holds no other server',1,true))
  local later=D.no_live_lines(canon.array({decision(676),decision(8065,nil,'no-spare'),decision(1)}),seen)
  t.eq(#later,1);t.truthy(string.find(later[1],'lane 1 ',1,true))
end)

-- ---- owner 23.11 15:40 'pair by latency, lanes by list': a lanes_auto lane follows GL list too ----
t.test('decide_all: a lanes_auto lane replaces a failed server by the next of GL list, not by its own latency advice',function()
  local data=canon.decode(read_file(t.here..'/../a1271_lanes_cases.json'))
  local function run(prefix)
    for _,c in ipairs(data.cases) do
      if string.sub(c.name,1,#prefix)==prefix then
        local dispatch=D.decide_all(c.view,c.settings,c.ctx,c.now,c.memories)
        for _,d in ipairs(dispatch.decisions) do if d.lane_id==c.expect.decision.lane_id then return d end end
      end
    end
  end
  local d=run('lanes_auto lane, failed server: the next server of GL list')
  t.eq({d.to,d.reason,d.verified},{'676_2','repair',false})
  t.eq(run('lanes_auto lane of the Stable character').to,'676_2')
  local w=run('lanes_auto lane, the measuring round is not there yet')
  t.eq({w.action,w.reason,w.execute},{'wait','measuring',false})
end)

-- ---- error 1: repair_context carries GL's list in file order ----
t.test('repair_context: the list of the tunnel in the order of the block (GL file order)',function()
  local picked=canon.object({tunnels=canon.array({canon.object({tunnel_id=676,measured_at=100,
    candidates=canon.array({canon.object({profile='10004_2061'}),canon.object({profile='10004_2057'}),canon.object({profile='10004_2056'})})})})})
  local got=D.repair_context(picked,canon.object({}),100)
  t.eq(canon.encode(got['676'].list),canon.encode(canon.array({'10004_2061','10004_2057','10004_2056'})))
end)

-- ---- error 2: the lane episode and the lane bound ----
local function status(reason,at,extra)
  local d=canon.object({lane_id=676,action='wait',reason=reason,execute=false});for k,v in pairs(extra or {}) do d[k]=v end
  return canon.object({time=at or 1000,lanes=canon.object({dispatches=canon.array({d})})})
end
t.test('lane_gap_limit: a lane under repair lifts the bound, a healthy lane / the internet / a stale or missing status do not',function()
  for _,reason in ipairs({'confirming','measuring','repair','apply-pending','no-server','vendor-busy'}) do
    t.eq(pair.lane_gap_limit(nil,1000,status(reason)),pair.LANE_GAP_SECONDS,reason)
  end
  t.eq(pair.lane_gap_limit(nil,1000,status('server',nil,{action='server',execute=true})),pair.LANE_GAP_SECONDS)
  t.eq(pair.lane_gap_limit(nil,1000,status('measuring',950)),pair.LANE_GAP_SECONDS,'a status written 50 s ago (a paused pass) still counts')
  for i,st in ipairs({status('healthy'),status('wan'),status('standard'),status('measuring',900),NULL,canon.object({}),canon.object({time=1000,lanes=NULL})}) do
    t.eq(pair.lane_gap_limit(nil,1000,st),pair.VERIFY_GAP_SECONDS,'case '..i)
  end
  t.eq(pair.lane_gap_limit(canon.object({phase='VERIFYING',time=1}),1000,status('healthy')),pair.LANE_GAP_SECONDS,'the journal still counts')
end)

-- the gap of verify_gap: the NEXT pass reads the proof the gap published
local function previous_of(age)
  local case=nil;for _,c in ipairs(GAP.cases) do if c.expect~=NULL and c.expect~=nil then case=c;break end end
  local previous=clone(GAP.base)
  if case.previous then for k,v in pairs(case.previous) do previous[k]=v end end
  if case.path then for k,v in pairs(case.path) do previous.channel_path[k]=v end end
  local roles=case.roles or canon.object({source_id=GAP.source,target_id=GAP.target})
  local checked=canon.number(previous.channel_path.checked_at)
  local gap=pair.verify_gap(previous,clone(case.blockers),checked+2,roles,pair.LANE_GAP_SECONDS)
  t.truthy(gap,'the first gap pass')
  t.eq({canon.number(gap.gap_proof.time),gap.gap_proof.role,gap.gap_proof.profile_id},{checked,gap.kernel_proof.role,gap.kernel_proof.profile_id})
  -- what T.publish stores of that gap: the channel path is confirmed only while the proof is <= 15 s old
  local stale=clone(gap)
  stale.channel_path=clone(previous.channel_path)
  stale.channel_path.confirmed=false;stale.channel_path.kernel_policy_verified=false;stale.channel_path.active_profile_id=NULL
  stale.kernel_proof=nil
  return stale,clone(case.blockers),checked+age,roles
end
t.test('verify_gap: a gap goes on past 15 s with the lane limit on its own proof and ends at the limit',function()
  local previous,blockers,now,roles=previous_of(20)
  t.eq(pair.verify_gap(previous,clone(blockers),now,roles),nil,'no lane: BLOCKED after 15 s as before')
  local got=pair.verify_gap(previous,clone(blockers),now,roles,pair.LANE_GAP_SECONDS)
  t.truthy(got);t.eq(got.verifying,true);t.eq(got.blockers,canon.array({}))
  t.eq(canon.number(got.kernel_proof.time),canon.number(previous.gap_proof.time),'the ORIGINAL proof time, never renewed')
  previous,blockers,now,roles=previous_of(61)
  t.eq(pair.verify_gap(previous,clone(blockers),now,roles,pair.LANE_GAP_SECONDS),nil,'bounded')
end)
t.test('verify_gap: a forged or foreign gap proof, a transition and a real blocker keep nothing',function()
  local previous,blockers,now,roles=previous_of(20)
  local good=previous.gap_proof
  for i,bad in ipairs({canon.object({time=good.time,role='target',profile_id=previous.source}),canon.object({time='x',role='source',profile_id=previous.source}),
    canon.object({time=good.time,role='source',profile_id='other'})}) do
    local p=clone(previous);p.gap_proof=bad
    t.eq(pair.verify_gap(p,clone(blockers),now,roles,pair.LANE_GAP_SECONDS),nil,'forged '..i)
  end
  local moved=clone(previous);moved.channel_path.transitioning=true
  t.eq(pair.verify_gap(moved,clone(blockers),now,roles,pair.LANE_GAP_SECONDS),nil)
  t.eq(pair.verify_gap(previous,canon.array({'KERNEL-POLICY-UNVERIFIED'}),now,roles,pair.LANE_GAP_SECONDS),nil)
end)

-- the real tick and T.publish with the monitor's from_kernel (the same session as test_verify_gap.lua)
local PRIMARY,RESERVE='wireguard:peer_1','openvpn:1_1'
local function session()
  local env=t.env()
  local sel=env.backend.selection
  env.deps.from_kernel=require('monitor_status').from_kernel
  local attest=env.backend.attest_policy
  env.backend.attest_policy=function(s)
    local proof=attest(s)
    if proof.verified==true then proof.profile_id=proof.role=='source' and PRIMARY or RESERVE end
    return proof
  end
  local now=env.run.wall()
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,time=canon.float(now),id=string.rep('11',16),request_source='manual'})))
  env.net={network=function() return canon.array({canon.object({['.name']='wgclient1',disabled='0'}),canon.object({['.name']='ovpnclient1',disabled='0'})}) end,
    identity=function() return string.rep('aa',32) end,configs=function() return canon.object({}) end,changed=function() return false end,
    client_down=function() return false end}
  local state=canon.object({id=string.rep('11',16),phase='RUNNING',ran=true,started=canon.float(now-1000),revision=env.revision,network_identity=string.rep('aa',32),
    interfaces=canon.object({wgclient1='wgclient',ovpnclient1='ovpnclient'}),protected=canon.object({}),owned=canon.array({}),
    before_flags=canon.object({wgclient1='0',ovpnclient1='0'}),process_bindings=sel.process_bindings,order=canon.array({'r1','r2'}),policy_hash=t.HEX64,
    policy_roles=pair.policy.proof(sel)})
  pair.save(env,state)
  sel.source.vendor_changed_at=canon.float(now-1000);sel.target.vendor_changed_at=canon.float(now-1000)
  local durable=require('durable');local log=durable.log
  durable.log=function() end
  return env,function() durable.log=log end
end
-- the monitor's samples (fresh at every pass) and, for a lane episode, the dispatch of the lane
local function samples(env,lane_reason)
  local sel=env.backend.selection;local now=env.run.wall();local rows={}
  for _,id in ipairs({PRIMARY,RESERVE}) do
    for i=0,2 do rows[#rows+1]=canon.object({id=id,time=canon.float(now-i*10),code=NULL,dns_ok=true,https_success=2,
      interface=id==PRIMARY and 'wgclient1' or 'ovpnclient1',vendor_tunnel_id=id==PRIMARY and 'wireguard:wgclient1' or 'openvpn:ovpnclient1',
      vendor_generation=id==PRIMARY and sel.source.vendor_generation or sel.target.vendor_generation}) end
  end
  local dispatches=canon.array({})
  if lane_reason then dispatches[1]=canon.object({lane_id=676,action='wait',reason=lane_reason,execute=false}) end
  env.run.fs.write_atomic(env.runtime..'/status.json',canon.encode(canon.object({time=canon.float(now),samples=canon.array(rows),profiles=canon.array({}),
    lanes=canon.object({dispatches=dispatches})})))
end
local function journal(env)
  env.run.fs.write_atomic(env.persist..'/lane-journal.json',canon.encode(canon.object({phase='VERIFYING',time=canon.float(env.run.wall()),kind='server',lane_id=676})))
end
local function tick(env,advance,blockers,lane_reason,with_journal)
  env.run.advance(advance or 2)
  env.backend.blockers=blockers or {}
  samples(env,lane_reason)
  if with_journal then journal(env) end
  t.eq(pair.tick(env,t.settings(),env.revision),true)
  return t.read(env,env.runtime..'/native-status.json')
end
local function run_ticks(env,count,lane_reason,with_journal)
  local states={}
  for i=1,count do states[i]=tick(env,2,{'VENDOR-WORKER-BUSY'},lane_reason,with_journal).state end
  return states
end
local function repeated(state,count) local out={};for i=1,count do out[i]=state end;return out end

t.test('tick: a lane apply in the journal keeps the lamp for the lane bound (60 s), then BLOCKED',function()
  local env,restore=session()
  local ok,err=pcall(function()
    local status=tick(env,0)
    t.eq({status.state,status.reason},{'OBSERVING','PAIR-WATCHING'});local proof=env.run.wall()
    t.eq(run_ticks(env,30,nil,true),repeated('OBSERVING',30),'busy for 60 s of proof age: never BLOCKED (before the fix BLOCKED from the 8th pass, at 16 s)')
    status=t.read(env,env.runtime..'/native-status.json')
    t.eq({status.verifying,canon.number(status.gap_proof.time)},{true,canon.number(proof)})
    t.eq(run_ticks(env,1,nil,true),{'BLOCKED'},'bounded by LANE_GAP_SECONDS')
    t.truthy(env.run.wall()-proof>pair.LANE_GAP_SECONDS)
  end)
  restore()
  if not ok then error(err,0) end
end)
t.test('tick: a lane under repair without an apply keeps the lamp too (stand -71d WG-1 14:34:15-29: the monitor was measuring the failed lane)',function()
  local env,restore=session()
  local ok,err=pcall(function()
    tick(env,0);local proof=env.run.wall()
    t.eq(run_ticks(env,20,'measuring',false),repeated('OBSERVING',20))
    t.eq(canon.number(t.read(env,env.runtime..'/native-status.json').gap_proof.time),canon.number(proof))
  end)
  restore()
  if not ok then error(err,0) end
end)
t.test('tick: without a lane the bound stays 15 s; a healthy lane is no episode; a real blocker is published at once during a repair',function()
  local env,restore=session()
  local ok,err=pcall(function()
    tick(env,0)
    t.eq(run_ticks(env,8,nil,false),{'OBSERVING','OBSERVING','OBSERVING','OBSERVING','OBSERVING','OBSERVING','OBSERVING','BLOCKED'},'kept for 14 s, BLOCKED at 16 s')
    t.eq(run_ticks(env,1,'healthy',false),{'BLOCKED'})
    tick(env,2)
    local status=tick(env,2,{'TERMS-NOT-ACCEPTED'},'repair',true)
    t.eq({status.state,status.blockers},{'BLOCKED',canon.array({'TERMS-NOT-ACCEPTED'})})
  end)
  restore()
  if not ok then error(err,0) end
end)

-- ---- error 1b: server_pick keeps GL's list while the current server of a lane is dead ----
local function plain(v) if v==nil or v==NULL then return nil end;return canon.is_float(v) and canon.number(v) or v end
local function world(c)
  local w={files={},writes={}}
  for k,v in pairs(c.files) do w.files[k]=v end
  w.io={runtime='/run',
    read=function(path) return w.files[path] end,
    write=function(path,text) w.files[path]=text;w.writes[path]=text;return true end,
    exec=function(argv)
      if argv[1]=='ubus' and argv[2]=='-t' and argv[3]=='3' and argv[4]=='call' and argv[6]=='status' then return 0,'{"up": true}' end
      if argv[1]=='wg' and argv[2]=='show' and argv[4]=='latest-handshakes' then return 0,'PUBDEFAULT=\t'..string.format('%d',plain(c.now)-30)..'\n' end
      if argv[1]=='uci' and argv[2]=='-q' and argv[3]=='-X' and argv[4]=='show' then
        local text=c.uci[argv[5]];if text then return 0,text end;return 1,''
      end
      if argv[1]=='ping' then
        local text=c.ping[argv[#argv]]
        return (text and string.find(text,'round-trip',1,true)) and 0 or 1,text or ''
      end
      return 0,''
    end,
    tcp=function(host,port) return plain(c.tcp[host..':'..port]) end,
    alive=function() return false end,
    wan=function() return plain(c.wan) end,
    active_mark=function() return plain(c.active_mark) end,
    log=function() end}
  return w
end
local function base_case()
  for _,c in ipairs(SP.job) do if c.name=='best not next in the file: the order is written' then return clone(c) end end
end
local PATH='/etc/vpn_profiles.d/profile4192'
local function run(c)
  local w=world(c)
  local result=S.job(w.io,c.request,plain(c.now))
  local row;for _,r in ipairs(result.tunnels) do if r.tunnel_id==4192 then row=r end end
  return w,row
end
t.test('server_pick job: list mode keeps GL list and walks it, fastest (default) re-sorts as before',function()
  local c=base_case()
  local function with(case,fields) local x=clone(case);for k,v in pairs(fields) do x.request[k]=v end;return x end
  local w,row=run(clone(c))
  t.truthy(w.writes[PATH]~=nil,'control: default fastest, a healthy current - the best one is moved next (as before)');t.eq(row.ordered,true)
  w,row=run(with(c,{server_order='list'}))
  t.eq(w.writes[PATH],nil,'list: the GL list stays as the owner has it, even with a healthy current');t.eq(row.ordered,false)
  local dead=clone(c)
  for _,port in ipairs({1231,1232,1233,1234}) do dead.tcp['185.1.1.20:'..port]=nil end  -- the current server (2020) no longer answers
  w,row=run(with(dead,{server_order='fastest'}))
  t.truthy(w.writes[PATH]~=nil,'fastest: the sort is as before also with a dead current')
  w,row=run(with(dead,{server_order='list'}))
  t.eq(w.writes[PATH],nil);t.eq(w.files[PATH],c.files[PATH])
  local function hand(order)
    local x=with(dead,{failed=canon.array({'ovpnclient2'}),pair=canon.array({'ovpnclient2'}),server_order=order})
    local w2,r2=run(x)
    local rows=canon.decode(w2.writes['/run/server-pick-change.json']).rows
    return rows['4192'].to,r2.code
  end
  local to,code=hand('fastest');t.eq({to,code},{'40354_2016','SERVER-PICK-REQUESTED'},'fastest: 2016 answers in 21 ms')
  to,code=hand('list');t.eq({to,code},{'40354_2011','SERVER-PICK-REQUESTED'},'list: 2011 follows the failed 2020 in the file (60 ms, slower)')
end)
t.test('decide_list: the live candidate after the current one, wrapping, with the exclusions of decide',function()
  local function row(p,alive,current,extra)
    local r={profile=p,alive=alive,current=current or false,latency_ms=alive and 20 or nil,endpoint_ip='10.0.0.'..string.sub(p,-1)}
    for k,v in pairs(extra or {}) do r[k]=v end
    return r
  end
  local rows={row('a1',false,true),row('a2',true,false,{latency_ms=50}),row('a3',true,false,{latency_ms=5})}
  t.eq(S.decide_list(rows).profile,'a2');t.eq(S.decide(S.rank(rows)).profile,'a3')
  rows={row('a1',true,false,{latency_ms=9}),row('a2',true,false,{latency_ms=5}),row('a3',false,true)}
  t.eq(S.decide_list(rows).profile,'a1','wraps round the end of the list')
  rows={row('a1',false,true),row('a2',true,false,{rejected=true}),row('a3',true,false,{switchable=false}),row('a4',true),row('a5',true)}
  t.eq(S.decide_list(rows).profile,'a4','rejected and not switchable are passed over')
  rows={row('a1',false,true),row('a2',true,false,{same_host=true}),row('a3',true)}
  t.eq(S.decide_list(rows).profile,'a3','a same_host row only as the last reserve')
  t.eq(S.decide_list({row('a1',false,true),row('a2',true,false,{same_host=true})}).profile,'a2')
  t.eq(S.decide_list({row('a1',false,true),row('a2',false)}),nil)
  rows={row('a1',false,true),row('a2',true),row('a3',true)}
  t.eq(S.decide_list(rows,{S.host_of(rows[2])}).profile,'a3','a host of a failed channel is passed over while another exists')
end)
t.test('server_order readers: anything but list is fastest (the default)',function()
  t.eq({S.order_name(nil),S.order_name('list'),S.order_name('LIST'),S.order_name(true)},{'fastest','list','fastest','fastest'})
  t.eq({D.server_order({}),D.server_order(nil),D.server_order({server_order='x'}),D.server_order({server_order='list'})},{'fastest','fastest','fastest','list'})
  local data=canon.decode(read_file(t.here..'/../a1271_lanes_cases.json'))
  local function find(prefix) for _,c in ipairs(data.cases) do if string.sub(c.name,1,#prefix)==prefix then return c end end end
  local function decide(prefix)
    local c=find(prefix)
    local dispatch=D.decide_all(c.view,c.settings,c.ctx,c.now,c.memories)
    for _,d in ipairs(dispatch.decisions) do if d.lane_id==c.expect.decision.lane_id then return d end end
  end
  t.eq(decide('server_order fastest (default): the failed No.1').to,'676_3')
  t.eq(decide('GL list order: the failed No.1').to,'676_2')
  local own=decide('server_order fastest (default), a lanes_auto lane');t.eq({own.reason,own.to},{'server','676_3'})
end)

t.run()
