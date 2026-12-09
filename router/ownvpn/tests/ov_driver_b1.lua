-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_b1.json (stage Б part 1: the mode gate, the OpenVPN members of the controller, the ovoN
-- conntrack cleanup, the executor as a hot reserve) on the Lua twin and prints the answers as JSON (test_ov_b1.py).
-- usage: lua5.1 ov_driver_b1.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local M=require('ov_mode')
local MD=require('ov_model')
local PL=require('ov_plan')
local R=require('ov_ovrun')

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
local out={allowed={},members={},is_ovpn={},alive={},refused={},addr={},desired={},plans={},reserve={}}

for i=1,#rc.allowed_in do
  local a=M.allowed(strip(rc.allowed_in[i]))
  out.allowed[i]={ok=a.ok,code=nul(a.code)}
end
out.warning_version=M.WARNING_VERSION
out.warning=M.WARNING
for k,m in pairs(cases.models) do
  local ids={}
  for _,e in ipairs(M.ovpn_members(m)) do ids[#ids+1]=e.id end
  out.members[k]=ids
end
local m=cases.models.pair
for i,x in ipairs({'t1','v1','t2','nope'}) do out.is_ovpn[i]=M.is_ovpn(m,x) end
for i=1,#rc.checks_in do out.alive[i]=M.alive_devs(strip(rc.checks_in[i])) end
for _,tid in ipairs({'v1','t1'}) do
  for i=1,#rc.checks_in do out.refused[#out.refused+1]=nul(M.switch_refused(m,tid,M.alive_devs(strip(rc.checks_in[i])))) end
end
for i=1,#rc.addr_in do out.addr[i]=M.ovpn_addr(rc.addr_in[i]) end
for i,c in ipairs(cases.desired) do out.desired[i]=MD.desired(cases.models[c.model],nil,c.opts) end
for i,c in ipairs(cases.plans) do out.plans[i]=PL.build(c.desired,c.observed) end

for i,c in ipairs(rc.reserve) do
  local io_=R.FakeIO(strip(c.script))
  local t=R.Tunnel(cases.entry,nil,nil,cases.run,cases.target,nil,io_,{stops={rules={ovpn_login_gap=false,ovpn_unclean_pause=false}}})  -- a12-82 (see gen_ov_cases_g3.NO_GAP)
  local res={}
  for j,op in ipairs(strip(c.ops)) do
    if op[1]=='connect' then res[j]=t:connect(op[2],op[3])
    elseif op[1]=='switch' then res[j]=t:switch(op[2])
    elseif op[1]=='check' then local v,cd=t:check();res[j]={v,nul(cd)}
    elseif op[1]=='down' then t:down();res[j]=json.null end
  end
  local procs={}
  for d in pairs(t.procs) do procs[#procs+1]=d end
  table.sort(procs)
  out.reserve[i]={out=res,trace=io_.trace,st=t.st,dev=nul(t.dev),idx=nul(t.idx),procs=procs}
end

-- stage Б part 2: the asynchronous executor job and the controller's pending action
local CT=require('ov_ctl')
out.async={}
for i,c in ipairs(rc.async) do
  local io_=R.FakeIO(strip(c.script))
  local t=R.Tunnel(cases.entry,strip(c.table),nil,cases.run,cases.target,nil,io_,{stops={rules={ovpn_login_gap=false,ovpn_unclean_pause=false}}})  -- a12-82 (see gen_ov_cases_g3.NO_GAP)
  local res={}
  for j,op in ipairs(strip(c.ops)) do
    if op[1]=='begin' then res[j]=t:begin(op[2],op[3])
    elseif op[1]=='poll' then res[j]=nul(t:poll(op[2]))
    elseif op[1]=='switch_async' then res[j]=t:switch(op[2],false)
    elseif op[1]=='connect' then res[j]=t:connect(op[2],op[3])
    elseif op[1]=='check' then local v,cd=t:check();res[j]={v,nul(cd)}
    elseif op[1]=='down' then t:down();res[j]=json.null end
  end
  local procs={}
  for d in pairs(t.procs) do procs[#procs+1]=d end
  table.sort(procs)
  out.async[i]={out=res,trace=io_.trace,st=t.st,dev=nul(t.dev),idx=nul(t.idx),procs=procs,gen=t.gen,job=t.job~=nil}
end
out.pending={}
for i,c in ipairs(rc.pending) do
  local st,res=nil,{}
  local act=cases.act
  for _,op in ipairs(strip(c.ops)) do
    if op[1]=='start' then st=CT.start_pending(st,act,op[2]);res[#res+1]=json.null
    elseif op[1]=='hold' then st=CT.hold_pending(st,op[2],op[3]);res[#res+1]=json.null
    elseif op[1]=='resolve' then
      local r
      local ok=op[3]
      st,r=CT.resolve_pending(st,op[2],ok,op[4])
      res[#res+1]=nul(r)
    end
    res[#res+1]=st.pending
  end
  out.pending[i]={out=res,gen=st.gen,att=st.att}
end
io.write(json.encode(out))
