-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-158 neuro: the Lua side of test_ov_neurostick.py. argv = lua dir, tests dir, work dir; stdin = the steps; stdout = the state after each.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_neurostick.lua ...
local dir,tests,w=arg[1],arg[2],arg[3]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local E=require('ov_exec')
local D=require('ov_neurod')
D.START=nil
local S=require('ov_neurostick')
local A=dofile(dir..'/ov_main.lua')
-- the nixio of the stick tests (the image has none): the same shim, cut out of their driver
local f=assert(io.open(tests..'/ov_driver_usb107.lua','rb'));local src=string.gsub(f:read('*a'),'\r\n','\n');f:close()
local a=string.find(src,'  local shim={fs={}}',1,true)
local z=string.find(src,'  A.App.usb_nixio=shim',1,true)
A.App.usb_nixio=assert(loadstring('local U=...\n'..string.sub(src,a,z-1)..'\nreturn shim'))(require('ov_usb'))
A.App.USB_MOUNTS=w..'/mounts'
local clock,free=0,5000
local function new()
  local app=A.new(w..'/conf',w..'/ram',function() end)
  app.root=w;app.daemon=true
  app.ctx.boot_id=function() return 'abcdef12-3456' end
  app.ctx.wall=function() return 1798000000 end
  app.ctx.clock=function() return clock end
  app.usb_free=function() return free end
  return app
end
local app=new()
local out={}
for i,s in ipairs(json.decode(io.read('*a'))) do
  local op=s[1]
  if op=='check' then
    clock=s[2]
    D.probe_start(app,{},s[3],s[2],s[4]);D.heard(app,1700000000,s[2]+1);D.probe_end(app,s[2]+1,false);S.step(app,s[2])
  elseif op=='tick' then os.remove(w..'/neuro-spawned.json');clock=s[2];S.step(app,s[2])
  elseif op=='put' then S.put(app)
  elseif op=='free' then free=s[2]
  elseif op=='fresh' then app=new()
  elseif op=='open' then D.probe_start(app,{},'s1',s[2],'PUBKEYsecret=@203.0.113.9')
  elseif op=='close' then D.heard(app,1700000000,s[2]);D.probe_end(app,s[2],false);S.step(app,s[2])
  elseif op=='pad' then for _=1,s[2] do D.queue(app.neuro,{k='pad',s=string.rep('x',1000)}) end end
  local m=app.neuro
  local p=m and m.put or nil
  local g=io.open(w..'/neuro-spawned.json','rb')
  if g then g:close() end
  out[i]={spawned=g~=nil,learned=m and m.brain.learned or 0,q=m and #m.q or 0,n=p and p.n or 0,err=p and p.err or json.null,wait=p~=nil and p.wait,
    fly=p~=nil and p.fly~=nil}
  if op=='sh' then os.execute('cd '..w..' && '..s[2]) end
end
print(json.encode(out))
