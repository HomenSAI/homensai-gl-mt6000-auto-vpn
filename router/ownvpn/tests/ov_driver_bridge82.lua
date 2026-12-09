-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-82: the Lua side of test_ov_bridge82.py (run_py): the world simulator around ov_ctl.decide/after. One JSON case on stdin
-- {spec, base} -> one JSON result on stdout. usage: OV_MAIN_LIB=1 lua5.1 ov_driver_bridge82.lua <dir of the module's lua files>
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
local function nul(v) if v==nil then return json.null end;return v end
local Ctl=require('ov_ctl')
local Mo=require('ov_model')
if case.op=='warm' then  -- a12-82 W1: a background answer clears the «known bad» mark (see test_w1)
  local s=Ctl.warm_note(case.st,case.sid,case.ok,case.now,{})
  local fa={}
  for tid,x in pairs(s.failed_at or {}) do local l={};for k in pairs(x) do l[#l+1]=k end;table.sort(l);fa[tid]=l end
  local b={};for k in pairs(s.blocked) do b[#b+1]=k end;table.sort(b)
  local k2={};for k in pairs(s.strikes) do k2[#k2+1]=k end;table.sort(k2)
  local text=json.encode({failed=fa,blocked=b,strikes=k2})
  print((text:gsub('{}','[]')))
  return
end
if case.op=='fields' then  -- a12-82 L12: the switch log line of each action (see test_l12)
  local J=require('ov_journal')
  local out={}
  for i,a in ipairs(case.acts) do out[i]=J.line(a.code,Ctl.switch_fields(a,'COMMITTED')) end
  print(json.encode(out))
  return
end
local C=function(k) return require('ov_codes').code(k) end
local function async(act)
  if Ctl.asynchronous then return Ctl.asynchronous(act) end
  return (act.optional or act.fresh) and true or false
end
local spec=case.spec
local servers,ids,ALL={},{},{}
for i=1,10 do
  servers[i]={id='s'..i,host='10.9.0.'..i,port=51820,usable=true,country='de',identity='i1',pub='P'..i,keepalive=25}
  ids[i]='s'..i;ALL[i]='s'..i
end
local model={identities={{id='i1',address={'10.66.0.2/32'},mtu=1420}},servers=servers,
  tunnels={{id='t1',dev='ovw1',kind='wg',servers=ids,active='s1',identity='i1',countries={'de'}}},
  openvpn={{id='v1',kind='ovpn',dev='ovo1'}},
  channels={{id='c1',role='pair',members={'t1','v1'},active=spec.carrier or 't1',primary=spec.primary or 't1',prio=5290,table=5201}}}
local cfg={}
for k,v in pairs(case.base) do cfg[k]=v end
for k,v in pairs(spec.cfg or {}) do cfg[k]=v end
local ovdt=spec.ovdt or 15
local wins,t={},0
for _,p in ipairs(spec.phases) do wins[#wins+1]={t,t+p.ticks,p};t=t+p.ticks end
local T=t
local function copy(a,x) local o={};for k,v in pairs(a) do o[k]=v end;for k,v in pairs(x) do o[k]=v end;return o end
local st,now,rows,last,ovjob={},0,{},nil,nil
local kills,clears,dead,ki,ci={},{},{},1,1  -- the stand's walkstat test: the CARRYING server is blocked (see run_py)
for _,x in ipairs(spec.kills or {}) do kills[#kills+1]=x end
for _,x in ipairs(spec.clears or {}) do clears[#clears+1]=x end
while now<T do
  local w
  for _,x in ipairs(wins) do if x[1]<=now and now<x[2] then w=x[3];break end end
  while clears[ci]~=nil and clears[ci]<=now do ci=ci+1;dead={} end
  while kills[ki]~=nil and kills[ki]<=now do ki=ki+1;dead[model.tunnels[1].active]=true end
  local alive={}
  for _,x in ipairs(w.alive=='ALL' and ALL or w.alive) do if not dead[x] then alive[x]=true end end
  local a=model.tunnels[1].active
  local probes={t1={ok=alive[a]==true}}
  local mk=alive[a] and spec.t1miss and spec.t1miss[tostring(now)] or nil  -- a12-107: '0' a lost probe, 'x' tx without rx (see run_py)
  if mk=='0' then probes.t1={ok=false} elseif mk=='x' then probes.t1={ok=false,txnorx=true} end
  if ovjob~=nil then
    if now>=ovjob then
      st=Ctl.resolve_pending(st,'v1',w.v1==true,now,cfg)
      ovjob=nil
      probes.v1={ok=w.v1==true}
    else
      st=Ctl.hold_pending(st,'v1',now,cfg)
    end
  else
    probes.v1={ok=w.v1==true}
  end
  local nx=w.next
  if nx==nil then nx=true end
  local facts={ovpn_next={v1=nx}}
  if w.manual then facts.manual={c1=w.manual} end
  local act
  act,st=Ctl.decide(model,st,probes,now,cfg,nil,facts)
  local ev={}
  for _,d in ipairs(act.dead_now or {}) do ev[#ev+1]=d.code end
  for _,e in ipairs(st.ev) do
    ev[#ev+1]=e.code..(e.tried and string.format(':%d',e.tried) or '')..(e.bridge and ('/'..e.bridge) or '')
  end
  st.ev={}
  local d,ok,dt,target=act['do'],nil,1,act.server or act.tunnel
  if d=='switch' then
    ok=w.okswitch
    if ok==nil then ok=true end
    st=Ctl.after(st,act,ok,now,cfg)
    if ok then model=Mo.switch_member(model,act.channel,act.tunnel) end
  elseif (d=='server' or d=='restart') and act.tunnel=='v1' then
    local a2=copy(act,{['do']='restart',rotate=(d=='server')});a2.server=nil
    st=Ctl.start_pending(st,a2,now,cfg)
    ovjob=now+ovdt
  elseif (d=='server' or d=='restart') and async(act) then
    if d=='server' then model=Mo.apply_server(model,'t1',act.server) end
    st=Ctl.start_pending(st,act,now,cfg)
  elseif d=='server' or d=='restart' then
    ok=alive[d=='server' and act.server or a]==true
    st=Ctl.after(st,ok and act or copy(act,{silent=10,diag=C('OWN-HS-SILENT'),failed_now=true}),ok,now,cfg)
    if ok and d=='server' then model=Mo.apply_server(model,'t1',act.server) end
    dt=ok and 1 or 10
  end
  for _,e in ipairs(st.ev) do ev[#ev+1]=e.code..(e.bridge and ('/'..e.bridge) or '') end
  st.ev={}
  local changed=last==nil or last[1]~=act.code or last[2]~=act.retry_at or last[3]~=act.rule
  if d~='none' or #ev>0 or changed then
    rows[#rows+1]={now,d,nul(target),act.code,nul(ok),nul(act.bridge),ev,nul(st.bridge and st.bridge.from),
      model.channels[1].active,nul(act.retry_at),nul(act.rule)}
  end
  last={act.code,act.retry_at,act.rule}
  st=Ctl.prune(st,now,cfg)
  now=now+dt
end
for _,r in ipairs(rows) do if #r[7]==0 then r[7]=setmetatable({},json.empty_array_mt) end end
local failed={}
for k in pairs((st.failed_at or {}).t1 or {}) do failed[#failed+1]=k end
table.sort(failed)
local text=json.encode({rows=rows,carrier=model.channels[1].active,server=model.tunnels[1].active,
  bridge=nul(st.bridge and st.bridge.from),failed=failed})
text=text:gsub('{}','[]')  -- cjson writes an empty Lua list as {}
print(text)
