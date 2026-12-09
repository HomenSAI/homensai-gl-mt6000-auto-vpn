-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-108 tg: the Lua side of test_ov_tg108.py (OV_MAIN_LIB=1): the pure ov_boottl cases and the App's boot timeline, the boot notice
-- (VPN-OWN-491), the alive stamp on flash and the core snapshot's 'bt' / 'q'.
--   lua5.1 ov_driver_tg108.lua <lua dir>   stdin: {op=..., ...} -> one JSON answer
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local BT=require('ov_boottl')
local case=json.decode(io.read('*a'))
local function nn(v) if v==json.null then return nil end;return v end
local function snap(t) return json.decode(json.encode(t)) end
local out
if case.op=='unit' then
  local r={}
  local bt=nil
  for _,s in ipairs(case.steps) do
    local a=s.a or {}
    if s.op=='new' then bt=BT.new(nn(a[1]),nn(a[2]),nn(a[3]));r[#r+1]=snap(bt)
    elseif s.op=='clean' then local x=BT.clean(nn(a[1]),nn(a[2]));r[#r+1]=x==nil and json.null or snap(x);if x then bt=x end
    elseif s.op=='mark' then r[#r+1]=BT.mark(bt,a[1],nn(a[2]))
    elseif s.op=='observe' then r[#r+1]=BT.observe(bt,a[1],nn(a[2]))
    elseif s.op=='state' then r[#r+1]=snap(bt)
    elseif s.op=='alive' then local x=BT.alive(nn(a[1]),nn(a[2]),nn(a[3]),nn(a[4]));r[#r+1]=x==nil and json.null or x
    elseif s.op=='alive_clean' then local x=BT.alive_clean(nn(a[1]));r[#r+1]=x==nil and json.null or x
    elseif s.op=='due' then r[#r+1]=BT.alive_due(nn(a[1]),nn(a[2]),a[3],nn(a[4]))
    else error('step '..tostring(s.op)) end
  end
  out={r=r}
else
  local A=dofile(arg[1]..'/ov_main.lua')
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
  local now,wall=case.now or 100,case.wall or 1800000000
  app.ctx.clock=function() return now end
  app.ctx.wall=function() return wall end
  app.ctx.boot_id=function() return case.boot end
  if case.nosync then app.clock_synced=function() return false end end  -- no chronyc in the test image = a plausible clock
  if case.op=='boot' then
    local r={}
    app:bt_start()
    r[#r+1]=snap(app.bt)
    if case.again then app.bt=nil;app:bt_start();r[#r+1]=snap(app.bt) end
    for _,st in ipairs(case.steps or {}) do
      now=st.now
      if st.mark then r[#r+1]=app:bt_mark(st.mark) end
      if st.view then r[#r+1]=app:bt_observe(case.model,st.view,st.now) end
      if st.alive then wall=st.wall or wall;r[#r+1]=app:alive_stamp(st.now) end
    end
    local core=app:core_build(now)
    out={r=r,said=said,bt=app.bt,core_bt=core.bt or json.null,core_q=core.q}
  else
    error('unknown op '..tostring(case.op))
  end
end
print(json.encode(out))
