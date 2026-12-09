-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the sequences of ov_cases_w.json (the golden rule part two: the background check of spare WireGuard servers, OpenVPN
-- lanes, the second stage of a lane) on the Lua twin ov_ctl and prints the answers as JSON (test_ov_w.py compares them with
-- the Python reference).
-- usage: lua5.1 ov_driver_w.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local Ctl=require('ov_ctl')
local Mo=require('ov_model')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=strip(json.decode(raw))
local out={}
for i,s in ipairs(cases.ctl) do
  local model=cases.models[s.model]
  local st,trail={},{}
  for k,t in ipairs(s.ticks) do
    local probes,now,wan,ok,facts=t.probes,t.now,t.wan,t.ok,t.facts
    for _,op in ipairs(t.pre or {}) do st=Ctl.warm_note(st,op[2],op[3],op[4],s.cfg) end
    local act,lane
    act,st=Ctl.decide(model,st,probes,now,s.cfg,wan,facts)
    local act2=act
    if act['do']=='none' then
      lane,st=Ctl.decide_lanes(model,st,probes,now,s.cfg,s.lcfg,wan,facts)
      act2=lane
    end
    if act2['do']=='server' or act2['do']=='restart' or act2['do']=='switch' then
      local a2=act2
      if act2['do']=='server' and act2.server==nil then
        a2={};for kk,vv in pairs(act2) do a2[kk]=vv end
        a2['do']='restart';a2.rotate=true
      end
      if ok=='pending' then
        st=Ctl.start_pending(st,a2,now,s.cfg)
      else
        st=Ctl.after(st,a2,ok,now,s.cfg,model)  -- a12-88: like ov_main (see gen_ov_cases_w)
        if ok and act2['do']=='switch' then model=Mo.switch_member(model,act2.channel,act2.tunnel)
        elseif ok and act2['do']=='server' and act2.server~=nil then model=Mo.apply_server(model,act2.tunnel,act2.server) end
      end
    end
    st=Ctl.prune(st,now,s.cfg)
    local rec={act=act,lane=lane,st=st}
    if t.pick then rec.pick=Ctl.warm_pick(model,st,now,s.cfg,facts) end
    trail[k]=rec
  end
  out[i]=trail
end
print(json.encode(out))
