-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-96: the Lua side of test_ov_persist96.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit         {cases}: ov_persist / ov_ctl.prune shared cases (see py unit_py) -> [answers]
--   run          {spec, conf, ram}: the time-driven walk with a power cut / a WAN outage (see py run_p96) -> summary
--   restore_app  {conf, ram, boot, now, wall, synced}: App:walk_restore on prepared files -> [log lines]
--   clear_app    {conf, ram}: App:walk_clear (a12-96 merge, test_ov_merge96) -> {ok}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_persist96.lua <dir of the module's lua files>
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
local PE=require('ov_persist')
local E=require('ov_exec')
local C=function(k) return require('ov_codes').code(k) end
local ATTEMPT,WG_SILENT=10,6
local W0=1800000000
local function copy(a,x) local o={};for k,v in pairs(a or {}) do o[k]=v end;for k,v in pairs(x or {}) do o[k]=v end;return o end
local function deep(v) if type(v)~='table' then return v end;local o={};for k,x in pairs(v) do o[k]=deep(x) end;return o end
local function enc(x) local t=json.encode(x);return (t:gsub('{}','[]')) end

if case.op=='unit' then
  local out={}
  for i,c in ipairs(case.cases) do
    c=deep(c)
    local r
    if c.op=='snapshot' then r=PE.snapshot(c.st,c.hosts)
    elseif c.op=='change' then r=nul(PE.change(c.old,c.new))
    elseif c.op=='due' then r={PE.due(c.last,c.kind,c.writes,c.now),PE.gap(c.kind,c.writes,c.now)}
    elseif c.op=='restore' then
      local snap,info=PE.restore(c.saved,c.boot,c.now,c.wall,c.synced,{})
      r={nul(snap),info}
    elseif c.op=='reage_after' then
      local snap,info=PE.restore(c.saved,c.boot,c.now,0,false,{})
      local s2,i2=PE.reage(snap,info.reage,c.later,c.wall_later,{})
      r={s2,i2}
    elseif c.op=='freeze' then r=PE.freeze(c.raw,c.d)
    elseif c.op=='freeze_reage' then  -- a12-97 critic A-03 (test_ov_core97): restore (no NTP) -> WAN down d s -> NTP: the holds age too
      local snap,info=PE.restore(c.saved,c.boot,c.now,0,false,{})
      PE.freeze(snap.ctl,c.d,info.reage)
      for _,rec in pairs(snap.hosts) do  -- what the daemon's App:walk_freeze_hosts does at the same moment
        for _,x in pairs(rec.soft or {}) do x[2]=x[2]+c.d end
        for h,v in pairs(rec.held or {}) do rec.held[h]=v+c.d end
      end
      local s2,i2=PE.reage(snap,info.reage,c.later,c.wall_later,{})
      r={s2,i2}
    elseif c.op=='withdraw' then local st,sids=PE.withdraw(c.st,c.t0,c.t1);r={st,sids}
    elseif c.op=='keep' then r=PE.keep_episodes(c.st,c.now)
    elseif c.op=='prune' then local s=Ctl.prune(c.st,c.now,{});r={walk_ep=nul(s.walk_ep),ep_keep=nul(s.ep_keep)}
    else error('op '..tostring(c.op)) end
    out[i]=r
  end
  print(json.encode(out))
  return
end

if case.op=='restore_app' then
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  a.ctx.clock=function() return case.now end
  a.ctx.wall=function() return case.wall end
  a.ctx.boot_id=function() return case.boot end
  a.clock_synced=function() return case.synced==true end
  a:walk_restore()
  print(json.encode(lines))
  return
end

if case.op=='clear_app' then  -- a12-96 merge (Fable OG2-07): App:walk_clear also forgets the flash copy (test_ov_merge96)
  local a=A.new(case.conf,case.ram,function() end)
  a:walk_clear()
  print(json.encode({ok=true}))
  return
end

if case.op=='enable_clears' then  -- a12-97 critic A-05 (test_ov_core97): cmd_enable forgets an old walk memory before bring_up
  local a=A.new(case.conf,case.ram,function() end)
  a.mode_allowed=function() return {ok=true} end
  a.mode=function() return 'off' end
  a.gate=function() return {ok=true,reasons={}} end
  a.model=function() return {tunnels={}} end
  a.gl_backup_read=function() return nil end
  a.gl_backup=function() return {} end
  a.gl_backup_write=function() return true end
  a.boot_notes=function() end
  a.wan_mtu_read=function() end
  a.enable_claim=function() return nil end
  a.bring_up=function() error('STOP',0) end
  local ok,err=pcall(a.cmd_enable,a)
  if ok or tostring(err)~='STOP' then error('not stopped at bring_up: '..tostring(err)) end
  print(json.encode({ok=true}))
  return
end

if case.op=='freeze_hosts' then  -- a12-96 review O1-01: the host records move with the freeze, a shared table once (test_ov_merge96)
  local a=A.new(case.conf,case.ram,function() end)
  local st=deep(case.st)
  a.ov={v1={st=st}}
  a.ovhosts={v1={soft=st.soft,held=st.held}}  -- the very tables (like ovhosts_in)
  local raw=deep(case.raw)
  a:walk_freeze_hosts(raw,case.d)
  print(enc({raw=raw,st=st,file=E.read_json(a:r('ovpn-hosts.json'))}))
  return
end

if case.op=='ovpn_next' then  -- a12-96 review O1-02: a bad executor / a start back-off has no host to try (test_ov_merge96)
  local a=A.new(case.conf,case.ram,function() end)
  a.ovlogins_in=function() end
  a.ovacct_in=function() end
  local out={}
  for i,x in ipairs(case.tunnels) do
    local t={entry=x.entry,idx=x.idx,st=x.st or {},cfg=x.cfg or {},bad=x.bad,errs=x.errs or {0,nil}}
    a.ov={v1=t}
    local nx=a:ovpn_next(case.now)
    local w=a:ovpn_waits(case.now)
    out[i]={next=nx.v1,wait=w.v1 or json.null}
  end
  print(json.encode(out))
  return
end

-- op 'run' (see py run_p96)
local spec=case.spec
local conf,ram=case.conf,case.ram
local clk={now=0,base=0,boot='b1',synced=true}
local lines={}
local function mk()
  local a=A.new(conf,ram,function(l) lines[#lines+1]=l end)
  a.ctx.clock=function() return clk.now end
  a.ctx.wall=function() return W0+clk.base+clk.now end
  a.ctx.boot_id=function() return clk.boot end
  a.clock_synced=function() return clk.synced end
  return a
end
local function epf(t) return t.ep~=nil and {ep=t.ep} or nil end
local app=mk()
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
local t={entry=ent,idx=0,st={},cfg=ocfg}
app.ov={v1=t}
local st,cut,kill={},spec.cut or 30,spec.kill or 'ov'
local wg_alive={}
for _,x in ipairs(spec.wg_alive or {}) do wg_alive[x]=true end
local carrying=true
local out={ov={},wg={},sw={},walk={},codes={},writes={}}
local rb,wd=spec.reboot,spec.wan_down
local rebooted,last_text=false,nil
local seen=0
local flash=conf..'/'..PE.FILE
while clk.base+clk.now<spec.ticks do
  local now=clk.now
  local T=clk.base+now
  if spec.wg_back and T>=spec.wg_back[1] then wg_alive[spec.wg_back[2]]=true end
  if kill=='wg' and T>=cut and not spec.wg_keep then
    wg_alive={}
    for _,x in ipairs(spec.wg_after or {}) do wg_alive[x]=true end
  end
  if rb and not rebooted and T>=rb.at then
    rebooted=true  -- the power goes: RAM and the processes die, the flash stays (see py)
    local marks={}
    for _,k in ipairs({'last','unclean'}) do marks[k]=t.st[k] end
    local lf=O.logins_file(t.st.logins or {},clk.boot,now,marks)
    os.execute("rm -rf '"..ram.."' && mkdir -p '"..ram.."'")
    clk.base=T+rb.off-rb.up;clk.now=rb.up;clk.boot='b2';clk.synced=rb.synced==true
    now=clk.now
    T=clk.base+now
    app=mk()
    app:walk_restore()
    local raw=E.read_json(ram..'/ctl.json')
    st=type(raw)=='table' and raw or {}
    local t2={entry=ent,idx=t.idx,cfg=ocfg}
    t2.st=O.marks_load(lf,'b2',now)
    t2.st.logins=(O.logins_load(lf,'b2',now,O.login_keep(ocfg)))
    app:ovhosts_in('v1',t2)
    t=t2
    app.ov={v1=t}
    carrying=false
  end
  local just=false
  if rb and rebooted and rb.ntp~=nil and not clk.synced and now>=rb.ntp then clk.synced=true;just=true end
  local wan_down=wd~=nil and T>=wd[1] and T<wd[2]
  local raw=strip(json.decode(json.encode(st)))
  raw=app:walk_freeze(app:walk_reage(raw,now,cfg),now)
  st=Ctl.prune(raw,now,cfg)
  if just then  -- Nano n96persist X1 (see py)
    local fa,ep={},{}
    for k in pairs((st.failed_at or {}).t1 or {}) do fa[#fa+1]=k end
    for k in pairs(st.walk_ep or {}) do ep[#ep+1]=k end
    table.sort(fa);table.sort(ep)
    out.fa_ntp=fa;out.ep_ntp=ep
  end
  local tun=model.tunnels[1]
  local ov_ok=carrying and not (kill=='ov' and T>=cut) and not wan_down
  local wg_ok=wg_alive[tun.active]==true and not wan_down
  app:ovpn_ep(st)
  local nxt=PF.pick(ent,t.idx,t.st,now,ocfg,epf(t))
  local w,f=app:ovpn_waits(now)
  local facts={ovpn_next={v1=nxt~=nil},ovpn_wait=w,ovpn_fresh=f}
  local act
  local wan=nil
  if wan_down then wan=false end
  act,st=Ctl.decide(model,st,{t1={ok=wg_ok},v1={ok=ov_ok}},now,cfg,wan,facts)
  st=app:walk_wan(raw,st,act,now)
  local dt=1
  local d=act['do']
  if d=='switch' then
    st=Ctl.after(st,act,true,now,cfg)
    model=Mo.switch_member(model,act.channel,act.tunnel)
    out.sw[#out.sw+1]={T,act.tunnel,act.code,nul(act.bridge)}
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
      if kill=='ov' or wan_down then
        t.st=O.soft_failed(t.st,h,now+ATTEMPT,ocfg,{wan_up=true})
        st=Ctl.resolve_pending(st,'v1',false,now+ATTEMPT,cfg)
      else
        st=Ctl.resolve_pending(st,'v1',true,now+ATTEMPT,cfg)
        carrying=true
      end
      out.ov[#out.ov+1]={T,h}
      dt=ATTEMPT
    end
  elseif d=='server' or d=='restart' then
    local sid=d=='server' and act.server or tun.active
    local cut_by_wan=wd~=nil and T<wd[1] and wd[1]<=T+WG_SILENT
    local ok=wg_alive[sid]==true and not cut_by_wan
    if act.optional or act.fresh or act.async then
      if d=='server' then model=Mo.apply_server(model,'t1',act.server) end
      st=Ctl.start_pending(st,act,now,cfg)
    else
      st=Ctl.after(st,ok and act or copy(act,{silent=WG_SILENT,diag=C('OWN-HS-SILENT')}),ok,now+(ok and 0 or WG_SILENT),cfg)
      if ok and d=='server' then model=Mo.apply_server(model,'t1',act.server) end
      dt=ok and 1 or WG_SILENT
    end
    out.wg[#out.wg+1]={T,d,sid,ok}
  end
  for _,e in ipairs(st.ev) do
    if e.code==C('OWN-WALK-DONE') then out.walk[#out.walk+1]={T,nul(e.tunnel),e.why or e.bridge or ''} end
  end
  st.ev={}
  app:ovhosts_out('v1',t)
  app:walk_save(st,now)
  local text=E.read_file(flash)
  if text~=nil and text~=last_text then out.writes[#out.writes+1]=T end
  last_text=text
  for i=seen+1,#lines do
    local ln=lines[i]
    local num=string.match(ln,'VPN%-OWN%-(33[3-8])')
    if num then
      local why=string.match(ln,'%f[%w]why=([%w_]*)')
      local ck=string.match(ln,'%f[%w]clock=([%w_]*)')
      local v=''
      if why~=nil and why~='' then v=why elseif ck~=nil then v=ck end
      out.codes[#out.codes+1]={T,'VPN-OWN-'..num,v}
    end
  end
  seen=#lines
  clk.now=now+dt
end
out.carrier=model.channels[1].active
print(enc(out))
