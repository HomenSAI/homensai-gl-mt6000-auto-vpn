-- E-9 (emulator install run 2, 07.11.2026): PAGE-CONTROLS-UNAVAILABLE is the planned hand-over of manual_switch_control
-- to status_bridge.py; it was logged (stderr = daemon.err) at every page poll. Monitor:manual_controls logs the same text
-- at most once per Monitor.CONTROLS_LOG_EVERY seconds, a new text at once, and still returns nil (the bridge answers).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/monitor_harness.lua')
local controls=require('page_controls')
local monitor=require('monitor')
local Monitor=monitor.Monitor

local function fixture(log)
  return setmetatable({env={},runner={log=function(line) log[#log+1]=line end}},Monitor)
end

t.test('a repeated fallback is logged once per period, a new reason at once',function()
  local saved=controls.manual_switch_control
  local reason=controls.UNAVAILABLE
  controls.manual_switch_control=function() error(reason,0) end
  local log={}
  local m=fixture(log)
  local ok,err=pcall(function()
    for second=1000,1000+Monitor.CONTROLS_LOG_EVERY-1,5 do
      local control,manual=m:manual_controls({},second)
      t.eq(control,nil);t.eq(manual,nil)
    end
    t.eq(#log,1)
    t.truthy(string.find(log[1],'PAGE-CONTROLS-UNAVAILABLE',1,true)~=nil,log[1])
    t.truthy(string.find(log[1],'the Python bridge answers instead',1,true)~=nil,log[1])
    m:manual_controls({},1000+Monitor.CONTROLS_LOG_EVERY)
    t.eq(#log,2,'logged again after the period')
    reason='SOMETHING-ELSE'
    m:manual_controls({},1000+Monitor.CONTROLS_LOG_EVERY+5)
    t.eq(#log,3,'a different reason is logged at once')
  end)
  controls.manual_switch_control=saved
  if not ok then error(err,0) end
end)

t.run()
