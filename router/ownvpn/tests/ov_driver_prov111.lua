-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 item 31: the Lua side of test_ov_prov111.py (PV-5): a generic replay driver.
--   stdin  {"op":"calls","calls":[{"fn":"<module>.<function>","args":[...]}, ...]}
--   stdout ONE JSON array, one element per call: a single return value as is; 2+ return values as an array (nil -> null)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_prov111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local unpack=unpack or table.unpack
local function strip(v)  -- cjson.null -> nil (a null in a table = an absent key, like the Python side's norm())
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function nul(v) if v==nil then return json.null end;return v end
local function pack(...) return select('#',...),{...} end
local function one(call)
  local mod,name=string.match(call.fn,'^([%w_]+)%.([%w_]+)$')
  local f=require(mod)[name]
  local n=call.args and #call.args or 0  -- the argument count survives a null (cjson.null is a value)
  local args={}
  for j=1,n do args[j]=strip(call.args[j]) end
  local cnt,r=pack(f(unpack(args,1,n)))
  if cnt<=1 then return nul(r[1]) end
  local a={}
  for j=1,cnt do a[j]=nul(r[j]) end
  return a
end
local case=json.decode(io.read('*a'))
if case.op=='lines' then
  -- CI a13137-d7a6e8bd: {"op":"lines","file":<path>} - one call per line, one JSON result per output line; the whole recording decoded at
  -- once took 1.6 GB and the CI slot was killed (an empty «lua failed»)
  local f=io.open(case.file)
  for line in f:lines() do
    io.write(json.encode({one(json.decode(line))}),'\n')  -- wrapped: a null result stays one line
  end
  f:close()
  return
end
local out={}
if case.op=='calls' then
  for i,call in ipairs(case.calls) do out[i]=one(call) end
end
print(json.encode(out))
