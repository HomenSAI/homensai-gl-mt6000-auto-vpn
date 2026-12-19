-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-143 C: the Lua side of test_ov_lnote143.py.
--   OV_MAIN_LIB=1 lua5.1 ov_driver_lnote143.lua <lua dir>   stdin {op, conf, ram, steps, model, lcfg}
--   op 'tick': every step = one REAL App:cmd_tick (the world edges and the decisions stubbed as in the py twin) -> [[said lines] | null, ...]
--   op 'flag': every step = one App:ovpn_action of v3 whose executor answers the step -> [[App.ovquiet after it, lines said], ...]
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local Ctl=require('ov_ctl')
local PC=require('ov_provctl')
local OPD=require('ov_ovprobed')
local LD=require('ov_lossd')
local codes=require('ov_codes')
local C=codes.code
local a=A.new(case.conf,case.ram,function() end)
local said={}
a.say=function(_,code,fields)
  local f={}
  for _,kv in ipairs(fields or {}) do if kv[2]~=nil then f[#f+1]={kv[1],kv[2]} end end
  said[#said+1]={code,f}
end
local cur=nil
a.ov={v3={dev=nil,restart=function() return strip(cur) end,switch=function() return strip(cur) end,wan_restored=function() end}}
a.ov_step=function(_,_,_,_,fn) return fn() end
a.ovpn_ep=function() end
a.ovpn_claim=function() return false end
a.wan_up=function() return true end
local out={}
if case.op=='flag' then
  for i,r in ipairs(case.steps) do
    said={}
    cur=r
    a.ovquiet=false
    a:ovpn_action({['do']='restart',tunnel='v3',code=C('OWN-TUNNEL-RESTART')},{},300*i,{},{tunnels={},channels={}})
    local q=json.null  -- -142: no such flag
    if type(a.ovquiet)=='boolean' then q=a.ovquiet end
    out[#out+1]={q,#said}
  end
  io.write(json.encode(out),'\n')
  return
end
-- op 'tick': the edges of the world (see py run_py)
local clock=0
a.ctx.clock=function() return clock end
a.ctx.wall=function() return 1.8e9+clock end
a.ctx.sleep=function() end
a.ctx.run=function() return 0,'','' end
local id=function(_,x) return x end
local none=function() end
a.mode=function() return 'on' end
a.mode_allowed=function() return {ok=true,bad=false} end
a.model=function() return strip(case.model) end
a.own_sync=none
a.own_purge=id
a.tick_guard=function() return {code=C('OWN-PLAN-NOOP'),observed={links={}},handshakes={}},false end
a.tick_gate=function() return nil end
a.frozen=false
a.walk_restore=none
a.walk_reage=id
a.walk_freeze=id
a.prov_attach=function(_,full,m) return full,m end
a.ovpn_countries=function() return {} end
a.settings_changed=function() return false end
a.direct_note=none;a.nets_note=none;a.wan_note=none
a.lanes_sync=function() return {} end
a.dns_ensure=none
a.lanes_cfg=function() return strip(case.lcfg) end
a.probe_many=function() return {} end
a.ovpn_probe=function() return {} end
a.ovpn_settle=id
a.ovpn_dev_follow=none
a.rx_window=function() return {} end
a.clock_synced=function() return true end
a.judge_tick=id
a.online_tick=id
a.analog_step=function(_,_,probes) return probes end
a.trans_observe=none
a.ping_note=none
a.own_gone=function() return {} end
a.manual_holds=function() return {} end
a.ovpn_probe_in=none
a.ovpn_next=function() return {v3=false} end
a.ovpn_waits=function() return {},{} end
a.ovpn_hosts_now=function() return {} end
a.ovpn_cap_facts=function() return nil end
a.ovpn_untried=function() return {} end
a.ovpn_flight=function() return {},{} end
a.ovpn_try=function() return {} end
a.ovpn_retry=function() return {} end
a.nl_observe=none
a.egress_write=none
a.walk_wan=function(_,_,st) return st end
a.owner_pick_take=function() return nil end
a.owner_walk_step=function() return nil end
a.own_leave=function(_,_,_,st,act) return st,act end
a.run_action=function(_,_,_,st) return st end  -- a WireGuard step: whatever it did, it was a real step
a.warm_step=function(_,_,st) return st end
a.test_step=function(_,_,st) return st end
a.ovpn_dns_devs=function() return nil end
a.dnsov=nil
a.walk_save=none
local la=nil
PC.decide_providers=function(_,st) return {['do']='none',code=C('OWN-PLAN-NOOP'),all_dead=false},st end
PC.lanes_view=function(m) return m end
PC.decide_lane_reserve=function(_,st) return nil,st end
Ctl.decide_lanes=function(_,st) return strip(la),st end
Ctl.hold_track=function(_,st) return st end
OPD.facts=none;OPD.step=none
LD.facts=function(_,_,st) return st end
LD.step=none
for _,s in ipairs(case.steps) do
  said={}
  clock=1000+s.now
  la=s.la
  cur=s.res
  if s.stale==true then a.ovquiet=true end  -- a pair step of this process left the flag on (see py)
  a:cmd_tick()
  out[#out+1]=#said>0 and said or json.null
end
io.write(json.encode(out),'\n')
