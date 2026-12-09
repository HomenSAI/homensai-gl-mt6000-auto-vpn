-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-80: the Lua side of test_ov_ctl80.py. One JSON case on stdin -> one JSON result on stdout.
--   run     ov_ctl.decide/after over phases (test_ov_ctl80.run_py)      holds   App:manual_holds (M7)
--   waits   App:ovpn_wait (M4)                                          logins  the login window (L5)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_ctl80.lua <dir of the module's lua files>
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
local function read(path) local f=io.open(path);if not f then return nil end;local t=f:read('*a');f:close();return json.decode(t) end

if case.op=='run' then
  local Ctl=require('ov_ctl')
  local Mo=require('ov_model')
  local C=function(k) return require('ov_codes').code(k) end
  local spec=case.spec
  local servers,ids={},{}
  for i=1,10 do
    servers[i]={id='s'..i,host='10.9.0.'..i,port=51820,usable=true,country='de',identity='i1',pub='P'..i,keepalive=25}
    ids[i]='s'..i
  end
  local model={identities={{id='i1',address={'10.66.0.2/32'},mtu=1420}},servers=servers,
    tunnels={{id='t1',dev='ovw1',kind='wg',servers=ids,active='s1',identity='i1',countries={'de'}}},
    openvpn={{id='v1',kind='ovpn',dev='ovo1'}},
    channels={{id='c1',role='pair',members={'t1','v1'},active=spec.carrier or 't1',primary=spec.primary or 't1',prio=5290,table=5201}}}
  local cfg={}
  for k,v in pairs(case.base) do cfg[k]=v end
  for k,v in pairs(spec.cfg or {}) do cfg[k]=v end
  local st,now,rows,last={},spec.t0 or 0,{},nil
  local function copy(a,x) local o={};for k,v in pairs(a) do o[k]=v end;for k,v in pairs(x) do o[k]=v end;return o end
  for _,ph in ipairs(spec.phases) do
    local alive={}
    for _,x in ipairs(ph.alive) do alive[x]=true end
    local stop=now+ph.ticks
    while now<stop do
      local a=model.tunnels[1].active
      local nx=ph.next
      if nx==nil then nx=true end
      local facts={ovpn_next={v1=nx}}
      if ph.wait then facts.ovpn_wait={v1=ph.wait} end
      if ph.manual then facts.manual={c1=ph.manual} end
      local act
      act,st=Ctl.decide(model,st,{t1={ok=alive[a]==true},v1={ok=ph.v1}},now,cfg,nil,facts)
      local ev={}
      for _,e in ipairs(st.ev) do ev[#ev+1]=e.code..(e.tried and string.format(':%d',e.tried) or '') end
      st.ev={}
      local all={}
      for _,d in ipairs(act.dead_now or {}) do all[#all+1]=d.code end
      for _,e in ipairs(ev) do all[#all+1]=e end
      local d,ok,dt,target=act['do'],nil,1,act.server or act.tunnel
      if d=='switch' then
        ok=ph.okswitch
        if ok==nil then ok=true end
        st=Ctl.after(st,act,ok,now,cfg)
        if ok then model=Mo.switch_member(model,act.channel,act.tunnel) end
      elseif (d=='server' or d=='restart') and act.tunnel=='v1' then
        local a2=copy(act,{['do']='restart',rotate=true});a2.server=nil
        st=Ctl.start_pending(st,a2,now,cfg)
      elseif (d=='server' or d=='restart') and (act.optional or act.fresh) then
        if d=='server' then model=Mo.apply_server(model,'t1',act.server) end
        st=Ctl.start_pending(st,act,now,cfg)
      elseif d=='server' or d=='restart' then
        ok=alive[d=='server' and act.server or a]==true
        st=Ctl.after(st,ok and act or copy(act,{silent=10,diag=C('OWN-HS-SILENT')}),ok,now,cfg)
        if ok and d=='server' then model=Mo.apply_server(model,'t1',act.server) end
        dt=ok and 1 or 10
      end
      for _,e in ipairs(st.ev) do all[#all+1]=e.code end
      st.ev={}
      local changed=last==nil or last[1]~=act.code or last[2]~=act.retry_at or last[3]~=act.rule
      if d~='none' or #all>0 or changed then
        rows[#rows+1]={now,d,nul(target),act.code,nul(ok),nul(act.bridge),all,nul(st.bridge and st.bridge.from),nul(Ctl.loss(st,'t1')),
          nul(act.retry_at),nul(act.rule)}
      end
      last={act.code,act.retry_at,act.rule}
      st=Ctl.prune(st,now,cfg)
      now=now+dt
    end
  end
  for _,r in ipairs(rows) do if #r[7]==0 then r[7]=setmetatable({},json.empty_array_mt) end end
  local failed,again={},{}
  for k in pairs((st.failed_at or {}).t1 or {}) do failed[#failed+1]=k end
  table.sort(failed)
  for k,v in pairs(st.again or {}) do again[#again+1]={k,v} end
  local text=json.encode({rows=rows,carrier=model.channels[1].active,server=model.tunnels[1].active,bridge=nul(st.bridge and st.bridge.from),
    failed=failed,again=again})
  text=text:gsub('{}','[]')  -- cjson writes an empty Lua list as {}
  print(text)
  return
end

local A=dofile(dir..'/ov_main.lua')
local function app()
  local a=A.new(case.conf,case.ram,function() end)
  a.ctx.clock=function() return 0 end
  return a
end
if case.op=='holds' then
  local a,out=app(),{}
  for _,x in ipairs(case.steps) do
    local f=io.open(case.conf..'/manual.json','w');f:write(next(x[1])==nil and '{}' or json.encode(x[1]));f:close()
    case.model.channels[1].active=x[2]
    local got=a:manual_holds(case.model,x[3])
    out[#out+1]={got,read(case.conf..'/manual.json')}
  end
  print(json.encode(out))
elseif case.op=='waits' then
  local a,out=app(),{}
  for _,x in ipairs(case.steps) do
    a.ov={v1={entry=case.entry,idx=0,st=x[1],cfg=x[3]}}
    out[#out+1]=nul(a:ovpn_wait(x[2]).v1)
  end
  print(json.encode(out))
elseif case.op=='waits2' then  -- a12-95: App:ovpn_waits -> {wait, fresh} per step (test_ov_golden95)
  local a,out=app(),{}
  for _,x in ipairs(case.steps) do
    a.ov={v1={entry=case.entry,idx=0,st=x[1],cfg=x[3]}}
    local w,f=a:ovpn_waits(x[2])
    out[#out+1]={nul(w.v1),nul(f.v1)}
  end
  print(json.encode(out))
elseif case.op=='logins' then
  local O=require('ov_ovpn')
  local st={}
  for _,t in ipairs({0,100,900}) do st=O.started(st,t,case.cfg) end
  local ok,code,at=O.may_try(st,'h9',1000,case.cfg,{ev={}})
  local a=app()
  a.settings.ovpn=case.cfg
  a.ovlg={}
  a:ovlogins_out({st=st},1000)
  local b=app()
  b.settings.ovpn=case.cfg
  local t2={st={}}
  b:ovlogins_in(t2,1000)
  print(json.encode({st.logins,{ok,nul(code),nul(at)},t2.st.logins,O.started({logins={0}},700).logins}))
end
