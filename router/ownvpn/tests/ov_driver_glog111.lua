-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- a12-111 glog: the Lua side of test_ov_glog111.py. One JSON case on stdin -> one JSON answer on stdout.
--   crc      {strs}: [hex32(crc32(s)), hex32(crc_pure(s))] per string
--   unit     {steps}: ov_glog shared steps (see py unit_py) -> [answer ...]
--   append   {ram, n, tag, boot}: an App appends n E records to the RAM journal (the parallel test)
--   app      {conf, ram, boot, now, wall, settings, stick?, steps}: App:glog_* (see py app_py) -> {answers, notes}
-- usage: OV_MAIN_LIB=1 lua5.1 ov_driver_glog111.lua <dir of the module's lua files>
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
local GL=require('ov_glog')

if case.op=='crc' then
  local out={}
  for i,s in ipairs(case.strs) do out[i]={GL.hex32(GL.crc32(s)),GL.hex32(GL.crc_pure(s))} end
  print(json.encode(out))
  return
end

local function recs_of(lst)
  local out={}
  for i,r in ipairs(lst or {}) do out[i]=r end
  return out
end

if case.op=='unit' then
  local out={}
  local b=nil
  for _,s in ipairs(case.steps) do
    local r
    if s.op=='record' then r=GL.record(s.mono,s.wall,s.boot,s.pid,s.n,s.t,s.p)
    elseif s.op=='parse' then r=nul(GL.parse(s.line))
    elseif s.op=='scan' then
      local x=GL.scan(s.text);r={recs=x.recs,bad=x.bad,torn=x.torn,['end']=x['end']}
      if #x.recs==0 then r.recs={} end
    elseif s.op=='scans' then
      r={}
      for i,t in ipairs(s.texts) do local x=GL.scan(t);r[i]={#x.recs,x.bad,x.torn,x['end']} end
    elseif s.op=='parses' then
      r={}
      for i,t in ipairs(s.lines) do r[i]=GL.parse(t)~=nil end
    elseif s.op=='complete' then r=GL.complete(s.text)
    elseif s.op=='segs' then r={GL.seg_name(s.i),GL.seg_ok(s.name),nul(GL.seg_num(s.name)),GL.next_seg(s.names or {}),GL.trim(s.segs or {},s.cap,s.keep)}
    elseif s.op=='enc' then r=GL.enc(s.x)
    elseif s.op=='state' then local st=GL.state(s.core,s.ctl,s.hosts,s.q);r={GL.enc(st),GL.state_key(st)}
    elseif s.op=='due' then r=nul(GL.state_due(s.last_key,s.last_t,s.key,s.now))
    elseif s.op=='bucket' then b=GL.bucket(s.now);r=true
    elseif s.op=='plan' then
      r={nul(GL.flash_plan(b,s.now,s.pend,s.mode,s.last))}
      if s.spend and s.spend>0 then GL.flash_spent(b,s.spend) end
      r[2]=nul(GL.saver(b));r[3]=math.floor(b.tok*1000+0.5)/1000;r[4]=b.hb
    elseif s.op=='merge' then
      local m=GL.merge(s.lists)
      r={}
      for i,x in ipairs(m) do r[i]=GL.enc(x) end
    elseif s.op=='at' then
      local a=GL.at(GL.merge(s.lists),s.t)
      r={state=a.state~=nil and GL.enc(a.state) or json.null,s_wall=nul(a.s_wall),events=a.events,boot=nul(a.boot)}
      if #a.events==0 then r.events={} end
    elseif s.op=='setting' then r={GL.setting(s.v,GL.FLASH_MB),GL.setting(s.v,GL.USB_MB),GL.flash_mode(s.v),GL.on(s.v)}
    elseif s.op=='ends' then r={nul(GL.first_wall(s.text)),nul(GL.last_wall(s.text))}
    elseif s.op=='ageold' then r=GL.age_old(s.last,s.now,s.keep)
    elseif s.op=='agetrim' then r=GL.age_trim(s.lasts,s.now,s.keep)
    elseif s.op=='rsetting' then r={GL.setting(s.v,GL.FLASH_HOURS),GL.setting(s.v,GL.NOSTICK_HOURS),GL.setting(s.v,GL.USB_DAYS)}
    end
    out[#out+1]=nul(r)
  end
  print(json.encode(out))
  return
end

local E=require('ov_exec')
local U=require('ov_usb')
local A=dofile(dir..'/ov_main.lua')
local function mk(lines)
  local a=A.new(case.conf,case.ram,function(l) lines[#lines+1]=l end)
  a.ctx.clock=function() return case.now end
  a.ctx.wall=function() return case.wall end
  a.ctx.boot_id=function() return case.boot end
  a.ctx.sleep=function() end
  a.clock_synced=function() return case.synced~=false end
  for k,v in pairs(case.settings or {}) do a.settings[k]=v end
  return a
end

if case.op=='append' then
  local a=mk({})
  for i=1,case.n do a:glog_put('E',string.format('VPN-OWN-012 tag=%s i=%d',case.tag,i)) end
  print(json.encode({ok=true}))
  return
end

if case.op=='app' then
  if case.stick then
    -- the stick: the shim of ov_driver_usb107.lua (lstat by `stat`, no-op fsync) - the Lua writer needs nixio
    local shim={fs={}}
    shim.fs.lstat=function(p)
      local h=io.popen("stat -c '%F|%d|%h|%s|%i' '"..p.."' 2>/dev/null");local s=h:read('*a');h:close()
      local ino=tonumber(string.match(s,'|(%d+)%s*$') or '')
      local st=U.stat_line(string.gsub(s,'|%d+%s*$',''))
      if not st then return nil end
      return {type=st.type,dev=st.dev,nlink=st.nlink,size=st.size,ino=ino}
    end
    shim.fs.mkdir=function(p) return os.execute("mkdir '"..p.."'") end
    shim.fs.dir=function(d)
      local h=io.popen("ls -1 '"..d.."' 2>/dev/null");local tt={}
      for l in h:lines() do tt[#tt+1]=l end
      h:close()
      local i=0
      return function() i=i+1;return tt[i] end
    end
    shim.open_flags=function(...) local o={};for _,f in ipairs({...}) do o[f]=true end;return o end
    shim.open=function(p,flags)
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
    A.App.usb_nixio=shim
  end
  local lines={}
  local a=mk(lines)
  a.usb_writer=true
  if case.stick then
    local dv=A.App.usb_nixio.fs.lstat(case.stick).dev
    a.usb={target='usb',dir=case.stick,sub='HomenSAI/test',dev='/dev/sdz1',fs='exfat'}
    a.usb_take=1
    a.usb_dev_test=dv
  end
  local ans={}
  for _,s in ipairs(case.steps) do
    if s.now then case.now=s.now end
    if s.wall then case.wall=s.wall end
    local r
    if s.op=='say' then r=a:say(s.code,s.fields or {})
    elseif s.op=='put' then r=a:glog_put(s.t,s.p)
    elseif s.op=='state' then
      if s.ctl then E.write_json(a:r('ctl.json'),s.ctl,false) end
      r=nul(a:glog_state(s.core,case.now))
    elseif s.op=='wstart' then a:glog_wstart(case.now);r=a.gw.seg
    elseif s.op=='wstep' then r=nul(a:glog_wstep(case.now,s.force==true))
    elseif s.op=='wnew' then a=mk(lines);a.usb_writer=true;r=true
    elseif s.op=='usb' then r=a:glog_usb_step(case.now)
    elseif s.op=='usbnew' then a.gu=nil;a.usb_take=(a.usb_take or 0)+(s.take or 0);r=true
    elseif s.op=='notes' then a:glog_notes_take();r=true
    elseif s.op=='set' then a.settings[s.k]=s.v;r=true
    elseif s.op=='tick' then r=a:glog_tick(case.now)
    elseif s.op=='read' then
      local recs,info=a:glog_read(s.dirs)
      local x={}
      for i,rr in ipairs(recs) do x[i]={rr.t,rr.p,rr.mono,rr.wall,rr.boot} end
      if #x==0 then x={} end
      r={recs=x,bad=info.bad,torn=info.torn}
    elseif s.op=='at' then
      local recs=a:glog_read(s.dirs)
      local at=GL.at(recs,s.t)
      r={state=at.state~=nil and GL.enc(at.state) or json.null,n=#at.events}
    elseif s.op=='view' then r=a:glog_view()
    elseif s.op=='parse_t' then r=A.App.glog_parse_t(s.s)
    elseif s.op=='pick' then r=a:glog_pick(s.names,s.dir,s.t,s.tail)
    elseif s.op=='ftrim' then a:glog_flash_trim(a:glog_cfg());r={a.gw.keep_h,nul(a.gw.oldest)}
    elseif s.op=='usbjson' then E.write_json(a:r('usb.json'),s.x,false);r=true
    end
    ans[#ans+1]=nul(r)
  end
  print(json.encode({answers=ans,lines=lines}))
  return
end
