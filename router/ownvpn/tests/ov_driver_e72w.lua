-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-72e FIX (stage V 24.11): the Lua side of test_ov_e72w.py. One JSON case on stdin -> one JSON result on stdout.
--   walk     the pair walk through a 10-server channel with dead servers (static set or blocked one after another), the same
--            simulation as test_ov_e72w.walk (decide -> after -> prune per tick, a failed attempt is 6 s silent and costs 8 s)
--   ranked   ov_model.ranked (the list order after a server, wrapping)
--   glwait   ov_exec.apply of the return plan with a fake GL whose clients come up after given seconds (fake clock)
--   sleep    Ctx:sleep without nixio / LuaSocket on a BusyBox that refuses a fractional `sleep`
--   kmsg     ov_netwd.kmsg on a nixio fd that answers «nothing new» by false (EAGAIN)
-- usage: lua5.1 ov_driver_e72w.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
case=strip(case)
local out

local function model10(n,pair2)
  local servers,ids={},{}
  for i=1,n do
    servers[i]={id='s'..i,host='10.9.0.'..i,port=51820,usable=true,country='de',identity='i1',pub='P'..i,keepalive=25}
    ids[i]='s'..i
  end
  local m={identities={{id='i1',address={'10.66.0.2/32'},mtu=1420}},servers=servers,
    tunnels={{id='t1',dev='ovw1',servers=ids,active='s1',identity='i1',countries={'de'}}},
    channels={{id='c1',role='pair',members={'t1'},active='t1',primary='t1',prio=5290,table=5201}}}
  if pair2 then
    servers[#servers+1]={id='s99',host='10.8.0.99',port=51820,usable=true,country='de',identity='i1',pub='P99',keepalive=25}
    m.tunnels[2]={id='t2',dev='ovw2',servers={'s99'},active='s99',identity='i1',countries={'de'}}
    m.channels[1].members={'t1','t2'}
  end
  return m
end

if case.op=='walk' then
  local Ctl=require('ov_ctl')
  local Mo=require('ov_model')
  local spec=case.spec
  local pair2=spec.pair2==true
  local model=model10(spec.n or 10,pair2)
  local cfg=spec.cfg or {}
  local dead={}
  for _,x in ipairs(spec.dead or {}) do dead[x]=true end
  local st,now,trace,blocks,ok_run,last={},0,{},{},0,nil
  for _=1,spec.ticks do
    local t=model.tunnels[1]
    local carrier=model.channels[1].active
    if spec.mode=='seq' and #blocks<spec.blocks and ok_run>=3 and carrier=='t1' then
      dead[t.active]=true;blocks[#blocks+1]=t.active;ok_run=0
    end
    local alive=not dead[t.active]
    if alive or carrier~='t1' then ok_run=ok_run+1 else ok_run=0 end
    local probes={t1={ok=alive}}
    if pair2 then probes.t2={ok=true} end
    local act
    act,st=Ctl.decide(model,st,probes,now,cfg,nil,{})
    local ev={}
    for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
    st.ev={}
    local row
    if act['do']=='switch' then
      st=Ctl.after(st,act,true,now,cfg)
      for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
      st.ev={}
      model=Mo.switch_member(model,act.channel,act.tunnel)
      row={now,'switch',act.tunnel,true,act.code,ev}
      now=now+1
    elseif act['do']=='server' or act['do']=='restart' then
      local sid=act['do']=='server' and act.server or t.active
      local ok=not dead[sid]
      local a2={}
      for k,v in pairs(act) do a2[k]=v end
      if not ok and act['do']=='server' then a2.silent=6;a2.failed_now=true end
      st=Ctl.after(st,a2,ok,now,cfg)
      for _,e in ipairs(st.ev) do ev[#ev+1]=e.code end
      st.ev={}
      if ok and act['do']=='server' then model=Mo.apply_server(model,'t1',act.server) end
      row={now,act['do'],sid,ok,act.code,ev}
      now=now+8
    else
      if act.code~=last or #ev>0 then row={now,act['do'],json.null,json.null,act.code,ev} end
      now=now+1
    end
    last=act.code
    st=Ctl.prune(st,now,cfg)
    if row then trace[#trace+1]=row end
  end
  out={trace=trace,active=model.tunnels[1].active,blocks=blocks,carrier=model.channels[1].active}
elseif case.op=='ranked' then
  local Mo=require('ov_model')
  out=Mo.ranked(model10(case.n or 10),'t1',case.facts)
elseif case.op=='glwait' then
  local E=require('ov_exec')
  local P=require('ov_plan')
  local t,calls=0,{}
  local up_at=case.up_at or {}
  local ctx=E.ctx(case.conf,case.ram,{},nil)
  ctx.clock=function() return t end
  ctx.sleep=function(_,s) t=t+s end
  ctx.boot_id=function() return 'b' end
  ctx.run=function(_,argv)
    if argv[1]=='ubus' and argv[4]=='status' then
      local name=string.sub(argv[3],#'network.interface.'+1)
      local at=up_at[name]
      return 0,json.encode({up=type(at)=='number' and t>=at})
    end
    calls[#calls+1]={math.floor(t),table.concat(argv,' ')}
    if argv[1]=='ip' and argv[3]=='-4' and argv[4]=='route' then return 0,'[{"dst":"default"}]' end
    return 0,''
  end
  local plan=P.gl_restore_steps(case.backup,{},false)
  local res=E.apply(ctx,plan,nil,nil,case.ram..'/j.json','gl-restore',false,false)
  out={phase=res.phase,failed=res.failed,gl_route=res.gl_route,gl_late=res.gl_late,gl_seconds=res.gl_seconds,calls=calls,t=t}
elseif case.op=='sleep' then
  package.preload['nixio']=function() error('no nixio') end
  package.preload['socket']=function() error('no socket') end
  local ran={}
  os.execute=function(cmd)
    ran[#ran+1]=cmd
    if string.match(cmd,'^sleep %d+%.%d+$') then return 256 end  -- BusyBox: sleep: invalid number '0.99'
    return 0
  end
  local E=require('ov_exec')
  local ctx=E.ctx('/nonexistent','/tmp/ov-e72w-sleep',{},nil)
  ran={}  -- (the mkdir of the context is not a sleep)
  ctx:sleep(0.99)
  ctx:sleep(0.2)
  ctx:sleep(2)
  ctx:sleep(0)
  out={ran=ran,frac=E.frac_sleep}
elseif case.op=='pure' then  -- Н6 / Н7 / Н5: pure answers
  local P=require('ov_plan')
  local Ctl=require('ov_ctl')
  out={unfinished={},warm_wait=Ctl.warm_wait(case.cfg)}
  for i,f in ipairs(case.facts or {}) do out.unfinished[i]=P.gl_backup_unfinished(case.backup,f) end
  local m=model10(10)
  local skip={}
  local to,fresh,untried=Ctl.walk_pick(m,case.st or {},'t1',case.now or 100,setmetatable(case.wcfg or {},{__index=Ctl.CFG}),skip,{},true,false)
  out.pick={to,fresh,untried}
  local act=Ctl.decide(m,{fails={t1=1}},{t1={ok=false}},10,{},nil,{})
  out.alldead={act['do'],act.code,act.all_dead}
elseif case.op=='rpcrestore' then  -- Н4: the RPC answers at once, the return runs in `restore-bg`
  local A=dofile(dir..'/ov_main.lua')
  local lines={}
  local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  app.root=case.root
  app.ctx.run=function() return 1,'' end
  local r1=json.decode(app:rpc('ownvpn',json.encode({action='restore',version=0})))
  local spawned=require('ov_exec').read_json(case.root..'/spawned.json')
  local r2=json.decode(app:rpc('ownvpn',json.encode({action='restore',version=0})))
  local stale=app:cmd_restore_bg('not-mine')
  local id=spawned and spawned[#spawned] or nil
  local f=io.open(case.conf..'/mode.json','w');f:write('{"mode":"off"}');f:close()
  local bg=app:cmd_restore_bg(id)
  local E2=require('ov_exec')
  out={r1={code=r1.code,done=r1.done,restore=r1.status.restore},cmd=spawned and spawned[#spawned-1] or nil,
    r2={code=r2.code,done=r2.done},stale=stale,bg=bg,after=E2.read_json(case.ram..'/restore.json'),
    op=E2.read_json(case.ram..'/restore-op.json') or json.null}
elseif case.op=='kmsg' then
  local q={'6,1,2,-;first record\n',false}
  local function rd()
    local x=table.remove(q,1)
    if x==false then return false,11,'Resource temporarily unavailable' end
    return x
  end
  local fd={setblocking=function() end,seek=function() end,read=function() return rd() end}
  package.loaded['nixio']={open=function() return fd end}
  local NW=require('ov_netwd')
  local k=NW.kmsg('/dev/kmsg')
  local ok,res=pcall(function() return k.lines() end)
  local ok2,res2=pcall(function() return k.lines() end)
  out={ok=ok,lines=ok and res or tostring(res),ok2=ok2,lines2=ok2 and res2 or tostring(res2)}
end
print(json.encode(out))
