-- a12-71 pairret (stand -71 test71e T3, 23.11.2026); Python twin: tests/test_a1271_pairret.py over the same pairret_cases.json.
-- The unknown-identity branch of committed_recovery_decision has the rescue of a failed reserve (hold_reserve too); the note names the real
-- window; the failed-change log line carries its numeric code; the window of a connected in-channel OpenVPN attempt goes on once.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local T=require('transaction')
local CM=require('channel_model')
local S=require('server_pick')
local pair=require('pair')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local DATA=canon.decode(read_file(t.here..'/../pairret_cases.json'))
local PRIMARY,RESERVE='wireguard:peer_2081','openvpn:40354_2063'
local NULL=canon.null
local function none(v) return v==nil or v==NULL end

t.test('committed_recovery_decision with an unknown reserve identity: the shared cases',function()
  local real_failed,real_ready=CM.channel_failed,CM.return_ready
  local ok,err=pcall(function()
    for _,case in ipairs(DATA.decisions) do
      local function opt(key) if case[key]==nil then return DATA.defaults[key] end;return case[key] end
      local env=t.env()
      env.deps.testing_profile=function() return false end
      local now=10000
      local asked=false
      local health=opt('health')
      env.backend.health=function() asked=true;if none(health) then return nil end;return health end
      env.backend.recovery_ready=function(id) return id==PRIMARY and opt('primary_ready')==true end
      env.backend.key_unaccepted=function() if opt('pinned')==true then return 'SERVER-KEY-UNACCEPTED' end;return nil end
      env.deps.resolve_pair=function() return {coordination={state=opt('coordination')},target=NULL,source=NULL} end
      local failed=opt('failed')
      CM.channel_failed=function() if failed=='raise' then error('broken samples') end;return failed==true end
      CM.return_ready=function() return true end
      local value=canon.object({source=PRIMARY,target=RESERVE,confirmed=canon.float(now-600),vendor_profiles=canon.object({})})
      local settings=canon.object({failure_model='consecutive',interval='30',recovery_return_policy=opt('policy')})
      local d=T.committed_recovery_decision(env,value,settings,canon.array({}),now,canon.object({}),nil,nil,opt('dead')==true)
      t.eq({d.action,d.reason},{case.expect.action,case.expect.reason},case.name)
      if not none(case.expect.reserve_healthy) or case.expect.reserve_healthy==false then
        t.eq(d.reserve_healthy,case.expect.reserve_healthy,case.name..': reserve_healthy')
      else
        t.eq(none(d.reserve_healthy),true,case.name..': reserve_healthy unknown')
      end
      t.eq(asked,case.health_asked,case.name..': probe asked')
    end
  end)
  CM.channel_failed,CM.return_ready=real_failed,real_ready
  if not ok then error(err,0) end
end)

t.test('the note names the real window; the failed-change log line carries its numeric code',function()
  t.truthy(string.find(S.ovpn_change_note(true,25),'within 25 s',1,true))
  t.truthy(string.find(S.ovpn_change_note(false,49.6),'did not connect within 50 s',1,true))
  t.truthy(string.find(S.ovpn_change_note(true),'within 60 s',1,true))
  local tunnel={tunnel_id=4192,protocol='openvpn'}
  local line=S.log_line(S.FAILED,tunnel,nil,nil)
  t.eq(string.sub(line,1,110),string.sub('SERVER-PICK-FAILED VPN-SRV-017 (005-010-017): server change of the channel failed (tunnel 4192 openvpn)',1,110))
  t.eq(string.sub(S.log_line(S.PICKED,tunnel,nil,nil),1,41),'SERVER-PICKED VPN-SRV-022 (005-010-022): ')
end)

-- the window of a connected in-channel OpenVPN attempt goes on once (Python: OneExtension)
t.test('server_first_extend: once, only for a connected in-channel OpenVPN attempt, never past the total limit',function()
  local real_up,real_save=S.interface_up,pair.save
  local saved={}
  pair.save=function(_,st) saved[#saved+1]=st.server_change end
  local ok,err=pcall(function()
    local function pending(fields)
      local p=canon.object({phase='CONNECTING',first=true,protocol='openvpn',interface='ovpnclient3',started=canon.float(100),deadline=canon.float(125)})
      for k,v in pairs(fields or {}) do p[k]=v end
      return p
    end
    local function extend(p,settings,now)
      local state={server_change=p}
      local done=pair.server_first_extend({},state,p,settings or canon.object({}),{},now or 126)
      return done,state
    end
    S.interface_up=function() return true end
    pair.server_first_reset()
    local done,state=extend(pending())
    t.eq(done,true);t.eq(canon.number(state.server_change.deadline),126+S.FIRST_EXTEND);t.eq(state.server_change.extended,true)
    t.eq((extend(state.server_change,nil,160)),false,'no second extension: no loop')
    S.interface_up=function() return false end
    t.eq((extend(pending())),false);S.interface_up=function() return nil end;t.eq((extend(pending())),false)
    S.interface_up=function() return true end
    t.eq((extend(pending({protocol='wireguard'}))),false)
    t.eq((extend(pending({first=false}))),false,'a change for quality keeps CONNECT_WAIT')
    pair.SERVER_FIRST_STATE.ovpnclient3={since=100}
    local d2,s2=extend(pending(),canon.object({server_first_total='30'}),126)
    t.eq(d2,true);t.eq(canon.number(s2.server_change.deadline),130)
    t.eq((extend(pending(),canon.object({server_first_total='30'}),131)),false,'the total limit is over')
  end)
  S.interface_up,pair.save=real_up,real_save
  pair.server_first_reset()
  if not ok then error(err,0) end
end)

-- scenario C (Python: ReturnBudgetScenario): no walk event in the ledger, the return follows primary_stable
t.test('the return after a failure walk waits primary_stable only',function()
  local real_failed,real_ready=CM.channel_failed,CM.return_ready
  local ok,err=pcall(function()
    local now=10000
    local settings=canon.object({recovery_return_policy='healthy_primary',recovery_primary_stable='60',failure_model='consecutive'})
    local asked={}
    local env=t.env()
    env.deps.testing_profile=function() return false end
    env.backend.health=function() return true end
    env.backend.key_unaccepted=function() return nil end
    env.backend.recovery_ready=function(_,st) asked[#asked+1]=pair.stable_seconds(st);return true end
    env.deps.resolve_pair=function() return {coordination={state='READY'},target=canon.object({id=RESERVE}),source=canon.object({id=PRIMARY})} end
    CM.channel_failed=function() return false end
    CM.return_ready=function() return true end
    local value=canon.object({source=PRIMARY,target=RESERVE,confirmed=canon.float(now-900),vendor_profiles=canon.object({})})
    local d=T.committed_recovery_decision(env,value,settings,canon.array({}),now,canon.object({}),60)
    t.eq({d.action,d.reason},{'RESTORE-PRIMARY','PRIMARY-STABLY-RECOVERED'})
    t.eq(asked,{60})
  end)
  CM.channel_failed,CM.return_ready=real_failed,real_ready
  if not ok then error(err,0) end
end)

-- the idle wait for GL is bounded (Python: IdleWaitIsBounded): QUIET-UNVERIFIED ends after gap_starve s, a hard blocker restarts the run, a complete selection
t.test('gap_broken/waived_blockers: the idle wait for GL is bounded',function()
  local dl=require('durable');local old=dl.log;dl.log=function() end
  local env={run={wall=function() return 140 end},runtime='/nonexistent'}
  local ok,err=pcall(function()
    local s=canon.object({gap_starve='30'})
    pair.GAP_STARVE={}
    t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},100),false)
    t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},129),false)
    t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},130),true)
    t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},400),true)
    pair.GAP_STARVE={}
    pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},100)
    t.eq(pair.gap_broken(env,s,canon.object({}),{'UNSUPPORTED-BOARD'},140),false)
    t.eq(pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-QUIET-UNVERIFIED'},141),false,'the run started again')
    pair.GAP_STARVE={};pair.server_first_reset()
    pair.gap_broken(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},100)
    local sel=canon.object({vendor_identity=string.rep('a',64),coordination=canon.object({state='READY'})})
    t.eq(pair.waived_blockers(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},sel),true)
    t.eq(pair.waived_blockers(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},nil),false)
    t.eq(pair.waived_blockers(env,s,canon.object({}),{'VENDOR-WORKER-BUSY'},canon.object({source=canon.object({})})),false)
  end)
  dl.log=old
  if not ok then error(err,0) end
end)

t.run()
