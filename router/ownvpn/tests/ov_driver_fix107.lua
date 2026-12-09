-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-107: the Lua side of test_ov_fix107.py (stand -105 E4: the UBIFS overlay turned read-only after a power cut): the read-only flash
-- layer of ov_exec (the mount table, EROFS, the RAM shadow) and the App's degraded mode (VPN-OWN-388 once, VPN-OWN-389 for a return /
-- an enable, the idle daemon). Nothing is executed: ctx:run is recorded. One JSON case on stdin -> one JSON result on stdout.
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_fix107.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local case=json.decode(io.read('*a'))
local E=require('ov_exec')
local P=require('ov_plan')
local NULL=json.null
local out={said={},lines={}}
local function ex(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
local function rd(p) local f=io.open(p,'rb');if not f then return NULL end;local s=f:read('*a');f:close();return s end
-- a flash that refuses every write below case.conf (the read-only overlay): io.open for writing and os.rename / os.remove fail with EROFS
local function ro_conf(conf)
  local open0,rename0,remove0=io.open,os.rename,os.remove
  local function under(p) return type(p)=='string' and string.sub(p,1,#conf+1)==conf..'/' end
  io.open=function(p,m)
    if under(p) and m and string.find(m,'[wa]') then return nil,p..': Read-only file system',30 end
    return open0(p,m)
  end
  os.rename=function(a,b) if under(a) or under(b) then return nil,a..': Read-only file system',30 end;return rename0(a,b) end
  os.remove=function(a) if under(a) then return nil,a..': Read-only file system',30 end;return remove0(a) end
end
local op=case.op
if op=='texts' then
  out.hp_off,out.hp_on,out.full_lib,out.full_read=P.HP_OFF,P.HP_ON,P.FULL_LIB,P.FULL_READ
elseif op=='mounts' then
  out.got={}
  for i,t in ipairs(case.texts) do local v=E.mounts_ro(t);if v==nil then v=NULL end;out.got[i]=v end
  out.erofs={}
  for i,t in ipairs(case.errs) do out.erofs[i]=E.erofs(t) end
elseif op=='shadow' then  -- the shadow ops with the state on
  local R=E.FLASH_RO
  local hooks={}
  R.on,R.ram,R.hook=false,case.ram,function(why) hooks[#hooks+1]=why end
  local a,b=case.conf..'/a.json',case.conf..'/b.json'
  out.first=E.ro_enter('test');out.second=E.ro_enter('again')
  E.write_json(a,{x=1},true)
  out.flash_a=ex(a);out.shadow_a=ex(E.ro_path(a));out.read_a=E.read_json(a)
  out.ram_path=E.ro_path(case.ram..'/x.json')==nil
  out.repl=E.replace_durable(a,b);out.read_a2=E.read_json(a) or NULL;out.read_b=E.read_json(b)
  out.rm_b=E.remove_durable(b);out.read_b2=E.read_json(b) or NULL;out.rm_b2=E.remove_durable(b)
  out.flash_old=E.read_json(case.conf..'/old.json');out.rm_old=E.remove_durable(case.conf..'/old.json')
  out.old_after=E.read_json(case.conf..'/old.json') or NULL;out.old_flash=ex(case.conf..'/old.json')
  out.exists_old=E.ro_exists(case.conf..'/old.json')
  out.hooks=hooks
  E.write_json(case.conf..'/c.json',{c=3},true)
  out.ls=E.ro_listdir(case.conf)
  local rp=E.ro_read_path(case.conf..'/old.json')
  out.read_path_old=rp~=case.conf..'/old.json' and not ex(rp)
elseif op=='erofs' then  -- a flash write meets EROFS: the state on, the write in the shadow, no error
  local R=E.FLASH_RO
  local hooks={}
  R.on,R.ram,R.hook=false,case.ram,function(why) hooks[#hooks+1]=why end
  ro_conf(case.conf)
  local ok,err=pcall(E.write_json,case.conf..'/mode.json',{mode='restoring'},true)
  out.ok=ok;out.err=err and tostring(err) or NULL
  out.on=R.on;out.hooks=hooks;out.read=E.read_json(case.conf..'/mode.json')
  out.ram_ok=pcall(E.write_json,case.ram..'/r.json',{a=1},false)
  R.on,R.ram=false,nil
  local ok2,err2=pcall(E.write_json,case.conf..'/x.json',{a=1},true)  -- no RAM dir: raised as before
  out.no_ram_ok=ok2;out.no_ram_err=string.find(tostring(err2),'Read-only file system',1,true)~=nil
elseif op=='missing-dir' then  -- critic 107 MEDIUM-2: a flash write into a directory that cannot be created on a read-only flash
  E.MOUNTS=case.mounts
  local R=E.FLASH_RO
  local hooks={}
  R.on,R.ram,R.hook=false,case.ram,function(why) hooks[#hooks+1]=why end
  if case.popen then  -- `mkdir -p` answers with the errno text of a read-only filesystem
    local popen0=io.popen
    io.popen=function(cmd,m)
      if string.find(cmd,'mkdir -p',1,true) then
        local p=popen0("printf '%s' \"mkdir: can't create directory 'x': Read-only file system\"",m);return p
      end
      return popen0(cmd,m)
    end
  end
  local ok,err=pcall(E.write_json,case.path,{x=1},true)
  out.ok=ok;out.err=err and tostring(err) or NULL;out.on=R.on;out.hooks=hooks
  out.read=ok and E.read_json(case.path) or NULL
elseif op=='said' then  -- critic 107 LOW: ro_said like the py twin
  out.got={}
  for i,p in ipairs(case.paths) do out.got[i]=E.ro_said(p) end
elseif op=='ro-replace' then  -- critic 107 LOW: the shadow copy of a flash file is 0600
  local R=E.FLASH_RO
  R.on,R.ram,R.hook=true,case.ram,nil
  out.repl=E.replace_durable(case.conf..'/a.json',case.conf..'/b.json')
  local p=io.popen('stat -c %a '..E.ro_path(case.conf..'/b.json'))
  out.mode=p:read('*l');p:close()
elseif op=='netmode' then  -- critic 107 LOW: net_mode an object in both twins; never written as an empty table
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  local n=0;for _ in pairs(app.settings.net_mode) do n=n+1 end
  out.keys=n
  local f=io.open(case.conf..'/settings.json','wb');f:write(case.raw);f:close()
  out.code=app:cmd_setting('set:hold_gl','1')
  out.text=rd(case.conf..'/settings.json')
elseif op=='app' then
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local function mk() return A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end) end
  local app=mk()
  app.ctx.run=function() return 0,'','' end
  out.ro=app:flash_ro()
  out.view=app:flash_ro_view() or NULL
  local app2=mk()  -- a second process of the boot: silent (the RAM mark)
  out.ro2=app2:flash_ro()
  out.restore=app2:restore('watchdog')
  local c,start=app2:enable_check()
  out.enable,out.start=c,start
  out.enable0=app2:cmd_enable()
  out.mode=E.read_json(case.conf..'/mode.json').mode
  local n=E.read_json(case.ram..'/notices.json')
  out.kinds={}
  for _,it in ipairs(type(n)=='table' and n.items or {}) do out.kinds[#out.kinds+1]=it.kind..':'..tostring(it.reason) end
elseif op=='write' then  -- the App on a writable mount table, then a flash write meets EROFS
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  out.ro0=app:flash_ro()
  ro_conf(case.conf)
  app:set_mode('restoring')
  out.mode=app:mode()
  out.flash=rd(case.conf..'/mode.json')
  out.ro=app:flash_ro()
  app:set_mode('on')
  out.mode2=app:mode()
  out.mark=E.read_json(case.ram..'/flash-ro.json').why
elseif op=='release' then  -- critic M-1: the RAM-only end of an interrupted transition when GL's VPN answers
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local function mk(answer)
    local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
    local hold=P.gl_hold_cmd(case.devs,app.settings.probe_targets)
    app.ctx.run=function(_,argv)
      local s=table.concat(argv,' ')
      if s=='uci -q show network' then return 0,case.net,'' end
      if argv[1]=='sh' and argv[2]=='-c' and argv[3]==hold[3] then return 0,answer,'' end
      if argv[1]=='ls' and argv[2]=='-1' then return 0,'','' end
      return 0,'',''
    end
    return app
  end
  local app=mk('ready=- miss=wgclient2:down\n')
  out.w1=app:restore('watchdog');out.w2=app:restore('watchdog');out.mode1=app:mode()
  local app2=mk('ready=wgclient2 miss=\n')
  out.owner=app2:restore('owner');out.mode2=app2:mode()
  out.flash=json.decode(rd(case.conf..'/mode.json')).mode
elseif op=='taken' then  -- critic 107 HIGH-1: the RAM-only end never lifts the block while anything of GL is left taken
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.root=case.root
  local hold=P.gl_hold_cmd(case.devs,app.settings.probe_targets)
  app.ctx.run=function(_,argv)
    local s=table.concat(argv,' ')
    if s=='uci -q show network' then return 0,case.net,'' end
    if argv[1]=='sh' and argv[2]=='-c' and argv[3]==hold[3] then return 0,'ready=wgclient2 miss=\n','' end
    return 0,'',''
  end
  out.owner=app:restore('owner')
  out.idle=app:flash_ro_release('flash-ro-enabling') or NULL
  out.mode=app:mode()
elseif op=='owner-writes' then  -- Nano integ107 X1: the owner's saves on a read-only flash -> VPN-OWN-389, nothing changed
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  app.ctx.run=function() return 0,'','' end
  out.setting=app:cmd_setting('set:hold_gl','1')
  local e=app:cmd_edit({base=0,rid='rid-0001',ops={{op='move'}}})
  out.edit={done=e.done,code=e.code,why=e.why}
  local a,b=app:cmd_lane_put('video',0,'example.com\n');out.lane={a,b}
  a,b=app:cmd_lane_gl('video',0);out.lane_gl={a,b}
  out.refresh=app:cmd_import('refresh');out.replace=app:cmd_import('replace');out.import=app:cmd_import()
  out.confirm=app:cmd_mode('confirm',case.version)
  local r=json.decode(app:rpc('ownvpn',json.encode({action='set:hold_gl',version=1})))
  out.rpc={done=r.done,code=r.code,applies=r.applies}
elseif op=='shadow-app' then  -- critic M-3: a second process reads the shadow from its first line
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  E.write_json(app:p('settings.json'),{tick=7},true)
  E.remove_durable(app:p('gl-backup.json'))
  E.write_json(app:p(A.App.HOLD_FILE),{devs={}},true)
  E.write_json(app:p('mode.json'),{mode='restoring'},true)
  local app2=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  out.tick=app2.settings.tick;out.holding=app2:holding();out.copy=app2:gl_backup_any()
  E.remove_durable(app:p('mode.json'))
  out.mode=app2:mode()
elseif op=='idle' then
  E.MOUNTS=case.mounts
  local A=dofile(dir..'/ov_main.lua')
  local app=A.new(case.conf,case.ram,function(line) out.lines[#out.lines+1]=line end)
  local beats,sleeps=0,0
  app.heartbeat=function() beats=beats+1 end
  app.ctx.sleep=function(_,s) sleeps=sleeps+1;out.slept=s;if sleeps>=3 then error('stop-here',0) end end
  local ok,err=pcall(app.flash_ro_idle,app)
  out.err=err;out.beats=beats
  E.write_json(case.conf..'/mode.json',{mode='off'},true)  -- the shadow (the flash is read-only)
  app.ctx.sleep=function() error('never',0) end
  out.code=app:flash_ro_idle()
end
for _,line in ipairs(out.lines) do local w=string.match(line,'^(%S+)');if w then out.said[#out.said+1]=w end end
io.write(json.encode(out),'\n')
