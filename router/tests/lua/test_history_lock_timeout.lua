-- a12-13 CR-12 (code review 10.11.2026): auto_control.flock_file waits for native-history.lock at most HISTORY_LOCK_SECONDS
-- (busybox flock -xn once per second); a stuck holder gives HISTORY-LOCK-TIMEOUT. Python twin: tests/test_history_lock_timeout.py.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local C=require('auto_control')
local count=0
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(type(err)=='table' and err.code or err),0) end
  count=count+1;print('ok   '..name)
end
local function eq(a,b) if a~=b then error('expected '..tostring(b)..' got '..tostring(a),2) end end
local path=os.tmpname()
local orig_popen=io.popen
local function with_answer(answer,fn)
  local commands={}
  io.popen=function(cmd) commands[#commands+1]=cmd;return {read=function() return answer end,close=function() end} end
  local ok,res=pcall(fn)
  io.popen=orig_popen
  return ok,res,commands
end
test('bound is ten seconds and the command never blocks without a bound',function()
  eq(C.HISTORY_LOCK_SECONDS,10)
  local ok,res,commands=with_answer('ok\n',function() return C.flock_file(path,function() return 'ran' end) end)
  eq(ok,true);eq(res,'ran')
  assert(string.find(commands[1],'flock -xn',1,true),'non-blocking flock expected')
  assert(not string.find(commands[1],'flock -x "',1,true),'no unbounded flock -x')
  assert(string.find(commands[1],'-ge 10',1,true),'the bound is in the command')
end)
test('a stuck holder gives HISTORY-LOCK-TIMEOUT and fn is not run',function()
  local ran=false
  local ok,err=with_answer('timeout\n',function() return C.flock_file(path,function() ran=true end) end)
  eq(ok,false);eq(type(err)=='table' and err.code or err,'HISTORY-LOCK-TIMEOUT');eq(ran,false)
end)
test('no descriptor found keeps HISTORY-PATH',function()
  local ok,err=with_answer('',function() return C.flock_file(path,function() end) end)
  eq(ok,false);eq(type(err)=='table' and err.code or err,'HISTORY-PATH')
end)
os.remove(path)
print('test_history_lock_timeout.lua: '..count..' tests OK')
