-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-102: the Lua side of test_ov_cold102.py (the App level: run_action in the cold WAN window, the restart of a tunnel whose device is
-- gone, boot_cold). One JSON case on stdin -> one JSON result on stdout; the stubs are those of run_py there.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_cold102.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local Ctl=require('ov_ctl')
local out={lines={},said={},converge={},apply={},restart={}}
local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
app.ctx.clock=function() return case.now end
app.want=function() return deep(case.d) end
app.kernel=function() return {observed=deep(case.observed)} end
app.wan_up=function() return case.wan end
app.save_model=function() end
app.wg_kick=function() end
app.proof_outcome=function() end
local function sorted(l) local o={};for i,x in ipairs(l or {}) do o[i]=x end;table.sort(o);return o end
app.converge=function(_,m,desired,kind,fail_closed,async_devs,hs)
  out.converge[#out.converge+1]={kind,sorted(async_devs)}
  return deep(case.res)
end
E.apply=function(ctx,plan,desired,committed,journal,kind,fail_closed,sync,wait_opts,model)
  local argv={}
  for _,s in ipairs(plan.steps) do
    if s.kind=='cmd' then argv[#argv+1]=table.concat({s.argv[1],s.argv[2],s.argv[3],s.argv[4]},' ') end
  end
  out.apply[#out.apply+1]={kind,argv,table.concat(sorted(wait_opts and wait_opts.async),',')}
  return deep(case.res)
end
if case.op=='restart' then
  local r=app:restart(case.model,'t1',case.async)
  if r==nil then r=NULL end
  out.ret=r
elseif case.op=='run_action' then
  if case.stub_restart~=nil then
    app.restart=function(_,m,tid,async) out.restart[#out.restart+1]=async==true;return case.stub_restart end
  end
  local st=app:run_action(case.model,case.act,case.st or {},case.now,Ctl._cfg_of(case.cfg),false)
  out.st={pending=st.pending,strikes=st.strikes,restarts=st.restarts,cold_at=st.cold_at or NULL}
  out.ev=st.ev
elseif case.op=='boot_cold' then
  local r=app:boot_cold()
  if r==nil then r=NULL end
  out.ret=r
  out.ctl=E.read_json(case.ram..'/ctl.json') or NULL
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
