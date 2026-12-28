-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, a12-107 usb: LOGS ON A USB STICK (pure). Python twin: py/ov_usb.py (the reference: read its header - the setting
-- usb_logs 0 off / 1 auto / 2 stick only, the targets usb / internal / ram, what may go to the stick and what never does, the layout
-- <mount>/HomenSAI/<hostname>/, the flush cadence, the fallback on any write error). Shared cases: tests/test_ov_usb107.py +
-- tests/ov_driver_usb107.lua.
--   M.mounts(text,roots) M.df_free(text) M.pick(cands,frees,min_mb) M.host_dir(name) M.safe_name(name) M.allowed(name)
--   M.decide(setting,picked,why,prev) M.fail_kind(errname) M.rotation(name,keep) M.flush_due(nbytes,last,now,force) M.buf_add(buf,line)
--   M.view(state,setting) M.hist_line(rec,wall) M.setting(v)
local M={}
M.ROOTS={'/tmp/mountd/','/mnt/','/media/','/tmp/run/mountd/'}
M.FS_OK={'vfat','exfat','ext2','ext3','ext4','ntfs','ntfs3','fuseblk'}
M.TOP='HomenSAI'  -- owner 29.11 14:05 (see py)
M.LEGACY_TOP='homensai'
M.MIN_FREE=20
M.MIN_TAKE=40  -- M-094 (see py)
M.LABELS={'HSDATA','HSLOGS','HSKIT'}
M.HOLD_STEPS={300,1200}  -- 5 -> 20 min, never longer (owner 01.12, see py)
M.INTERNAL_GAP=3600
M.ABSENT_REMIND=6*3600
M.REMIND_GAP=86400
M.GOOD_AFTER=600
M.EVENTS='events.log'
M.EVENTS_SIZE=8*1024*1024  -- a12-111 stick week (see py)
M.EVENTS_KEEP=5
M.HIST='transitions-history.jsonl'
M.HIST_SIZE=512*1024
M.HIST_KEEP=1000
M.COPIES={'trans-log.json','transitions.json','diag-ctl.json'}
M.PROBE='probe.tmp'
M.FLUSH_GAP=30
M.FLUSH_BYTES=32*1024
M.MIN_GAP=5
M.BUF_MAX=256*1024
M.DETECT_EVERY=300
M.MOUNTS_EVERY=15
M.COPY_EVERY=60
M.DIAG_EVERY=3600
M.GONE={'ENOENT','ENODEV','ENXIO','EIO','EROFS','ENOTDIR','EACCES','EPERM','ESTALE','EBADF'}
M.FULL={'ENOSPC','EDQUOT','EFBIG'}
M.DEFAULT=0  -- owner 29.11 13:58: off until the owner chooses the stick (see py)
M.KEPT={'target','why','sub','free_mb','fs','code','lost','take','errs','disks','kit','kitgen','rec','unk'}  -- a12-110: + unk  -- <ram>/usb.json (see py)
M.KEEP_WHY={slow=true,held=true,write=true,hung=true}  -- a13-157, a13-158 (see py)
M.SPOOL_MAX=1024*1024
M.REST_TRIES=3  -- a13-157 (see py)
M.WRITER_STALE=30
M.NOTE_CODES={}
for n=396,409 do M.NOTE_CODES[string.format('VPN-OWN-%03d',n)]=true end
for _,c in ipairs({'VPN-OWN-436','VPN-OWN-437','VPN-OWN-461','VPN-OWN-462','VPN-OWN-426','VPN-OWN-427','VPN-OWN-442','VPN-OWN-429'}) do M.NOTE_CODES[c]=true end  -- a12-108 prepare
for n=492,494 do M.NOTE_CODES[string.format('VPN-OWN-%03d',n)]=true end  -- a12-109: the watchdog (see py)
M.NOTE_CODES['VPN-OWN-431']=true  -- 30.11 (a12-110): the check of a dirty stick (see py)
M.NOTE_CODES['VPN-OWN-413']=true  -- 30.11 (a12-110): the stick identity (see py)
M.NOTE_CODES['VPN-OWN-414']=true
for _,c in ipairs({'VPN-OWN-620','VPN-OWN-621','VPN-OWN-622','VPN-OWN-630','VPN-OWN-631'}) do M.NOTE_CODES[c]=true end  -- a12-111 stick trust (see py)
M.NOTE_CODES['VPN-OWN-714']=true  -- a13-137 (owner 14.12): the version record on the stick (see py)
local function set(t) local o={};for _,k in ipairs(t) do o[k]=true end;return o end
local FSSET,FULLSET=set(M.FS_OK),set(M.FULL)
M.VERSION='version.json'  -- a13-137 (owner 14.12): see py VERSION / VERSIONS / version_step
M.VERSIONS='versions.jsonl'
M.VERSIONS_SIZE=64*1024
local ALLOW=set({M.EVENTS,M.HIST,M.HIST..'.1','trans-log.json','transitions.json','diag-ctl.json',M.VERSION,M.VERSIONS,M.VERSIONS..'.1'})
for i=1,M.EVENTS_KEEP-1 do ALLOW[M.EVENTS..'.'..i]=true end
M.ALLOW=ALLOW

local function int(v) return type(v)=='number' and v==math.floor(v) end

function M.setting(v)
  if int(v) and (v==0 or v==1 or v==2) then return v end
  return M.DEFAULT
end

local function unescape(s) return (string.gsub(s,'\\([0-7][0-7][0-7])',function(o) return string.char(tonumber(o,8)) end)) end
local function starts(s,p) return string.sub(s,1,#p)==p end
local function dev_ok(d) return string.match(d,'^/dev/sd%l+%d*$')~=nil end

function M.mounts(text,roots)
  roots=roots or M.ROOTS
  local out,seen={},{}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p>=4 then
      local dev,d,fs=p[1],unescape(p[2]),p[3]
      local ro=false
      for o in string.gmatch(p[4],'[^,]+') do if o=='ro' then ro=true end end
      local under=false
      for _,r in ipairs(roots) do if starts(d,r) and #d>#r then under=true end end
      local dots=false
      for seg in string.gmatch(d,'[^/]+') do if seg=='..' then dots=true end end
      if dev_ok(dev) and FSSET[fs] and not seen[dev] and under and not dots then
        seen[dev]=true
        out[#out+1]={dev=dev,dir=d,fs=fs,ro=ro}
      end
    end
  end
  table.sort(out,function(a,b) return a.dir<b.dir end)
  return out
end

function M.signature(cands)
  local o={}
  for _,c in ipairs(cands or {}) do o[#o+1]=c.dev..' '..c.dir..' '..(c.ro and 'ro' or 'rw') end
  return table.concat(o,'|')
end

function M.df_free(text)
  local lines={}
  for l in string.gmatch((text or '')..'\n','([^\n]*)\n') do if string.match(l,'%S') then lines[#lines+1]=l end end
  if #lines<2 then return nil end
  local p={}
  for w in string.gmatch(lines[#lines],'%S+') do p[#p+1]=w end
  for i=#p,2,-1 do
    if string.sub(p[i],-1)=='%' and string.match(p[i-1],'^%d+$') then return math.floor(tonumber(p[i-1])/1024) end
  end
  return nil
end

function M.pick(cands,frees,min_mb,cur,marked,labels)  -- see py pick (M-094 hysteresis, M-012 sticky / ours / single)
  local take=min_mb or M.MIN_TAKE
  frees=frees or {}
  if #(cands or {})==0 then return nil,'none' end
  local rw,known,ok={},{},{}
  for _,c in ipairs(cands) do if not c.ro then rw[#rw+1]=c end end
  if #rw==0 then return nil,'ro' end
  for _,c in ipairs(rw) do if int(frees[c.dir]) then known[#known+1]=c end end
  if #known==0 then return nil,'unknown' end
  for _,c in ipairs(known) do if frees[c.dir]>=((c.dir==cur) and M.MIN_FREE or take) then ok[#ok+1]=c end end
  if #ok==0 then return nil,'small' end
  labels=type(labels)=='table' and labels or {}
  local mk={}
  for _,d in ipairs(marked or {}) do mk[d]=true end
  local rank={}
  for i,l in ipairs(M.LABELS) do rank[l]=i end
  local best=nil
  for _,c in ipairs(ok) do if c.dir==cur then best=c end end
  if best==nil then
    local ours={}
    for _,c in ipairs(ok) do if mk[c.dir] or rank[labels[c.dev]] then ours[#ours+1]=c end end
    if #ours>0 then
      table.sort(ours,function(x,y)
        local rx,ry=rank[labels[x.dev]] or #M.LABELS+1,rank[labels[y.dev]] or #M.LABELS+1
        if rx~=ry then return rx<ry end
        return x.dir<y.dir
      end)
      best=ours[1]
    elseif #ok==1 then best=ok[1]
    else return nil,'many' end
  end
  return {dev=best.dev,dir=best.dir,fs=best.fs,ro=best.ro,free=frees[best.dir]},nil
end

function M.host_dir(name)
  local s=type(name)=='string' and string.match(name,'^%s*(.-)%s*$') or ''
  s=string.sub((string.gsub(s,'[^%w_%-]','_')),1,32)
  if string.match(s,'[^_]')==nil then return 'router' end
  return s
end

function M.safe_name(name)
  return type(name)=='string' and #name>0 and #name<=64 and string.match(name,'^[%w_][%w_.%-]*$')~=nil and string.sub(name,-1)~='.'
end

local function ver_ok(v) return type(v)=='string' and #v>=1 and #v<=40 and string.match(v,'^[%w%._%+~%-]+$')~=nil end
function M.version_step(cur,ver,t)  -- see py version_step (the same bytes)
  if not ver_ok(ver) then return nil end
  local prev=type(cur)=='string' and string.match(cur,'"version"%s*:%s*"([%w%._%+~%-]+)"') or nil
  if prev~=nil and not ver_ok(prev) then prev=nil end
  if prev==ver then return nil end
  t=math.floor(t)
  return {prev=prev,json=string.format('{"version": "%s", "since": %.0f}\n',ver,t),  -- %.0f: no int32 limit (Lua 5.1 on the router)
    line=string.format('{"t": %.0f, "version": "%s", "prev": %s}\n',t,ver,prev==nil and 'null' or ('"'..prev..'"'))}
end
function M.allowed(name) return (ALLOW[name]==true or (M.KIT_ALLOW and M.KIT_ALLOW[name]==true) or (type(name)=='string' and string.match(name,'^state%-%d%d%d%d%d%d%d%d%-%d%d%.jsonl$')~=nil)) and M.safe_name(name) end  -- a12-108: + the state files

function M.decide(sett,picked,why,prev)
  prev=type(prev)=='table' and prev or {}
  local s=M.setting(sett)
  if s==0 then return {target='internal',why='off'} end
  if picked~=nil then
    local new=prev.target~='usb' or prev.dir~=picked.dir
    return {target='usb',say=new and 'OWN-USB-USED' or nil}
  end
  local target=(s==2) and 'ram' or 'internal'
  local say=nil
  if prev.target=='usb' then if why~='held' then say=M.WHY_CODE[why] or 'OWN-USB-LOST' end
  elseif M.WHY_CODE[why] and why~=prev.why then say=M.WHY_CODE[why]
  elseif s==2 and prev.target~='ram' and (why=='none' or why=='unknown' or why==nil) then say='OWN-USB-MISSING' end
  return {target=target,say=say,why=why}
end

M.ERRNO={[1]='EPERM',[2]='ENOENT',[5]='EIO',[6]='ENXIO',[9]='EBADF',[13]='EACCES',[19]='ENODEV',[20]='ENOTDIR',[27]='EFBIG',
  [28]='ENOSPC',[30]='EROFS',[116]='ESTALE',[122]='EDQUOT'}
function M.err_name(num,msg)
  if type(num)=='number' and M.ERRNO[num] then return M.ERRNO[num] end
  local m=type(msg)=='string' and msg or ''
  for _,x in ipairs({{'No space','ENOSPC'},{'Read-only','EROFS'},{'No such file','ENOENT'},{'Permission','EACCES'},
      {'No such device','ENODEV'},{'Quota','EDQUOT'},{'too large','EFBIG'}}) do
    if string.find(m,x[1],1,true) then return x[2] end
  end
  return 'EIO'
end
function M.fail_kind(errname) if FULLSET[errname] then return 'full' end;return 'gone' end

function M.rotation(name,keep)
  if not int(keep) or keep<2 then return {remove=name,renames={}} end
  local ren={}
  for i=keep-1,2,-1 do ren[#ren+1]={name..'.'..(i-1),name..'.'..i} end
  ren[#ren+1]={name,name..'.1'}
  return {remove=name..'.'..(keep-1),renames=ren}
end

function M.flush_due(nbytes,last,now,force)
  if not nbytes or nbytes<=0 then return false end
  if last~=nil and now-last>=0 and now-last<M.MIN_GAP then return false end
  return force==true or nbytes>=M.FLUSH_BYTES or last==nil or now-last>=M.FLUSH_GAP or now<last
end

function M.new_buf() return {lines={},n=0,lost=0} end

function M.buf_add(buf,line)
  if type(line)~='string' or line=='' then return buf end
  buf.lines[#buf.lines+1]=line
  buf.n=buf.n+#line
  while buf.n>M.BUF_MAX and #buf.lines>1 do
    local x=table.remove(buf.lines,1)
    buf.n=buf.n-#x
    buf.lost=buf.lost+1
  end
  return buf
end

local function idstr(v) return string.sub((string.gsub(v,'[^%w_.:%-]','_')),1,64) end

function M.hist_line(rec,wall)
  local r={}
  for k,v in pairs(rec or {}) do
    if type(k)=='string' and k~='w' and (type(v)=='string' or int(v)) then r[k]=v end
  end
  r.w=(type(wall)=='number' and wall>0) and math.floor(wall) or 0
  local ks={}
  for k in pairs(r) do ks[#ks+1]=k end
  table.sort(ks)
  local parts={}
  for _,k in ipairs(ks) do
    local v=r[k]
    parts[#parts+1]='"'..idstr(k)..'":'..(type(v)=='string' and ('"'..idstr(v)..'"') or string.format('%d',v))
  end
  return '{'..table.concat(parts,',')..'}\n'
end

function M.view(state,sett)
  local st=type(state)=='table' and state or {}
  local t=st.target
  if t~='usb' and t~='internal' and t~='ram' then t='internal' end
  local out={setting=M.setting(sett),target=t}
  for _,k in ipairs({'free_mb','sub','fs','why','code','lost','errs'}) do
    local v=st[k]
    if type(v)=='string' or int(v) then out[(k=='sub') and 'dir' or k]=v end
  end
  if type(st.disks)=='table' then out.disks=st.disks end  -- a12-108 (see py)
  if type(st.kit)=='string' then out.kit=st.kit end
  if type(st.kitgen)=='number' then out.kitgen=st.kitgen end
  local unk=st.unk  -- 30.11 (a12-110): the unknown stick waiting for the owner's choice (see py)
  if type(unk)=='table' and type(unk.token)=='string' and type(unk.new)=='table' then
    out.unk=M.unk_view(unk)  -- coordinator (Nano, critic -110): never a whole serial / the identity key (see py unk_view)
  end
  if type(st.rec)=='table' and int(st.rec.mb) and int(st.rec.since) then out.rec={mb=st.rec.mb,since=st.rec.since} end  -- a12-108 (e)
  if t=='usb' then for k,v in pairs(M.watch_view(st)) do out[k]=v end end  -- a12-109: the watchdog (see py)
  if t~='usb' then out.free_mb=nil;out.dir=nil;out.fs=nil;out.rec=nil end
  return out
end

-- a12-107 usb, the real failure modes (see py; sources: the internal design notes)
M.PROBE_SLOW=10.0  -- a13-158 (see py)
M.FLUSH_SLOW=25.0
M.STATE_PART=256*1024
M.STATE_KEEP=1500
M.BAD_HOLD=1200
M.KMSG_GAP=3600
M.KMSG={{'power',{'over-current','device descriptor read','unable to enumerate usb device','device not accepting address',
  'cannot enable. maybe the usb cable is bad'},false},
  {'ioerr',{'buffer i/o error on dev','i/o error, dev','critical medium error','medium error','unrecovered read error'},true},
  {'fserr',{'remounting filesystem read-only','filesystem has been set read-only','ext4-fs error','fat-fs (sd','exfat-fs (sd'},true},
  {'dirty',{'volume was not properly unmounted','mounting fs with errors','mounting unchecked fs','dirty bit is set','was not properly unmounted'},true}}
M.KMSG_CODE={power='OWN-USB-POWER',ioerr='OWN-USB-IO',fserr='OWN-USB-FSERR',dirty='OWN-USB-FSERR'}
M.LEAVE={ioerr=true}  -- critic L-3: a USB reset (a modem too) only makes the next look check the stick
local function has_disk(line)
  -- \bsd[a-z]+[0-9]*\b of the py twin
  local s=1
  while true do
    local a,b=string.find(line,'sd%l+%d*',s)
    if not a then return false end
    local pre=a>1 and string.sub(line,a-1,a-1) or ''
    local post=string.sub(line,b+1,b+1)
    if not string.match(pre,'[%w_]') and not string.match(post,'[%w_]') then return true end
    s=a+1
  end
end
function M.kmsg_kind(line)
  if type(line)~='string' or line=='' then return nil end
  local low=string.lower(line)
  for _,k in ipairs(M.KMSG) do
    local hit=false
    for _,n in ipairs(k[2]) do if string.find(low,n,1,true) then hit=true end end
    if hit and (not k[3] or has_disk(line)) then
      local skip=k[1]=='fserr' and (string.find(low,'fat-fs (sd',1,true) or string.find(low,'exfat-fs (sd',1,true))
        and not string.find(low,'error',1,true) and not string.find(low,'read-only',1,true)
      if not skip then return k[1] end
    end
  end
  return nil
end
function M.parts(text)
  local out={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p==4 and string.match(p[1],'^%d+$') and string.match(p[4],'^sd%l+%d*$') then out[#out+1]=p[4] end
  end
  return out
end
local function mounted(text)
  local out={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local d=string.match(line,'^/dev/(sd%l+%d*)%s+%S+%s+%S+')
    if d then out[d]=true end
  end
  return out
end
function M.unmounted(names,text)
  local m=mounted(text)
  local out={}
  for _,n in ipairs(names or {}) do
    local skip=false
    if string.match(n,'^sd%l+$') then
      for _,x in ipairs(names) do if x~=n and string.sub(x,1,#n)==n then skip=true end end
    end
    if not skip and not m[n] then out[#out+1]=n end
  end
  table.sort(out)
  return out
end
function M.foreign(text)
  local out={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local d,fs=string.match(line,'^(/dev/sd%l+%d*)%s+%S+%s+(%S+)')
    if d and not FSSET[fs] then out[#out+1]={dev=d,fs=fs} end
  end
  table.sort(out,function(a,b) return a.dev<b.dev end)
  return out
end
function M.ident(c,total)
  return tostring(c.dev)..' '..tostring(c.fs)..' '..((type(total)=='number' and total==math.floor(total)) and string.format('%d',total) or '?')
end
function M.df_total(text)
  local lines={}
  for l in string.gmatch((text or '')..'\n','([^\n]*)\n') do if string.match(l,'%S') then lines[#lines+1]=l end end
  if #lines<2 then return nil end
  local p={}
  for w in string.gmatch(lines[#lines],'%S+') do p[#p+1]=w end
  for i=#p,4,-1 do
    if string.sub(p[i],-1)=='%' and string.match(p[i-3],'^%d+$') then return math.floor(tonumber(p[i-3])/1024) end
  end
  return nil
end
M.WHY_CODE={small='OWN-USB-FULL',write='OWN-USB-LOST',ro='OWN-USB-READONLY',fs='OWN-USB-UNSUPPORTED',unmounted='OWN-USB-UNSUPPORTED',slow='OWN-USB-SLOW',unsafe='OWN-USB-UNSUPPORTED',many='OWN-USB-UNSUPPORTED',tool='OWN-USB-UNSUPPORTED'}

-- critic C-1 / H-1 (see py)
function M.path_ok(p)
  if type(p)~='string' or #p<2 or #p>200 or not string.match(p,'^/[%w_%./%-]+$') then return false end
  if string.find(p,'//',1,true) or string.sub(p,-1)=='/' then return false end
  for seg in string.gmatch(p,'[^/]+') do if seg=='..' then return false end end
  return true
end
function M.check_node(st,dev,want)
  if st==nil then return 'absent' end
  if st.type=='lnk' then return 'link' end
  if st.type~=want then return 'type' end
  if dev==nil or st.dev~=dev then return 'dev' end
  if want=='reg' and st.nlink~=1 then return 'nlink' end
  return 'ok'
end
function M.stat_line(text)
  local f,d,h,s=string.match((text or ''),'^%s*([^|]+)|%s*(%d+)%s*|%s*(%d+)%s*|%s*(%d+)%s*$')
  if not f then return nil end
  f=string.match(f,'^%s*(.-)%s*$')
  local t=(f=='directory') and 'dir' or (string.sub(f,1,7)=='regular') and 'reg' or (f=='symbolic link') and 'lnk' or 'other'
  return {type=t,dev=tonumber(d),nlink=tonumber(h),size=tonumber(s)}
end
function M.batch_name(now,seq)
  local ms=(type(now)=='number' and now>=0) and math.floor(now*1000) or 0
  return string.format('%013d-%06d.json',ms%10^13,seq%10^6)
end
function M.batch_ok(name) return type(name)=='string' and string.match(name,'^%d%d%d%d%d%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%.json$')~=nil end

-- the failure matrix (see py)
function M.labels(text)
  local out={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local d=string.match(line,'^(/dev/sd%l+%d*):')
    local l=string.match(line,'LABEL="([%w_%.%-]+)"')
    if d and l and #l<=32 then out[d]=l end
  end
  return out
end
function M.hold_for(n)
  if not int(n) or n<1 then n=1 end
  return M.HOLD_STEPS[math.min(n,#M.HOLD_STEPS)]
end
function M.slow_rule(flags)
  local n,k=0,#(flags or {})
  for i=math.max(1,k-2),k do if flags[i] then n=n+1 end end
  return n>=2
end
function M.tmp_name(name) return name..'.tmp' end
function M.replugged(prev,now)
  local p,out={},{}
  for _,k in ipairs(prev or {}) do p[k]=true end
  for _,k in ipairs(now or {}) do if not p[k] then out[#out+1]=k end end
  table.sort(out)
  return out
end

-- a12-108: the ONE published state of the daemon (see py)
M.CORE='core.json'
M.CORE_VERSION=1
M.CORE_STALE=10
M.STATE_MAX=1536*1024*1024  -- a12-111 stick week (see py)
M.STATE_FREE=512
function M.rec_cap(total,free_mb)  -- see py rec_cap
  if type(free_mb)=='number' and free_mb==math.floor(free_mb) and free_mb>=0 and type(total)=='number' then
    return math.min(M.STATE_MAX,math.max(0,total+(free_mb-M.STATE_FREE)*1048576))
  end
  return M.STATE_MAX
end
local function state_ok(n) return type(n)=='string' and string.match(n,'^state%-%d%d%d%d%d%d%d%d%-%d%d%.jsonl$')~=nil end
M.state_ok=state_ok
function M.state_name(t)
  t=(type(t)=='number' and t>0) and math.floor(t) or 0
  return os.date('!state-%Y%m%d-%H.jsonl',t)
end
function M.state_trim(files,cap)
  cap=cap or M.STATE_MAX
  local fs={}
  for _,f in ipairs(files or {}) do if type(f)=='table' and state_ok(f[1]) then fs[#fs+1]=f end end
  table.sort(fs,function(a,b) return a[1]<b[1] end)
  local total=0
  for _,f in ipairs(fs) do total=total+f[2] end
  local out={}
  for _,f in ipairs(fs) do
    if total<=cap then break end
    out[#out+1]=f[1]
    total=total-f[2]
  end
  return out
end

-- a12-108: the TWO-PARTITION stick (see py)
M.KIT_LABEL,M.DATA_LABEL='HSKIT','HSDATA'
M.WORDS={['ERASE']=true,['СТЕРЕТЬ']=true}
M.PREP_MIN=3*1024
M.PREP_STALE=900
M.PREP_FRESH=90  -- critic 108 H-2 (see py)
M.TOOLS_DIRS={'/usr/sbin','/sbin','/usr/bin','/bin'}
function M.roles(cands,labels)
  labels=type(labels)=='table' and labels or {}
  local out={}
  for _,c in ipairs(cands or {}) do
    local lb=labels[c.dev]
    if lb==M.DATA_LABEL and out.data==nil then out.data=c elseif lb==M.KIT_LABEL and out.kit==nil then out.kit=c end
  end
  return out
end
function M.disks(ptext,labels)
  labels=type(labels)=='table' and labels or {}
  local sizes,order={},{}
  for line in string.gmatch((ptext or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p==4 and string.match(p[1],'^%d+$') and string.match(p[3],'^%d+$') and string.match(p[4],'^sd%l+%d*$') then
      sizes[p[4]]=math.floor(tonumber(p[3])/1024);order[#order+1]=p[4]
    end
  end
  local out={}
  for _,n in ipairs(order) do
    if string.match(n,'^sd%l+$') then
      local ps,lb={},{}
      for _,x in ipairs(order) do
        if x~=n and string.sub(x,1,#n)==n and string.match(string.sub(x,#n+1),'^%d+$') then
          ps[#ps+1]=x
          if labels['/dev/'..x] then lb[#lb+1]=labels['/dev/'..x] end
        end
      end
      out[#out+1]={name=n,size_mb=sizes[n],parts=ps,labels=lb}
    end
  end
  return out
end
function M.prepare_check(name,word,ptext,mtext)
  if not M.WORDS[word] then return 'word' end
  if type(name)~='string' or not string.match(name,'^sd%l+$') then return 'dev' end
  local d=nil
  for _,x in ipairs(M.disks(ptext)) do if x.name==name then d=x end end
  if not d then return 'dev' end
  for line in string.gmatch((mtext or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p>=3 and string.sub(p[1],1,#('/dev/'..name))=='/dev/'..name and (p[2]=='/' or p[2]=='/overlay' or p[2]=='/rom' or p[3]=='swap') then
      return 'system'
    end
  end
  if d.size_mb<M.PREP_MIN then return 'small' end
  return nil
end
function M.prepare_fresh(t,now)  -- critic 108 H-2 (see py)
  return type(t)=='number' and type(now)=='number' and math.abs(now-t)<=M.PREP_FRESH
end
function M.disk_id(vendor,model,serial)  -- critic 108 H-2 (see py)
  local out={}
  for _,v in ipairs({vendor or false,model or false,serial or false}) do
    local t=(type(v)=='string') and string.gsub(v,'[^%w%._%-]',' ') or ''
    t=string.gsub(string.gsub(t,'%s+',' '),'^%s*(.-)%s*$','%1')
    if t~='' then out[#out+1]=t end
  end
  return string.sub(table.concat(out,' '),1,80)
end
local function dev_of(name,p) return type(name)=='string' and string.sub(p,1,#('/dev/'..name))=='/dev/'..name and string.match(string.sub(p,#('/dev/'..name)+1),'^%d*$')~=nil end
function M.prepare_guard(name,real,swaps)  -- critic 108 M-4 (see py)
  if type(real)~='string' or not string.find(real,'/usb',1,true) then return 'bus' end
  local first=true
  for line in string.gmatch((swaps or '')..'\n','([^\n]*)\n') do
    if not first then
      local p=string.match(line,'^(%S+)')
      if p and dev_of(name,p) then return 'swap' end
    end
    first=false
  end
  return nil
end
function M.still_mounted(name,mtext)  -- critic 108 M-4 (see py)
  local seen,out={},{}
  for line in string.gmatch((mtext or '')..'\n','([^\n]*)\n') do
    local a,b=string.match(line,'^(%S+)%s+(%S+)')
    if a and b and dev_of(name,a) and not seen[a] then seen[a]=true;out[#out+1]=a end
  end
  table.sort(out)
  return out
end
M.MBR_MAX=2^32-1
M.DISK_SIG=0x48534149
local function le32(n)
  local o={}
  for i=1,4 do o[i]=string.char(n%256);n=math.floor(n/256) end
  return table.concat(o)
end
function M.mbr(size_sectors,kit_mb)  -- see py mbr
  if type(size_sectors)~='number' or size_sectors~=math.floor(size_sectors) or size_sectors>M.MBR_MAX then return nil end
  local s1,n1=2048,kit_mb*2048
  local s2=s1+n1
  local n2=math.floor((size_sectors-s2)/2048)*2048
  if n2<2048 then return nil end
  local function entry(ptype,start,count)
    return string.char(0,0xfe,0xff,0xff,ptype,0xfe,0xff,0xff)..le32(start)..le32(count)
  end
  return string.rep('\0',440)..le32(M.DISK_SIG)..'\0\0'..entry(0x07,s1,n1)..entry(0x83,s2,n2)..string.rep('\0',32)..'\85\170'
end
function M.prepare_plan(name,size_mb,have,mtext)  -- see py prepare_plan (no sfdisk / fdisk on GL 4.x)
  local h={}
  for _,x in ipairs(have or {}) do h[x]=true end
  if not h['mkfs.exfat'] or not h['mkfs.ext4'] then return nil,'tool' end
  local kit=(size_mb>=32*1024) and 4096 or 2048
  local dev='/dev/'..name
  local steps={}
  for line in string.gmatch((mtext or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p>=2 and string.sub(p[1],1,#dev)==dev and string.match(string.sub(p[1],#dev+1),'^%d*$') then steps[#steps+1]={{'umount',p[2]}} end
  end
  steps[#steps+1]={{'@mbr',name,string.format('%d',kit)}}
  steps[#steps+1]={{'@reread',name}}
  steps[#steps+1]={{'mkfs.exfat','-n',M.KIT_LABEL,dev..'1'}}
  steps[#steps+1]={{'mkfs.ext4','-F','-q','-L',M.DATA_LABEL,dev..'2'}}
  steps[#steps+1]={{'block','mount'}}
  local r,dk=M.mountd_place(name,mtext)
  steps[#steps+1]={{'@mountd',name,r,dk}}  -- fix usbfsck: GL (anon_mount=0): `block mount` mounts nothing (see py)
  return steps,nil
end

-- a12-108: the RECOVERY KIT (see py)
M.KIT_EVERY=3600
M.KIT_SECOND=600
M.KIT_OLD=7*86400
M.KIT_ALLOW={['hs-recover.sh']=true,['hs-crypt.sh']=true,['README-RECOVERY.txt']=true,['KIT.json']=true,['hs-recover.sha256']=true,
  ['hs-recover.sha256.sig']=true,['MANIFEST.txt']=true,['MANIFEST.json']=true,['MANIFEST.sha256']=true,['key.pem']=true,['pub.pem']=true,
  ['package.ipk']=true,['firmware.tar']=true,['cfg.tgz.hse']=true,['cfg-prev.tgz.hse']=true,['module.tgz.hse']=true,['MANIFEST.mac']=true}
-- a12-108 X4 (owner 29.11 «фраза владельца»): the manifest MACed with k_auth of the owner's phrase (see py AUTH_FILE)
M.AUTH_FILE='kit-auth.key'
M.MAC_FILE='MANIFEST.mac'
function M.auth_parse(text)  -- see py auth_parse
  if type(text)~='string' then return nil end
  local m={}
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local k,v=string.match(line,'^%s*(%a+) (%S+)%s*$')
    if k=='salt' or k=='key' then m[k]=v end
  end
  local s,k=m.salt or '',m.key or ''
  if #s==16 and not string.find(s,'[^0-9a-f]') and #k==64 and not string.find(k,'[^0-9a-f]') then return m end
  return nil
end
function M.auth_text(salt,key) return 'salt '..salt..'\nkey '..key..'\n' end
function M.kauth_out(out)  -- see py kauth_out
  local s,k=string.match(out or '','^%s*(%S+) (%S+)%s*$')
  if s and M.auth_parse(M.auth_text(s,k)) then return s,k end
  return nil
end
M.KIT_PARTS={'package.ipk','cfg.tgz.hse','module.tgz.hse','key.pem'}  -- critic 108 C-1: never firmware.tar from the stick (see py)
M.PASS_MIN=16
M.PKG_NAME='homensai-auto-vpn'
function M.kit_missing(names)
  local h,out={},{}
  for _,n in ipairs(names or {}) do h[n]=true end
  for _,n in ipairs(M.KIT_PARTS) do if not h[n] then out[#out+1]=n end end
  return out
end
function M.tgz_digest_input(data)
  if type(data)=='string' and #data>=10 and string.sub(data,1,2)=='\31\139' then return string.sub(data,1,4)..'\0\0\0\0'..string.sub(data,9) end
  return data or ''
end
function M.steady(core)
  return type(core)=='table' and (core.mode=='on' or core.mode=='off') and (type(core.trans)~='table' or next(core.trans)==nil)
end
function M.ipk_name(version)
  if type(version)=='string' and #version<=64 and string.match(version,'^[%w%.%+~%-]+$') then return M.PKG_NAME..'_'..version..'_all.ipk' end
  return nil
end
function M.control_version(text)
  return string.match('\n'..(text or ''),'\nVersion:%s*(%S+)')
end
function M.manifest_text(gen,meta,files)
  local out={string.format('gen %d',gen)}
  for _,k in ipairs({'model','gl','pkg','t'}) do out[#out+1]=k..' '..((meta[k]~=nil) and tostring(meta[k]) or '-') end
  for _,k in ipairs({'cfg','mod','pkgv','auth','pubh'}) do if meta[k] then out[#out+1]=k..' '..tostring(meta[k]) end end  -- a12-108 X4: + auth; critic 108 H-1: + pubh
  local ns={}
  for n in pairs(files) do ns[#ns+1]=n end
  table.sort(ns)
  for _,n in ipairs(ns) do out[#out+1]=string.format('file %s %d %s',files[n][1],files[n][2],n) end
  return table.concat(out,'\n')..'\n'
end
function M.manifest_parse(text)
  if type(text)~='string' then return nil end
  local m={files={}}
  for line in string.gmatch(text..'\n','([^\n]*)\n') do
    local g=string.match(line,'^gen (%d+)$')
    if g then m.gen=tonumber(g) end
    local k,v=string.match(line,'^(%a+) (.+)$')
    if k=='model' or k=='gl' or k=='pkg' or k=='t' or k=='cfg' or k=='mod' or k=='pkgv' or k=='auth' or k=='pubh' then m[k]=v end
    local s,z,n=string.match(line,'^file (%x+) (%d+) (%S+)$')
    if s and #s==64 and not string.match(s,'%u') and M.KIT_ALLOW[n] then m.files[n]={s,tonumber(z)} end
  end
  if m.gen==nil then return nil end
  return m
end
function M.kit_plan(sa,sb,want,meta,now,t1)
  local function cur(s)
    if not s or not s.ok then return false end
    local m=s.m
    local n1,n2=0,0
    for n,v in pairs(m.files) do n1=n1+1;if want[n]~=v[1] then return false end end
    for _ in pairs(want) do n2=n2+1 end
    if n1~=n2 then return false end
    for _,k in ipairs({'model','gl','pkg'}) do if tostring(m[k])~=tostring(meta[k]~=nil and meta[k] or '-') then return false end end
    if (m.auth or false)~=(meta.auth or false) then return false end  -- a12-108 X4: a new phrase (salt) = every copy MACed again
    return true
  end
  local gens,bad={},{}
  for _,x in ipairs({{'A',sa},{'B',sb}}) do
    if x[2]~=nil and x[2].ok then gens[#gens+1]=x[2].m.gen end
    if x[2]~=nil and not x[2].ok then bad[#bad+1]=x[1] end
  end
  local mx=0
  for _,g in ipairs(gens) do if g>mx then mx=g end end
  local ca,cb=cur(sa),cur(sb)
  if ca and cb then return {gen=mx,bad=bad} end
  if not ca and not cb then
    local g=mx+1
    return {write=(g%2==0) and 'A' or 'B',gen=g,bad=bad}
  end
  local g=(ca and sa or sb).m.gen
  if t1~=nil and now-t1>=0 and now-t1<M.KIT_SECOND then return {gen=g,bad=bad} end
  return {write=ca and 'B' or 'A',gen=g,bad=bad}
end

-- a12-108 (d): the sanitised mirror + settings history (see py)
M.MIRROR_DIR='mirror'
M.MIRROR_HIST='history'
M.MIRROR_FILES={'settings.json','mode.json','manual.json','model.json','rank.json'}
M.MIRROR_DENY={'secrets.json','neuro-salt','ovpn-logins.json','ovpn-acct.json','gl-backup.json','gl-before.json','gl-journal.json','usb-key.pem','kit-pub.pem','kit-auth.key','usb-pin.json','usb-stick-key.json'}  -- a12-111: + the PIN hash, the mark key
M.MIRROR_EVERY=60
M.MIRROR_KEEP=20
M.MIRROR_DUP={['model.json']='model-prev.json'}  -- owner 01.12 «только с дублем»: the server list = the current + one previous (see py)
local MIRROR_NOHIST={model=true}
M.MASK='***'
M.PUB_KEYS={'pub','public_key','publickey','peer_pub','pubkey'}  -- owner 01.12: a WireGuard PUBLIC key is no secret (see py)
M.USB_MIRROR='usb-mirror.json'
local PUBSET={}
for _,k in ipairs(M.PUB_KEYS) do PUBSET[k]=true end
local SECRET_EXACT=set({'key','psk','pin','user','username','login','password','passwd','pass','secret','secrets','token','auth_token','chat_id',
  'chatid','private_key','privatekey','preshared_key','presharedkey','tls_auth','tls_key','tls_crypt','auth_user_pass','credentials','logins','cookie','otp'})
local SECRET_PARTS={'private','secret','passw','preshared','token','chat_id','credential'}
local SECRET_FIELDS={'password','passwd','private_key','privatekey','psk','preshared_key','presharedkey','token','chat_id','secret','username','login',
  'user','pass','key'}
local MIRROR_SET=set(M.MIRROR_FILES)
local WGKEY=string.rep('[%w+/]',43)..'='
local TGTOKEN='%d%d%d%d%d%d%d%d%d?%d?:'..string.rep('[%w_%-]',35)
M.OVKEY_MARKS={'BEGIN OpenVPN ','PuTTY-User-Key-File-'}  -- critic 108 L-5 (see py)
M.INLINE_TAGS={'<auth-user-pass>','<tls-auth>','<tls-crypt>','<tls-crypt-v2>','<secret>','<key>','<pkcs12>'}
local function has_pem(s)
  if string.find(s,'-----BEGIN [%w ]*PRIVATE KEY')~=nil then return true end
  for _,m in ipairs(M.OVKEY_MARKS) do if string.find(s,m,1,true) then return true end end
  return false
end
local function has_inline(s)
  for _,t in ipairs(M.INLINE_TAGS) do if string.find(s,t,1,true) then return true end end
  return false
end
function M.secret_key(k)
  if type(k)~='string' then return false end
  k=string.lower(k)
  if SECRET_EXACT[k] then return true end
  for _,p in ipairs(SECRET_PARTS) do if string.find(k,p,1,true) then return true end end
  return false
end
function M.secret_value(s)
  return type(s)=='string' and (has_pem(s) or has_inline(s) or string.find(s,WGKEY)~=nil or string.find(s,TGTOKEN)~=nil)
end
local REMKEYS={'^wg:'..WGKEY..'$','^ovpn:%d+%.%d+%.%d+%.%d+:%d+:udp$','^ovpn:%d+%.%d+%.%d+%.%d+:%d+:tcp$','^lane:[%w_%.%-]+$'}
function M.removed_key(v)
  if type(v)~='string' then return false end
  for _,p in ipairs(REMKEYS) do if string.find(v,p) then return true end end
  return false
end
function M.sanitize(v,key)
  if key=='secrets' and type(v)=='string' and #v<=37 and string.find(v,'^ovpn:[%w_%-]+$') then return v end  -- a reference (see py)
  if key=='key' and M.removed_key(v) then return v end  -- the name of a removed server / lane (own.removed): not a secret (see py)
  if key~=nil and M.secret_key(key) and v~=nil and type(v)~='boolean' and type(v)~='userdata' then return M.MASK end
  if type(v)=='table' then
    local o={}
    for k,x in pairs(v) do o[k]=M.sanitize(x,(type(k)=='string') and k or '#list') end
    return o
  end
  if type(v)=='string' and ((type(key)=='string' and PUBSET[string.lower(key)] and string.find(v,'^'..WGKEY..'$'))
      or (key=='#list' and string.find(v,'^wg:'..WGKEY..'$'))) then return v end  -- a WireGuard PUBLIC key (see py)
  if M.secret_value(v) then return M.MASK end
  return v
end
function M.secret_hits(text)
  if type(text)~='string' then return {'parse'} end
  local out={}
  if has_pem(text) then out[#out+1]='pem' end
  if has_inline(text) then out[#out+1]='inline' end
  local t2=string.gsub(text,'"wg:'..WGKEY..'"','')  -- a public key under its name / 'wg:<key>' is no secret (see py)
  for _,k in ipairs(M.PUB_KEYS) do t2=string.gsub(t2,'"'..k..'"%s*:%s*"'..WGKEY..'"','') end
  for _,p in ipairs(REMKEYS) do t2=string.gsub(t2,'"key"%s*:%s*"'..string.sub(p,2,-2)..'"','') end  -- a removed server's name (see py)
  if string.find(t2,WGKEY) then out[#out+1]='wgkey' end
  if string.find(text,TGTOKEN) then out[#out+1]='tgtoken' end
  for _,f in ipairs(SECRET_FIELDS) do
    if string.find(t2,'"'..f..'"%s*:%s*"[^"*]') or string.find(t2,'"'..f..'"%s*:%s*%-?%d') then out[#out+1]='field';break end
  end
  return out
end
function M.mirror_text(raw,json)  -- json = the decoder / encoder (cjson); see py (the key order differs, the content is the same)
  local ok,x=pcall(json.decode,raw or '')
  if not ok or x==nil then return nil,{'parse'} end
  local okb,out=pcall(json.encode,M.sanitize(x))
  if not okb then return nil,{'parse'} end
  out=string.gsub(out,'\\/','/')..'\n'  -- cjson escapes '/': unescaped, so the last guard sees a key as it is
  local hits=M.secret_hits(out)
  if #hits>0 then return nil,hits end
  return out,{}
end
function M.mirror_hist_stem(name)
  if type(name)~='string' then return nil end
  local s=string.match(name,'^(%l+)%-%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%.json$')
  if s and MIRROR_SET[s..'.json'] then return s end
  return nil
end
function M.mirror_ok(name)
  if not M.safe_name(name) then return false end
  for _,d in pairs(M.MIRROR_DUP) do if name==d then return true end end
  return MIRROR_SET[name]==true or M.mirror_hist_stem(name)~=nil
end
function M.mirror_hist_name(name,t)
  t=(type(t)=='number' and t>0) and math.floor(t) or 0
  return string.sub(name,1,-6)..os.date('!-%Y%m%d-%H%M%S.json',t)
end
function M.mirror_hist_trim(names,keep)
  keep=keep or M.MIRROR_KEEP
  local by,stems={},{}
  for _,n in ipairs(names or {}) do
    local s=M.mirror_hist_stem(n)
    if s then if not by[s] then by[s]={};stems[#stems+1]=s end;table.insert(by[s],n) end
  end
  table.sort(stems)
  local out={}
  for _,s in ipairs(stems) do
    local ns=by[s]
    table.sort(ns)
    for i=1,#ns-(MIRROR_NOHIST[s] and 0 or keep) do out[#out+1]=ns[i] end
  end
  return out
end

-- a12-108 (e): the 1-second state recorder (see py)
M.STATE_DAYS='days'
M.STATE_SUB='state-1s'
M.REC_DEFAULT=1
function M.rec_setting(v) if v==0 or v==false then return 0 end;return 1 end
function M.rec_where(t)
  t=(type(t)=='number' and t>0) and math.floor(t) or 0
  return os.date('!%Y-%m-%d',t),os.date('!%H.jsonl',t)
end
function M.rec_ok(name) return type(name)=='string' and string.match(name,'^[0-2]%d%.jsonl$')~=nil end
function M.day_ok(name) return type(name)=='string' and string.match(name,'^%d%d%d%d%-%d%d%-%d%d$')~=nil end
function M.rec_trim(files,cap)
  cap=cap or M.STATE_MAX
  local fs={}
  for _,f in ipairs(files or {}) do
    if type(f)=='table' and type(f[1])=='string' then
      local day,name=string.match(f[1],'^([^/]+)/([^/]+)$')
      if day and M.day_ok(day) and M.rec_ok(name) then fs[#fs+1]=f end
    end
  end
  table.sort(fs,function(a,b) return a[1]<b[1] end)
  local total=0
  for _,f in ipairs(fs) do total=total+f[2] end
  local out={}
  for i=1,#fs-1 do  -- the newest hour (being written) always stays (see py)
    local f=fs[i]
    if total<=cap then break end
    out[#out+1]=f[1]
    total=total-f[2]
  end
  return out
end


-- a12-109: the re-check of a stick that is not used and the stick WATCHDOG of the writer (see py; design USB-SCOPE-AND-TRUST §4)
M.RETRY_STEPS={15,60,300}
M.RETRY_WHY={write=true,none=true,unknown=true,ro=true,unmounted=true,small=true,fs=true,many=true}
M.WATCH_EVERY=60
M.WATCH_CHECK=15
M.SLEEP_GAP=3600
M.FIX_SHOW=600
M.PWR_FILE='usb-pwr.json'
M.KINDS_EXTRA={gone=true}
function M.retry_after(n)
  if not int(n) or n<1 then n=1 end
  return M.RETRY_STEPS[math.min(n,#M.RETRY_STEPS)]
end
function M.disk_of(dev)
  if type(dev)~='string' then return nil end
  return string.match(dev,'^/dev/(sd%l+)%d*$')
end
function M.dev_gone(present,state)
  if not present then return 'gone' end
  if type(state)=='string' and string.match(state,'^%s*(.-)%s*$')=='offline' then return 'offline' end
  return nil
end
function M.pwr_fix(control) return type(control)=='string' and string.match(control,'^%s*(.-)%s*$')=='auto' end
function M.kmsg_gone(line) return type(line)=='string' and string.find(string.lower(line),'usb disconnect',1,true)~=nil end
function M.watch_view(st)
  st=type(st)=='table' and st or {}
  local out={}
  local hb=st.hb
  if type(hb)=='number' and type(st.ok)=='number' then out.seen=math.max(0,math.floor(hb-st.ok)) end
  if st.pwr=='on' or st.pwr=='set' or st.pwr=='fail' then out.pwr=st.pwr end
  if type(hb)=='number' and type(st.fix)=='number' and hb-st.fix>=0 and hb-st.fix<M.FIX_SHOW then out.fixed=math.floor(hb-st.fix) end
  return out
end

-- 30.11 (a12-110; owner 30.11 ~12:30): a DIRTY exFAT stick of ours is repaired BEFORE the module takes it (see py; critic -110 B: the
-- VolumeDirty flag of the boot sector + a dirty kernel line of the daemon's one reader, never a `dmesg` process)
M.FSCK_TOOL='fsck.exfat'
M.FSCK_LONG=300
M.FSCK_LOST=60
M.FSCK_MAX=2
M.FSCK_NORUN={[126]=true,[127]=true}
M.FSCK_FILE='usb-fsck.json'
M.KSCAN_FILE='usb-kscan.json'  -- critic -110 M-2: the boot «dirty» lines not used yet (see py)
M.FSCK_RC='usb-fsck.rc'
M.FSCK_PID='usb-fsck.pid'
M.FSCK_SH='echo $$ > "$3"; "$4" -p "$1" </dev/null >/dev/null 2>&1; echo $? > "$2.tmp"; mv "$2.tmp" "$2"'
-- 01.12 (fix a12-110 usbfsck; stand -110): mount the stick back the way it was (GL: `block mount` mounts nothing), the VolumeDirty bit
-- read after the check (still set = left: no further check in this boot), see py
M.MOUNTD_PART='/mountd/'
M.MOUNTD_ROOT='/tmp/mountd'
M.FSCK_REPAIR='repair'
M.FSCK_NOREPAIR='norepair'
function M.kmsg_dev(line)  -- \bsd[a-z]+[0-9]*\b of the py twin: the first USB partition the line names
  if type(line)~='string' then return nil end
  local s=1
  while true do
    local a,b=string.find(line,'sd%l+%d*',s)
    if not a then return nil end
    local pre=a>1 and string.sub(line,a-1,a-1) or ''
    local post=string.sub(line,b+1,b+1)
    if not string.match(pre,'[%w_]') and not string.match(post,'[%w_]') then return string.sub(line,a,b) end
    s=a+1
  end
end
function M.kring_dirty(text)  -- critic -110 M-2 (see py)
  local set,out={},{}
  for ln in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    local c=string.sub(ln,1,1)
    if c~=' ' and c~='\t' then
      local msg=ln
      if string.match(ln,'^%d+,') and string.find(ln,';',1,true) then msg=string.match(ln,'^[^;]*;(.*)$') end
      msg=string.sub(string.match(msg,'^%s*(.-)%s*$'),1,200)
      local d=M.kmsg_kind(msg)=='dirty' and M.kmsg_dev(msg) or nil
      if d and not set[d] then set[d]=true;out[#out+1]=d end
    end
  end
  table.sort(out)
  return out
end
function M.exfat_dirty(data)  -- critic -110 B(1): the exFAT VolumeFlags «VolumeDirty» bit (offset 106, bit 1), see py
  if type(data)~='string' or #data<512 or string.sub(data,4,11)~='EXFAT   ' then return nil end
  return math.floor(string.byte(data,107)/2)%2==1
end
local function num(v) return type(v)=='number' end
function M.fsck_clean(x)
  local out={devs={},run=nil}
  if type(x)~='table' then return out end
  local devs=type(x.devs)=='table' and x.devs or {}
  for k,v in pairs(devs) do
    if type(k)=='string' and string.match(k,'^sd%l+%d*$') and type(v)=='table' and int(v.n) then
      out.devs[k]={n=v.n}
      if v.left==1 then out.devs[k].left=1 end  -- fix usbfsck (see py)
    end
  end
  local r=x.run
  if type(r)=='table' and type(r.dev)=='string' and string.match(r.dev,'^/dev/sd%l+%d*$') and num(r.t0) then
    out.run={dev=r.dev,t0=r.t0,long=(r.long==1) and 1 or 0}
    out.run.mnt=M.mnt_clean(r.mnt)
  end
  return out
end
local function opts_ok(o) return type(o)=='string' and #o>=1 and #o<=300 and string.match(o,'^[%w_=%.,:+%-]+$')~=nil end
function M.mnt_clean(x)  -- fix usbfsck (see py)
  if type(x)~='table' or not M.path_ok(x.dir) or not FSSET[x.fs] then return nil end
  return {dir=x.dir,fs=x.fs,opts=opts_ok(x.opts) and x.opts or ''}
end
function M.mnt_rec(text,dev,d)  -- fix usbfsck (see py)
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    local p={}
    for w in string.gmatch(line,'%S+') do p[#p+1]=w end
    if #p>=4 and p[1]==dev and unescape(p[2])==d then return M.mnt_clean({dir=d,fs=p[3],opts=p[4]}) end
  end
  return nil
end
function M.fsck_kind(text)  -- 01.12: exfatprogs repairs; GL's relan exfatfsck 1.2.x checks only (see py)
  if type(text)=='string' and string.find(text,'exfatprogs version',1,true) then return M.FSCK_REPAIR end
  return M.FSCK_NOREPAIR
end
function M.mountd_place(name,mtext)  -- «Подготовить флешку»: GL mountd's place of the disk (see py)
  local dev=type(name)=='string' and ('/dev/'..name) or ''
  for line in string.gmatch((type(mtext)=='string' and mtext or '')..'\n','([^\n]*)\n') do
    local a,b=string.match(line,'^(%S+)%s+(%S+)')
    if dev~='' and a and string.sub(a,1,#dev)==dev and string.match(string.sub(a,#dev+1),'^%d+$') then
      local r,dk=string.match(unescape(b),'^(/.*/mountd)/(disk%d%d?%d?)_part%d%d?%d?$')
      if r and M.path_ok(r) then return r,dk end
    end
  end
  local n=1
  if type(name)=='string' and string.match(name,'^sd%l$') then n=string.byte(name,3)-96 end
  return M.MOUNTD_ROOT,'disk'..string.format('%d',n)
end
function M.mountd_parts(name,root,disk)
  return {{'/dev/'..name..'1','exfat',root..'/'..disk..'_part1'},{'/dev/'..name..'2','ext4',root..'/'..disk..'_part2'}}
end
function M.mounted_at(text,dev,d)  -- fix usbfsck (see py)
  for line in string.gmatch((type(text)=='string' and text or '')..'\n','([^\n]*)\n') do
    local a,b=string.match(line,'^(%S+)%s+(%S+)')
    if a==dev and (d==nil or unescape(b)==d) then return true end
  end
  return false
end
function M.remount_plan(dev,mnt)  -- fix usbfsck (see py)
  if mnt==nil then return {{'block','mount'}} end
  local out={{'mkdir','-p',mnt.dir}}
  if mnt.opts~='' then out[#out+1]={'mount','-t',mnt.fs,'-o',mnt.opts,dev,mnt.dir} end
  out[#out+1]={'mount','-t',mnt.fs,dev,mnt.dir}
  if not string.find(mnt.dir..'/',M.MOUNTD_PART,1,true) then out[#out+1]={'block','mount'} end
  return out
end
function M.fsck_rc(text)
  local s=type(text)=='string' and string.match(text,'^%s*(.-)%s*$') or ''
  if s=='-1' or string.match(s,'^%d%d?%d?$') then return tonumber(s) end
  return nil
end

-- 30.11 (a12-110; owner 30.11 ~13:00): the IDENTITY of the stick the module uses (see py)
M.STICK_FILE='usb-stick.json'
M.UNKNOWN_FILE='usb-unknown.json'
M.REFUSED_FILE='usb-refused.json'
M.STICK_POKE='usb-stick-poke.json'
M.STICK_V=1
M.WARN_DEFAULT=1
M.STICK_DO={accept=true,refuse=true,forget=true}
local function idtext(v,n)
  local t=string.gsub(type(v)=='string' and v or '','[^%w%._%-]',' ')
  t=string.gsub(t,'[^%w%._%- ]',' ')
  local w={}
  for x in string.gmatch(t,'%S+') do w[#w+1]=x end
  return string.sub(table.concat(w,' '),1,n)
end
function M.parts_clean(x)  -- critic -110 M-1 (see py)
  local out={}
  if type(x)~='table' then return out end
  for k,v in pairs(x) do
    if type(k)=='string' and string.match(k,'^[1-9]%d?$') and type(v)=='string' and v~='' and idtext(v,40)==v then out[k]=v end
  end
  return out
end
function M.ident_make(serial,vendor,model,size_mb,uuid,label,parts)  -- critic -110 M-1: + the UUIDs of all partitions (see py)
  local s=idtext(serial,64)
  local out={serial=s,vendor=idtext(vendor,32),model=idtext(model,32),size_mb=(int(size_mb) and size_mb>=0) and size_mb or 0,
    uuid=idtext(uuid,40),label=idtext(label,32),weak=(s~='') and 0 or 1}
  local p=M.parts_clean(parts)
  if next(p)~=nil then out.parts=p end
  return out
end
function M.disk_parts(uuid_map,disk)  -- critic -110 M-1 (see py)
  local out={}
  for dev,u in pairs(uuid_map or {}) do
    local d,n=string.match(dev,'^/dev/(sd%l+)([1-9]%d?)$')
    if d and d==disk then out[n]=u end
  end
  return M.parts_clean(out)
end
function M.ident_clean(x)
  if type(x)~='table' then return nil end
  local out=M.ident_make(x.serial,x.vendor,x.model,x.size_mb,x.uuid,x.label,x.parts)
  if type(x.seen)=='string' and string.match(x.seen,'^%d%d%d%d%-%d%d%-%d%d$') then out.seen=x.seen end
  return out
end
function M.stick_clean(x)
  if type(x)~='table' or x.v~=M.STICK_V then return nil end
  if x.forgot==1 then return {forgot=1} end
  return M.ident_clean(x)
end
function M.ident_key(idn) return table.concat({idn.serial,idn.uuid,string.format('%d',idn.size_mb),idn.model,idn.vendor},'|') end
function M.ident_same(a,b)  -- critic -110 M-1: the identity is the DISK; the UUIDs per partition number (see py)
  local both=a.serial~='' and b.serial~=''
  if both then
    if a.serial~=b.serial then return false end
  elseif a.size_mb~=b.size_mb or a.model~=b.model then return false end
  local pa,pb=a.parts or {},b.parts or {}
  local common,alleq=false,true
  for n,u in pairs(pa) do
    if pb[n]~=nil then common=true;if pb[n]~=u then alleq=false end end
  end
  if common then return alleq end
  local ua,ub,na,nb={},{},0,0
  for _,u in pairs(pa) do if not ua[u] then ua[u]=true;na=na+1 end end
  if a.uuid~='' and not ua[a.uuid] then ua[a.uuid]=true;na=na+1 end
  for _,u in pairs(pb) do if not ub[u] then ub[u]=true;nb=nb+1 end end
  if b.uuid~='' and not ub[b.uuid] then ub[b.uuid]=true;nb=nb+1 end
  local meet=false
  for u in pairs(ua) do if ub[u] then meet=true end end
  if both then return na==0 or nb==0 or meet end
  return meet or (na==0 and nb==0)
end
local function last4(s) if #s<=4 then return s end;return string.sub(s,-4) end
function M.ident_short(idn)
  if type(idn)~='table' or idn.serial==nil then return nil end
  local out={vendor=idn.vendor,model=idn.model,size_mb=idn.size_mb,label=idn.label,sn=last4(idn.serial),weak=idn.weak}
  if idn.seen then out.seen=idn.seen end
  return out
end
function M.ident_text(idn)
  if type(idn)~='table' or idn.serial==nil then return nil end
  local parts={idn.vendor,idn.model,(idn.size_mb>0) and string.format('%dMB',idn.size_mb) or '',idn.label,
    (idn.serial~='') and ('..'..last4(idn.serial)) or 'weak'}
  for i,p in ipairs(parts) do parts[i]=(p=='') and '-' or string.gsub(p,' ','_') end
  return table.concat(parts,'/')
end
function M.stick_decide(known,idn,warn,prepared)
  if known==nil then return 'adopt' end
  if known.forgot==1 then return 'adopt-said' end
  if M.ident_same(known,idn) then return 'same' end
  if warn==0 or prepared==true or (type(prepared)=='string' and prepared~='' and idn.serial==prepared) then return 'adopt' end
  return 'unknown'
end
function M.prepared_same(prep,idn,disk)  -- critic -110 M-1 (a), see py
  if type(prep)~='table' or type(idn)~='table' then return false end
  if type(prep.serial)=='string' and prep.serial~='' then return idn.serial==prep.serial end
  return (idn.serial==nil or idn.serial=='') and type(disk)=='string' and disk~='' and disk==prep.disk and idn.size_mb==prep.size_mb
    and idn.model==prep.model
end
function M.uuids(text)
  local out={}
  for line in string.gmatch((text or '')..'\n','([^\n]*)\n') do
    local d=string.match(line,'^(/dev/sd%l+%d*):')
    local u=d and string.match(line,'[^%w_]UUID="([%w%-]+)"')
    if d and u and #u<=40 then out[d]=u end
  end
  return out
end
function M.ident_view(x)  -- see py: always the short form (the last 4 characters of a serial), whatever the writer kept
  if type(x)~='table' then return nil end
  local y={}
  for k,v in pairs(x) do y[k]=v end
  if x.serial==nil then y.serial=x.sn end
  local full=M.ident_clean(y)
  return full and M.ident_short(full) or nil
end
function M.unk_view(unk)  -- see py
  local out={}
  if type(unk.token)=='string' and #unk.token<=24 and string.match(unk.token,'^%w+$') then out.token=unk.token end
  if type(unk.dev)=='string' and string.match(unk.dev,'^/dev/sd%l+%d*$') then out.dev=unk.dev end
  for _,k in ipairs({'new','was'}) do local v=M.ident_view(unk[k]);if v~=nil then out[k]=v end end
  if unk.refused==1 or unk.refused==true then out.refused=1 end
  return out
end
function M.warn_setting(v) if v==0 or v==false then return 0 end;return 1 end

return M
