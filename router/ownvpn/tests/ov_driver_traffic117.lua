-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-117 stats: the Lua side of test_ov_traffic117.py. One JSON case on stdin -> one JSON result on stdout.
--   seq    ov_traffic.tick over steps ({m=mono, w=wall|null, devs={name={rx,tx}}} | {restart=true}) -> {saved, view} (view at case.wall)
--   clean  ov_traffic.clean of each input -> saved
-- usage: lua5.1 ov_driver_traffic117.lua <dir of the module's lua files>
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
local raw=json.decode(io.read('*a'))
-- 'clean' keeps cjson's null (a userdata) inside xs: stripping it would leave holes and ipairs would stop at the first one
local case=raw.op=='clean' and raw or strip(raw)
local T=require('ov_traffic')
if case.op=='seq' then
  local tr=T.new()
  for _,st in ipairs(case.steps) do
    if st.restart then tr=T.clean(strip(json.decode(json.encode(T.saved(tr)))))
    else T.tick(tr,st.m,st.w,st.devs) end
  end
  print(json.encode({saved=T.saved(tr),view=T.view(tr,case.wall)}))
elseif case.op=='clean' then
  local out={}
  for i,x in ipairs(case.xs) do out[i]=T.saved(T.clean(x)) end
  print(json.encode(out))
end
