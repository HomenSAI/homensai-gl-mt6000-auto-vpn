-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, 23.11 (the stage-V test behaves LIKE THE PRODUCT): the Lua side of test_ov_p.py - product_map (the product's
-- recovery settings -> the module's controller settings), lane_cfg (defaults per character, another country ON) and the wiring
-- App:product_apply (a fake `uci` answers, the settings.json keys win, the 60 s refresh). One JSON case on stdin -> one JSON
-- result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_p.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local A=dofile(dir..'/ov_main.lua')
local Lanes=require('ov_lanes')
local out={}
if case.op=='map' then
  for i,v in ipairs(case.values) do out[i]=A.product_map(v) end  -- JSON null stays the null userdata: «read, unset»
elseif case.op=='lane' then
  for i,c in ipairs(case.inputs) do out[i]=Lanes.lane_cfg(strip(c[1]),c[2],strip(c[3])) end
elseif case.op=='lanecfg' then
  local app=A.new(case.conf,case.ram,function() end)
  app.ctx.clock=function() return 0 end
  app.ctx.run=function(_,args)
    local a=case.answers[args[4]]
    if a==nil then return 1,'' end
    return a[1],a[2]
  end
  app:product_apply(true)
  out=app:lanes_cfg(strip(case.model))
elseif case.op=='status' then
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.ctx.clock=function() return 0 end
  app.ctx.run=function(_,args)
    local a=case.answers[args[4]]
    if a==nil then return 1,'' end
    return a[1],a[2]
  end
  app:cmd_status()
  local st=json.decode(lines[#lines])
  out={settings=st.settings,product=st.product}
elseif case.op=='plan' then
  local P=require('ov_plan')
  local b=P.gl_backup({},{},{},case.hotplug==true)
  local function argvs(r) local o={};for i,s in ipairs(r.steps) do o[i]=s.argv or json.null end;return o end
  out={backup_hotplug=b.hotplug,off=argvs(P.gl_off_steps(b)),restore=argvs(P.gl_restore_steps(b,{},false))}
elseif case.op=='glhp' then
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.root=case.root
  app.ctx.clock=function() return 0 end
  app.ctx.run=function(_,args) return 1,'' end
  app:gl_watch(true)
  local g=app:gl_failover()
  out={hotplug=g.hotplug,says=#lines,first=lines[1] or ''}
elseif case.op=='glw' then
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local now=0
  local cur
  app.ctx.clock=function() return now end
  app.ctx.run=function(_,args)
    if args[1]=='ps' then return 0,cur.ps end
    if args[1]=='sh' then return 0,cur.hash..'  -\n' end
    return 1,''
  end
  out.steps={}
  for i,s in ipairs(case.steps) do
    now=s.t;cur=s
    app:gl_watch(s.force==true)
    local g=app:gl_failover()
    out.steps[i]={says=#lines,running=g.running,profiles=g.profiles,switching=(function() for _,n in ipairs(g.running) do if n=='tunnel-switch.sh' then return true end end return false end)()}
  end
else
  local app=A.new(case.conf,case.ram,function() end)
  app.daemon=case.daemon~=false  -- a12-108: the refresh steps are the daemon's; daemon=false = a one-shot RPC process
  local now=0
  app.ctx.clock=function() return now end
  local calls=0
  app.ctx.run=function(_,args)
    calls=calls+1
    local a=case.answers[args[4]]  -- {'uci','-q','get',key}
    if a==nil then return 1,'' end
    return a[1],a[2]
  end
  local function snap()
    return {calls=calls,return_primary=app.settings.return_primary,return_after=app.settings.return_after,
      server_order=app.settings.server_order,warm_every=app.settings.warm_every,first_total=app.settings.first_total,prod=app.prod}
  end
  out.steps={}
  for i,s in ipairs(case.steps) do
    now=s.t
    app:product_apply(s.force==true)
    out.steps[i]=snap()
  end
  local f=io.open(case.ram..'/events.log','r')
  out.events=f and f:read('*a') or ''
  if f then f:close() end
end
io.write(json.encode(out))
