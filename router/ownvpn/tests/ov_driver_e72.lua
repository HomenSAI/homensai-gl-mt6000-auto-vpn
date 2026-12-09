-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the cases of ov_cases_e72.json (a12-72e, the GL takeover: the route-policy item of the copy, the hand-off and the return steps,
-- the healer's drift and commands, the observer's view, the check «GL before == after», the GL deadline of the rtp2.sh step) on the Lua
-- twin and prints the answers as JSON (test_ov_e72.py compares them with the Python reference).
-- usage: lua5.1 ov_driver_e72.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local P=require('ov_plan')
local E=require('ov_exec')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end

local KEYS={'n','phase','kind','argv','stdin','undo','wait','ifaces','any_of','late_default'}
local function steps_of(plan)
  local st={}
  for i,s in ipairs(plan.steps) do
    local o={}
    for _,k in ipairs(KEYS) do o[k]=s[k] end
    st[i]=o
  end
  return {code=plan.code,texts=plan.texts,steps=st}
end

local FN={
  ['plan.gl_backup']=function(...) return P.gl_backup(...) end,
  ['plan.gl_rtp']=function(b) return nul(P.gl_rtp(b)) end,
  ['plan.gl_off_steps']=function(b) return steps_of(P.gl_off_steps(b)) end,
  ['plan.gl_restore_steps']=function(b,interrupted) return steps_of(P.gl_restore_steps(b,{},interrupted)) end,
  ['plan.gl_taken']=P.gl_taken,
  ['plan.gl_drift']=P.gl_drift,
  ['plan.gl_heal_steps']=P.gl_heal_steps,
  ['plan.gl_take_state']=P.gl_take_state,
  ['plan.gl_diff']=P.gl_diff,
  ['plan.rtp_scripts']=function() return {off=P.RTP_OFF,on_run=P.rtp_on(true,true),on_mark=P.rtp_on(true,false),on_nomark=P.rtp_on(false,true)} end,
  ['plan.gl_heal_wait']=function(n,every) return P.gl_heal_wait(n,every) end,
  ['exec.cmd_timeout']=function(argv) return E.cmd_timeout(argv) end,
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
