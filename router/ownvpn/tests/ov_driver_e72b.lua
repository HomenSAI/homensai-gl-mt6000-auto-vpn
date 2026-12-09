-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-72e (the GL takeover): the Lua side of the App-level tests of test_ov_e72.py - the copy reads GL's route policy (gl_backup), the
-- healer takes back what GL returned (gl_heal, VPN-OWN-157), the return checks «GL before == after» (restore_done, VPN-OWN-158), the
-- status shows the taken items (gl_takeover). Commands are answered by the case (a fake `uci`); `ls` lists the real test directory.
-- One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_e72b.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end

local function shq(s) return "'"..string.gsub(s,"'","'\\''").."'" end
local calls={}
local rc_all=case.rc or 0
local function run(_,args)
  if args[1]=='ls' then
    local p=io.popen('ls -1 '..shq(args[3])..' 2>/dev/null; echo "rc=$?"')
    local o=p:read('*a');p:close()
    local body,rc=string.match(o,'^(.-)rc=(%d+)%s*$')
    return tonumber(rc),body
  end
  calls[#calls+1]=args
  if args[1]=='uci' and args[3]=='get' then
    local v=case.rp
    if v==nil or v==json.null then return 1,'' end
    return 0,v..'\n'
  end
  if args[1]=='uci' and args[3]=='show' then return 0,case.network or '' end
  if args[1]=='ubus' then return 0,'{"up": false}' end
  return rc_all,''
end

local lines={}
local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
app.root=case.root
app.ctx.clock=function() return 0 end
app.ctx.run=run
local out={}
if case.op=='backup' then
  if case.setting then app.settings.gl_takeover=case.setting end
  out.backup=app:gl_backup()
elseif case.op=='heal' then
  out.rounds={}
  for i,rc in ipairs(case.rounds) do
    rc_all=rc
    local t=(case.clocks or {})[i] or 0
    app.ctx.clock=function() return t end
    calls={}
    local n0=#lines
    local drift=app:gl_heal()
    local said={}
    for k=n0+1,#lines do said[#said+1]=lines[k] end
    local cmds={}
    for _,c in ipairs(calls) do if not (c[1]=='uci' and (c[3]=='get' or c[3]=='show')) then cmds[#cmds+1]=c end end  -- reads
    out.rounds[i]={drift=drift,cmds=cmds,said=said}
  end
elseif case.op=='done' then
  app:restore_done(strip(case.backup),{phase='COMMITTED'},'owner')
  out.said=lines
elseif case.op=='status' then
  app:cmd_status()
  local st=json.decode(lines[#lines])
  out.gl_takeover=st.gl_takeover
end
print(json.encode(out))
