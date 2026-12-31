-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- The Lua side of test_ov_warmrank.py. One JSON case on stdin {state, sid, ok, now, secs} -> ov_ctl.warm_note's rank on stdout.
-- usage: lua5.1 ov_driver_warmrank.lua <dir of the module's lua files>
package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson')
local c=json.decode(io.read('*a'))
local C=require('ov_ctl')
print(json.encode({rank=C.warm_note(c.state,c.sid,c.ok,c.now,nil,c.secs).rank}))
