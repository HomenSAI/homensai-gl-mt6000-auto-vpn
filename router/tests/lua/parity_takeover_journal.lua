-- a12-41: the same calls as tests/test_takeover_journal.py LuaTwin.test_same_bytes_as_python; copies the files into arg[1].
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local T=require('takeover_journal')
local dir=arg[1]
local flag=dir..'/flag'
local f=io.open(flag,'wb');f:write('on');f:close()
local t=1000000
local j=T.new({dir=dir..'/j',mono=function() return t end,wall=function() return 1794744000000+(t-1000000) end,flags={flag},spawn=function() end,pid=77})
for _=1,2 do j:event('probe',{n=3,s='a"b'});t=t+500;j.flag_at=nil end
t=1001000;j.flag_at=nil
local s=j:t0();t=t+250;j.flag_at=nil;j:cmd({'ip','-4','rule','del','prio','5000'},0,s)
j:window_start('APPLYING');t=t+1000;j.flag_at=nil;j:window_commit()
os.execute("cp '"..dir.."/j/events.jsonl' '"..dir.."/events.jsonl'; cp '"..dir.."/j/window.json' '"..dir.."/window.json'")
