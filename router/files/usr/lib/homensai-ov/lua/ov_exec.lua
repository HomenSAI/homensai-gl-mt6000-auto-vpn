-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Own VPN module, stage Ф1: the plan EXECUTOR. Python twin: py/ov_exec.py (the reference; read its header).
-- Lua specifics (the router's Lua 5.1 has no fork/pipe without nixio):
--   * a command = its argv, every argument single-quoted (an argument with a quote, NUL or newline is refused - no shell
--     line is ever built from data), output and errors through files in the module's RAM dir (0700, like the product's
--     monitor_io: SIGCHLD of other children never cuts a pipe read);
--   * stdin (a key) = a file in the same 0700 RAM dir, removed right after the command: the key never enters an argv, a
--     log or the flash (tmpfs). With nixio a later version can use a pipe instead (Ф4 note).
--   * durable write: temporary file -> rename; with sync: nixio fsync of the file and the directory, without nixio one
--     `sync` (the product's durable.lua does the same).
--   * monotonic clock = /proc/uptime; wall clock = os.time() (only to age a WireGuard handshake, which the kernel reports
--     in wall seconds).
local json=require('cjson')
local codes=require('ov_codes')
local S=require('ov_stops')
local J=require('ov_journal')
local K=require('ov_kernel')
local P=require('ov_plan')
local I=require('ov_import')
local H=require('ov_health')
local M={}
M.SESSION=180
M.POLL=0.1
local NULL=json.null
local find,format=string.find,string.format
local function C(key) return codes.code(key) end
local okn,nixio=pcall(require,'nixio')
if not (okn and type(nixio)=='table') then nixio=nil end

-- JSON null -> nil, recursively (the modules see absent values like Python's None)
local function strip(v)
  if v==NULL then return nil end
  if type(v)~='table' then return v end
  local out={}
  for k,x in pairs(v) do out[k]=strip(x) end
  return out
end
M.strip=strip
-- a13-150: the same on a tree the caller has just decoded (nobody else holds it): only a part with a null is copied, so every length stays the
-- one strip() gives (14 % of the daemon's processor time on the MT3000 went into copies)
local function strip_own(v)
  if type(v)~='table' then return strip(v) end
  for _,x in pairs(v) do if x==NULL then return strip(v) end end
  for k,x in pairs(v) do
    if type(x)=='table' then
      local y=strip_own(x)
      if y~=x then v[k]=y end
    end
  end
  return v
end
M._strip_own=strip_own

-- a12-104 (stand -102, bridge on: «ov_exec: unsafe command argument» with no hint at the command - the daemon crash-looped and the
-- watchdog returned to GL): the refusal names the argument (index, type, why, where, a sanitised preview) and the caller. See py argv_problem.
M.ARGV_REFUSED='ov_exec: unsafe command argument'
M.PREVIEW=40
local function kind_of(a)
  local t=type(a)
  if t=='string' or t=='number' or t=='boolean' or t=='nil' or t=='table' then return t end
  return 'other'
end
-- a sanitised preview of a refused argument: a secret value of the module -> @secret, a WireGuard-like key -> @key, every byte outside
-- printable ASCII and the quote -> ?, at most PREVIEW characters (the journal line sanitises it once more)
function M.preview(a,secrets)
  local t=type(a)
  if t=='number' then return string.sub((string.gsub(tostring(a),'[^%w%.%-+]','?')),1,M.PREVIEW) end
  if t~='string' then return kind_of(a) end
  for _,v in pairs(secrets or {}) do if type(v)=='string' and #v>=6 and find(a,v,1,true) then return '@secret' end end
  local x=string.gsub(a,'[A-Za-z0-9+/]+=?',function(w) if #w>=43 then return '@key' end end)
  x=string.gsub(x,"[^ -&(-~]",'?')
  return string.sub(x,1,M.PREVIEW)
end
-- argv -> nil | {i, kind, why, at, preview}: why = list (argv not a list) | type (not a string) | nul | newline | quote; at = the first bad
-- byte (1-based). A hole in the list (nil before a later element) is refused too (ipairs would cut the command silently).
function M.argv_problem(argv,secrets)
  if type(argv)~='table' then return {i=0,kind=kind_of(argv),why='list',preview=M.preview(argv,secrets)} end
  for i=1,table.maxn(argv) do
    local a=argv[i]
    if type(a)~='string' then return {i=i,kind=kind_of(a),why='type',preview=M.preview(a,secrets)} end
    local at=find(a,"[%z\n']")
    if at then
      local c=string.sub(a,at,at)
      return {i=i,kind='string',why=(c=='\0' and 'nul') or (c=='\n' and 'newline') or 'quote',at=at,preview=M.preview(a,secrets)}
    end
  end
  return nil
end
-- the caller of the refused command: «file.lua:line» of the first frame outside ov_exec (level counted from the function that asks)
local function caller_of(level)
  if not debug or not debug.getinfo then return '?' end
  for l=level+1,level+8 do
    local d=debug.getinfo(l,'Sl')
    if d==nil then break end
    local src=string.match(d.short_src or '','([^/\\]+)$') or '?'
    if src~='ov_exec.lua' and d.currentline and d.currentline>0 then return src..':'..d.currentline end
  end
  return '?'
end
M.caller_of=caller_of
-- one line (logread): the refusal, the argument, the command's first word and the caller
function M.argv_message(pr,argv,caller)
  local first=type(argv)=='table' and type(argv[1])=='string' and M.preview(argv[1]) or '-'
  return M.ARGV_REFUSED..' #'..pr.i..' ('..pr.kind..', '..pr.why..(pr.at and (' at '..pr.at) or '')..') ['..(pr.preview or '')..
    '] cmd='..first..' caller='..(caller or '?')
end
local function shq(a)
  if type(a)~='string' or find(a,"[%z\n']") then
    local pr=M.argv_problem({a}) or {i=1,kind=kind_of(a),why='type'}
    error(M.argv_message(pr,nil,caller_of(1)),0)
  end
  return "'"..a.."'"
end

-- Fable 22.11 F-M4: os.execute gives -1 when the shell could not even be started (fork/exec failure): that is a
-- FAILURE (255), never 0 - a kill-switch step that did not run must not count as done. nil / not a number = 255 too.
local function exit_code(status)
  if type(status)~='number' or status<0 then return 255 end
  if status>=256 then return math.floor(status/256) end
  if status>0 then return 128+status%128 end
  return 0
end
M.exit_code=exit_code

local function pid()
  local f=io.open('/proc/self/stat','r')
  if not f then return 0 end
  local s=f:read('*l') or '';f:close()
  return tonumber(string.match(s,'^(%d+)')) or 0
end
M.pid=pid

local counter=0
local function unique()
  counter=counter+1
  return format('%d-%d-%d',pid(),os.time(),counter)
end

-- a12-107: THE READ-ONLY FLASH (see py FLASH_RO): a flash write that meets EROFS (or /overlay mounted read-only) switches this process
-- to a RAM shadow <ram>/flash-ro/<absolute path> for every write_bytes / replace_durable / remove_durable of a flash path, read_file /
-- read_json read the shadow first (a removal = a «gone» mark). FLASH_RO.ram = the module's RAM dir (ov_main), FLASH_RO.hook = called
-- once with the reason (VPN-OWN-388).
M.FLASH_RO={on=false}
M.RO_DIR='flash-ro'
M.RO_GONE='.ro-gone'
M.MOUNTS='/proc/mounts'  -- tests point it at a fixture
function M.erofs(e)  -- a «read-only file system» error: its text (io.open / os.rename messages, a raised error) or errno 30
  if e==30 then return true end
  return type(e)=='string' and find(e,'Read-only file system',1,true)~=nil
end
function M.mounts_ro(text)  -- /proc/mounts text -> true (/overlay read-only) | false | nil (no /overlay line), see py
  local got=nil
  for line in string.gmatch(type(text)=='string' and text or '','[^\n]+') do
    local f={}
    for w in string.gmatch(line,'%S+') do f[#f+1]=w end
    if #f>=4 and f[2]=='/overlay' then
      got=false
      for o in string.gmatch(f[4],'[^,]+') do if o=='ro' then got=true end end
    end
  end
  return got
end
function M.ro_enter(why)  -- -> true on the first call of this process (the hook runs once), see py
  local R=M.FLASH_RO
  if R.on then return false end
  R.on,R.why=true,why
  if R.hook then pcall(R.hook,why) end
  return true
end
function M.ro_path(path)  -- the RAM shadow of a flash path while the flash is read-only (nil: off / no RAM dir / a path in the RAM dir)
  local R=M.FLASH_RO
  if not R.on or type(R.ram)~='string' or R.ram=='' or type(path)~='string' then return nil end
  local r=(string.gsub(R.ram,'/+$',''))
  if path==r or string.sub(path,1,#r+1)==r..'/' then return nil end
  return r..'/'..M.RO_DIR..'/'..(string.gsub(path,'^/+',''))
end
local function ro_gone(sh) local f=io.open(sh..M.RO_GONE,'rb');if f then f:close();return true end;return false end
-- a13-149 (Codex 149 #1): -> text | nil (the file is missing) | nil,err (it is there but cannot be read: an I/O error is never «no file» -
-- the settings read as missing fell to the defaults and the module went back to GL by itself)
local function plain_read(path)
  local f,err,num=io.open(path,'rb')
  if not f then
    if num==2 then return nil end  -- ENOENT
    return nil,tostring(err)
  end
  local s,rerr=f:read('*a');f:close()
  if s==nil then return nil,tostring(rerr or 'read error') end
  return s
end
local function read_file(path)
  local sh=M.ro_path(path)
  if sh~=nil then
    if ro_gone(sh) then return nil end
    local s,err=plain_read(sh)
    if s~=nil or err~=nil then return s,err end
  end
  return plain_read(path)
end
M.read_file=read_file

local function dirname(path) return string.match(path,'^(.*)/[^/]*$') or '.' end

-- a12-103 flash: the directory entry (a rename / a removal) on flash: nixio fsync of the directory, without nixio one `sync` (M.dir_sync)
function M.sync_dir(d)
  if nixio and nixio.open then
    local h=nixio.open(d,'r');if h then h:sync();h:close() end
  else
    -- a12-98 AR-19: without nixio the directory entry (the rename) is made durable by a second `sync` - the Python twin fsyncs the
    -- directory; before, a power cut right after the rename could bring back the OLD file (the new one was on flash, its name not)
    M.dir_sync()
  end
end

-- a12-103 flash: THE durable write of the module (see py write_bytes): a temporary file in the same directory, write, flush, close,
-- size checked, nixio fsync of the file (without nixio one `sync`), rename, fsync of the directory. sync=false (RAM): no fsync.
-- mode = an octal string for chmod of the new file (nil = the umask's mode, as the older writers of that file did)
local write0
-- a13-149 (Codex 149 #4): what an owner's save puts into the RAM shadow can be taken back (see py ro_undo_arm / ro_undo)
M.RO_UNDO={}
function M.ro_undo_arm() M.RO_UNDO={armed=true} end
local function ro_note(sh)
  local U=M.RO_UNDO
  if not U.armed then return end
  for _,x in ipairs(U) do if x[1]==sh then return end end
  U[#U+1]={sh,plain_read(sh) or false,ro_gone(sh)}
end
function M.ro_undo()
  local U=M.RO_UNDO
  M.RO_UNDO={}
  for i=#U,1,-1 do
    local sh,old,gone=U[i][1],U[i][2],U[i][3]
    if old then pcall(write0,sh,old,false,'600') else os.remove(sh) end
    if gone then pcall(write0,sh..M.RO_GONE,'',false) else os.remove(sh..M.RO_GONE) end
  end
end
local function ro_write(sh,data,mode)
  ro_note(sh)
  write0(sh,data,false,mode)
  os.remove(sh..M.RO_GONE)
end
local function ro_mark_gone(sh)
  ro_note(sh)
  os.remove(sh)
  write0(sh..M.RO_GONE,'',false)
end
-- a12-107: a flash write (sync) while the flash is read-only goes to the RAM shadow; EROFS met here enters that state (see py write_bytes)
function M.write_bytes(path,data,sync,mode,tmp)
  if sync~=false then
    local sh=M.ro_path(path)
    if sh~=nil then return ro_write(sh,data,mode) end
  end
  local ok,err=pcall(write0,path,data,sync,mode,tmp)
  if ok then return end
  if sync==false or not M.FLASH_RO.ram or not M.ro_cause(err,path) then error(err,0) end
  M.ro_enter('write')
  local sh=M.ro_path(path)
  if sh==nil then error(err,0) end
  return ro_write(sh,data,mode)
end
-- a12-107 (critic 107 MEDIUM-2: on a read-only flash `mkdir -p` of a directory that does not exist yet failed silently, io.open of the
-- temporary file then gave «No such file or directory» - not EROFS - and the error crashed the daemon's tick): is a failed flash write the
-- read-only flash? EROFS itself; else, the directory missing: the reason `mkdir -p` gives (its errno text), else the mount table showing
-- /overlay read-only (see py ro_cause)
local function is_dir(d) local f=io.open(d..'/.','rb');if f then f:close();return true end;return false end
function M.ro_cause(err,path)
  if M.erofs(err) then return true end
  local d=dirname(type(path)=='string' and path or '')
  if is_dir(d) then return false end
  local p=io.popen('mkdir -p '..shq(d)..' 2>&1')
  local out=p and p:read('*a') or ''
  if p then p:close() end
  if M.erofs(out) then return true end
  if is_dir(d) then return false end
  local f=io.open(M.MOUNTS,'rb')
  local text=f and f:read('*a') or ''
  if f then f:close() end
  return M.mounts_ro(text)==true
end
write0=function(path,data,sync,mode,tmp)  -- tmp = a fixed temporary name in the same directory (see py)
  local d=dirname(path)
  os.execute('mkdir -p '..shq(d)..' && chmod 700 '..shq(d))
  tmp=tmp or format('%s/.%s.%s.pending',d,string.match(path,'([^/]*)$'),unique())
  local f,oerr=io.open(tmp,'wb')
  if not f then error(tostring(oerr),0) end
  -- Opus 22.11 OP-M7: write, flush, close and the size on disk are checked BEFORE the rename: on a full flash a truncated
  -- file never replaces a whole one (the error goes to the caller, the old file stays)
  local okw,werr=f:write(data)
  local okf,ferr=false,nil
  if okw then okf,ferr=f:flush() end
  local okc,cerr=f:close()
  local size
  if okw and okf and okc then
    local h=io.open(tmp,'rb')
    if h then size=h:seek('end');h:close() end
  end
  if not (okw and okf and okc and size==#data) then
    os.remove(tmp)
    error('write failed: '..tostring(werr or ferr or cerr or 'size mismatch'),0)
  end
  if mode then os.execute('chmod '..shq(mode)..' '..shq(tmp)) end
  if sync~=false then
    if nixio and nixio.open then
      local h,_,oerr=nixio.open(tmp,'r')  -- a13-153: like py os.fsync - what is not on flash is never reported as saved
      local oks,_,serr
      if h then oks,_,serr=h:sync();h:close() end
      if not h or (not oks and serr) then os.remove(tmp);error('sync failed: '..tostring(serr or oerr),0) end
    else os.execute('sync') end
  end
  local okr,rerr=os.rename(tmp,path)
  if not okr then os.remove(tmp);error(tostring(rerr),0) end
  if sync~=false then M.sync_dir(d) end
end

function M.write_json(path,obj,sync)
  M.write_bytes(path,json.encode(obj),sync)
end
M.dir_sync=function() os.execute('sync') end  -- a12-98 AR-19 (a test counts the calls)

-- a12-103 flash: os.rename + fsync of the directory (after a power cut the old name never comes back) -> true | false (see py)
local function ro_replace(src,dst)  -- a12-107: replace_durable in the RAM shadow (see py _ro_replace)
  local ss,ds=M.ro_path(src),M.ro_path(dst)
  if ss==nil or ds==nil or ro_gone(ss) then return false end
  local data=plain_read(ss)
  if data==nil then data=plain_read(src) end
  if data==nil then return false end
  ro_note(ds)
  write0(ds,data,false,'600')  -- critic 107 LOW: 0600 like the py twin's shadow files
  os.remove(ds..M.RO_GONE)
  ro_mark_gone(ss)
  return true
end
function M.replace_durable(src,dst)  -- a12-107: in the RAM shadow while the flash is read-only (see py)
  if M.ro_path(dst)~=nil then return ro_replace(src,dst) end
  local ok,err=os.rename(src,dst)
  if not ok then
    if M.erofs(err) and M.FLASH_RO.ram then M.ro_enter('rename');return ro_replace(src,dst) end
    return false
  end
  pcall(M.sync_dir,dirname(dst))
  return true
end

-- a12-103 flash: os.remove + fsync of the directory (a removed mark never comes back after a power cut) -> true | false (see py)
local function ro_remove(path)
  local sh=M.ro_path(path)
  if sh==nil then return false end
  local was=not ro_gone(sh) and (plain_read(sh)~=nil or plain_read(path)~=nil)
  ro_mark_gone(sh)
  return was
end
function M.remove_durable(path)  -- a12-107: a «gone» mark in the RAM shadow while the flash is read-only (see py)
  if M.ro_path(path)~=nil then return ro_remove(path) end
  local ok,err=os.remove(path)
  if not ok then
    if M.erofs(err) and M.FLASH_RO.ram then M.ro_enter('remove');return ro_remove(path) end
    return false
  end
  pcall(M.sync_dir,dirname(path))
  return true
end
local function there(p) local f=io.open(p,'rb');if f then f:close();return true end;return false end
function M.ro_exists(path)  -- a12-107: the file as this process sees it (the RAM shadow first), see py
  local sh=M.ro_path(path)
  if sh~=nil then
    if ro_gone(sh) then return false end
    if there(sh) then return true end
  end
  return there(path)
end
function M.ro_read_path(path)  -- a12-107 (critic M-3): the path to open for reading (see py ro_read_path)
  local sh=M.ro_path(path)
  if sh==nil then return path end
  if ro_gone(sh) then return sh..M.RO_GONE..'.missing' end
  if there(sh) then return sh end
  return path
end
local function ls(d)
  local out={}
  local p=io.popen("ls -1 '"..string.gsub(d,"'","'\\''").."' 2>/dev/null")
  if p then for n in p:lines() do out[#out+1]=n end;p:close() end
  return out
end
function M.ro_listdir(d)  -- a12-107 (critic M-3): the names of a module directory as this process sees it (see py ro_listdir)
  local names,seen={},{}
  local sh=M.ro_path(d)
  local gone={}
  local own={}
  if sh~=nil then
    for _,n in ipairs(ls(sh)) do
      if string.sub(n,-#M.RO_GONE)==M.RO_GONE then gone[string.sub(n,1,-#M.RO_GONE-1)]=true else own[#own+1]=n end
    end
  end
  for _,n in ipairs(ls(d)) do if not gone[n] and not seen[n] then seen[n]=true;names[#names+1]=n end end
  for _,n in ipairs(own) do if not gone[n] and not seen[n] then seen[n]=true;names[#names+1]=n end end
  table.sort(names)
  return names
end
function M.ro_said(ram)  -- a12-107 (critic L-8): the first process of the boot to create <ram>/flash-ro.said says VPN-OWN-388 (see py)
  local d=ram..'/flash-ro.said'
  local ok=os.execute('mkdir '..shq(d)..' 2>/dev/null')
  if ok==0 or ok==true then return true end
  return not is_dir(d)  -- critic 107 LOW: another mkdir error (no RAM dir) says it, like py; only an existing mark is silent
end

M.PENDING_AGE=60
function M.pending_name(n)
  return type(n)=='string' and #n>8 and string.sub(n,-8)=='.pending'
end

-- a12-103 flash: the temporary files a power cut left in d (and below) older than age s are removed -> sorted names relative to d (see
-- py pending_sweep; the boot calls it, VPN-OWN-381). `find` lists them (never follows a link); the age = nixio's mtime like the py twin,
-- without nixio `find -mmin +1` (older than about a minute or two: never a file of a write running now)
function M.pending_sweep(d,now,age)
  age=age or M.PENDING_AGE
  now=now or os.time()
  local out={}
  local fs=nixio and nixio.fs
  local tmp=format('%s/.sweep-%s',os.getenv('TMPDIR') or '/tmp',unique())
  os.execute('find '..shq(d)..' -type f -name '..shq('*.pending')..((fs and fs.stat) and '' or ' -mmin +1')..' >'..shq(tmp)..' 2>/dev/null')
  local txt=read_file(tmp) or ''
  os.remove(tmp)
  for line in string.gmatch(txt,'[^\n]+') do
    local name=string.match(line,'([^/]*)$')
    local old=true
    if fs and fs.stat then
      local mt=fs.stat(line,'mtime')
      old=type(mt)=='number' and now-mt>=age
    end
    if old and string.sub(line,1,#d+1)==d..'/' and M.pending_name(name) and os.remove(line) then
      out[#out+1]=string.sub(line,#d+2)
    end
  end
  table.sort(out)
  if #out>0 then pcall(M.sync_dir,d) end
  return out
end

-- security review 111 L-4: the rpcd request files rpc-in.* left in d by a call rpcd ended by its time limit, older than age s, are
-- removed (see py rpc_in_sweep) -> how many. `find` lists only regular files of the top level (never a link); the age = nixio's mtime,
-- without nixio `find -mmin +2`
M.RPC_IN_AGE=120
function M.rpc_in_sweep(d,now,age)
  age=age or M.RPC_IN_AGE
  now=now or os.time()
  local fs=nixio and nixio.fs
  local tmp=format('%s/.rpcsweep-%s',os.getenv('TMPDIR') or '/tmp',unique())
  os.execute('find '..shq(d)..' -maxdepth 1 -type f -name '..shq('rpc-in.*')..((fs and fs.stat) and '' or ' -mmin +2')..' >'..shq(tmp)..' 2>/dev/null')
  local txt=read_file(tmp) or ''
  os.remove(tmp)
  local n=0
  for line in string.gmatch(txt,'[^\n]+') do
    local name=string.match(line,'([^/]*)$')
    local old=true
    if fs and fs.stat then
      local mt=fs.stat(line,'mtime')
      old=type(mt)=='number' and now-mt>=age
    end
    if old and string.sub(line,1,#d+1)==d..'/' and string.sub(name,1,7)=='rpc-in.' and #name<=64 and os.remove(line) then n=n+1 end
  end
  return n
end

-- a13-149 (self-audit C1): the files of a command (.cmd-<pid>-<time>-<n>.in / .out / .err / .to, Ctx:run) a killed process left in d: removed
-- only when that process is gone AND the file was not written for age s (see py cmd_sweep) -> how many
M.CMD_LEFT_AGE=3600
function M.cmd_sweep(d,now,age)
  age=age or M.CMD_LEFT_AGE
  now=now or os.time()
  local fs=nixio and nixio.fs
  local stats=fs and fs.stat
  local p=io.popen('find '..shq(d)..' -maxdepth 1 -type f -name '..shq('.cmd-*')..(stats and '' or format(' -mmin +%d',math.ceil(age/60)-1))..' 2>/dev/null')
  local txt=p and p:read('*a') or ''
  if p then p:close() end
  local n=0
  for line in string.gmatch(txt,'[^\n]+') do
    local name=string.match(line,'([^/]*)$')
    local owner,ext=string.match(name,'^%.cmd%-(%d+)%-[%d%-]+%.(%a+)$')
    local ours=owner~=nil and #owner<=10 and (ext=='in' or ext=='out' or ext=='err' or ext=='to')
    if ours and read_file('/proc/'..owner..'/stat')==nil then
      local old=true
      if stats then
        local mt=fs.stat(line,'mtime')
        old=type(mt)=='number' and now-mt>=age
      end
      if old and string.sub(line,1,#d+1)==d..'/' and os.remove(line) then n=n+1 end
    end
  end
  return n
end

-- -> object | nil (missing) | false (damaged; a13-149: or unreadable, as in py)
function M.read_json(path)
  local s,err=read_file(path)
  if s==nil then
    if err~=nil then return false end
    return nil
  end
  local ok,v=pcall(json.decode,s)
  if not ok then return false end
  return strip_own(v)
end

-- ---------------------------------------------------------------------------------------------------------------------
-- context
-- ---------------------------------------------------------------------------------------------------------------------
local Ctx={}
Ctx.__index=Ctx

function M.ctx(conf,ram,secrets,log)
  os.execute('mkdir -p '..shq(ram)..' && chmod 700 '..shq(ram))
  local f=io.open(conf..'/lab-hooks-allowed','r')
  local hooks=f~=nil
  if f then f:close() end
  return setmetatable({conf=conf,ram=ram,secrets=secrets or {},lines={},_log=log,hooks=hooks},Ctx)
end

-- max (Codex 22.11 M4): at most max+1 bytes of stdout are read (a longer answer shows as #out > max)
local function read_cap(path,max)
  local f=io.open(path,'rb')
  if not f then return nil end
  local s=f:read(max+1) or '';f:close()
  return s
end

-- Nano a72b-3: a command has a deadline like in the Python twin (py/ov_exec.CMD_TIMEOUT = 10 s, then killed, code 127): a
-- hung nft / wg / ubus must never hold the tick for ever. Portable (no `timeout` applet needed): the command is
-- exec'ed in a background subshell (its pid is the command's own), a watcher subshell looks at it once a second and kills
-- it at the deadline (a marker file tells the timeout from a plain exit); a command that ends in time ends the watcher at
-- once (TERM trap: its `sleep 1` is killed and waited for, the main shell waits for the watcher: no zombie, no orphan except
-- in a race of microseconds). Only the command itself is killed, not children it started.
M.CMD_TIMEOUT=S.val('cmd_timeout')  -- a12-73: from ov_stops
-- a72d O4 (python twin: ov_exec.cmd_timeout): GL's own service commands are slow (`/etc/init.d/vpn-client start` took 49 s on the MT3000,
-- stage V 24.11) - the GL restore / hand-off steps get GL_CMD_TIMEOUT, everything else keeps CMD_TIMEOUT
M.GL_CMD_TIMEOUT=S.val('gl_cmd_timeout')
function M.cmd_timeout(argv)
  local a=type(argv)=='table' and argv or {}
  local c=a[1]
  if c=='/etc/init.d/vpn-client' or c=='/etc/init.d/network' or c=='/sbin/ifup' or c=='/sbin/ifdown' or c=='ifup' or c=='ifdown' then return M.GL_CMD_TIMEOUT end
  if c=='ubus' and #a>=4 and a[2]=='call' and type(a[3])=='string' and string.sub(a[3],1,18)=='network.interface.' and (a[4]=='up' or a[4]=='down') then return M.GL_CMD_TIMEOUT end
  -- a12-72e: GL's route policy (rtp2.sh waits up to 30 s for its lock), see py/ov_exec.cmd_timeout
  if c=='sh' and #a>=3 and a[2]=='-c' and type(a[3])=='string' and string.find(a[3],P.GL_RTP,1,true) then return M.GL_CMD_TIMEOUT end
  return M.CMD_TIMEOUT
end
-- a72c B6: GL 4.11.0 / OpenWrt 21.02 has NO /dev/stdin. A plan argv keeps the token '/dev/stdin' where the command reads a file that must
-- hold the step's stdin text: here it becomes the path of the 0600 file (inside the 0700 run directory) that holds the text; the
-- file is removed right after the command (the shell redirect `<file` is kept, so a command that reads fd 0 works as well).
M.STDIN_REF='/dev/stdin'
function Ctx:run(argv,stdin,max,timeout)
  -- a12-104: an argument the shell line cannot carry is refused BEFORE anything runs: VPN-OWN-383 names it and its caller, the command
  -- returns 126 (the step / action fails like any refused command: its plan rolls back, the daemon lives on), never an error that
  -- kills the daemon (stand -102: a crash loop -> the watchdog returned to GL). See py Ctx.run.
  local pr=M.argv_problem(argv,self.secrets)
  if pr~=nil then
    local where=caller_of(1)
    self:log(C('OWN-ARGV-REFUSED'),{{'arg',pr.i},{'kind',pr.kind},{'why',pr.why},{'at',pr.at},{'preview',pr.preview},
      {'cmd',type(argv)=='table' and type(argv[1])=='string' and M.preview(argv[1]) or nil},{'caller',where}})
    return 126,'',M.argv_message(pr,argv,where)
  end
  local base=self.ram..'/.cmd-'..unique()
  local inpath='/dev/null'
  if stdin~=nil then
    inpath=base..'.in'
    os.execute('umask 077; : >'..shq(inpath))  -- created 0600 before the secret is written
    local f=assert(io.open(inpath,'wb'))
    f:write(stdin);f:close()
  end
  local parts={}
  for i,a in ipairs(argv) do
    if stdin~=nil and a==M.STDIN_REF then a=inpath end
    parts[i]=shq(a)
  end
  local secs=math.max(1,math.floor(tonumber(timeout) or M.cmd_timeout(argv)))
  local mark=base..'.to'
  -- stage A (T8): WG_ENDPOINT_RESOLUTION_RETRIES=0 for every command (wg never resolves a name for 72 s)
  local line='( export WG_ENDPOINT_RESOLUTION_RETRIES=0; exec '..table.concat(parts,' ')..' <'..shq(inpath)..' >'..
    shq(base..'.out')..' 2>'..shq(base..'.err')..' ) & c=$!; '..
    "( trap 'kill $s 2>/dev/null; wait $s 2>/dev/null; exit 0' TERM; i=0; "..
    'while [ $i -lt '..secs..' ] && kill -0 $c 2>/dev/null; do sleep 1 & s=$!; wait $s; s=; i=$((i+1)); done; '..
    'if kill -0 $c 2>/dev/null; then : >'..shq(mark)..'; kill -9 $c 2>/dev/null; fi ) >/dev/null 2>&1 & w=$!; '..
    'wait $c; r=$?; kill $w 2>/dev/null; wait $w 2>/dev/null; '..
    'if [ -e '..shq(mark)..' ] && [ $r -ge 128 ]; then exit 127; fi; exit $r'
  local status=os.execute(line)
  if stdin~=nil then os.remove(inpath) end
  local out=(max and read_cap(base..'.out',max) or read_file(base..'.out')) or ''
  local err=read_file(base..'.err') or ''
  -- the marker alone is not enough: a command that ended by itself right at the deadline keeps its real result (killed = 128+)
  local timed_out=read_file(mark)~=nil and exit_code(status)==127
  os.remove(base..'.out');os.remove(base..'.err');os.remove(mark)
  if timed_out then return 127,'','timeout after '..secs..' s' end
  return exit_code(status),out,err
end

function Ctx:clock()
  local s=read_file('/proc/uptime') or '0'
  return tonumber(string.match(s,'^([%d%.]+)')) or 0
end
function Ctx:wall() return os.time() end
-- a12-72e FIX (stage V 24.11 08:46-08:53, the daemon «spun»: busybox `sleep: invalid number '0.99'` x1940): the BusyBox of the GL
-- firmware has no fractional sleep, so `sleep 0.99` returned at once and every wait loop (the daemon tick, the handshake and GL-route
-- waits) ran without a pause, forking a `sleep` per turn (load 5, 85 % CPU while GL brought its clients up). Now nixio.nanosleep (LuCI
-- ships nixio), else LuaSocket, else the shell `sleep`: a fraction once - refused (rc != 0) = this `sleep` takes WHOLE seconds only
-- (at least 1 s) from then on.
local okn,nixio=pcall(require,'nixio')
local oks,lsock=pcall(require,'socket')
M.frac_sleep=nil  -- nil = not known yet, true / false = the shell `sleep` takes / refuses a fraction
function M.sleep_argv(s,whole)
  if whole then return 'sleep '..format('%d',math.max(1,math.ceil(s))) end
  return 'sleep '..format('%.2f',s)
end
function Ctx:sleep(s)
  s=tonumber(s) or 0
  if s<=0 then return end
  if okn and type(nixio)=='table' and nixio.nanosleep then
    nixio.nanosleep(math.floor(s),math.floor((s%1)*1e9))
  elseif oks and type(lsock)=='table' and lsock.sleep then lsock.sleep(s)
  elseif M.frac_sleep==false or s%1==0 then os.execute(M.sleep_argv(s,true))
  else
    local rc=exit_code(os.execute(M.sleep_argv(s,false)))
    if M.frac_sleep==nil then M.frac_sleep=rc==0 end
    if rc~=0 then os.execute(M.sleep_argv(s,true)) end
  end
end
function Ctx:boot_id()
  local s=read_file('/proc/sys/kernel/random/boot_id')
  return s and string.match(s,'^(%S+)') or 'unknown'
end
-- Codex 22.11 M6: the in-memory copy of the log lines is bounded (tests / one-shot commands); the daemon sets
-- lines_max=0 and logs only through the event logger
M.LINES_MAX=200
function Ctx:log(code,fields)
  local line=J.line(code,fields)
  local cap=self.lines_max or M.LINES_MAX
  if cap>0 then
    self.lines[#self.lines+1]=line
    while #self.lines>cap do table.remove(self.lines,1) end
  end
  if self._log then self._log(line) end
end
function Ctx:hook(name)
  if not self.hooks then return nil end
  return os.getenv(name)
end

-- ---------------------------------------------------------------------------------------------------------------------
-- kernel read
-- ---------------------------------------------------------------------------------------------------------------------
-- a72c B7: the feature detection of the firewall backend (py twin: detect_fw). Nothing is changed in the kernel: nft is only CHECKED
-- (`nft -c`), the iptables probe uses a throw-away chain that is removed again. -> {fw='nft'|'ipt'|nil, why=text}
local function probe_text()  -- a12-86: without the original-port DNS deny (see py _probe_text)
  return P.nft_text({'ovwprobe'},{{set='probe',mark='0x00020000',sport=5361}},{'ovwprobe2'},5399,
    {spoof={{'192.0.2.1',{'ovwprobe'}}},hosts={{'192.0.2.1',51820}}},nil,false,true)
end
local function nft_check(ctx,text)
  local rc,_,err=ctx:run({'nft','-c','-f','/dev/stdin'},text)
  local first=string.match(string.gsub(err or '','^%s+',''),'^([^\n]*)') or ''
  return rc==0,string.sub(first,1,100)
end
-- a12-86 (Nano n85dnsct X1): the conntrack match of the original-port DNS deny, probed apart (see py ct_probe_text / detect_ct)
M.CT_TABLE='inet homensai_ov_ctprobe'
function M.ct_probe_text()
  local t=M.CT_TABLE
  local lines={'add table '..t,'add chain '..t..' input { type filter hook input priority 0; policy accept; }'}
  for _,proto in ipairs({'udp','tcp'}) do
    lines[#lines+1]=P.deny_orig_rule(t,{'br-guest'},5399,true,proto)
    lines[#lines+1]=P.deny_orig_rule(t,{},nil,true,proto)
    lines[#lines+1]=P.deny_orig_rule(t,{},nil,false,proto)
  end
  return table.concat(lines,'\n')..'\n'
end
-- a12-86 Nano n86dnsct X1: refused (false, kept) only for an nft `Error:` about the rule; any other failure = not known (nil, asked again)
local function ct_transient(s)
  local l=string.lower(s)
  for _,w in ipairs({'busy','temporar','cache','interrupt','memory','not permitted','timeout','timed out','time out'}) do
    if string.find(l,w,1,true) then return true end
  end
  return false
end
function M.detect_ct(ctx)
  local rc,_,err=ctx:run({'nft','-c','-f','/dev/stdin'},M.ct_probe_text())
  if rc==0 then return {ct=true,why='ct ok'} end
  local lines,first={},nil
  for l in string.gmatch(err or '','[^\n]+') do
    local x=string.match(l,'^%s*(.-)%s*$')
    if x~='' then
      lines[#lines+1]=x
      if first==nil and string.sub(x,1,6)=='Error:' then first=x end
    end
  end
  if first~=nil and not ct_transient(first) then return {ct=false,why=string.sub('ct: '..first,1,104)} end
  return {ct=nil,why=string.sub('ct unknown: rc='..tostring(rc)..' '..(first or lines[1] or ''),1,104)}
end
-- a12-89 (Fable F88-05): a failed `nft -f` load of a plan whose error names the original-port conntrack match -> short reason | nil (see py)
local function ct_named(s)
  for _,w in ipairs({'ct direction','ct original'}) do
    local i=1
    while true do
      local a,b=string.find(s,w,i,true)
      if a==nil then break end
      local pre=a>1 and string.sub(s,a-1,a-1) or ''
      local post=string.sub(s,b+1,b+1)
      if not string.find(pre,'[%w_]') and not string.find(post,'[%w_]') then return true end
      i=a+1
    end
  end
  return false
end
function M.ct_load_refused(fc)
  if type(fc)~='table' or type(fc.argv)~='table' or type(fc.err)~='string' then return nil end
  local argv=fc.argv
  local has_f,has_c=false,false
  for _,x in ipairs(argv) do if x=='-f' then has_f=true elseif x=='-c' then has_c=true end end
  if argv[1]~='nft' or not has_f or has_c then return nil end
  if not ct_named(fc.err) then return nil end
  local first
  for l in string.gmatch(fc.err,'[^\n]+') do
    local x=string.match(l,'^%s*(.-)%s*$')
    if first==nil and x~='' and string.find(x,'Error:',1,true) then first=x end
  end
  if first==nil or ct_transient(first) then return nil end
  return string.sub('ct load: '..string.sub(first,(string.find(first,'Error:',1,true))),1,104)
end
function M.detect_fw(ctx)
  local text=probe_text()
  local ok,err=nft_check(ctx,text)
  if ok then return {fw='nft',why='nft nat+fib ok'} end
  local why='nft: '..err
  local ok2,err2=nft_check(ctx,P.fw_nft_text(text))
  if not ok2 then return {fw=nil,why=why..'; nft-core: '..err2} end
  local chain='HV_OV_PROBE'
  -- a72d O1/O2 (py twin): the nat probe plus a filter chain (FORWARD accept pair, conntrack match) and a raw chain (DNS accept)
  local tables={
    {'nat',{{'-A',chain,'-o','ovwprobe','-j','MASQUERADE'},
            {'-A',chain,'-i','br-lan','-p','udp','-m','udp','--dport','53','-j','REDIRECT','--to-ports','5399'}}},
    {'filter',{{'-A',chain,'-i','br-lan','-o','ovwprobe','-j','ACCEPT'},
               {'-A',chain,'-i','ovwprobe','-o','br-lan','-m','conntrack','--ctstate','RELATED,ESTABLISHED','-j','ACCEPT'}}},
    {'raw',{{'-A',chain,'-i','br-lan','-p','udp','-m','udp','--dport','53','-j','ACCEPT'}}}}
  local fail=nil
  for _,tr in ipairs(tables) do
    local table_name,rules=tr[1],tr[2]
    local function with(...) local a={'iptables','-w','5','-t',table_name};for _,x in ipairs({...}) do a[#a+1]=x end;return a end
    local function withl(l) local a={'iptables','-w','5','-t',table_name};for _,x in ipairs(l) do a[#a+1]=x end;return a end
    ctx:run(with('-F',chain))  -- a probe chain left by a killed run
    ctx:run(with('-X',chain))
    local steps={{'-N',chain}};for _,r in ipairs(rules) do steps[#steps+1]=r end
    for _,argv in ipairs(steps) do
      local rc,_,e=ctx:run(withl(argv))
      if rc~=0 then
        local first=string.match(string.gsub(e or '','^%s+',''),'^([^\n]*)') or ''
        fail=string.sub(table_name..' '..argv[1]..': '..first,1,100)
        break
      end
    end
    ctx:run(with('-F',chain))
    ctx:run(with('-X',chain))
    if fail~=nil then break end
  end
  if fail~=nil then return {fw=nil,why=why..'; iptables '..fail} end
  for _,tool in ipairs({'iptables-restore','iptables-save'}) do
    local rc=ctx:run({tool,'--version'})
    if rc~=0 then return {fw=nil,why=why..'; '..tool..' missing'} end
  end
  return {fw='ipt',why=why}
end

-- a72c B3: a host name -> its first IPv4 or nil, on the router itself. Order: `nslookup` (busybox applet, bounded by the 10 s command
-- deadline), `resolveip -4` when installed, then the process's own resolver (nixio / luasocket). Never an error.
M.RESOLVE_BUDGET=S.val('resolve_budget')
function Ctx:native_resolve(name)
  local out={}
  local okn,nixio=pcall(require,'nixio')
  if okn and nixio and nixio.getaddrinfo then
    local oka,res=pcall(nixio.getaddrinfo,name,'inet')
    if oka and type(res)=='table' then for _,r in ipairs(res) do if r.address then out[#out+1]=r.address end end end
  end
  if #out==0 then
    local oks,socket=pcall(require,'socket')
    if oks and socket and socket.dns then
      local okd,ip=pcall(socket.dns.toip,name)
      if okd and type(ip)=='string' then out[#out+1]=ip end
    end
  end
  return out
end
function M.resolve_host(ctx,name)
  if not I.valid_host(name) then return nil end
  local rc,out=ctx:run({'nslookup',name})
  local ips=rc==0 and I.parse_nslookup(out) or {}
  if #ips==0 then
    rc,out=ctx:run({'resolveip','-4',name})
    ips=rc==0 and I.parse_resolveip(out) or {}
  end
  if #ips==0 and ctx.native_resolve then
    for _,x in ipairs(ctx:native_resolve(name)) do if I.ipv4(x) then ips[#ips+1]=I.ipv4(x) end end
  end
  return ips[1]
end
-- the function import_gl takes as opts.resolve: resolve_host within a total time budget
function M.resolver(ctx,budget)
  budget=budget or M.RESOLVE_BUDGET
  local t0=ctx:clock()
  return function(name)
    if ctx:clock()-t0>budget then return nil end
    return M.resolve_host(ctx,name)
  end
end

function M.identity_pubs(ctx,model)
  local out={}
  for _,i in ipairs(model.identities or {}) do
    local key=ctx.secrets['key:'..i.id]
    if key then
      local rc,pubkey=ctx:run({'wg','pubkey'},key..'\n')
      local p=string.match(pubkey or '','^%s*(%S+)')
      if rc==0 and p then out[i.id]=p end
    end
  end
  return out
end

function M.read_kernel(ctx,model,idpub,hint)
  local raw={}
  local reads={{'wg',{'wg','show','all','dump'}},{'addr',{'ip','-j','addr','show'}},
    {'routes',{'ip','-j','-4','route','show','table','all'}},{'rules',{'ip','-j','-4','rule','show'}}}
  for _,r in ipairs(reads) do
    local rc,out=ctx:run(r[2])
    raw[r[1]]=rc==0 and out or nil
  end
  -- a72c B5: the PLAIN listing - GL 4.11.0 has nftables-nojson (`nft -j` -> "JSON support not compiled-in", rc 1)
  local rc,out,err=ctx:run({'nft','list','table','inet',P.NFT_TABLE})
  raw.nft=rc==0 and out or nil
  if rc~=0 and not find(err,'No such file',1,true) then
    return {code=C('OWN-STATE-UNKNOWN'),observed=nil,handshakes={},leak_packets=nil}
  end
  if ctx.fw=='ipt' then  -- a72c B7: the nat part (masquerade, DNS redirect) lives in iptables
    local parts={}
    for _,tb in ipairs({'nat','filter','raw'}) do  -- a72d O1/O2: our chains live in three tables
      local rc2,out2=ctx:run({'iptables-save','-t',tb})
      if rc2~=0 then return {code=C('OWN-STATE-UNKNOWN'),observed=nil,handshakes={},leak_packets=nil} end
      parts[#parts+1]=out2
    end
    raw.ipt=table.concat(parts,'\n')
  end
  return K.observe(raw,model,idpub,hint)
end

-- ---------------------------------------------------------------------------------------------------------------------
-- apply
-- ---------------------------------------------------------------------------------------------------------------------
local function stdin_of(ctx,plan,ref)
  if ref==nil then return nil,true end
  if plan.texts and plan.texts[ref]~=nil then return plan.texts[ref],true end
  local v=ctx.secrets[ref]
  if v==nil then return nil,false end
  return v..'\n',true
end

local function handshake(ctx,dev,pub)
  local rc,out=ctx:run({'wg','show',dev,'latest-handshakes'})
  if rc~=0 then return nil end
  return K.handshake_of(out,dev,pub)
end

M.stdin_of=stdin_of  -- used by ov_main's background check (py: ov_exec._stdin / _handshake)
M.handshake=handshake

-- stage A (T5): live = the kernel value GREW within the wait; a reserve the controller found ready needs no new one
function M.wait_handshake(ctx,dev,pub,seconds,ready,fresh)
  local t0=ctx:clock()
  local base=0  -- fresh: a peer created by this plan counts from 0 (see py/ov_exec.wait_handshake)
  if not fresh then base=handshake(ctx,dev,pub) or 0 end
  if ready and base>0 then return true,0 end
  while true do
    local ts=handshake(ctx,dev,pub) or 0
    if ts>0 and ts~=base then return true,ctx:clock()-t0 end  -- CHANGED (a jump back = a smaller stamp)
    if ctx:clock()-t0>=seconds then return false,ctx:clock()-t0 end
    ctx:sleep(M.POLL)
  end
end

-- stage A (T3): the inbound UDP counters of a candidate endpoint (our nft chain raw) or nil
function M.hsdiag_read(ctx,host)
  if I.ipv4(host)==nil then return nil end
  local rc,out=ctx:run({'nft','list','chain','inet',P.NFT_TABLE,'raw'})  -- a72c B5: plain text (no `nft -j`)
  if rc~=0 then return nil end
  return H.hsdiag_counts(out,host)
end

local function gl_iface_up(ctx,i)
  local rc,out=ctx:run({'ubus','call','network.interface.'..i,'status'})
  if rc~=0 then return false end
  local ok,v=pcall(json.decode,out or '')
  return ok and type(v)=='table' and v.up==true
end

local function default_route(ctx)
  local rc,out=ctx:run({'ip','-j','-4','route','show','default'})
  if rc~=0 then return false end
  local ok,v=pcall(json.decode,out or '')
  if not ok or type(v)~='table' then return false end
  for _,x in ipairs(v) do if type(x)=='table' and x.dst=='default' then return true end end
  return false
end

-- -> 'clients' | 'default' | nil (see py/ov_exec.gl_route_proof). Fable F-M2: every client that was up at the copy is up
-- again; none was up -> one of the GL clients with autostart (any_of) is up. Opus 22.11 OP-H1: nothing GL could bring up
-- (none was up, no autostart client) = the original state is «no GL VPN client up»: a default route in main proves it;
-- with autostart clients it is accepted when `final` (the wait is over); late_default (an interrupted enabling/restoring
-- after a power cut): the default route is accepted at the end even when clients that were up are not.
-- a12-72e FIX: partial (the wait gave every client its GL_ROUTE_ALL s) or final = ONE client that was up at the copy is up:
-- 'partial' (GL has a working VPN tunnel; the late ones are reported, VPN-OWN-162)
function M.gl_route_proof(ctx,ifaces,any_of,final,late_default,partial)
  any_of=any_of or {}
  local fall
  if #ifaces>0 then
    local all,any=true,false
    for _,i in ipairs(ifaces) do if gl_iface_up(ctx,i) then any=true else all=false end end
    if all then return 'clients' end
    if (partial==true or final==true) and any then return 'partial' end
    fall=late_default==true and final==true
  else
    for _,i in ipairs(any_of) do if gl_iface_up(ctx,i) then return 'clients' end end
    fall=#any_of==0 or final==true
  end
  if fall and default_route(ctx) then return 'default' end
  return nil
end

-- a12-107 ret: the command was cut by its deadline (Ctx:run: rc 127 + 'timeout after N s'; see py timed_out)
function M.timed_out(rc,err)
  local e=type(err)=='string' and err or ''
  return rc==127 and (string.find(e,'timed out',1,true)~=nil or string.sub(e,1,7)=='timeout')
end
-- Nano fix72e p2 X1: the same verdict as the return's wait (partial = one client after GL_ROUTE_ALL; final accepts it too)
function M.gl_route_up(ctx,ifaces,any_of,final,late_default,partial)
  return M.gl_route_proof(ctx,ifaces,any_of,final,late_default,partial)~=nil
end

-- a12-72e FIX: the clients of ifaces not up now (copy order)
function M.gl_route_late(ctx,ifaces)
  local out={}
  for _,i in ipairs(ifaces or {}) do if not gl_iface_up(ctx,i) then out[#out+1]=i end end
  return out
end

local function rule_present(ctx,argv)
  local rc,out=ctx:run({'ip','-j','-4','rule','show'})
  local rules=rc==0 and K.parse_rules(out) or nil
  if rules==nil then return true end  -- unknown: never add a duplicate
  local prio=tonumber(argv[5])
  for _,r in ipairs(rules) do
    if r.prio==prio and ((argv[6]=='iif' and r.iif==argv[7]) or (argv[6]=='fwmark' and r.mark~=nil)) then return true end
  end
  return false
end

local function round(x,n) local m=10^n;return math.floor(x*m+0.5)/m end

function M.run_rollback(ctx,plan,j)
  local ok_all=true
  for _,u in ipairs(J.rollback(plan,j)) do
    if not (u.only_if_applied and rule_present(ctx,u.argv)) then
      local data,have=stdin_of(ctx,plan,u.stdin)
      local rc=have and ctx:run(u.argv,data) or 1
      if rc~=0 and not u.may_fail then ok_all=false end
    end
  end
  return ok_all
end

-- -> {code,phase,failed,rollback_ok,waited={{dev,seconds,live}}}
function M.apply(ctx,plan,target,prev,path,kind,fail_closed,sync,wait_opts,model)
  kind=kind or 'apply'
  wait_opts=wait_opts or {}
  local j=J.begin(plan,ctx:boot_id(),ctx:clock(),kind)
  local rec={journal=j,plan=plan,target=target,prev=prev,fail_closed=fail_closed and true or false,model=model}
  M.write_json(path,rec,sync)
  ctx:log(C('OWN-JOURNAL-BEGIN'),{{'kind',kind},{'steps',#plan.steps}})
  local fault=ctx:hook('OV_LAB_FAULT')
  local kill=ctx:hook('OV_LAB_KILL_AFTER')
  local waited,failed={},nil
  local failed_cmd=nil  -- a12-89 F88-05: argv + stderr of a failed command step (see py)
  local gl_proof=nil
  local gl_late,gl_secs={},nil  -- a12-72e FIX: the GL clients still not up when the route wait passed, its seconds
  -- stage A (T3): a fresh peer's endpoint counters are read right BEFORE its `wg set` (see py/ov_exec.apply)
  local fresh_hosts,pre={},{}
  for _,s in ipairs(plan.steps) do
    if s.kind=='wait' and s.wait=='handshake' and s.fresh and s.host then fresh_hosts[s.dev..' '..s.peer]=s.host end
  end
  for _,s in ipairs(plan.steps) do
    local n=s.n
    local ok=true
    if s.kind=='cmd' and s.argv[1]=='wg' and s.argv[2]=='set' and #s.argv>4 and s.argv[4]=='peer' then
      local h=fresh_hosts[s.argv[3]..' '..s.argv[5]]
      if h and pre[h]==nil then pre[h]=M.hsdiag_read(ctx,h) or false end
    end
    local f_mode
    if fault and string.match(fault,'^(%d+)')==tostring(n) then f_mode=string.match(fault,':(%a+)$') or 'before' end
    local async=false
    for _,d in ipairs(type(wait_opts.async)=='table' and wait_opts.async or {}) do if d==s.dev then async=true end end
    if s.kind=='wait' then
      if s.wait=='handshake' and async then
        -- Ф3 (lesson A-5): a tunnel that carries no pair traffic never waits in the tick (judged by the next probes)
        waited[#waited+1]={s.dev,0}
        ctx:log(C('OWN-WAIT'),{{'dev',s.dev},{'live',nil},{'async',true}})
      elseif s.wait=='handshake' then
        local ready=false
        for _,d in ipairs(type(wait_opts.ready)=='table' and wait_opts.ready or {}) do if d==s.dev then ready=true end end
        local c0=nil
        if s.fresh then c0=pre[s.host] or nil else c0=M.hsdiag_read(ctx,s.host) end
        local live,sec=M.wait_handshake(ctx,s.dev,s.peer,wait_opts.handshake or s.seconds,ready,s.fresh==true)
        local diag
        if not live then diag=H.hsdiag_code(c0,M.hsdiag_read(ctx,s.host)) end  -- stage A (T3)
        waited[#waited+1]={s.dev,round(sec,2),live,diag}
        ok=live or not s.required
        ctx:log(C('OWN-WAIT'),{{'dev',s.dev},{'live',live},{'required',s.required==true},{'seconds',round(sec,1)}})
        if diag then ctx:log(diag,{{'dev',s.dev},{'host',s.host},{'seconds',round(sec,1)}}) end
      elseif s.wait=='gl-route' then
        local t0=ctx:clock()
        ok=false
        local late=s.late_default==true
        -- a12-72e FIX: every client within s.all s, then one is enough; an older journal step without `all` waits as before
        local every=type(s.all)=='number' and s.all or s.seconds
        local ifaces=s.ifaces or {}
        while ctx:clock()-t0<s.seconds do
          gl_proof=M.gl_route_proof(ctx,ifaces,s.any_of or {},false,late,ctx:clock()-t0>=every)
          if gl_proof then ok=true;break end
          if ctx:clock()-t0>=5 then ctx:sleep(1) else ctx:sleep(0.2) end  -- GL's clients take tens of seconds
        end
        if not ok then  -- Opus 22.11 OP-H1: the last look, the default-route fallback may apply now
          gl_proof=M.gl_route_proof(ctx,ifaces,s.any_of or {},true,late)
          ok=gl_proof~=nil
        end
        if not ok and s[P.GL_SLOW_HOLD]==true then ok=true;gl_proof='hold' end  -- a12-107 ret: on into the hold (see py)
        if gl_proof=='partial' or gl_proof=='default' or gl_proof=='hold' then gl_late=M.gl_route_late(ctx,ifaces) end
        gl_secs=round(ctx:clock()-t0,1)
        if gl_proof=='hold' then
          ctx:log(C('OWN-GL-SLOW-HOLD'),{{'step',n},{'what','route-wait'},{'late',#gl_late>0 and table.concat(gl_late,',') or nil},
            {'seconds',gl_secs}})
        end
      end
      if f_mode then ok=false end
    else
      local data,have=stdin_of(ctx,plan,s.stdin)
      if not have then ok=false;ctx:log(C('OWN-STDIN-MISSING'),{{'step',n}})
      elseif f_mode=='before' then ok=false
      else
        local rc,_,err=ctx:run(s.argv,data)
        local good=rc==0
        for _,x in ipairs(s.ok_rc or {}) do if rc==x then good=true end end  -- Ф2: `conntrack -D` = 1 when nothing matched
        if not good and s[P.GL_SLOW_HOLD]==true and M.timed_out(rc,err) then  -- a12-107 ret: GL slow -> the hold (see py)
          good=true
          ctx:log(C('OWN-GL-SLOW-HOLD'),{{'step',n},{'what','cmd'},{'cmd',table.concat({s.argv[1],s.argv[2],s.argv[3],s.argv[4]},' ')},
            {'rc',rc}})
        end
        ok=good and f_mode~='after'
        if not good then
          ctx:log(C('OWN-STEP-FAILED'),{{'step',n},{'cmd',table.concat({s.argv[1],s.argv[2],s.argv[3],s.argv[4]},' ')},
            {'rc',rc},{'err',string.sub(string.match(err or '','^%s*(.-)%s*$') or '',1,80)}})
          local av={}
          for i,x in ipairs(s.argv) do av[i]=x end
          failed_cmd={argv=av,err=string.sub(err or '',1,2000)}
        end
      end
    end
    if kill and kill==tostring(n) then os.execute('kill -9 '..pid()) end
    if not ok then failed=n;break end
    j=J.step_done(j,n)
    rec.journal=j
    M.write_json(path,rec,sync)
  end
  local code
  if failed==nil then
    j,code=J.commit(j)
    rec.journal=j
    M.write_json(path,rec,sync)
    ctx:log(code,{{'kind',kind},{'steps',#plan.steps}})
    return {code=code,phase=j.phase,failed=nil,rollback_ok=nil,waited=waited,gl_route=gl_proof,gl_late=gl_late,
      gl_seconds=gl_secs}
  end
  j,code=J.step_failed(j,failed)
  rec.journal=j
  M.write_json(path,rec,sync)
  ctx:log(code,{{'kind',kind},{'step',failed}})
  local ok_all=M.run_rollback(ctx,plan,j) and J.rollback_complete(plan,j)
  j,code=J.rolled_back(j,ok_all)
  rec.journal=j
  M.write_json(path,rec,sync)
  ctx:log(code,{{'kind',kind},{'step',failed}})
  return {code=code,phase=j.phase,failed=failed,rollback_ok=ok_all,waited=waited,gl_route=gl_proof,failed_cmd=failed_cmd}
end

function M.closed(d)
  local owned,lanes={},{}
  for i,x in ipairs(d.owned) do owned[i]=x end
  for i,x in ipairs(d.lanes) do lanes[i]=x end
  local rules,holes={},{}
  for i,r in ipairs(d.rules) do local c={};for k,v in pairs(r) do c[k]=v end;rules[i]=c end
  for i,r in ipairs(d.routes) do holes[i]=r.table end
  for _,h in ipairs(d.holes or {}) do  -- Ф3: the blackhole-only tables of channels not selected yet
    local seen=false
    for _,x in ipairs(holes) do if x==h then seen=true end end
    if not seen then holes[#holes+1]=h end
  end
  local loc={}
  for i,x in ipairs(d['local'] or {}) do loc[i]=x end
  local dl=nil  -- A81-02 (see py closed)
  if type(d.direct)=='table' and #d.direct>0 then dl={};for i,x in ipairs(d.direct) do dl[i]=x end end
  local cl=nil  -- a12-107 (see py closed)
  if type(d.carry)=='table' and #d.carry>0 then cl={};for i,x in ipairs(d.carry) do cl[i]=x end end
  return {links={},peers={},routes={},rules=rules,holes=holes,owned=owned,lanes=lanes,['local']=loc,dns=d.dns,
    conntrack=d.conntrack~=false,closed=true,fw=d.fw=='ipt' and 'ipt' or nil,direct=dl,deny53=d.deny53==true or nil,noct=d.noct==true or nil,  -- a12-83 R82-02, a12-86
    carry=cl}  -- a12-107
end

-- the nft-independent kill switch (see py/ov_exec.routing_killswitch)
function M.routing_killswitch(ctx,model,carry)  -- a12-107: carry (see py)
  local ok=true
  local devs={I.LAN}
  if type(carry)=='table' then for _,x in ipairs(carry) do if type(x)=='string' then devs[#devs+1]=x end end end
  local rc,out=ctx:run({'ip','-j','-4','rule','show'})
  local rules=rc==0 and K.parse_rules(out) or nil
  for _,c in ipairs(model.channels or {}) do
    local t=tostring(c.table)
    -- Ф3: a lane table gets its blackhole too (lane-marked traffic finds only a blackhole until the lane tunnel is up)
    if ctx:run({'ip','route','replace','blackhole','default','metric',P.BLACKHOLE_METRIC,'table',t,'proto',P.RT_PROTO})~=0 then
      ok=false
    end
    if c.role=='pair' then
      for _,dev in ipairs(devs) do
        local have=false
        -- a13-137 C13: priority, device AND table; an unread list adds blind, the next plan removes the copy (see py)
        for _,r in ipairs(rules or {}) do if r.prio==c.prio and r.iif==dev and r.table==c.table then have=true end end
        if not have and ctx:run({'ip','rule','add','priority',tostring(c.prio),'iif',dev,'lookup',t})~=0 then ok=false end
      end
    end
  end
  return ok
end

-- Ф2: loose reverse-path filtering on our tunnel devices (strict rp_filter drops the replies to the router's own
-- traffic through a tunnel: probes, module DNS, proof) - see py/ov_exec.loose_rp
function M.loose_rp(ctx,devs)
  local n=0
  for _,d in ipairs(devs or {}) do
    if type(d)=='string' and (string.find(d,'^ovw%d$') or string.find(d,'^ovw%d%d$')) then
      local path='/proc/sys/net/ipv4/conf/'..d..'/rp_filter'
      local v=read_file(path)
      if v and string.match(v,'^%s*(%d+)')~='2' then
        local f=io.open(path,'w')
        if f then f:write('2');f:close();n=n+1 end
      end
    end
  end
  return n
end

return M
