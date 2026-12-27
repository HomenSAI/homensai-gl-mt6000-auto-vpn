-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-72e Ф6: the Lua side of the App-level import test of test_ov_f6.py - cmd_import reads GL's uci (a fake `uci show` answered by the
-- case) and the GL files under the test root (the server lists, the profiles, the auth file, the lane lists), writes model.json and
-- secrets.json. One JSON case on stdin -> one JSON result on stdout (the said lines; the files are read back by the test).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_f6b.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')

local function run(_,args)
  if args[1]=='uci' and args[2]=='-q' and args[3]=='show' then
    local t=case.uci[args[4]]
    if type(t)=='string' then return 0,t end
    return 1,''
  end
  if args[1]=='openvpn' then return 0,'OpenVPN 2.5.1 x86_64-pc-linux-gnu [SSL (OpenSSL)]' end  -- a12-73: the caps probes
  return 1,''  -- a resolver / anything else is not needed: the fixture keeps IPv4 literals
end

local lines={}
local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
app.root=case.root
app.ctx.clock=function() return 0 end
app.ctx.run=run
if case.op=='dnsdevs' then  -- Nano p3 D1/D4: the module DNS follows the device of every OpenVPN member holding one
  app.ov={v3={dev='ovo53'},v1={dev=nil},v2={dev='ovo2',dead_at=5},v4={dev='ovo4',gone=true}}  -- a13-157: v4 ended, v2 only silent
  print(json.encode({devs=app:ovpn_dns_devs(),key=A.App.devs_key(app:ovpn_dns_devs())}))
  return
end
local code=app:cmd_import()
print(json.encode({code=code,said=lines}))
