-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-89: the Lua side of test_ov_fable89.py EnableTruthLua.test_status_reads_through_the_view: one App status of {conf, ram, root}
-- on stdin -> the status JSON on stdout. usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fable89.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local lines={}
local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
app.root=case.root
app.ctx.run=function() return 1,'','' end
app:cmd_status()
io.write(lines[#lines],'\n')
