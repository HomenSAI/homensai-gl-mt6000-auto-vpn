-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-105: the Lua side of test_ov_fix105.py (stand -104, 29.11 night): the full-spec `ip rule del` of the module (Nano -104 HIGH) and the
-- daemon that removes its procd service when it ends with the mode off (G-07: the false «crash loop» after every return to GL). Nothing
-- is executed: ctx:run is recorded. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix105.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local P=require('ov_plan')
local PF=require('ov_ovprof')
local NULL=json.null
local out={said={},lines={},runs={}}
local op=case.op
local function joined(l) local r={};for i,a in ipairs(l) do r[i]=table.concat(a,' ') end;return r end
if op=='argv' then
  out.probe=joined(PF.probe_steps(case.dev).del)
  out.suppress=table.concat(P.suppress_rule_del(),' ')
  out.channels={}
  for i,c in ipairs(case.channels) do
    if c.mark==NULL then c.mark=nil end
    out.channels[i]=table.concat(P.channel_rule_del(c),' ')
  end
elseif op=='remove' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.ctx.run=function(_,argv) out.runs[#out.runs+1]=table.concat(argv,' ');return 0,'','' end
  for _,c in ipairs(case.model.channels) do if c.mark==NULL then c.mark=nil end end
  app:remove_ours(case.model)
elseif op=='retire' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.root=case.root
  app.daemon=case.daemon
  app.ctx.run=function(_,argv) out.runs[#out.runs+1]=table.concat(argv,' ');return 0,'','' end
  if case.busy then app.lock=function() return false end end
  out.code=app:daemon_retire() or NULL
  out.rec=E.read_json(case.root..'/daemon-retire.json') or NULL
  out.locked=io.open(case.ram..'/lock/pid','rb')~=nil
elseif op=='retire2' or op=='settle' then  -- a12-105 Nano X2: the busy lock at the retire / a daemon started during a transition
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.root=case.root
  app.daemon=true
  app.ctx.run=function(_,argv) out.runs[#out.runs+1]=table.concat(argv,' ');return 0,'','' end
  local clk=1000.0
  app.ctx.clock=function() return clk end
  out.sleeps=0
  app.ctx.sleep=function(_,s)
    clk=clk+s
    if s>=1 then
      out.sleeps=out.sleeps+1
      if case.flip_at and out.sleeps==case.flip_at then E.write_json(case.conf..'/mode.json',{mode=case.flip_to},false) end
    end
  end
  local real_lock=app.lock
  local busy=case.busy or 0
  app.lock=function(self,w)
    if busy<0 or busy>0 then busy=busy-1;clk=clk+(w or 0);return false end
    return real_lock(self,w)
  end
  if op=='retire2' then
    out.code=app:daemon_retire() or NULL
    out.rec=E.read_json(case.root..'/daemon-retire.json') or NULL
  else
    out.waited=app:daemon_settle()
  end
  out.hb=E.read_json(case.ram..'/heartbeat.json')~=nil
  out.elapsed=clk-1000.0
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
