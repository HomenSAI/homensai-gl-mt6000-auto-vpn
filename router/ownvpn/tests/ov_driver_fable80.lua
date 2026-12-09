-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-80: the Lua side of test_ov_fable80.py. One JSON case on stdin -> one JSON answer on stdout.
--   OV_MAIN_LIB=1 lua5.1 ov_driver_fable80.lua <lua dir>     {conf, ram, root, op, n}
--     status: n one-shot status runs (a new App each time); the last answer (servers, events, clock, product)
--     facts:  gl_facts(true,true).up with netifd saying «down» for every client
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local last
local function new()
  local app=A.new(case.conf,case.ram,function(l) last=l end)
  app.root=case.root
  app.ctx.clock=function() return 5000.25 end
  app.ctx.run=function(_,args)
    if args[1]=='uci' and args[3]=='get' then
      if args[4]=='homensai_vpn.main.recovery_return_policy' then return 0,'hold_reserve\n' end
      return 1,'',''
    end
    if args[1]=='uci' and args[3]=='show' and case.network then return 0,case.network,'' end
    if args[1]=='ubus' then return 0,'{"up": false}','' end
    return 1,'',''
  end
  return app
end
if case.op=='facts' then
  print(json.encode({up=new():gl_facts(true,true).up}))
  return
end
for _=1,case.n do new():cmd_status() end
local st=json.decode(last)
print(json.encode({servers=st.servers,events=st.events,clock=st.clock,product=st.product}))
