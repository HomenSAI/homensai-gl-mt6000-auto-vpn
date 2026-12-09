-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-130 judge v2: the Lua twin of test_ov_judge130 - stdin {model, cfg, ticks: [probes], evs: [judge inputs], texts: [web outputs]}
-- -> one JSON line {rows: [[t, do, code, dead_now codes]], judged: [...], parsed: [...], script}; arg[1] = the Lua library dir
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local Ctl=require('ov_ctl')
local J=require('ov_judge')
local inp=json.decode(io.read('*a'))
local model,cfg,st,rows=inp.model,inp.cfg,{},{}
for i,probes in ipairs(inp.ticks or {}) do
  local now=i-1
  local act
  act,st=Ctl.decide(model,st,probes,now,cfg,nil,{ovpn_next={v1=true}})
  st.ev={}
  local dn={}
  for _,d in ipairs(act.dead_now or {}) do dn[#dn+1]=d.code end
  rows[#rows+1]={now,act['do'],act.code or json.null,dn}
  st=Ctl.prune(st,now,cfg)
end
local judged={}
for i,ev in ipairs(inp.evs or {}) do
  if ev.sites==json.null then ev.sites=nil end
  if ev.wan==json.null then ev.wan=nil end
  local j=J.judge(ev)
  judged[i]={j.verdict,j.kind or json.null,j.need_sites,j.why}
end
local parsed={}
for i,t in ipairs(inp.texts or {}) do parsed[i]=J.web_parse(t) or json.null end
io.write(json.encode({rows=rows,judged=judged,parsed=parsed,script=J.web_script('ovw1',5358)}),'\n')
