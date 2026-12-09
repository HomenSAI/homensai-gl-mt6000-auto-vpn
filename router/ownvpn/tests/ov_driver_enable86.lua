-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-86: the Lua side of test_ov_enable86.py (the owner's enable waits for a busy gate). One JSON case on stdin -> one JSON result on
-- stdout; the stubs are those of run_py there (gate sequence, a clock moved only by sleep, the owner's cancel through a second App).
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_enable86.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local A=dofile(dir..'/ov_main.lua')
local E=require('ov_exec')
local codes=require('ov_codes')
local NULL=json.null
local function nn(v) if v==NULL then return nil end return v end
local function isdir(p) return os.execute("test -d '"..p.."'")==0 end

local out={said={},gates=0,sleeps=0,locked_in_sleep=0,applies={},cancel=NULL,seen={},beats={}}
if nn(case.worker_alive) then  -- a12-89 Nano n89fable X1: this process is a live `start` worker (see py run_py)
  local d=case.root..'/proc/'..string.format('%d',E.pid())
  os.execute("mkdir -p '"..d.."'")
  local f=assert(io.open(d..'/cmdline','wb'));f:write('lua5.1\0ov_main.lua\0start\0');f:close()
end
local clock={1000.0}
local function mk(said)
  local app=A.new(case.conf,case.ram,function(line) said[#said+1]=line end)
  app.root=case.root
  app.ctx.run=function() return 1,'','' end
  app.ctx.clock=function() return clock[1] end
  return app
end
local said={}
local app=mk(said)
local gates=case.gates
app.gate=function()
  local g=gates[math.min(out.gates+1,#gates)]
  out.gates=out.gates+1
  local r={}
  for i,x in ipairs(g.reasons) do r[i]=x end
  return {ok=g.ok,code=g.code,reasons=r}
end
app.ctx.sleep=function(_,s)
  out.sleeps=out.sleeps+1
  if isdir(case.ram..'/lock') then out.locked_in_sleep=out.locked_in_sleep+1 end
  local en=E.read_json(case.ram..'/enable.json')
  out.seen[#out.seen+1]=type(en)=='table' and en.code or NULL
  local op=E.read_json(case.ram..'/enable-op.json')
  out.beats[#out.beats+1]=type(op)=='table' and op.beat or NULL
  clock[1]=clock[1]+s
  if (nn(case.cancel_at) or 0)~=0 and out.sleeps==case.cancel_at then
    local other=mk({})
    if case.cancel_by=='restore' then
      local r=json.decode(other:rpc('ownvpn',json.encode({action='restore',version=0})))
      out.cancel={r.code,r.done}
    elseif case.cancel_by=='new-press' then
      assert(other:lock(1))
      out.cancel={other:enable_cancel('restore'),true}
      E.write_json(other:r('enable-op.json'),{id='op2',t=clock[1]},false)
      E.write_json(other:r('enable.json'),{code=codes.code('OWN-ENABLE-STARTED'),t=1},false)
      other:unlock()
    else
      assert(other:lock(1))
      out.cancel={other:cmd_mode('off'),true}
      other:unlock()
    end
  end
end
app.bring_up=function() return true end
app.dns_ensure=function() end
app.wan_mtu_read=function() end
app.boot_notes=function() end
app.gl_backup=function() return {schema=1,clients={{iface='wgclient1',auto='0'}},links={},up={}} end
app.daemon_start=function() return true,nil end
if nn(case.press_in_daemon) then  -- a12-89 F88-03: the lock goes, the daemon dies 60 s later, a second press meanwhile (see py run_py)
  app.daemon_start=function()
    app:unlock()
    local en=E.read_json(case.ram..'/enable.json')
    out.in_enable=type(en)=='table' and en.code or NULL
    clock[1]=clock[1]+60
    app:set_mode('off')
    local other=mk({})
    assert(other:lock(1))
    local c,x=other:enable_check()
    other:unlock()
    local op=E.read_json(case.ram..'/enable-op.json')
    out.press={c==nil and NULL or c,x,type(op)=='table' and op.id or NULL}
    return false,codes.code('OWN-DAEMON-DEAD')
  end
end
app.dns_stop=function() end
app.ovpn_down=function() end
E.apply=function(ctx,plan,target,prev,path,kind)
  out.applies[#out.applies+1]=kind
  return {phase='COMMITTED',code='VPN-OWN-016',waited={}}
end

if case.cmd=='enable_check' then
  local c,x=app:enable_check()
  out.code=c==nil and NULL or c
  out.extra=x
  local op=E.read_json(case.ram..'/enable-op.json')
  out.op=type(op)=='table' and op.id or NULL
else
  local a=nn(case.args) or {}
  assert(app:lock(1))  -- main() runs every command but status / daemon under the module lock
  out.code=app[case.cmd](app,a[1])
end
out.held=app.locked==true
app:unlock()
out.mode=app:mode()
local s={}
for _,line in ipairs(said) do local w=string.match(line,'^(%S+)');if w then s[#s+1]=w end end
out.said=s
io.write(json.encode(out),'\n')
