-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-103: the Lua side of test_ov_fix103.py (the App level: cmd_boot's boot-all never waits for a lane handshake). One JSON case on
-- stdin -> one JSON result on stdout; the stubs are those of run_py there.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix103.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local NULL=json.null
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local function deep(v)
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=deep(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local A=dofile(dir..'/ov_main.lua')
local out={lines={},converge={},lanes_sync={},cold=0,seq={}}
local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
local function sorted(l) local o={};for i,x in ipairs(l or {}) do o[i]=x end;table.sort(o);return o end
app.mode=function() return 'on' end
app.mode_allowed=function() return {ok=true,bad=false} end
app.gate=function() return {ok=true,reasons={}} end
app.model=function() return deep(case.model) end
app.boot_notes=function() end
app.want=function(_,m,only) return {owned={},links={},peers={},routes={},rules={},lanes={},only=sorted(only)} end
app.killswitch_routes=function() return true end
app.kernel=function() return {observed={links={},nft_present=false}} end
app.guard_lift=function() return true end
app.wan_ready=function() return true end
app.wan_mtu_read=function() end
app.dns_ensure=function() end
app.lanes_sync=function(_,m,force)
  out.lanes_sync[#out.lanes_sync+1]=force==true
  out.seq[#out.seq+1]=force and 'fill:force' or 'fill:diff'  -- a12-108 laneboot (see test_ov_fix103.py)
end
app.leave_hs=function() return 10 end
app.enable_walk=function(_,m,r1) return m,r1 end
app.boot_cold=function() out.cold=out.cold+1 end
app.converge=function(_,m,desired,kind,fail_closed,async_devs,hs)
  out.converge[#out.converge+1]={kind,sorted(async_devs)}
  out.seq[#out.seq+1]=kind
  return {phase=(case.phase or {})[kind] or 'COMMITTED',waited={}}
end
if case.kind=='pickup' then  -- a12-103: the owner's return whose worker never ran (see run_pickup_py)
  local E=require('ov_exec')
  local C=require('ov_codes').code
  app.root=case.root
  app.ctx.clock=function() return case.now end
  app.restore=function(self,reason) return self:say(C('OWN-RESTORED'),{{'reason',reason}}) end
  if case.boom then app.restore=function() error('boom') end end
  app.off_settle=function() end
  if case.op~=nil then E.write_json(case.ram..'/restore-op.json',case.op,false) end
  out={lines=out.lines,said={}}
  out.pending=app:restore_pending()
  if case.pickup then
    if case.daemon then out.ret=app:daemon_pickup() else out.ret=app:restore_pickup() end
  end
  local rs=E.read_json(case.ram..'/restore.json')
  out.restore=type(rs)=='table' and rs.code or NULL
  local f=io.open(case.ram..'/restore-op.json','rb')
  out.op_left=f~=nil
  if f then f:close() end
  for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
elseif case.kind=='lanwatch' then  -- a12-103: the watch of GL's LAN clients after the return (see run_watch_py)
  local E=require('ov_exec')
  app.root=case.root
  app.ctx.clock=function() return case.now end
  app.ctx.wall=function() return 1795900000 end
  app.mode=function() return case.mode or 'off' end
  if case.secs~=nil then app.settings.gl_lan_watch=case.secs end
  out={lines=out.lines,said={},runs={}}
  app.ctx.run=function(_,argv,stdin)
    if argv[1]=='sh' and argv[2]=='-s' then out.runs[#out.runs+1]=stdin;return 0,'raise=1 fail=0','' end
    local names={}
    for d in pairs(case.gl or {}) do names[#names+1]=d end
    table.sort(names)
    for _,d in ipairs(names) do
      if string.find(argv[3],'for i in '..d..';',1,true) then
        local v=case.gl[d]
        if v=='up' then return 0,'ready='..d..' miss=','' end
        return 0,'ready=- miss='..d..':'..v,''
      end
    end
    return 0,'ready=- miss=',''
  end
  if case.raise_rec~=nil then E.write_json(case.ram..'/gl-hold-raise.json',case.raise_rec,false) end
  if case.watch~=nil then E.write_json(case.ram..'/gl-lan-watch.json',case.watch,false) end
  if case.op=='start' then out.ret=app:lan_watch_start(case.b,'hold-end')
  else out.ret=app:lan_watch_round(case.wid) end
  out.file=E.read_json(case.ram..'/gl-lan-watch.json') or NULL
  out.spawned=E.read_json(case.root..'/spawned-lanwatch.json') or NULL
  for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
elseif case.kind=='linger' then  -- a12-103: the session linger after a boot (see run_linger_py)
  local E=require('ov_exec')
  local O=require('ov_ovpn')
  app.ctx.clock=function() return case.now end
  app.ctx.boot_id=function() return case.boot end
  if case.live~=nil then E.write_json(case.conf..'/ovpn-live.json',case.live,false) end
  if case.ram_linger~=nil then E.write_json(case.ram..'/ovpn-linger.json',case.ram_linger,false) end
  out={lines=out.lines}
  out.linger=app:linger_boot() or NULL
  out.live=E.read_json(case.conf..'/ovpn-live.json') or NULL
  local t={st={}}
  app:ovlogins_in(t,case.now)
  out.st_linger=t.st.linger or NULL
  if case.spend then
    t.st=O.auth_failed(t.st,'h1',case.now,nil,nil)
    app:ovlogins_out(t,case.now)
  end
  out.ram=E.read_json(case.ram..'/ovpn-linger.json') or NULL
  out.wrote=app:ovlive_write({'10.8.0.1'})
  out.wrote_again=app:ovlive_write({'10.8.0.1'})
  out.live_after=E.read_json(case.conf..'/ovpn-live.json') or NULL
elseif case.kind=='bringup' then  -- a12-108 laneboot: the enable's bring_up (see test_ov_fix103.py)
  out.ret=app:bring_up(deep(case.model))
else
  out.ret=app:cmd_boot()
end
io.write(json.encode(out),'\n')
