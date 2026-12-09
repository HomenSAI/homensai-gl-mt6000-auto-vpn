-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111: the Lua side of test_ov_estim111.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit  {steps}: ov_estim shared steps (see py unit_py) -> [answer ...]
-- usage: lua5.1 ov_driver_estim111.lua <dir of the module's lua files>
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
local ES=require('ov_estim')

if case.op=='unit' then
  local out={}
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='pct' then r=ES.pct(s.v,s.p)
    elseif s.op=='counts' then local h,w=ES.counts(s.model);r={h,w}
    elseif s.op=='steps' then r=ES.steps(s.sm)
    elseif s.op=='walk' then r=ES.ov_walk(s.h,s.step,s.gap,s.pace,s.window)
    elseif s.op=='est' then r=ES.estimate(s.model,s.settings,s.sm)
    end
    out[#out+1]=nul(r)
  end
  print(json.encode(out))
  return
end
