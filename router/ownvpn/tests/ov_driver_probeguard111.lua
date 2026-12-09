-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 probeguard: the Lua side of test_ov_probeguard111.Daemon - App:ovpn_try over one executor built from a scripted case.
--   stdin {entry, table, run, target, cfg, script, steps=[{now, soft={host, at}|nil, last=n|nil}]} -> [ovpn_try of every step]
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_probeguard111.lua <dir of the module's lua files>
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local c=strip(json.decode(io.read('*a')))
local R=require('ov_ovrun')
local O=require('ov_ovpn')
local App=dofile(arg[1]..'/ov_main.lua').App
local t=R.Tunnel(c.entry,c.table,nil,c.run,c.target,function() end,R.FakeIO(c.script),c.cfg)
local out={}
for i,s in ipairs(c.steps) do
  if s.soft then t.st=O.soft_failed(t.st,s.soft.host,s.soft.at,nil,{wan_up=true}) end
  if s.last then t.st.last=s.last end
  out[i]=App.ovpn_try({ov={v1=t}},s.now)
end
print(json.encode(out))
