-- a12-37 NO BOOT FAST RETURN (owner decision 16.11.2026 ~09:27, replaces the a12-21 decision of 13.11.2026): "the internet is
-- given - keep the working channel; the move to the primary only after the stabilisation and only if the settings choose it".
-- After the power-on the planned return from a healthy reserve waits the usual damped hold as at any other time; hold_reserve:
-- no return; the rescue of a failed reserve unchanged. Evidence: MT3000 plug P23 on alpha12-35 (nt10-plugp233329): the one
-- undamped boot return was refused, spent, then the damped 600 s (rto 735.2 s). Replayed through pair.tick with the real
-- transaction (fake instant switch) and the real committed return. Python twin: tests/test_boot_fast_return.py.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local T=require('transaction')
local ctl=require('auto_control')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../boot_fast_return_cases.json')).cases
local BOOT='3f1c2d4e-0000-4000-8000-0123456789ab'
local function set_boot(env,id) env.run.fs.write_atomic('/proc/sys/kernel/random/boot_id',(id or BOOT)..'\n') end
local function marker(env) return t.read(env,env.runtime..'/'..pair.BOOT_RETURN_FILE) end

t.test('boot_return_hold: the shared cases',function()
  -- a decoded decimal is a canon float: the runtime passes plain numbers (env.run.clock, return_hold)
  local function plain(v) if type(v)=='table' and v~=canon.null then return canon.number(v) end;return v end
  for _,case in ipairs(CASES) do
    t.eq(pair.boot_return_hold(plain(case.hold),pair.recovery_normalized(case.settings),plain(case.uptime),case.used),plain(case.expect),case.name)
  end
  local recovery=pair.recovery_normalized(canon.object({recovery_primary_stable='60'}))
  for _,row in ipairs({{0/0,false},{1/0,false},{'160',false},{160,nil},{160,0},{true,false}}) do
    t.eq(pair.boot_return_hold(240,recovery,row[1],row[2]),240,'a nan/inf/string/bool uptime or a non-boolean used keeps the damped hold')
  end
end)

t.test('the marker spends once per boot; another boot, a damaged marker, no boot_id',function()
  pair.boot_return_memo={}
  local env=t.env();set_boot(env);env.run.mono_now=200
  t.eq(pair.boot_return_used(env),false,'no marker: unused')
  pair.boot_return_mark(env,'returning','hold 60 s instead of 240 s')
  t.eq(pair.boot_return_used(env),true)
  local m=marker(env);t.eq({m.boot_id,m.state,m.detail,canon.number(m.at)},{BOOT,'returning','hold 60 s instead of 240 s',200})
  pair.boot_return_mark(env,'aborted','VENDOR-WORKER-BUSY')
  t.eq(pair.boot_return_used(env),false,'a vendor-aborted fast return is not spent')
  pair.boot_return_mark(env,'spent')
  pair.boot_return_memo={}  -- a restarted supervisor reads the RAM marker
  t.eq(pair.boot_return_used(env),true)
  local path=env.runtime..'/'..pair.BOOT_RETURN_FILE
  env.run.fs.write_atomic(path,canon.encode(canon.object({boot_id='old-boot',state='spent',at=canon.float(120)})))
  t.eq(pair.boot_return_used(env),false,'the marker of another boot does not count')
  for _,damaged in ipairs({'[1]','{"boot_id":"'..BOOT..'"}','{"boot_id":"'..BOOT..'","state":"maybe"}','{cut'}) do
    env.run.fs.write_atomic(path,damaged);t.eq(pair.boot_return_used(env),true,damaged)
  end
  env.run.fs.remove(path)
  t.eq(pair.boot_return_used(env),false)
  local bare=t.env()  -- no /proc boot_id
  t.eq(pair.boot_return_used(bare),true,'no boot_id: no fast return')
  pair.boot_return_mark(bare,'spent');t.eq(marker(bare),nil)
  pair.boot_return_memo={}
end)

t.test('a failed marker write still spends it in this process',function()
  pair.boot_return_memo={}
  local env=t.env();set_boot(env);env.run.mono_now=200
  local write=env.run.fs.write_atomic
  env.run.fs.write_atomic=function(path,text) if path:match('pair%-boot%-return') then error('ram full',0) end;return write(path,text) end
  pair.boot_return_mark(env,'spent')
  env.run.fs.write_atomic=write
  t.eq(marker(env),nil);t.eq(pair.boot_return_used(env),true)
  pair.boot_return_memo={}
end)

t.test('boot_return_now never reads the marker and never shortens the hold',function()
  pair.boot_return_memo={}
  local env=t.env();set_boot(env)
  local settings=canon.object({recovery_primary_stable='60'})
  local used=pair.boot_return_used
  pair.boot_return_used=function() error('pair-boot-return.json read',0) end
  local ok,err=pcall(function()
    for _,up in ipairs({0,212.6,300,300.1,1000,-5}) do
      env.run.mono_now=up
      local hold,fast=pair.boot_return_now(env,240,settings);t.eq({hold,fast},{240,false},tostring(up))
      hold,fast=pair.boot_return_now(env,60,settings);t.eq({hold,fast},{60,false},tostring(up))
    end
  end)
  pair.boot_return_used=used
  if not ok then error(err,0) end
end)

-- pair.tick every 2 s from uptime 60.6: the primary down until o.healthy (the boot's failover to the reserve at ~64.6 s),
-- the journal re-stamped as the boot handover's adoption at o.adopt (confirmed = then, BOOT-RESERVE-ADOPTED); two older
-- failovers in the ledger make three in flap_window: the damped hold 240 s at primary_stable 60 s.
local STEP=2
local function replay(o)
  pair.boot_return_memo={}
  local over=canon.object({recovery_primary_stable='60'})
  if o.policy then over.recovery_return_policy=o.policy end
  local env=t.env({settings=t.settings(over)})
  if o.boot~=false then set_boot(env) end
  local sel=env.backend.selection
  local adopt,healthy,stop=o.adopt or 152.6,o.healthy or 100.6,o.stop or 420
  env.run.mono_now=60.6
  local start=env.run.wall()
  sel.source.vendor_changed_at=canon.float(start-1000);sel.target.vendor_changed_at=canon.float(start-1000)
  local function primary_up(up)
    if up<healthy then return false end
    for _,w in ipairs(o.down or {}) do if up>=w[1] and up<w[2] then return false end end
    return true
  end
  env.run.fs.write_atomic(env.runtime..'/pair-auto-control.json',canon.encode(canon.object({mode='on',revision=env.revision,time=canon.float(start),id=string.rep('11',16),request_source='manual'})))
  env.net={network=function() return canon.array({canon.object({['.name']='wgclient1',disabled='0'}),canon.object({['.name']='ovpnclient1',disabled='0'})}) end,
    identity=function() return string.rep('aa',32) end,configs=function() return canon.object({}) end,changed=function() return false end,
    client_down=function() return false end}
  pair.save(env,canon.object({id=string.rep('11',16),phase='RUNNING',ran=true,started=canon.float(start-1000),revision=env.revision,network_identity=string.rep('aa',32),
    interfaces=canon.object({wgclient1='wgclient',ovpnclient1='ovpnclient'}),protected=canon.object({}),owned=canon.array({}),
    before_flags=canon.object({wgclient1='0',ovpnclient1='0'}),process_bindings=sel.process_bindings,order=canon.array({'r1','r2'}),policy_hash=t.HEX64,
    policy_roles=pair.policy.proof(sel)}))
  env.run.fs.write_atomic(env.persist..'/pair-auto-budget.json',canon.encode(canon.object({events=canon.array({canon.float(start-2000),canon.float(start-1000)})})))
  local rows={}
  env.backend.recovery_ready=function(id,settings)
    local policy=pair.recovery_normalized(settings)
    return pair.stable_success(canon.array(rows),id,policy.primary_successes,pair.stable_seconds(settings,policy),env.run.wall(),30)
  end
  local queue={}
  for i,x in ipairs(o.finish or {}) do queue[i]=x end
  local real_finish,real_decide=T.finish_committed,T.committed_recovery_decision
  local log={switches={},returns={},holds={}}
  T.finish_committed=function(env_,value,reason,...)
    local how=table.remove(queue,1) or 'ok'
    if how=='held' then return false end
    if how~='ok' then error(setmetatable({code=how},ctl.Refused),0) end
    return real_finish(env_,value,reason,...)
  end
  T.committed_recovery_decision=function(env_,value,settings,samples,now,status,hold)
    log.holds[#log.holds+1]={env.run.mono_now,hold};return real_decide(env_,value,settings,samples,now,status,hold)
  end
  local settings=t.settings(over)
  local adopted=false
  local ok,err=pcall(function()
    while env.run.mono_now<=stop+1e-9 do
      local now,up=env.run.wall(),env.run.mono_now
      local good=primary_up(up)
      rows[#rows+1]=canon.object({id=sel.source.id,time=canon.float(now),code=good and canon.null or 'VPN-003',dns_ok=good,https_success=good and 2 or 0,
        interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1',vendor_generation=t.GEN1})
      local rok=o.reserve_down_from==nil or up<o.reserve_down_from
      rows[#rows+1]=canon.object({id=sel.target.id,time=canon.float(now),code=rok and canon.null or 'VPN-003',dns_ok=rok,https_success=rok and 2 or 0,interface='ovpnclient1',vendor_tunnel_id='openvpn:ovpnclient1',vendor_generation=t.GEN2})
      local profiles=canon.array({canon.object({id=sel.source.id,interface='wgclient1',time=canon.float(now),code=good and canon.null or 'VPN-003',dns_ok=good,https_success=good and 2 or 0,vendor_state='SETTLED'}),
        canon.object({id=sel.target.id,interface='ovpnclient1',time=canon.float(now),code=rok and canon.null or 'VPN-003',dns_ok=rok,https_success=rok and 2 or 0,vendor_state='SETTLED'})})
      if o.reserve_down_from then env.backend.health_of[sel.target.id]=rok end
      env.run.fs.write_atomic(env.runtime..'/status.json',canon.encode(canon.object({time=canon.float(now),samples=canon.array(rows),profiles=profiles})))
      if not adopted and up>=adopt-1e-9 then
        -- the boot handover's adoption (pair.adopt_journal): the journal on the reserve, confirmed now
        local value=T.journal_read(env)
        t.eq(value.phase,'COMMITTED','the boot failover put the session on the reserve')
        value.confirmed=canon.float(now);value.reason='BOOT-RESERVE-ADOPTED'
        T.journal_write(env,value);adopted=true
      end
      local before=env.backend.kernel[1]
      local returned=#log.returns
      pair.tick(env,settings,env.revision)
      local after=env.backend.kernel[1]
      if before=='r1' and after=='r2' then log.switches[#log.switches+1]=up end
      if before=='r2' and after=='r1' then log.returns[#log.returns+1]=up end
      if o.forget and #log.returns>returned then  -- the control run: as if the fast return had never been spent
        pair.boot_return_memo={};env.run.fs.remove(env.runtime..'/'..pair.BOOT_RETURN_FILE)
      end
      env.run.advance(STEP)
    end
  end)
  T.finish_committed,T.committed_recovery_decision=real_finish,real_decide
  if not ok then error(err,0) end
  log.marker=marker(env)
  return log
end
local function near(a,b) return math.abs(a-b)<1e-6 end

t.test('after the boot a healthy reserve returns only after the damped hold (~345 s, not 212.6 s)',function()
  local log=replay({})
  t.truthy(#log.switches>=1 and log.switches[1]<70,'the boot failover')
  t.truthy(#log.returns==1 and log.returns[1]>=100.6+240-1e-6 and log.returns[1]<100.6+240+2*STEP,'returns '..table.concat(log.returns,','))
  for _,h in ipairs(log.holds) do if h[1]>=152.6 then t.eq(h[2],240,'the damped hold at '..h[1]) end end
  t.eq(log.marker,nil,'no pair-boot-return.json')
  pair.boot_return_memo={}
end)

t.test('hold_reserve: no return from a healthy reserve',function()
  local log=replay({policy='hold_reserve',stop=700})
  t.eq(#log.returns,0,'returns '..table.concat(log.returns,','))
  t.eq(log.marker,nil)
end)

t.test('the rescue of a failed reserve is unchanged (no damped hold)',function()
  local log=replay({reserve_down_from=200.6,stop=420})
  t.truthy(#log.returns>=1 and log.returns[1]<100.6+240,'the rescue returns before the damped hold: '..table.concat(log.returns,','))
end)

t.run()
