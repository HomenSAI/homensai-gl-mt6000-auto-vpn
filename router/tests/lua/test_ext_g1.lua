-- External causes, groups B / G / F: the Lua twins (ext_isp.lua, ext_devices.lua, ext_sites.lua) replay every shared case of
-- router/tests/ext_g1_cases.json and must give the Python findings byte-for-byte (canonical JSON); garbage events are ignored;
-- the rings stay bounded. Python twin: tests/test_ext_g1.py.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local canon=t.canon
local MODULES={isp=require('ext_isp'),devices=require('ext_devices'),sites=require('ext_sites')}

local function read_file(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local CASES=canon.decode(read_file(t.here..'/../ext_g1_cases.json'))

for _,c in ipairs(CASES.cases) do
  t.test('case '..c.name,function()
    local mod=MODULES[c.module];local state=mod.new_state()
    for _,e in ipairs(c.events) do mod.observe(state,e) end
    local got=mod.detect(state,c.now)
    t.eq(canon.encode(got),canon.encode(c.findings))
  end)
end

t.test('garbage events are ignored',function()
  for _,mod in pairs(MODULES) do
    local state=mod.new_state()
    for _,e in ipairs({1,'x',{},{kind='pass'},{kind='pass',t=-1},{kind='pass',t=true},{kind='nope',t=5},
                       {kind='pass',t=5,status={},health='x',picked=7,auth_recent=canon.object({})},
                       {kind='check_result',t=5,verdict='ok'}}) do mod.observe(state,e) end
    t.eq(#mod.detect(state,10),0)
  end
end)

t.test('rings stay bounded',function()
  for _,c in ipairs(CASES.cases) do
    local mod=MODULES[c.module];local state=mod.new_state()
    for i=0,1999 do
      for _,e in ipairs(c.events) do
        local copy={};for k,v in pairs(e) do copy[k]=v end;copy.t=e.t+i
        mod.observe(state,copy)
      end
    end
    for _,v in pairs(state) do if type(v)=='table' and v[1]~=nil and v[1].t then t.truthy(#v<=32) end end
    mod.detect(state,c.now+2000)
  end
end)

t.run()
