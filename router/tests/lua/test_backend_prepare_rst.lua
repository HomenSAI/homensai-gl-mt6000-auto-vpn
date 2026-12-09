-- backend.lua on a fake router (backend_fake.lua): disable_acceleration (F-44, the Lua twin of
-- native_switch.disable_acceleration, same steps/record/codes; tests/test_native_switch.py has the Python side)
-- and the wiring of the expert opt-in active TCP reset into backend.flow_reset (R16; the decision cases are the
-- shared tests/flow_reset_cases.json in test_auto_flow_reset.lua / test_flow_reset.py).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
package.preload['sys']=function() return {} end
local canon=require('canon')
local fake=require('backend_fake')
local backend_mod=require('backend')
local platform=require('platform')

local O,A=canon.object,canon.array
local HOOK='/sys/kernel/debug/hnat/hook_toggle'
local RECORD='/etc/hv/acceleration-prepare.json'
local REQUEST='off-'..string.rep('a',32)
local INVENTORY=canon.encode(O({profiles=A({
  O({id='wireguard:peer_2002',section='peer_2002',protocol='wireguard',name='WG',interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1',administrative_state='enabled'}),
  O({id='openvpn:40354_2020',section='40354_2020',protocol='openvpn',name='OV',interface='ovpnclient2',vendor_tunnel_id='openvpn:ovpnclient2',administrative_state='enabled'})}),
  servers=A({}),settings=O({history_days=5}),native_candidates=O({}),wan_interfaces=A({'wan'})}))

-- world(opts): modules = loaded kernel modules (/sys/module/<m>), hook = hook_toggle text or nil (no debugfs file),
-- hnat_enable, defaults = firewall defaults sections; every command is recorded in w.ran
local function world(opts)
  opts=opts or {}
  local w={wall=1761830400,clock=1000,runtime='/run/hv',files={},dirs={['/sys/kernel/debug']={}},links={},ran={},
    ubus={},commands={},chunks={},mtimes={}}
  for _,m in ipairs(opts.modules or {}) do w.dirs['/sys/module/'..m]={} end
  if opts.hook then w.files[HOOK]=opts.hook end
  w.scripts={['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(O({sections=A({}),settings=O({}),
    firewall_defaults=A(opts.defaults or {}),hnat_enable=opts.hnat_enable or '0'}))..'\n',
    ['/usr/lib/homensai-vpn/inventory.lua']=INVENTORY}
  w.handler=function(argv,o)
    local line=table.concat(argv,' ')
    w.ran[#w.ran+1]=line
    if opts.reply and opts.reply[line] then return opts.reply[line](argv,o) end
    if argv[1]=='dmesg' then return 0,'' end
    if argv[1]=='rmmod' then w.dirs['/sys/module/'..argv[2]]=nil;return 0,'' end
    if line=='/etc/init.d/shortcut-fe stop' and opts.stop_unloads then w.dirs['/sys/module/shortcut_fe']=nil end
    return 0,''
  end
  return w
end
local function backend(w)
  local sys=fake.new(w)
  local B=backend_mod.new(sys)
  local env={run={wall=sys.wall,clock=sys.clock,fs={read=function(p) return w.files[p] end,write_atomic=function(p,text) w.files[p]=text end}},
    runtime='/run/hv',persist='/etc/hv'}
  B.bind(env);env.backend=B
  platform.forget_acceleration()
  return B,sys,env
end
local function ran(w,line) for _,l in ipairs(w.ran) do if l==line then return true end end;return false end
local function count(w,prefix) local n=0;for _,l in ipairs(w.ran) do if string.sub(l,1,#prefix)==prefix then n=n+1 end end;return n end
-- the real platform.acceleration reads the hook file: the fake kernel answers 'disabled' once '0' was written
local function hook_kernel(w,B)
  local real=B.acceleration
  B.acceleration=function()
    local value=real()
    if w.files[HOOK]=='0\n' then value.hnat_runtime='disabled' end
    return value
  end
end

t.test('F-44: the Lua backend has the preparation (auto.lua no longer refuses it as unavailable)',function()
  local B=backend(world())
  t.eq(type(B.disable_acceleration),'function')
end)

t.test('F-44: only an explicit bounded request; nothing runs for anything else',function()
  local w=world();local B=backend(w)
  for _,bad in ipairs({'','off; reboot','off-'..string.rep('A',32),'off-'..string.rep('a',31),'off-'..string.rep('a',33),'xoff-'..string.rep('a',32),5}) do
    t.code('INVALID-ACCELERATION-REQUEST',B.disable_acceleration,bad)
  end
  t.eq(#w.ran,0,'no command');t.eq(w.files[RECORD],nil,'no record')
end)

t.test('F-44: stock services, the runtime hook, a record; the same request is done once',function()
  local w=world({modules={'mtkhnat','shortcut_fe'},hook='enabled\n',hnat_enable='1',stop_unloads=true,
    defaults={O({['.name']='defaults',flow_offloading='1',flow_offloading_hw='0'})}})
  w.files['/etc/init.d/shortcut-fe']='#!/bin/sh\n';w.files['/etc/init.d/mtkhnat']='#!/bin/sh\n'
  local B=backend(w);hook_kernel(w,B)
  local result=B.disable_acceleration(REQUEST)
  t.eq(result.phase,'DONE');t.eq(result.request,REQUEST);t.eq(result.attempts,1)
  t.eq(result.before.hnat_enable,'1');t.eq(result.before.acceleration.loaded,{'mtkhnat','shortcut_fe'})
  t.eq(result.before.firewall_defaults,{O({['.name']='defaults',flow_offloading='1',flow_offloading_hw='0'})})
  t.eq(result.after.loaded,{'mtkhnat'},'mtkhnat stays: its hook is off');t.eq(result.after.hnat_runtime,'disabled')
  for _,line in ipairs({'uci set mtkhnat.global.enable=0','uci commit mtkhnat','uci set firewall.defaults.flow_offloading=0','uci commit firewall',
    '/etc/init.d/firewall reload','/etc/init.d/shortcut-fe stop','/etc/init.d/mtkhnat reload'}) do t.truthy(ran(w,line),line) end
  t.truthy(not ran(w,'/etc/init.d/mtkhnat stop'),'the verified hook keeps the mtkhnat service')
  t.truthy(not ran(w,'uci set firewall.defaults.flow_offloading_hw=0'),'only keys that are 1')
  t.eq(w.files[HOOK],'0\n','hook_toggle written')
  t.eq(count(w,'rmmod'),0,'stopping shortcut-fe unloaded it; mtkhnat is verified off by its hook: no rmmod')
  local record=canon.decode(w.files[RECORD])
  t.eq(record.phase,'DONE');t.eq(record.step,'read-runtime-hook');t.eq(record.request,REQUEST)
  local before=#w.ran
  t.eq(B.disable_acceleration(REQUEST).phase,'DONE');t.eq(#w.ran,before,'DONE is kept: no command again')
end)

t.test('F-44: every check reads the kernel fresh (the 60 s cache would still show the unloaded module)',function()
  -- no debugfs hook: shortcut_fe and mtkhnat go by plain rmmod; with the cached read the final check would refuse
  local w=world({modules={'mtkhnat','shortcut_fe'}})
  w.dirs['/sys/kernel/debug']=nil;w.files['/etc/init.d/mtkhnat']='#!/bin/sh\n'
  local B=backend(w)
  local result=B.disable_acceleration(REQUEST)
  t.eq(result.phase,'DONE');t.eq(result.after.loaded,{})
  t.truthy(ran(w,'rmmod shortcut_fe'));t.truthy(ran(w,'/etc/init.d/mtkhnat stop'));t.truthy(ran(w,'rmmod mtkhnat'))
  for _,l in ipairs(w.ran) do t.truthy(not string.find(l,' %-f'),'never forced: '..l);t.truthy(string.sub(l,1,5)~='mount','no mount') end
  t.eq(canon.decode(w.files[RECORD]).step,'unload-unused-mtkhnat')
end)

t.test('F-44: a required step that fails is STEP-FAILED, one over its bound TIMEOUT; the record names the step',function()
  local w=world({hnat_enable='1',reply={['uci set mtkhnat.global.enable=0']=function() return 1,'' end}})
  local B=backend(w)
  t.code('ACCELERATION-PREPARE-STEP-FAILED',B.disable_acceleration,REQUEST)
  local r=canon.decode(w.files[RECORD]);t.eq(r.phase,'STARTED');t.eq(r.step,'vendor-config');t.eq(r.attempts,1)
  local w2=world({modules={'shortcut_fe'},reply={['rmmod shortcut_fe']=function() return 143,'' end}})
  local B2=backend(w2)
  t.code('ACCELERATION-PREPARE-TIMEOUT',B2.disable_acceleration,REQUEST)
  t.eq(canon.decode(w2.files[RECORD]).step,'unload-unused-shortcut_fe')
end)

t.test('F-44: a failing optional stock service step is not a failure (the kernel state decides)',function()
  local w=world({modules={'shortcut_fe'},reply={['/etc/init.d/shortcut-fe stop']=function() return 1,'' end}})
  w.files['/etc/init.d/shortcut-fe']='#!/bin/sh\n'
  local B=backend(w)
  t.eq(B.disable_acceleration(REQUEST).phase,'DONE');t.truthy(ran(w,'rmmod shortcut_fe'))
end)

t.test('F-44: at most 3 attempts per request; a new request starts again',function()
  local w=world();local B=backend(w)
  w.files[RECORD]=canon.encode(O({request=REQUEST,phase='STARTED',attempts=3}))
  t.code('ACCELERATION-PREPARE-ATTEMPT-LIMIT',B.disable_acceleration,REQUEST);t.eq(#w.ran,0)
  local other='off-'..string.rep('b',32)
  t.eq(B.disable_acceleration(other).attempts,1)
end)

t.test('F-44: unsafe paths and names are refused, a module that stays is unverified',function()
  local w=world({hook='enabled\n'});w.links['/sys/kernel/debug']=true
  t.code('UNEXPECTED-DEBUGFS-PATH',backend(w).disable_acceleration,REQUEST)
  local w2=world({defaults={O({['.name']='bad;name',flow_offloading='1'})}})
  t.code('UNSAFE-FIREWALL-SECTION',backend(w2).disable_acceleration,REQUEST)
  local w3=world({modules={'shortcut_fe'},reply={['rmmod shortcut_fe']=function() return 0,'' end}})
  t.code('SFE-DISABLE-UNVERIFIED',backend(w3).disable_acceleration,REQUEST)
  local w4=world({modules={'mtkhnat'},hook='enabled\n'});w4.plain_fail=true
  t.code('ACCELERATION-PREPARE-STEP-FAILED',backend(w4).disable_acceleration,REQUEST)
  local w5=world({modules={'mtkhnat'},reply={['rmmod mtkhnat']=function() return 0,'' end}});w5.dirs['/sys/kernel/debug']=nil
  t.code('HNAT-DISABLE-UNVERIFIED',backend(w5).disable_acceleration,REQUEST)
end)

-- R16 wiring ---------------------------------------------------------------------------------------------------
local TCP='tcp      6 299 ESTABLISHED src=192.168.12.188 dst=1.1.1.1 sport=41001 dport=443 src=1.1.1.1 dst=10.5.0.2 sport=443 dport=41001 [ASSURED] mark=0 use=1\n'
local function rst_world(config)
  local scripts,opts_seen={},{}
  local w=world({reply={['conntrack -D -f ipv4 --reply-dst 10.5.0.2 --src-nat']=function() return 0,TCP end}})
  w.files['/etc/config/homensai_vpn']=config
  w.ubus['network.interface.wgclient1 status']=O({up=true,l3_device='wgclient1',['ipv4-address']=A({O({address='10.5.0.2',mask=32})})})
  w.ubus['network.interface.ovpnclient2 status']=O({up=true,l3_device='ovpnclient2',['ipv4-address']=A({O({address='10.100.0.2',mask=32})})})
  local inner=w.handler
  w.handler=function(argv,o)
    if argv[1]=='nft' then
      w.ran[#w.ran+1]=table.concat(argv,' ');scripts[#scripts+1]={argv=argv,text=w.files[argv[3]]};opts_seen[#opts_seen+1]=o
      return 0,''
    end
    return inner(argv,o)
  end
  return w,scripts,opts_seen
end

t.test('R16: with the opt-in, one bounded nft batch from a private RAM file that is removed afterwards',function()
  local w,scripts,o=rst_world("config main 'main'\n\toption flow_reset_rst '1'\n")
  local B=backend(w)
  local result=B.flow_reset('wireguard:peer_2002','openvpn:40354_2020')
  t.eq(result.code,'FLOW-RESET-DONE');t.eq(result.rst,'FLOW-RESET-RST-DONE');t.eq(result.armed,1)
  t.eq(#scripts,1);t.eq(scripts[1].argv[1],'nft');t.eq(scripts[1].argv[2],'-f')
  t.truthy(string.find(scripts[1].argv[3],'^/run/hv/rst%-'),'RAM directory')
  t.truthy(string.find(scripts[1].text,'add element inet homensai_vpn_rst stale { 192.168.12.188 . 1.1.1.1 . 41001 . 443 }',1,true))
  t.eq(o[1].timeout,2);t.eq(w.files[scripts[1].argv[3]],nil,'file removed')
end)

t.test('R16: by default no nft batch runs at all (same as before)',function()
  local w,scripts=rst_world("config main 'main'\n")
  local result=backend(w).flow_reset('wireguard:peer_2002','openvpn:40354_2020')
  t.eq(result.code,'FLOW-RESET-DONE');t.eq(result.rst,nil);t.eq(#scripts,0);t.eq(count(w,'nft'),0)
end)

t.test('rst_off: our reset table is deleted, a missing or foreign one is left alone, nothing raises',function()
  local LIST='nft list table inet homensai_vpn_rst'
  local w=world({reply={[LIST]=function() return 0,'table inet homensai_vpn_rst { comment "homensai-owned-rst" }' end}})
  local B=backend(w)
  t.eq(B.rst_off(),'removed');t.truthy(ran(w,'nft delete table inet homensai_vpn_rst'))
  local w2=world({reply={[LIST]=function() return 1,'' end}})
  t.eq(backend(w2).rst_off(),'absent');t.eq(ran(w2,'nft delete table inet homensai_vpn_rst'),false)
  local w3=world({reply={[LIST]=function() return 0,'table inet homensai_vpn_rst { }' end}})
  t.eq(backend(w3).rst_off(),'foreign');t.eq(ran(w3,'nft delete table inet homensai_vpn_rst'),false)
  local w4=world({reply={[LIST]=function() error('boom') end}})
  t.eq(backend(w4).rst_off(),'failed')
end)

t.run()
