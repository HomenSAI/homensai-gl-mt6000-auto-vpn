-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-142 F3: the Lua side of test_ov_ovnone142.py.
--   OV_MAIN_LIB=1 lua5.1 ov_driver_ovnone142.lua <lua dir>   stdin {conf, ram, steps: [{now, res}]} -> [[said codes + fields], ...]
-- every step = one App:ovpn_action (a restart of the OpenVPN member v3) whose executor answers `res`
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local a=A.new(case.conf,case.ram,function() end)
local said={}
a.say=function(_,code,fields)
  local f={}
  for _,kv in ipairs(fields or {}) do if kv[2]~=nil then f[#f+1]={kv[1],kv[2]} end end
  said[#said+1]={code,f}
end
local cur=nil
a.ov={v3={dev=nil,restart=function() return cur end,switch=function() return cur end}}
a.ov_step=function(_,_,_,_,fn) return fn() end
a.ovpn_ep=function() end
a.ovpn_claim=function() return false end
a.wan_up=function() return true end
local out={}
for _,st in ipairs(case.steps) do
  said={}
  cur=st.res
  a:ovpn_action({['do']='restart',tunnel='v3',code='VPN-OWN-065'},{},st.now,{},{tunnels={},channels={}})
  out[#out+1]=#said>0 and said or json.null
end
io.write(json.encode(out),'\n')
