-- The optional C history journal (2.1.0-alpha12, OFF by default): lua/c_journal.lua - the option switch, the answer
-- of hv-history record, the honest fallback codes, and history.lua writing itself whenever C does not.
-- With the real program: ../test_c_history.py CJournalInThePackage (Lua alone = Lua + C, byte for byte).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
local canon=require('canon')
local C=require('c_journal')

t.test('the option is on only for exactly 1, the last line decides',function()
  t.eq(C.enabled(nil),false)
  t.eq(C.enabled(''),false)
  t.eq(C.enabled("config main 'main'\n  option enabled '1'\n"),false)
  t.eq(C.enabled("config main 'main'\n  option c_history '1'\n"),true)
  t.eq(C.enabled("config main 'main'\n\toption c_history 1\n"),true)
  t.eq(C.enabled("config main 'main'\n  option c_history '0'\n"),false)
  t.eq(C.enabled("config main 'main'\n  option c_history 'yes'\n"),false)
  t.eq(C.enabled("config main 'main'\n  # option c_history '1'\n"),false)
  t.eq(C.enabled("  option c_history '1'\n  option c_history '0'\n"),false)
  t.eq(C.enabled("  option c_history '0'\n  option c_history '1'\n"),true)
end)

t.test('answers of the program map to statuses and honest codes',function()
  t.eq({C.answer(0,'HISTORY-C-RECORDED\n')},{'recorded'})
  t.eq({C.answer(0,'HISTORY-C-SAME\n')},{'same'})
  t.eq({C.answer(3,'HISTORY-C-REFUSED HISTORY-LOCK-BUSY\n')},{'failed','HISTORY-C-REFUSED','HISTORY-LOCK-BUSY'})
  t.eq({C.answer(124,'')},{'failed','HISTORY-C-TIMEOUT'})
  t.eq({C.answer(143,'')},{'failed','HISTORY-C-TIMEOUT'})
  t.eq({C.answer(127,'')},{'failed','HISTORY-C-MISSING'})
  t.eq({C.answer(126,'')},{'failed','HISTORY-C-MISSING'})
  t.eq({C.answer(70,'')},{'failed','HISTORY-C-FAILED'})               -- arena limit / crash
  t.eq({C.answer(0,'HISTORY-C-RECORDED')},{'failed','HISTORY-C-FAILED'})  -- torn output
  t.eq({C.answer(0,'recorded\n')},{'failed','HISTORY-C-FAILED'})
  t.eq({C.answer(3,'HISTORY-C-REFUSED x;reboot\n')},{'failed','HISTORY-C-FAILED'})
  t.eq({C.answer(255,nil)},{'failed','HISTORY-C-FAILED'})
end)

local function fake(config,present,rc,out)
  local calls={}
  local sys={read=function(p) if p==C.CONFIG then return config end end,
    stat=function(p) if p==C.PROGRAM and present then return {} end end,
    exec=function(argv,opts) calls[#calls+1]={argv=argv,opts=opts};if rc=='raise' then error('boom',0) end;return rc,out end}
  return sys,calls
end

t.test('option off: the program is never run and nothing is logged',function()
  local sys,calls=fake(nil,true,0,'HISTORY-C-RECORDED\n')
  local logged={}
  local hook=C.hook(sys,function(l) logged[#logged+1]=l end)
  t.eq(hook('/etc/homensai-vpn',10000,7,1761800000.5,1761800000.5,'{}'),'off')
  t.eq(#calls,0);t.eq(#logged,0)
  t.eq(C.hook({}),nil,'no exec: no hook (Lua writes)')
end)

t.test('option on: one bounded run with the exact arguments, the value on stdin',function()
  local sys,calls=fake("option c_history '1'\n",true,0,'HISTORY-C-RECORDED\n')
  local hook=C.hook(sys,function() error('must not log') end)
  t.eq(hook('/etc/homensai-vpn',10000,7,1761800000.25,1761800001.5,'{"state":"BLOCKED"}'),'recorded')
  t.eq(calls[1].argv,{C.PROGRAM,'record','/etc/homensai-vpn','10000','7','1761800000.25','1761800001.5'})
  t.eq(calls[1].opts.input,'{"state":"BLOCKED"}');t.eq(calls[1].opts.timeout,C.TIMEOUT)
end)

t.test('no timeout tool: the C program is never started, Lua writes, HISTORY-C-MISSING names the cause',function()
  local sys,calls=fake("option c_history '1'\n",true,0,'HISTORY-C-RECORDED\n')
  sys.has_timeout=function() return false end
  local logged={}
  local hook=C.hook(sys,function(l) logged[#logged+1]=l end)
  t.eq({hook('/etc/homensai-vpn',10000,7,1,1,'{}')},{'failed','HISTORY-C-MISSING'})
  t.eq(#calls,0,'nothing was started');t.eq(#logged,1)
  t.truthy(string.find(logged[1],'timeout tool is absent',1,true),logged[1])
  sys.has_timeout=function() return true end
  t.eq({hook('/etc/homensai-vpn',10000,7,1,1,'{}')},{'recorded'},'with the tool the C program runs as before')
  t.eq(#calls,1)
  -- option off: the timeout probe is not even consulted
  local off=fake(nil,true,0,'');off.has_timeout=function() error('must not probe') end
  t.eq(C.hook(off,function() end)('/p',1,1,1,1,'{}'),'off')
end)

t.test('failures are logged with their code and leave the event to Lua',function()
  for _,spec in ipairs({{false,0,'',{'failed','HISTORY-C-MISSING'}},{true,'raise','',{'failed','HISTORY-C-FAILED'}},
                        {true,3,'HISTORY-C-REFUSED HISTORY-CORRUPT\n',{'failed','HISTORY-C-REFUSED','HISTORY-CORRUPT'}}}) do
    local sys=fake("option c_history '1'\n",spec[1],spec[2],spec[3])
    local logged={}
    local hook=C.hook(sys,function(l) logged[#logged+1]=l end)
    t.eq({hook('/p',10000,7,1,1,'{}')},spec[4])
    t.eq(#logged,1)
    t.truthy(string.find(logged[1],spec[4][2],1,true),logged[1])
  end
end)

-- history.lua: a failing or absent hook never loses the event (Lua writes it), success skips the Lua writer
t.test('history.lua writes itself on every C outcome but success',function()
  local history=require('history')
  local function env_with(hook)
    local written={}
    local fs={read=function() return nil end,write_atomic=function(p,txt) written[#written+1]=p end,
      append=function(p,txt) written[#written+1]=p end,rename=function() end}
    return {run={wall=function() return 1761800000.5 end,fs=fs},c_history=hook},written
  end
  local value=canon.object({state='BLOCKED',blockers=canon.array({'X'}),proof_scope='router-probed-ipv4'})
  local seen
  local function hook_of(...) local r={...};return function(d,l,days,now,wall,text) seen={d,l,days,now,wall,text};return unpack(r) end end
  for _,outcome in ipairs({{'off'},{'failed','HISTORY-C-TIMEOUT'},{'failed','HISTORY-C-REFUSED','HISTORY-LOCK-BUSY'}}) do
    history.forget_resident()
    local env,written=env_with(hook_of(unpack(outcome)))
    local h=history.new(env,'/p',10000,7)
    t.eq(h:record(value),true,outcome[1])
    t.truthy(#written>=2,'Lua wrote the files')
    t.eq(h.c_code,outcome[1]=='off' and nil or outcome[2])
    t.eq(seen[1],'/p');t.eq(seen[4],1761800000.5);t.eq(seen[5],1761800000.5)
    t.eq(canon.decode(seen[6]).state,'BLOCKED')
  end
  for _,outcome in ipairs({{'recorded',true},{'same',false}}) do
    local env,written=env_with(hook_of(outcome[1]))
    local h=history.new(env,'/p',10000,7)
    t.eq(h:record(value,1761800009.0),outcome[2])
    t.eq(#written,0,'C wrote: the Lua writer stays idle')
    t.eq(seen[4],1761800009.0);t.eq(seen[5],1761800000.5)
  end
  -- a hook that raises is a C failure too
  local env=env_with(function() error('boom',0) end)
  local h=history.new(env,'/p',10000,7)
  t.eq(h:record(value),true);t.eq(h.c_code,'HISTORY-C-FAILED')
  -- website_response is not handed to C where the Lua writer would drop it (no deps.clean_website_response)
  local env2=env_with(hook_of('off'))
  local v2=canon.object({state='BLOCKED',website_response=canon.object({ms=12})})
  history.new(env2,'/p',10000,7):record(v2)
  t.eq(canon.decode(seen[6]).website_response,nil)
end)

t.run()
