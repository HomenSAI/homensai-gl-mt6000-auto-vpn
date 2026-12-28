-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-143 B: the Lua side of test_ov_carried143.py CA-2 (see py_tick there: the same stubs, nothing of the decisions).
--   OV_MAIN_LIB=1 lua5.1 ov_driver_carried143.lua <lua dir>   stdin {conf, ram, model, observed, acts}
--   stdout [[ret, [said VPN-OWN-055 lines], ctl.json _note, [steps run]], ...] - one row per App:cmd_tick, decide_providers answers acts[i]
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local PC=require('ov_provctl')
local E=require('ov_exec')
local C=require('ov_codes').code
local app=A.new(case.conf,case.ram,function() end)
local said,ran={},{}
app.say=function(_,code,fields)
  if code~=C('OWN-ALL-DEAD') then return end
  local f={}
  for _,kv in ipairs(fields or {}) do if kv[2]~=nil then f[#f+1]={kv[1],kv[2]} end end
  said[#said+1]={code,f}
end
local clock=1000
app.ctx.clock=function() return clock end
app.ctx.wall=function() return 1.8e9+clock end
app.ctx.sleep=function() end
app.ctx.run=function() return 0,'','' end
app.mode=function() return 'on' end
app.mode_allowed=function() return {ok=true,bad=false} end
app.model=function() return deep(case.model) end
app.own_sync=function() return true end
app.own_purge=function(_,m) return m end
app.fw_backend=function() return 'nft' end
app.tick_gate=function() return nil end
app.kernel=function() return {code=C('OWN-PLAN-NOOP'),observed=deep(case.observed),handshakes={}} end
app.settings_changed=function() return false end
app.lanes_sync=function() return {} end
app.dns_ensure=function() end
app.probe_many=function() return {} end
app.wan_up=function() return true end
app.clock_synced=function() return true end
app.converge=function() return {phase='COMMITTED'} end
app.run_action=function(_,_,act,st) ran[#ran+1]={act['do'],act.tunnel};return st end
local cur
PC.decide_providers=function(_,st) return deep(cur),st end
local out={}
for i,a in ipairs(case.acts) do
  clock=clock+1
  cur=a
  said,ran={},{}
  local ret=app:cmd_tick()
  local ctl=E.read_json(app:r('ctl.json')) or {}
  local note=ctl._note
  if note==nil or note==json.null then note=json.null end
  out[i]={ret==nil and json.null or ret,said,note,ran}
end
io.write(json.encode(out),'\n')
