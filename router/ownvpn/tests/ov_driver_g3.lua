-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_g3.json (stage G part 3: soft host hold, OpenVPN devices, the executor over a scripted
-- I/O, kind 'ovpn' in channels) on the Lua twin and prints the answers as JSON (test_ov_g3.py compares with Python).
-- usage: lua5.1 ov_driver_g3.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local O=require('ov_ovpn')
local P=require('ov_ovprof')
local R=require('ov_ovrun')
local I=require('ov_import')
local MD=require('ov_model')
local PL=require('ov_plan')
local K=require('ov_kernel')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local rc=json.decode(raw)
local cases=strip(rc)
local out={soft={},devs={},mbb={},tunnels={},imports={},desired={},plans={}}

for i,c in ipairs(rc.soft) do
  local st,res,cfg={},{},strip(c.cfg)
  for j,op in ipairs(strip(c.ops)) do
    local k=op[1]
    if k=='soft' or k=='soft_wan_down' then
      local pol
      st,pol=O.soft_failed(st,op[2],op[3],cfg,{wan_up=(k=='soft')})
      res[j]=pol
    elseif k=='may' then
      local a,b,cc=O.may_try(st,op[2],op[3],cfg)
      res[j]={a,nul(b),nul(cc)}
    elseif k=='wan_restored' then st=O.wan_restored(st,op[2]);res[j]=json.null
    elseif k=='connected' then st=O.connected(st,op[2]);res[j]=json.null
    elseif k=='auth' then local pol;st,pol=O.auth_failed(st,op[2],op[3],cfg);res[j]=pol end
  end
  out.soft[i]={out=res,st=st}
end
for i=1,#rc.devs_in do out.devs[i]=P.devs(cases.devs_in[i]) end
for i,m in ipairs(rc.mbb_in) do out.mbb[i]=nul(P.mbb_dev(strip(m[1]),strip(m[2]))) end

for i,c in ipairs(rc.tunnels) do
  local io_=R.FakeIO(strip(c.script))
  local t=R.Tunnel(cases.entry,cases.table,nil,cases.run,cases.target,nil,io_,strip(c.cfg))
  local res={}
  for j,op in ipairs(strip(c.ops)) do
    if op[1]=='connect' then res[j]=t:connect(op[2],op[3])
    elseif op[1]=='switch' then res[j]=t:switch(op[2])
    elseif op[1]=='check' then local v,cd=t:check();res[j]={v,nul(cd)}
    elseif op[1]=='down' then t:down();res[j]=json.null
    elseif op[1]=='wan_restored' then t:wan_restored(op[2]);res[j]=json.null end
  end
  local procs={}
  for d in pairs(t.procs) do procs[#procs+1]=d end
  table.sort(procs)
  out.tunnels[i]={out=res,trace=io_.trace,st=t.st,dev=nul(t.dev),idx=nul(t.idx),procs=procs}
end
for i,c in ipairs(cases.imports) do
  local m,s=I.import_gl(c.texts)
  out.imports[i]={m,s}
end
for i,c in ipairs(cases.desired) do out.desired[i]=MD.desired(cases.models[c.model],nil,c.opts) end
for i,c in ipairs(cases.plans) do out.plans[i]=PL.build(c.desired,c.observed) end
out.routes={K.parse_routes(cases.routes_json)}
io.write(json.encode(out))
