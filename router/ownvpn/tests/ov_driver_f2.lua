-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_f2.json on the Lua twins of the stage Ф2 pure parts and prints the answers as JSON
-- (test_ov_f2.py compares them with the Python reference). usage: lua5.1 ov_driver_f2.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local Ctl=require('ov_ctl')
local D=require('ov_dns')
local E=require('ov_exec')
local I=require('ov_import')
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
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=strip(json.decode(raw))
local out={ctl={},plans={},restarts={},nft={},kernel={},meta_text={},proof={},providers={}}
for i,s in ipairs(cases.ctl) do
  local model=s.model=='cost' and cases.model_cost or cases.model
  local st,trail={},{}
  for k,t in ipairs(s.ticks) do
    local probes,now,wan,ok=t[1],t[2],t[3],t[4]
    local act
    act,st=Ctl.decide(model,st,probes,now,s.cfg,wan)
    if act['do']=='server' or act['do']=='restart' or act['do']=='switch' then
      st=Ctl.after(st,act,ok,now,s.cfg)
      if ok and act['do']=='switch' then model=Mo.switch_member(model,act.channel,act.tunnel)
      elseif ok and act['do']=='server' then model=Mo.apply_server(model,act.tunnel,act.server) end
    end
    st=Ctl.prune(st,now,s.cfg)
    trail[k]={act=act,st=st,timeout={t1=Ctl.probe_timeout(st,'t1'),t2=Ctl.probe_timeout(st,'t2')},
      loss={t1=Ctl.loss(st,'t1'),t2=Ctl.loss(st,'t2')}}
  end
  out.ctl[i]=trail
end
for i,p in ipairs(cases.plans) do out.plans[i]=P.build(p.desired,p.observed,p.fail_closed==true) end
for i,r in ipairs(cases.restarts) do out.restarts[i]=P.restart_steps(r.peer,r.seconds) end
for i,n in ipairs(cases.nft) do out.nft[i]=P.nft_text(n.input[1],n.input[2],n.input[3],n.input[4]) end
local m=cases.model
out.desired_opts=Mo.desired(m,nil,{['local']={'br-guest','ovw9','br-lan','bad name',7},dns=5358,conntrack=true})
out.closed_opts=E.closed(out.desired_opts)
for i,k in ipairs(cases.kernel) do out.kernel[i]=K.observe(k.raw,m,{},k.hint) end
for i,c in ipairs(cases.meta_text) do out.meta_text[i]=K.nft_meta_text(c.input) or json.null end
out.rules=K.parse_rules(cases.rules.input)
for i,c in ipairs(cases.proof) do out.proof[i]=Pr.verify(c.server or cases.proof_server,c.input) end
local mp=cases.model_pool
local applied=Pr.apply(mp,'s4','203.0.113.59')
out.proof_model={candidates=Pr.candidates(mp),candidates_after=Pr.candidates(applied),
  url=Pr.query_url('https://api.nordvpn.com/v1/servers','de1559.nordvpn.com'),
  url_bad=Pr.query_url('https://x','berlin.de.wg.nordhold.net'),applied=applied,ok=Pr.mark_ok(applied,'s4'),
  reverted=Pr.revert(applied,'s4'),refused=Pr.refuse(mp,'s4','key')}
out.dns={servers=D.servers(m,{'1.1.1.1'}),text=D.servers_text(m,{'1.1.1.1'}),
  text_default=D.servers_text(cases.model_nodns,{'1.1.1.1','bad','9.9.9.9'}),
  conf=D.conf_text(5358,'/var/run/homensai-ov/dns-servers'),devs=D.pair_devs(m)}
do  -- a13-129 (see gen_ov_cases_f2.py)
  local up,rest=D.split_upstream(D.servers_text(m,{'1.1.1.1'},{'b.example.com','a.example.com'},5357,{t9='ovo53'}))
  out.dns.split={up,rest}
  local bad={};for _,x in ipairs(up) do bad[#bad+1]=x end;bad[#bad+1]='bad';bad[#bad+1]=7
  out.dns.conf_up=D.conf_text(5358,'/var/run/homensai-ov/dns-servers',{'br-guest'},bad)
end
for i,p in ipairs(cases.providers) do out.providers[i]=I.provider_of(p.input[1],p.input[2]) end
print(json.encode(out))
