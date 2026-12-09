-- a12-38 (owner decisions 16.11.2026): the default return policy hold_reserve ("keep the working channel") and the third setting
-- priority_channel + priority_member; pair.recovery_normalized / priority_role / returns_primary / keeps_reserve / return_rule
-- 'priority' / priority_room / priority_paused. Python twin: tests/test_priority_channel.py (priority_channel_cases.json); the journal
-- decisions are the shared rescue_stable_cases.json (tests/lua/test_rescue_stable.lua).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local ctl=require('auto_control')

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../priority_channel_cases.json'))

t.test('a12-38: the default is hold_reserve, an explicit choice is kept (shared cases)',function()
  for _,case in ipairs(CASES.normalized) do
    local got=pair.recovery_normalized(case.settings)
    t.eq({got.return_policy,got.priority_member},{case.expect.return_policy,case.expect.priority_member},case.name)
  end
end)

t.test('a12-38: roles of the three policies',function()
  local function n(s) return pair.recovery_normalized(canon.object(s)) end
  t.eq(pair.priority_role(n({})),nil);t.eq(pair.priority_role(n({recovery_return_policy='healthy_primary'})),nil)
  t.eq(pair.priority_role(n({recovery_return_policy='priority_channel'})),'source')
  t.eq(pair.priority_role(n({recovery_return_policy='priority_channel',recovery_priority_member='reserve'})),'target')
  t.eq(pair.returns_primary(n({recovery_return_policy='healthy_primary'})),true)
  t.eq(pair.returns_primary(n({recovery_return_policy='priority_channel'})),true)
  t.eq(pair.keeps_reserve(n({})),true)
  t.eq(pair.keeps_reserve(n({recovery_return_policy='priority_channel',recovery_priority_member='reserve'})),true)
  t.eq(pair.boot_keeps_primary(n({})),true)
  t.eq(pair.boot_keeps_primary(n({recovery_return_policy='priority_channel',recovery_priority_member='reserve'})),false)
end)

t.test('a12-38: the priority rule is the short check, no hold, no model gate',function()
  local ready,gate=pair.return_rule(canon.object({recovery_primary_stable='300'}),'priority',600)
  t.eq(ready.rescue_return,true);t.eq(gate,false);t.eq(pair.stable_seconds(ready),10)
  t.eq(pair.PRIORITY_REASON,'PRIORITY-CHANNEL-HEALTHY');t.eq(pair.PRIORITY_LIMIT,'PRIORITY-CHANNEL-LIMIT')
end)

t.test('a12-38: priority_room - 3 switches per 15 min pause, an unreadable ledger pauses',function()
  local env=t.env()
  local now=env.run.wall()
  local function ledger(ages)
    local events={};for i,a in ipairs(ages) do events[i]=canon.float(now-a) end
    ctl.write_json(env.run,env.persist..'/pair-auto-budget.json',canon.object({events=canon.array(events)}))
  end
  ledger({60,300,600});t.eq(pair.priority_room(env,canon.object({}),now),false)
  ledger({60,300});t.eq(pair.priority_room(env,canon.object({}),now),true)
  ledger({60,300,901});t.eq(pair.priority_room(env,canon.object({}),now),true,'the oldest left the window')
  ledger({60,300,600});t.eq(pair.priority_room(env,canon.object({recovery_attempt_limit='4'}),now),true)
  env.run.fs.write_atomic(env.persist..'/pair-auto-budget.json','{bad')
  t.eq(pair.priority_room(env,canon.object({}),now),false,'an unreadable ledger pauses')
end)

t.test('a12-38: priority_paused only when a move would go',function()
  t.eq(pair.priority_paused(nil,false,true,false,true),false)
  t.eq(pair.priority_paused('source',true,true,false,true),false)
  t.eq(pair.priority_paused('source',false,true,false,true),true)
  t.eq(pair.priority_paused('source',false,false,true,true),false)
  t.eq(pair.priority_paused('target',false,false,true,true),true)
  t.eq(pair.priority_paused('target',false,false,true,false),false)
end)

t.run()
