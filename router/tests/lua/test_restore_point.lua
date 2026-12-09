-- R6 «Вернуть как было»: lua/restore_point.lua against the shared cases (router/tests/restore_point_cases.json, also
-- run by test_restore_point.py) with the router deps (sys.lua, canon.sha256, tar -tzf), and the CLI reply shape.
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local rp=require('restore_point')
local NULL=canon.null

local function read(path) local f=assert(io.open(path,'rb'));local t=f:read('*a');f:close();return t end
local function sh(line) local ok=os.execute(line);assert(ok==0 or ok==true,line) end
local function q(s) return "'"..s:gsub("'","'\\''").."'" end

local cases=canon.decode(read(here..'/../restore_point_cases.json')).cases
local DEFAULT='backup-20261107-101500.tar.gz'
local base=os.getenv('TMPDIR') or '/tmp'
local root=base..'/hv-restore-'..tostring(os.time())..'-'..tostring(math.random(1,1e9))
canon.RUNTIME=root  -- the sha256sum pipe of canon.lua writes its result file here
sh('mkdir -p '..q(root..'/src/etc/config')..' '..q(root..'/src/etc/other'))
sh('printf "config interface lan\\n" > '..q(root..'/src/etc/config/network'))
sh('printf "root:x:0:0\\n" > '..q(root..'/src/etc/other/passwd'))
sh('cd '..q(root..'/src')..' && tar -czf ../good.tgz etc/config && tar -czf ../noconf.tgz etc/other')

local function make(dir,name,kind)
  local path=dir..'/'..name
  local src={good='good.tgz',['good-nosum']='good.tgz',['bad-sum']='good.tgz',['bad-sidecar']='good.tgz',['other-name']='good.tgz',
    ['no-config']='noconf.tgz'}
  if src[kind] then sh('cp '..q(root..'/'..src[kind])..' '..q(path))
  elseif kind=='not-gzip' then sh('printf "not a gzip stream at all\\n" > '..q(path))
  elseif kind=='gzip-junk' then sh("yes 'this is not a tar archive at all' | head -n 40 | gzip -n > "..q(path))
  elseif kind=='truncated' then
    local size=#read(root..'/good.tgz');sh('head -c '..math.floor(size/2)..' '..q(root..'/good.tgz')..' > '..q(path))
  elseif kind=='empty' then sh(': > '..q(path)) end
  if kind=='good' or kind=='no-config' or kind=='other-name' then sh('sha256sum '..q(path)..' > '..q(path..'.sha256'))
  elseif kind=='bad-sum' then sh('printf other | sha256sum | cut -d" " -f1 > '..q(path..'.sha256'))
  elseif kind=='bad-sidecar' then sh('printf "not a checksum\\n" > '..q(path..'.sha256')) end
end

local d=rp.router()
local passed=0
for i,case in ipairs(cases) do
  local dir=root..'/c'..i
  local runtime=root..'/r'..i
  sh('mkdir -p '..q(runtime))
  if case.directory~=false then
    sh('mkdir -p '..q(dir..'/p'))
    for _,item in ipairs(case.files) do make(dir..'/p',item.name,item.kind) end
  end
  local sysupgrade=root..'/sysupgrade'..i
  if case.sysupgrade~=false then sh(': > '..q(sysupgrade)) end
  if case.running then sh(': > '..q(runtime..'/'..rp.RUNNING)) end
  local opts={directory=dir..'/p',runtime=runtime,sysupgrade=sysupgrade,own=case.own_mode==true}
  local reply=rp.info(d,canon.object({}),opts)
  if case.lua_info=='defer' then
    assert(reply==nil,case.name..': Lua must give no answer (agent.py decides)')
  else
    for k,v in pairs(case.info) do
      assert(reply[k]==v,case.name..': info.'..k..' = '..tostring(reply[k])..', expected '..tostring(v))
    end
  end
  local arguments=case.arguments or canon.object({confirm=true,file=DEFAULT})
  local code=rp.refusal(d,arguments,{directory=opts.directory,sysupgrade=sysupgrade,running=case.running,
    maintenance=case.maintenance and 'MAINTENANCE-IN-PROGRESS' or nil,writer=case.writer,own=case.own_mode==true})
  local want=case.refusal
  if want==NULL then want=nil end
  if case.lua_info=='defer' and code=='DEFER' then code=want end   -- member-policy refusals are decided by Python
  assert(code==want,case.name..': refusal '..tostring(code)..', expected '..tostring(want))
  passed=passed+1
end

-- info refuses arguments; the reply encodes canonically (null for the absent journal row)
assert(rp.info(d,canon.object({x=1})).code=='PREINSTALL-RESTORE-FIELDS')
local empty=rp.info(d,canon.object({}),{directory=root..'/none',runtime=root..'/none'})
assert(string.find(canon.encode(empty),'"last":null',1,true) and empty.code=='PREINSTALL-RESTORE-NO-COPY',canon.encode(empty))
-- the journal's newest row is shown
sh('mkdir -p '..q(root..'/j'))
sh("printf '%s\\n%s\\n' '{\"code\":\"PREINSTALL-RESTORE-STARTED\",\"file\":\"a\",\"time\":1}' '{\"code\":\"PREINSTALL-RESTORE-FAILED\",\"file\":\"a\",\"time\":2,\"reason\":\"x\"}' > "..q(root..'/j/'..rp.JOURNAL))
local last=rp.journal_last(d,root..'/j')
assert(last.code=='PREINSTALL-RESTORE-FAILED' and last.time==2 and last.reason==nil)
-- a94 B8: the module's mode file (own_mode_on): missing = off, 'off' = off, anything else (or unreadable) = on
sh('mkdir -p '..q(root..'/m'))
local function mode_file(text) sh('printf %s '..q(text)..' > '..q(root..'/m/mode.json')) end
assert(rp.own_mode_on(d,root..'/m/none.json')==false)
for _,c in ipairs({{'{"mode":"off"}',false},{'{"mode":"on"}',true},{'{"mode":"restoring"}',true},{'{"mode":"enabling"}',true},
    {'not json',true},{'[1]',true},{'{}',true}}) do
  mode_file(c[1])
  assert(rp.own_mode_on(d,root..'/m/mode.json')==c[2],'own_mode_on '..c[1])
end
sh('rm -rf '..q(root))
print('test_restore_point.lua: '..(passed+4)..' tests OK')
