-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-98: the Lua side of test_ov_return98.py (the App level: the hold raises GL's VPN again, the return waits for netifd, the crash
-- evidence of one run, the family records aside, the snapshot check, the orphan block). One JSON case on stdin -> one JSON result on
-- stdout; the stubs are those of run_py there.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_return98.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null

local out={order={},said={}}
local said={}
local app=A.new(case.conf,case.ram,function(line) said[#said+1]=line end)
app.root=case.root
local t0=case.clock or 1000.0
local clk=t0
app.ctx.clock=function() return clk end
app.ctx.wall=function() return 1700000000.0+clk end
app.ctx.sleep=function(_,s) clk=clk+s end
local dumps=case.dumps or {}
local di=0
local function shq(s) return "'"..string.gsub(s,"'","'\\''").."'" end
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
app.ctx.run=function(_,argv,stdin)
  if argv[1]=='sh' and argv[2]=='-c' and argv[3]==P.RECORDS_STALE_SH then
    local q={}
    for i,a in ipairs(argv) do q[i]=shq(a) end
    local f=io.popen(table.concat(q,' '))
    local o=f:read('*a')
    f:close()
    out.order[#out.order+1]='stale'
    return 0,o,''
  end
  local s=table.concat(argv,' ')
  if s=='ubus -t 2 call network.interface dump' then
    out.order[#out.order+1]='dump'
    di=di+1
    local d=dumps[di]
    if d~=nil and d~=NULL then return 0,d,'' end
    return 4,'',''
  end
  if argv[1]=='sh' and argv[2]=='-s' and type(stdin)=='string' and string.sub(stdin,1,6)=='devs="' then
    out.order[#out.order+1]='raise '..string.match(stdin,'^[^\n]*')
    return 0,'raise=1 fail=0\n',''
  end
  if argv[1]=='sh' and argv[2]=='-s' and stdin==P.GL_SNAP_READ then return 0,case.snap,'' end
  if s=='uci -q show network' and case.net then return 0,case.net,'' end
  if argv[1]=='ubus' and argv[2]=='call' and argv[4]=='status' then
    local n=string.match(argv[3],'([^.]+)$')
    return 0,contains(case.up,n) and '{"up": true}' or '{"up": false}',''
  end
  return 1,'',''
end
local op=case.op
local function exists(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
local function put(p,text) local f=assert(io.open(p,'wb'));f:write(text);f:close() end
if op=='raise' then
  out.codes={}
  for i,t in ipairs(case.checks) do clk=t;out.codes[i]=app:hold_check('daemon') end
  out['raise']=E.read_json(case.ram..'/gl-hold-raise.json') or NULL
elseif op=='netwait' then
  out.ok=app:net_wait('boot-restoring')
  out.waited=clk-t0
elseif op=='starts' then
  put(case.ram..'/daemon.starts','900 950\n')
  app:set_mode(case.mode)
  out.left=exists(case.ram..'/daemon.starts')
  os.remove(case.ram..'/daemon.starts')
  app.lock=function() return false end
  app:cmd_daemon()
  out.stamped=exists(case.ram..'/daemon.starts')
elseif op=='stale' then
  out.moved=app:records_stale('return')
  local f=io.popen('ls -1 '..shq(case.conf..'/gl-neutral.stale'))
  local st={}
  for l in f:lines() do st[#st+1]=l end
  f:close()
  table.sort(st)
  out.stale=st
elseif op=='check' then
  out.diff=app:gl_check(nil,'owner','hold-end',case.deep)
elseif op=='race' then
  out.code=app:hold_check('daemon')
elseif op=='orphan' then
  out.view=app:hold_view() or NULL
  out.code=app:cmd_hold_release()
  out.mark=exists(case.conf..'/orphan-hold')
  out.view2=app:hold_view() or NULL
end
for _,line in ipairs(said) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
