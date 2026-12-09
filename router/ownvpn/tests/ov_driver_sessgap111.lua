-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 sessgap (owner 01.12): the Lua side of test_ov_sessgap111.py. One JSON case on stdin -> one JSON line on stdout.
--   calls   {calls: [{mod, fn, args, nret}]}: single calls of ov_ovpn / ov_estim / ov_stops / ov_ctl with the SAME inputs
--   tunnels {entry, table, run, target, cases: [{cfg, script, ops}]}: the executor (ov_ovrun.Tunnel over FakeIO) op by op ->
--           [{out, trace, st, dev, idx, again, procs, log}]
--   app     {conf, ram, steps}: App:ovclosed_out / ovclosed_get (the RAM file) -> [{get, file, logins}]
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_sessgap111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
json.encode_sparse_array(true)
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function nul(v) if v==nil then return json.null end;return v end
local case=strip(json.decode(io.read('*a')))

if case.op=='calls' then
  local mods={ov_ovpn=require('ov_ovpn'),ov_estim=require('ov_estim'),ov_stops=require('ov_stops'),ov_ctl=require('ov_ctl')}
  local out={}
  for i,c in ipairs(case.calls) do
    local a=c.args or {}
    local f=mods[c.mod][c.fn]
    if f==nil then error('unknown call '..tostring(c.mod)..'.'..tostring(c.fn)) end
    local r={f(a[1],a[2],a[3],a[4],a[5],a[6],a[7],a[8],a[9])}
    for k=1,c.nret or 1 do if r[k]==nil then r[k]=json.null end end
    out[i]=r
  end
  print(json.encode(out))
  return
end

if case.op=='tunnels' then
  local R=require('ov_ovrun')
  local out={}
  for i,c in ipairs(case.cases) do
    local io_=R.FakeIO(c.script or {})
    local log={}
    local t=R.Tunnel(case.entry,case.table,nil,case.run,case.target,function(code,f) log[#log+1]={code,f} end,io_,c.cfg)
    local res={}
    for j,op in ipairs(c.ops) do
      local k=op[1]
      if k=='connect' then res[j]=t:connect(op[2],op[3])
      elseif k=='switch' then res[j]=t:switch(op[2])
      elseif k=='restart' then res[j]=t:restart(op[2])
      elseif k=='check' then local v,cd=t:check(op[2]);res[j]={v,nul(cd)}
      elseif k=='down' then t:down(op[2]);res[j]=json.null end
    end
    local procs={}
    for d in pairs(t.procs) do procs[#procs+1]=d end
    table.sort(procs)
    out[i]={out=res,trace=io_.trace,st=t.st,dev=nul(t.dev),idx=nul(t.idx),again=nul(t.again),procs=procs,log=log}
  end
  print(json.encode(out))
  return
end

if case.op=='app' then
  local A=dofile(dir..'/ov_main.lua')
  local E=require('ov_exec')
  local a=A.new(case.conf,case.ram,function() end)
  a.ctx.boot_id=function() return 'b1' end
  local out={}
  for i,s in ipairs(case.steps) do
    if s.closed~=nil then a:ovclosed_out({entry={},st={closed=s.closed}}) end
    if s.fresh then a.ovclosed=nil end  -- a daemon restart of the same boot: the RAM file is read again
    local f=E.read_json(case.ram..'/ovpn-closed.json')
    out[i]={get=nul(a:ovclosed_get('main',s.now)),file=nul(f and f.closed and f.closed.main),
      logins=nul(E.read_json(case.conf..'/ovpn-logins.json'))}
  end
  print(json.encode(out))
  return
end
error('unknown op '..tostring(case.op))
