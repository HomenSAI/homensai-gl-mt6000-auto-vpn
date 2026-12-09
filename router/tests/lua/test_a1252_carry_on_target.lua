-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-52 CARRY-ON-TARGET (-51 stand 18.11 05:05-05:16, P1.1 nt10-plugp13805): the own carry on the session target (the OpenVPN reserve)
-- that GL's vendor view never calls connected. The real journal context (session order the reserve's, role target), the REAL P.role and
-- current_role, the REAL rollback.release_unready_reserve on the harness backend, recovery_ready false for BOTH ids, health true only for
-- the reserve. Python twin: tests/test_a1252_carry_on_target.py
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local T=require('transaction')
local durable=require('durable')

local function held_on_target(env)
  T.attempt(env,env.backend.selection,env.run.wall()+3600,false,{control_revision=env.revision,pair_session_order=canon.array({'r1','r2'}),
    probe_evidence=canon.object({source_streak_met=true,reserve_streak_met=true,required_failures=3,required_successes=2}),on_dispatch=function() end})
  local value=t.journal(env)
  t.eq(value.phase,'COMMITTED')
  value.phase='HELD-ON-RESERVE';value.reason='RESERVE-NOT-CONNECTED'
  -- the stand: the session order is the reserve's (the order the held journal already routes by)
  local after={};for i,x in ipairs(value.after) do after[i]=x end
  value.pair_transition.session_order=canon.array(after)
  T.journal_write(env,value)
  return t.journal(env)
end

local function scenario(o,fn)
  o=o or {}
  local lines={};local log=durable.log
  durable.log=function(line) lines[#lines+1]=line end
  local keep={}
  for _,k in ipairs({'carry_marker','carry_session_live','owner_stop'}) do keep[k]=pair[k] end
  local ok,err=pcall(function()
    local env=t.env();local value=held_on_target(env)
    local context=pair.policy.metadata(value)
    local order=context.session_order
    if o.order=='primary' then order=context.primary_order end
    local state={order=canon.array(order),phase='HELD'}
    t.eq(pair.policy.current_role(value),'target')
    local s={carrier=value.target,healthy=true,ready=false,owner=false,clock=175,live=true}
    pair.carry_marker=function() return {own=true,carrier=s.carrier,own_at=80} end
    pair.carry_session_live=function() return s.live end
    pair.owner_stop=function() return s.owner end
    env.run.clock=function() return s.clock end
    env.backend.writer_unresolved=function() return false end
    env.backend.policy=function() return {settings={}} end
    s.asked={}
    env.backend.recovery_ready=function(id) if id==value.target then return s.ready end;return false end
    env.backend.health=function(id) s.asked[#s.asked+1]=id;if id==value.target then return s.healthy end;return false end
    pair.cleanup_bound_last={};pair.bound_why={};pair.bound_on={}
    -- the cleanup's own sequence: cleanup_bound_due, then (when due) cleanup_bound_release
    s.run=function(stop_revision,quick)
      local age=pair.cleanup_bound_due(env,state,value,context,stop_revision,quick)
      local closed=nil
      if age~=nil then closed=pair.cleanup_bound_release(env,state,value,age) end
      return age,closed
    end
    fn(env,value,context,state,s,lines)
  end)
  durable.log=log
  for k,v in pairs(keep) do pair[k]=v end
  pair.cleanup_bound_last={};pair.bound_why={};pair.bound_on={}
  if not ok then error(err,0) end
end

t.test('T11 fires on the healthy target and closes without moving the traffic',function()
  scenario({},function(env,value,context,state,s,lines)
    t.eq(pair.policy.role(context,state.order),'target')
    env.backend.guard_calls={}
    local before_kernel=table.concat(env.backend.kernel,',')
    local age,closed=s.run(nil,false)
    t.eq(age,95);t.eq(closed,true)
    local now=t.journal(env)
    t.eq(now.phase,'ROLLED-BACK');t.eq(now.reason,'PAIR-CLEANUP-BOUND');t.eq(now.kernel_policy_verified,false)
    t.eq(table.concat(now.restored_order,','),table.concat(value.after,','),'the order that already routes to the carrier')
    t.eq(table.concat(env.backend.kernel,','),table.concat(context.session_order,','))
    t.eq(before_kernel,table.concat(context.session_order,','),'the kernel was on that order already')
    t.eq(env.backend.guard_calls,{'vpn-only'})
    for _,id in ipairs(s.asked) do t.eq(id,value.target,'only the carrier is probed') end
    local found=0
    for _,line in ipairs(lines) do
      if string.find(line,'^PAIR%-CLEANUP%-BOUND%-TARGET: CARRY%-ON%-TARGET reserve not connected in the vendor view after 95 s of own carry on the healthy reserve ') then found=found+1 end
      t.eq(string.find(line,'^PAIR%-CLEANUP%-BOUND%-WAIT'),nil,'no wait line on the pass that fires')
    end
    t.eq(found,1)
    t.eq(pair.bound_on.role,nil,'the carrier role is spent by the release')
  end)
end)

t.test('T11 an unhealthy target never releases',function()
  for _,health in ipairs({false,'unknown'}) do
    scenario({},function(env,value,context,state,s,lines)
      if health=='unknown' then s.healthy=nil else s.healthy=health end
      local age=s.run(nil,false)
      t.eq(age,nil);t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
      t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: CARRY-ON-TARGET target not healthy')
    end)
  end
end)

t.test('T11 a reserve GL already calls ready takes the usual return',function()
  scenario({},function(env,value,context,state,s,lines)
    s.ready=true
    t.eq(s.run(nil,false),nil);t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
    t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: RESERVE-READY (the usual return)')
  end)
end)

t.test('T11 the owner Stop wins',function()
  for _,c in ipairs({{7,false,false},{nil,true,false},{nil,false,true},{nil,false,'unknown'}}) do
    scenario({},function(env,value,context,state,s,lines)
      if c[3]=='unknown' then s.owner=nil else s.owner=c[3] end
      t.eq(s.run(c[1],c[2]),nil);t.eq(#s.asked,0,'no probe');t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
    end)
  end
end)

t.test('T11 a12-53: the target branch has no role check of its own (X1 review 1.1b, the reason implies role target)',function()
  -- reason RESERVE-NOT-CONNECTED is written only for a restore order of role target, so the a12-52 role check was always true; the
  -- branch no longer reads the role at all (a role reader that raises changes nothing), and the target close writes no bound_carry
  scenario({},function(env,value,context,state,s,lines)
    local role=pair.policy.role
    pair.policy.role=function(c,order)
      if order==state.order then error('the target branch must not read the session order role') end
      return role(c,order)
    end
    local ok,age,closed=pcall(s.run,nil,false)
    pair.policy.role=role
    t.eq(ok,true,tostring(age));t.eq(age,95,table.concat(lines,"|"));t.eq(closed,true)
    local now=t.journal(env)
    t.eq(now.phase,'ROLLED-BACK');t.eq(now.bound_carry,nil,'carrier target: no bound_carry')
  end)
end)

t.test('T11 a12-53: the writer refuses an order not routing to the carrier',function()
  -- a crafted session order of the primary (role source) with the carry on the healthy reserve: refused in
  -- rollback.release_unready_reserve before any reorder/apply (the role check moved there from cleanup_bound_check)
  scenario({order='primary'},function(env,value,context,state,s,lines)
    t.eq(pair.policy.role(context,state.order),'source')
    local before_kernel=table.concat(env.backend.kernel,',')
    local age,closed=s.run(nil,false)
    t.eq(age,95);t.eq(closed,false);t.eq(t.journal(env).phase,'HELD-ON-RESERVE')
    t.eq(table.concat(env.backend.kernel,','),before_kernel,'the kernel order is untouched')
    t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-RETRY: CARRY-ON-TARGET restore order role=source does not route to the carrier; the journal stays HELD-ON-RESERVE')
  end)
end)

t.test('T11 cheap conditions still hold; the primary carry path is unchanged',function()
  scenario({},function(env,value,context,state,s,lines)
    s.clock=169;t.eq(s.run(nil,false),nil,'age 89 s')
    s.clock=175;s.live=false;t.eq(s.run(nil,false),nil,'no session mark')
    s.live=true;s.carrier='other';t.eq(s.run(nil,false),nil,'carrier unknown')
    t.eq(lines[#lines],'PAIR-CLEANUP-BOUND-WAIT: CARRY own=true carrier=other')
    pair.cleanup_bound_last={at=150};s.carrier=value.target;t.eq(s.run(nil,false),nil,'paced after a try')
    pair.cleanup_bound_last={}
    s.carrier=value.source
    env.backend.health=function(id) s.asked[#s.asked+1]=id;return id==value.source end
    s.asked={}
    local age,closed=s.run(nil,false)
    t.eq(age,95);t.eq(closed,true)
    for _,id in ipairs(s.asked) do t.eq(id,value.source,'the -51 path probes the primary only') end
    t.eq(string.find(lines[#lines],'^PAIR%-CLEANUP%-BOUND: reserve not ready after 95 s of own carry on the healthy primary ')~=nil,true,lines[#lines])
    t.eq(t.journal(env).bound_carry,value.source,'a12-53: the source-carrier close names its carrier')
  end)
end)

t.run()
