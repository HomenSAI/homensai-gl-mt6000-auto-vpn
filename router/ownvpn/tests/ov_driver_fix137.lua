-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a13-137 review fixes: the Lua side of the App-level cases of test_ov_fix137.py (the same shapes as its py_app helper).
-- stdin {conf, ram, calls:[{fn, args, clock, ready?, walk?}]}; stdout one JSON line [results].
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix137.lua <dir of the module's lua files>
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
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local said={}
local a=A.new(case.conf,case.ram,function(line) said[#said+1]=line end)
local clock=0
a.ctx.clock=function() return clock end
local manual={}
a.set_manual=function(_,model,cid,tid) manual[#manual+1]={cid,tid} end
local conv={}
a.mode=function() return 'on' end
a.converge=function(_,m2,want,why) conv[#conv+1]=why;return {phase='COMMITTED',code='VPN-OWN-016'} end
a.save_model=function() end
a.want=function() return {} end
local function exists(p) local f=io.open(p,'r');if f then f:close();return true end;return false end
local out={}
for i,c in ipairs(case.calls) do
  said={};conv={};manual={}
  clock=c.clock or 0
  if c.ready~=nil then E.write_json(a:r('ready.json'),c.ready,false) end
  if c.walk~=nil then E.write_json(a:r('owner-walk.json'),c.walk,false) end
  if c.ctl~=nil then E.write_json(a:r('ctl.json'),c.ctl,false) end  -- R3-2: the controller's restart clock
  if c.settings~=nil then for k,v in pairs(c.settings) do a.settings[k]=v end end  -- R11: the owner's current settings
  local r
  local args=c.args
  if c.fn=='owner_fresh' then r=a:owner_fresh(args[1],args[2])
  elseif c.fn=='cmd_switch' then
    a.model=function() return args[1] end
    a.ovcheck=args[4] or {}
    r=a:cmd_switch(args[2],args[3])
  elseif c.fn=='online_failed' then  -- Nano D6
    r=A.App.online_failed(args[1])
  elseif c.fn=='kernel_same' then  -- Nano D9: one kernel read belongs to one model
    r=A.App.kernel_key(args[1])==A.App.kernel_key(args[2])
  elseif c.fn=='publish' then  -- F15: state_publish(force, sig) with a stub build
    local bad=args[3]==true  -- Nano X2: the build fails
    a.state_build=function() if bad then error('write failed',0) end return {n=1} end
    r=a:state_publish(args[1]==true,args[2])
    if r==nil then r=json.null end
  elseif c.fn=='walk_step' then
    local w=a:owner_walk_step(args[1],args[1],args[2],args[3],clock,false)
    if w~=nil then r={['do']=w['do'],channel=w.channel,tunnel=w.tunnel,code=w.code} end
  end
  local walk=E.read_json(a:r('owner-walk.json'))
  local wk=json.null
  if type(walk)=='table' then wk={tunnel=walk.tunnel or json.null,channel=walk.channel or json.null,wait=walk.wait==true,moving=walk.moving==true} end
  local codes={}
  for _,l in ipairs(said) do codes[#codes+1]=string.match(l,'^(VPN%-OWN%-%d+)') or l end
  out[i]={r==nil and json.null or r,#codes>0 and codes or json.decode('[]'),#conv>0 and conv or json.decode('[]'),
    #manual>0 and manual or json.decode('[]'),wk}
end
io.write(json.encode(out),'\n')
