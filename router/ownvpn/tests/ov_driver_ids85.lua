-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-85 (Nano review n84small X1): the Lua side of the App-level case of test_ov_ids85.py (OV_MAIN_LIB=1).
--   lua5.1 ov_driver_ids85.lua <lua dir>   stdin: {conf, ram, texts, how} -> {said=[lines]} (cmd_import over GL texts given here)
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local A=dofile(arg[1]..'/ov_main.lua')
local case=json.decode(io.read('*a'))
local said={}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
if case.boom==true then  -- a12-85 (Nano n85ids X1): the read of the old copy's secrets.json throws (after the App read it at its start)
  local E=require('ov_exec')
  local orig=E.read_json
  E.read_json=function(p) if string.find(p,'secrets.json',1,true) then error('boom') end return orig(p) end
end
app.ctx.run=function() return 1,'','' end  -- nothing reaches a real command
app.gl_texts=function() return case.texts end
app:cmd_import(case.how)
print(json.encode({said=said}))
