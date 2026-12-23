-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-110 (analogs research 107, ideas 1, 2, 4, 7): the Lua side of test_ov_analogs110.py. One JSON case on stdin -> one JSON result
-- on stdout. usage: OV_MAIN_LIB=1 lua5.1 ov_driver_a110.lua <dir of the module's lua files>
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
local case=strip(json.decode(io.read('*a')))
local H=require('ov_health')
local out={}

if case.op=='quality' then  -- ov_health.quality over a sequence of probes (one memory)
  local q={}
  for i,r in ipairs(case.rows) do
    local o
    q,o=H.quality(q,r[1],r[2],r[3]==true,r[4],r[5],case.cfg,r[6]==true,r[7]==true)
    out[i]={ev=o.ev,loss=o.loss,rtt=o.rtt,n=o.n,force=o.force}
  end
  print(json.encode(out))
  return
end

if case.op=='tput' then  -- the pure throughput functions
  out.parse,out.judge,out.due,out.after,out.sig={},{},{},{},{}
  for i,t in ipairs(case.parse) do out.parse[i]=H.tput_parse(t) or false end
  for i,r in ipairs(case.judge) do out.judge[i]=H.tput_judge(r[1],r[2],r[3]) end
  for i,r in ipairs(case.due) do out.due[i]=H.tput_due(r[1],r[2],r[3],r[4]) or false end
  for i,r in ipairs(case.after) do local tp,c=H.tput_after(r[1],r[2],r[3],r[4]);out.after[i]={tp,c} end
  for i,r in ipairs(case.sig) do local s,a=H.signal_take(r[1],r[2],r[3]);out.sig[i]={s,a} end
  print(json.encode(out))
  return
end

if case.op=='decide' then  -- ov_ctl.decide + decide_lanes tick by tick (one controller memory), the actions not applied
  local Ctl=require('ov_ctl')
  local st={}
  for i,tk in ipairs(case.ticks) do
    local act,la
    act,st=Ctl.decide(case.model,st,tk.probes,tk.now,case.cfg,tk.wan)
    la,st=Ctl.decide_lanes(case.model,st,tk.probes,tk.now,case.cfg,case.lcfg,tk.wan)
    local dn={}
    for j,d in ipairs(act.dead_now or {}) do dn[j]={d.tunnel,d.code} end
    out[i]={act['do'],act.code,act.tunnel or false,act.server or false,dn,la['do'],la.tunnel or false,la.server or false}
  end
  print(json.encode(out))
  return
end

if case.op=='plan' then  -- the lane table's blackhole through up -> down -> back (ov_model.desired, ov_plan.build / after / routing_missing)
  local Mo=require('ov_model')
  local P=require('ov_plan')
  local full=Mo.desired(case.model,nil,case.opts)
  local down=Mo.desired(case.model,case.only,case.opts)
  local gone=Mo.desired(case.gone_model,nil,case.opts)
  local function argvs(p) local o={};for i,s in ipairs(p.steps) do o[i]=s.argv and table.concat(s.argv,' ') or ('wait '..tostring(s.wait)) end;return o end
  local a_full,a_down=P.after(full),P.after(down)
  out.holes_down=down.holes or {}
  out.up=argvs(P.build(full,nil))
  out.down=argvs(P.build(down,a_full))
  out.back=argvs(P.build(full,a_down))
  out.gone=argvs(P.build(gone,a_full))
  out.after_down_holes=a_down.blackholes
  local miss_obs={}
  for k,v in pairs(a_down) do miss_obs[k]=v end
  local bh={}
  for _,t in ipairs(a_down.blackholes) do if t~=case.lane_table then bh[#bh+1]=t end end
  miss_obs.blackholes=bh
  out.missing=P.routing_missing(down,miss_obs)
  out.missing_ok=P.routing_missing(down,a_down)
  print(json.encode(out))
  return
end

if case.op=='notice' or case.op=='analog' then
  local A=dofile(dir..'/ov_main.lua')
  local E=require('ov_exec')
  local app=A.new(case.conf,case.ram,function() end)
  app.root=case.root or ''
  for k,v in pairs(case.settings or {}) do app.settings[k]=v end
  if type(case.idpub)=='table' then app._idpub=case.idpub end  -- a13-148: the identities' public keys (no wg pubkey in the test)
  local said={}
  local say=A.App.say
  app.say=function(self,code,fields)
    local f={}
    for _,x in ipairs(fields or {}) do if x[2]~=nil then f[#f+1]={x[1],x[2]} else f[#f+1]={x[1]} end end
    said[#said+1]={code,f}
    return say(self,code,fields)
  end
  if case.op=='notice' then
    local clock=0
    os.time=function() return clock end  -- luacheck: ignore (the test clock)
    for i,s in ipairs(case.steps) do
      clock=s.t
      local r={}
      if s.release then r.told=app:notice_release(s.t) or false
      else r.told=app:notice(s.code,s.fields or {}) or false end
      r.data=E.read_json(app:r('notices.json')) or false
      out[i]=r
    end
    out={steps=out,said=said}
    print(json.encode(out))
    return
  end
  local runs={}
  app.ctx.run=function(_c,argv)
    runs[#runs+1]=table.concat(argv,' ')
    return 0,'',''
  end
  local steps={}
  for i,s in ipairs(case.steps) do
    said={}
    runs={}
    if s.result then local f=io.open(app:r('tput.out'),'w');f:write(s.result);f:close() end
    if s.rx then
      local f=io.open(case.root..'/sys/class/net/'..s.rx[1]..'/statistics/rx_bytes','w');f:write(s.rx[2]..'\n');f:close()
    end
    local hf=E.read_json(app:r('a110-hf.json'))
    hf=type(hf)=='table' and hf or {}
    local probes=app:analog_step(case.model,s.probes,s.st or {fails={},pending={}},s.now,hf)
    E.write_json(app:r('a110-hf.json'),hf,false)
    local codes={}
    for j,x in ipairs(said) do codes[j]=x end
    local sp=E.read_json(case.root..'/tput-spawned.json')
    os.remove(case.root..'/tput-spawned.json')
    local spawn=nil
    if type(sp)=='table' and #sp>=2 then spawn={sp[#sp-1],sp[#sp]} end
    steps[i]={probes=probes,said=codes,runs=runs,tp=hf.tp,spawn=spawn}
  end
  print(json.encode(steps))
  return
end

if case.op=='tputfetch' then  -- critic -110 H-1: App:cmd_tput_fetch with a fake ctx.run (see test_ov_a110.TputFetch)
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function() end)
  for k,v in pairs(case.settings or {}) do app.settings[k]=v end
  local calls={}
  app.ctx.run=function(_c,argv)
    local c={}
    for i,x in ipairs(argv) do c[i]=x end
    calls[#calls+1]=c
    local r=case.resp[string.find(argv[#argv],'dns.google',1,true) and 'doh' or 'curl']
    if r then return r[1],r[2],'' end
    return 1,'',''
  end
  app:cmd_tput_fetch(case.dev)
  local f=io.open(case.ram..'/tput.out','rb')
  local out=f:read('*a')
  f:close()
  print(json.encode({calls=calls,out=out}))
  return
end

if case.op=='tgtext' then  -- the product's Telegram text of a summary / quality / slow item
  package.path=case.tgdir..'/?.lua;'..package.path
  local T=require('telegram')
  local errdb=require('errdb')
  errdb.TABLE=case.errdb
  for i,it in ipairs(case.items) do out[i]={T.ownvpn_text(it,'ru',errdb.code_line),T.ownvpn_text(it,'en',errdb.code_line)} end
  print(json.encode(out))
  return
end
error('unknown op '..tostring(case.op))
