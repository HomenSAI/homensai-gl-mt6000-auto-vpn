-- a12-13 CR-01-T2 (after the CR-01 review fix): pair.recheck_finish returns the live answer true | false | nil;
-- `ok and healthy or nil` turned an unhealthy (false) answer into nil (no answer). Callers compare ==true only.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local pair=require('pair')
local count=0
local function check(name,answer,ok,expected)
  local env={backend={recheck_finish=function() if not ok then error('boom') end return answer end}}
  local got=pair.recheck_finish(env,{})
  if got~=expected then error('FAIL '..name..': expected '..tostring(expected)..' got '..tostring(got),0) end
  count=count+1;print('ok   '..name)
end
check('healthy is true',true,true,true)
check('unhealthy stays false',false,true,false)
check('no answer is nil',nil,true,nil)
check('a failing look is nil',true,false,nil)
print('test_recheck_finish.lua: '..count..' tests OK')
