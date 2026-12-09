-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-84 (stand -83 BATCH1 findings 2-4): the Lua side of test_ov_small84.py (OV_MAIN_LIB=1).
--   lua5.1 ov_driver_small84.lua <lua dir>   stdin: {op=..., ...} -> one JSON answer
--   op 'walk':  the OpenVPN executor over a scripted I/O (FakeIO): every step sets the member's failure episode (ep) and asks for the
--               next host (switch, waiting; a12-111 probeguard: a 3rd step item = the probed host to take) -> {logs=[[code, {fields}]...]}
--   op 'store': App:store_write of several copies in a row (an import, «Обновить из GL») -> {next=[own.next after each write]}
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local case=json.decode(io.read('*a'))
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
case=strip(case)
local out
if case.op=='walk' then
  local R=require('ov_ovrun')
  local logs,res={},{}
  local io_=R.FakeIO(case.script)
  local t=R.Tunnel(case.entry,case.table,nil,case.run,case.target,function(code,fields) logs[#logs+1]={code,fields or {}} end,io_,case.cfg)
  for _,s in ipairs(case.steps) do
    t.ep=s[2]
    local may=nil
    if type(s[3])=='table' then may=t:may_host(s[3].host,s[1]) end  -- a12-111 probeguard: may that host start now (before the ask)
    local r=t:switch(s[1],nil,nil,s[3])  -- a12-111 probeguard: s[3] = the probed host (want), else the walk's next host
    res[#res+1]={ok=r.ok,code=r.code,wait=r.wait==true,retry_at=r.retry_at,may=may}  -- a12-91: the answer of every ask
  end
  out={logs=logs,res=res}
elseif case.op=='store' then
  local A=dofile(arg[1]..'/ov_main.lua')
  local E=require('ov_exec')
  local app=A.new(case.conf,case.ram,function() end)
  local nx={}
  for _,w in ipairs(case.writes) do
    app:store_write(w[1],{},{},w[2])
    local m=json.decode(E.read_file(case.conf..'/model.json'))
    nx[#nx+1]=m.own.next
  end
  out={next=nx}
else
  error('unknown op '..tostring(case.op))
end
print(json.encode(out))
