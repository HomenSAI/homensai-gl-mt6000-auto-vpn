-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- R31 docker OpenWrt bench, the LUA executor twin with its real router io (plain_lane_apply.router_io) INSIDE the OpenWrt
-- container (see plain_bench.py for the container). Usage: lua plain_bench.lua add|remove <lane>|pass|verify <mode>
package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local PL=require('plain_lanes')
local KS=require('plain_killswitch')
local PO=require('plain_owned')
local PA=require('plain_lane_apply')
local io_=PA.router_io()
local ROWS=canon.decode('[{"id":"wireguard:hw1","protocol":"wireguard","interface":"hw1","name":"hw1","administrative_state":"enabled","code":null}]')
local L1=canon.decode('{"lane_id":"L1","purpose":"TV","selector":{"kind":"devices","macs":["aa:bb:cc:dd:ee:01"],"ips":["192.168.1.50"]},"dns":{"resolvers":["9.9.9.9"]},"chain":{"p1":{"protocol":"wireguard","servers":["wireguard:hw1"]}}}')
local L3=canon.decode('{"lane_id":"L3","purpose":"Bank","selector":{"kind":"dest","cidrs":["203.0.113.0/24"],"domainsets":["example.com"]},"dns":{"resolvers":["149.112.112.10"]},"accept_residual":true,"chain":{"p1":{"protocol":"wireguard","servers":["wireguard:hw1"]}}}')

local function env()
  local t=io_.texts()
  local ctx=PA.ctx_from(t)
  local servers=PO.servers_from_rows(ROWS,PA._sections(t.network))
  return servers,ctx
end
local cmd=arg[1]
local servers,ctx=env()
if cmd=='add' then
  print(canon.encode(PA.add(io_,L1,servers,ctx)));print(canon.encode(PA.add(io_,L3,servers,ctx)))
elseif cmd=='remove' then print(canon.encode(PA.remove(io_,arg[2],servers,ctx,true)))
elseif cmd=='pass' then
  local rows=ROWS
  if arg[2]=='down' then rows=canon.decode('[{"id":"wireguard:hw1","protocol":"wireguard","interface":"hw1","name":"hw1","administrative_state":"enabled","code":"VPN-001"}]') end
  print(canon.encode(PA.monitor_pass(io_,rows,'/tmp/plain-bench.boot')))
elseif cmd=='verify' then
  local m=PA.model(PA.load_doc(io_),servers,ctx)
  local snap,r4,r6,o4,o6=io_.snapshot()
  print(canon.encode(KS.verify(snap,r4,r6,o4,o6,m,arg[2] or 'full')))
end
