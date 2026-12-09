-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-107 probe: the Lua side of test_ov_probe107.py. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_probe107.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
if case.op=='keeps' then  -- ov_ctl.steady_keeps(ring, txnorx, cfg) per row
  local Ctl=require('ov_ctl')
  local out={}
  for i,r in ipairs(case.rows) do out[i]=Ctl.steady_keeps(r[1],r[2]==true,Ctl._cfg_of(r[3])) end
  print(json.encode(out))
  return
end
local NULL=json.null
local function nul(v) if v==nil then return NULL end;return v end
if case.op=='lines' then  -- ov_health.trace_probe / App.ptrace_loop of the same rows (see test Trace.test_lines)
  local H=require('ov_health')
  local A=dofile(dir..'/ov_main.lua')
  local out={probe={},loop={}}
  for i,r in ipairs(case.probe) do out.probe[i]=H.trace_probe(r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8]) end
  for i,r in ipairs(case.loop) do out.loop[i]=A.App.ptrace_loop(r[1],r[2],r[3]) end
  print(json.encode(out))
  return
end
if case.op=='app' then  -- the flag, probe_many's per-target view, the miss line, the rotation, the removal (see test Trace.test_app)
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function() end)
  local runs={}
  app.ctx.run=function(_c,argv)
    runs[#runs+1]=table.concat(argv,' ')
    if argv[1]=='sh' then
      for _dev,tg,f in string.gmatch(argv[3],'%-I (%S+) (%S+) >(%S+) 2>&1') do
        local h=io.open(f,'w');h:write(case.answers[tg]);h:close()
      end
      return 0,'',''
    end
    if argv[1]=='ip' then return 0,case.route,'' end
    return 0,'',''
  end
  local out={}
  out.off=app:ptrace_on()
  local h=io.open(case.ram..'/'..A.App.PTRACE_FLAG,'w');h:close()
  out.on=app:ptrace_on()
  local got=app:probe_many(case.items)
  out.got={}
  for tid,g in pairs(got) do out.got[tid]={ok=g.ok,rtt=nul(g.rtt)} end
  out.ptp={}
  for tid,l in pairs(app.ptp) do
    out.ptp[tid]={}
    for i,t in ipairs(l) do out.ptp[tid][i]={nul(t[1]),nul(t[2]),nul(t[3]),nul(t[4])} end
  end
  app:ptrace_miss('t2','ovw2',{'1.1.1.1','9.9.9.9'})
  A.App.PTRACE_MAX=case.max
  for i=1,case.n do app:ptrace('line '..i) end
  local function rd(p) local f=io.open(p,'r');if not f then return NULL end;local x=f:read('*a');f:close();return x end
  out.log=rd(case.ram..'/'..A.App.PTRACE_LOG);out.old=rd(case.ram..'/'..A.App.PTRACE_LOG..'.1')
  os.remove(case.ram..'/'..A.App.PTRACE_FLAG)
  out.off2=app:ptrace_on()
  out.log2=rd(case.ram..'/'..A.App.PTRACE_LOG);out.old2=rd(case.ram..'/'..A.App.PTRACE_LOG..'.1')
  out.runs=runs
  print(json.encode(out))
  return
end
error('unknown op '..tostring(case.op))
