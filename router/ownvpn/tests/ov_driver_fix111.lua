-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 F5 / F6 / F7: the Lua side of test_ov_fix111.py. One JSON case on stdin = {calls: [{mod, fn, args}]}: every call runs on the
-- Lua twin with the SAME inputs (no state chain: the state is an argument) -> one JSON line [results of every call, each a list].
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
json.encode_sparse_array(true)
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local mods={ov_ctl=require('ov_ctl'),ov_persist=require('ov_persist'),ov_trans=require('ov_trans')}
local out={}
for i,c in ipairs(case.calls) do
  local a=c.args or {}
  if c.chain then  -- a12-111 F5: a chain of calls on ONE state (ov_trans.new() then [fn, args]...) -> [the final state]
    local st=mods[c.mod].new()
    for _,x in ipairs(c.chain) do local xa=x[2];mods[c.mod][x[1]](st,xa[1],xa[2],xa[3],xa[4]) end
    out[i]={st}
  else
  local f=mods[c.mod][c.fn]
  if f==nil then error('unknown call '..tostring(c.mod)..'.'..tostring(c.fn)) end
  local r={f(a[1],a[2],a[3],a[4],a[5],a[6],a[7],a[8],a[9])}
  for k=1,c.nret or 1 do if r[k]==nil then r[k]=json.null end end
  out[i]=r
  end
end
print(json.encode(out))
