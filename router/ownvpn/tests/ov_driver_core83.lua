-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-83 (review -82 core): the Lua side of the App-level cases of test_ov_core83.py (OV_MAIN_LIB=1).
--   lua5.1 ov_driver_core83.lua <lua dir>   stdin: {op=..., conf=..., ram=..., ...} -> one JSON answer
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local A=dofile(arg[1]..'/ov_main.lua')
local case=json.decode(io.read('*a'))
local said={}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
local out
if case.op=='refuse' then  -- R82-07: a permanent refusal (a foreign route), said once per REFUSE_HOLD, then the hold
  local now=0
  app.ctx.clock=function() return now end
  app.ctx.run=function() return 1,'','' end  -- nothing reaches a real command
  local foreign=true
  local P=require('ov_plan')
  local empty={links={},peers={},routes={},rules={},owned={},lanes={}}
  app.kernel=function()
    if foreign then return {observed=P.after(empty),foreign_routes={{table=5201,dst='default',dev='eth9'}}} end
    return {observed=P.after(empty)}
  end
  local r={}
  for _,step in ipairs(case.steps) do
    now=step[1]
    if step[2]=='clear' then foreign=false end
    local res=app:converge({channels={},tunnels={},servers={}},empty,step[3] or 'switch')
    r[#r+1]={res and res.phase or json.null,app:refuse_skip({channels={},tunnels={},servers={}},{['do']='switch',tunnel='t1'}),
      app:refuse_skip({channels={},tunnels={},servers={}},{['do']='none'})}
  end
  out={results=r,said=said}
elseif case.op=='frozen' then  -- R82-12: the frozen tick repairs only the guard (the applied state)
  local seen={}
  app.kernel=function() return {observed={nft_present=false,links={},rules={},routes={},blackholes={}}} end
  app.committed=function() return {tag='committed'} end
  app.want=function() return {tag='want'} end
  app.killswitch_routes=function() end
  app.converge=function(_,_,desired,kind) seen[#seen+1]={desired.tag,kind} end
  app.frozen=case.frozen
  app:tick_guard({channels={},tunnels={},servers={}})
  out={seen=seen}
elseif case.op=='notice' then  -- R82-11: the states that wait for the owner reach the notices ring
  local r={}
  for _,c in ipairs(case.calls) do r[#r+1]=app:notice(c[1],c[2]) or json.null end
  out={kinds=r}
else
  error('unknown op '..tostring(case.op))
end
print(json.encode(out))
