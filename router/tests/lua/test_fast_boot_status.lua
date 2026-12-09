-- a12-9 (owner decision 5): pair.fast_boot_write (RAM fast-boot.json: 'waiting-vpn' after the fast-boot rebuild, 'carrying' at the
-- first proven carrier) and Monitor:fast_boot (status.fast_boot). Python twin: tests/test_fast_boot_status.py.
-- (The API draft's own fake env did not match ctl.write_json; rewritten on the auto harness by the agent.)
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local canon=t.canon
local pair=require('pair')
local boot_resume=require('boot_resume')
local NULL=canon.null
local BOOT='/proc/sys/kernel/random/boot_id'

local function env_with(boot_id,clock)
  local env=t.env()
  if boot_id then env.run.fs.write_atomic(BOOT,boot_id..'\n') end
  if clock then env.run.mono_now=clock end
  return env
end
local function row(env) return t.read(env,env.runtime..'/'..pair.FAST_BOOT_FILE) end

t.test('a12-9: waiting-vpn file content',function()
  local env=env_with('boot-A',12)
  t.eq(pair.fast_boot_write(env,'waiting-vpn',nil),true)
  local r=row(env)
  t.eq({r.state,canon.number(r.since),r.boot_id,r.carrier==NULL},{'waiting-vpn',12,'boot-A',true})
end)

t.test('a12-9: unknown state or no boot id writes nothing',function()
  local env=env_with('boot-A',12)
  t.eq(pair.fast_boot_write(env,'bogus',nil),false)
  t.eq(env.run.fs.read(env.runtime..'/'..pair.FAST_BOOT_FILE),nil)
  local env2=env_with(nil,12)
  t.eq(pair.fast_boot_write(env2,'waiting-vpn',nil),false)
end)

t.test('a12-9: waiting never overwrites the carrying of the same boot, but of another boot',function()
  local env=env_with('boot-A',12)
  t.eq(pair.fast_boot_write(env,'carrying','wg_a'),true)
  t.eq(pair.fast_boot_write(env,'waiting-vpn',nil),false)
  t.eq({row(env).state,row(env).carrier},{'carrying','wg_a'})
  env.run.fs.write_atomic(BOOT,'boot-B\n')
  t.eq(pair.fast_boot_write(env,'waiting-vpn',nil),true)
  t.eq({row(env).state,row(env).boot_id},{'waiting-vpn','boot-B'})
end)

t.test('a12-9/a12-10: boot_carry writes carrying; the early carry writes waiting after the graph build',function()
  local env=env_with('boot-A',30)
  t.eq(pair.boot_carry(env,canon.object({id='wireguard:peer_1',name='WG'}),'source'),true)
  t.eq({row(env).state,row(env).carrier},{'carrying','wireguard:peer_1'})
  local env2=env_with('boot-B',61)
  -- a12-10: a tunnel exists, the graph is built (unrouted kernel), the quick probe fails -> WAIT: the page says waiting-vpn
  local routed=false
  local B=env2.backend
  B.carry_platform=function() return true end
  B.carry_pair=function() return {{id='A',interface='wgclient1'},{id='B',interface='wgclient2'}} end
  B.tunnel_up=function() return true end
  B.carry_view=function()
    if not routed then error(setmetatable({code='BOOT-CARRY-GRAPH'},require('auto_control').Refused),0) end
    return {profiles={'A','B'},tunnels={'1','2'},kernel_first='1'}
  end
  B.carry_build=function() routed=true;return true end
  B.recheck=function() return false end
  env2.run.fs.write_atomic(env2.persist..'/'..boot_resume.MARKER,boot_resume.marker(env2.run.wall()-900))
  local durable=require('durable');local log=durable.log;durable.log=function() end
  t.eq(pair.early_carry(env2),'WAIT')
  durable.log=log
  t.eq(row(env2).state,'waiting-vpn')
end)

t.test('a12-9: Monitor:fast_boot - the status field',function()
  local Monitor=require('monitor').Monitor
  local files={}
  local fake={runtime='/var/run/homensai-vpn',
    read_json=function(self,path,default)
      local text=files[path];if text==nil then return default end
      local ok,value=pcall(canon.decode,text);if ok then return value end;return default
    end,
    runner={read_file=function(path) if path=='/proc/uptime' then return '42.50 100.00\n' end return nil end}}
  local FILE='/var/run/homensai-vpn/fast-boot.json'
  local function field() return Monitor.fast_boot(fake) end
  local function null(v) return v==nil or v==NULL end
  t.truthy(null(field()),'missing')
  files[FILE]='{"state":"waiting-vpn","since":12.0,"boot_id":"b1","carrier":null}'
  local v=field()
  t.eq({v.state,canon.number(v.since),v.boot_id,null(v.carrier),v.uptime},{'waiting-vpn',12,'b1',true,42.5})
  files[FILE]='{"state":"carrying","since":30,"boot_id":"b1","carrier":"wg_a"}'
  v=field();t.eq({v.state,v.carrier},{'carrying','wg_a'})
  for _,bad in ipairs({'{bad','[]','null','{"state":"other","since":1,"boot_id":"b"}',
      '{"state":"waiting-vpn","since":"1","boot_id":"b"}','{"state":"waiting-vpn","since":-1,"boot_id":"b"}',
      '{"state":"waiting-vpn","since":1,"boot_id":""}','{"state":"waiting-vpn","since":1,"boot_id":"b","carrier":5}'}) do
    files[FILE]=bad
    t.truthy(null(field()),'expected null for '..bad)
  end
end)

t.run()
