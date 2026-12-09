-- lanes.lua and the lanes discovery of server_pick.lua (mode 1 step 1, read only). The cases are shared with
-- tests/test_lanes.py (tests/lanes_cases.json): Lua and Python build the same proposal and ladder statistics.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local S=require('server_pick')
local L=require('lanes')
local NULL=canon.null

local function read_file(path) local f=assert(io.open(path,'rb'));local text=f:read('*a');f:close();return text end
local CASES=canon.decode(read_file(t.here..'/../lanes_cases.json'))

-- canonical text of both sides (canon sorts keys; nil and null both encode as null inside objects)
local function same(actual,expect,name)
  local a,e=canon.encode(actual==nil and NULL or actual),canon.encode(expect)
  if a~=e then error((name or '?')..'\n  got    '..a..'\n  expect '..e,0) end
end

-- the uci tables of server_pick.parse_uci are plain Lua tables: decode the case's JSON into plain tables
local function plain(v)
  if v==NULL then return nil end
  if type(v)~='table' then return canon.number(v) or v end
  local out={};for k,x in pairs(v) do out[k]=plain(x) end
  return out
end

t.test('rule_of',function() for _,c in ipairs(CASES.rule_of) do same(S.rule_of(plain(c.section),c.lists),c.expect,c.name) end end)
t.test('djb2',function() for _,c in ipairs(CASES.djb2) do same(S.djb2(c.text),c.expect,c.text) end end)
t.test('provider',function()
  for _,c in ipairs(CASES.provider) do same(S.provider(plain(c.uci),c.protocol,plain(c.group)),c.expect,c.name) end
end)
t.test('view',function()
  for _,c in ipairs(CASES.view) do same(L.view(c.picked,c.settings,c.status,c.now),c.expect,c.name) end
end)
t.test('check_targets (a12-57 W2)',function()
  for _,c in ipairs(CASES.check_targets) do same(L.check_targets(c.picked,c.settings,c.rows),c.expect,c.name) end
  local c=CASES.view[#CASES.view]
  local out=L.view(c.picked,c.settings,c.status,c.now)
  local states={}
  for _,lane in ipairs(out.lanes) do for _,p in ipairs(lane.protocols) do states[p.interface]=p.state end end
  t.eq(states.wgclient2,'down');t.eq(states.ovpnclient3,'up');t.eq(states.wgclient1,'up')
  local row=L.check_row('wgclient2',{time=5,code=NULL,rtt_ms=3.5,exit_ip='1.2.3.4',device='wgclient2'})
  same(row,{interface='wgclient2',time=5,code=NULL,rtt_ms=3.5},'check_row')
end)
t.test('a job publishes rule and provider of each tunnel, endpoint of each candidate',function()
  local uci=table.concat({
    "route_policy.a=rule","route_policy.a.tunnel_id='5841'","route_policy.a.via_type='wireguard'","route_policy.a.via='wgclient1'",
    "route_policy.a.group_id='10004'","route_policy.a.peer_id='2002'","route_policy.a.profiles='/etc/vpn_profiles.d/profile5841'",
    "route_policy.a.enabled='1'","route_policy.a.killswitch='1'","route_policy.a.to_type='domain'","route_policy.a.to='bank.example' 'a.example'",
    "wireguard.group_10004=groups","wireguard.group_10004.group_name='NordVPN'",
    "wireguard.peer_2002=peers","wireguard.peer_2002.name='de1550.nordvpn.com'",""},'\n')
  local files={['/etc/vpn_profiles.d/profile5841']='10004_2002\n'}
  local io_={runtime='/run',read=function(p) return files[p] end,write=function(p,x) files[p]=x;return true end,
    exec=function(argv) if argv[1]=='uci' and argv[5]=='route_policy' then return 0,uci end;return 1,'' end}
  local result=S.job(io_,{enabled=false},1000)
  local row=result.tunnels[1]
  same(row.rule,S.rule_of(S.parse_uci(uci).route_policy.a),'rule')
  t.eq(row.rule.kind,'targets');t.eq(row.rule.to_count,2);t.eq(row.provider,'NordVPN')
  t.eq(row.candidates[1].endpoint,'de1550.nordvpn.com')
  local projected=S.project(canon.decode(files['/run/server-pick.json']))
  t.eq(projected.tunnels[1].rule.signature,row.rule.signature);t.eq(projected.tunnels[1].provider,'NordVPN')
  t.truthy(not string.find(files['/run/server-pick.json'],'bank.example',1,true),'selectors never published')
end)

t.run()
