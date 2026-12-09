-- a12-49 (9561, MT3000 plug P2.3 alpha12-46 17.11.2026): a RUNNING session stayed BLOCKED KERNEL-POLICY-UNVERIFIED for 900 s
-- on GL's route-policy skeleton (a firewall reload without its route chains) and no log named the failing check.
-- Python twins: tests/test_kernel_policy.py test_a1249_*.
local t=dofile((arg[0]:match('^(.*)/[^/]*$') or '.')..'/auto_harness.lua')
local pair=require('pair')
local durable=require('durable')
local attest=require('attest')

t.test('a12-49: kernel_site_log writes one line per new site, never raises',function()
  local lines={};local log=durable.log
  durable.log=function(line) lines[#lines+1]=line end
  pair.kernel_site_last=nil
  local ok,err=pcall(function()
    t.eq(pair.kernel_site_log({site='chain:TUNNEL5841_ROUTE_POLICY'}),true)
    t.eq(pair.kernel_site_log({site='chain:TUNNEL5841_ROUTE_POLICY'}),false)
    t.eq(pair.kernel_site_log({site='hook'}),true)
    t.eq(pair.kernel_site_log(nil),true)
    t.eq(pair.kernel_site_log('x'),false)
    t.eq(lines,{'PAIR-KERNEL-UNVERIFIED: site chain:TUNNEL5841_ROUTE_POLICY (not repairable)','PAIR-KERNEL-UNVERIFIED: site hook (not repairable)',
                'PAIR-KERNEL-UNVERIFIED: site ? (not repairable)'})
    durable.log=function() error('flash') end
    pair.kernel_site_last=nil
    t.eq(pair.kernel_site_log({site='hook'}),false)
  end)
  durable.log=log;pair.kernel_site_last=nil
  if not ok then error(err,0) end
end)

t.test('a12-49: gl_skeleton accepts exactly the GL skeleton (no route chain, no LAN mark)',function()
  local lines={'*mangle',':PREROUTING ACCEPT [0:0]',':ROUTE_POLICY - [0:0]',':VPN_PREROUTING_HOOK - [0:0]',':vpn_in_new_mark - [0:0]',':wan_in_new_mark - [0:0]',
    '-A PREROUTING -j VPN_PREROUTING_HOOK',
    '-A ROUTE_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
    '-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN',
    '-A VPN_PREROUTING_HOOK -j vpn_in_new_mark','-A VPN_PREROUTING_HOOK -j wan_in_new_mark','-A VPN_PREROUTING_HOOK -i br-lan -j ROUTE_POLICY',
    '-A wan_in_new_mark -i apcli0 -p udp -m conntrack --ctstate NEW -m connmark ! --mark 0x8000/0xf000 -j CONNMARK --set-xmark 0x8000/0xf000',
    'COMMIT'}
  local text=table.concat(lines,'\n')..'\n'
  t.eq(attest.gl_skeleton(attest.parse(text)),true)
  t.eq(attest.unrouted(text),true)
  local tunnel=string.gsub(text,':ROUTE_POLICY %- %[0:0%]',':ROUTE_POLICY - [0:0]\n:TUNNEL5841_ROUTE_POLICY - [0:0]')
  t.eq(attest.gl_skeleton(attest.parse(tunnel)),false,'a route chain is not the skeleton')
  local lan=string.gsub(text,'%-A wan_in_new_mark %-i apcli0','-A wan_in_new_mark -i br-lan')
  t.eq(attest.gl_skeleton(attest.parse(lan)),false,'a LAN ingress connmark is not the skeleton')
  local partial=string.gsub(text,'%-A VPN_PREROUTING_HOOK %-i br%-lan %-j ROUTE_POLICY\n','')
  t.eq(attest.gl_skeleton(attest.parse(partial)),false,'a skeleton without the LAN mount stays refused')
end)

t.test('a12-49: skeleton_rebuild is paced, bounded per boot and needs an unrouted kernel (Python twin: skeleton_rebuild test)',function()
  local clock=100;local calls={};local lines={};local boot='boot-1'
  local B={unrouted=true,fail=nil}
  function B.boot_kernel_unrouted() return B.unrouted end
  function B.boot_rebuild() calls[#calls+1]=clock;if B.fail then error(setmetatable({code=B.fail},{}),0) end end
  local env={backend=B,run={clock=function() return clock end}}
  local log,boot_id=durable.log,pair.carry_boot_id
  durable.log=function(line) lines[#lines+1]=string.match(line,'^([^:]+)') end
  pair.carry_boot_id=function() return boot end
  for k in pairs(pair.skeleton) do pair.skeleton[k]=nil end
  local ok,err=pcall(function()
    t.eq(pair.skeleton_rebuild(env),false,'first sight: GL first')
    clock=100+pair.SKELETON_SETTLE-0.5;t.eq(pair.skeleton_rebuild(env),false)
    clock=100+pair.SKELETON_SETTLE;t.eq(pair.skeleton_rebuild(env),true)
    clock=clock+pair.SKELETON_REBUILD_EVERY-1;t.eq(pair.skeleton_rebuild(env),false,'paced')
    B.unrouted=false;clock=clock+1;t.eq(pair.skeleton_rebuild(env),false,'routed again or the vendor lock busy')
    B.unrouted=true;B.fail='VENDOR-WORKER-BUSY';t.eq(pair.skeleton_rebuild(env),false)
    B.fail=nil;clock=clock+pair.SKELETON_REBUILD_EVERY;t.eq(pair.skeleton_rebuild(env),true)
    clock=clock+10*pair.SKELETON_REBUILD_EVERY;t.eq(pair.skeleton_rebuild(env),false,'3 tries per boot')
    t.eq(#calls,3)
    boot='boot-2'
    t.eq(pair.skeleton_rebuild(env),false);clock=clock+pair.SKELETON_SETTLE;t.eq(pair.skeleton_rebuild(env),true)
    t.eq(lines,{'PAIR-GL-SKELETON-REBUILT','PAIR-GL-SKELETON-REBUILD-FAILED','PAIR-GL-SKELETON-REBUILT','PAIR-GL-SKELETON-REBUILT'})
    t.eq(pair.skeleton_rebuild({backend={},run=env.run}),false,'a backend without the rebuild')
  end)
  durable.log=log;pair.carry_boot_id=boot_id
  for k in pairs(pair.skeleton) do pair.skeleton[k]=nil end
  if not ok then error(err,0) end
end)

t.test('a12-49: a firewall that differs only inside GL gl_vpn_rules sections is no outside change (Python twin: vendor_rules_only)',function()
  local net=require('net')
  local n=net.new({},{})
  local base="config defaults\n\toption input 'ACCEPT'\n\nconfig zone 'wgclient1'\n\toption name 'wgclient1'\n\toption gl_vpn_rules '1'\n"
  local regenerated="config defaults\n\toption input 'ACCEPT'\n\nconfig zone 'ovpnclient1'\n\toption name 'ovpnclient1'\n\toption gl_vpn_rules '1'\n"
  local foreign="config defaults\n\toption input 'DROP'\n\nconfig zone 'wgclient1'\n\toption name 'wgclient1'\n\toption gl_vpn_rules '1'\n"
  local current=base
  n.firewall_bytes=function() return current end
  local canon=require('canon')
  local state={protected=canon.object({firewall=string.rep('0',64)}),protected_static=canon.object({firewall=n.static_firewall_digest(base)})}
  local observed={firewall=string.rep('1',64)}
  current=regenerated;t.eq(n.vendor_rules_only(state),true);t.eq(n.changed(state,observed),false)
  current=foreign;t.eq(n.vendor_rules_only(state),false);t.eq(n.changed(state,observed),true)
  current=regenerated;t.eq(n.changed({protected=state.protected},observed),true,'no protected_static: as before')
  n.firewall_bytes=function() error('io') end
  t.eq(n.vendor_rules_only(state),false)
end)

t.run()
