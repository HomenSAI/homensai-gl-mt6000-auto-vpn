-- HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
-- Stage G lab helper: prints the Lua twin's openvpn argv as JSON. usage: lua5.1 argv_lua.lua <router/ownvpn> <spec json> <run dir>
package.path=arg[1]..'/../files/usr/lib/homensai-ov/lua/?.lua;'..package.path
local json=require('cjson')
local O=require('ov_ovpn')
local a,e=O.argv(json.decode(arg[2]),arg[3])
io.write(json.encode(a or e))
