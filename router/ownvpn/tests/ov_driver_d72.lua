-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the cases of ov_cases_d72.json (a12-72d, findings O1-O6 of the first real stage V run of the own VPN module: the filter / raw
-- chains of the iptables backend, the chrony clock fact, the GL command deadlines, the skip of a just failed server) on the Lua twin and
-- prints the answers as JSON (test_ov_d72.py compares them with the Python reference).
-- usage: lua5.1 ov_driver_d72.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local K=require('ov_kernel')
local H=require('ov_health')
local P=require('ov_plan')
local E=require('ov_exec')
local Ctl=require('ov_ctl')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end

local FN={
  ['kernel.ipt_meta']=function(t) return nul(K.ipt_meta(t)) end,
  ['kernel.observe']=K.observe,
  ['plan.ipt_scripts']=function() return {hooks=P.IPT_HOOKS,unhook=P.IPT_UNHOOK,delete=P.IPT_DELETE,remove=P.IPT_REMOVE} end,
  ['health.chrony_synced']=function(t) return nul(H.chrony_synced(t)) end,
  ['health.wall_plausible']=function(w) return H.wall_plausible(w) end,
  ['exec.cmd_timeout']=function(argv) return E.cmd_timeout(argv) end,
  ['ctl.after']=Ctl.after,
}

local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=json.decode(raw).cases
local out={}
for i,c in ipairs(cases) do
  local n=#c.args  -- counted BEFORE the nulls are stripped (a trailing null is an argument)
  local args=strip(c.args)
  local ok,res=pcall(FN[c.fn],(table.unpack or unpack)(args,1,n))
  if not ok then res={error=tostring(res)} end
  out[i]={name=c.name,out=res}
end
print(json.encode(out))
