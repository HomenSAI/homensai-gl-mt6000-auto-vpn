-- alpha12-25 Python/Lua parity driver: the REAL lua/restore_point.lua M.verify / M.info with the router deps (sys.lua,
-- canon.sha256, the system tar) on a real directory. Usage: lua restore_verify_cli.lua verify DIRECTORY FILE
--                                                      lua restore_verify_cli.lua info DIRECTORY RUNTIME SYSUPGRADE
-- Prints one canonical JSON line: verify -> {code, reason, checksum}; info -> the reply or {deferred:true}.
local here=(arg[0]:match('^(.*)/[^/]*$') or '.')
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..package.path
local canon=require('canon')
local rp=require('restore_point')
local base=os.getenv('TMPDIR') or '/tmp'
canon.RUNTIME=base
local sys=require('sys')
sys.RUNTIME=base
local d=rp.router()
local NULL=canon.null
if arg[1]=='verify' then
  local entry=rp.inspect(d,arg[2])
  if not entry or entry.file~=arg[3] then io.write(canon.encode(canon.object({code='NO-ENTRY'})),'\n');os.exit(0) end
  local code,details=rp.verify(d,entry,arg[2])
  if code=='DEFER' then io.write(canon.encode(canon.object({deferred=true})),'\n');os.exit(0) end
  io.write(canon.encode(canon.object({code=code or NULL,reason=details.reason or NULL,checksum=details.checksum or NULL})),'\n')
elseif arg[1]=='info' then
  local reply=rp.info(d,canon.object({}),{directory=arg[2],runtime=arg[3],sysupgrade=arg[4]})
  if reply==nil then io.write(canon.encode(canon.object({deferred=true})),'\n')
  else io.write(canon.encode(reply),'\n') end
else
  os.exit(2)
end
