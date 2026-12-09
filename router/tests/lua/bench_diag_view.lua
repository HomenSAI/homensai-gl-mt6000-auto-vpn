-- Idle view (R10 = TODO-PERF 4.2, R11 = TODO-PERF 4.3, owner decision 08.11.2026): /proc and `ip` reads of one simulated
-- idle hour of the Auto supervisor, before (every diagnostic fresh, the code up to d813f80f) and after (the idle pass uses
-- backend.diagnostic_idle). Offline: the fake GL-MT3000 of bench_diagnostic.lua (backend_fake.lua), nothing changes but the
-- clock and the hotplug event file.
--   lua5.1 router/tests/lua/bench_diag_view.lua [pass_seconds] [event_every_seconds] [processes] [routes]
-- One Auto pass = two diagnostics (pair.reapply_missing_policy and the main one of pair.tick). Counted: the walks of /proc
-- (sys.dir('/proc')), the reads of /proc/<pid>/* (stat twice, cmdline, wchan per live user process; kernel threads
-- stop after stat), the `ip` processes (route/rule dumps, route get) and os.clock() of the Lua work.
local here=(arg and arg[0] and arg[0]:match('^(.*)/[^/]*$')) or '.'
package.path=here..'/../../files/usr/lib/homensai-vpn/lua/?.lua;'..here..'/?.lua;'..package.path
package.preload['sys']=function() return {} end
local canon=require('canon')
canon.configure({runtime=os.getenv('HOMENSAI_TEST_RUNTIME') or '/tmp'})
local fake=require('backend_fake')
local backend_mod=require('backend')
local platform=require('platform')

local pass_seconds=tonumber(arg[1]) or 5
local event_every=tonumber(arg[2]) or 300
local nproc=tonumber(arg[3]) or 80
local nroutes=tonumber(arg[4]) or 400
local HOUR=3600
local O,A=canon.object,canon.array
local NOW=1761830400

local function fw3_state()
  local out={'package fw3_state','','config defaults',"\toption input 'ACCEPT'","\toption output 'ACCEPT'","\toption forward 'REJECT'","\toption flow_offloading '0'",''}
  for _,z in ipairs({'lan','wan','guest','wgclient1','ovpnclient2'}) do
    out[#out+1]="config zone '"..z.."'"
    out[#out+1]="\toption name '"..z.."'"
    out[#out+1]="\toption input 'ACCEPT'"
    out[#out+1]="\toption output 'ACCEPT'"
    out[#out+1]="\toption forward '"..(z=='lan' and 'ACCEPT' or 'REJECT').."'"
    out[#out+1]="\tlist network '"..z.."'"
    out[#out+1]="\tlist device 'br-"..z.."' # runtime"
    out[#out+1]=''
  end
  for i=1,12 do
    out[#out+1]="config ipset 'set"..i.."'"
    out[#out+1]="\toption name 'gl_set_"..i.."'"
    out[#out+1]="\tlist match 'dest_ip'"
    out[#out+1]="\toption family 'ipv4'"
    out[#out+1]=''
  end
  return table.concat(out,'\n')
end

local function routes()
  local rows={
    O({dst='default',gateway='192.168.1.1',dev='eth0',protocol='static',flags=A({})}),
    O({dst='default',dev='wgclient1',table='1001',scope='link',flags=A({})}),
    O({dst='default',dev='ovpnclient2',table='1012',scope='link',flags=A({})})}
  local i=0
  while #rows<nroutes do
    i=i+1
    local t=({'local','main','1001','1012'})[i%4+1]
    rows[#rows+1]=O({type=t=='local' and (i%3==0 and 'broadcast' or 'local') or canon.null,dst=string.format('10.%d.%d.0/24',math.floor(i/250)%250,i%250),
      dev=({'br-lan','eth0','wgclient1','ovpnclient2'})[i%4+1],table=t,protocol='kernel',scope='link',prefsrc='192.168.8.1',flags=A({})})
    if rows[#rows].type==canon.null then rows[#rows].type=nil end
  end
  return canon.encode(A(rows))
end
local RULES=canon.encode(A({O({priority=0,src='all',table='local'}),O({priority=6000,src='all',fwmark='0x1000',fwmask='0xf000',table='1001'}),
  O({priority=6000,src='all',fwmark='0xb000',fwmask='0xf000',table='1012'}),O({priority=32766,src='all',table='main'}),O({priority=32767,src='all',table='default'})}))

local function policy_text()
  local function rule(name,idx,via,mark,extra)
    local r=O({['.name']=name,['.anonymous']=true,['.type']='rule',['.index']=idx,enabled='1',killswitch='1',via=via,mark=mark,tunnel_id=tostring(idx*1000),options_in_used='0'})
    for k,v in pairs(extra) do r[k]=v end
    return r
  end
  local sections=A({O({['.name']='global',['.anonymous']=false,['.type']='policy',enabled='1'}),O({['.name']='default',['.anonymous']=false,['.type']='default',enabled='0'}),
    rule('cfg0123ab',2,'wgclient1','0x1000',{via_type='wireguard',peer_id='2002'}),rule('cfg0456cd',3,'ovpnclient2','0xb000',{via_type='openvpn',group_id='40354',client_id='2020'}),
    O({['.name']='gl_process_vpn',['.anonymous']=false,['.type']='rule_process',enabled='1',from_type='process_gid',via='wgclient1',mark='0x1000',tunnel_id='10100'})})
  return canon.encode(O({sections=sections,settings=O({plan_source='wireguard:peer_2002',plan_target='openvpn:40354_2020',native_order_direction='first',
    terms_version=require('terms'),interval='10',plan_source_tunnel='wireguard:wgclient1',plan_target_tunnel='openvpn:ovpnclient2'}),
    firewall_defaults=A({}),hnat_enable='0',ipv6='0',lan='br-lan',firewall_include=O({path='/usr/bin/rtp2.sh',type='script',reload='0'})}))..'\n'
end
local INVENTORY=canon.encode(O({profiles=A({
  O({id='wireguard:peer_2002',section='peer_2002',protocol='wireguard',name='WG',interface='wgclient1',vendor_tunnel_id='wireguard:wgclient1',administrative_state='enabled'}),
  O({id='openvpn:40354_2020',section='40354_2020',protocol='openvpn',name='OV',interface='ovpnclient2',vendor_tunnel_id='openvpn:ovpnclient2',administrative_state='enabled'})}),
  servers=A({}),settings=O({history_days=5}),native_candidates=A({}),wan_interfaces=A({'wan'})}))

local function world()
  local files={['/etc/glversion']='4.11.0\n',['/var/run/fw3.state']=fw3_state(),['/proc/locks']='1: POSIX  ADVISORY  WRITE 1234 00:0f:4321 0 EOF\n',
    ['/tmp/sysinfo/board_name']='glinet,mt3000-snand\n'}
  local audit={}
  for path in pairs(platform.PINS) do files[path]=string.rep('#!/bin/sh\n# vendor '..path..'\n',400) end
  for _,path in ipairs({'/usr/bin/rtp2.sh','/usr/bin/setup_instance','/usr/bin/vendor_a','/usr/bin/vendor_b','/usr/bin/vendor_c','/usr/bin/vendor_d'}) do
    files[path]=string.rep('#!/bin/sh\n# '..path..'\n',300);audit[#audit+1]=string.format('  "%s": "%s"',path,canon.sha256(files[path]))
  end
  files['/usr/lib/homensai-vpn/native-audit-hashes.json']='{\n'..table.concat(audit,',\n')..'\n}\n'
  files['/sys/class/net/wgclient1/ifindex']='10\n';files['/sys/class/net/ovpnclient2/ifindex']='11\n'
  local pids={}
  for pid=1,nproc+40 do
    local name=tostring(pid);pids[#pids+1]=name
    local kthread=pid>nproc
    local comm=kthread and 'kworker/'..pid or ({'procd','ubusd','netifd','dnsmasq','odhcpd','uhttpd','nginx','lua','crond','dropbear'})[pid%10+1]
    local flags=kthread and '2129984' or '4194560'
    files['/proc/'..name..'/stat']=name..' ('..comm..') S 1 '..name..' '..name..' 0 -1 '..flags..' 120 0 0 0 5 3 0 0 20 0 1 0 '..(1000+pid)..' 1234567 300 4294967295 1 1 0 0 0 0 0 4096 0 0 0 0 17 0 0 0 0 0 0\n'
    files['/proc/'..name..'/cmdline']='/usr/sbin/'..comm..'\0-f\0/etc/config/'..comm..'\0'
    files['/proc/'..name..'/wchan']='do_epoll_wait'
  end
  local ok_status=O({profiles=A({}),samples=A({})})
  return {wall=NOW,clock=1000,runtime='/run/hv',files=files,
    dirs={['/var/run']={'fw3.state','dnsmasq'},['/proc']=pids},
    ubus={['system board']=O({board_name='glinet,mt3000-snand',model='GL.iNet GL-MT3000',kernel='5.4.211',release=O({target='mediatek/mt7981'})}),
          ['network.interface.wgclient1 status']=O({up=true,l3_device='wgclient1'}),['network.interface.ovpnclient2 status']=O({up=true,l3_device='ovpnclient2'})},
    commands={['nft --version']={rc=0,out='nftables\n'},['ip -4 -j route show table all']={rc=0,out=routes()},['ip -4 -j rule show']={rc=0,out=RULES},
      ['ip -4 -j route get 1.1.1.1 mark 4096']={rc=0,out='[{"dst":"1.1.1.1","dev":"wgclient1","table":"1001"}]'},
      ['ip -4 -j route get 8.8.8.8 mark 4096']={rc=0,out='[{"dst":"8.8.8.8","dev":"wgclient1","table":"1001"}]'},
      ['ip -4 -j route get 9.9.9.9 mark 4096']={rc=0,out='[{"dst":"9.9.9.9","dev":"wgclient1","table":"1001"}]'},
      ['ip -4 -j route get 1.1.1.1 mark 45056']={rc=0,out='[{"dst":"1.1.1.1","dev":"ovpnclient2","table":"1012"}]'},
      ['ip -4 -j route get 8.8.8.8 mark 45056']={rc=0,out='[{"dst":"8.8.8.8","dev":"ovpnclient2","table":"1012"}]'},
      ['ip -4 -j route get 9.9.9.9 mark 45056']={rc=0,out='[{"dst":"9.9.9.9","dev":"ovpnclient2","table":"1012"}]'}},
    scripts={['/usr/lib/homensai-vpn/native_policy.lua']=policy_text(),['/usr/lib/homensai-vpn/inventory.lua']=INVENTORY},chunks={},mtimes={},
    status=ok_status}
end

-- The monitor's freshness proof (diagnosis.resolve_pair over status.json) is replaced by a READY pair equal to the
-- live bindings: it is not part of this step, and without it the diagnostic stops before the route reads.
local diagnosis=require('diagnosis')
diagnosis.resolve_pair=function()
  local function row(id,protocol,interface,device,mark,table_,ifindex)
    return O({id=id,protocol=protocol,interface=interface,vendor_tunnel_id=protocol..':'..interface,device=device,mark=mark,table=table_,ifindex=ifindex})
  end
  return {source=row('wireguard:peer_2002','wireguard','wgclient1','wgclient1',4096,'1001',10),
    target=row('openvpn:40354_2020','openvpn','ovpnclient2','ovpnclient2',45056,'1012',11),coordination=O({state='READY',code='PAIR-READY'})}
end

local diagnosis=require('diagnosis')
diagnosis.resolve_pair=function()
  local function row(id,protocol,interface,device,mark,table_,ifindex)
    return O({id=id,protocol=protocol,interface=interface,vendor_tunnel_id=protocol..':'..interface,device=device,mark=mark,table=table_,ifindex=ifindex})
  end
  return {source=row('wireguard:peer_2002','wireguard','wgclient1','wgclient1',4096,'1001',10),
    target=row('openvpn:40354_2020','openvpn','ovpnclient2','ovpnclient2',45056,'1012',11),coordination=O({state='READY',code='PAIR-READY'})}
end

local EVENTS='/run/hv/view-events'
local last_blockers=''
local function run(idle)
  local w=world()
  -- the four vendor pins are the hashes of the fake files: an idle router without any blocker
  local pins={};for path in pairs(platform.PINS) do pins[path]=canon.sha256(w.files[path]) end;platform.PINS=pins
  local sys=fake.new(w)
  local walks=0
  local dir=sys.dir
  sys.dir=function(path) if path=='/proc' then walks=walks+1 end;return dir(path) end
  local B=backend_mod.new(sys)
  local env={run={wall=sys.wall,clock=sys.clock,lock=function(fn) return fn() end,fs={read=function(p) return w.files[p] end}},runtime='/run/hv',persist='/etc/hv',
    stop=function() return false end,sleep=function() end}
  B.bind(env);env.backend=B
  B.acceleration=function() return O({loaded=A({}),hnat_runtime='disabled'}) end
  local diagnose=idle and B.diagnostic_idle or B.diagnostic
  local events,next_event,passes,blocked=0,event_every,0,0
  local t0=os.clock()
  local elapsed=0
  while elapsed<HOUR do
    if event_every>0 and elapsed>=next_event then  -- the hotplug listener appends one byte (netifd iface / net device event)
      events=events+1;w.files[EVENTS]=string.rep('x',events);w.mtimes[EVENTS]=w.wall-3;next_event=next_event+event_every
    end
    for _=1,2 do local b=diagnose();if #b>0 then blocked=blocked+1;last_blockers=table.concat(b,',') end end
    passes=passes+1
    w.wall=w.wall+pass_seconds;w.clock=w.clock+pass_seconds;elapsed=elapsed+pass_seconds
  end
  local cpu=os.clock()-t0
  local reads,ip_dump,ip_get=0,0,0
  for name,c in pairs(sys.calls) do if string.find(name,'^read:/proc/%d') then reads=reads+c end end
  for _,line in ipairs(sys.log) do
    if line=='exec:ip -4 -j route show table all' or line=='exec:ip -4 -j rule show' then ip_dump=ip_dump+1
    elseif string.find(line,'^exec:ip %-4 %-j route get') then ip_get=ip_get+1 end
  end
  return {passes=passes,walks=walks,reads=reads,ip_dump=ip_dump,ip_get=ip_get,cpu=cpu,events=events,blocked=blocked}
end

local before=run(false)
local after=run(true)
local function pct(a,b) if a==0 then return 0 end;return 100*(a-b)/a end
print(string.format('simulated idle hour: pass every %d s (%d passes, 2 diagnostics each), hotplug event %s (%d events), %d user processes + 40 kernel threads, %d routes',
  pass_seconds,before.passes,event_every>0 and ('every '..event_every..' s') or 'never',before.events,nproc,nroutes))
print(string.format('%-28s %10s %10s %8s','per hour','before','after','saved'))
for _,k in ipairs({{'walks','/proc walks'},{'reads','/proc/<pid>/* reads'},{'ip_dump','ip route/rule dumps'},{'ip_get','ip route get'}}) do
  print(string.format('%-28s %10d %10d %7.1f%%',k[2],before[k[1]],after[k[1]],pct(before[k[1]],after[k[1]])))
end
print(string.format('%-28s %10.1f %10.1f %7.1f%%','Lua CPU of the fake, ms',before.cpu*1000,after.cpu*1000,pct(before.cpu,after.cpu)))
print(string.format('blocked diagnostics: before %d, after %d (an idle router: both 0) %s',before.blocked,after.blocked,last_blockers))
