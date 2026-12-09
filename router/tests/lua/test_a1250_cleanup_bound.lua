-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-50: (1) PAIR-CLEANUP-BOUND (plug -48 P1.1/P10.1): the boot cleanup's wait for a reserve that is not ready is bounded while the own
-- carry keeps the LAN on the healthy primary; (2) 9561 class on -49 (nt10-plugp23755): rollback_carry_table accepts the own carry after
-- this boot's rollback closed the journal, a KPU refusal of the closed journal's restore takes the bounded rebuild.
-- Python twin: tests/test_a1250_cleanup_bound.py (T9 lives in test_own_carry.lua 'a1250 T9').
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local T=require('transaction')
local rollback=require('rollback')
local durable=require('durable')
local ctl=require('auto_control')

local function committed(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  return value
end

local function with_logs(fn)
  local lines={};local log=durable.log
  durable.log=function(line) lines[#lines+1]=line end
  local ok,err=pcall(fn,lines)
  durable.log=log
  if not ok then error(err,0) end
end

local function held(env)
  local value=committed(env)
  value.phase='HELD-ON-RESERVE';value.reason='RESERVE-NOT-CONNECTED'
  T.journal_write(env,value)
  return t.journal(env)
end

t.test('T6 release_unready_reserve closes the journal ROLLED-BACK PAIR-CLEANUP-BOUND (no abandon, VPN-only guard)',function()
  with_logs(function(lines)
    local env=t.env();local value=held(env)
    local context=pair.policy.metadata(value)
    env.backend.guard_calls={}
    local unguarded=false;env.backend.unguard=function() unguarded=true end
    t.eq(rollback.release_unready_reserve(env,value,context.session_order,95.4),true)
    local now=t.journal(env)
    t.eq(now.phase,'ROLLED-BACK');t.eq(now.reason,'PAIR-CLEANUP-BOUND');t.eq(now.kernel_policy_verified,false);t.eq(now.rollback_failures,0)
    t.eq(table.concat(now.restored_order,','),table.concat(context.session_order,','))
    t.eq(table.concat(env.backend.uci,','),table.concat(context.session_order,','),'the session order back in UCI')
    t.eq(table.concat(env.backend.kernel,','),table.concat(context.session_order,','),'the vendor rebuild ran')
    t.eq(env.backend.guard_calls,{'vpn-only'});t.eq(unguarded,false)
    local found=0
    for _,line in ipairs(lines) do if string.find(line,'^PAIR%-CLEANUP%-BOUND: reserve not ready after 95 s of own carry on the healthy primary ') then found=found+1 end end
    t.eq(found,1)
  end)
end)

t.test('T7 a failed vendor rebuild leaves the journal HELD-ON-RESERVE',function()
  with_logs(function(lines)
    local env=t.env();local value=held(env)
    local context=pair.policy.metadata(value)
    env.backend.fail_apply='VENDOR-WORKER-BUSY'
    t.eq(rollback.release_unready_reserve(env,value,context.session_order,95),false)
    t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
    t.eq(string.match(lines[#lines],'^[A-Z-]+'),'PAIR-CLEANUP-BOUND-RETRY')
  end)
end)

t.test('T8 a foreign policy is released, an unresolved writer refused, other orders and phases ignored',function()
  local env=t.env();local value=held(env)
  local context=pair.policy.metadata(value)
  env.backend.writer_unresolved=function() return true end
  local ok,err=pcall(rollback.release_unready_reserve,env,value,context.session_order,95)
  t.eq(ok,false);t.eq(err.code,'WRITER-UNRESOLVED');t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
  env.backend.writer_unresolved=nil
  t.eq(rollback.release_unready_reserve(env,value,{'x','y'},95),false,'not the session or primary order')
  local other=canon.decode(canon.encode(value));other.phase='COMMITTED'
  t.eq(rollback.release_unready_reserve(env,other,context.session_order,95),false,'not a held journal')
  env.backend.hash=string.rep('0',64)
  ok,err=pcall(rollback.release_unready_reserve,env,value,context.session_order,95)
  t.eq(ok,false);t.eq(err.code,'EXTERNAL-POLICY-CHANGE-RELEASED')
end)

-- T1/T2: cleanup_bound_due with the carry, the roles and the probes stubbed
local saved={}
for _,k in ipairs({'carry_marker','carry_session_live','owner_stop'}) do saved[k]=pair[k] end
local saved_role,saved_current=pair.policy.role,pair.policy.current_role
local function due(o)
  o=o or {}
  local clock=o.up or 175
  pair.carry_marker=function() if o.marker==false then return nil end;return o.marker or {own=true,carrier='primary',own_at=80} end
  pair.carry_session_live=function() if o.live==nil then return true end;return o.live end
  pair.owner_stop=function() if o.owner==nil then return false end;return o.owner end
  pair.policy.current_role=function() return o.current or 'target' end
  pair.policy.role=function() return o.wanted or 'target' end
  local ready={primary=true,reserve=false}
  if o.source~=nil then ready.primary=o.source end
  if o.target~=nil then ready.reserve=o.target end
  -- a12-51: the primary is proven by health; recovery_ready(primary) is false while the reserve group is not SETTLED (real coupling)
  local B={policy=function() return {settings={}} end,
           health=function(id) local r=ready[id];if r=='raise' then error('probe',0) end;return r end,
           recovery_ready=function(id) if id=='primary' then return false end;local r=ready[id];if r=='raise' then error('probe',0) end;return r end}
  if o.writer~=nil then B.writer_unresolved=function() return o.writer end else B.writer_unresolved=function() return false end end
  local env={backend=B,run={clock=function() return clock end}}
  pair.cleanup_bound_last={at=o.last}
  local value={phase=o.phase or 'HELD-ON-RESERVE',reason=o.reason or 'RESERVE-NOT-CONNECTED',source='primary',target='reserve'}
  local state={order={'b','a'},server_change=o.server_change}
  local context={session_order={'b','a'},primary_order={'a','b'}}
  if o.nocontext then context=nil end
  local ok,result=pcall(pair.cleanup_bound_due,env,state,value,context,o.stop_revision,o.quick)
  for k,v in pairs(saved) do pair[k]=v end
  pair.policy.role,pair.policy.current_role=saved_role,saved_current
  pair.cleanup_bound_last={}
  t.eq(ok,true,'never raises')
  return result
end

t.test('T1 cleanup_bound_due after the bound',function()
  t.eq(due(),95);t.eq(due({up=170}),90,'exactly the bound')
  t.eq(due({current='source'}),95,'-49 fillers: the live order on the primary')
  t.eq(due({wanted='source'}),95,'a12-51 (H2): a session started on the primary (session order role source)')
end)

t.test('T2 cleanup_bound_due: each point false on its own',function()
  local cases={
    {'age 89 s',{up=169}},{'no own carry',{marker={own=false,carrier='primary',own_at=80}}},
    {'carrier is neither source nor target',{marker={own=true,carrier='other',own_at=80}}},
    {'a12-52 carrier is the target, the target not healthy',{marker={own=true,carrier='reserve',own_at=80}}},{'no marker',{marker=false}},
    {'own_at missing',{marker={own=true,carrier='primary'}}},{'own_at negative',{marker={own=true,carrier='primary',own_at=-1}}},
    {'own_at nan',{marker={own=true,carrier='primary',own_at=0/0}}},{'owner stop',{owner=true}},{'quick',{quick=true}},
    {'stop revision',{stop_revision=7}},{'no context',{nocontext=true}},{'phase COMMITTED',{phase='COMMITTED'}},
    {'reason SOURCE-NOT-VERIFIED',{reason='SOURCE-NOT-VERIFIED'}},{'current role unknown',{current='none'}},
    {'no session mark',{live=false}},{'server change',{server_change={}}},
    {'source not ready',{source=false}},{'source probe raises',{source='raise'}},{'reserve ready',{target=true}},
    {'writer unresolved',{writer=true}},{'paced after a try',{last=150}},
  }
  for _,case in ipairs(cases) do t.eq(due(case[2]),nil,case[1]) end
  t.eq(due({last=100}),95,'a try 75 s ago no longer paces')
end)

-- a12-51 T10 (-50 stand 18.11 02:18-02:23): the real journal context and the REAL P.role (the harness session order is the primary's:
-- role 'source'), recovery_ready false for BOTH ids (the reserve's vendor group not SETTLED), health true only for the primary.
-- Python twin: test_a1250_cleanup_bound.py RealCouplingT10
t.test('T10 cleanup_bound_due: the real coupling of recovery_ready, the real P.role; the trace names the blocker',function()
  with_logs(function(lines)
    local env=t.env();local value=held(env)
    local context=pair.policy.metadata(value)
    local state={order=canon.array(context.session_order),phase='HELD'}
    local keep={}
    for _,k in ipairs({'carry_marker','carry_session_live','owner_stop'}) do keep[k]=pair[k] end
    local carrier=value.source
    pair.carry_marker=function() return {own=true,carrier=carrier,own_at=80} end
    pair.carry_session_live=function() return true end
    pair.owner_stop=function() return false end
    local clock=175
    env.run.clock=function() return clock end
    env.backend.writer_unresolved=function() return false end
    env.backend.policy=function() return {settings={}} end
    local healthy,reserve=true,false
    env.backend.recovery_ready=function(id) if id==value.target then return reserve end;return false end
    env.backend.health=function(id) return id==value.source and healthy end
    pair.cleanup_bound_last={};pair.bound_why={}
    local ok,err=pcall(function()
      t.eq(pair.policy.role(context,state.order),'source','the stand: a session started on the primary')
      t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),95,'fires although recovery_ready(primary) is false')
      t.eq(#lines,0)
      healthy=false
      t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),nil)
      t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: SOURCE-NOT-HEALTHY')
      clock=180;t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),nil);t.eq(#lines,1,'same tag within 60 s')
      healthy=true;reserve=true;clock=181
      t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),nil);t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: RESERVE-READY (the usual return)')
      reserve=false;carrier='other';clock=182
      t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),nil);t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: CARRY own=true carrier=other')
      local n=#lines;carrier=value.source;clock=169
      t.eq(pair.cleanup_bound_due(env,state,value,context,nil,false),nil,'under the bound');t.eq(#lines,n,'too early is silent')
    end)
    for k,v in pairs(keep) do pair[k]=v end
    pair.cleanup_bound_last={};pair.bound_why={}
    if not ok then error(err,0) end
  end)
end)

t.test('carry_rollback_done: only this boot\'s rolled-back tx',function()
  local env=t.env()
  local boot=pair.carry_boot_id
  pair.carry_boot_id=function() return 'b1' end
  local ok,err=pcall(function()
    t.eq(pair.carry_rollback_done(env,{phase='ROLLED-BACK',tx='t1'}),false,'no mark')
    ctl.write_json(env.run,env.runtime..'/'..pair.CARRY_ROLLBACK_FILE,canon.object({boot_id='b1',tx='t1'}))
    t.eq(pair.carry_rollback_done(env,{phase='ROLLED-BACK',tx='t1'}),true)
    t.eq(pair.carry_rollback_done(env,{phase='ROLLED-BACK',tx='t2'}),false,'another tx')
    t.eq(pair.carry_rollback_done(env,{phase='RESTORING',tx='t1'}),false,'a rollback phase is carry_rollback_live')
    t.eq(pair.carry_rollback_done(env,{phase='COMMITTED',tx='t1'}),false)
    t.eq(pair.carry_rollback_done(env,{phase='ROLLED-BACK',tx=''}),false)
    t.eq(pair.carry_rollback_done(env,nil),false)
    pair.carry_boot_id=function() return 'b2' end
    t.eq(pair.carry_rollback_done(env,{phase='ROLLED-BACK',tx='t1'}),false,'another boot')
  end)
  pair.carry_boot_id=boot
  if not ok then error(err,0) end
end)

t.test('rollback_carry_table accepts the own carry after this boot\'s rollback closed the journal',function()
  local keys={'carry_journal_phase','carry_rollback_live','carry_rollback_done','carry_session_live','carry_marker'}
  local orig={};for _,k in ipairs(keys) do orig[k]=pair[k] end
  local ok,err=pcall(function()
    pair.carry_journal_phase=function() return true,'ROLLED-BACK',{phase='ROLLED-BACK',tx='t1'} end
    pair.carry_rollback_live=function() return false end
    local marker={own=true,own_table='5100',carrier='A',dev='wgclient1'}
    pair.carry_marker=function() return marker end
    for _,row in ipairs({{true,false,'5100'},{false,false,nil},{false,true,'5100'}}) do
      pair.carry_rollback_done=function() return row[1] end
      pair.carry_session_live=function() return row[2] end
      t.eq(pair.rollback_carry_table({}),row[3])
    end
    pair.carry_rollback_done=function() return true end;pair.carry_session_live=function() return false end
    marker={own=false,own_table='5100'}
    t.eq(pair.rollback_carry_table({}),nil,'no active own carry')
  end)
  for _,k in ipairs(keys) do pair[k]=orig[k] end
  if not ok then error(err,0) end
end)

t.test('cleanup_kernel_refused names the site once and asks the bounded rebuild, never raises',function()
  local calls={};local rebuild,site=pair.skeleton_rebuild,pair.kernel_site_log
  pair.skeleton_rebuild=function(_,why) calls[#calls+1]='rebuild:'..why;return false end
  pair.kernel_site_log=function(kernel) calls[#calls+1]='site:'..tostring(kernel.site);return true end
  local ok,err=pcall(function()
    t.eq(pair.cleanup_kernel_refused({backend={attest_policy=function() return {verified=false,site='rules-source-prior:5000'} end}}),false)
    t.eq(calls,{'site:rules-source-prior:5000','rebuild:cleanup'})
    calls={}
    pair.skeleton_rebuild=function() error('x',0) end
    t.eq(pair.cleanup_kernel_refused({backend={attest_policy=function() error('y',0) end}}),false)
  end)
  pair.skeleton_rebuild,pair.kernel_site_log=rebuild,site
  if not ok then error(err,0) end
end)

t.run()
