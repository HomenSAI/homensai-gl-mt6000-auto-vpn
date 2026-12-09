-- a12-65 F1 / F7: the Lua twins replay tests/lane_identity_cases.json and tests/net_freeze_cases.json (generated from Python).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local L=require('lane_identity')
local N=require('net_freeze')
local NULL=canon.null
local function read_file(p) local f=assert(io.open(p,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../lane_identity_cases.json'))
local FREEZE=canon.decode(read_file(t.here..'/../net_freeze_cases.json'))
local NOW=CASES.now
local NL=string.char(10)
local function same(a,e,name) local x,y=canon.encode(a==nil and NULL or a),canon.encode(e);if x~=y then error(name..NL..'  got    '..x..NL..'  expect '..y,0) end end
local function plain(v) if v==NULL then return nil end;return v end
local function copy(v) if v==NULL or v==nil then return nil end;return canon.decode(canon.encode(v)) end

t.test('identity and rebind_on (shared)',function()
  for i,c in ipairs(CASES.identity) do same(L.identity(plain(c.lane)),c.expect,'identity '..i) end
  for i,c in ipairs(CASES.rebind_on) do t.eq(L.rebind_on(plain(c.settings)),c.expect,'rebind_on '..i) end
end)
t.test('resolve (shared)',function()
  for _,c in ipairs(CASES.resolve) do same(L.resolve(copy(c.view),copy(c.settings),copy(c.memory),NOW),c.expect,c.name) end
end)
t.test('remember (shared)',function()
  for _,c in ipairs(CASES.remember) do same(L.remember(copy(c.memory),copy(c.view),copy(c.settings),NOW,copy(c.applied)),c.expect,c.name) end
end)
t.test('uci steps, apply, findings, public, log line (shared)',function()
  for _,c in ipairs(CASES.steps) do
    local s=L.uci_steps(copy(c.plan),copy(c.settings),'/var/run/homensai-vpn/lane-rebind')
    local out=canon.array({});for i,a in ipairs(s) do out[i]=canon.array(a) end
    same(out,c.expect,c.name)
  end
  for _,c in ipairs(CASES.apply) do same(L.apply(copy(c.settings),copy(c.plan)),c.expect,c.name) end
  for _,c in ipairs(CASES.findings) do same(L.findings(copy(c.plan),copy(c.memory),copy(c.settings),NOW),c.expect,c.name) end
  for i,c in ipairs(CASES.public) do same(L.public(copy(c.plan)),c.expect,'public '..i) end
  for i,c in ipairs(CASES.log_line) do t.eq(L.log_line(c.remap),c.expect,'log '..i) end
end)
t.test('net_freeze plan (shared)',function()
  for _,c in ipairs(FREEZE.plan) do same(N.plan(c.enabled,copy(c.current),copy(c.saved)),c.expect,c.name) end
end)
t.run()
