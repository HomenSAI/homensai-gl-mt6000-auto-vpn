-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-86 (lanes at run time, «Заменить копию из GL»): the Lua side of the App-level cases of test_ov_lanes86.py (OV_MAIN_LIB=1).
--   lua5.1 ov_driver_lanes86.lua <lua dir>   stdin: {conf, ram, root, texts, run: import|replace|rpc|backup, how, base, method, text, n}
--   -> {said=[lines], out=<code | the rpc answer (JSON text) | [backup paths]>}
local json=require('cjson')
package.path=arg[1]..'/?.lua;'..package.path
local A=dofile(arg[1]..'/ov_main.lua')
local case=json.decode(io.read('*a'))
local said={}
local app=A.new(case.conf,case.ram,function(l) said[#said+1]=l end)
app.root=case.root or ''
app.ctx.run=function() return 1,'','' end  -- nothing reaches a real command
app.gl_texts=function() return case.texts end
app.ovpn_caps=function() return {launch='mgmt'} end  -- the openvpn of the test box is not asked
local out
if case.run=='import' then out=app:cmd_import(case.how)
elseif case.run=='replace' then out=app:cmd_replace(case.base)
elseif case.run=='rpc' then out=app:rpc(case.method,case.text)
elseif case.run=='backup' then
  out={}
  for i=1,case.n do out[i]=app:copy_backup() or json.null end
end
print(json.encode({said=said,out=out}))
