-- lane_audit.lua (lanes completeness audit, read only). The cases are shared with tests/test_lane_audit.py
-- (tests/lane_audit_cases.json): Lua and Python return the same findings.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local A=require('lane_audit')
local L=require('lanes')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../lane_audit_cases.json'))

-- canonical text of both sides (canon sorts keys)
local function same(actual,expect,name)
  local a,e=canon.encode(actual==nil and NULL or actual),canon.encode(expect)
  if a~=e then error((name or '?')..'\n  got    '..a..'\n  expect '..e,0) end
end

t.test('country_of',function() for _,c in ipairs(CASES.country_of) do same(A.country_of(c.endpoint,c.places),c.expect,c.name) end end)
t.test('audit',function() for _,c in ipairs(CASES.audit) do same(A.audit(c.view,c.places),c.expect,c.name) end end)
t.test('junk never raises',function()
  local views={NULL,5,'x',true,canon.array({}),canon.object({}),{lanes=5},{lanes={NULL,5,{lane_id=1,protocols=7}}},
    {lanes={{lane_id=1,protocols={{protocol='wireguard',servers={{endpoint=NULL},{endpoint={}}}}}}}},
    {lanes={{lane_id=0/0,protocols={}}}},{lanes={{lane_id=1e20}}}}
  for _,v in ipairs(views) do
    for _,places in ipairs({NULL,5,'x',canon.array({'a'}),{x=5},{a={'UA'}}}) do
      t.truthy(type(A.audit(v,places))=='table','table')
    end
  end
  t.truthy(type(A.audit())=='table','no arguments')
  t.eq(A.country_of({a=1},{}),'')
end)
t.test('audit reads the real lanes view',function()
  local cases=canon.decode(read_file(t.here..'/../lanes_cases.json'))
  local c=cases.view[1]
  local view=L.view(c.picked,c.settings,c.status,c.now)
  local hosts={['de1550.nordvpn.com']='DE',['berlin.de.wg.nordhold.net']='DE',['185.1.1.16']='DE',['185.1.1.11']='DE',['185.1.1.20']='DE'}
  t.eq(#A.audit(view,hosts),0)
  local split={['de1550.nordvpn.com']='DE',['berlin.de.wg.nordhold.net']='DE',['185.1.1.16']='PL',['185.1.1.11']='PL',['185.1.1.20']='PL'}
  local out=A.audit(view,split)
  t.eq(#out,1);t.eq(out[1].lane,5841);t.eq(out[1].code,'LANE-PROTOCOLS-DIFFERENT-COUNTRIES')
  t.eq(out[1].country,'DE');t.eq(out[1].protocol,'openvpn')
end)

t.run()
