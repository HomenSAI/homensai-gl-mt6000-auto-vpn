-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- plain_channel.lua: the page buttons Up / Down / Bring up of one channel on plain OpenWrt (ROADMAP item 7).
-- rpcd 'homensai-vpn' method plain_channel (write ACL) runs `lua plain_channel.lua` with the request {profile, action} on
-- stdin and prints one JSON answer; when this script cannot answer (Lua or its UCI module missing: {"fallback":true} or no
-- output) the dispatcher runs agent.py, whose plain_openwrt.run applies the same rules (Python fallback).
-- Steps (lua/plain_openwrt.lua plan): WireGuard through netifd (ubus call network.interface.<name> up/down), OpenVPN through
-- the openvpn init script (start/stop/restart <instance>). On GL.iNet firmware it refuses (PLAIN-CHANNEL-GL-FIRMWARE) and
-- touches nothing: GL channels keep their own controls. No GL.iNet lock (rtp2, kmwan, vpn-client) is ever taken; one own
-- lock directory in RAM keeps two clicks from interleaving (PLAIN-CHANNEL-BUSY).
do
  local here=(debug.getinfo(1,'S').source or ''):match('^@(.*)/[^/]*$')
  if here and not package.path:find(here..'/lua/?.lua',1,true) then package.path=here..'/lua/?.lua;'..package.path end
pcall(require,'fmt_safe')  -- a13-162: string.format safe beyond int32 (before any module keeps a copy of it)
end
local json=require('cjson')
local plain=require('plain_openwrt')
local RUN='/var/run/homensai-vpn'
local LOCK=RUN..'/plain-channel.lock'

local function answer(value) io.write(json.encode(value),'\n') end
local function quote(word) return "'"..(tostring(word):gsub("'","'\\''")).."'" end
local function shell(argv)
  local parts={}
  for i,a in ipairs(argv) do parts[i]=quote(a) end
  local rc=os.execute(table.concat(parts,' ')..' >/dev/null 2>&1')
  if rc==true or rc==0 then return 0 end
  return type(rc)=='number' and rc or 1
end

local ok,body=pcall(json.decode,io.read(65536) or '')
if not ok or type(body)~='table' then answer({done=false,code='PLAIN-CHANNEL-REQUEST'});return end
local okuci,cursor=pcall(function() return require('uci').cursor() end)
if not okuci then answer({fallback=true});return end
local okr,kind,rows=pcall(plain.read_router,cursor,plain.read_file,json.null)
if not okr then answer({fallback=true});return end
answer(plain.run(body,{platform=kind,rows=rows,execute=shell,
  lock=function()
    -- a lock older than two minutes is left over from a killed run (/var/run is RAM: a reboot clears it anyway)
    shell({'find',LOCK,'-maxdepth','0','-mmin','+2','-exec','rmdir','{}',';'})
    return shell({'mkdir','-p',RUN})==0 and shell({'mkdir',LOCK})==0
  end,
  unlock=function() shell({'rmdir',LOCK}) end}))
