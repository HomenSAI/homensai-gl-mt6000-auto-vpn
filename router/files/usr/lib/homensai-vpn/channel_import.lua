-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- channel_import.lua: the page wizard «Добавить VPN-канал» / "Add a VPN channel" (owner decision 08.11.2026).
-- rpcd 'homensai-vpn' method channel_import (write ACL) runs `lua channel_import.lua` with the request
-- {kind, name, file, username, password, check_only} on stdin and prints one JSON answer; no answer or {"fallback":true}
-- -> agent.py (vpn_import.run, the same rules). The file is checked by lua/vpn_import.lua; on plain OpenWrt the channel is
-- written under the control lock (auto-control.lock, the lock of every switching action): its files 0600 in /etc/openvpn,
-- the UCI sections, then network reload (and openvpn start). On GL.iNet firmware only check_only works: writing is refused
-- (VPN-IMPORT-GL-USE-PANEL, the GL.iNet panel adds such files itself). The answer never carries a key, certificate, user
-- name or password, and nothing of the file is logged.
do
  local here=(debug.getinfo(1,'S').source or ''):match('^@(.*)/[^/]*$')
  if here and not package.path:find(here..'/lua/?.lua',1,true) then package.path=here..'/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
end
local json=require('cjson')
local plain=require('plain_openwrt')
local v=require('vpn_import')

local function answer(value) io.write(json.encode(value),'\n') end
local function quote(word) return "'"..(tostring(word):gsub("'","'\\''")).."'" end
local function shell(argv)
  local parts={}
  for i,a in ipairs(argv) do parts[i]=quote(a) end
  local rc=os.execute(table.concat(parts,' ')..' >/dev/null 2>&1')
  if rc==true or rc==0 then return 0 end
  return type(rc)=='number' and rc or 1
end
local function exists(path) local f=io.open(path,'r');if f then f:close();return true end;return false end
local function write(path,mode,content)
  local tmp=path..'.homensai-new'
  -- created empty with mode 0600 first, so the content is never readable by anyone else
  if shell({'sh','-c','umask 077 && : > "$1" && chmod '..string.format('%o',mode)..' "$1"','sh',tmp})~=0 then return nil end
  local f=io.open(tmp,'w')
  if not f then return nil end
  local ok=f:write(content);f:close()
  if not ok or shell({'mv','-f',tmp,path})~=0 then os.remove(tmp);return nil end
  return true
end

-- the whole request, up to vpn_import.MAX_REQUEST: a legal 48 KiB file can exceed 64 KiB once JSON-escaped (fuzz finding
-- 08.11.2026: the old io.read(65536) cut it -> VPN-IMPORT-REQUEST); a longer request cannot hold a legal file
local parts,size={},0
while size<=v.MAX_REQUEST do
  local chunk=io.read(math.min(65536,v.MAX_REQUEST+1-size))
  if not chunk or chunk=='' then break end
  parts[#parts+1]=chunk;size=size+#chunk
end
if size>v.MAX_REQUEST then answer({saved=false,code='VPN-IMPORT-TOO-LARGE',line=0,detail=''});return end
local ok,body=pcall(json.decode,table.concat(parts))
if not ok or type(body)~='table' then answer({saved=false,code='VPN-IMPORT-REQUEST',line=0,detail=''});return end
local okuci,cursor=pcall(function() return require('uci').cursor() end)
if not okuci then answer({fallback=true});return end
local kind=plain.detected()
local existing={}
if kind==plain.PLAIN then
  for _,config in ipairs({'network','openvpn'}) do
    pcall(function() cursor:foreach(config,nil,function(s) existing[#existing+1]=s['.name'] end) end)
  end
end
local result,bad=v.request(body,kind,existing,json.null)
if not result then answer({saved=false,code=bad.code,line=bad.line,detail=bad.detail});return end
if not result.plan then answer({saved=false,checked=true,code=json.null,summary=result.summary});return end
local okc,control=pcall(require,'control')
if not okc then answer({fallback=true});return end
local code
local locked,err=pcall(control.lock,function()
  code=v.apply(result.plan,{exists=exists,write=write,remove=os.remove,execute=shell})
end)
if not locked then answer({saved=false,code=control.is_refused(err) and err.code or 'CONTROL-LOCK-UNAVAILABLE'});return end
if code then answer({saved=false,code=code});return end
local notice=json.null
if body.kind=='wireguard' then
  local p=io.popen('ubus -t 10 call network get_proto_handlers 2>/dev/null')
  local text=p and p:read('*a');if p then p:close() end
  local okh,handlers=pcall(json.decode,text or '')
  notice=v.proto_notice('wireguard',okh and handlers or nil) or json.null
end
answer({saved=true,code=json.null,name=body.name,summary=result.summary,notice=notice})
