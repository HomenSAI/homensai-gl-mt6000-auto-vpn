-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-100: the Lua side of test_ov_fix100.py (the App level: the settle of the check «GL before = after», the handshake kick of a member
-- that does not carry, the test mark of the notices). One JSON case on stdin -> one JSON result on stdout; the stubs are those of run_py.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix100.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null

local NET="network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.ip4table='1001'\n"..
  "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\n"
local out={said={},lines={}}
local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
app.root=case.root
local clk,sleeps=1000.0,0
app.ctx.clock=function() return clk end
app.ctx.wall=function() return 1700000000.0+clk end
app.ctx.sleep=function(_,s)
  clk=clk+s
  sleeps=sleeps+1
  if case.flip_after==sleeps then app:set_mode('on') end
end
local snaps=case.snaps or {}
local si=0
local runs={}
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
app.ctx.run=function(_,argv,stdin)
  if argv[1]=='sh' and argv[2]=='-s' and stdin==P.GL_SNAP_READ then
    if si<#snaps then si=si+1 end
    return 0,snaps[si],''
  end
  local s=table.concat(argv,' ')
  if s=='uci -q show network' then return 0,NET,'' end
  if argv[1]=='ubus' and argv[2]=='call' and argv[#argv]=='status' then
    local n=string.match(argv[3],'([^.]+)$')
    return 0,contains(case.up,n) and '{"up": true}' or '{"up": false}',''
  end
  if argv[1]=='sh' and argv[2]=='-c' then runs[#runs+1]=argv;return 0,'','' end
  return 1,'',''
end
local function exists(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
local op=case.op
if op=='settle' then
  out.diff=app:gl_check(nil,'owner','hold-end',true)
  if case.end_mode and case.end_mode~=NULL then app:set_mode(case.end_mode) end
  out.sid=app:gl_settle_start() or NULL
  out.spawned=E.read_json(case.root..'/spawned-settle.json') or NULL
  out.rec=E.read_json(case.ram..'/gl-settle.json') or NULL
  local t0=clk
  local sid=case.sid
  if sid==nil then sid=out.sid~=NULL and out.sid or nil end
  out.code=app:cmd_gl_settle(sid)
  out.waited=clk-t0
  out.left=exists(case.ram..'/gl-settle.json')
elseif op=='kick' then
  out.argv={}
  for i,c in ipairs(case.calls) do out.argv[i]=app:wg_kick(case.model,c[1],c[2]) or NULL end
  out.runs=runs
elseif op=='notice' then
  out.kinds={}
  for i,c in ipairs(case.calls) do out.kinds[i]=app:notice(c[1],c[2]) or NULL end
  local data=E.read_json(case.ram..'/notices.json')
  out.items=type(data)=='table' and data.items or {}
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
