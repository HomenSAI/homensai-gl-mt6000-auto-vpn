-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 rc4 reserve: the Lua side of test_ov_rsvready111.py. stdin [{model, probes, ovalive, gone}] -> [[dev]] (ov_ctl.reserve_ready)
-- usage: lua5.1 ov_driver_rsvready111.lua <dir of the module's lua files>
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
local Ctl=require('ov_ctl')
local out={}
for i,c in ipairs(strip(json.decode(io.read('*a')))) do
  local r=Ctl.reserve_ready(c.model,c.probes,c.ovalive,c.gone)
  out[i]=#r>0 and r or json.empty_array or {}
end
print(json.encode(out))
