-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-82 safety (Fable review of -81: A81-01 / A81-04 / A81-07): the Lua side of test_ov_a82.py. One JSON case on stdin
-- -> one JSON result on stdout (the same shapes as run_py / run_action_py there).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_a82.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function copy(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=copy(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local C=require('ov_codes').code
local Ctl=require('ov_ctl')
local A=dofile(dir..'/ov_main.lua')
local UNKNOWN=C('OWN-STATE-UNKNOWN')

local function deep_eq(a,b)
  if type(a)~=type(b) then return false end
  if type(a)~='table' then return a==b end
  for k,v in pairs(a) do if not deep_eq(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end

if case.cmd=='run_action' then
  local said={}
  local app=A.new(case.conf,case.ram,function(l) said[#said+1]=string.match(tostring(l),'(VPN%-OWN%-%d+)') or '' end)
  app.root=''
  app.ctx.run=function() return 0,'','' end
  app.converge=function() return nil end
  app.wan_up=function() return true end
  app.save_model=function() end
  app.proof_outcome=function(_,_,judged)
    local j='null';if judged==true then j='true' elseif judged==false then j='false' end
    said[#said+1]='proof:'..j
  end
  local cfg=app:ctl_cfg()
  local now=1000.0
  local st0=Ctl.prune({},now,cfg)
  local st=app:run_action(case.model,case.act,copy(st0),now,cfg,false)
  local keys,changed={},{}
  for k in pairs(st0) do keys[k]=true end
  for k in pairs(st) do keys[k]=true end
  for k in pairs(keys) do
    if k~='att' and k~='gen' and not deep_eq(st0[k],st[k]) then changed[#changed+1]=k end
  end
  table.sort(changed)
  print(json.encode({changed=changed,said=said}))
  return
end

if case.cmd=='direct' then  -- A81-02: App:direct_note per step (see run_direct_py)
  local app=A.new(case.conf,case.ram,function() end)
  local said
  app.say=function(_,code,fields) local f={};for _,x in ipairs(fields or {}) do f[x[1]]=x[2] end;said[#said+1]=code..' '..f.direct end
  local out={}
  for i,d in ipairs(case.steps) do
    app.settings.direct_ifaces=d
    said={}
    app:direct_note()
    out[i]=said
  end
  print(json.encode(out))
  return
end

local ev={}
local app=A.new(case.conf,case.ram,function(l) ev[#ev+1]='say:'..(string.match(tostring(l),'(VPN%-OWN%-%d+)') or '') end)
app.root=''
app.ctx.run=function() return 0,'','' end
app.ctx.sleep=function() end
app.mode=function() return 'on' end
app.mode_allowed=function() return {ok=true,bad=false} end
app.model=function() return copy(case.model) end
app.own_sync=function() return true end
app.own_purge=function(_,m) return m end
app.fw_backend=function() return case.fw end
app.committed=function() return copy(case.committed) end
app.want=function() return copy(case.committed or {}) end
app.settings_changed=function() return false end
app.killswitch_routes=function() ev[#ev+1]='killswitch' end
app.converge=function(_,_,_,kind) ev[#ev+1]='converge:'..tostring(kind);return {phase='COMMITTED'} end
app.lanes_sync=function() error('STEER') end
local out={}
for _,t in ipairs(case.ticks) do
  local reads={}
  for i,o in ipairs(t.kernel) do reads[i]=o end
  local n=#t.kernel
  local i=0
  app.kernel=function()
    ev[#ev+1]='kernel'
    i=i+1
    local o=t.kernel[math.min(i,n)]
    if o==false then o=nil end
    return {code=o==nil and UNKNOWN or C('OWN-PLAN-NOOP'),observed=copy(o),handshakes={}}
  end
  app.tick_gate=function() return t.gate end
  app.frozen=t.frozen~=nil
  app.frozen_code=t.frozen
  ev={}
  local ok,ret=pcall(app.cmd_tick,app)
  if not ok then
    if string.find(tostring(ret),'STEER',1,true) then ret='steer' else error(ret) end
  end
  out[#out+1]={ret=ret,ev=ev}
end
print(json.encode(out))
