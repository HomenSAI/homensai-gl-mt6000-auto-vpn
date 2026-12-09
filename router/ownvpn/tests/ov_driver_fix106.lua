-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-106: the Lua side of test_ov_fix106.py (stand -105, power cuts during transitions): the return plan without the route wait when the
-- hold confirms GL's VPN, the boot of an enable the power cut interrupted before GL was touched, the watch's first raise. Nothing is
-- executed: ctx:run is recorded (and answers the stubs of run_py there). One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix106.lua <dir of the module's lua files>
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
    r[i]=table.concat({s.kind or '',table.concat(s.argv or {},' '),s.wait or '',table.concat(s.ifaces or {},','),
      table.concat(s.any_of or {},','),s.late_default and 'late' or ''},'|')
  end
  return r
end
local op=case.op
if op=='plans' then
  out.plans={}
  for i,c in ipairs(case.cases) do
    local b,o=E.strip(c.b),E.strip(c.observed)
    local k=nil
    if c.keep~=NULL then k=E.strip(c.keep) end
    if c.untouched then out.plans[i]=lines(P.gl_untouched_steps(b,o,k))
    else out.plans[i]=lines(P.gl_restore_steps(b,o,c.interrupted,nil,k,nil)) end
  end
elseif op=='restore' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.root=case.root
  local clk=1000.0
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
    return 0,'',''
  end
  local keep=nil
  if case.keep~=NULL then keep=E.strip(case.keep) end
  app.hold_keep=function() return keep end
  local obs=E.strip(case.observed)
  app.kernel=function() return {observed=obs} end
  out.untouched=app:gl_untouched(E.read_json(case.conf..'/gl-backup.json'))
  out.code=app:restore(case.reason)
  out.hold=E.read_json(case.conf..'/gl-hold.json')~=nil
  out.mode=E.read_json(case.conf..'/mode.json').mode
elseif op=='lift' then  -- a12-106: the module's lift of the guard and its iptables fallback
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.ctx.run=function(_,argv)
    out.runs[#out.runs+1]=table.concat(argv,' ')
    if argv[1]=='sh' and argv[2]=='-c' then return case.ipt_rc,'','' end
    return 0,'',''
  end
  out.ok=app:guard_lift('t')
  local function ex(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
  out.guard=ex(case.ram..'/guard.json')
  out.mark=ex(case.ram..'/guard-ipt')
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
