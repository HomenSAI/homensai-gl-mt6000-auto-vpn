-- a12-33 R12 (review 15.11): control.lock waits for auto-control.lock at most CONTROL_LOCK_SECONDS (busybox flock -xn once
-- per second); a holder that never lets go gives CONTROL-LOCK-TIMEOUT and fn is not run. Python twin:
-- tests/test_control_lock_timeout.py (also drives this file against a real Python flock holder: arg[1]=='--real').
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local control=require('control')
local count=0
local function test(name,fn)
  local ok,err=pcall(fn)
  if not ok then error('FAIL '..name..': '..tostring(type(err)=='table' and err.code or err),0) end
  count=count+1;print('ok   '..name)
end
local function eq(a,b) if a~=b then error('expected '..tostring(b)..' got '..tostring(a),2) end end

if arg[1]=='--real' then  -- the directory arg[2] is held by another process: expect the timeout within the bound
  control.CONTROL_LOCK_SECONDS=tonumber(arg[3]) or 2
  local ran=false
  local ok,err=pcall(control.lock,function() ran=true end,arg[2])
  io.write((ok and 'ENTERED' or (control.is_refused(err) and err.code or tostring(err)))..(ran and ' RAN' or '')..'\n')
  os.exit(0)
end

local dir=os.tmpname();os.remove(dir);os.execute('mkdir -p '..dir)
local orig_popen=io.popen
local function with_answer(answer,fn)
  local commands={}
  io.popen=function(cmd) commands[#commands+1]=cmd;return {read=function() return answer end,close=function() end} end
  local ok,res=pcall(fn)
  io.popen=orig_popen
  return ok,res,commands
end
test('the bound is 120 seconds and the command never blocks without a bound',function()
  eq(control.CONTROL_LOCK_SECONDS,120)
  local ok,res,commands=with_answer('7\n',function() return control.lock(function() return 'ran' end,dir) end)
  eq(ok,true);eq(res,'ran')
  assert(string.find(commands[1],'flock -xn',1,true),'non-blocking flock expected')
  assert(not string.find(commands[1],'flock -x "',1,true),'no unbounded flock -x')
  assert(string.find(commands[1],'-ge 120',1,true),'the bound is in the command')
end)
-- a12-34: ONE poll step in both twins (Python auto_control.CONTROL_LOCK_STEP); the bound counts steps
test('one poll step of 1 s, the same as Python',function()
  eq(control.CONTROL_LOCK_STEP,1)
  local ok,_,commands=with_answer('7\n',function() return control.lock(function() end,dir) end)
  eq(ok,true)
  assert(string.find(commands[1],'sleep 1;',1,true),'sleep of one step')
  local saved=control.CONTROL_LOCK_SECONDS;control.CONTROL_LOCK_SECONDS=5
  local _,_,c2=with_answer('7\n',function() return control.lock(function() end,dir) end)
  control.CONTROL_LOCK_SECONDS=saved
  assert(string.find(c2[1],'-ge 5 ',1,true),'steps = seconds / step')
end)
test('a stuck holder gives CONTROL-LOCK-TIMEOUT, fn is not run, the lock can be taken again',function()
  local ran=false
  local ok,err=with_answer('timeout\n',function() return control.lock(function() ran=true end,dir) end)
  eq(ok,false);eq(control.is_refused(err) and err.code,'CONTROL-LOCK-TIMEOUT');eq(ran,false)
  eq(control.held_fd(),nil)
  local ok2,res2=with_answer('7\n',function() return control.lock(function() return 'again' end,dir) end)
  eq(ok2,true);eq(res2,'again')
end)
test('no descriptor found keeps CONTROL-LOCK-UNAVAILABLE',function()
  local ok,err=with_answer('',function() return control.lock(function() end,dir) end)
  eq(ok,false);eq(control.is_refused(err) and err.code,'CONTROL-LOCK-UNAVAILABLE')
end)
os.execute('rm -rf '..dir)
print('test_control_lock_timeout.lua: '..count..' tests OK')
