-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 probewalk: the Lua side of test_ov_probewalk111.py. Like ov_driver_srv.lua, but every call answers its returned values AND its
-- arguments after the call (the controller appends to facts.ovprobe_req in place: the daemon's list of this tick).
--   lua5.1 ov_driver_probewalk111.lua <lua dir>   stdin: [{fn="module.function",args=[...]}] -> [[[returned values...],[arguments...]]]
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
local function pack(...)
  local n=select('#',...)
  if n==0 then return {json.null} end  -- integ -111: no value = Python's None (a function that only edits its arguments)
  local o={}
  for i=1,n do local v=select(i,...);if v==nil then v=json.null end;o[i]=v end
  return o
end
local calls=json.decode(io.read('*a'))
local out={}
for i,c in ipairs(calls) do
  local n=#c.args
  local m,f=string.match(c.fn,'^([%w_]+)%.([%w_]+)$')
  local args=strip(c.args)
  local r=pack(require(m)[f](unpack(args,1,n)))
  local a={}
  for k=1,n do if args[k]==nil then a[k]=json.null else a[k]=args[k] end end
  out[i]={r,a}
end
print(json.encode(out))
