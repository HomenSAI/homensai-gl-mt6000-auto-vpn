-- G4 (emulator install run 1, 07.11.2026): monitor.python_fallback - a missing uloop/ubus makes the process the Python
-- monitor (nixio.exec, same pid) with LUA-MODULE-MISSING and the package, instead of dying at the require.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local monitor=require('monitor')

-- load(name): the modules in `present` load, every other one fails like a missing require
local function loader(present,exec_log)
  return function(name)
    if name=='nixio' and present.nixio then return {exec=function(...) exec_log[#exec_log+1]={...} end} end
    if present[name] then return {} end
    error("module '"..name.."' not found",0)
  end
end

local quiet=os.execute
local function silent(fn)
  os.execute=function() return 0 end
  local ok,result=pcall(fn)
  os.execute=quiet
  if not ok then error(result,0) end
  return result
end

t.test('all modules present: no fallback',function()
  local log={}
  t.eq(silent(function() return monitor.python_fallback(loader({uloop=true,ubus=true,nixio=true},log)) end),nil)
  t.eq(#log,0)
end)

t.test('uloop missing: execs the Python monitor through nixio and names uloop',function()
  local log={}
  t.eq(silent(function() return monitor.python_fallback(loader({ubus=true,nixio=true},log)) end),'uloop')
  t.eq(log,{{'/usr/bin/python3','/usr/lib/homensai-vpn/agent.py','daemon'}})
end)

t.test('ubus missing without nixio: reports ubus, no exec (procd restarts; init.d then probes and starts Python)',function()
  local log={}
  t.eq(silent(function() return monitor.python_fallback(loader({uloop=true},log)) end),'ubus')
  t.eq(#log,0)
end)

t.test('package names of the code',function()
  t.eq(monitor.LUA_MODULE_PACKAGES.uloop,'libubox-lua')
  t.eq(monitor.LUA_MODULE_PACKAGES.ubus,'libubus-lua')
end)

t.run()
