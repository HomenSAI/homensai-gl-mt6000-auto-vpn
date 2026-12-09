-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-84 (GL's VPN off completely): the Lua side of the App-level tests of test_ov_glfull84.py - the healer watches GL's VPN family (also for
-- a copy of an older build), bounded inside the tick with a heartbeat (F84-01), backed off when a piece keeps failing (F84-04), says the kept
-- remote access / the unread fw4 hooks once (F84-03 / F84-08, VPN-OWN-282 / 283), the hand-off says what it took (VPN-OWN-280), the return
-- gives the records back (VPN-OWN-281) and checks «GL before == after» (VPN-OWN-158), the status shows the family (F84-06), the copy as the
-- module uses it, the plan functions. The commands are answered like the Python fake of the test.
-- One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_glfull84.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local P=require('ov_plan')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local calls={}
local tick={t=1000,k=1}  -- a12-93: the clock of the round; the family read takes read_s[k] s of it (see py)
local function starts(s,p) return type(s)=='string' and string.sub(s,1,#p)==p end
local function shq(s) return "'"..string.gsub(s,"'","'\\''").."'" end
local function run(_,args,stdin,_max,timeout)
  if args[1]=='ls' then  -- the real test directory (Python lists it with os.listdir)
    local p=io.popen('ls -1 '..shq(args[3])..' 2>/dev/null; echo "rc=$?"')
    local o=p:read('*a');p:close()
    local body,rc=string.match(o,'^(.-)rc=(%d+)%s*$')
    return tonumber(rc),body
  end
  if args[1]=='uci' and (args[3]=='get' or args[3]=='show') then return 1,'' end
  calls[#calls+1]={args,stdin,timeout or json.null}
  if args[1]=='sh' and args[2]=='-s' and stdin==P.FULL_READ then tick.t=tick.t+(case.read_s[tick.k] or 0);return 0,case.read end
  if args[1]=='sh' and args[2]=='-s' and starts(stdin,'items="hooks fwrule cron services"\nstrict=0') then return 0,case.summary end
  if args[1]=='sh' and args[2]=='-s' and stdin==P.full_on_text() then
    if case.give_left=='-' then
      for _,n in ipairs(P.FULL_RECORD_NAMES) do os.remove(case.root..P.GL_FULL_DIR..'/'..n) end
    end
    return 0,'left='..case.give_left..'\n'
  end
  if args[1]=='sh' and args[2]=='-s' and starts(stdin,'items="') and string.find(stdin,'\nstrict=1\n',1,true) then return case.fam_rc,'' end
  return 0,''
end

local lines={}
local app=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
app.root=case.root
app.daemon=true
app.heartbeat=function(_,ready) calls[#calls+1]={'BEAT',ready==true} end
app.ctx.clock=function() return 1000 end
app.ctx.run=run
local out={}
local b=strip(case.backup)
if case.op=='heal' or case.op=='watch' then
  out.rounds={}
  app.ctx.clock=function() return tick.t end
  for k=1,case.rounds do
    tick.t,tick.k=case.clocks[k],k
    local n0=#lines
    calls={}
    local drift
    if case.op=='heal' then drift=app:gl_heal() else drift=app:gl_watch() end
    local said={}
    for i=n0+1,#lines do said[#said+1]=lines[i] end
    local cmds={}
    for _,c in ipairs(calls) do
      if c[1]=='BEAT' then cmds[#cmds+1]=c
      elseif case.op=='heal' or (c[1][1]=='sh' and c[1][2]=='-s') then cmds[#cmds+1]={c[1],(c[2]==P.FULL_READ) and 'READ' or string.sub(c[2] or '',1,40),c[3]} end
    end
    out.rounds[k]={drift=drift,said=said,cmds=cmds}
  end
elseif case.op=='take' then
  app:gl_full_take('enable')
elseif case.op=='give' then
  app:restore_done(b.full and b or app:full(b),{phase='COMMITTED'},'owner')
elseif case.op=='full' then
  out.full={app:full(b,true).full or json.null,app:full(b).full or json.null}
elseif case.op=='status' then
  app:cmd_status()
  out.gl_takeover=json.decode(lines[#lines]).gl_takeover
  lines={}
elseif case.op=='pure' then  -- the plan functions on the case's inputs (see py test_the_plan_twins_answer_alike)
  local bf,fx=strip(case.b_full),strip(case.facts)
  out.texts={P.full_off_text(P.FULL_ITEMS,false),P.full_off_text({'cron'},true),P.full_on_text(),P.FULL_READ}
  out.drift=P.gl_drift(bf,fx)
  out.state=P.gl_take_state(bf,fx)
  out.diff=P.gl_diff(bf,fx)
  out.taken=P.gl_taken(bf)
  out.facts=P.full_facts(case.read)
  out.facts4=P.full_facts('N hooks\nK zerotier\nE\n')
  out.summary=P.full_summary(case.summary)
  out.summary4=P.full_summary('hooks=unread fwrule=0 cron=0 links=- stopped=- kept=- leftovers=0')
  out.left=P.full_left('left=ipt-fw,services')
  out.waits={}
  for _,i in ipairs(P.TAKE_ITEMS) do out.waits[#out.waits+1]=P.gl_heal_wait(2,60,nil,i) end
  local hc={}
  for _,i in ipairs(P.FULL_ITEMS) do local a,t=P.gl_heal_cmd(i,bf,{});hc[#hc+1]={a,t} end
  out.heal=hc
  out.batch=P.gl_heal_batch({'services','cron','hooks'})
  out.nft=P.nft_text({'ovw1'},{},nil,5358)
end
out.said=lines
local f=io.open(case.ram..'/gl-takeover.json','rb')
if f then out.takeover=json.decode(f:read('*a'));f:close() else out.takeover=json.null end
print(json.encode(out))
