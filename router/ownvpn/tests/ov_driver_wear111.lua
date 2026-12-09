-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 wear: the Lua side of test_ov_wear111.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit  {steps}: ov_wear shared steps (see py unit_py) -> [answer ...]
--   app   {conf, ram, boot, now, wall, debug, sys, settings, steps}: App:wear_* (see py app_py) -> {answers, lines}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_wear111.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local function nul(v) if v==nil then return json.null end;return v end
local WR=require('ov_wear')

if case.op=='unit' then
  local out={}
  local said=nil
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='detail' then r=nul(WR.parse_detail(s.text))
    elseif s.op=='num' then r=nul(WR.num(s.text))
    elseif s.op=='view' then r=WR.view(s.detail,s.sysv,s.rated,s.ts)
    elseif s.op=='level' then r=WR.level(s.pct)
    elseif s.op=='notes' then local n;n,said=WR.notes(said,s.v);r={n,said}
    elseif s.op=='dayadd' then local d,rec=WR.day_add(s.days,s.date,s.mx,s.mean);r={d,nul(rec)}
    elseif s.op=='delta' then r=WR.day_delta(s.days)
    elseif s.op=='rated' then r=WR.rated(s.v)
    end
    out[#out+1]=nul(r)
  end
  print(json.encode(out))
  return
end

local E=require('ov_exec')
local A=dofile(dir..'/ov_main.lua')
if case.op=='app' then
  A.App.WEAR_DEBUG=case.debug
  A.App.WEAR_SYS=case.sys
  local lines={}
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  a.ctx.clock=function() return case.now end
  a.ctx.wall=function() return case.wall end
  a.ctx.boot_id=function() return case.boot end
  a.clock_synced=function() return true end
  for k,v in pairs(case.settings or {}) do a.settings[k]=v end
  local ans={}
  for _,s in ipairs(case.steps) do
    if s.now then case.now=s.now end
    if s.wall then case.wall=s.wall end
    if s.write then for name,text in pairs(s.write) do local f=io.open(name,'w');f:write(text);f:close() end end
    local r
    if s.op=='tick' then r=a:wear_tick(case.now)
    elseif s.op=='view' then r=nul(a:wear_view())
    elseif s.op=='said' then r=nul(E.read_json(a:p(WR.SAID)))
    elseif s.op=='state' then r=nul(a:glog_state(s.core,case.now))
    elseif s.op=='set' then a.settings[s.k]=s.v;r=true
    end
    ans[#ans+1]=nul(r)
  end
  print(json.encode({answers=ans,lines=lines}))
  return
end
