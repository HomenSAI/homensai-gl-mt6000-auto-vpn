-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-112 stats: the Lua side of test_ov_tline.py. One JSON case on stdin -> one JSON result on stdout.
--   seq    ov_tline.tick over steps ({m=mono, w=wall|null, s={key, ok}|null} | {restart=true}: saved -> JSON -> clean, a new process)
--          -> {saved, view} after the last step (view at the wall of the case)
--   clean  ov_tline.clean of each input -> saved
--   key    ov_tline.key of each [prov, proto, bridge, reserve]
--   sample ov_tline.sample(model, view) with a provider table {tid: name}
--   status ov_tline.status of an app whose memory timeline is case.mem (nil = none) and whose RAM copy is case.ram (a13-137 O12)
-- usage: lua5.1 ov_driver_tline.lua <dir of the module's lua files>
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
local T=require('ov_tline')
if case.op=='seq' then
  local tl=T.new()
  for _,st in ipairs(case.steps) do
    if st.restart then tl=T.clean(strip(json.decode(json.encode(T.saved(tl)))))
    else T.tick(tl,st.m,st.w,st.s) end
  end
  print(json.encode({saved=T.saved(tl),view=T.view(tl,case.wall)}))
elseif case.op=='clean' then
  local out={}
  for i,x in ipairs(case.xs) do out[i]=T.saved(T.clean(x)) end
  print(json.encode(out))
elseif case.op=='key' then
  local out={}
  for i,k in ipairs(case.ks) do out[i]=T.key(k[1],k[2],k[3],k[4]) end
  print(json.encode(out))
elseif case.op=='sample' then
  local out={}
  for i,x in ipairs(case.xs) do
    local r=T.sample(x.model,x.view,{},function(_,tid) if tid=='boom' then error('x') end;return (x.prov or {})[tid] end)
    out[i]=r==nil and json.null or r
  end
  print(json.encode(out))
elseif case.op=='status' then
  local f=io.open(case.dir..'/timeline.json','wb');f:write(json.encode(case.ram));f:close()
  local app={_tline=case.mem and T.clean(case.mem) or nil,ctx={wall=function() return case.wall end},
    r=function(_,n) return case.dir..'/'..n end,p=function(_,n) return case.dir..'/flash-'..n end}
  local st={}
  T.status(app,st)
  print(json.encode(st.timeline))
end
