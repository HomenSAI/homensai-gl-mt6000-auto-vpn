-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-158 neuro: the Lua side of test_ov_neuro.py. stdin [{fn, args}] -> [result]. "@nan" = not a number; every number of a result goes
-- back as "%.17g" text, so the Python side compares to the last bit (cjson itself writes 14 digits).
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local N=require('ov_neuro')
local function strip(v)
  if v==json.null then return nil end
  if v=='@nan' then return 0/0 end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function exact(v)
  if type(v)=='number' then return '#'..string.format('%.17g',v) end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=exact(x) end
  return o
end
local out={}
for i,c in ipairs(json.decode(io.read('*a'))) do
  local a=strip(c.args) or {}
  local n=#c.args
  local r
  if c.fn=='out_step' or c.fn=='late_step' then
    local s,done=N[c.fn](a[1],a[2])
    r={s=s,done=done}
  elseif c.fn=='brain_check' then
    local b,e=N.brain_check(a[1],a[2],a[3],a[4],a[5])
    r={b=b,e=e}
  elseif c.fn=='run' then  -- a whole stream of checks: brain_check after brain_check
    local b,ev=N.brain_new(a[1]),{}
    for k,row in ipairs(a[2]) do
      local e
      b,e=N.brain_check(b,row[1],row[2],row[3])
      if e then ev[#ev+1]={k,e} end
    end
    r={b=b,events=ev}
  else
    r=N[c.fn](unpack(a,1,n))
  end
  out[i]=r==nil and json.null or exact(r)
end
io.write(#out==0 and '[]' or json.encode(out))
