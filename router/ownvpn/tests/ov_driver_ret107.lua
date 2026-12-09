-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-107 ret: the Lua side of test_ov_ret107.py (stand -106 toggle82 29.11 14:47: the owner's return rolled back into the own mode because
-- GL's clients were not up when the route wait - step 10 of 17 - ran out). The plan's hold marks, the executor's timeout test, the owner's
-- return with a slow GL (into the hold, then VPN-OWN-230 when GL answers). Nothing is executed: ctx:run is recorded and answers the stubs
-- of run_py there. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_ret107.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null
local out={said={},lines={},runs={}}
local function lines(plan)
  local r={}
  for i,s in ipairs(plan.steps) do
    r[i]=table.concat({s.kind or '',table.concat(s.argv or {},' '),s.wait or '',s[P.GL_SLOW_HOLD] and 'hold' or ''},'|')
  end
  return r
end
local op=case.op
if op=='plans' then
  out.plans={}
  for i,c in ipairs(case.cases) do
    local k=nil
    if c.keep~=NULL then k=E.strip(c.keep) end
    out.plans[i]=lines(P.gl_restore_steps(E.strip(c.b),E.strip(c.observed),c.interrupted,'/tmp/gl-path',k,nil))
  end
elseif op=='timed_out' then
  out.got={}
  for i,c in ipairs(case.cases) do out.got[i]=E.timed_out(c[1],c[2]) end
elseif op=='restore' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.root=case.root
  local clk=1000.0
  local gl_up=false
  app.ctx.clock=function() return clk end
  app.ctx.wall=function() return 1700000000.0+clk end
  app.ctx.sleep=function(_,s) clk=clk+s end
  app.ctx.run=function(_,argv)
    local s=table.concat(argv,' ')
    out.runs[#out.runs+1]=s
    if s=='uci -q show network' then return 0,case.net,'' end
    if s=='uci -q show route_policy' then return 0,case.rp_show,'' end
    if s=='uci -q get route_policy.global.enabled' then return 0,case.rp..'\n','' end
    if argv[1]=='ls' and argv[2]=='-1' then
      local f=io.popen("ls -1 '"..argv[3].."' 2>/dev/null")
      local o=f:read('*a');f:close()
      return 0,o,''
    end
    if argv[1]=='ubus' and argv[2]=='call' and argv[4]=='status' then
      return 0,(gl_up and '{"up":true}' or '{"up":false}'),''
    end
    if case.slow_start and s=='/etc/init.d/vpn-client start' then return 127,'','timeout after 120 s' end
    if case.fail and s==case.fail and not out.failed then out.failed=true;return 1,'','refused' end  -- once (see py)
    if argv[1]=='sh' and argv[2]=='-c' and string.find(argv[3] or '','ping -c 1',1,true) then
      return 0,(gl_up and 'ready=ovpnclient3 miss=' or 'ready=- miss=ovpnclient3:table,wgclient2:table')..'\n',''
    end
    return 0,'',''
  end
  local keep=nil
  if case.keep~=NULL then keep=E.strip(case.keep) end
  app.hold_keep=function() return keep end
  local obs=E.strip(case.observed)
  app.kernel=function() return {observed=obs} end
  out.code=app:restore(case.reason)
  out.t=clk-1000.0
  out.hold=E.read_json(case.conf..'/gl-hold.json')~=nil
  out.mode=E.read_json(case.conf..'/mode.json').mode
  if case.then_up then
    gl_up=true
    out.code2=app:hold_check('daemon')
    out.hold2=E.read_json(case.conf..'/gl-hold.json')~=nil
    out.mode2=E.read_json(case.conf..'/mode.json').mode
  end
  for _,l in ipairs(app.ctx.lines or {}) do out.lines[#out.lines+1]=l end  -- the executor's own lines (ctx:log, see py)
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
