-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-97: the Lua side of the App-level cases of test_ov_tg97.py (OV_MAIN_LIB=1): the Telegram notice kinds, the egress file, the
-- daemon start stamps, the watchdog's rearm marker and the crash-loop code of the return.
--   lua5.1 ov_driver_tg97.lua <lua dir>   stdin: {op=..., conf=..., ram=..., ...} -> one JSON answer
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local A=dofile(arg[1]..'/ov_main.lua')
local case=json.decode(io.read('*a'))
local said={}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
local out
if case.op=='notice' then
  local r={}
  for _,c in ipairs(case.calls) do r[#r+1]=app:notice(c[1],c[2]) or json.null end
  out={kinds=r}
elseif case.op=='egress' then
  local r={}
  app.ovcheck=case.ovcheck or {}
  app.ov={}
  for _,step in ipairs(case.steps) do
    r[#r+1]=app:egress_write(case.model,step.probes,step.devs,step.now)
    if #r[#r]==0 then r[#r]=json.null end
  end
  out={steps=r}
elseif case.op=='starts' then
  local now=case.now0
  app.ctx.clock=function() return now end
  local r={}
  for _,t in ipairs(case.times) do
    now=t
    app:daemon_note()
    r[#r+1]=app:starts_recent(math.floor(t))
  end
  out={recent=r}
elseif case.op=='rearm' then
  local first=app:rearm_said()
  local second=app:rearm_said()
  out={first=first or json.null,second=second or json.null,said=said}
elseif case.op=='crashloop' then
  app.ctx.clock=function() return case.now end
  app.warm_stop=function() error('stop-here',0) end
  local ok,err=pcall(app.restore,app,case.reason)
  out={ok=ok,err=tostring(err),said=said}
else
  error('unknown op '..tostring(case.op))
end
print(json.encode(out))
