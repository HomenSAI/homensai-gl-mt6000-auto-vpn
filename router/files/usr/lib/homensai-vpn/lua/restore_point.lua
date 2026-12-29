-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- restore_point.lua: the checks of «Вернуть как было» / "Restore as it was" (R6, 2.1.0-alpha12). Python twin:
-- restore_point.py (same names, same codes, same order; shared cases router/tests/restore_point_cases.json).
-- 02-install.sh keeps the router settings before every install in /root/homensai-preinstall/backup-DATE.tar.gz (the last
-- two, mode 0600) with a sidecar BACKUP.sha256 since alpha12. inspect() finds the newest copy by its name, verify() checks
-- size, the sidecar (the one grammar of both twins, alpha12-25 F06), the gzip stream (tar -tzf reads the whole stream, so a
-- broken gzip CRC fails it) and every archive member (the shared member policy, alpha12-25 F07), info() is the RPC
-- restore_info, refusal() the checks of restore_apply in their order.
-- alpha12-25: this side answers only what it can decide exactly like Python. It gives NO answer (the rpcd dispatcher then
-- runs agent.py with the same request) when a restore marker exists (only Python can test the owner flock), when the
-- durable phase record is unresolved, and when the archive holds anything but plain files and directories (link types and
-- targets are not portable in tar listings) - M.verify returns 'DEFER' and M.info nil.
-- restore_apply - ownership, staging, the owner's Stop, the journal, Telegram, sysupgrade -r and the reboot - is answered
-- by agent.py only (restore_point.apply), like writer_clear.
if arg and arg[0] and string.find(arg[0],'restore_point%.lua$') then package.path='/usr/lib/homensai-vpn/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
local canon=require('canon')
local NULL=canon.null

local M={}
M.DIRECTORY='/root/homensai-preinstall'
M.RUNTIME='/var/run/homensai-vpn'
M.SYSUPGRADE='/sbin/sysupgrade'
M.BOOT_ID='/proc/sys/kernel/random/boot_id'
M.MAX_SIZE=32*1024*1024
M.SIDECAR_MAX=4096
M.MAX_MEMBERS=10000
M.RUNNING='restore-running.json'
M.STATE='restore-state.json'
M.JOURNAL='restore-journal.log'
M.READY='PREINSTALL-RESTORE-READY'
M.NO_COPY='PREINSTALL-RESTORE-NO-COPY'
M.DAMAGED='PREINSTALL-RESTORE-COPY-DAMAGED'
M.NO_SYSUPGRADE='PREINSTALL-RESTORE-NO-SYSUPGRADE'
M.RECONCILE='PREINSTALL-RESTORE-RECONCILE-REQUIRED'
M.OWN_ON='PREINSTALL-RESTORE-OWN-MODE-ON'  -- a94 B8: the own VPN module mode is not off (VPN-INST-186)
M.OWN_MODE_FILE='/etc/homensai-ov/mode.json'
M.DEFER='DEFER'
M.EXCLUDED={'root/homensai-preinstall','etc/homensai-vpn/chain.jsonl','etc/homensai-vpn/keys.local'}
-- a12-36: etc/init.d/homensai-wgseed (the early WG seed of -34/-35, no longer shipped; postinst removes it) STAYS protected: a restore
-- never writes that old boot script back. Python: restore_point.PROTECTED
M.PROTECTED={'var','tmp','proc','sys','dev','overlay','rom','usr/lib/homensai-vpn','usr/libexec/rpcd/homensai-vpn',
  'www/luci-static/resources/homensai-vpn','www/luci-static/resources/view/homensai-vpn','usr/share/homensai-vpn',
  'etc/init.d/homensai-vpn','etc/init.d/homensai-wgseed','etc/homensai-vpn/keys','usr/share/rpcd/acl.d/luci-app-homensai-vpn.json',
  'lib/upgrade/keep.d/homensai-vpn','usr/lib/lua/canon_c.so','usr/lib/lua/luci/controller/homensai_vpn.lua',
  'usr/sbin/homensai-vpn-diag','usr/sbin/homensai-vpn-emergency','usr/sbin/homensai-vpn-integrity',
  'usr/sbin/homensai-vpn-server-key','usr/sbin/homensai-vpn-trust-key','usr/share/gl-download.d/homensai-vpn',
  'usr/share/licenses/homensai-auto-vpn','usr/share/luci/menu.d/luci-app-homensai-vpn.json',
  'etc/hotplug.d/iface/15-homensai-wgseed','etc/hotplug.d/iface/60-homensai-view','etc/hotplug.d/iface/61-homensai-carry',
  'etc/hotplug.d/net/60-homensai-view','etc/hotplug.d/wireguard/60-homensai'}
local PRE_APPLY={PREPARING=true,WAITING=true,VERIFYING=true}
local PHASES={PREPARING=true,WAITING=true,VERIFYING=true,APPLYING=true,APPLIED=true,REBOOT_REQUESTED=true,
  FAILED_NO_APPLY=true,FAILED_POSSIBLY_PARTIAL=true,APPLIED_REBOOT_FAILED=true}
local APPLIED={APPLIED=true,REBOOT_REQUESTED=true,APPLIED_REBOOT_FAILED=true}

local function name_parts(name)
  if type(name)~='string' then return nil end
  local y,mo,d,h,mi,s=string.match(name,'^backup%-(%d%d%d%d)(%d%d)(%d%d)%-(%d%d)(%d%d)(%d%d)%.tar%.gz$')
  if not y then return nil end
  return y,mo,d,h,mi,s
end
M.valid_name=function(name) return name_parts(name)~=nil end
local function hex(value,n) return type(value)=='string' and #value==n and string.find(value,'^[0-9a-f]+$')~=nil end
local function boot_ok(value)
  return type(value)=='string' and string.find(value,'^%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x$')~=nil
    and not string.find(value,'[A-F]')
end

-- deps: dir(path)->names|nil, lstat(path)->{type,size}|nil, read(path,limit)->text|nil, exists(path), sha256(text),
-- tar_list(path)->ok,text, tar_verbose(path)->ok,text, optional gzip_ok(path)->bool (a12-27: a valid gzip stream whose tar layer fails is
-- 'archive' in Python, so Lua gives no answer there and Python decides). The router default uses sys.lua and canon.sha256.
function M.router()
  local sys=require('sys')
  return {
    dir=sys.dir, lstat=sys.lstat, exists=function(p) return sys.lstat(p)~=nil end,
    read=function(path,limit) local f,_,no=io.open(path,'rb');if not f then return nil,no end;local t=f:read(limit);f:close();return t or '' end,  -- a95: + errno
    sha256=canon.sha256,
    tar_list=function(path) local rc,out=sys.exec({'tar','-tzf',path},{timeout=60,max=4*1024*1024});return rc==0,out end,
    tar_verbose=function(path) local rc,out=sys.exec({'tar','-tvzf',path},{timeout=60,max=8*1024*1024});return rc==0,out end,
    -- a12-29: no working 'gzip -t' on this busybox (capability probe) -> true = no answer here, Python decides (it reads the stream itself)
    gzip_ok=function(path)
      if require('capabilities').current().gzip_t==false then return true end
      local rc=sys.exec({'gzip','-t',path},{timeout=60,max=4096});return rc==0
    end,
  }
end

local function regular(d,path) local st=d.lstat(path);return st and st.type=='reg' and st or nil end

function M.inspect(d,directory)
  directory=directory or M.DIRECTORY
  local top=d.lstat(directory)
  if not top or top.type~='dir' then return nil end
  local names={}
  for _,name in ipairs(d.dir(directory) or {}) do
    if name_parts(name) and regular(d,directory..'/'..name) then names[#names+1]=name end
  end
  if #names==0 then return nil end
  table.sort(names)
  local name=names[#names]
  local st=regular(d,directory..'/'..name)
  local y,mo,dd,h,mi,s=name_parts(name)
  local side=d.lstat(directory..'/'..name..'.sha256')
  local sidecar=false
  if side then sidecar=(side.type=='reg') and true or 'other' end
  return {file=name,size=st.size,saved=y..'-'..mo..'-'..dd..' '..h..':'..mi..':'..s,sidecar=sidecar,count=#names}
end

-- F06: the sidecar grammar (restore_point.sidecar_digest) -> digest or nil
function M.sidecar_digest(raw,name)
  if type(raw)~='string' or #raw>M.SIDECAR_MAX or string.find(raw,'[\128-\255]') then return nil end
  local text=raw
  if string.sub(text,-2)=='\r\n' then text=string.sub(text,1,-3) elseif string.sub(text,-1)=='\n' then text=string.sub(text,1,-2) end
  if string.find(text,'[%z\1-\8\10-\31\127]') then return nil end
  local sum,rest=string.match(text,'^([0-9a-f]+)(.*)$')
  if not sum or #sum~=64 then return nil end
  if string.find(rest,'^[ \t]*$') then return sum end
  local tail=string.match(rest,'^[ \t]+%*?([^ \t].-)[ \t]*$')
  if not tail then return nil end
  if tail==name or (#tail>#name and string.sub(tail,-(#name+1))=='/'..name) then return sum end
  return nil
end

local function split(n)
  local parts={}
  for part in string.gmatch(n..'/','([^/]*)/') do parts[#parts+1]=part end
  return parts
end

local function starts(parts,prefix)
  local head=split(prefix)
  if #parts<#head then return false end
  for i=1,#head do if parts[i]~=head[i] then return false end end
  return true
end

-- F07: the member path rule (restore_point.member_path) -> normalized | '' (root entry of a directory) | nil, reason
function M.member_path(name,is_dir)
  if type(name)~='string' or name=='' or string.find(name,'\\',1,true) or string.find(name,'[%z\1-\31\127]') then return nil,'member' end
  local n=name
  if string.sub(n,1,2)=='./' then n=string.sub(n,3) end
  if is_dir and string.sub(n,-1)=='/' then n=string.sub(n,1,-2) end
  if n=='' or n=='.' then if is_dir then return '',nil end;return nil,'member' end
  if string.sub(n,1,1)=='/' then return nil,'member' end
  local parts=split(n)
  for _,part in ipairs(parts) do if part=='' or part=='.' or part=='..' then return nil,'member' end end
  for _,prefix in ipairs(M.EXCLUDED) do if starts(parts,prefix) then return n,nil end end
  for _,protected in ipairs(M.PROTECTED) do if starts(parts,protected) then return nil,'protected' end end
  return n,nil
end

-- the member rules for an archive of plain files and directories (the listing order): reason or nil.
-- members: {name=, dir=} (dir from the type column of tar -tvzf), or plain listing lines (a trailing / = directory)
function M.check_names(lines)
  local seen,config={},false
  for i,item in ipairs(lines) do
    if i>M.MAX_MEMBERS then return 'size' end
    local line,is_dir=item,nil
    if type(item)=='table' then line,is_dir=item.name,item.dir else is_dir=string.sub(item,-1)=='/' end
    local n,why=M.member_path(line,is_dir)
    if why then return why end
    if n~='' then
      if seen[n] and not (seen[n]=='f' and not is_dir) then return 'member' end
      seen[n]=is_dir and 'd' or 'f'
      if not is_dir and string.sub(n,1,11)=='etc/config/' then config=true end
    end
  end
  return (not config) and 'archive' or nil
end

local function lines_of(text)
  local out={}
  for line in string.gmatch(text or '','[^\n]+') do out[#out+1]=line end
  return out
end

-- -> code or nil or 'DEFER', details {checksum, sha256, reason}
function M.verify(d,entry,directory)
  directory=directory or M.DIRECTORY
  local path=directory..'/'..entry.file
  local raw=d.read(path,M.MAX_SIZE+1)
  if not raw then return M.DAMAGED,{reason='unreadable'} end
  if #raw==0 or #raw>M.MAX_SIZE then return M.DAMAGED,{reason='size'} end
  local digest=d.sha256(raw)
  local details={checksum='gzip',sha256=digest}
  local function damaged(reason) details.reason=reason;return M.DAMAGED,details end
  if entry.sidecar then
    local text=entry.sidecar~='other' and d.read(path..'.sha256',M.SIDECAR_MAX+1) or nil
    local sum=text and M.sidecar_digest(text,entry.file)
    if not sum then return damaged('sidecar') end
    if sum~=digest then return damaged('checksum') end
    details.checksum='sha256'
  end
  if string.sub(raw,1,2)~='\31\139' then return damaged('gzip') end
  -- a12-27 finding 3: the gzip stream itself is fine but the tar layer is not: Python's reason is 'archive' (or 'size'); Lua defers to it
  local function tar_failed() if d.gzip_ok and d.gzip_ok(path) then return M.DEFER,details end;return damaged('gzip') end
  local ok,list=d.tar_list(path)
  if not ok then return tar_failed() end
  local names=lines_of(list)
  local vok,verbose=d.tar_verbose(path)
  if not vok then return tar_failed() end
  local rows=lines_of(verbose)
  if #rows~=#names then return M.DEFER,details end
  -- G12 (alpha12-25): every verbose row must parse completely (busybox: time with seconds, GNU tar: without) as a plain
  -- file or directory without special mode bits, and name exactly the listed member; anything else -> Python decides
  local members={}
  for i,row in ipairs(rows) do
    local kind,mode,name=string.match(row,'^([-d])([-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx]) %S+%s+%d+ %d%d%d%d%-%d%d%-%d%d %d%d:%d%d:%d%d (.+)$')
    if not kind then
      kind,mode,name=string.match(row,'^([-d])([-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx][-rwx]) %S+%s+%d+ %d%d%d%d%-%d%d%-%d%d %d%d:%d%d (.+)$')
    end
    if not kind or name~=names[i] or string.find(name,' -> ',1,true) or string.find(name,' link to ',1,true) then return M.DEFER,details end
    members[i]={name=name,dir=(kind=='d')}
  end
  -- Lua decides only READY here; every member-policy refusal is left to Python (busybox and Python's tarfile can see a
  -- different member list after a lone zero block, so a refusal is decided where the archive is repacked)
  if M.check_names(members) then return M.DEFER,details end
  return nil,details
end

function M.journal_last(d,directory)
  local text=d.read((directory or M.DIRECTORY)..'/'..M.JOURNAL,262144)
  if not text then return NULL end
  local lines={}
  for line in string.gmatch(text,'[^\n]+') do lines[#lines+1]=line end
  for i=#lines,1,-1 do
    local ok,row=pcall(canon.decode,lines[i])
    if ok and type(row)=='table' and type(row.code)=='string' then
      local out=canon.object({})
      for _,k in ipairs({'time','code','file'}) do if row[k]~=nil then out[k]=row[k] end end
      return out
    end
  end
  return NULL
end

-- the durable phase record (restore_point.read_state): nil absent, false unreadable/invalid, else the table
function M.read_state(d,directory)
  local path=(directory or M.DIRECTORY)..'/'..M.STATE
  local st=d.lstat(path)
  if not st then return nil end
  if st.type~='reg' then return false end
  local text=d.read(path,4097)
  if not text or #text>4096 then return false end
  local ok,row=pcall(canon.decode,text)
  if not ok or type(row)~='table' or row.schema~=1 or not hex(row.op,32) or type(row.phase)~='string' or not PHASES[row.phase]
     or not name_parts(row.file) or not hex(row.sha256,64) or (row.stage_sha256~=nil and not hex(row.stage_sha256,64)) then
    return false
  end
  return row
end

local function other_boot(state,boot) return boot_ok(state.boot) and boot~=nil and state.boot~=boot end

-- restore_point.classify for the case without a restore marker (owner 'none'): 'none' | 'done' | 'fence'
-- (a record that carries an earlier unresolved 'previous' is left to Python: 'fence' = no answer here)
function M.classify_unowned(state,boot)
  if state==nil then return 'none' end
  if state==false or state.previous~=nil then return 'fence' end
  if state.phase=='FAILED_NO_APPLY' or PRE_APPLY[state.phase] then return 'none' end
  if APPLIED[state.phase] and other_boot(state,boot) then return 'done' end
  return 'fence'
end

-- restore_point.reboot_required
function M.reboot_required(state,boot)
  return type(state)=='table' and APPLIED[state.phase]==true and boot_ok(state.boot) and boot~=nil and state.boot==boot
end

local function current_boot(d)
  local text=d.read(M.BOOT_ID,64)
  text=text and string.match(text,'^(%S+)%s*$')
  return boot_ok(text) and text or nil
end

-- true when this side may answer: no restore marker and no unresolved phase record
function M.settled(d,opts)
  opts=opts or {}
  if d.lstat((opts.runtime or M.RUNTIME)..'/'..M.RUNNING)~=nil then return false end
  local kind=M.classify_unowned(M.read_state(d,opts.directory),opts.boot or current_boot(d))
  return kind=='none' or kind=='done'
end

-- N1 (alpha12-25) for control_request.maintenance: true when a Start/switch/test may be decided here; false when a restore
-- marker exists (Python tests the owner) or the restored settings wait for the reboot (Python refuses
-- PREINSTALL-RESTORE-REBOOT-REQUIRED). read(path) -> text|nil (raises on a symlink/oversize file, agent.read_json rules).
function M.control_settled(read,runtime,directory)
  if read((runtime or M.RUNTIME)..'/'..M.RUNNING)~=nil then return false end
  local text=read((directory or M.DIRECTORY)..'/'..M.STATE)
  if text==nil then return true end
  local ok,row=pcall(canon.decode,text)
  if not ok or type(row)~='table' then return true end   -- an unreadable record fences a restore, not a Start
  if row.previous~=nil then return false end              -- an earlier unresolved record inside: Python decides
  local boot=read(M.BOOT_ID)
  boot=boot and string.match(boot,'^(%S+)%s*$')
  return not M.reboot_required(row,boot_ok(boot) and boot or nil)
end

local function empty(arguments)
  if arguments==nil or arguments==NULL then return true end
  return type(arguments)=='table' and next(arguments)==nil
end

-- a94 B8 (A-05): the own VPN module is not off: its mode.json exists and 'mode' is anything but 'off' (unreadable = on; see py own_mode_on)
function M.own_mode_on(d,path)
  local text,no=d.read(path or M.OWN_MODE_FILE,65536)
  if text==nil then return no~=nil and no~=2 end  -- a95 F94-11: missing (ENOENT 2) = never ran = off; any other open error = on, as py
  local ok,row=pcall(canon.decode,text)
  if not ok or type(row)~='table' then return true end
  return row.mode~='off'
end

-- RPC restore_info {} (opts: directory, runtime, sysupgrade, boot, own) -> the reply, or nil (no answer: agent.py decides)
function M.info(d,arguments,opts)
  opts=opts or {}
  if not empty(arguments) then return canon.object({available=false,code='PREINSTALL-RESTORE-FIELDS'}) end
  if not M.settled(d,opts) then return nil end
  local own=opts.own
  if own==nil then own=M.own_mode_on(d) end
  local reply=canon.object({available=false,running=false,own_mode=own and true or false,last=M.journal_last(d,opts.directory)})
  local entry=M.inspect(d,opts.directory)
  if not entry then reply.code=M.NO_COPY;return reply end
  reply.file,reply.size,reply.saved,reply.count=entry.file,entry.size,entry.saved,entry.count
  local code,details=M.verify(d,entry,opts.directory)
  if code==M.DEFER then return nil end
  reply.checksum=details.checksum or NULL
  if code then reply.code=code;reply.reason=details.reason or NULL;return reply end
  reply.sha256=details.sha256
  if not d.exists(opts.sysupgrade or M.SYSUPGRADE) then reply.code=M.NO_SYSUPGRADE;return reply end
  if own then reply.code=M.OWN_ON;return reply end
  reply.available=true;reply.code=M.READY
  return reply
end

local ALLOWED={confirm=true,file=true,sha256=true,reconcile=true}
function M.fields_ok(arguments)
  if type(arguments)~='table' or arguments==NULL then return false end
  for k in pairs(arguments) do if not ALLOWED[k] then return false end end
  if arguments.confirm~=true or not name_parts(arguments.file) then return false end
  if arguments.sha256~=nil and not hex(arguments.sha256,64) then return false end
  if arguments.reconcile~=nil and type(arguments.reconcile)~='boolean' then return false end
  return true
end

-- the checks of restore_apply in their order -> code or nil (or 'DEFER'), entry, details (restore_point.refusal)
function M.refusal(d,arguments,opts)
  opts=opts or {}
  if not M.fields_ok(arguments) then return 'PREINSTALL-RESTORE-FIELDS',nil,{} end
  if opts.own then return M.OWN_ON,nil,{} end  -- a94 B8
  if opts.running then return 'PREINSTALL-RESTORE-ALREADY-RUNNING',nil,{} end
  if opts.maintenance then return 'PREINSTALL-RESTORE-MAINTENANCE',nil,{} end
  if opts.writer then return 'PREINSTALL-RESTORE-WRITER-PENDING',nil,{} end
  if opts.fence and arguments.reconcile~=true then return M.RECONCILE,nil,{} end
  local entry=M.inspect(d,opts.directory)
  if not entry then return M.NO_COPY,nil,{} end
  if entry.file~=arguments.file then return 'PREINSTALL-RESTORE-COPY-CHANGED',entry,{} end
  local code,details=M.verify(d,entry,opts.directory)
  if code then return code,entry,details end
  if arguments.sha256~=nil and arguments.sha256~=details.sha256 then return 'PREINSTALL-RESTORE-COPY-CHANGED',entry,details end
  if not d.exists(opts.sysupgrade or M.SYSUPGRADE) then return M.NO_SYSUPGRADE,entry,details end
  return nil,entry,details
end

function M.main(argv)
  if argv[1]=='call' and argv[2]=='restore_info' then
    local text=io.read('*a') or ''
    local rpc=require('rpc')
    local ok,arguments=pcall(rpc.decode_request,text)
    local reply
    if not ok then reply=canon.object({available=false,code=rpc.code_of(arguments)})
    else reply=M.info(M.router(),arguments) end
    if reply==nil then return 0 end   -- no answer: the dispatcher runs agent.py with the same request bytes
    io.write(canon.encode(reply),'\n')
    return 0
  end
  return 2
end

if arg and arg[0] and string.find(arg[0],'restore_point%.lua$') and arg[1] then os.exit(M.main(arg)) end

return M
