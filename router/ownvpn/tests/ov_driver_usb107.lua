-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-107 usb: the Lua side of test_ov_usb107.py. One JSON case on stdin -> one JSON answer on stdout.
--   unit  {steps}: ov_usb shared steps (see py unit_py) -> [answer ...]
--   app   {conf, ram, mounts, host, roots, free, now, wall, setting, events_size, steps}: the App:usb_* functions on fake mounts
--         -> {answers, lines, state}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_usb107.lua <dir of the module's lua files>
local dir=arg[1]
package.path=dir..'/?.lua;'..package.path
local json=require('cjson')
local function strip(v)
  if v==json.null then return nil end
  if type(v)~='table' then return v end
  local o={}
  for k,x in pairs(v) do o[k]=strip(x) end
  return o
end
local case=strip(json.decode(io.read('*a')))
local function nul(v) if v==nil then return json.null end;return v end
local U=require('ov_usb')

if case.op=='unit' then
  local out={}
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='mounts' then r=U.mounts(s.text,s.roots)
    elseif s.op=='df' then r=nul(U.df_free(s.text))
    elseif s.op=='pick' then local p,why=U.pick(s.cands,s.frees,s.min);r={nul(p),nul(why)}
    elseif s.op=='host' then r=U.host_dir(s.name)
    elseif s.op=='safe' then r=U.safe_name(s.name)
    elseif s.op=='allowed' then r=U.allowed(s.name)
    elseif s.op=='decide' then r=U.decide(s.setting,s.picked,s.why,s.prev)
    elseif s.op=='fail' then r=U.fail_kind(s.name)
    elseif s.op=='errname' then r=U.err_name(s.num,s.msg)
    elseif s.op=='rotation' then r=U.rotation(s.name,s.keep)
    elseif s.op=='due' then r=U.flush_due(s.n,s.last,s.now,s.force)
    elseif s.op=='buf' then
      local b=U.new_buf()
      for _,l in ipairs(s.lines) do U.buf_add(b,l) end
      r={n=b.n,lost=b.lost,count=#b.lines,first=b.lines[1]}
    elseif s.op=='hist' then r=U.hist_line(s.rec,s.wall)
    elseif s.op=='view' then r=U.view(s.state,s.setting)
    elseif s.op=='setting' then r=U.setting(s.v)
    elseif s.op=='kmsg' then r=nul(U.kmsg_kind(s.line))
    elseif s.op=='parts' then r=U.parts(s.text)
    elseif s.op=='unmounted' then r=U.unmounted(s.names,s.text)
    elseif s.op=='foreign' then r=U.foreign(s.text)
    elseif s.op=='ident' then r=U.ident(s.c,s.total)
    elseif s.op=='dftotal' then r=nul(U.df_total(s.text))
    elseif s.op=='roles' then r=U.roles(s.cands,s.labels)
    elseif s.op=='disks' then r=U.disks(s.text,s.labels)
    elseif s.op=='prepcheck' then r=nul(U.prepare_check(s.name,s.word,s.ptext,s.mtext))
    elseif s.op=='prepplan' then local a,b=U.prepare_plan(s.name,s.size,s.have,s.mtext);r={nul(a),nul(b)}
    elseif s.op=='mbr' then
      local m=U.mbr(s.sectors,s.kit)
      if m then r=(string.gsub(m,'.',function(c) return string.format('%02x',string.byte(c)) end)) else r=json.null end
    elseif s.op=='statename' then r=U.state_name(s.t)
    elseif s.op=='statetrim' then r=U.state_trim(s.files,s.cap)
    elseif s.op=='sanitize' then r=U.sanitize(s.v)
    elseif s.op=='hits' then r=U.secret_hits(s.text)
    elseif s.op=='mirrortext' then local a,b=U.mirror_text(s.raw,json);r={a and json.decode(a) or json.null,b}
    elseif s.op=='histname' then r=U.mirror_hist_name(s.name,s.t)
    elseif s.op=='histtrim' then r=U.mirror_hist_trim(s.names,s.keep)
    elseif s.op=='mirrorok' then r=U.mirror_ok(s.name)
    elseif s.op=='recwhere' then local a,b=U.rec_where(s.t);r={a,b}
    elseif s.op=='rectrim' then r=U.rec_trim(s.files,s.cap)
    elseif s.op=='recok' then r={U.rec_ok(s.name),U.day_ok(s.name),U.rec_setting(s.v)}
    elseif s.op=='retry' then r=U.retry_after(s.n)  -- a12-109
    elseif s.op=='diskof' then r=nul(U.disk_of(s.dev))
    elseif s.op=='devgone' then r=nul(U.dev_gone(s.present,s.state))
    elseif s.op=='pwrfix' then r=U.pwr_fix(s.text)
    elseif s.op=='kgone' then r=U.kmsg_gone(s.line)
    elseif s.op=='wview' then r=U.watch_view(s.st)
    elseif s.op=='view109' then r=U.view(s.state,s.setting)
    elseif s.op=='kdev' then r=nul(U.kmsg_dev(s.line))  -- 30.11 (a12-110): the check of a dirty stick
    elseif s.op=='imake' then local a=s.a;r=U.ident_make(a[1],a[2],a[3],a[4],a[5],a[6])  -- 30.11 (a12-110): the stick identity
    elseif s.op=='isame' then r=U.ident_same(s.a,s.b)
    elseif s.op=='ishort' then r=nul(U.ident_short(s.x))
    elseif s.op=='itext' then r=nul(U.ident_text(s.x))
    elseif s.op=='sdecide' then r=U.stick_decide(s.k,s.i,s.w,s.p)
    elseif s.op=='sclean' then r=nul(U.stick_clean(s.x))
    elseif s.op=='uuids' then r=U.uuids(s.text)
    elseif s.op=='xdirty' then r=nul(U.exfat_dirty((string.gsub(s.hex or '','(%x%x)',function(h) return string.char(tonumber(h,16)) end))))
    elseif s.op=='fclean' then r=U.fsck_clean(s.x)
    elseif s.op=='frc' then r=nul(U.fsck_rc(s.text))
    elseif s.op=='kring' then r=U.kring_dirty(s.text)  -- critic -110 M-2
    elseif s.op=='mntrec' then r=nul(U.mnt_rec(s.text,s.dev,s.dir))  -- fix usbfsck
    elseif s.op=='mntat' then r=U.mounted_at(s.text,s.dev,s.dir)
    elseif s.op=='rplan' then r=U.remount_plan(s.dev,s.mnt)
    elseif s.op=='fkind' then r=U.fsck_kind(s.text)  -- 01.12
    elseif s.op=='mdplace' then local a,b=U.mountd_place(s.name,s.text);r={a,b}
    elseif s.op=='mdparts' then r=U.mountd_parts(s.name,s.root,s.disk)
    elseif s.op=='iview' then r=nul(U.ident_view(s.x))  -- coordinator (Nano): the page never gets a whole serial
    elseif s.op=='uview' then r=U.unk_view(s.x)
    elseif s.op=='dparts' then r=U.disk_parts(s.m,s.disk)  -- critic -110 M-1
    elseif s.op=='pprep' then r=U.prepared_same(s.p,s.i,s.disk)
    elseif s.op=='holdfor' then r=U.hold_for(s.n)  -- owner 01.12: the stick hold 5 -> 20 min, never longer
    end
    out[#out+1]=nul(r)
  end
  print(json.encode(out))
  return
end

local E=require('ov_exec')
local A=dofile(dir..'/ov_main.lua')
if case.op=='app' then
  -- critic H-1: the daemon d (RAM only) and the writer w (the stick) on the same files (see py app_py)
  local lines={}
  local d=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  local w=A.new(case.conf,case.ram,function() end)
  w.usb_writer=true
  for _,a in ipairs({d,w}) do
    a.ctx.clock=function() return case.now end
    a.ctx.wall=function() return case.wall end
  end
  -- matrix M-128: the Lua writer needs nixio; the test image has none - a shim on the same calls (lstat by `stat`, no-op fsync)
  local shim={fs={}}
  shim.fs.lstat=function(p)
    local h=io.popen("stat -c '%F|%d|%h|%s|%i' '"..p.."' 2>/dev/null");local s=h:read('*a');h:close()
    local ino=tonumber(string.match(s,'|(%d+)%s*$') or '')
    local st=U.stat_line(string.gsub(s,'|%d+%s*$',''))
    if not st then return nil end
    return {type=st.type,dev=st.dev,nlink=st.nlink,size=st.size,ino=ino}
  end
  -- a12-109: the real nixio reads a mode as the decimal digits of the octal mode (755) and raises on any other number (493 did on the
  -- stand -108); the shim checks the same way
  local function nxmode(m,name)
    if m==nil then return end
    local ok=type(m)=='number' and m==math.floor(m) and m>=0 and m<=7777
    local x=ok and m or 0
    for _=1,4 do if x%10>7 then ok=false end;x=math.floor(x/10) end
    if not ok then error("bad argument #"..name.." to '?' (supported values: [0-7]?[0-7][0-7][0-7], [-r][-w][-xsS][-r][-w][-xsS][-r][-w][-xtT])") end
  end
  shim.fs.mkdir=function(p,mode) nxmode(mode,'2');return os.execute("mkdir '"..p.."'") end
  shim.fs.dir=function(d)
    local h=io.popen("ls -1 '"..d.."' 2>/dev/null");local tt={}
    for l in h:lines() do tt[#tt+1]=l end
    h:close()
    local i=0
    return function() i=i+1;return tt[i] end
  end
  -- Nano integ108 X1: nixio.open (fopen mode or open_flags, O_EXCL refuses any existing name, a link too) + File:stat() of the opened file
  shim.open_flags=function(...) local o={};for _,f in ipairs({...}) do o[f]=true end;return o end
  shim.open=function(p,flags,mode)
    nxmode(mode,'3')
    if shim.eio and (shim.eio==true or string.sub(p,-#shim.eio)==shim.eio) and type(flags)=='table' and flags.creat then return nil,5,'Input/output error' end  -- a12-109 op eio
    local m
    if type(flags)=='table' then
      if flags.excl and shim.fs.lstat(p)~=nil then return nil,17,'File exists' end
      m=flags.append and 'ab' or 'wb'
    else m=(flags=='r') and 'rb' or 'ab' end
    local f,msg,num=io.open(p,m)
    if not f then return nil,num or 2,msg end
    local h=io.popen("stat -L -c '%d|%i' '"..p.."' 2>/dev/null");local s=h:read('*a');h:close()
    local dv,ino=string.match(s,'^(%d+)|(%d+)')
    return {write=function(_,d) local ok,e=f:write(d);if not ok then return nil,5,e end;return #d end,
            read=function(_,n) return f:read(n) end,stat=function() return {dev=tonumber(dv),ino=tonumber(ino)} end,
            sync=function() return true end,close=function() f:close() end}
  end
  shim.fs.realpath=function(p)  -- critic 108 H-2 / M-4: nixio.fs.realpath
    local h=io.popen("readlink -f '"..p.."' 2>/dev/null");local s=h:read('*l');h:close()
    return (s and s~='') and s or nil
  end
  A.App.usb_nixio=shim
  A.App.USB_MOUNTS=case.mounts
  A.App.USB_HOST=case.host
  A.App.USB_ROOTS=case.roots
  A.App.USB_PARTS=case.parts
  A.App.OPKG_CONTROL=case.pkg or '/nonexistent/homensai-auto-vpn.control'  -- a13-137 version record (owner 14.12): the test's control file
  if case.setting==nil then d.settings.usb_logs=1 else d.settings.usb_logs=case.setting end  -- the owner chose auto (see py)
  d.usb_spawn=function() return true end
  d.usb_writer_alive=function() return true end
  local free=case.free
  w.usb_free=function() return free end
  local total=case.total
  w.usb_total=function() return total end
  local timer={t=0,step=0,seq={}}
  w.usb_timer=function()
    if #timer.seq>0 then timer.t=timer.t+table.remove(timer.seq,1) else timer.t=timer.t+timer.step end
    return timer.t
  end
  local lab=case.labels or ''
  w.usb_labels=function() return lab end
  local tools=case.tools or {}
  w.usb_tools=function() return tools end
  local fk,spawned=case.fsck,{}  -- 30.11 (a12-110): the check of a dirty stick (see py)
  w.usb_fsck_tool=function() return fk end
  if case.fkind~='real' then w.usb_fsck_kind=function() return case.fkind or 'repair' end end  -- 01.12 (see py)
  w.usb_fsck_spawn=function(_,tool,dev)
    local f=io.open(case.mounts,'r');local t=f:read('*a');f:close()
    local mounted=false
    for line in string.gmatch(t..'\n','([^\n]*)\n') do if string.match(line,'^(%S+)')==dev then mounted=true end end
    spawned[#spawned+1]={tool,dev,mounted}
    f=io.open(case.ram..'/'..U.FSCK_PID,'w');f:write('1\n');f:close()
    return true
  end
  local runs,rcs={},case.rcs or {}
  local orig_run=w.ctx.run
  w.ctx.run=function(c,argv,stdin,mx,to)
    if argv[1]=='sh' or argv[1]=='tar' then return orig_run(c,argv,stdin,mx,to) end  -- a12-108 the kit: hs-crypt.sh and tar for real
    runs[#runs+1]={argv,stdin}
    if argv[1]=='umount' and not rcs.umount then  -- critic 108 M-4: an unmount that worked leaves /proc/mounts (see py)
      local f=io.open(case.mounts,'r');local t=f:read('*a');f:close()
      local kept={}
      for line in string.gmatch(t..'\n','([^\n]*)\n') do if string.match(line,'^%S+%s+(%S+)')~=argv[2] then kept[#kept+1]=line end end
      f=io.open(case.mounts,'w');f:write(table.concat(kept,'\n'));f:close()
    end
    if argv[1]=='mount' and not rcs.mount then  -- fix usbfsck: `mount` adds its line (see py)
      local fs,opts='auto','rw'
      for i,x in ipairs(argv) do if x=='-t' then fs=argv[i+1] elseif x=='-o' then opts=argv[i+1] end end
      local f=io.open(case.mounts,'r');local t=string.gsub(f:read('*a'),'\n+$','');f:close()
      f=io.open(case.mounts,'w');f:write(t..'\n'..argv[#argv-1]..' '..argv[#argv]..' '..fs..' '..opts..' 0 0\n');f:close()
    end
    if argv[1]=='block' and argv[2]=='mount' and case.blockmount and not rcs.block then  -- GL: anon_mount=0 = nothing (see py)
      local f=io.open(case.mounts,'r');local t=string.gsub(f:read('*a'),'\n+$','');f:close()
      f=io.open(case.mounts,'w');f:write(t..'\n'..case.blockmount..'\n');f:close()
    end
    if argv[1]=='sysupgrade' and argv[2]=='-b' then  -- the same fake archive as the py test (gzip of a fixed text, mtime 12345)
      os.execute("printf 'etc/config/network fake\\n' | gzip -n > '"..argv[3].."'")
    end
    local rc=rcs[argv[1]] or 0
    return rc,'',(rc~=0) and 'failed' or ''
  end
  w.ctx.sleep=function() end
  A.App.USB_DEVDIR=case.devdir or (case.ram..'/no-dev')  -- a12-110: never the real /dev of the test machine
  A.App.USB_KMSG=case.kmsg or (case.ram..'/no-kmsg')  -- critic -110 M-2: never the real /dev/kmsg of the test machine
  A.App.USB_SYSDIR=case.sysdir or (case.ram..'/no-sys')  -- a12-109: never the real /sys of the test machine
  A.App.USB_SWAPS=case.swaps or (case.ram..'/no-swaps')  -- critic 108 M-4
  if case.board then A.App.KIT_SRC=case.kitsrc;A.App.USB_BOARD=case.board;A.App.USB_GLVER=case.glver end
  if case.ipkdir then A.App.IPK_DIR=case.ipkdir;A.App.OPKG_CONTROL=case.control end
  if case.events_size then U.EVENTS_SIZE=case.events_size end
  if type(case.state_part)=='number' then U.STATE_PART=case.state_part end
  if type(case.state_keep)=='number' then U.STATE_KEEP=case.state_keep end
  local function round()
    if w.usb~=nil then w:usb_beat() end  -- the writer beats every second meanwhile (see py)
    d:usb_tick(case.now)
    local res=w:usb_writer_step(case.now)
    d:usb_tick(case.now)
    return res
  end
  local ans={}
  for _,s in ipairs(case.steps) do
    if s.now then case.now=s.now end
    local r
    if s.op=='tick' then round();r=d.usb and d.usb.target or json.null
    elseif s.op=='dtick' then d:usb_tick(case.now);r=d.usb and d.usb.target or json.null
    elseif s.op=='event' then for i=1,(s.n or 1) do d:event(s.line..' '..i) end;r=d.usb_buf.n
    elseif s.op=='hist' then d:usb_hist(s.rec,case.wall);r=d.usb_hbuf.n
    elseif s.op=='flush' then
      if w.usb~=nil then w:usb_beat() end
      local ok=d:usb_flush(case.now,s.force==true)
      local res=w:usb_writer_step(case.now)
      d:usb_tick(case.now)
      r=(ok and res) and true or false
    elseif s.op=='free' then free=s.free;r=true
    elseif s.op=='setting' then d.settings.usb_logs=s.v;r=true
    elseif s.op=='rm' then
      os.execute("rm -rf '"..s.path.."'")
      if s.mounts then local f=io.open(case.mounts,'w');f:write(s.mounts);f:close() end
      r=true
    elseif s.op=='nospace' then
      local orig=io.open
      io.open=function(p,m)
        if m=='ab' and string.find(p,s.under,1,true)==1 then return nil,p..': No space left on device',28 end
        return orig(p,m)
      end
      r=true
    elseif s.op=='mounts' then local f=io.open(case.mounts,'w');f:write(s.text);f:close();r=true
    elseif s.op=='flag' then r=true
    elseif s.op=='link' then
      local p=s.under..'/'..s.name
      os.execute("mkdir -p \"$(dirname '"..p.."')\" && rm -rf '"..p.."' && ln -s '"..s.to.."' '"..p.."'")
      r=true
    elseif s.op=='copy_bad' then
      d.usb_pend['mode.json']='x';d.usb_last=nil;d:usb_flush(case.now,true)
      w:usb_writer_step(case.now);d:usb_tick(case.now)
      r=true
    elseif s.op=='klog' then d:usb_klog(s.lines);r=d.usb_kinds
    elseif s.op=='timer' then timer.step=s.step;r=true
    elseif s.op=='timer_seq' then timer.seq={};for _,x in ipairs(s.seq) do timer.seq[#timer.seq+1]=x end;r=true
    elseif s.op=='total' then total=s.v;r=true
    elseif s.op=='partsf' then local f=io.open(case.parts,'w');f:write(s.text);f:close();r=true
    elseif s.op=='why' then r=(w.usb or {}).why or json.null
    elseif s.op=='labels' then lab=s.text;r=true
    elseif s.op=='nonixio' then A.App.usb_nixio=nil;r=true
    elseif s.op=='raise' then d.usb_mirror=function() error('boom') end;r=true
    elseif s.op=='spoolfill' then
      os.execute("mkdir -p '"..case.ram.."/usb-spool'")
      local f=io.open(case.ram..'/usb-spool/0000000000001-000001.json','w');f:write('{"pad":"'..string.rep('x',U.SPOOL_MAX+10)..'"}');f:close()
      r=true
    elseif s.op=='dview' then r=d:usb_view()
    elseif s.op=='keygen' then local c,k=d:usb_keygen(s.phrase);r={c,(k~=nil and string.find(k,'ENCRYPTED PRIVATE KEY',1,true)~=nil) or false}
    elseif s.op=='tamper' then local f=io.open(s.path,'ab');f:write(s.text);f:close();r=true
    elseif s.op=='reccheck' then local c,o=d:usb_recover_check();r={c,o[#o] or json.null}
    elseif s.op=='prepask' then r=d:usb_prepare_ask(s.name,s.word,s.size,s.disk)
    elseif s.op=='race_link' then  -- Nano integ108 X1: a link planted after the lstat check (the check is skipped here)
      local dev=A.App.usb_nixio.fs.lstat(s.dir).dev
      os.execute("ln -s '"..s.target.."' '"..s.dir.."/events.log'; ln -s '"..s.target2.."' '"..s.dir.."/probe.tmp'")
      local fd=io.open(s.dir..'/big.bin','wb');fd:write(string.rep('x',100));fd:close()
      w.usb_node=function() return nil end
      local ok1=pcall(w.usb_write_file,w,s.dir..'/events.log',dev,'ab','evil\n')
      local ok2=pcall(w.usb_write_file,w,s.dir..'/probe.tmp',dev,'wb','evil\n')
      local ok3,v3=pcall(w.kit_file,w,s.dir,dev,'events.log')
      w.usb_node=nil
      local v4=w:kit_file(s.dir,dev,'big.bin',10)
      r={ok1,ok2,ok3 and v3~=nil,v4==nil}
    elseif s.op=='writer_dead' then d.usb_writer_alive=function() return false end;r=true
    elseif s.op=='swaps' then local f=io.open(A.App.USB_SWAPS,'w');f:write(s.text);f:close();r=true
    elseif s.op=='kitbeats' then
      local n,orig=0,w.usb_beat
      w.usb_beat=function(self2) n=n+1;return orig(self2) end
      w.kit_t,w.kit_t1=nil,nil
      w:usb_kit(case.now)
      w.usb_beat=nil
      r=n
    elseif s.op=='keygen_ro' or s.op=='keygen_failpub' then
      local orig=E.write_bytes
      E.write_bytes=function(path,data,...)
        if s.op=='keygen_ro' and string.sub(path,-#U.AUTH_FILE)==U.AUTH_FILE then E.ro_enter('test') end
        if s.op=='keygen_failpub' and string.sub(path,-11)=='kit-pub.pem' then error('Input/output error',0) end
        return orig(path,data,...)
      end
      local c,k=d:usb_keygen(s.phrase)
      E.write_bytes=orig
      r={c,k~=nil}
    elseif s.op=='runs' then
      r={}
      for _,x in ipairs(runs) do r[#r+1]=x[1] end
      for _,x in ipairs(runs) do if x[2] then r[#r+1]=x[2] end end
    elseif s.op=='wstate' then local u=w.usb or {};r={target=u.target,why=u.why,dir=u.dir,kit=u.kit,disks=u.disks}
    elseif s.op=='publish' then r=d:core_publish(case.now)
    elseif s.op=='coreview' then r={nul(d:core_view()),d:core_logs()}
    elseif s.op=='flash_now' then r=d:usb_flash_now()
    elseif s.op=='wall' then case.wall=s.wall;r=true
    elseif s.op=='dset' then d.settings[s.key]=s.value;r=true
    elseif s.op=='statecap' then U.STATE_MAX=s.cap;r=true
    elseif s.op=='conf' then local f=io.open(case.conf..'/'..s.name,'wb');f:write(s.text);f:close();r=true
    elseif s.op=='view' then r=d:usb_view()
    elseif s.op=='setting_cmd' then r=d:cmd_setting(s.action,s.value)
    elseif s.op=='eio' then shim.eio=s.name or true;r=true  -- a12-109 (see py)
    elseif s.op=='eio_off' then shim.eio=nil;r=true
    elseif s.op=='sysrm' then os.remove(s.path);r=true
    elseif s.op=='sysln' then os.execute("ln -s '"..s.to.."' '"..s.path.."'");r=true
    elseif s.op=='syswrite' then local f=io.open(s.path,'w');f:write(s.text);f:close();r=true
    elseif s.op=='sysread' then local f=io.open(s.path,'r');r=string.match(f:read('*a'),'^%s*(.-)%s*$');f:close()
    elseif s.op=='exists' then local f=io.open(s.path,'r');r=f~=nil;if f then f:close() end
    elseif s.op=='stick' then  -- 30.11 (a12-110): the page's choice (see py)
      local tok=s.token
      if tok=='@' then tok=((d:usb_view() or {}).unk or {}).token end
      r=d:usb_stick_ask(s['do'],tok,s.pin)  -- a12-111: + the PIN
    elseif s.op=='prepmark' then w.usb_prepared=U.ident_make(s.serial,s.vendor,s.model,s.size,'','');w.usb_prepared.disk=s.disk;r=true  -- critic -110 M-1 (a)
    elseif s.op=='stickfile' then r=nul(U.stick_clean(E.read_json(case.conf..'/'..U.STICK_FILE)))
    elseif s.op=='fsckrc' then local f=io.open(case.ram..'/'..U.FSCK_RC,'w');f:write(s.text);f:close();r=true  -- 30.11 (a12-110)
    elseif s.op=='spawned' then r=spawned
    elseif s.op=='pstate' then local x=w.usb or {};r={target=x.target,dir=x.dir}  -- fix usbfsck (see py)
    elseif s.op=='fsckfile' then r=U.fsck_clean(E.read_json(case.ram..'/'..U.FSCK_FILE))
    elseif s.op=='bootsec' then
      os.execute("mkdir -p '"..A.App.USB_DEVDIR.."'")
      local f=io.open(A.App.USB_DEVDIR..'/'..s.name,'wb')
      f:write(string.rep('\0',3)..'EXFAT   '..string.rep('\0',95)..string.char(s.dirty and 2 or 0)..string.rep('\0',405));f:close()
      r=true
    elseif s.op=='mkdir' then os.execute("mkdir -p '"..s.path.."'");r=true
    elseif s.op=='guard' then
      local function touch() error('the daemon touched the stick') end
      d.usb_probe,d.usb_base,d.usb_watch=touch,touch,touch
      r=true
    -- a12-111 stick trust (see py)
    elseif s.op=='tgready' then d.STICK_TG=s.v;w.STICK_TG=s.v;r=true
    elseif s.op=='boot' then for _,a in ipairs({d,w}) do a.ctx.boot_id=function() return s.id end end;r=true
    elseif s.op=='ramw' then local f=io.open(case.ram..'/'..s.name,'w');f:write(s.text);f:close();r=true
    elseif s.op=='pinrpc' then r=require('ov_stick').set_pin(d,s.req)
    elseif s.op=='pinreset' then
      local x=E.read_json(case.ram..'/notices.json') or {}
      local rc=''
      for _,i in ipairs(x.items or {}) do if i.rc then rc=i.rc end end
      r=require('ov_stick').set_pin(d,{text='reset',token=string.lower(rc),name=s.new})
    elseif s.op=='trustrpc' then r=require('ov_stick').set_mode(d,s.mode,s.pin)
    elseif s.op=='ejectrpc' then r=require('ov_stick').eject_ask(d,s.pin)
    elseif s.op=='notices' then
      local x=E.read_json(case.ram..'/notices.json') or {}
      r={}
      local A4='[A-HJ-NP-Z2-9]'
      for _,i in ipairs(x.items or {}) do
        r[#r+1]={i.kind,nul(i.reason),nul(i.stick),type(i.rc)=='string' and string.match(i.rc,'^'..A4..A4..A4..A4..'%-'..A4..A4..A4..A4..'$')~=nil}
      end
    elseif s.op=='readjson' then r=nul(E.read_json(s.path))
    elseif s.op=='stickstatus' then r=require('ov_stick').status(d)
    elseif s.op=='size' then local f=io.open(s.path,'rb');if f then r=f:seek('end');f:close() else r=-1 end
    end
    ans[#ans+1]=nul(r)
  end
  local st=w.usb or {}
  print(json.encode({answers=ans,lines=lines,state={target=st.target,why=st.why,code=st.code,sub=st.sub}}))
  return
end
