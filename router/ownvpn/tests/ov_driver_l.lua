-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Replays ov_cases_l.json (lessons 22.11: №12 network watchdog) on the Lua twin and prints the answers as JSON
-- (test_ov_l.py compares them with the Python reference). usage: lua5.1 ov_driver_l.lua <router/ownvpn> <cases.json>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local W=require('ov_netwd')

local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function nul(v) if v==nil then return json.null end;return v end
local f=assert(io.open(arg[2],'rb'));local raw=f:read('*a');f:close()
local cases=strip(json.decode(raw))
local out={scen={},cfg={}}
for i,sc in ipairs(cases.scen) do
  local st,per,trail={},sc.persist,{}
  for k,smp in ipairs(sc.samples) do
    if smp=='reboot' then st={};trail[k]='reboot'
    else
      local v
      st,per,v=W.step(st,per,smp,sc.cfg)
      trail[k]={v=nul(v),persist=per}
    end
  end
  out.scen[i]=trail
end
-- cfg: the input may be null (index kept by the raw decode)
local rawc=json.decode(raw).cfg
for i,c in ipairs(rawc) do out.cfg[i]=W.cfg_of(strip(c[1])) end
io.write(json.encode(out))
