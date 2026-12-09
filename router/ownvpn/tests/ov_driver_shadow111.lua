-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 shadow: the Lua side of test_ov_shadow111.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit    {steps}: ov_shadow shared steps (see py unit_py) -> [answer ...]
--   replay  {ticks, dead, need, wall0, days, run}: the recorded probe trace through step + observe + add (see py replay_py)
--   app     {conf, ram, settings, mode, steps}: ov_shadowd through a real App (see py app_py) -> {answers, lines}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_shadow111.lua <dir of the module's lua files>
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
local raw=json.decode(io.read('*a'))
local case=strip(raw)
local function nul(v) if v==nil then return json.null end;return v end
local SH=require('ov_shadow')

local function probes_of(p)  -- {tid: [ok, rtt, txnorx]} -> the production probe dicts
  local o={}
  for tid,v in pairs(p or {}) do
    local rtt=v[2]
    o[tid]={ok=v[1]==1,rtt=rtt,txnorx=v[3]==1}
  end
  return o
end

if case.op=='unit' then
  local out={}
  local sh=SH.new()
  local store=SH.clean(nil)
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='mstep' then r=SH.mstep(s.m,s.ms,s.ok==true,s.rtt,s.txnorx==true,s.need)
    elseif s.op=='step' then local evs,nv;sh,evs,nv=SH.step(sh,s.now,probes_of(s.probes),s.dead or {},s.need,s.reset==true);r={evs,nv}
    elseif s.op=='sh' then r=sh
    elseif s.op=='add' then r=SH.add(store,s.wall,s.evs or {},s.nv or 0,s.days)
    elseif s.op=='observe' then r=SH.observe(store,s.wall,s.days)
    elseif s.op=='summary' then r=SH.summary(store,s.wall,s.hours)
    elseif s.op=='run_start' then r=SH.run_start(store,s.wall,s.secs,s.by)
    elseif s.op=='run_stop' then r=nul(SH.run_stop(store,s.wall,s.why))
    elseif s.op=='run_due' then r=nul(SH.run_due(store,s.wall))
    elseif s.op=='run_fields' then r=SH.run_fields(store.last)
    elseif s.op=='clean' then local st,good=SH.clean(s.store);r={st,good}
    elseif s.op=='view' then r=SH.view(store,s.wall,s.on==true,s.days,s.cost,s.paused)
    elseif s.op=='cost' then local c,over=SH.cost_add(s.c,s.us);r={c,over}
    elseif s.op=='store' then r=store
    elseif s.op=='days' then r={SH.days(s.v),SH.run_secs(s.v)}
    end
    out[#out+1]=json.decode(json.encode(nul(r)))  -- a snapshot (a later step may change the same table, see py deepcopy)
  end
  print(json.encode(out))
  return
end

if case.op=='replay' then
  local sh=SH.new()
  local store=SH.clean(nil)
  local nevs=0
  for i,tk in ipairs(case.ticks) do
    local t=tk[1]
    local wall=case.wall0+t
    if case.run and i==1 then SH.run_start(store,wall,case.run,'test') end
    local evs,nv
    sh,evs,nv=SH.step(sh,t,probes_of(tk[2]),case.dead[i] or {},case.need,false)
    nevs=nevs+#evs
    SH.observe(store,wall,case.days)
    SH.add(store,wall,evs,nv,case.days)
  end
  local last=case.ticks[#case.ticks][1]
  local wall=case.wall0+last+120
  local evs,nv
  sh,evs,nv=SH.step(sh,last+120,{},{},case.need,false)  -- the waiting matches expire
  SH.add(store,wall,evs,nv,case.days)
  print(json.encode({store=store,view=SH.view(store,wall,true,case.days,nil,nil)}))
  return
end

local E=require('ov_exec')
local A=dofile(dir..'/ov_main.lua')
local SHD=require('ov_shadowd')
if case.op=='app' then
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local now,wall,cpu=case.now,case.wall,0
  a.ctx.clock=function() return now end
  a.ctx.wall=function() return wall end
  a.ctx.boot_id=function() return 'b' end
  a.clock_synced=function() return true end
  a.mode=function() return case.mode end
  a.SHADOW_TIMER=function() return cpu end
  for k,v in pairs(case.settings or {}) do a.settings[k]=v end
  local ans={}
  for _,s in ipairs(case.steps) do
    if s.now then now=s.now end
    if s.wall then wall=s.wall end
    local r
    if s.op=='tick' then
      local dead={}
      for _,t in ipairs(s.dead or {}) do dead[#dead+1]={tunnel=t,code='VPN-OWN-030'} end
      local orig=probes_of(s.probes)
      local cost=s.cost_us or 0
      local tm=a.SHADOW_TIMER
      local first=true
      a.SHADOW_TIMER=function() if first then first=false;return cpu end;cpu=cpu+cost/1000000;return cpu end
      SHD.tick(a,orig,{dead_now=dead},now,{fails_needed=s.need or 3},s.wan,s.late==true)
      a.SHADOW_TIMER=tm
      r=true
    elseif s.op=='get' then r=SHD.get(a)
    elseif s.op=='req' then r=SHD.request(a,s.secs,s.stop==true)
    elseif s.op=='status' then local st={settings={}};SHD.status(a,st);r=st
    elseif s.op=='set' then a.settings[s.k]=s.v;r=true
    elseif s.op=='file' then r=nul(E.read_json(s.where=='conf' and a:p(s.name) or a:r(s.name)))
    elseif s.op=='write' then local f=io.open(s.where=='conf' and a:p(s.name) or a:r(s.name),'w');f:write(s.text);f:close();r=true
    elseif s.op=='fresh' then a.shadow_mem=nil;r=true  -- a daemon restart
    end
    ans[#ans+1]=nul(r)
  end
  print(json.encode({answers=ans,lines=lines}))
  return
end
