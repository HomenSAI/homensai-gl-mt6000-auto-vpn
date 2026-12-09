-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-80: the Lua side of test_ov_f80.py. One JSON case on stdin -> one JSON result on stdout. Commands are answered by the case.
--   path (App:gl_path) | backup (App:gl_backup) | heal (App:gl_heal) | failed (App:restore_failed twice) | refresh (App:service_refresh) |
--   watch (App:gl_watch forced)
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_f80.lua <dir of the module's lua files>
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
local P=require('ov_plan')
local lines,cmds={},{}
local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
app.root=case.root or ''
app.ctx.clock=function() return 0 end
app.ctx.run=function(_,args)
  if case.op=='watch' then return 1,'','' end
  if args[1]=='ls' then return 0,'','' end
  if case.op~='failed' then
    if args[1]=='uci' and args[3]=='show' then
      if args[4]=='network' then return 0,case.network or '','' end
      return 0,case.rp or '',''
    end
    if args[1]=='uci' and args[3]=='get' then return 0,(case.op=='backup' and '1' or '0')..'\n','' end
    if args[1]=='ip' and args[3]=='rule' and args[4]=='show' then return 0,case.rules or '','' end
    if args[1]=='ubus' then return 0,'{"up": false}','' end
  end
  cmds[#cmds+1]=args
  return 0,'',''
end
local out={}
if case.op=='path' then
  local f=app:gl_path(case.plan,case.pf,case.res,'owner')
  out={fields=f,said=lines}
elseif case.op=='backup' then
  out.backup=app:gl_backup()
elseif case.op=='heal' then
  out.drift=app:gl_heal()
  out.cmds,out.said=cmds,lines
elseif case.op=='failed' then
  local plan=P.gl_restore_steps(case.backup,{},false,case.pf)
  local w
  for _,s in ipairs(plan.steps) do if s.wait=='gl-route' then w=s.n end end
  out.codes={}
  for k=0,1 do out.codes[k+1]=app:restore_failed(case.backup,plan,{failed=w+k,code='VPN-OWN-038'},'owner','on') end
  out.cmds=cmds
elseif case.op=='refresh' then
  app.root=case.root
  out.out=app:service_refresh()
elseif case.op=='watch' then
  app:gl_watch(true)
end
print(json.encode(out))
