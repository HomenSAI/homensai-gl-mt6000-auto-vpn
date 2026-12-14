-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-119 journal: the Lua side of test_ov_journal119.py. One JSON case on stdin -> one JSON result on stdout.
--   select  {lines, since, until, limit} -> ov_jview.select
--   parse   {lines} -> [[wall, code, fields] | null ...]
-- usage: lua5.1 ov_driver_journal119.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function nul(v) if v==json.null then return nil end return v end
local case=json.decode(io.read('*a'))
local J=require('ov_jview')
if case.op=='select' then
  local r=J.select(case.lines,nul(case.since),nul(case.upto),case.limit)
  if r.more_before==nil then r.more_before=json.null end
  if r.oldest==nil then r.oldest=json.null end
  if r.cursor==nil then r.cursor=json.null end  -- a13-137: the stable id cursor
  if #r.rows==0 then r.rows=setmetatable({},json.empty_array_mt or getmetatable(json.decode('[]'))) end
  print(json.encode(r))
elseif case.op=='parse' then
  local out={}
  for i,l in ipairs(case.lines) do
    local w,c,f=J.parse(l)
    if w then out[i]={w,c,f} else out[i]=json.null end
  end
  print(json.encode(out))
end
