-- TODO-PERF step 4 (diagnostic cache): a cached value never hides a change. platform.cached_file (fw3.state zones,
-- vendor pin hashes, the audit pin list) by the file fingerprint with the racy and age rules; the route/rule JSON
-- reused only for a byte-identical `ip` output; own writes drop the backend caches. The same decisions as Python
-- (native_platform.cached_file) are checked in tests/test_lua_backend.py (file_cache cases).
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/harness.lua')
package.preload['sys']=function() return {} end
local canon=require('canon')
local fake=require('backend_fake')
local backend_mod=require('backend')
local platform=require('platform')
local diagnosis=require('diagnosis')
local O,A=canon.object,canon.array
local NOW=1761830400

local function fw3(zones)
  local out={'package fw3_state','config defaults',"\toption input 'ACCEPT'"}
  for _,z in ipairs(zones) do out[#out+1]='config zone';out[#out+1]="\toption name '"..z.."'" end
  return table.concat(out,'\n')..'\n'
end
local ZONES={'lan','wan','wgclient1','ovpnclient2'}
local BOARD=O({board_name='glinet,mt3000-snand',model='GL.iNet GL-MT3000',kernel='5.4.211',release=O({target='mediatek/mt7981'})})
local DATA=O({firewall_include=O({path='/usr/bin/rtp2.sh',type='script',reload='0'}),
  settings=O({plan_source_tunnel='wireguard:wgclient1',plan_target_tunnel='openvpn:ovpnclient2'})})

local function platform_world()
  local files={['/var/run/fw3.state']=fw3(ZONES),['/proc/locks']=''}
  for path in pairs(platform.PINS) do files[path]='vendor '..path end
  return {wall=NOW,clock=1000,files=files,dirs={['/var/run']={},['/proc']={}},mtimes={},inodes={}}
end
-- the four vendor pins hash to the test contents (assess compares them with PINS)
local saved_pins=platform.PINS
local function with_pins(fn)
  local pins={}
  for path in pairs(saved_pins) do pins[path]=canon.sha256('vendor '..path) end
  platform.PINS=pins
  local ok,err=pcall(fn)
  platform.PINS=saved_pins
  if not ok then error(err,0) end
end
local function has(list,code) for _,x in ipairs(list) do if x==code then return true end end;return false end
local function pass(w,seconds) w.wall=w.wall+(seconds or 2);w.clock=w.clock+(seconds or 2) end

t.test('an unchanged old fw3.state is parsed once; the assessment stays the same',function()
  with_pins(function()
    local w=platform_world();local sys=fake.new(w)
    for _=1,5 do t.eq(platform.assess(sys,BOARD,DATA),{});pass(w) end
    t.eq(sys.calls['read:/var/run/fw3.state'],1,'one read for five passes')
    for path in pairs(platform.PINS) do t.eq(sys.calls['read:'..path],1,'pin hashed once: '..path) end
  end)
end)

t.test('a changed fw3.state between passes is always seen: size, mtime, inode, type',function()
  with_pins(function()
    local w=platform_world();local sys=fake.new(w)
    t.eq(platform.assess(sys,BOARD,DATA),{});pass(w)
    -- same size, newer mtime: the selected reserve zone is gone
    w.files['/var/run/fw3.state']=fw3({'lan','wan','wgclient1','ovpnclientX'});w.mtimes['/var/run/fw3.state']=50
    t.truthy(has(platform.assess(sys,BOARD,DATA),'FW3-SELECTED-ZONE-UNVERIFIED'),'mtime change seen');pass(w)
    -- back, but replaced by rename: a new inode with the same size and mtime
    w.files['/var/run/fw3.state']=fw3(ZONES);w.inodes['/var/run/fw3.state']=99
    t.eq(platform.assess(sys,BOARD,DATA),{},'inode change seen');pass(w)
    -- a symlink in its place
    w.links['/var/run/fw3.state']=true
    t.truthy(has(platform.assess(sys,BOARD,DATA),'FW3-RUNTIME-STATE-UNVERIFIED'),'symlink seen')
    w.links['/var/run/fw3.state']=nil;pass(w)
    -- removed
    w.files['/var/run/fw3.state']=nil
    t.truthy(has(platform.assess(sys,BOARD,DATA),'FW3-RUNTIME-STATE-UNVERIFIED'),'missing seen')
  end)
end)

t.test('a12-63 F2: a zone absent from the GL firewall config has its own code (fw_zone_restore.uci_missing)',function()
  with_pins(function()
    local w=platform_world();local sys=fake.new(w)
    w.files['/var/run/fw3.state']=fw3({'lan','wan','wgclient1','ovpnclientX'});w.mtimes['/var/run/fw3.state']=60
    local real=package.loaded['fw_zone_restore']
    package.loaded['fw_zone_restore']={uci_missing=function() return {'ovpnclient1'} end}
    local got=platform.assess(sys,BOARD,DATA)
    t.truthy(has(got,'FW3-TUNNEL-ZONE-MISSING'),'missing in the config');t.truthy(not has(got,'FW3-SELECTED-ZONE-UNVERIFIED'),'not the old code')
    package.loaded['fw_zone_restore']={uci_missing=function() return {} end};pass(w)
    w.mtimes['/var/run/fw3.state']=61
    got=platform.assess(sys,BOARD,DATA)
    t.truthy(has(got,'FW3-SELECTED-ZONE-UNVERIFIED'),'in the config, not loaded: the old code');t.truthy(not has(got,'FW3-TUNNEL-ZONE-MISSING'))
    package.loaded['fw_zone_restore']=real
  end)
end)

t.test('racy: a file written within 2 s of its read is read again, so a same-second same-size rewrite is seen',function()
  with_pins(function()
    local w=platform_world();local sys=fake.new(w)
    w.mtimes['/var/run/fw3.state']=NOW  -- written in this very second
    t.eq(platform.assess(sys,BOARD,DATA),{})
    -- rewritten in the same second with the same size: the key (inode, size, mtime, ctime) is unchanged
    w.files['/var/run/fw3.state']=fw3({'lan','wan','wgclient1','ovpnclientX'})
    t.truthy(has(platform.assess(sys,BOARD,DATA),'FW3-SELECTED-ZONE-UNVERIFIED'),'the young entry was not trusted')
    t.eq(sys.calls['read:/var/run/fw3.state'],2)
    -- once the file is 2 s old the entry is trusted
    w.wall=NOW+2;platform.assess(sys,BOARD,DATA);platform.assess(sys,BOARD,DATA)
    t.eq(sys.calls['read:/var/run/fw3.state'],3)
  end)
end)

t.test('age: every derived value is recomputed at least every 30 s even with an unchanged key',function()
  local w=platform_world();local sys=fake.new(w)
  local n=0
  local function get() return platform.cached_file(sys,'x','/var/run/fw3.state',function() n=n+1;return n end) end
  t.eq(get(),1);w.clock=w.clock+29.9;t.eq(get(),1);w.clock=w.clock+0.1;t.eq(get(),2)
  w.clock=w.clock-100;t.eq(get(),3,'a clock that went back is no reuse')
end)

t.test('a failed compute leaves no entry; a missing file is never cached',function()
  local w=platform_world();local sys=fake.new(w)
  w.files['/var/run/fw3.state']='package fw3_state\nconfig zone\n'  -- invalid: no defaults, no name
  t.code('STATE-ZONE-NAME',platform.fw3_zones,sys)
  t.code('STATE-ZONE-NAME',platform.fw3_zones,sys)
  t.eq(sys.calls['read:/var/run/fw3.state'],2,'an error is read again')
  local n=0
  local function get() return platform.cached_file(sys,'gone','/nowhere',function() n=n+1;return n end) end
  t.eq(get(),1);t.eq(get(),2)
end)

t.test('a changed vendor pin is seen on the next pass; caches belong to one sys table',function()
  with_pins(function()
    local w=platform_world();local sys=fake.new(w)
    t.eq(platform.assess(sys,BOARD,DATA),{});pass(w)
    w.files['/etc/rc.common']='vendor /etc/rc.commoX';w.mtimes['/etc/rc.common']=77
    t.truthy(has(platform.assess(sys,BOARD,DATA),'VENDOR-CODE-CHANGED'))
    local other=fake.new(platform_world())
    t.eq(platform.assess(other,BOARD,DATA),{},'another router (fake) does not see the first one\'s cache')
  end)
end)

-- the backend: audit pin list, route and rule reads ------------------------------------------------------
local function backend_world()
  local w=platform_world()
  w.files['/etc/glversion']='4.11.0\n'
  w.files['/usr/bin/rtp2.sh']='rtp2';w.files['/usr/bin/setup_instance']='setup'
  w.files['/usr/lib/homensai-vpn/native-audit-hashes.json']='{\n  "/usr/bin/rtp2.sh": "'..canon.sha256('rtp2')..'",\n  "/usr/bin/setup_instance": "'..canon.sha256('setup')..'"\n}\n'
  w.files['/sys/class/net/wgclient1/ifindex']='10\n';w.files['/sys/class/net/ovpnclient2/ifindex']='11\n'
  w.ubus={['system board']=BOARD,['network.interface.wgclient1 status']=O({up=true,l3_device='wgclient1'}),
    ['network.interface.ovpnclient2 status']=O({up=true,l3_device='ovpnclient2'})}
  local routes=A({O({dst='default',dev='wgclient1',table='1001'}),O({dst='default',dev='ovpnclient2',table='1012'}),O({dst='192.168.8.0/24',dev='br-lan'})})
  local rules=A({O({priority=0,src='all',table='local'}),O({priority=6000,src='all',fwmark='0x1000',fwmask='0xf000',table='1001'}),
    O({priority=6000,src='all',fwmark='0xb000',fwmask='0xf000',table='1012'})})
  w.commands={['nft --version']={rc=0,out='nftables\n'},['ip -4 -j route show table all']={rc=0,out=canon.encode(routes)},
    ['ip -4 -j rule show']={rc=0,out=canon.encode(rules)}}
  for _,a in ipairs({'1.1.1.1','8.8.8.8','9.9.9.9'}) do
    w.commands['ip -4 -j route get '..a..' mark 4096']={rc=0,out='[{"dst":"'..a..'","dev":"wgclient1","table":"1001"}]'}
    w.commands['ip -4 -j route get '..a..' mark 45056']={rc=0,out='[{"dst":"'..a..'","dev":"ovpnclient2","table":"1012"}]'}
  end
  local sections=A({O({['.name']='global',['.anonymous']=false,['.type']='policy',enabled='1'}),O({['.name']='default',['.anonymous']=false,['.type']='default',enabled='0'}),
    O({['.name']='cfg0123ab',['.anonymous']=true,['.type']='rule',enabled='1',killswitch='1',via='wgclient1',mark='0x1000',tunnel_id='5841'}),
    O({['.name']='cfg0456cd',['.anonymous']=true,['.type']='rule',enabled='1',killswitch='1',via='ovpnclient2',mark='0xb000',tunnel_id='4192'})})
  w.scripts={['/usr/lib/homensai-vpn/native_policy.lua']=canon.encode(O({sections=sections,settings=O({plan_source='wireguard:peer_2002',
    plan_target='openvpn:40354_2020',native_order_direction='first',terms_version=require('terms'),interval='10',
    plan_source_tunnel='wireguard:wgclient1',plan_target_tunnel='openvpn:ovpnclient2'}),hnat_enable='0',ipv6='0',firewall_defaults=A({}),lan='br-lan',
    firewall_include=O({path='/usr/bin/rtp2.sh',type='script',reload='0'})}))..'\n',
    ['/usr/lib/homensai-vpn/inventory.lua']=canon.encode(O({profiles=A({
      O({id='wireguard:peer_2002',section='peer_2002',protocol='wireguard',interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1'}),
      O({id='openvpn:40354_2020',section='40354_2020',protocol='openvpn',interface='ovpnclient2',vendor_tunnel_id='openvpn:ovpnclient2'})}),
      servers=A({}),settings=O({})}))}
  w.chunks={}
  return w
end
local function measured(id,protocol,interface,mark,table_,ifindex)
  return O({id=id,protocol=protocol,interface=interface,vendor_tunnel_id=protocol..':'..interface,device=interface,mark=mark,table=table_,ifindex=ifindex})
end
local function with_backend(fn)
  local saved=diagnosis.resolve_pair
  diagnosis.resolve_pair=function()
    return {source=measured('wireguard:peer_2002','wireguard','wgclient1',4096,'1001',10),
      target=measured('openvpn:40354_2020','openvpn','ovpnclient2',45056,'1012',11),coordination=O({state='READY',code='PAIR-READY'})}
  end
  local ok,err=pcall(function()
    with_pins(function()
      local w=backend_world();local sys=fake.new(w)
      local B=backend_mod.new(sys)
      local env={run={wall=sys.wall,clock=sys.clock,lock=function(f) return f() end,fs={read=function(p) return w.files[p] end}},runtime='/run/hv',persist='/etc/hv',
        stop=function() return false end,sleep=function() end}
      B.bind(env);env.backend=B
      B.acceleration=function() return O({loaded=A({}),hnat_runtime='disabled'}) end
      fn(w,sys,B,env)
    end)
  end)
  diagnosis.resolve_pair=saved
  if not ok then error(err,0) end
end
-- counts canon.decode calls on texts that look like a route or rule dump
local function count_decodes(fn)
  local real=canon.decode
  local n=0
  canon.decode=function(text,...) if type(text)=='string' and string.find(text,'"priority"',1,true) or string.find(tostring(text),'"dst":"default"',1,true) then n=n+1 end;return real(text,...) end
  local ok,err=pcall(fn)
  canon.decode=real
  if not ok then error(err,0) end
  return n
end

t.test('fresh diagnostics: route and rule tables are read live on every call, decoded only when the text changed',function()
  with_backend(function(w,sys,B)
    local b,s=B.diagnostic();t.eq(b,{});t.truthy(s and s.vendor_identity)
    local reads=sys.calls['exec:ip'] or 0
    local n=count_decodes(function() for _=1,3 do pass(w);t.eq((B.diagnostic()),{}) end end)
    t.eq(n,0,'identical texts are not decoded again')
    t.eq((sys.calls['exec:ip'] or 0)-reads,6,'route and rule dumps still read on each of the 3 passes')
  end)
end)

t.test('a route that moved between passes is seen at once (no cached route answer)',function()
  with_backend(function(w,sys,B)
    t.eq((B.diagnostic()),{});pass(w)
    -- the reserve's default route moves to another table: its fwmark rule no longer reaches it
    w.commands['ip -4 -j route show table all'].out=canon.encode(A({O({dst='default',dev='wgclient1',table='1001'}),O({dst='default',dev='ovpnclient2',table='1013'})}))
    t.eq((B.diagnostic()),{'PROFILE-IDENTITY-CHANGED'})
  end)
end)

t.test('a rule that changed between passes is seen at once',function()
  with_backend(function(w,sys,B)
    t.eq((B.diagnostic()),{});pass(w)
    w.commands['ip -4 -j rule show'].out=canon.encode(A({O({priority=6000,src='all',fwmark='0x1000',fwmask='0xf000',table='1001'}),
      O({priority=6000,src='all',fwmark='0xc000',fwmask='0xf000',table='1012'})}))
    for _,a in ipairs({'1.1.1.1','8.8.8.8','9.9.9.9'}) do
      w.commands['ip -4 -j route get '..a..' mark 49152']={rc=0,out='[{"dst":"'..a..'","dev":"ovpnclient2","table":"1012"}]'}
    end
    t.eq((B.diagnostic()),{'PROFILE-IDENTITY-CHANGED'})
  end)
end)

t.test('a changed audit pin list or pinned program is seen on the next pass',function()
  with_backend(function(w,sys,B)
    t.eq((B.diagnostic()),{});pass(w)
    w.files['/usr/bin/setup_instance']='setuX';w.mtimes['/usr/bin/setup_instance']=60
    t.eq((B.diagnostic()),{'VENDOR-CODE-CHANGED'});pass(w)
    w.files['/usr/lib/homensai-vpn/native-audit-hashes.json']='{\n  "/usr/bin/rtp2.sh": "'..canon.sha256('rtp2')..'",\n  "/usr/bin/setup_instance": "'..canon.sha256('setuX')..'"\n}\n'
    w.mtimes['/usr/lib/homensai-vpn/native-audit-hashes.json']=61
    t.eq((B.diagnostic()),{},'the new pin list is used')
    w.files['/usr/lib/homensai-vpn/native-audit-hashes.json']='not json'
    t.eq((B.diagnostic()),{'VENDOR-CODE-UNVERIFIED'})
  end)
end)

t.test('an own write drops the backend caches: the next pass decodes the tables again',function()
  with_backend(function(w,sys,B)
    B.diagnostic();pass(w)
    B.run_write(nil,'uci',function() end)
    local n=count_decodes(function() t.eq((B.diagnostic()),{}) end)
    t.eq(n,2,'route and rule texts decoded after the write')
  end)
end)

-- idle view (R10 = TODO-PERF 4.2, R11 = TODO-PERF 4.3, owner decision 08.11.2026) -------------------------------------
local EVENTS='/run/hv/view-events'
local function proc_stat(pid,name) return pid..' ('..name..') S 1 1 1 0 -1 4194560 0 0 0 0 0 0 0 0 20 0 1 0 100 0 0 0' end
local function add_process(w,pid,cmdline)
  w.files['/proc/'..pid..'/stat']=proc_stat(pid,'x');w.files['/proc/'..pid..'/cmdline']=cmdline;w.files['/proc/'..pid..'/wchan']='0'
  local list=w.dirs['/proc'];list[#list+1]=tostring(pid)
end
local function remove_process(w,pid)
  for _,k in ipairs({'stat','cmdline','wchan'}) do w.files['/proc/'..pid..'/'..k]=nil end
  local list={};for _,x in ipairs(w.dirs['/proc']) do if x~=tostring(pid) then list[#list+1]=x end end;w.dirs['/proc']=list
end
local function proc_reads(sys)
  local n=0
  for name,c in pairs(sys.calls) do if string.find(name,'^read:/proc/%d') then n=n+c end end
  return n
end
local function dumps(sys) return sys.calls['exec:ip'] or 0 end
local function moved_reserve(w)
  w.commands['ip -4 -j route show table all'].out=canon.encode(A({O({dst='default',dev='wgclient1',table='1001'}),O({dst='default',dev='ovpnclient2',table='1013'})}))
end
local function event(w,n)  -- the hotplug listener appended n bytes; written 10 s ago (a trusted key)
  w.files[EVENTS]=string.rep('x',n);w.mtimes[EVENTS]=w.wall-10
end

t.test('idle view: idle passes reuse the route/rule tables and the quiet /proc walk; fresh diagnostics never do',function()
  with_backend(function(w,sys,B)
    add_process(w,101,'/sbin/procd\0');add_process(w,102,'/usr/sbin/dnsmasq\0-C\0')
    t.eq((B.diagnostic_idle()),{});t.eq(B.view_reused(),false,'the first idle pass reads')
    local d,p=dumps(sys),proc_reads(sys)
    for _=1,5 do pass(w,5);t.eq((B.diagnostic_idle()),{});t.eq(B.view_reused(),true) end
    t.eq(dumps(sys)-d,0,'no route/rule dump and no route get in 25 s of idle passes')
    t.eq(proc_reads(sys)-p,0,'no /proc walk in 25 s of idle passes')
    t.eq((B.diagnostic()),{});t.eq(B.view_reused(),false)
    t.eq(dumps(sys)-d,2,'a fresh diagnostic reads both tables (route get answers stay keyed by their texts)')
    t.eq(proc_reads(sys)-p,8,'and walks /proc: stat, cmdline, wchan, stat of each process')
  end)
end)

t.test('idle view: a foreign route change without any event is seen within 60 s by the idle pass',function()
  with_backend(function(w,sys,B)
    t.eq((B.diagnostic_idle()),{})
    pass(w,1);moved_reserve(w)  -- `ip route` by hand, 1 s after the read: no hotplug event
    local changed=w.clock;local seen=nil
    for _=1,40 do
      pass(w,2)  -- the Auto pass runs every 2-5 s
      local b=B.diagnostic_idle()
      if b[1]=='PROFILE-IDENTITY-CHANGED' then seen=w.clock-changed;break end
      t.eq(b,{},'a cached view only confirms what it read')
    end
    t.truthy(seen~=nil and seen<=60,'seen after '..tostring(seen)..' s')
    t.truthy(seen>=platform.VIEW_MAX_AGE-2,'the view was reused until it expired ('..tostring(seen)..' s)')
  end)
end)

t.test('idle view: a hotplug event (netifd iface / net device) makes the next idle pass read the kernel again',function()
  with_backend(function(w,sys,B)
    event(w,1)
    t.eq((B.diagnostic_idle()),{});pass(w,2)
    t.eq((B.diagnostic_idle()),{});t.eq(B.view_reused(),true)
    moved_reserve(w);event(w,2)
    t.eq((B.diagnostic_idle()),{'PROFILE-IDENTITY-CHANGED'},'seen at once');t.eq(B.view_reused(),false)
    -- the event file appears (the listener's first event) or disappears (runtime directory recreated): read again
    w.files[EVENTS]=nil;pass(w,2)
    local d=dumps(sys);B.diagnostic_idle();t.truthy(dumps(sys)>d,'a vanished event file is a change')
    -- a young key (appended within 2 s of the read) is not trusted: the next idle pass reads again
    pass(w,2);w.files[EVENTS]='xyz';w.mtimes[EVENTS]=w.wall
    B.diagnostic_idle();d=dumps(sys);pass(w,1);B.diagnostic_idle();t.truthy(dumps(sys)>d,'untrusted event key: read again')
  end)
end)

t.test('idle view: a kernel write never uses a stale view (assert_selection / apply_steps read fresh)',function()
  with_backend(function(w,sys,B,env)
    local T=require('transaction')
    add_process(w,101,'/sbin/procd\0')
    local b,s0=B.diagnostic_idle();t.eq(b,{})
    pass(w,2);t.eq((B.diagnostic_idle()),{});t.eq(B.view_reused(),true)
    -- a foreign route change that the idle view still hides
    moved_reserve(w)
    t.eq((B.diagnostic_idle()),{},'hidden from the idle pass (at most 50 s)')
    local d=dumps(sys)
    t.code('PROFILE-IDENTITY-CHANGED',T.assert_selection,env,s0)
    t.truthy(dumps(sys)>d,'the check before the write read the tables again')
  end)
end)

t.test('idle view: a vendor worker that starts while the quiet walk is cached blocks every write at once and every idle pass within 60 s',function()
  with_backend(function(w,sys,B,env)
    local T=require('transaction')
    add_process(w,101,'/sbin/procd\0')
    local b,s0=B.diagnostic_idle();t.eq(b,{})
    pass(w,1);add_process(w,555,'/bin/sh\0/usr/bin/rtp2.sh\0')  -- no lock file yet, no event
    local started=w.clock
    t.code('VENDOR-WORKER-BUSY',T.assert_selection,env,s0)
    -- the fresh walk saw work: a busy walk is never kept, the idle view starts again from a fresh walk
    t.eq((B.diagnostic_idle()),{'VENDOR-WORKER-BUSY'},'busy is never answered from a cached quiet walk')
    remove_process(w,555);pass(w,2)
    t.eq((B.diagnostic_idle()),{},'quiet again')
    pass(w,1);add_process(w,556,'/bin/sh\0/usr/bin/rtp2.sh\0');started=w.clock
    local seen=nil
    for _=1,40 do
      pass(w,2)
      if (B.diagnostic_idle())[1]=='VENDOR-WORKER-BUSY' then seen=w.clock-started;break end
    end
    t.truthy(seen~=nil and seen<=60,'idle pass saw the worker after '..tostring(seen)..' s')
  end)
end)

t.test('idle view: a busy walk is walked again on every idle pass; firewall/RTP locks are always live',function()
  with_backend(function(w,sys,B)
    add_process(w,555,'/bin/sh\0/usr/bin/rtp2.sh\0')
    t.eq((B.diagnostic_idle()),{'VENDOR-WORKER-BUSY'})
    local p=proc_reads(sys)
    pass(w,2);t.eq((B.diagnostic_idle()),{'VENDOR-WORKER-BUSY'})
    t.eq(proc_reads(sys)-p,4,'walked again')
    remove_process(w,555);pass(w,2);t.eq((B.diagnostic_idle()),{})
    pass(w,2);w.files['/tmp/run/rtp2.lock']='4242\n'
    t.eq((B.diagnostic_idle()),{'VENDOR-WORKER-BUSY'},'the RTP lock is read live with a cached quiet walk')
  end)
end)

t.test('idle view: every own write drops both views; a negative finding of a cached view is read again',function()
  with_backend(function(w,sys,B)
    add_process(w,101,'/sbin/procd\0')
    B.diagnostic_idle();pass(w,2)
    local d,p=dumps(sys),proc_reads(sys)
    B.run_write(nil,'kernel',function() end)
    B.diagnostic_idle();t.eq(B.view_reused(),false)
    t.eq(dumps(sys)-d,8,'tables (2) and route get answers (3 targets x 2 marks) read after the own write');t.eq(proc_reads(sys)-p,4,'/proc walked after the own write')
    -- the monitor already measured the moved reserve (table 1013) while the idle view still has 1012: the cached view
    -- says "changed", the kernel says "the same": no false blocker
    pass(w,2);moved_reserve(w)
    local saved=diagnosis.resolve_pair
    diagnosis.resolve_pair=function()
      return {source=measured('wireguard:peer_2002','wireguard','wgclient1',4096,'1001',10),
        target=measured('openvpn:40354_2020','openvpn','ovpnclient2',45056,'1013',11),coordination=O({state='READY',code='PAIR-READY'})}
    end
    for _,a in ipairs({'1.1.1.1','8.8.8.8','9.9.9.9'}) do
      w.commands['ip -4 -j route get '..a..' mark 45056']={rc=0,out='[{"dst":"'..a..'","dev":"ovpnclient2","table":"1013"}]'}
    end
    w.commands['ip -4 -j rule show'].out=canon.encode(A({O({priority=0,src='all',table='local'}),O({priority=6000,src='all',fwmark='0x1000',fwmask='0xf000',table='1001'}),
      O({priority=6000,src='all',fwmark='0xb000',fwmask='0xf000',table='1013'})}))
    local ok,b=pcall(B.diagnostic_idle)
    diagnosis.resolve_pair=saved
    t.truthy(ok,tostring(b));t.eq(b,{},'read again, confirmed by the kernel');t.eq(B.view_reused(),true,'the /proc walk still came from the view')
  end)
end)

t.test('idle view: shared decision rules (platform.view_reusable)',function()
  local row={events='-',trusted=true,time=1000}
  t.eq(platform.view_reusable(row,'-',1000),true)
  t.eq(platform.view_reusable(row,'-',1049.9),true)
  t.eq(platform.view_reusable(row,'-',1050),false,'50 s: read again')
  t.eq(platform.view_reusable(row,'-',999),false,'a clock that went back')
  t.eq(platform.view_reusable(row,'reg:7:1:5:5',1001),false,'another event key')
  t.eq(platform.view_reusable({events='-',trusted=false,time=1000},'-',1001),false,'an untrusted key')
  t.eq(platform.view_reusable(nil,'-',1001),false)
end)

t.run()
