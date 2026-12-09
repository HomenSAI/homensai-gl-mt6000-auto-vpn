-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- The Lua half of the experiment-planning parity (R8): every shared case of router/tests/experiment_plan_cases.json
-- (expected answers generated from experiment.py) evaluated with lua/experiment_plan.lua.
--   lua5.1 test_experiment_plan.lua <lua dir> <experiment_methods.json> <experiment_plan_cases.json>
-- Prints EXPERIMENT-PLAN-LUA-OK <n> and exits 0, or the first failures and exits 1.
local dir,catalogue,cases_path=arg[1],arg[2],arg[3]
package.path=dir..'/?.lua;'..package.path
local P=require('experiment_plan')
local cjson=require('cjson')
local function read(path) local f=assert(io.open(path,'rb'));local s=f:read('*a');f:close();return s end
local cat=cjson.decode(read(catalogue))
local data=cjson.decode(read(cases_path))
local v=P.value

-- deep comparison: JSON null == missing, numbers within tol
local function same(want,got,tol)
  want=v(want);got=v(got)
  if want==nil or got==nil then return want==nil and got==nil end
  if type(want)=='number' and type(got)=='number' then return math.abs(want-got)<=tol end
  if type(want)~=type(got) then return false end
  if type(want)~='table' then return want==got end
  for k,x in pairs(want) do if not same(x,got[k],tol) then return false end end
  for k,x in pairs(got) do if v(x)~=nil and v(want[k])==nil then return false end end
  return true
end

local function show(x)
  local ok,s=pcall(cjson.encode,x);return ok and s or tostring(x)
end

local failures,n=0,0
local function check(case,got,tol)
  n=n+1
  if not same(case.expect,got,tol) then
    failures=failures+1
    if failures<=10 then io.write('FAIL ',show(case),'\n  lua: ',show(got),'\n') end
  end
end

for _,case in ipairs(data.cases) do
  local fn=case.fn
  if fn=='zq' then
    check(case,P.zq(case.p),1e-12)
  elseif fn=='availability' then
    check(case,P.availability(P.method(cat,case.method),data.settings[case.settings]),0)
  elseif fn=='arms' then
    local settings=data.settings[case.settings]
    local spec={method=v(case.spec.method),curve=v(case.spec.curve)}
    local a,code=P.arms(cat,spec,settings)
    local got
    if a then
      a.ours_keys=nil
      a.conflict=spec.method and P.conflicts(cat,a.science,settings) or nil
      got={ok=a}
    else got={error=code} end
    check(case,got,1e-9)
  elseif fn=='curve' then
    local values,methods=P.curve_values(cat,case.t)
    check(case,{values=values,methods=methods},0)
  elseif fn=='groups' then
    local values={};for k,x in pairs(case.values) do values[k]=x end   -- a JSON null stays a null marker for slider_t
    local g=P.groups(values)
    check(case,{groups=g,stop=P.needs_stop(values)},0)
  elseif fn=='hours' then
    local base=P.baseline(cat,v(case.journal))
    check(case,P.hours_needed(cat,P.method(cat,case.method),base),0.1+1e-9)
  else
    failures=failures+1;io.write('UNKNOWN CASE ',fn,'\n')
  end
end

if failures>0 then io.write('EXPERIMENT-PLAN-LUA-FAILED ',failures,' of ',n,'\n');os.exit(1) end
io.write('EXPERIMENT-PLAN-LUA-OK ',n,'\n')
