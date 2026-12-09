-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-104: the Lua side of test_ov_fix104.py (stand -102, bridge on: the daemon crash loop «ov_exec: unsafe command argument» at the
-- handshake kick of a member that does not carry). The REAL executor (ov_exec Ctx:run) with os.execute recorded instead of run: nothing
-- is executed. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix104.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null
local out={said={},lines={}}
-- a JSON argv -> a Lua argv: null = a hole (nil), {"n": x} = the number x, {"b": x} = the boolean x, {"t": 1} = a table
local function argv_of(l)
  if type(l)~='table' then return l end
  local a={}
  for i,x in ipairs(l) do
    if x==NULL then a[i]=nil
    elseif type(x)=='table' and x.n~=nil then a[i]=x.n
    elseif type(x)=='table' and x.b~=nil then a[i]=x.b
    elseif type(x)=='table' then a[i]={}
    else a[i]=x end
  end
  return a
end
local function jnil(v) if v==nil then return NULL end;return v end
local execs={}
local real_execute=os.execute
local op=case.op
if op=='problem' then
  out.res={}
  for i,c in ipairs(case.argvs) do
    local pr=E.argv_problem(argv_of(c),case.secrets)
    out.res[i]=pr and {i=pr.i,kind=pr.kind,why=pr.why,at=jnil(pr.at),preview=pr.preview} or NULL
  end
elseif op=='kick' then
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  os.execute=function(line) execs[#execs+1]=line;return 0 end
  local ok,err=pcall(function() out.argv=app:wg_kick(case.model,case.tid,case.sid) or NULL end)
  os.execute=real_execute
  out.ok=ok
  out.err=ok and NULL or tostring(err)
  out.execs=#execs
  out.sh=execs[1] and string.find(execs[1],"exec 'sh' '-c' '( n=0; sleep 6;",1,true)~=nil or false
elseif op=='run' then
  local ctx=E.ctx(case.conf,case.ram,case.secrets or {},function(line) out.lines[#out.lines+1]=line end)
  os.execute=function(line) execs[#execs+1]=line;return 0 end
  local ok,rc,o,e=pcall(ctx.run,ctx,argv_of(case.argv))
  os.execute=real_execute
  out.ok=ok
  out.rc=ok and rc or NULL
  out.err=ok and e or tostring(rc)
  out.execs=#execs
elseif op=='gone' then  -- the GL OpenVPN processes after the hand-off (App:gl_ovpn_gone), the reads scripted
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  local clk=100.0
  app.ctx.clock=function() return clk end
  app.ctx.boot_id=function() return 'b1' end
  app.ctx.sleep=function(_,s) clk=clk+s end
  local n=0
  out.runs={}
  app.ctx.run=function(_,argv,stdin)
    if argv[1]=='sh' and argv[2]=='-s' and stdin==P.GL_OVPN_PIDS then
      if argv[3]=='kill' then out.runs[#out.runs+1]='kill';return 0,'','' end
      n=n+1
      out.runs[#out.runs+1]='read'
      local r=case.reads[math.min(n,#case.reads)]
      return r[1],r[2],''
    end
    out.runs[#out.runs+1]=table.concat(argv,' ')
    return 1,'',''
  end
  local glo=case.glo
  if glo==NULL then glo=nil end
  out.devs=app:gl_ovpn_gone(glo)
  out.waited=clk-100.0
  out.cool=E.read_json(case.ram..'/gl-ovpn-cool.json') or NULL
elseif op=='iostart' then  -- the real I/O start of an OpenVPN process: the leftover probe rule / table of the device go first
  local R=require('ov_ovrun')
  out.runs={}
  R.run=function(argv) out.runs[#out.runs+1]=table.concat(argv,' ');return true end
  R.Proc=function() return {start=function() out.runs[#out.runs+1]='proc start';return nil end} end
  local io_=R.RealIO({},nil,nil,'mgmt')
  local _,err=io_:start({servers={}},0,case.dev,'/nonexistent')
  out.err=err or NULL
elseif op=='shq' then  -- a raise past Ctx:run (the module's own helper paths): the message names the argument and the caller
  local ok,err=pcall(E.write_bytes,case.path,'x',false,case.mode)
  out.ok=ok
  out.err=ok and NULL or tostring(err)
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
