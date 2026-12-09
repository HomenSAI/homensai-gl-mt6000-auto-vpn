-- a12-70 data-plane verdict (private/fix-a1270/A70-DETECT.ru.md). Python twin: tests/test_dataplane_verdict.py over the same
-- dataplane_verdict_cases.json (channel_model.plane_failed / leave_rule 'dataplane', probe_policy.dense_interval), plus the
-- pulse side that only Lua has (fast_detect: silent echoes, quiet kernel rx counter, the immediate full check, plane_state).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local CM=require('channel_model')
local policy=require('probe_policy')
local fast=require('fast_detect')
local probe=require('probe')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../dataplane_verdict_cases.json'))
local function plain(v) if v==NULL then return nil end;return v end

local function build(case)
  local row=canon.decode(canon.encode(CASES.row))
  if case.row~=nil then row=plain(case.row) end
  if canon.is_object(case.row_patch) then
    for key,value in pairs(case.row_patch) do row[key]=plain(value) end
  end
  local samples=canon.decode(canon.encode(CASES.samples))
  if canon.is_array(case.extra) then for _,s in ipairs(case.extra) do samples[#samples+1]=s end end
  local settings={}
  for key,value in pairs(case.settings) do settings[key]=plain(value) end
  return row,samples,canon.number(case.now or CASES.now),settings
end

t.test('shared cases: leave_rule and plane_failed as the Python twin',function()
  for _,case in ipairs(CASES.cases) do
    local row,samples,now,settings=build(case)
    local rule=CM.leave_rule(samples,CASES.source,CASES.count,now,CASES.max_age,settings,nil,nil,CASES.target,nil,row)
    t.eq(rule,plain(case.expect),case.name)
    t.eq(CM.plane_failed(row,samples,CASES.source,CASES.target,settings,now,CASES.max_age,nil,nil),plain(case.expect)=='dataplane',case.name)
  end
end)

t.test('shared cases: dense interval and quiet seconds',function()
  for _,case in ipairs(CASES.dense) do
    local settings={};for k,v in pairs(case.settings) do settings[k]=plain(v) end
    t.eq(policy.dense_interval(settings),case.expect,canon.encode(case.settings))
  end
  for _,case in ipairs(CASES.quiet) do
    local settings={};for k,v in pairs(case.settings) do settings[k]=plain(v) end
    t.eq(CM.plane_quiet(settings),case.expect,canon.encode(case.settings))
  end
end)

-- A minimal runner of the pulse: two tunnel devices, kernel counters, a raw socket that answers unless the device is down.
local function runner()
  local R={mono=1000.0,down={},rx={wgclient=10000,wgclient2=10000},tx={wgclient=20000,wgclient2=20000},trickle=0}
  function R.clock() return R.mono end
  function R.random(n) return string.rep('\7',n) end
  function R.sysfs(device,name)
    if name=='ifindex' then return device=='wgclient' and '20' or '21' end
    if name=='operstate' then return 'unknown' end
    if name=='statistics/rx_bytes' then return tostring(R.rx[device]) end
    if name=='statistics/tx_bytes' then return tostring(R.tx[device]) end
    if name=='statistics/rx_packets' then return '1' end
    if name=='statistics/tx_packets' then return '1' end
  end
  function R.beat_socket(device)
    local inbox={}
    local h={}
    function h:send(target,packet)
      R.tx[device]=R.tx[device]+52
      if not R.down[device] then
        local echo='\0\0'..probe.u16(0)..string.sub(packet,5)
        echo='\0\0'..probe.u16(probe.icmp_checksum(echo))..string.sub(echo,5)
        local a,b,c,d=string.match(target,'^(%d+)%.(%d+)%.(%d+)%.(%d+)$')
        inbox[#inbox+1]='\69\0'..probe.u16(20+#echo)..probe.u16(1)..probe.u16(0)..'\64\1'..probe.u16(0)
          ..string.char(tonumber(a),tonumber(b),tonumber(c),tonumber(d))..'\10\0\0\2'..echo
        R.rx[device]=R.rx[device]+52
      end
      return true
    end
    function h:recv() return table.remove(inbox,1) end
    function h:close() end
    return h
  end
  return R
end
local SOURCE,TARGET='wireguard:peer_7','wireguard:peer_8'
local ROWS={{id=SOURCE,device='wgclient',mark=0x1000,table='53',ifindex=20},{id=TARGET,device='wgclient2',mark=0x2000,table='54',ifindex=21}}
local function beat(p,R,traffic)
  R.mono=R.mono+1
  -- LAN traffic through the source: tx always grows; rx only while it is up (minus the stand's 80 B trickle)
  if traffic then R.tx.wgclient=R.tx.wgclient+5000;if not R.down.wgclient then R.rx.wgclient=R.rx.wgclient+15000 else R.rx.wgclient=R.rx.wgclient+R.trickle end end
  return p:tick(R.mono)
end

t.test('pulse without the option: no plane evidence, no early suspect (exactly as before)',function()
  local R=runner();local p=fast.Pulse(R)
  p:configure(true,ROWS,{source=SOURCE,target=TARGET},'OBSERVING',{stall=true,veto=true})
  for _=1,5 do beat(p,R,true) end
  R.down.wgclient=true
  t.eq(beat(p,R,true),nil,'the first silent beat sends')
  local s=beat(p,R,true)
  t.eq(s,nil,'one lost beat is not LOSSES')
  t.eq(p:public(R.mono,true).dataplane,false)
end)

t.test('pulse with the option: the first silent echo starts the full check, plane_state grows',function()
  local R=runner();R.trickle=80;local p=fast.Pulse(R)
  p:configure(true,ROWS,{source=SOURCE,target=TARGET},'OBSERVING',{stall=true,veto=true,plane=true})
  for _=1,5 do beat(p,R,true) end
  local healthy=p:plane_state(R.mono)
  t.eq(healthy.silent,0);t.eq(healthy.target_ok,true)
  R.down.wgclient=true
  t.eq(beat(p,R,true),nil,'the echo of this beat is judged at the next one')
  local suspects=beat(p,R,true)
  t.truthy(suspects and suspects[1].id==SOURCE,'a suspect at the first silent echo')
  t.eq(suspects[1].suspect_reason,fast.PLANE_REASON)
  t.eq(p:evidence(suspects[1],R.mono).cause,'echo-silent')
  local state=p:plane_state(R.mono)
  t.eq(state.silent,1);t.eq(state.id,SOURCE);t.eq(state.target,TARGET);t.eq(state.target_ok,true)
  beat(p,R,true);beat(p,R,true);beat(p,R,true)
  state=p:plane_state(R.mono)
  t.eq(state.silent,4);t.truthy(state.quiet_s>=3,'the 80 B trickle is no life: quiet '..tostring(state.quiet_s));t.eq(state.tx_sent,true)
  t.truthy(state.since<=R.mono-3,'since is the start of the run')
  local pub=p:public(R.mono,true)
  t.eq(pub.dataplane,true);t.eq(pub.channels[1].silent,4)
  -- the source answers again: the run ends at once
  R.down.wgclient=nil;beat(p,R,true);beat(p,R,true)
  t.eq(p:plane_state(R.mono).silent,0)
end)

t.test('pulse with the option: the reserve silent too gives target_ok false (WAN outage)',function()
  local R=runner();local p=fast.Pulse(R)
  p:configure(true,ROWS,{source=SOURCE,target=TARGET},'OBSERVING',{stall=true,veto=true,plane=true})
  for _=1,3 do beat(p,R,true) end
  R.down.wgclient=true;R.down.wgclient2=true
  for _=1,5 do beat(p,R,true) end
  local state=p:plane_state(R.mono)
  t.truthy(state.silent>=4);t.eq(state.target_ok,false)
end)

t.test('pulse with the option: data flowing (ICMP filtered) keeps rx loud, quiet stays 0',function()
  local R=runner();local p=fast.Pulse(R)
  p:configure(true,ROWS,{source=SOURCE,target=TARGET},'OBSERVING',{stall=true,veto=true,plane=true})
  for _=1,3 do beat(p,R,true) end
  -- echoes unanswered, but the tunnel keeps receiving the LAN's data
  local send=R.beat_socket
  R.down.wgclient=true
  for _=1,6 do R.mono=R.mono+1;R.tx.wgclient=R.tx.wgclient+5000;R.rx.wgclient=R.rx.wgclient+15000;p:tick(R.mono) end
  local state=p:plane_state(R.mono)
  t.truthy(state.silent>=5,'silent counts vetoed echoes');t.eq(state.quiet_s,0,'rx grew: no quiet')
  t.truthy(send~=nil)
end)

t.test('plane_feed: a partial sysfs read leaves no half base and no error on the next beats (Nano X4)',function()
  local R=runner();local p=fast.Pulse(R)
  p:configure(true,ROWS,{source=SOURCE,target=TARGET},'OBSERVING',{plane=true})
  local ch=p.channels[SOURCE]
  p:plane_feed(ch,1,1000,nil)
  t.eq(ch.p_rx,nil);t.eq(ch.p_tx,nil);t.eq(ch.quiet_at,nil)
  p:plane_feed(ch,2,1100,2000)
  t.eq(ch.p_rx,1100);t.eq(ch.p_tx,2000);t.eq(ch.quiet_at,2)
  p:plane_feed(ch,3,nil,2100)
  t.eq(ch.p_tx,nil)
  p:plane_feed(ch,4,1200,2200);p:plane_feed(ch,5,1210,2300)
  t.eq(ch.quiet_at,4,'the base starts again, then a small rx step is quiet')
  for _=1,3 do beat(p,R,true) end  -- the real beat path keeps working
end)

-- a12-70 A70-DETECT §10: the levers of the second step (settings, both off/unchanged by default except the preparation)
t.test('§10 plane_timeout / plane_prepare: defaults keep the old behaviour',function()
  t.eq(CM.plane_timeout({}),nil);t.eq(CM.plane_timeout({dataplane_check_timeout=2}),nil,'without the verdict option nothing')
  t.eq(CM.plane_timeout({dataplane_verdict='1'}),nil);t.eq(CM.plane_timeout({dataplane_verdict='1',dataplane_check_timeout=3}),nil,'3 = the old wait')
  t.eq(CM.plane_timeout({dataplane_verdict='1',dataplane_check_timeout=2}),2);t.eq(CM.plane_timeout({dataplane_verdict=true,dataplane_check_timeout='1'}),1)
  t.eq(CM.plane_timeout({dataplane_verdict='1',dataplane_check_timeout=0}),nil);t.eq(CM.plane_timeout({dataplane_verdict='1',dataplane_check_timeout=2.5}),nil)
  t.eq(CM.plane_prepare({}),false);t.eq(CM.plane_prepare({dataplane_prepare='1'}),false)
  t.eq(CM.plane_prepare({dataplane_verdict='1'}),true,'on by default with the verdict')
  t.eq(CM.plane_prepare({dataplane_verdict='1',dataplane_prepare='0'}),false);t.eq(CM.plane_prepare({dataplane_verdict=true,dataplane_prepare=false}),false)
end)

t.test('§10 probe.set_dense: the short wait only for the silent source device, DNS too',function()
  t.eq(probe.set_dense(false),probe.HTTP_SECONDS);t.eq(probe.wait_of('wgclient',probe.dns_seconds),3)
  t.eq(probe.set_dense(true),probe.DENSE_HTTP_SECONDS);t.eq(probe.wait_of('wgclient',probe.http_seconds),probe.DENSE_HTTP_SECONDS)
  probe.set_dense(true,2,'wgclient')
  t.eq(probe.wait_of('wgclient',probe.http_seconds),2);t.eq(probe.wait_of('wgclient',probe.dns_seconds),2)
  t.eq(probe.wait_of('wgclient2',probe.http_seconds),probe.DENSE_HTTP_SECONDS,'the reserve keeps 3 s (Nano X1)')
  t.eq(probe.wait_of('wgclient2',probe.dns_seconds),3)
  probe.set_dense(true,2,nil);t.eq(probe.wait_of('wgclient',probe.http_seconds),probe.DENSE_HTTP_SECONDS,'no device, no short wait')
  probe.set_dense(false,2,'wgclient');t.eq(probe.wait_of('wgclient',probe.http_seconds),probe.HTTP_SECONDS,'never outside a dense pass')
end)

t.test('§10 pair.plane_prepare_now / plane_prepared: one fresh diagnostic, one use, every identity checked',function()
  local pair=require('pair')
  local calls=0
  local fresh=canon.object({vendor_identity=string.rep('a',64),hash='h1',source={id='S'},target={id='T'}})
  local wall=100
  local env={backend={diagnostic=function() calls=calls+1;return {},fresh end},run={wall=function() return wall end}}
  local state={revision=7}
  local sel={vendor_identity=string.rep('a',64),hash='h1',source={id='S'},target={id='T'}}
  local row={reason='dataplane',time=99.5,since=98.0,silent=1,id='S',target='T',target_ok=true}
  pair.prepared=nil
  t.eq(pair.plane_prepare_now(env,state,sel,row,100),true);t.eq(calls,1)
  t.eq(pair.plane_prepare_now(env,state,sel,row,100.5),false,'at most once per PREPARE_EVERY');t.eq(calls,1)
  t.eq(pair.plane_prepared(env,state,sel,row,102),fresh)
  t.eq(pair.plane_prepared(env,state,sel,row,102),nil,'one use')
  -- every mismatch refuses the prepared diagnostic
  local function again(patch_state,patch_sel,patch_row,now)
    pair.prepared=nil;wall=100;pair.plane_prepare_now(env,state,sel,row,100)
    local st,se,ro={revision=state.revision},{vendor_identity=sel.vendor_identity,hash=sel.hash,source=sel.source,target=sel.target},{}
    for k,v in pairs(row) do ro[k]=v end
    for k,v in pairs(patch_state or {}) do st[k]=v end;for k,v in pairs(patch_sel or {}) do se[k]=v end;for k,v in pairs(patch_row or {}) do ro[k]=v end
    return pair.plane_prepared(env,st,se,ro,now or 101)
  end
  t.eq(again({revision=8}),nil,'another session revision');t.eq(again(nil,{hash='h2'}),nil,'another hash')
  t.eq(again(nil,{vendor_identity=string.rep('b',64)}),nil,'another identity');t.eq(again(nil,nil,{since=99.0}),nil,'another silence')
  t.eq(again(nil,nil,nil,100+CM.PLANE_PREPARE_MAX+0.1),nil,'too old');t.eq(again(),fresh)
  -- not building: the reserve silent, an old row, a long silence, a blocker
  pair.prepared=nil
  t.eq(pair.plane_prepare_now(env,state,sel,{reason='dataplane',time=99.5,since=98.0,silent=1,id='S',target='T',target_ok=false},100),false)
  t.eq(pair.plane_prepare_now(env,state,sel,{reason='dataplane',time=90,since=88.0,silent=1,id='S',target='T',target_ok=true},100),false)
  t.eq(pair.plane_prepare_now(env,state,sel,{reason='dataplane',time=99.5,since=70.0,silent=9,id='S',target='T',target_ok=true},100),false,'past the window')
  env.backend.diagnostic=function() return {'VENDOR-WORKER-BUSY'},fresh end
  t.eq(pair.plane_prepare_now(env,state,sel,row,100),false);t.eq(pair.prepared,nil)
end)

t.run()
