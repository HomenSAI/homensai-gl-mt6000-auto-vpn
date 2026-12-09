-- a12-14 CR-04 (code review 10.11.2026): monitor_io.router_tz reads the router's timezone (Berlin only as the fallback).
-- a12-33 R4 (review 15.11): UCI system.zoneinfo (rule from LuCI tzdata.lua) -> system.timezone -> /etc/TZ -> Berlin.
-- Python twin: tests/test_router_tz.py (same cases).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local mio=require('monitor_io')
local NONE='/nonexistent/none'
local function write(text) local path=os.tmpname();local f=io.open(path,'wb');f:write(text);f:close();return path end
local cases={{'EST5EDT,M3.2.0,M11.1.0\n','EST5EDT,M3.2.0,M11.1.0'},{'<+03>-3\n','<+03>-3'},{'UTC0','UTC0'},
  {'CET-1CEST,M3.5.0,M10.5.0/3','CET-1CEST,M3.5.0,M10.5.0/3'},{'',nil},{'x',nil},{'UTC0; reboot',nil},{'5EST',nil},{string.rep('A',65),nil}}
local count=0
for i,c in ipairs(cases) do
  local path=write(c[1])
  local got=mio.router_tz(path,NONE,NONE);os.remove(path)
  local want=c[2] or mio.DEFAULT_TZ
  if got~=want then error('FAIL case '..i..': expected '..want..' got '..tostring(got),0) end
  count=count+1
end
if mio.router_tz('/nonexistent/TZ',NONE,NONE)~='CET-1CEST,M3.5.0,M10.5.0/3' then error('FAIL missing file',0) end
count=count+1
local TZDATA="TZ = {\n\t{ 'America/New_York', 'EST5EDT,M3.2.0,M11.1.0' },\n\t{ 'Europe/Berlin', 'CET-1CEST,M3.5.0,M10.5.0/3' },\n"..
  "\t{ 'Europe/Kyiv', 'EET-2EEST,M3.5.0/3,M10.5.0/4' },\n\t{ 'Bad/Rule', 'UTC0; reboot' },\n}\n"
local uci={
  {'zoneinfo wins',"config system\n\toption hostname 'GL'\n\toption timezone 'UTC0'\n\toption zoneinfo 'Europe/Kyiv'\n",'UTC0',
   'EET-2EEST,M3.5.0/3,M10.5.0/4'},
  {'unknown zone -> timezone',"config system\n\toption zoneinfo 'Mars/Base'\n\toption timezone 'EST5EDT,M3.2.0,M11.1.0'\n",'UTC0',
   'EST5EDT,M3.2.0,M11.1.0'},
  {'bad zone rule -> timezone',"config system\n\toption zoneinfo 'Bad/Rule'\n\toption timezone \"<+03>-3\"\n",'','<+03>-3'},
  {'zone with a quote refused',"config system\n\toption zoneinfo 'Europe/Kyiv''\n",'UTC0','UTC0'},
  {'bare value',"config system\n\toption zoneinfo America/New_York\n",'','EST5EDT,M3.2.0,M11.1.0'},
  {'bad timezone -> /etc/TZ',"config system\n\toption timezone 'UTC0; reboot'\n",'UTC0','UTC0'},
  {'only the first system section',"config timeserver 'ntp'\n\toption zoneinfo 'Europe/Kyiv'\nconfig system\n\toption hostname 'x'\n"..
   "config system\n\toption zoneinfo 'Europe/Kyiv'\n",'UTC0','UTC0'},
  {'nothing usable -> Berlin',"config system\n\toption timezone 'x'\n",'5EST','CET-1CEST,M3.5.0,M10.5.0/3'},
  {'crlf config',"config system\r\n\toption zoneinfo 'Europe/Kyiv'\r\n",'','EET-2EEST,M3.5.0/3,M10.5.0/4'},
}
local tzdata=write(TZDATA)
for _,c in ipairs(uci) do
  local system,tz=write(c[2]),write(c[3])
  local got=mio.router_tz(tz,system,tzdata);os.remove(system);os.remove(tz)
  if got~=c[4] then error('FAIL '..c[1]..': expected '..c[4]..' got '..tostring(got),0) end
  count=count+1
end
os.remove(tzdata)
print('test_router_tz.lua: '..count..' tests OK')
