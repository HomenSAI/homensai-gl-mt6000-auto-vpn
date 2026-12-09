-- Lanes step 3b part 2: the lane apply INSIDE the pair supervisor's control lock with the pair session re-bound
-- (pair.lane_start / lane_restore / lane_resume / lane_resume_boot). Python twin: tests/test_pair_lanes.py (the same
-- world: the fixture rules of tools/formal/lanes_apply_check.py, the real section ids and policy hash of identity.lua,
-- the real session checks state_order_matches / changed / network identity, a crash and a power cut at every step).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local A=require('lane_apply')
local P=pair.policy
local NULL=canon.null
local L=dofile(t.here..'/lanes_world.lua')(t)
local world,sections=L.world,L.sections
local function copy(v) return canon.decode(canon.encode(v)) end

local ON=canon.object({lanes='1',lanes_auto='6010'})

t.test('protocol jump and return re-bind the session (rest and a finished journal)',function()
  for _,journal in ipairs({'none','rolled-back'}) do
    local env,W,state=world({journal=journal})
    W.hand_off('protocol')
    t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
    t.eq(W.record().phase,'DONE');t.eq(W.record().carrying_after,2)
    local names={};for i,r in ipairs(W.R.committed) do names[r[1]]=i end
    t.eq(names.lane1_ov+1,names.lane1_wg,'protocol 2 right before protocol 1')
    W.pair_sees_nothing(state,journal);t.eq(W.checked,{'openvpn:1_201'})
  end
  local env,W,state=world({start='jumped',journal='rolled-back'})
  W.hand_off('return')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  t.eq(W.record().phase,'DONE');t.eq(W.record().carrying_after,1)
  W.pair_sees_nothing(state,'return')
end)

t.test('server move re-binds order, network and wireguard',function()
  local env,W,state=world({journal='rolled-back'})
  W.hand_off('server')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  t.eq(W.record().phase,'DONE');t.eq(W.R.net.wgclient2.config,'peer_999');t.eq(W.wireguard,'wg-999')
  W.pair_sees_nothing(state,'server');t.eq(W.checked,{'wireguard:peer_999'})
end)

t.test('failed verification and a foreign edit roll back; the session is as before',function()
  for _,kind in ipairs({'protocol','server'}) do
    local env,W,state=world({healthy=false,journal='rolled-back'})
    local before=copy(state);local rules=copy(W.R.committed);local journal=copy(W.journal)
    W.hand_off(kind)
    t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
    t.eq(W.record().phase,'ROLLED-BACK',kind);t.eq(W.R.committed,rules,kind);t.eq(W.journal,journal,kind)
    -- a12-54: a failed verification pauses the same lane (300 s), else the dispatcher re-requests it next pass (flap)
    t.eq(W.record().note,A.VERIFY,kind);t.eq(W.record().backoff,300,kind)
    if kind=='server' then before.protected.wireguard=W.configs().wireguard end  -- GL's provider step ran again
    t.eq(state,before,kind)
    W.pair_sees_nothing(state,kind)
    local slept=0;for _,s in ipairs(env.slept) do slept=slept+s end
    t.truthy(slept<=A.VERIFY_SECONDS,'verification bounded by 60 s')
  end
  local env,W,state=world({})
  local before=copy(state)
  W.foreign=function(R) for _,r in ipairs(R.committed) do if r[1]=='pair_ov' then r[3].enabled='0' end end end
  W.hand_off('protocol')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  t.eq(W.record().phase,'ROLLED-BACK');t.eq(state.order,before.order);t.eq(state.policy_hash,before.policy_hash)
  local lo,lh=env.backend.order()
  t.eq(P.state_order_matches(state,W.journal,lo,lh),false,'the pair itself sees the foreign edit')
end)

t.test('refusal written once; lanes off reads nothing; a busy pair waits',function()
  local env,W,state=world({})
  W.hand_off('protocol')
  local row=canon.decode(W.files[env.runtime..'/'..A.REQUEST]);row.to_tunnel_id=6021;W.files[env.runtime..'/'..A.REQUEST]=canon.encode(row)
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  t.eq(W.record().phase,'REFUSED');t.eq(W.record().note,'PAIR-LANE-NOT-ONE-LANE');t.eq(W.R.committed,sections(2))
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),false,'acted on once')
  env.lane_io=setmetatable({},{__index=function() error('lanes off must not touch the lane io') end})
  -- a12-65: with option lanes on and lanes_auto empty the dead-server repair (default on) reads the lane io; switched off: nothing
  for _,s in ipairs({canon.object({}),canon.object({lanes='0',lanes_auto='6010'}),canon.object({lanes='1',lanes_auto='',lane_server_repair='0'})}) do
    t.eq(pair.lane_start(env,state,s,env.revision,W.journal),false)
  end
  for _,c in ipairs({{journal='committed'},{extra={manual_hold=canon.object({role='target'})}},{extra={server_change=canon.object({})}}}) do
    local env2,W2,state2=world({journal=c.journal})
    for k,v in pairs(c.extra or {}) do state2[k]=v end
    W2.hand_off('protocol')
    t.eq(pair.lane_start(env2,state2,ON,env2.revision,W2.journal),false)
    t.eq(W2.R.committed,sections(2));t.eq(W2.record(),nil)
  end
end)

t.test('an owner request aborts the verification within seconds; the lane is exactly as before',function()
  for _,kind in ipairs({'protocol','server'}) do
    local env,W,state=world({journal='rolled-back'})
    local before=copy(state);local rules=copy(W.R.committed);local journal=copy(W.journal)
    local start=env.run.clock();local pressed,noticed=nil,nil
    env.backend.recheck=function(id,seconds)
      t.truthy(seconds<=pair.LANE_PROBE_SECONDS,'one probe is bounded')
      env.run.advance(seconds)                       -- every probe uses all of its bound
      if pressed==nil and env.run.clock()>=start+10 then
        pressed=env.run.clock()-1.5                  -- the owner pressed Stop 1.5 s into this probe
        env.run.fs.write_atomic(env.runtime..'/'..pair.OWNER_WAITING,canon.encode(canon.object({token='x',time=canon.float(env.run.wall()-1.5),kind='stop'})))
      end
      return false
    end
    local real=pair.owner_waiting
    pair.owner_waiting=function(e) local k=real(e);if k~=nil and noticed==nil then noticed=env.run.clock() end;return k end
    W.hand_off(kind)
    t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
    pair.owner_waiting=real
    local rec=W.record()
    t.eq(rec.phase,'ROLLED-BACK',kind);t.eq(rec.note,A.ABORTED,kind);t.eq(rec.retry_after,nil,kind)
    t.truthy(noticed-pressed<=pair.LANE_PROBE_SECONDS+pair.LANE_SLICE,kind..': noticed within one probe and one slice')
    t.eq(W.R.committed,rules,kind);t.eq(W.journal,journal,kind)
    if kind=='server' then before.protected.wireguard=W.configs().wireguard end
    t.eq(state,before,kind);W.pair_sees_nothing(state,kind)
  end
  local env=world({})
  t.eq(pair.owner_waiting(env),nil)
  env.run.fs.write_atomic(env.runtime..'/'..pair.OWNER_WAITING,canon.encode(canon.object({token='x',time=canon.float(env.run.wall()-500),kind='stop'})))
  t.eq(pair.owner_waiting(env),nil,'a request that died long ago is stale')
end)

t.test('unknown lane profile: catalogued reason, back-off, no retry loop',function()
  local env,W,state=world({})
  env.backend.profile_known=function() return false end
  W.hand_off('protocol')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  local rec=W.record()
  t.eq(rec.phase,'REFUSED');t.eq(rec.note,A.UNKNOWN);t.eq(rec.backoff,300);t.eq(A.tnum(rec.retry_after)-A.tnum(rec.time),300)
  t.eq(W.R.committed,sections(2))
  env.run.advance(1);W.hand_off('protocol')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),false,'no retry inside the back-off')
  t.eq(canon.encode(W.record()),canon.encode(rec))
  env.run.advance(300);W.hand_off('protocol')
  t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true)
  t.eq(W.record().backoff,600,'doubled')
  local env2,W2,state2=world({journal='rolled-back'})
  local rules=copy(W2.R.committed)
  env2.backend.profile_known=function(id) return id~='wireguard:peer_999' end
  W2.hand_off('server')
  t.eq(pair.lane_start(env2,state2,ON,env2.revision,W2.journal),true)
  t.eq(W2.record().phase,'ROLLED-BACK');t.eq(W2.record().note,A.UNKNOWN);t.eq(W2.record().backoff,300)
  t.eq(W2.R.committed,rules);W2.pair_sees_nothing(state2,'server unknown')
end)

t.test('W5: GL damaging the pair tunnel during a lane server move is undone and refused (PAIR-LANE-PAIR-DAMAGED)',function()
  local damages={
    ['interface deleted']=function(W) W.deleted={wgclient1=true} end,
    ['rule rewritten']=function(W) for _,r in ipairs(W.R.committed) do if r[1]=='pair_wg' then r[3].via='wgclient2' end end end}
  for label,damage in pairs(damages) do
    local env,W,state=world({journal='rolled-back'})
    W.on_provider=damage
    W.hand_off('server')
    t.eq(pair.lane_start(env,state,ON,env.revision,W.journal),true,label)
    local rec=W.record()
    t.eq(rec.phase,'ROLLED-BACK',label);t.eq(rec.note,A.PAIR_DAMAGED,label);t.eq(rec.backoff,300,label)
    t.eq(#W.checked,0,label..': the lane verification is not tried on a damaged pair')
  end
end)
t.test('step 4: two lanes one after the other; the journal keeps the memory of both',function()
  local env,W,state=world({journal='rolled-back'})
  local both=canon.object({lanes='1',lanes_auto='6010 6020'})
  W.hand_off('protocol',2)
  t.eq(pair.lane_start(env,state,both,env.revision,W.journal),true)
  t.eq(W.record().lane_id,6020);t.eq(W.record().phase,'DONE')
  W.pair_sees_nothing(state,'lane 2')
  env.run.advance(1);W.hand_off('protocol',1)
  t.eq(pair.lane_start(env,state,both,env.revision,W.journal),true)
  local rec=W.record()
  t.eq(rec.lane_id,6010);t.eq(rec.phase,'DONE');t.eq(rec.lanes['6020'].carrying,2)
  t.eq(A.journal_context(rec,6020,A.tnum(rec.time)).lane_carrying,2)
  W.pair_sees_nothing(state,'lane 1')
end)

t.test('crash and power cut at every step, then the supervisor start',function()
  local runs=0
  for _,kind in ipairs({'protocol','return','server'}) do
    for _,healthy in ipairs({true,false}) do
      for _,mode in ipairs({'crash','cut'}) do
        for at=1,25 do
          local env,W,state=world({healthy=healthy,journal='rolled-back',start=kind=='return' and 'jumped' or nil})
          local rules=copy(W.R.committed);local journal=copy(W.journal)
          W.hand_off(kind)
          W.R.calls=0;W.R.die=at
          pcall(pair.lane_start,env,state,ON,env.revision,W.journal)
          W.R.die=nil;W.R.dead=false
          if mode=='cut' then W.R.staged=nil;W.R.net_staged=nil end
          pair.lane_resume_boot(env)
          local st=pair.read_state(env)
          local rec=W.record()
          local name=kind..' '..tostring(healthy)..' '..mode..' '..at..' '..tostring(rec and rec.phase)
          local done=rec~=nil and rec.phase=='DONE'
          if not done then t.eq(W.R.committed,rules,name);t.eq(W.journal,journal,name) end
          t.eq(A.pending(rec) and rec.phase~='FAILED',false,name)
          if not (rec and rec.phase=='FAILED') then W.pair_sees_nothing(st,name) end
          runs=runs+1
        end
      end
    end
  end
  t.truthy(runs>=300)
end)

-- a12-65 (A-DESIGN §4.3; Python twin test_pair_lanes.LaneRepairWithoutTheLock): the dead-server repair applied in the lock
-- with the session re-bound at once, verified WITHOUT the lock (lane_verify_step), reversed only while the pair rests
local REPAIR=canon.object({lanes='1',lanes_auto=''})
local function repair_off(env,W,row)
  row=row or canon.object({lane_id=6010,action='server',tunnel_id=6010,to_tunnel_id=NULL,from='10004_101',to='10004_999'})
  row.reason='repair';W.hand_off_row(row)
end
local function look(env,W,state,rows) return pair.lane_verify_step(env,state,canon.object({lane_checks=canon.array(rows or {})}),REPAIR) end

t.test('a12-65: repair at rest is verified by the monitor row without the lock',function()
  local env,W,state=world({journal='rolled-back'})
  repair_off(env,W)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  local rec=W.record()
  t.eq({rec.phase,rec.verify_async,rec.reason,rec.interface},{'VERIFYING',true,'repair','wgclient2'})
  t.eq(W.R.net.wgclient2.config,'peer_999');t.eq(#W.checked,0,'no probe inside the lock')
  W.pair_sees_nothing(state,'repair')
  local sp=canon.decode(W.files[env.runtime..'/server-pick-state.json'])
  t.eq(#((sp.changes or {})['6010'] or {}),0,'a12-71 nolimit: the repair of a failed lane is not counted in the hourly limit')
  local at=A.tnum(rec.changed_at)
  look(env,W,state,{canon.object({interface='wgclient2',time=canon.float(at+2),code=NULL})})
  t.eq(W.record().phase,'VERIFYING','a row inside the settle time does not count')
  look(env,W,state,{canon.object({interface='wgclient2',time=canon.float(at+10),code=NULL})})
  t.eq({W.record().phase,W.record().code,W.record().verified},{'DONE',A.REPAIR_OK,true})
  W.pair_sees_nothing(state,'repair done')
end)

t.test('a12-65: repair on the reserve with a COMMITTED journal',function()
  local env,W,state=world({journal='rolled-back'})
  local j=copy(W.journal);j.phase='COMMITTED';j.restored_order=nil;W.journal=j
  local ia,ib;for i,r in ipairs(W.R.committed) do if r[1]=='pair_wg' then ia=i elseif r[1]=='pair_ov' then ib=i end end
  W.R.committed[ia],W.R.committed[ib]=W.R.committed[ib],W.R.committed[ia]
  state.protected=W.configs()
  local lo,lh=env.backend.order();state.selected_policy=canon.object({role='target',order=copy(lo),hash=lh,since=canon.float(6)})
  pair.save(env,state)
  t.eq(P.state_order_matches(state,W.journal,lo,lh),true,'fixture: the pair on the reserve')
  repair_off(env,W)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(W.record().phase,'VERIFYING');t.eq(W.journal.phase,'COMMITTED')
  local lo2=env.backend.order();t.eq(W.journal.after,lo2,'the journal follows the renamed rule')
  W.pair_sees_nothing(state,'committed')
end)

t.test('a12-65: a failed repair waits for the pair, then reverses onto the CURRENT journal (Nano F2)',function()
  local env,W,state=world({journal='rolled-back'})
  local rules=copy(W.R.committed)
  repair_off(env,W)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  env.run.advance(20);look(env,W,state,{})
  t.eq({W.record().phase,W.record().note},{'ROLLING-BACK','WG-SERVER-NO-HANDSHAKE'})
  t.truthy(canon.decode(W.files[env.runtime..'/server-pick-state.json']).rejected['6010:10004_999']~=nil,'rejected')
  t.eq(W.R.net.wgclient2.config,'peer_999','nothing reversed outside the lock')
  local busy=copy(state);busy.server_change=canon.object({phase='CONNECTING'})
  t.eq(pair.lane_start(env,busy,REPAIR,env.revision,W.journal),false);t.eq(W.record().phase,'ROLLING-BACK')
  local j=copy(W.journal);j.tx=string.rep('3',32);W.journal=j  -- the pair closed another transaction meanwhile
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(W.record().phase,'ROLLED-BACK');t.eq(W.R.committed,rules);t.eq(W.R.net.wgclient2.config,'peer_101');t.eq(W.journal.tx,string.rep('3',32))
  W.pair_sees_nothing(state,'reversed')
end)

-- a12-66 (SRV-NOHS; test_pair_lanes.py): the lane's new WireGuard server must answer a probe handshake before any write
t.test('a12-66: a lane server without an answer to the probe is refused before any write',function()
  local env,W,state=world({journal='rolled-back'})
  local rules=copy(W.R.committed)
  repair_off(env,W);W.probe_rc=1
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(W.probes,{'peer_999/wgclient2'})
  t.eq(W.record().phase,'REFUSED');t.eq(W.record().note,'WG-SERVER-SILENT')
  t.eq(W.R.committed,rules);t.eq(W.R.net.wgclient2 and W.R.net.wgclient2.config or 'peer_101','peer_101')
  local st=canon.decode(W.files[env.runtime..'/server-pick-state.json'])
  t.truthy(st.rejected['6010:10004_999']~=nil,'rejected')
end)

local function has_log(logs,prefix) for _,l in ipairs(logs) do if l:sub(1,#prefix)==prefix then return true end end;return false end
-- a12-71 (pair_auto.py _server_start_row gates; test_pair_lanes.py: the twin)
t.test('a12-71: a failed lane probe without an uplink or a synced clock is no evidence',function()
  local S,H=require('server_pick'),require('server_health')
  -- {gate, log line, probes started, held}: no uplink -> not even probed (a WireGuard probe has no 'wait' window); the uplink lost
  -- DURING the probe ('wan_after') -> no evidence; the clock not synced -> no evidence and the candidate is held for CLOCK_HOLD s
  for _,case in ipairs({{'wan_ok','WAN-001: lane 6010 tunnel 6010: no uplink',0,false},{'wan_after','WAN-001: lane 6010 tunnel 6010: no uplink',1,false},
                        {'clock_ok','SERVER-CHECK-CLOCK-UNSYNCED: lane 6010 tunnel 6010',1,true}}) do
    local env,W,state=world({journal='rolled-back'})
    local rules=copy(W.R.committed)
    local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
    repair_off(env,W);W.probe_rc=1
    local gate=case[1]=='wan_after' and 'wan_ok' or case[1]
    local real=S[gate];local calls=0
    S[gate]=function() calls=calls+1;if case[1]=='wan_after' then return calls==1 end;return false end
    local ok,res=pcall(pair.lane_start,env,state,REPAIR,env.revision,W.journal)
    S[gate]=real;D.log=old_log
    if not ok then error(res) end
    t.eq(res,false,case[1]);t.eq(#(W.probes or {}),case[3],case[1])
    local held=W.files[env.runtime..'/server-pick-state.json'];held=held and canon.decode(held) or {}
    t.eq(canon.is_object(held.clock_hold) and held.clock_hold['6010:10004_999']~=nil or false,case[4],case[1]..' held')
    t.eq(W.record(),nil,'nothing refused, nothing journaled');t.eq(W.R.committed,rules)
    local st=W.files[env.runtime..'/server-pick-state.json'];st=st and canon.decode(st) or {}
    t.eq(canon.is_object(st.rejected) and st.rejected['6010:10004_999'] or nil,nil,'not rejected')
    t.eq(H.read(env.lane_io).servers['6010:10004_999'],nil,'no evidence')
    t.truthy(has_log(logs,case[2]),table.concat(logs,'\n'))
    t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)  -- the gates open: asked again, refused as before
    t.eq(W.record().phase,'REFUSED');t.eq(W.record().note,'WG-SERVER-SILENT')
  end
end)

t.test('a12-65: a power cut during the verification reverses when the pair rests',function()
  local env,W,state=world({journal='rolled-back'})
  local rules=copy(W.R.committed)
  repair_off(env,W)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(pair.lane_resume(env,state),true)
  t.eq(W.record().phase,'ROLLING-BACK');t.eq(W.R.net.wgclient2.config,'peer_999')
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq(W.record().phase,'ROLLED-BACK');t.eq(W.R.committed,rules)
  W.pair_sees_nothing(state,'after the power cut')
end)

-- a12-70 (owner 22.11: the lane repair follows the rules of the pair's server change; test_pair_lanes.py: the twin)
local function failed_look(verdict,patches,seed)
  local S,H=require('server_pick'),require('server_health')
  local env,W,state=world({journal='rolled-back'})
  if seed then W.files[env.runtime..'/server-pick-state.json']=seed end
  local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
  repair_off(env,W)
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  local saved={}
  for name,value in pairs(patches or {}) do saved[name]=S[name];S[name]=function() return value end end
  local old_cv=H.change_verdict
  if verdict then H.change_verdict=function() return verdict[1],verdict[2] end end
  env.run.advance(61);local ok,err=pcall(look,env,W,state,{})
  H.change_verdict=old_cv;for name,f in pairs(saved) do S[name]=f end;D.log=old_log
  if not ok then error(err) end
  t.eq(W.record().phase,'ROLLING-BACK','the move itself is always undone')
  local st=W.files[env.runtime..'/server-pick-state.json'];st=st and canon.decode(st) or {}
  return st,logs
end
local function has(logs,prefix,part)
  for _,l in ipairs(logs) do if l:sub(1,#prefix)==prefix and (part==nil or l:find(part,1,true)) then return true end end
  return false
end
t.test('a12-70: AUTH_FAILED below the threshold pauses the lane server, at the threshold excludes it',function()
  local H=require('server_health')
  local st,logs=failed_look({H.AUTH_FAILED,'Session limit (2)'})
  t.eq(canon.is_object(st.rejected) and st.rejected['6010:10004_999'] or nil,nil,'no 30-min exclusion on the 1st AUTH_FAILED')
  t.eq(st.auth['6010:10004_999'].n,1)
  t.truthy(has(logs,'OVPN-AUTH-RETRY-PAUSED: lane 6010 tunnel 6010: 10004_101 -> 10004_999; AUTH_FAILED 1 of 3 in a row','reason: Session limit (2)'),table.concat(logs,'\n'))
  local S=require('server_pick');local w0=S.AUTH_WINDOW;S.AUTH_WINDOW=1e12
  local st3,logs3=failed_look({H.AUTH_FAILED,''},nil,'{"auth":{"6010:10004_999":{"n":2,"t":1.0}}}')
  S.AUTH_WINDOW=w0
  t.truthy(st3.rejected['6010:10004_999']~=nil,'the 3rd AUTH_FAILED in a row excludes it');t.eq(has(logs3,'OVPN-AUTH-RETRY-PAUSED'),false)
end)
t.test('a12-70: AUTH_FAILED at the account budget is the account; no verdict before the clock sync or without an uplink',function()
  local H=require('server_health')
  local st,logs=failed_look({H.AUTH_FAILED,''},{budget_near=true})
  t.eq(canon.is_object(st.rejected) and st.rejected['6010:10004_999'] or nil,nil,'the account, never the server')
  t.truthy(st.account~=nil);t.truthy(has(logs,'ACCOUNT-SESSION-LIMIT-SUSPECTED: lane 6010 tunnel 6010'),table.concat(logs,'\n'))
  local sc,lc=failed_look(nil,{clock_ok=false})
  t.eq(canon.is_object(sc.rejected) and sc.rejected['6010:10004_999'] or nil,nil,'clock: no rejection');t.truthy(has(lc,'SERVER-CHECK-CLOCK-UNSYNCED: lane 6010'))
  local sw,lw=failed_look(nil,{wan_ok=false})
  t.eq(canon.is_object(sw.rejected) and sw.rejected['6010:10004_999'] or nil,nil,'uplink: no rejection')
  local seen=false;for _,l in ipairs(lw) do if l:find('no uplink with the default route',1,true) then seen=true end end;t.truthy(seen)
end)

t.test('a12-70: the account hold takes a failed OpenVPN lane client down for the pause, ifup after (test_pair_lanes.py twin)',function()
  local files={['/rt/server-pick-state.json']='{"account":{"hosts":["a","b"],"since":900.0,"until":2700.0}}'};local calls={}
  local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
  local io_={runtime='/rt',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv) calls[#calls+1]=argv[1]..' '..argv[2];return 0,'' end}
  local function row(i,c) return canon.object({interface=i,code=c and c or NULL}) end
  local st=canon.object({lane_checks=canon.array({row('ovpnclient2','VPN-001'),row('ovpnclient3','VPN-001'),row('ovpnclient4','VPN-001'),row('wgclient3','VPN-001'),row('ovpnclient5',nil)})})
  local settings=canon.object({plan_source_tunnel='wireguard:wgclient1',plan_target_tunnel='openvpn:ovpnclient3'})
  local rec=canon.object({phase='VERIFYING',interface='ovpnclient4'})
  local ok,err=pcall(function()
    local out=pair.lane_account_hold(io_,st,settings,rec,1000)
    t.eq(out.down,{'ovpnclient2'});t.eq(#out.up,0);t.eq(calls,{'ifdown ovpnclient2'})
    -- Codex L5: the stepped retry (server_pick.account_retry_until 300/600/1200/1800 s): the first refusal at 900 -> 1200
    t.truthy(logs[1]:find('OVPN-AUTH-CLIENT-HELD: lane interface ovpnclient2 taken down until 1200',1,true),logs[1])
    out=pair.lane_account_hold(io_,st,settings,rec,1100);t.eq(#out.down+#out.up,0,'held once, no ifdown loop')
    out=pair.lane_account_hold(io_,st,settings,rec,1200);t.eq(out.up,{'ovpnclient2'});t.eq(calls[#calls],'ifup ovpnclient2')
    t.eq(files['/rt/lane-account-hold.json'],'{}')
  end)
  D.log=old_log
  if not ok then error(err) end
end)

t.test('Codex L5: the shared step table of the account retry 300/600/1200/1800 s (test_pair_lanes.py twin)',function()
  local S=require('server_pick')
  for _,c in ipairs({{1,300},{2,600},{3,1200},{4,1800},{5,1800},{9,1800}}) do
    local state=canon.object({account=canon.object({since=900,last=1000,events=c[1],['until']=1000+S.ACCOUNT_HOLD,hosts=canon.array({'a'})})})
    t.eq(S.account_retry_until(state,1000),1000+c[2],'events '..c[1]);t.eq(S.account_retry_until(state,1000+c[2]),nil,'events '..c[1])
  end
  t.eq(S.account_retry_until(canon.object({account=canon.object({since=900,['until']=1100,hosts=canon.array({'a'})})}),1000),1100,'never past until')
end)

t.test('Codex M8: a failed ifdown / ifup (rc 1) keeps the record; bounded retries (test_pair_lanes.py twin)',function()
  local files={['/rt/server-pick-state.json']='{"account":{"hosts":["a","b"],"since":900.0,"until":2700.0}}'};local calls={}
  local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
  local rcs={ifdown={1,1,1},ifup={1,0}}
  local io_={runtime='/rt',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv)
      if argv[1]=='ubus' then return 1,'' end  -- OP-L1: the interface state is unknown here
      calls[#calls+1]=argv[1]..' '..argv[2]
      if argv[1]=='ifdown' and rcs.ifdown[1]=='raise' then error('exec') end
      local rc=table.remove(rcs[argv[1]],1);return rc or 0,''
    end}
  local st=canon.object({lane_checks=canon.array({canon.object({interface='ovpnclient2',code='VPN-001'})})})
  local settings=canon.object({});local hold='/rt/lane-account-hold.json'
  local function doc() return canon.decode(files[hold]) end
  local function seen(s) for _,l in ipairs(logs) do if l:find(s,1,true) then return true end end;return false end
  local ok,err=pcall(function()
    for n=1,3 do
      local out=pair.lane_account_hold(io_,st,settings,nil,1000+n);t.eq(#out.down+#out.up,0,'rc 1: not taken down')
      t.eq(doc().ovpnclient2,nil);t.eq(doc().errors.down.ovpnclient2,n)
    end
    pair.lane_account_hold(io_,st,settings,nil,1010);t.eq(#calls,3,'bounded: no fourth ifdown in this pause')
    t.truthy(seen('ifdown failed (rc 1), attempt 3 of 3, not held: no more attempts'),table.concat(logs,' | '))
    files['/rt/server-pick-state.json']='{}';pair.lane_account_hold(io_,st,settings,nil,3000);t.eq(files[hold],'{}')
    files['/rt/server-pick-state.json']='{"account":{"hosts":["a"],"since":3000.0,"until":4800.0}}'
    local out=pair.lane_account_hold(io_,st,settings,nil,3001);t.eq(out.down,{'ovpnclient2'});t.eq(doc().ovpnclient2,3300)
    out=pair.lane_account_hold(io_,st,settings,nil,3300);t.eq(#out.up,0,'ifup rc 1: still held')
    t.eq(doc().ovpnclient2,3300);t.eq(doc().errors.up.ovpnclient2,1)
    out=pair.lane_account_hold(io_,st,settings,nil,3301);t.eq(out.up,{'ovpnclient2'});t.eq(files[hold],'{}')
    -- OP-L1 (Opus review 22.11): not up -> the record stays; ACCOUNT_HOLD_TRIES quick tries, then one per ACCOUNT_HOLD_RETRY_EVERY s,
    -- ACCOUNT_HOLD_MAX failures in all drop it
    files[hold]='{"ovpnclient2":3300.0}';rcs.ifup={};for i=1,30 do rcs.ifup[i]=1 end;calls={}
    for _=1,pair.ACCOUNT_HOLD_TRIES do pair.lane_account_hold(io_,st,settings,nil,4900) end
    t.eq(doc().ovpnclient2,3300);t.eq(doc().errors.up.ovpnclient2,3);t.eq(doc().retry.ovpnclient2,4900+pair.ACCOUNT_HOLD_RETRY_EVERY)
    pair.lane_account_hold(io_,st,settings,nil,4910);t.eq(#calls,pair.ACCOUNT_HOLD_TRIES,'paced: no try inside the retry gap')
    local clock=4900
    for _=1,40 do
      if doc().ovpnclient2==nil then break end
      clock=clock+pair.ACCOUNT_HOLD_RETRY_EVERY;pair.lane_account_hold(io_,st,settings,nil,clock)
    end
    t.eq(files[hold],'{}');t.eq(#calls,pair.ACCOUNT_HOLD_MAX,'bounded in all')
    t.truthy(seen(string.format('ifup failed %d times (rc 1) and the interface is not up, the hold record is dropped',pair.ACCOUNT_HOLD_MAX)),table.concat(logs,' | '))
    files[hold]='{}';rcs.ifdown={'raise'}
    files['/rt/server-pick-state.json']='{"account":{"hosts":["a"],"since":5000.0,"until":6800.0}}'
    out=pair.lane_account_hold(io_,st,settings,nil,5001);t.eq(#out.down,0,'an exec error is a failure')
    t.eq(doc().ovpnclient2,nil);t.eq(doc().errors.down.ovpnclient2,1)
  end)
  D.log=old_log
  if not ok then error(err) end
end)

t.test('OP-L1: a command that returned not 0 but did its work is confirmed by the interface state (test_pair_lanes.py twin)',function()
  local files={['/rt/server-pick-state.json']='{"account":{"hosts":["a","b"],"since":900.0,"until":2700.0}}'};local calls={}
  local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
  local rcs={ifdown={1},ifup={1,1,1,1,1,1}};local ubus='{"up": false}'
  local io_={runtime='/rt',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv)
      if argv[1]=='ubus' then return 0,ubus end
      calls[#calls+1]=argv[1]..' '..argv[2];return table.remove(rcs[argv[1]],1),''
    end}
  local st=canon.object({lane_checks=canon.array({canon.object({interface='ovpnclient2',code='VPN-001'})})})
  local settings=canon.object({});local hold='/rt/lane-account-hold.json'
  local function doc() return canon.decode(files[hold]) end
  local function seen(s) for _,l in ipairs(logs) do if l:find(s,1,true) then return true end end;return false end
  local ok,err=pcall(function()
    local out=pair.lane_account_hold(io_,st,settings,nil,1000);t.eq(out.down,{'ovpnclient2'},'rc 1, the interface is down: held')
    t.eq(doc().ovpnclient2,1200);t.truthy(seen('ifdown rc 1; the interface is down all the same'),table.concat(logs,' | '))
    out=pair.lane_account_hold(io_,st,settings,nil,1100);t.eq(#out.down+#out.up,0,'held once')
    ubus='{"up": true}'  -- the ifup did its work (rc 1 after the kill)
    out=pair.lane_account_hold(io_,st,settings,nil,1300);t.eq(out.up,{'ovpnclient2'});t.eq(files[hold],'{}')
    files[hold]='{"ovpnclient2":1300.0}';ubus='{"up": false}'
    pair.lane_account_hold(io_,st,settings,nil,1400)
    t.eq(doc().ovpnclient2,1300);t.eq(doc().errors.up.ovpnclient2,1,'seen down: stays held, counted')
    ubus='no json';files[hold]='{"ovpnclient2":1300.0}';rcs.ifup={1}
    pair.lane_account_hold(io_,st,settings,nil,1500);t.eq(doc().errors.up.ovpnclient2,1,'unknown state: not confirmed')
  end)
  D.log=old_log
  if not ok then error(err) end
end)

t.test('a12-65: never a pair tunnel; the refused server is rejected; repair off reads nothing',function()
  local env,W,state=world({journal='rolled-back'})
  local rules=copy(W.R.committed)
  repair_off(env,W,canon.object({lane_id=5841,action='server',tunnel_id=5841,to_tunnel_id=NULL,from='10004_3',to='10004_999'}))
  t.eq(pair.lane_start(env,state,REPAIR,env.revision,W.journal),true)
  t.eq({W.record().phase,W.record().note},{'REFUSED','PAIR-LANE-RULE-MISSING'});t.eq(W.R.committed,rules)
  t.truthy(canon.decode(W.files[env.runtime..'/server-pick-state.json']).rejected['5841:10004_999']~=nil)
  env.lane_io=setmetatable({},{__index=function() error('repair off: the lane io is never read') end})
  local off=canon.object({lanes='1',lanes_auto='',lane_server_repair='0'})
  t.eq(pair.lane_start(env,state,off,env.revision,W.journal),false);t.eq(pair.lane_verify_step(env,state,canon.object({}),off),false)
end)

-- a12-70 Fable F-M1 (test_pair_lanes.py twin): a held lane comes back on Stop, with lanes off and after its pause expired,
-- also when no lane_verify_step runs; the record follows the confirmed ifup rc 0, bounded retries
t.test('Fable F-M1: lane_account_settle brings held lanes back on Stop / lanes off / expiry (pair_auto twin)',function()
  local hold='/rt/lane-account-hold.json'
  local files={};local calls={};local rcs={}
  local logs={};local D=require('durable');local old_log=D.log;D.log=function(line) logs[#logs+1]=line end
  local io_={runtime='/rt',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv) if argv[1]=='ubus' then return 1,'' end;calls[#calls+1]=argv[1]..' '..argv[2];local rc=table.remove(rcs,1);return rc or 0,'' end}
  local clock=1000
  local env={lane_io=io_,run={wall=function() return clock end}}
  local function doc() return canon.decode(files[hold]) end
  local function seen(s) for _,l in ipairs(logs) do if l:find(s,1,true) then return true end end;return false end
  local ok,err=pcall(function()
    t.eq(#pair.lane_account_settle(env,ON,true),0,'no record: nothing');t.eq(#calls,0)
    -- Auto running, lanes on, the pause not yet over (+ grace): untouched (lane_verify_step owns it)
    files[hold]='{"ovpnclient2":1200.0,"ovpnclient3":5000.0}'
    t.eq(#pair.lane_account_settle(env,ON,true),0);t.eq(#calls,0)
    -- the session's passes stopped (BLOCKED / PAIR-EXTERNAL): the expired record heals itself after the grace
    clock=1200+pair.ACCOUNT_HOLD_GRACE
    t.eq(pair.lane_account_settle(env,ON,true),{'ovpnclient2'});t.eq(calls,{'ifup ovpnclient2'})
    t.eq(doc().ovpnclient2,nil);t.eq(doc().ovpnclient3,5000)
    t.truthy(seen('ovpnclient2 brought back up (ifup rc 0): the hold expired'),table.concat(logs,' | '))
    -- Auto Stop: every held lane comes back at once, even before its pause ends
    t.eq(pair.lane_account_settle(env,ON,false),{'ovpnclient3'});t.eq(files[hold],'{}')
    t.truthy(seen('ovpnclient3 brought back up (ifup rc 0): Auto is not running'))
    -- the lanes option switched off while held
    calls={};files[hold]='{"ovpnclient4":9000.0}'
    t.eq(pair.lane_account_settle(env,canon.object({lanes='0',lanes_auto='6010'}),true),{'ovpnclient4'})
    t.truthy(seen('ovpnclient4 brought back up (ifup rc 0): the lanes option is off'))
    -- Codex M8 rules: ifup rc 1 keeps the record (counted), rc 0 drops it; ACCOUNT_HOLD_TRIES failures drop it (bounded)
    files[hold]='{"ovpnclient2":900.0}';rcs={1}
    t.eq(#pair.lane_account_settle(env,ON,false),0);t.eq(doc().ovpnclient2,900);t.eq(doc().errors.up.ovpnclient2,1)
    t.eq(pair.lane_account_settle(env,ON,false),{'ovpnclient2'});t.eq(files[hold],'{}')
    files[hold]='{"ovpnclient2":900.0}';rcs={};for i=1,30 do rcs[i]=1 end;calls={}
    for _=1,pair.ACCOUNT_HOLD_TRIES do pair.lane_account_settle(env,ON,false) end
    t.eq(#calls,pair.ACCOUNT_HOLD_TRIES);t.truthy(doc().ovpnclient2~=nil,'OP-L1: not up, the record stays')
    pair.lane_account_settle(env,ON,false);t.eq(#calls,pair.ACCOUNT_HOLD_TRIES,'paced: no try inside the retry gap')
    for _=1,60 do clock=clock+pair.ACCOUNT_HOLD_RETRY_EVERY;pair.lane_account_settle(env,ON,false) end
    t.eq(files[hold],'{}');t.eq(#calls,pair.ACCOUNT_HOLD_MAX,'no endless ifup')
    t.truthy(seen(string.format('ifup failed %d times (rc 1, Auto is not running) and the interface is not up, the hold record is dropped',pair.ACCOUNT_HOLD_MAX)))
    -- a broken record and an exec that raises never break the tick
    files[hold]='not json';t.eq(#pair.lane_account_settle(env,ON,false),0)
    io_.exec=function() error('fork') end;files[hold]='{"ovpnclient2":900.0}'
    t.eq(#pair.lane_account_settle(env,ON,false),0);t.eq(doc().errors.up.ovpnclient2,1)
  end)
  D.log=old_log
  if not ok then error(err) end
end)

t.run()
