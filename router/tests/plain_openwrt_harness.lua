-- Plain OpenWrt harness for router/tests/test_plain_openwrt.py (Lua 5.1 with cjson):
--   lua5.1 plain_openwrt_harness.lua <lib dir> inventory plain|gl   -> inventory.lua's JSON on a fake router
--   lua5.1 plain_openwrt_harness.lua <lib dir> binding plain|gl     -> probe.route_binding of 'wg0' as JSON
--   lua5.1 plain_openwrt_harness.lua <lib dir> channel plain|gl <request json> [fail|busy] -> plain_openwrt.run + commands
-- The fake router: UCI sections of a stock OpenWrt 23.05 (WireGuard wg0 with a peer, an OpenVPN client on tun0 with its
-- netifd interface) next to GL.iNet profile sections; the platform files decide which reader counts.
local lib,mode,kind=arg[1],arg[2],arg[3]
package.path=lib..'/lua/?.lua;'..package.path
local json=require('cjson')
local FILES={['/etc/openwrt_release']="DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='23.05.5'\n",
  ['/etc/openvpn/office.ovpn']='client\nremote REMOTE_SENTINEL 1194\ndev tun0\n<key>\nKEY_SENTINEL\n</key>\n'}
if kind=='gl' then FILES['/etc/glversion']='4.11.0\n' end
local DATA={
  network={{['.name']='lan',['.type']='interface',proto='static',device='br-lan'},
           {['.name']='wg0',['.type']='interface',proto='wireguard',private_key='PRIVATE_KEY_SENTINEL'},
           {['.name']='cfg01',['.type']='wireguard_wg0',description='Provider A',public_key='PUBLIC_KEY_SENTINEL',endpoint_host='ENDPOINT_SENTINEL'},
           {['.name']='vpn_ovpn',['.type']='interface',proto='none',device='tun0'},
           {['.name']='wgclient1',['.type']='interface',proto='wgclient',config='peer_56'}},
  wireguard={{['.name']='peer_56',name='Backup',group_id='90',private_key='PRIVATE_KEY_SENTINEL'}},
  openvpn={{['.name']='custom_config',['.type']='openvpn',enabled='0',config='/etc/openvpn/my-vpn.conf'},
           {['.name']='office',['.type']='openvpn',enabled='1',config='/etc/openvpn/office.ovpn'}},
  homensai_vpn={{['.name']='main',['.type']='main',enabled='1',monitor_only='1'}},
}
package.preload['uci']=function()
  return {cursor=function() return {foreach=function(_,package_,type_,fn)
    for _,s in ipairs(DATA[package_] or {}) do if not type_ or type_==s['.type'] then fn(s) end end
  end} end}
end
local plain=require('plain_openwrt')
plain.read_file=function(path) return FILES[path] end

if mode=='inventory' then
  dofile(lib..'/inventory.lua')
elseif mode=='binding' then
  local probe=require('probe')
  local routes={{dst='default',dev='eth1',table='main'},{dst='10.7.0.0/24',dev='wg0',table='main'}}
  local seen={}
  local runner={platform=(kind=='gl' and 'gl' or 'plain-openwrt'),
    command=function(name,a,b)
      seen[#seen+1]=name..(a and (' '..a) or '')..(b and (' '..b) or '')
      if name=='iface_status' then return json.encode({up=true,l3_device='wg0',proto='wireguard'}) end
      if name=='routes' then return json.encode(routes) end
      if name=='rules' then return '[]' end
      if name=='route_get_oif' then return json.encode({{dst=a,dev=b,prefsrc='10.7.0.2'}}) end
      return nil,'unexpected '..name
    end,
    sysfs=function(device,key) return device=='wg0' and key=='ifindex' and '7' or nil end}
  local b=probe.route_binding(runner,'wg0')
  print(json.encode({binding=b,commands=seen,valid=probe.binding_valid(b)}))
elseif mode=='channel' then
  -- plain_openwrt.run on this fake router, with a recording executor (plain_channel.lua wires the real shell and lock)
  local ran,locked={},0
  local platform_,rows=plain.read_router(require('uci').cursor(),plain.read_file,json.null)
  local answer=plain.run(json.decode(arg[4]),{platform=platform_,rows=rows,
    execute=function(argv) ran[#ran+1]=table.concat(argv,' ');return (arg[5]=='fail') and 1 or 0 end,
    lock=function() if arg[5]=='busy' then return false end;locked=locked+1;return true end,
    unlock=function() locked=locked-1 end})
  print(json.encode({answer=answer,ran=ran,locked=locked}))
end
