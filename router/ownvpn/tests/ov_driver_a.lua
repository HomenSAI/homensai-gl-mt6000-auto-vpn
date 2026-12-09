-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_a.json (stage A) on the Lua twins and prints the answers as JSON (test_ov_a.py
-- compares them with the Python reference). usage: lua5.1 ov_driver_a.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local Ctl=require('ov_ctl')
local G=require('ov_gate')
local H=require('ov_health')
local K=require('ov_kernel')
local Mo=require('ov_model')
local P=require('ov_plan')
local Pr=require('ov_proof')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=strip(json.decode(raw))
local out={health={},adjust={},hsdiag={},hsdiag_codes={},jitter={},mtu={},ctl={},plans={},nft={},proof={},gates={}}
for i,s in ipairs(cases.health) do
  local h,trail={},{}
  for k,t in ipairs(s.ticks) do
    local info
    h,info=H.track(h,t[1],t[2],t[3],t[4],1.0,contains(s.wan_down or {},k-1))
    if s.end_after==nil or contains(s.end_after,k-1) then h=H.tick_end(h,t[1]) end
    trail[k]={h=h,info=info}
  end
  out.health[i]=trail
end
for i,a in ipairs(cases.adjust) do out.adjust[i]=H.adjust(a.probes,a.info,a.window) end
out.rx_window={}
for i,w in ipairs(cases.rx_window) do
  local r=H.rx_window(w.input[1],w.input[2])
  if r==nil then out.rx_window[i]=json.null else out.rx_window[i]=r end
end
out.rx_of={}
local rxs={K.rx_of(cases.rx_of.text,'ovw1','pubA'),K.rx_of(cases.rx_of.text,'ovw3','pubB'),K.rx_of(cases.rx_of.text,'ovw2','pubA'),
  K.rx_of(nil,'ovw1','pubA')}
for i=1,4 do if rxs[i]==nil then out.rx_of[i]=json.null else out.rx_of[i]=rxs[i] end end
for i,c in ipairs(cases.hsdiag) do out.hsdiag[i]=H.hsdiag_counts(c.text,c.host) or json.null end
for i,c in ipairs(cases.hsdiag_codes) do out.hsdiag_codes[i]=H.hsdiag_code(c.input[1],c.input[2]) or json.null end
for i,c in ipairs(cases.jitter) do out.jitter[i]=H.jitter(c.input[1],c.input[2],c.input[3],c.input[4]) end
for i,c in ipairs(cases.mtu) do out.mtu[i]=H.tunnel_mtu(c.input[1],c.input[2]) end
for i,s in ipairs(cases.ctl) do
  local model=cases.model
  local st,trail={},{}
  for k,t in ipairs(s.ticks) do
    local probes,now,wan,ok,extra=t[1],t[2],t[3],t[4],t[5] or {}
    local act
    act,st=Ctl.decide(model,st,probes,now,s.cfg,wan,extra.facts)
    if act['do']=='server' or act['do']=='restart' or act['do']=='switch' then
      local a2={}
      for kk,v in pairs(act) do a2[kk]=v end
      a2.silent=extra.silent;a2.diag=extra.diag
      st=Ctl.after(st,a2,ok,now,s.cfg,model)  -- a12-88: like ov_main (see gen_ov_cases_a)
      if ok and act['do']=='switch' then model=Mo.switch_member(model,act.channel,act.tunnel)
      elseif ok and act['do']=='server' then model=Mo.apply_server(model,act.tunnel,act.server) end
    end
    st=Ctl.prune(st,now,s.cfg)
    local ev=st.ev
    st.ev={}
    trail[k]={act=act,st=st,ev=ev}
  end
  out.ctl[i]=trail
end
do  -- pending with probation and generations (see gen_ov_cases_a.pending_run)
  local cfg={jitter=0,check_after=99,pending_wait=11}
  local st={strikes={s3={1,0}}}
  st=Ctl.start_pending(st,{['do']='server',tunnel='t2',server='s3',code='VPN-OWN-012',optional=true},1,cfg)
  local seqs={{{t1=true,t2={ok=true,gen=0}},2},{{t1=true,t2=true},3},{{t1=true,t2=false},4},{{t1=true,t2=true},5},
    {{t1=true,t2=true},6}}
  out.pending={}
  for i,x in ipairs(seqs) do
    local act
    act,st=Ctl.decide(cases.model,st,x[1],x[2],cfg,true)
    out.pending[i]={act=act,st=st}
  end
end
out.afters={}
for i,a in ipairs(cases.afters) do out.afters[i]=Ctl.after(a.st,a.action,a.ok,a.now,{jitter=0}) end
do
  local x2=Ctl.start_pending({check={servers={'s2','s3','s6'},tunnel='t2',tried=false,suspect=false,n=0,t=10},
    good={t2='s8'}},{['do']='restart',tunnel='t2',check=true,optional=true},5,{jitter=0})
  local _,o2=Ctl.decide(cases.model,x2,{t1=true,t2=false},20,{jitter=0},true)
  out.x2={st=x2,out=o2}
  local a3,s3=Ctl.decide(cases.model,cases.x3.st,{t1=false,t2=false},52,{jitter=0,attempts_per_min=2,restart='off'},true)
  out.x3={a3,s3}
  local ab,sb=Ctl.decide(cases.model,cases.xb.st,{t1=true,t2=false},50,{jitter=0},true)
  out.xb={ab,sb}
end
for i,p in ipairs(cases.plans) do out.plans[i]=P.build(p.desired,p.observed,p.fail_closed==true) end
out.others_async={}
for _,t in ipairs({'t1','t2','t3','x'}) do out.others_async[t]=Mo.others_async(cases.others_async.model,t) end
out.restart_name=P.restart_steps(cases.restart_name.peer,6)
for i,n in ipairs(cases.nft) do out.nft[i]=P.nft_text(n.input[1],n.input[2],n.input[3],n.input[4],n.input[5]) end
out.desired_mtu=Mo.desired(cases.model,nil,{wan_mtu=1492})
local ki=cases.kernel_input
local routes,holes,foreign=K.parse_routes(ki.routes)
out.kernel={routes={routes,holes,foreign},marks=K.foreign_marks(ki.rules),marks_bad=K.foreign_marks('x') or json.null,
  meta_text=K.nft_meta_text(ki.text),
  observe=K.observe({wg=ki.wg,addr=json.encode({{ifname='ovw1',mtu=1420,flags={'UP'},addr_info={}}}),routes=ki.routes,
    rules=ki.rules},cases.model,{},{})}
for i,c in ipairs(cases.proof) do out.proof[i]=Pr.verify(cases.proof_server,c.input) end
for i,g in ipairs(cases.gates) do out.gates[i]=G.check(g.facts,cases.gate_allow,g.boot) end
print(json.encode(out))
