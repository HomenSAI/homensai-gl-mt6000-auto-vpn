-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-95: the Lua side of test_ov_golden95.run_g95 (the time-driven golden rule of the pair's OpenVPN member). One JSON case on stdin
-- {spec, conf, ram} -> one JSON summary on stdout {ov, wg, sw, walk, carrier}, the same as the Python run.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_golden95.lua <dir of the module's lua files>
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
local A=dofile(dir..'/ov_main.lua')
local Ctl=require('ov_ctl')
local Mo=require('ov_model')
local O=require('ov_ovpn')
local PF=require('ov_ovprof')
local C=function(k) return require('ov_codes').code(k) end
local ATTEMPT,WG_SILENT=10,6
local spec=case.spec

local function new_app()
  local a=A.new(case.conf,case.ram,function() end)
  a.ctx.clock=function() return 0 end
  return a
end
local function epf(t) return t.ep~=nil and {ep=t.ep} or nil end
local function copy(a,x) local o={};for k,v in pairs(a) do o[k]=v end;for k,v in pairs(x or {}) do o[k]=v end;return o end

local m=spec.m
local ent={servers={}}
for i=1,m do ent.servers[i]={host='10.8.0.'..i,port=1194,proto='udp'} end
local servers,ids={},{}
for i=1,10 do
  servers[i]={id='s'..i,host='10.9.0.'..i,port=51820,usable=true,country='de',identity='i1',pub='P'..i,keepalive=25}
  ids[i]='s'..i
end
local model={identities={{id='i1',address={'10.66.0.2/32'},mtu=1420}},servers=servers,
  tunnels={{id='t1',dev='ovw1',kind='wg',servers=ids,active='s1',identity='i1',countries={'de'}}},
  openvpn={{id='v1',kind='ovpn',dev='ovo1'}},
  channels={{id='c1',role='pair',members={'t1','v1'},active=spec.carrier or 'v1',primary='t1',prio=5290,table=5201}}}
local cfg=copy(spec.cfg or {})
local ocfg={}
local app=new_app()
local t={entry=ent,idx=0,st={},cfg=ocfg}
app.ov={v1=t}
local st,now,cut,kill={},0,spec.cut or 30,spec.kill or 'ov'
local wg_alive={}
for _,x in ipairs(spec.wg_alive or {}) do wg_alive[x]=true end
local carrying,restarted=true,false
local out={ov={},wg={},sw={},walk={}}
while now<spec.ticks do
  if spec.wg_back and now>=spec.wg_back[1] then wg_alive[spec.wg_back[2]]=true end
  if kill=='wg' and now>=cut then wg_alive={} end
  if spec.restart~=nil and not restarted and now>=spec.restart then
    restarted=true  -- the daemon restarts: the account's lists survive, the executor is new (see py)
    app:ovhosts_out('v1',t)
    app=new_app()
    local s2={}
    for _,k in ipairs({'logins','last','unclean','account'}) do s2[k]=t.st[k] end
    local t2={entry=ent,idx=t.idx,st=s2,cfg=ocfg}
    app:ovhosts_in('v1',t2)
    t=t2
    app.ov={v1=t}
    carrying=false
  end
  local tun=model.tunnels[1]
  local ov_ok=carrying and not (kill=='ov' and now>=cut)
  local wg_ok=wg_alive[tun.active]==true
  app:ovpn_ep(st)
  local nxt=PF.pick(ent,t.idx,t.st,now,ocfg,epf(t))
  local w,f=app:ovpn_waits(now)
  local facts={ovpn_next={v1=nxt~=nil},ovpn_wait=w,ovpn_fresh=f,ovpn_untried=app:ovpn_untried(now)}  -- a12-112: + ovpn_untried (see py)
  local act
  act,st=Ctl.decide(model,st,{t1={ok=wg_ok},v1={ok=ov_ok}},now,cfg,nil,facts)
  local dt=1
  local d=act['do']
  if d=='switch' then
    st=Ctl.after(st,act,true,now,cfg)
    model=Mo.switch_member(model,act.channel,act.tunnel)
    out.sw[#out.sw+1]={now,act.tunnel,act.code,nul(act.bridge)}
  elseif (d=='server' or d=='restart') and act.tunnel=='v1' then
    if carrying and not ov_ok then
      t.st=O.soft_failed(t.st,ent.servers[t.idx+1].host,now,ocfg,{wan_up=true})
      carrying=false
    end
    local idx=PF.pick(ent,t.idx,t.st,now,ocfg,epf(t))
    if idx==nil then
      st=Ctl.after(st,act,false,now,cfg)
    else
      local h=ent.servers[idx+1].host
      O.may_try(t.st,h,now,ocfg,{ev={},ep=t.ep})
      t.st=O.started(t.st,now,ocfg)
      st=Ctl.start_pending(st,act,now,cfg)
      t.idx=idx
      if spec.auth then t.st=O.auth_failed(t.st,h,now+ATTEMPT,ocfg,{t0=now})
      else t.st=O.soft_failed(t.st,h,now+ATTEMPT,ocfg,{wan_up=true}) end
      st=Ctl.resolve_pending(st,'v1',false,now+ATTEMPT,cfg)
      out.ov[#out.ov+1]={now,h}
      dt=ATTEMPT
    end
  elseif d=='server' or d=='restart' then
    local sid=d=='server' and act.server or tun.active
    local ok=wg_alive[sid]==true
    if act.optional or act.fresh or act.async then
      if d=='server' then model=Mo.apply_server(model,'t1',act.server) end
      st=Ctl.start_pending(st,act,now,cfg)
    else
      st=Ctl.after(st,ok and act or copy(act,{silent=WG_SILENT,diag=C('OWN-HS-SILENT')}),ok,now,cfg)
      if ok and d=='server' then model=Mo.apply_server(model,'t1',act.server) end
      dt=ok and 1 or WG_SILENT
    end
    out.wg[#out.wg+1]={now,d,sid,ok}
  end
  for _,e in ipairs(st.ev) do
    if e.code==C('OWN-WALK-DONE') then out.walk[#out.walk+1]={now,nul(e.tunnel),e.why or e.bridge or ''} end
  end
  st.ev={}
  st=Ctl.prune(st,now,cfg)
  now=now+dt
end
out.carrier=model.channels[1].active
local text=json.encode(out)
text=text:gsub('{}','[]')  -- cjson writes an empty Lua list as {}
print(text)
