-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-98 core: the Lua side of test_ov_core98.py. One JSON case on stdin -> one JSON answer on stdout.
--   drift        {pairs, tokens}: ov_ovpn.argv_drift / argv_tokens
--   launch_drift {cases}: ov_ovrun.launch_drift(entry, idx, dev, run_dir, argv, mgmt, nets)
--   pfile        {cases}: ov_persist.file(snap, boot, now, wall, synced, spent, rec)
--   restore      {cases}: ov_persist.restore(saved, boot, now, wall, synced, cfg)
--   rearm_steps  {states}: ov_plan.rearm_steps(desired)
--   glcool       {conf, ram, steps}: App:glcool_now after the file is (re)written in between (Nano ret97 X1)
--   rearm_app    {conf, ram, state, ticks, fail}: App:kernel_unread x ticks (AR-20) -> {runs, lines}
--   walk_wan     {conf, ram}: A-06 - a withdrawal while the WAN is down is written at the urgent cadence
--   dir_sync     {path}: AR-19 - the directory sync after the rename without nixio
--   refresh      {conf, ram, ticks}: App:ovpn_refresh over fake members (stale launch restart)
--   leave_hs     {settings}: App:leave_hs
--   defaults     {}: the defaults of the account knobs (AR-07)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_core98.lua <dir of the module's lua files>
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
local O=require('ov_ovpn')
local R=require('ov_ovrun')
local PE=require('ov_persist')
local P=require('ov_plan')
local E=require('ov_exec')
local S=require('ov_stops')
local function enc(x) local t=json.encode(x);return (t:gsub('{}','[]')) end
local function deep(v) if type(v)~='table' then return v end;local o={};for k,x in pairs(v) do o[k]=deep(x) end;return o end

if case.op=='drift' then
  local out={drift={},tokens={}}
  for i,p in ipairs(case.pairs) do out.drift[i]=O.argv_drift(p[1],p[2]) end
  for i,a in ipairs(case.tokens) do out.tokens[i]=O.argv_tokens(a) end
  print(enc(out))
  return
end

if case.op=='launch_drift' then
  local out={}
  for i,c in ipairs(case.cases) do out[i]=R.launch_drift(c.entry,c.idx,c.dev,c.run_dir,c.argv,c.mgmt,c.nets) end
  print(enc(out))
  return
end

if case.op=='pfile' then
  local out={}
  for i,c in ipairs(case.cases) do out[i]=PE.file(c.snap,c.boot,c.now,c.wall,c.synced,c.spent,c.rec) end
  print(enc(out))
  return
end

if case.op=='restore' then
  local out={}
  for i,c in ipairs(case.cases) do
    local snap,info=PE.restore(c.saved,c.boot,c.now,c.wall,c.synced,c.cfg or {})
    out[i]={nul(snap),info}
  end
  print(enc(out))
  return
end

if case.op=='rearm_steps' then
  local out={}
  for i,d in ipairs(case.states) do out[i]=P.rearm_steps(d) end
  print(enc(out))
  return
end

if case.op=='glcool' then
  local a=A.new(case.conf,case.ram,function() end)
  a.ctx.boot_id=function() return 'b1' end
  local out={}
  for i,s in ipairs(case.steps) do
    local path=case.ram..'/gl-ovpn-cool.json'
    if s.write~=nil then local f=io.open(path,'wb');f:write(json.encode(s.write));f:close() end
    if s.remove then os.remove(path) end
    out[i]=nul(a:glcool_now(s.now))
  end
  print(enc(out))
  return
end

if case.op=='rearm_app' then
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local runs={}
  a.ctx.run=function(_,argv,stdin)
    runs[#runs+1]={table.concat(argv,' '),stdin~=nil}
    for _,f in ipairs(case.fail or {}) do if argv[1]==f then return 1,'','' end end
    return 0,'',''
  end
  a.committed=function() return case.state end
  local codes={}
  for i=1,case.ticks do codes[i]=a:kernel_unread({code='VPN-OWN-033'}) end
  print(enc({runs=runs,lines=lines}))
  return
end

if case.op=='walk_wan' then
  local a=A.new(case.conf,case.ram,function() end)
  a.ctx.boot_id=function() return 'b1' end
  a.ctx.clock=function() return 0 end
  a.ctx.wall=function() return 1800000000 end
  a.clock_synced=function() return true end
  local st1={wan='up',failed_at={t1={s1=5,s2=95}},walk_ep={t1=5}}
  a:walk_save(st1,0)
  local f0=E.read_file(a:p(PE.FILE))
  local st3=deep(st1);st3.wan='down'
  local st4=a:walk_wan({wan='up'},st3,{},100)
  a:walk_save(st4,100)
  local f1=E.read_file(a:p(PE.FILE))
  print(enc({first=f0~=nil,written=f1~=f0,urg=a.wurg==true,file=E.read_json(a:p(PE.FILE))}))
  return
end

if case.op=='dir_sync' then
  local n=0
  E.dir_sync=function() n=n+1 end
  E.write_json(case.path,{a=1})
  local n1=n
  E.write_json(case.path,{a=2},false)
  print(enc({sync=n1,nosync=n-n1,nixio=pcall(require,'nixio')}))
  return
end

if case.op=='refresh' then
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  a.ovlogins_in=function() end
  a.ovacct_in=function() end
  a.ovlogins_out=function() end
  a.ovacct_out=function() end
  local calls={}
  local tun={}
  a.ov={}
  a.ovcheck={}
  local out={}
  for i,tk in ipairs(case.ticks) do
    for tid,x in pairs(tk.tunnels or {}) do
      local t=tun[tid]
      if t==nil then
        t={st={},cfg={}}
        function t.restart(self,now,wait)
          calls[#calls+1]={self.id,now,wait}
          local r=deep(self.res) or {ok=nil,pending=true,gen=7}
          if r.pending then self.job={gen=r.gen} end
          return r
        end
        tun[tid]=t;a.ov[tid]=t
      end
      t.id=tid
      for _,k in ipairs({'stale','dev','table','res','st'}) do if x[k]~=nil then t[k]=deep(x[k]) end end
      if x.job_done then t.job=nil end
      if x.no_table then t.table=nil end
      a.ovcheck[tid]={verdict=x.verdict or 'alive'}
    end
    out[i]=nul(a:ovpn_refresh(tk.now))
  end
  print(enc({out=out,calls=calls,lines=lines}))
  return
end

if case.op=='leave_hs' then
  local a=A.new(case.conf,case.ram,function() end)
  local out={}
  for i,s in ipairs(case.settings) do
    for k,v in pairs(s) do a.settings[k]=v end
    out[i]=a:leave_hs()
  end
  print(enc(out))
  return
end

if case.op=='defaults' then
  local a=A.new(case.conf,case.ram,function() end)
  local Ctl=require('ov_ctl')
  print(enc({knob=S.knob('sessions_others'),settings=a.settings.sessions_others,fails=a.settings.fails_needed,
    map=A.product_map({account_sessions_other=false}).sessions_others,map_bad=A.product_map({account_sessions_other='x'}).sessions_others,
    ovpn=O.CFG and O.CFG.sessions_others or json.null}))
  return
end
if case.op=='again_ok' then  -- a12-98 X2 (see py again_py)
  local io_=R.FakeIO(case.script)
  local t=R.Tunnel(case.entry,case.table,nil,case.run,case.target,function() end,io_,nil)
  t:connect(0,1000)
  t:check(1195)
  local out={}
  local function add(x) out[#out+1]=x;out[#out+1]=t.gone==true end  -- a13-157
  add(t:again_ok(1196))
  t:check(1200)
  add(t:again_ok(1201))
  t:reap(1201)
  add(t:again_ok(1201))
  t:switch(1201)
  add(t:again_ok(1202))
  print(enc(out))
  return
end

if case.op=='enable_walk' then
  local lines,kinds,saved={},{},{}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local c=case.case
  local clk=1000
  a.ctx.clock=function() return clk end
  a.want=function(_,m,only) return {links={},peers={},routes={},rules={},owned={},lanes={},only=only} end
  a.converge=function(_,m,desired,kind,fail_closed,async_devs,hs)
    kinds[#kinds+1]={kind,nul(hs)}
    if kind~='boot-pair' then return {phase='COMMITTED',waited={}} end
    clk=clk+c.step
    local ch,t
    for _,x in ipairs(m.channels) do if x.role=='pair' then ch=x;break end end
    for _,x in ipairs(m.tunnels) do if x.id==ch.active then t=x end end
    for _,s in ipairs(c.live or {}) do if s==t.active then return {phase='COMMITTED',waited={{t.dev,3,true}}} end end
    if c.loud then return {phase='ROLLED-BACK',waited={}} end
    return {phase='ROLLED-BACK',waited={{t.dev,hs,false}}}
  end
  a.save_model=function(_,m) for _,x in ipairs(m.tunnels) do if x.id=='t1' then saved[#saved+1]=x.active end end end
  a.lanes_sync=function() return true end
  local ok=a:bring_up(deep(case.model))
  local act
  for _,x in ipairs(a.enable_model.tunnels) do if x.id=='t1' then act=x.active end end
  local said={}
  for _,l in ipairs(lines) do if string.find(l,'VPN-OWN-012',1,true) then said[#said+1]=l end end
  print(enc({ok=ok,walk=a.enable_walk_info or json.null,active=act,saved=saved,kinds=kinds,said=said}))
  return
end
error('unknown op '..tostring(case.op))
