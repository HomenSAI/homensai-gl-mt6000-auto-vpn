-- a12-9 early carry: lua/carry_policy.lua (pure) and pair.fast_carry_tick / fast_carry_release with a fake backend.
-- Run: HOMENSAI_LUA=<lua dir> lua tests/lua/test_fast_carry.lua
-- The fake env mirrors the one of test_boot_held.lua in spirit: an in-memory file store behind env.run.fs (any write*/atomic*/rename*
-- method stores or moves bytes); adapt env_new() if ctl.write_json needs another fs method.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/stubs/?.lua;'..package.path
pcall(require('canon').configure,{runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or os.getenv('TMPDIR') or '/tmp'})
local cp=require('carry_policy')
local failures,passed=0,0
local function test(name,fn)
  local ok,err=pcall(fn)
  if ok then passed=passed+1;print('ok   '..name) else failures=failures+1;print('FAIL '..name..': '..tostring(err)) end
end

local MANGLE=table.concat({
  '*mangle',
  '-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL1_ROUTE_POLICY',
  '-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL2_ROUTE_POLICY',
  '-A TUNNEL1_ROUTE_POLICY -m comment --comment t1 -j MARK --set-xmark 0x1000/0xf000',
  '-A TUNNEL2_ROUTE_POLICY -m comment --comment t2 -j MARK --set-xmark 0x2000/0xf000',
  'COMMIT',''},'\n')
local UCI=[[config rule
    option tunnel_id '1'
    option enabled '1'

config rule
    option tunnel_id '2'

config rule 'gl_process_vpn'
    option tunnel_id '9'
    option mark '0x9000'
]]

test('rules: two enabled vpn rules, the process rule is not one',function()
  local t=cp.rules(UCI)
  assert(t and #t==2 and t[1]=='1' and t[2]=='2')
end)
test('rules: three rules or a disabled one',function()
  assert(cp.rules(UCI.."\nconfig rule\n    option tunnel_id '3'\n")==nil)
  local t=cp.rules((UCI:gsub("option tunnel_id '2'","option tunnel_id '2'\n    option enabled '0'")))
  assert(t==nil)
end)
test('kernel_first and plan',function()
  assert(cp.kernel_first(MANGLE,{'1','2'})=='1')
  local plan=cp.plan(MANGLE,{'2','1'})
  assert(plan and plan.changed and plan.old_first=='1' and plan.old_mark=='0x1000')
  assert(plan.payload:find('TUNNEL2_ROUTE_POLICY',1,true)<plan.payload:find('TUNNEL1_ROUTE_POLICY',1,true))
  assert(plan.payload:find('^%*mangle\n:ROUTE_POLICY %- %[0:0%]\n'))
  assert(cp.plan(MANGLE,{'1','2'}).changed==false)
end)
test('plan refuses anything but the stock two jumps',function()
  local three=MANGLE:gsub('COMMIT','-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL3_ROUTE_POLICY\nCOMMIT')
  assert(cp.plan(three,{'2','1'})==nil)
  assert(cp.plan(MANGLE,{'1','3'})==nil)
  assert(cp.plan('*mangle\nCOMMIT\n',{'1','2'})==nil)
end)

test('a12-56 O1: lane rules above the pair are skipped by id, the pair stays exact',function()
  local lane="config rule\n    option tunnel_id '5'\n    option enabled '1'\n\n"
  local uci=lane..UCI
  local JUMP5='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5_ROUTE_POLICY'
  local mangle=MANGLE:gsub('%*mangle\n','*mangle\n'..JUMP5..'\n',1)
  assert(cp.rules(uci)==nil and cp.kernel_first(mangle,{'1','2'})==nil and cp.plan(mangle,{'2','1'})==nil)
  local skip={['5']=true}
  local t=cp.rules(uci,skip);assert(t and #t==2 and t[1]=='1' and t[2]=='2')
  assert(cp.kernel_first(mangle,t,skip)=='1')
  local plan=cp.plan(mangle,{'2','1'},skip)
  assert(plan and plan.changed and plan.old_first=='1')
  local five=plan.payload:find('TUNNEL5_ROUTE_POLICY',1,true)
  local two=plan.payload:find('TUNNEL2_ROUTE_POLICY',1,true)
  local one=plan.payload:find('TUNNEL1_ROUTE_POLICY',1,true)
  assert(five<two and two<one,'the lane jump stays on top')
  local three=mangle:gsub('COMMIT','-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL3_ROUTE_POLICY\nCOMMIT')
  assert(cp.plan(three,{'2','1'},skip)==nil)
end)

-- pair.lua with a fake backend
local pair=require('pair')
local T=require('transaction')
local canon=require('canon')
local W={wanted=true,phase=nil,journal=nil,settings=canon.object({})}
local carried={}
require('boot_resume').wanted=function() return W.wanted end
pair.boot_carry=function(_,profile,role) carried[#carried+1]=profile.id..':'..role;return true end
pair.read_state=function() if W.phase then return canon.object({phase=W.phase}) end return nil end
T.journal_read=function() return {phase=W.journal} end

local function new_backend()
  local B={hm={A=false,B=true},swaps={},probes={},kernel_first='1',graph=true,fail=nil}
  function B.policy() return {settings=W.settings} end
  function B.carry_view()
    if not B.graph then error({code='BOOT-CARRY-GRAPH'},0) end
    return {profiles={'A','B'},tunnels={'1','2'},kernel_first=B.kernel_first}
  end
  function B.carry_swap(first)
    if B.fail then error({code=B.fail},0) end
    if not B.graph then error({code='BOOT-CARRY-GRAPH'},0) end
    B.swaps[#B.swaps+1]=first;B.kernel_first=first=='A' and '1' or '2'
    return {changed=true}
  end
  function B.health(id) B.probes[#B.probes+1]=id;return B.hm[id] end
  return B
end
local function env_new()
  local files={['/proc/sys/kernel/random/boot_id']='boot-1\n'}
  local fs={read=function(p) return files[p] end}
  -- review a12-9: only writers/renames exist on the fake fs (a catch-all made fs.unsafe() true, so every read_json refused)
  setmetatable(fs,{__index=function(_,name)
    if not (name:find('rename') or name:find('write') or name:find('atomic')) then return nil end
    return function(...)
      local a={...}
      if name:find('rename') then files[a[2]]=files[a[1]];files[a[1]]=nil
      else files[a[1]]=a[2] end
      return true
    end
  end})
  local env={runtime='/run/t',persist='/persist',up=100,files=files,backend=new_backend()}
  env.run={fs=fs,clock=function() return env.up end,wall=function() return 1.8e9+env.up end,lock=function(fn) return fn() end}
  W.wanted=true;W.phase=nil;W.journal=nil;W.settings=canon.object({});carried={}
  pair.carry_reset()
  return env
end
local function tick(env,dt) env.up=env.up+(dt or 5);return pair.fast_carry_tick(env) end
local function eq(a,b) if a~=b then error(tostring(a)..' ~= '..tostring(b),2) end end

test('carry on the other when the saved first is down',function()
  local env=env_new()
  eq(tick(env),'CARRY')
  eq(table.concat(env.backend.swaps,','),'B');eq(carried[1],'B:target')
  local m=pair.carry_marker(env);assert(m.swapped==true and m.carrier=='B')
end)
test('saved first healthy: no swap, saved first is the carrier',function()
  local env=env_new();env.backend.hm.A=true
  eq(tick(env),'BOOT-CARRY-SAVED-FIRST');eq(#env.backend.swaps,0);eq(carried[1],'A:source')
  eq(tick(env),'DONE')
end)
test('gates: mode same, not wanted, held journal, running session',function()
  local env=env_new();W.settings=canon.object({boot_mode='same'})
  eq(tick(env),'MODE');eq(#env.backend.probes,0)
  env=env_new();W.wanted=false
  eq(tick(env),'BOOT-CARRY-NOT-WANTED');eq(#env.backend.swaps,0)
  env=env_new();W.journal='COMMITTED'
  eq(tick(env),'JOURNAL');eq(#env.backend.swaps,0)
  env=env_new();W.phase='RUNNING'
  eq(tick(env),'SESSION');W.phase=nil;eq(tick(env),'DONE');eq(#env.backend.swaps,0)
end)
test('rate limit and the 600 s window',function()
  local env=env_new();env.backend.hm.B=false
  eq(tick(env),'WAIT');eq(pair.fast_carry_tick(env),'RATE')
  env.up=env.up+4;eq(pair.fast_carry_tick(env),'RATE')
  env=env_new();env.up=600;eq(tick(env),'WINDOW');eq(#env.backend.probes,0)
end)
test('kernel not the stock graph of the saved order',function()
  local env=env_new();env.backend.graph=false
  eq(tick(env),'BOOT-CARRY-NO-GRAPH')
  env=env_new();env.backend.kernel_first='2'
  eq(tick(env),'BOOT-CARRY-KERNEL-ORDER');eq(#env.backend.swaps,0)
end)
test('back after 60 s of stability, once',function()
  local env=env_new()
  eq(tick(env),'CARRY');env.backend.hm.A=true
  eq(tick(env),'BOOT-CARRY-STABLE-WAIT')
  for _=1,11 do eq(tick(env),'BOOT-CARRY-STABLE-WAIT') end
  eq(table.concat(env.backend.swaps,','),'B')
  eq(tick(env),'BACK');eq(table.concat(env.backend.swaps,','),'B,A')
  local m=pair.carry_marker(env);assert(m.swapped==false and m.done==true)
  eq(tick(env),'DONE');eq(#env.backend.swaps,2)
end)
test('hysteresis restarts when the primary flaps',function()
  local env=env_new()
  tick(env);env.backend.hm.A=true;tick(env)
  for _=1,5 do tick(env) end
  env.backend.hm.A=false;eq(tick(env),'BOOT-CARRY-PRIMARY-WAIT')
  env.backend.hm.A=true;eq(tick(env),'BOOT-CARRY-STABLE-WAIT')
  for _=1,11 do eq(tick(env),'BOOT-CARRY-STABLE-WAIT') end
  eq(#env.backend.swaps,1);eq(tick(env),'BACK')
end)
test('owner Stop undoes the swap; a rebuilt graph counts as undone; a busy lock retries',function()
  local env=env_new();tick(env);W.wanted=false
  eq(tick(env),'BOOT-CARRY-NOT-WANTED');eq(table.concat(env.backend.swaps,','),'B,A')
  env=env_new();tick(env);W.wanted=false;env.backend.graph=false
  eq(tick(env),'BOOT-CARRY-NOT-WANTED');assert(pair.carry_marker(env).swapped==false)
  env=env_new();tick(env);W.wanted=false;env.backend.fail='VENDOR-WORKER-BUSY'
  eq(tick(env),'BOOT-CARRY-UNDO-RETRY');assert(pair.carry_marker(env).swapped==true)
  env.backend.fail=nil;eq(tick(env),'BOOT-CARRY-NOT-WANTED');eq(table.concat(env.backend.swaps,','),'B,A')
end)
test('a session start leaves the kernel to the session',function()
  local env=env_new();tick(env);W.phase='STARTING'
  eq(tick(env),'SESSION');eq(table.concat(env.backend.swaps,','),'B')
end)
test('release before begin',function()
  local env=env_new();tick(env)
  eq(pair.fast_carry_release(env),true);eq(table.concat(env.backend.swaps,','),'B,A')
  eq(tick(env),'DONE')
  env=env_new();eq(pair.fast_carry_release(env),true);eq(#env.backend.swaps,0)
  env=env_new();tick(env);env.backend.fail='VENDOR-WORKER-BUSY'
  eq(pair.fast_carry_release(env),false)
end)
test('swap failure is not retried',function()
  local env=env_new();env.backend.fail='COMMAND-FAILED'
  eq(tick(env),'BOOT-CARRY-SWAP-FAILED');eq(#carried,0);env.backend.fail=nil
  eq(tick(env),'UNDONE');eq(tick(env),'DONE');eq(#env.backend.swaps,0)
end)

if failures>0 then os.exit(1) end
print('test_fast_carry.lua: '..passed..' tests OK')
