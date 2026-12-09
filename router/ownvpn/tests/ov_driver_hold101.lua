-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-101: the Lua side of test_ov_hold101.py (the App level: the raise of GL's VPN during the hold never restarts a GL client that makes
-- progress; the end of the hold sends the kernel items of the check to the settle). One JSON case on stdin -> one JSON result on stdout;
-- the stubs are those of run_py there.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_hold101.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null

local NET="network.ovpnclient3=interface\nnetwork.ovpnclient3.proto='ovpnclient'\nnetwork.ovpnclient3.ip4table='1003'\n"..
  "network.wgclient1=interface\nnetwork.wgclient1.proto='wgclient'\nnetwork.wgclient1.ip4table='1001'\n"..
  "network.vpn_leak_block=rule\nnetwork.vpn_leak_block.priority='9910'\n"
local out={order={},lines={},said={},codes={}}
local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
app.root=case.root
local clk=0.0
app.ctx.clock=function() return clk end
app.ctx.wall=function() return 1700000000.0+clk end
app.ctx.sleep=function(_,s) clk=clk+s end
local ans=''
local function contains(l,v) for _,x in ipairs(l or {}) do if x==v then return true end end;return false end
app.ctx.run=function(_,argv,stdin)
  if argv[1]=='sh' and argv[2]=='-c' and string.find(argv[3] or '','ping -c 1 -W 1 -I',1,true) then
    out.order[#out.order+1]='check'
    return 0,ans..'\n',''
  end
  if argv[1]=='sh' and argv[2]=='-s' and type(stdin)=='string' and string.sub(stdin,1,6)=='devs="' then
    out.order[#out.order+1]=string.format('raise@%.2f %s',clk,string.match(stdin,'^[^\n]*'))
    return 0,'raise=1 fail=0\n',''
  end
  if argv[1]=='sh' and argv[2]=='-s' and stdin==P.GL_SNAP_READ then return 0,case.snap,'' end
  local s=table.concat(argv,' ')
  if s=='uci -q show network' then return 0,NET,'' end
  if argv[1]=='ubus' and argv[2]=='call' and argv[#argv]=='status' then
    local n=string.match(argv[3],'([^.]+)$')
    return 0,contains(case.up,n) and '{"up": true}' or '{"up": false}',''
  end
  return 1,'',''
end
for i,c in ipairs(case.checks) do
  clk,ans=c[1],c[2]
  out.codes[i]=app:hold_check('daemon')
end
out['raise']=E.read_json(case.ram..'/gl-hold-raise.json') or NULL
out.spawned=E.read_json(case.root..'/spawned-settle.json') or NULL
out.rec=E.read_json(case.ram..'/gl-settle.json') or NULL
out.mode=app:mode()
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
