-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays the inputs of ov_cases_f1.json on the Lua twins of the stage Ф1 pure modules and prints the answers as JSON
-- (test_ov_f1.py compares them with the Python reference). usage: lua5.1 ov_driver_f1.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local K=require('ov_kernel')
local G=require('ov_gate')
local Ctl=require('ov_ctl')
local Mo=require('ov_model')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local f=assert(io.open(arg[2],'rb'));local cases=strip(json.decode(f:read('*a')));f:close()
local model=cases.model
local out={kernel={},meta_text={},handshakes={},gates={},ctl={}}
for i,c in ipairs(cases.kernel) do out.kernel[i]=K.observe(c.raw,model,c.idpub,c.hint) end
for i,c in ipairs(cases.meta_text) do out.meta_text[i]=K.nft_meta_text(c.input) or json.null end
for i,c in ipairs(cases.handshakes) do
  local h=c.input
  out.handshakes[i]=K.handshake_of(h[1],h[2],h[3]) or json.null
end
for i,c in ipairs(cases.gates) do local g=c.input;out.gates[i]=G.check(g[1],g[2],g[3]) end
for i,s in ipairs(cases.ctl) do
  local st,trail={},{}
  for k,t in ipairs(s.ticks) do
    local act
    act,st=Ctl.decide(model,st,t[1],t[2],s.cfg)
    if act['do']=='server' or act['do']=='restart' or act['do']=='switch' then st=Ctl.after(st,act,t[3],t[2],s.cfg,model) end  -- a12-88: like ov_main
    st=Ctl.prune(st,t[2],s.cfg)
    trail[k]={act=act,st=st}
  end
  out.ctl[i]=trail
end
out.desired_check=Mo.desired(model).owned
print(json.encode(out))
