import copy,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import kernel_policy as k,native_switch as n
from vendor_fixture import stamp


def fixture(reserve_first=False):
    profiles=[stamp({'id':'wireguard:peer_2002','interface':'wgclient1'}),stamp({'id':'openvpn:40354_2020','interface':'ovpnclient2'})]
    rules=[{'.name':'s','.type':'rule','enabled':'1','killswitch':'1','via':'wgclient1','mark':'0x1000','tunnel_id':'5841'},
           {'.name':'t','.type':'rule','enabled':'1','killswitch':'1','via':'ovpnclient2','mark':'0xb000','tunnel_id':'4192'}]
    if reserve_first:rules.reverse()
    policy={'sections':[{'.name':'global','.type':'policy','enabled':'1'},{'.name':'default','.type':'default','enabled':'0'}]+rules,
            'ipv6':'0','settings':{'plan_source':profiles[0]['id'],'plan_target':profiles[1]['id'],'native_order_direction':'first'}}
    selection=n.choose(policy,profiles)
    for role,value,table in (('source',4096,'1001'),('target',45056,'1012')):
        selection[role]['kernel_binding']={'code':None,'mark':value,'table':table,'device':selection[role]['interface'],'ifindex':10 if role=='source' else 11}
    chains=['PREROUTING','VPN_PREROUTING_HOOK','vpn_in_new_mark','wan_in_new_mark','ROUTE_POLICY','PORTAL_TTL','TUNNEL5841_ROUTE_POLICY','TUNNEL4192_ROUTE_POLICY']
    lines=['*mangle']+[':'+chain+(' ACCEPT' if chain=='PREROUTING' else ' -')+' [0:0]' for chain in chains]
    lines+=['-A PREROUTING -j PORTAL_TTL','-A PREROUTING -j VPN_PREROUTING_HOOK',
            '-A VPN_PREROUTING_HOOK -j vpn_in_new_mark','-A VPN_PREROUTING_HOOK -j wan_in_new_mark','-A VPN_PREROUTING_HOOK -i br-lan -j ROUTE_POLICY',
            '-A ROUTE_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
            '-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN']
    for rule in rules:lines+=['-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL'+rule['tunnel_id']+'_ROUTE_POLICY']
    for rule in rules:
        chain='TUNNEL'+rule['tunnel_id']+'_ROUTE_POLICY'
        lines+=['-A '+chain+' -m comment --comment "TUNNEL'+rule['tunnel_id']+' rule for set mark" -m mark --mark 0x0/0xf000 -j MARK --set-xmark '+rule['mark']+'/0xf000',
                '-A '+chain+' -m mark --mark 0x0/0xf000 -j DROP']
    lines+=['COMMIT']
    ip_rules=[{'priority':6000,'src':'all','fwmark':'0x1000','fwmask':'0xf000','table':'1001'},
              {'priority':6000,'src':'all','fwmark':'0xb000','fwmask':'0xf000','table':'1012'}]
    return policy,selection,'\n'.join(lines)+'\n',ip_rules


def lane_fixture():
    """a12-54 (L4): the owner's two lane rules above the pair as in private/lanes-baseline-20261118 (GL order, set-match MARK+DROP chains)."""
    data,selection,mangle,rules=fixture()
    lanes=[{'.name':'cfg0392bd','.type':'rule','enabled':'1','killswitch':'1','via':'wgclient2','mark':'0x2000','tunnel_id':'7749','to_type':'ipset','to_manual':'1','to':'dst_net7749','to_list_external':'/etc/domain_mac_list/dst_net7749'},
           {'.name':'cfg0492bd','.type':'rule','enabled':'1','killswitch':'1','via':'ovpnclient3','mark':'0x3000','tunnel_id':'9231','to_type':'ipset','to_manual':'1','to':'dst_net9231','to_list_external':'/etc/domain_mac_list/dst_net9231'}]
    data['sections'][2:2]=lanes
    profiles=[stamp({'id':'wireguard:peer_2002','interface':'wgclient1'}),stamp({'id':'openvpn:40354_2020','interface':'ovpnclient2'})]
    selection=n.choose(data,profiles)
    for role,value,table in (('source',4096,'1001'),('target',45056,'1012')):
        selection[role]['kernel_binding']={'code':None,'mark':value,'table':table,'device':selection[role]['interface'],'ifindex':10 if role=='source' else 11}
    text=mangle.replace(':TUNNEL5841_ROUTE_POLICY - [0:0]',':TUNNEL7749_ROUTE_POLICY - [0:0]\n:TUNNEL9231_ROUTE_POLICY - [0:0]\n:TUNNEL5841_ROUTE_POLICY - [0:0]')
    jump='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL%s_ROUTE_POLICY\n'
    text=text.replace(jump%'5841',jump%'7749'+jump%'9231'+jump%'5841',1)
    chains=''
    for ident,mark in (('7749','0x2000'),('9231','0x3000')):
        chains+=('-A TUNNEL%s_ROUTE_POLICY -m comment --comment "TUNNEL%s rule for set mark" -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j MARK --set-xmark %s/0xf000\n'
                 '-A TUNNEL%s_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set --match-set dst_net%s dst -j DROP\n')%(ident,ident,ident,mark,ident,ident)
    rules=rules+[{'priority':6000,'src':'all','fwmark':'0x2000','fwmask':'0xf000','table':'1002'},
                 {'priority':6000,'src':'all','fwmark':'0x3000/0xf000','table':'1003'}]  # a12-55 (L5): a lane mark needs its own ip rule
    return data,selection,text.replace('COMMIT',chains+'COMMIT'),rules


def lane_rules_refused():
    """a12-55 (L5, Nano D2): name -> change of the lane ip rules (rows 2 and 3) that must stay KERNEL-POLICY-UNVERIFIED (Py and Lua)."""
    return {
        'lane-rule-missing':lambda r:r.pop(2),
        'second-lane-rule-missing':lambda r:r.pop(3),
        'lane-rule-duplicate':lambda r:r.insert(3,copy.deepcopy(r[2])),
        'lane-rule-pair-table':lambda r:r[2].update(table='1001'),
        'lane-rule-other-pair-table':lambda r:r[3].update(table='1012'),
        'lane-rule-wrong-mask':lambda r:r[2].update(fwmask='0xff00'),
        'lane-rule-late':lambda r:r[2].update(priority=9910),
        'lane-rule-src':lambda r:r[2].update(src='192.168.8.0/24'),
        'lane-rule-extra-key':lambda r:r[2].update(iif='br-lan'),
        'lane-rule-no-table':lambda r:r[2].pop('table'),
    }


def lane_refused():
    """a12-54 (L4): name -> change of the lane mangle text; each must stay KERNEL-POLICY-UNVERIFIED (Py and Lua)."""
    jump='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL%s_ROUTE_POLICY\n'
    return {
        'catchall-lane-chain':lambda s:s.replace(' -m set --match-set dst_net7749 dst',''),
        'wrong-set':lambda s:s.replace('--match-set dst_net7749 dst -j DROP','--match-set dst_net9231 dst -j DROP'),
        'wrong-mark':lambda s:s.replace('--set-xmark 0x2000/0xf000','--set-xmark 0x3000/0xf000'),
        'lane-mark-is-pair-mark':lambda s:s.replace('--set-xmark 0x2000/0xf000','--set-xmark 0x1000/0xf000'),
        'wrong-mask':lambda s:s.replace('--set-xmark 0x2000/0xf000','--set-xmark 0x2000/0xff00'),
        'no-drop':lambda s:s.replace('-A TUNNEL7749_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set --match-set dst_net7749 dst -j DROP\n',''),
        'src-set':lambda s:s.replace('dst_net7749 dst','dst_net7749 src'),
        'lane-jump-after-generic':lambda s:s.replace(jump%'9231','').replace(jump%'4192',jump%'4192'+jump%'9231'),
        'lane-jump-between-generic':lambda s:s.replace(jump%'9231','').replace(jump%'4192',jump%'9231'+jump%'4192'),
        'lane-order-swapped':lambda s:s.replace(jump%'7749'+jump%'9231',jump%'9231'+jump%'7749'),
        'lane-jump-missing':lambda s:s.replace(jump%'9231',''),
        'unknown-extra-chain':lambda s:s.replace(jump%'5841',jump%'1'+jump%'5841').replace(':ROUTE_POLICY - [0:0]',':ROUTE_POLICY - [0:0]\n:TUNNEL1_ROUTE_POLICY - [0:0]'),
        'extra-lane-rule':lambda s:s.replace('-A TUNNEL9231_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set','-A TUNNEL9231_ROUTE_POLICY -j ACCEPT\n-A TUNNEL9231_ROUTE_POLICY -m mark --mark 0x0/0xf000 -m set'),
    }


def lane_policy_refused():
    """a12-54 (L4): changes of the policy sections (the lane rows sit at 2 and 3) that must stay refused."""
    def late(x):x.append(x.pop(2))
    def catchall(x):x.insert(2,{'.name':'catch','.type':'rule','enabled':'1','killswitch':'1','via':'wgclient4','mark':'0x4000','tunnel_id':'3'})
    return (lambda x:x[2].update(to='dst_net1'),lambda x:x[2].pop('to_type'),lambda x:x[2].update({'from':'lan_ip'}),
            lambda x:x[2].update(mark='0x1000'),lambda x:x[3].update(mark='0x2000'),lambda x:x[3].update(tunnel_id='7749'),
            lambda x:x[2].update(mark='0x20000'),lambda x:x[2].update(killswitch='0'),late,catchall,lambda x:x[2].update(to_list_external='/etc/domain_mac_list/dst_net9231'))


def network_fixture(selection):
    rows=[]
    for key in ('source','target'):
        profile=selection[key];name=profile['interface'];wireguard=name.startswith('wgclient');index=int(name[-1])
        mark=((1 if wireguard else 10)+index-1)<<12;table=str((1000 if wireguard else 1010)+index)
        rows+=[{'.name':name,'.type':'interface','proto':'wgclient' if wireguard else 'ovpnclient',
                'config':profile['id'].split(':',1)[1],'ip4table':table,'auto':'0','disabled':'0'},
               {'.name':'rt_'+name,'.type':'rule','mark':hex(mark)+'/0xf000','lookup':table,'priority':'6000'}]
    return rows


def skeleton_fixture():
    """a12-49 (9561): GL's route-policy skeleton as the MT3000 left it after `/etc/init.d/firewall restart` (exp2 17.11.2026,
    private/exp-20261117/exp2-20261117T174638-baseline.txt, iptables -S turned into iptables-save): hook, LAN mount and
    ROUTE_POLICY restore+DNS, no TUNNEL chain, no LAN mark; LOCAL_POLICY / POST_ROUTE_POLICY as GL leaves them."""
    chains=['PREROUTING','OUTPUT','POSTROUTING','LOCAL_POLICY','POST_ROUTE_POLICY','ROUTE_POLICY','VPN_LOCAL_POLICY_DROP',
            'VPN_PREROUTING_HOOK','vpn_in_new_mark','wan_in_new_mark']
    lines=['*mangle']+[':'+chain+(' ACCEPT' if chain in ('PREROUTING','OUTPUT','POSTROUTING') else ' -')+' [0:0]' for chain in chains]
    lines+=['-A PREROUTING -j VPN_PREROUTING_HOOK','-A OUTPUT -j LOCAL_POLICY','-A POSTROUTING -j POST_ROUTE_POLICY',
            '-A POSTROUTING -p tcp -m mark ! --mark 0x0/0xf000 -m tcp --tcp-flags SYN,RST SYN -j TCPMSS --clamp-mss-to-pmtu',
            '-A LOCAL_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
            '-A LOCAL_POLICY -p tcp -m set --match-set output_vpn_bypass_tcp_ports src -j RETURN',
            '-A ROUTE_POLICY -m connmark ! --mark 0x0/0xf000 -j CONNMARK --restore-mark --nfmask 0xf000 --ctmask 0xf000',
            '-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN',
            '-A VPN_LOCAL_POLICY_DROP -o br-lan -j RETURN','-A VPN_LOCAL_POLICY_DROP -j DROP',
            '-A VPN_PREROUTING_HOOK -j vpn_in_new_mark','-A VPN_PREROUTING_HOOK -j wan_in_new_mark','-A VPN_PREROUTING_HOOK -i br-lan -j ROUTE_POLICY',
            '-A VPN_PREROUTING_HOOK -p udp -m connmark --mark 0x0/0xf000 -m udp --dport 53 -j CONNMARK --save-mark --nfmask 0xf000 --ctmask 0xf000',
            '-A vpn_in_new_mark -i wgclient1 -p tcp -m conntrack --ctstate NEW -m connmark ! --mark 0x1000/0xf000 -m comment --comment wgclient1_in_new_connmark -j CONNMARK --set-xmark 0x1000/0xf000',
            '-A wan_in_new_mark -i apcli0 -p udp -m conntrack --ctstate NEW -m connmark ! --mark 0x8000/0xf000 -m comment --comment apcli0_in_new_connmark -j CONNMARK --set-xmark 0x8000/0xf000',
            'COMMIT']
    return '\n'.join(lines)+'\n'


# a12-49: shapes next to the skeleton that must stay refused (a route chain, a mark, a LAN ingress connmark, a partial skeleton)
SKELETON_REFUSED=(
    lambda s:s.replace(':ROUTE_POLICY - [0:0]',':ROUTE_POLICY - [0:0]\n:TUNNEL5841_ROUTE_POLICY - [0:0]'),
    lambda s:s.replace('COMMIT','-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j MARK --set-xmark 0x1000/0xf000\nCOMMIT'),
    lambda s:s.replace('COMMIT','-A PREROUTING -j MARK --set-xmark 0x8000/0xf000\nCOMMIT'),
    lambda s:s.replace('-A vpn_in_new_mark -i wgclient1','-A vpn_in_new_mark -i br-lan'),
    lambda s:s.replace('-j CONNMARK --set-xmark 0x1000/0xf000','-j MARK --set-xmark 0x1000/0xf000'),
    lambda s:s.replace('-A VPN_PREROUTING_HOOK -i br-lan -j ROUTE_POLICY\n',''),
    lambda s:s.replace('-A PREROUTING -j VPN_PREROUTING_HOOK\n',''),
    lambda s:s.replace('-A ROUTE_POLICY -p udp -m addrtype --dst-type LOCAL -m udp --dport 53 -j RETURN\n',''),
    lambda s:s.replace('COMMIT','-A ROUTE_POLICY -j RETURN\nCOMMIT'),
    lambda s:s.replace('COMMIT','-A VPN_PREROUTING_HOOK -i br-lan -j ACCEPT\nCOMMIT'),
    lambda s:s.replace('COMMIT','-A VPN_PREROUTING_HOOK -i br-lan -j ROUTE_POLICY\nCOMMIT'),
)


class KernelPolicyTests(unittest.TestCase):
    def test_pinned_fw3_mark_graph_attests_each_actual_configured_direction(self):
        for reserve in (False,True):
            data,selection,mangle,rules=fixture(reserve)
            result=k.attest(data,selection,mangle,rules)
            self.assertTrue(result['verified']);self.assertEqual(result['role'],'target' if reserve else 'source')
            self.assertIn('no external-client proof',result['scope'])

    def test_a1254_lane_chains_above_the_pair_attest(self):
        data,selection,mangle,rules=lane_fixture()
        self.assertTrue(k.attest(data,selection,mangle,rules)['verified'])

    def test_a1254_lane_shapes_stay_refused(self):
        for name,change in lane_refused().items():
            data,selection,mangle,rules=lane_fixture();text=change(mangle)
            self.assertNotEqual(text,mangle,name)
            with self.assertRaises(k.Unverified,msg=name):k.attest(data,selection,text,rules)
        for index,change in enumerate(lane_policy_refused()):
            data,selection,mangle,rules=lane_fixture();change(data['sections'])
            with self.assertRaises(k.Unverified,msg=str(index)):k.attest(data,selection,mangle,rules)

    def test_a1255_lane_marks_need_their_own_ip_rule(self):
        for name,change in lane_rules_refused().items():
            data,selection,mangle,rules=lane_fixture();change(rules)
            with self.assertRaises(k.Unverified,msg=name):k.attest(data,selection,mangle,rules)

    def reject(self,change):
        data,selection,mangle,rules=fixture();changed=change(mangle)
        with self.assertRaises(ValueError):k.attest(data,selection,changed,rules)

    def test_live_failure_shape_no_packetmark_chains_is_not_tunnel_selection(self):
        self.reject(lambda _: '*mangle\n:PREROUTING ACCEPT [100:1000]\n:PORTAL_TTL - [0:0]\nCOMMIT\n')
        data,selection,_,rules=fixture()
        absent='*mangle\n:PREROUTING ACCEPT [100:1000]\n:PORTAL_TTL - [0:0]\nCOMMIT\n'
        self.assertTrue(k.missing_only(data,selection,absent,rules),'only the understood wholly absent stock graph is repairable')

    def test_foreign_or_partial_graph_is_never_classified_as_missing(self):
        data,selection,mangle,rules=fixture()
        self.assertFalse(k.missing_only(data,selection,mangle,rules))
        partial='*mangle\n:PREROUTING ACCEPT [0:0]\n:ROUTE_POLICY - [0:0]\nCOMMIT\n'
        self.assertFalse(k.missing_only(data,selection,partial,rules))
        foreign='*mangle\n:PREROUTING ACCEPT [0:0]\n-A PREROUTING -j MARK --set-xmark 0x8000/0xf000\nCOMMIT\n'
        self.assertFalse(k.missing_only(data,selection,foreign,rules))
    def test_missing_prerouting_jump_refused(self):self.reject(lambda s:s.replace('-A PREROUTING -j VPN_PREROUTING_HOOK\n',''))
    def test_missing_lan_mount_refused(self):self.reject(lambda s:s.replace('-i br-lan -j ROUTE_POLICY','-i guest -j ROUTE_POLICY'))
    def test_changed_generic_order_refused(self):
        self.reject(lambda s:s.replace('! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY','! --dst-type LOCAL -j TEMP').replace('! --dst-type LOCAL -j TUNNEL4192_ROUTE_POLICY','! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY').replace('-j TEMP','-j TUNNEL4192_ROUTE_POLICY'))
    def test_wrong_mark_refused(self):self.reject(lambda s:s.replace('--set-xmark 0x1000/0xf000','--set-xmark 0xb000/0xf000'))
    def test_wrong_mask_refused(self):self.reject(lambda s:s.replace('--set-xmark 0x1000/0xf000','--set-xmark 0x1000/0xff00'))
    def test_conditional_mark_is_not_generic(self):self.reject(lambda s:s.replace('-j MARK --set-xmark 0x1000','-i guest -j MARK --set-xmark 0x1000'))
    def test_prerouting_override_refused(self):self.reject(lambda s:s.replace('COMMIT','-A PREROUTING -j MARK --set-xmark 0xb000/0xf000\nCOMMIT'))
    def test_missing_killswitch_fallback_refused(self):self.reject(lambda s:s.replace('-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n',''))
    def test_lan_ingress_connmark_override_refused(self):
        self.reject(lambda s:s.replace('COMMIT','-A vpn_in_new_mark -i br-lan -j CONNMARK --set-xmark 0xb000/0xf000\nCOMMIT'))
        self.reject(lambda s:s.replace('COMMIT','-A vpn_in_new_mark ! -i eth0 -j CONNMARK --set-xmark 0xb000/0xf000\nCOMMIT'))
    def test_duplicate_rule_tables_masks_or_selectors_cannot_attest(self):
        for change in (lambda r:r.append(copy.deepcopy(r[0])),lambda r:r[0].update(table='1012'),
                       lambda r:r[0].update(fwmask='0xff00'),lambda r:r[0].update(iif='lo'),lambda r:r[0].update(priority=10000),
                       lambda r:r[0].update(uidrange='0-0'),lambda r:r[0].update(tos='0x10'),lambda r:r[0].update({'not':None})):
            data,selection,mangle,rules=fixture();change(rules)
            with self.assertRaises(ValueError):k.attest(data,selection,mangle,rules)

    def test_earlier_lan_blackhole_or_foreign_lookup_cannot_be_hidden_by_bound_router_probes(self):
        for prior in ({'priority':5000,'src':'all','iif':'br-lan','action':'blackhole'},
                      {'priority':5000,'src':'all','table':'9999'}):
            data,selection,mangle,rules=fixture();rules.insert(0,prior)
            with self.assertRaises(ValueError):k.attest(data,selection,mangle,rules)
        data,selection,mangle,rules=fixture()
        rules[:0]=[{'priority':0,'src':'all','table':'local'},{'priority':1,'src':'all','iif':'lo','table':'16800'},
                   {'priority':800,'src':'all','table':'9910','suppress_prefixlen':0}]
        self.assertTrue(k.attest(data,selection,mangle,rules)['verified'])

    def test_unparsed_or_incomplete_data_is_not_accepted(self):
        for value in ('',None,'*mangle\n:PREROUTING ACCEPT [0:0]\n','*mangle\nCOMMIT\n-A PREROUTING -j ROUTE_POLICY'):
            with self.assertRaises(ValueError):k.parse_mangle(value)

    def test_counter_changes_do_not_change_mark_graph(self):
        _,_,mangle,_=fixture();self.assertEqual(k.parse_mangle(mangle),k.parse_mangle(mangle.replace('[0:0]','[1234:100000]')))

    def test_never_up_primary_binding_is_proven_by_exact_pinned_persistent_declaration(self):
        data,selection,mangle,rules=fixture();rows=network_fixture(selection)
        selection['source'].update(code='VPN-001',dns_ok=False,https_success=0,kernel_binding={'code':'VPN-001'})
        declared=k.static_bindings(selection,rows)
        self.assertEqual(declared['source']['kernel_binding']['mark'],4096)
        self.assertEqual(declared['source']['kernel_binding']['table'],'1001')
        self.assertTrue(k.attest(data,declared,mangle,rules)['verified'])
        self.assertEqual(selection['source']['kernel_binding'],{'code':'VPN-001'},'read-only adapter cannot rewrite measured failure')

    def test_static_declaration_cannot_mask_route_drift_foreign_slot_or_profile(self):
        _,selection,_,_=fixture()
        for change in (lambda s,r:s['source'].update(kernel_binding={'code':'ROUTE-001'}),
                       lambda s,r:r[0].update(ip4table='9999'),lambda s,r:r[0].update(config='peer_9999'),
                       lambda s,r:r[1].update(mark='0xb000/0xf000'),lambda s,r:r[1].update(lookup='1012'),
                       lambda s,r:r[1].update(priority='5000'),lambda s,r:s['source'].update(interface='wgclient6')):
            chosen=copy.deepcopy(selection);rows=network_fixture(chosen);change(chosen,rows)
            with self.assertRaises(ValueError):k.static_bindings(chosen,rows)

    def test_p2_only_our_exact_rollback_carry_rule_is_accepted_before_the_mark_rules(self):
        # boot-B/P2 (plug data alpha12-10 P2a/P2b): the boot rollback of an interrupted switch carries the LAN on our own rule
        # 'prio 5000 iif br-lan lookup <table>' (own_carry.py); rule_bindings refused every 'iif br-lan' rule before the mark rules
        # (rules-*-prior:5000) and the rollback would wait up to 600 s. Only the exact row of the live own carry (its table, passed
        # by the caller) is skipped; every foreign rule is still refused.
        ours={'priority':5000,'src':'all','iif':'br-lan','table':'1001'}
        data,selection,mangle,rules=fixture();rules.insert(0,dict(ours))
        with self.assertRaises(ValueError):k.attest(data,selection,mangle,rules)
        self.assertTrue(k.attest(data,selection,mangle,rules,carry='1001')['verified'])
        with self.assertRaises(ValueError):k.attest(data,selection,mangle,rules,carry='1011')
        k.missing_only(data,selection,mangle,rules,carry='1001')  # the same signature for the repair check
        for foreign in ({'priority':5000,'src':'all','iif':'br-lan','action':'blackhole'},dict(ours,priority=4999),
                        dict(ours,table='9999'),dict(ours,src='192.168.8.0/24'),dict(ours,fwmark='0x1000'),
                        dict(ours,**{'not':None}),{'priority':5000,'src':'all','table':'1001'}):
            data,selection,mangle,rules=fixture();rules.insert(0,dict(ours));rules.insert(0,foreign)
            rules.sort(key=lambda row:row['priority'])
            with self.assertRaises(ValueError,msg=foreign):k.attest(data,selection,mangle,rules,carry='1001')

    def test_p2_the_backend_passes_the_live_rollback_carry_table_only(self):
        data,selection,mangle,rules=fixture();rules.insert(0,{'priority':5000,'src':'all','iif':'br-lan','table':'1001'})
        backend=n.Linux()
        def command(args):return mangle.encode() if args[0]=='iptables-save' else json.dumps(rules).encode()
        import pair_auto
        for table,verified in (('1001',True),(None,False),('1011',False)):
            with patch.object(backend,'policy',return_value=data),patch.object(n,'command',side_effect=command),patch.object(n,'slot_contract_verified',return_value=True),\
                 patch('pair_auto.network',return_value=network_fixture(selection)),patch.object(pair_auto,'rollback_carry_table',return_value=table):
                self.assertEqual(backend.attest_policy(selection)['verified'],verified,table)

    def test_read_only_adapter_requires_same_rules_and_policy_on_both_sides(self):
        data,selection,mangle,rules=fixture();backend=n.Linux()
        def command(args):return mangle.encode() if args[0]=='iptables-save' else json.dumps(rules).encode()
        with patch.object(backend,'policy',return_value=data),patch.object(n,'command',side_effect=command),patch.object(n,'slot_contract_verified',return_value=True),patch('pair_auto.network',return_value=network_fixture(selection)):
            self.assertTrue(backend.attest_policy(selection)['verified'])
        replies=iter([mangle.encode(),json.dumps(rules).encode(),mangle.replace('--set-xmark 0x1000','--set-xmark 0xb000').encode()])
        with patch.object(backend,'policy',return_value=data),patch.object(n,'command',side_effect=lambda args:next(replies)),patch.object(n,'slot_contract_verified',return_value=True),patch('pair_auto.network',return_value=network_fixture(selection)):
            self.assertFalse(backend.attest_policy(selection)['verified'])

    def test_adapter_refuses_unverified_stock_programs_before_accepting_formula(self):
        data,selection,_,_=fixture();backend=n.Linux()
        with patch.object(n,'slot_contract_verified',return_value=False),patch.object(backend,'policy',return_value=data),patch.object(n,'command') as command:
            self.assertFalse(backend.attest_policy(selection)['verified']);command.assert_not_called()

    # a12-6 (MT3000 plug P3, 10.11.2026): the boot handover was refused 'KERNEL KERNEL-POLICY-UNVERIFIED' for 10 min and no
    # log said which check failed. Every refusal now names its check (site); the code and str() stay the bare code.
    def test_a126_every_refusal_names_its_check(self):
        data,selection,mangle,rules=fixture()
        cases=((lambda s:s.replace('-j TUNNEL5841_ROUTE_POLICY\n-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL4192_ROUTE_POLICY',
                                   '-j TUNNEL4192_ROUTE_POLICY\n-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY'),rules,'route-policy'),
               (lambda s:s.replace('-A TUNNEL5841_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n',''),rules,'chain:TUNNEL5841_ROUTE_POLICY'),
               (lambda s:s.replace('-A PREROUTING -j VPN_PREROUTING_HOOK\n',''),rules,'prerouting'),
               (lambda s:s.replace('-i br-lan -j ROUTE_POLICY','-i guest -j ROUTE_POLICY'),rules,'hook'),
               (lambda s:s,rules+[dict(rules[1],priority=6001)],'rules-target-count:2'),
               (lambda s:s,[{'priority':5000,'src':'all','table':'77'}]+rules,'rules-source-prior:5000'))
        for change,ip_rules,site in cases:
            with self.subTest(site=site):
                with self.assertRaises(k.Unverified) as caught:k.attest(data,selection,change(mangle),ip_rules)
                self.assertEqual(caught.exception.site,site);self.assertEqual(str(caught.exception),'KERNEL-POLICY-UNVERIFIED')
        chosen=copy.deepcopy(selection);rows=network_fixture(chosen);chosen['target']['kernel_binding']={'code':'ROUTE-001'}
        with self.assertRaises(k.Unverified) as caught:k.static_bindings(chosen,rows)
        self.assertEqual(caught.exception.site,'static-target-binding:ROUTE-001')
        chosen=copy.deepcopy(selection);rows=network_fixture(chosen);rows[2]['config']='40354_2029'
        with self.assertRaises(k.Unverified) as caught:k.static_bindings(chosen,rows)
        self.assertEqual(caught.exception.site,'static-target-uci')

    def test_a126_the_adapter_failure_carries_the_site(self):
        data,selection,mangle,rules=fixture();backend=n.Linux()
        swapped=mangle.replace('-j TUNNEL5841_ROUTE_POLICY\n-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL4192_ROUTE_POLICY',
                               '-j TUNNEL4192_ROUTE_POLICY\n-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5841_ROUTE_POLICY')
        def command(args):return swapped.encode() if args[0]=='iptables-save' else json.dumps(rules).encode()
        with patch.object(backend,'policy',return_value=data),patch.object(n,'command',side_effect=command),patch.object(n,'slot_contract_verified',return_value=True),patch('pair_auto.network',return_value=network_fixture(selection)):
            proof=backend.attest_policy(selection)
        self.assertEqual((proof['verified'],proof['code'],proof.get('site')),(False,'KERNEL-POLICY-UNVERIFIED','route-policy'))
        with patch.object(n,'slot_contract_verified',return_value=False),patch.object(backend,'policy',return_value=data):
            self.assertEqual(backend.attest_policy(selection).get('site'),'slot')
        # the boot handover's call (no selection): a diagnostic blocker outside the tolerated set is named
        with patch.object(backend,'diagnostic',return_value=(['VENDOR-WORKER-BUSY','VENDOR-SETTLING'],None)):
            self.assertEqual(backend.attest_policy().get('site'),'diag:VENDOR-WORKER-BUSY')

    def test_a126_linux_boot_kernel_unrouted_and_rebuild(self):
        linux=n.Linux();calls=[]
        with patch('device_profile.detect',return_value='mt3000'),patch('rollback_recovery.unrouted_kernel',return_value=True),\
             patch('rollback_recovery.rtp_lock_busy',return_value=False):
            self.assertTrue(linux.boot_kernel_unrouted())
        for detect,unrouted,busy in (('mt6000',True,False),('mt3000',False,False),('mt3000',True,True)):
            with self.subTest(detect=detect,unrouted=unrouted,busy=busy),patch('device_profile.detect',return_value=detect),\
                 patch('rollback_recovery.unrouted_kernel',return_value=unrouted),patch('rollback_recovery.rtp_lock_busy',return_value=busy):
                self.assertFalse(linux.boot_kernel_unrouted())
        with patch('rtp_boot.recovery_prefix',side_effect=lambda:calls.append('prefix')),patch.object(linux,'apply',side_effect=lambda:calls.append('apply')):
            linux.boot_rebuild()
        self.assertEqual(calls,['prefix','apply'])


    def test_a1249_gl_skeleton_is_named_never_attested_nor_missing(self):
        """9561: the skeleton GL leaves after a firewall reload without its route chains is named (skeleton_only) for the session's
        paced rebuild; it is never attested and stays NOT repairable_missing (the transaction/rollback gates are unchanged);
        the unrouted gate agrees."""
        data,selection,_,rules=fixture();skeleton=skeleton_fixture()
        with self.assertRaises(ValueError) as caught:k.attest(data,copy.deepcopy(selection),skeleton,rules)
        self.assertEqual(getattr(caught.exception,'site',None),'chain:TUNNEL5841_ROUTE_POLICY')
        self.assertTrue(k.unrouted(skeleton))
        self.assertTrue(k.gl_skeleton(k.parse_mangle(skeleton)))
        self.assertTrue(k.skeleton_only(data,copy.deepcopy(selection),skeleton,rules))
        self.assertFalse(k.missing_only(data,copy.deepcopy(selection),skeleton,rules))

    def test_a1249_shapes_next_to_the_skeleton_stay_refused(self):
        data,selection,_,rules=fixture();skeleton=skeleton_fixture()
        for index,change in enumerate(SKELETON_REFUSED):
            with self.subTest(index=index):
                text=change(skeleton);self.assertNotEqual(text,skeleton)
                self.assertFalse(k.gl_skeleton(k.parse_mangle(text)))
                self.assertFalse(k.skeleton_only(data,copy.deepcopy(selection),text,rules))
        # the full graph and the wholly absent graph are no skeleton
        self.assertFalse(k.skeleton_only(*fixture()))
        self.assertFalse(k.skeleton_only(data,copy.deepcopy(selection),'*mangle\n:PREROUTING ACCEPT [1:1]\nCOMMIT\n',rules))

    def test_a1249_skeleton_keeps_the_ip_rule_checks(self):
        data,selection,_,rules=fixture();skeleton=skeleton_fixture()
        foreign=[{'priority':5000,'src':'all','iif':'br-lan','table':'5100'}]+rules
        with self.assertRaises(ValueError):k.skeleton_only(data,copy.deepcopy(selection),skeleton,foreign)
        self.assertTrue(k.skeleton_only(data,copy.deepcopy(selection),skeleton,foreign,carry='5100'))  # our own carry rule only
        with self.assertRaises(ValueError):k.skeleton_only(data,copy.deepcopy(selection),skeleton,rules[:1])

    def test_a1249_the_adapter_names_the_skeleton(self):
        data,selection,_,rules=fixture();skeleton=skeleton_fixture();backend=n.Linux()
        def run(text):
            def command(args):return text.encode() if args[0]=='iptables-save' else json.dumps(rules).encode()
            with patch.object(backend,'policy',return_value=data),patch.object(n,'command',side_effect=command),\
                 patch.object(n,'slot_contract_verified',return_value=True),patch('pair_auto.network',return_value=network_fixture(selection)),\
                 patch('pair_auto.rollback_carry_table',return_value=None):
                return backend.attest_policy(copy.deepcopy(selection))
        proof=run(skeleton)
        self.assertEqual((proof['verified'],proof['repairable_missing'],proof.get('gl_skeleton'),proof['site']),
                         (False,False,True,'chain:TUNNEL5841_ROUTE_POLICY'))
        self.assertNotIn('gl_skeleton',run(SKELETON_REFUSED[0](skeleton)))
        absent=run('*mangle\n:PREROUTING ACCEPT [1:1]\nCOMMIT\n')
        self.assertEqual((absent['repairable_missing'],'gl_skeleton' in absent),(True,False))

    def test_a1249_skeleton_rebuild_is_paced_and_bounded(self):
        import pair_auto
        clock=[100.0];calls=[];lines=[]
        class Backend:
            unrouted=True;fail=None
            def boot_kernel_unrouted(self):return self.unrouted
            def boot_rebuild(self):
                calls.append(clock[0])
                if self.fail:raise n.Refused(self.fail)
        backend=Backend()
        with patch.object(pair_auto,'_uptime',side_effect=lambda:clock[0]),patch.object(pair_auto,'carry_boot_id',return_value='boot-1'),\
             patch.object(pair_auto,'_log',side_effect=lines.append),patch.object(pair_auto,'_skeleton',{}):
            self.assertFalse(pair_auto.skeleton_rebuild(backend))  # first sight: GL's own rebuild first
            clock[0]=100+pair_auto.SKELETON_SETTLE-0.5;self.assertFalse(pair_auto.skeleton_rebuild(backend))
            clock[0]=100+pair_auto.SKELETON_SETTLE;self.assertTrue(pair_auto.skeleton_rebuild(backend))
            clock[0]+=pair_auto.SKELETON_REBUILD_EVERY-1;self.assertFalse(pair_auto.skeleton_rebuild(backend))  # paced
            backend.unrouted=False;clock[0]+=1;self.assertFalse(pair_auto.skeleton_rebuild(backend))  # routed again / lock busy
            backend.unrouted=True;backend.fail='VENDOR-WORKER-BUSY';self.assertFalse(pair_auto.skeleton_rebuild(backend))
            backend.fail=None;clock[0]+=pair_auto.SKELETON_REBUILD_EVERY;self.assertTrue(pair_auto.skeleton_rebuild(backend))
            clock[0]+=10*pair_auto.SKELETON_REBUILD_EVERY;self.assertFalse(pair_auto.skeleton_rebuild(backend))  # 3 tries per boot
            self.assertEqual(len(calls),3)
            with patch.object(pair_auto,'carry_boot_id',return_value='boot-2'):  # a new boot: its own settle and tries
                self.assertFalse(pair_auto.skeleton_rebuild(backend))
                clock[0]+=pair_auto.SKELETON_SETTLE;self.assertTrue(pair_auto.skeleton_rebuild(backend))
        self.assertEqual([line.split(':')[0] for line in lines],['PAIR-GL-SKELETON-REBUILT','PAIR-GL-SKELETON-REBUILD-FAILED',
                                                                 'PAIR-GL-SKELETON-REBUILT','PAIR-GL-SKELETON-REBUILT'])
        self.assertFalse(pair_auto.skeleton_rebuild(object()))  # a backend without the rebuild

    def test_a1249_kernel_site_log_once_per_site(self):
        import pair_auto
        lines=[]
        with patch.object(pair_auto,'_log',side_effect=lines.append),patch.object(pair_auto,'_kernel_site',[None]):
            self.assertTrue(pair_auto.kernel_site_log({'site':'route-policy'}))
            self.assertFalse(pair_auto.kernel_site_log({'site':'route-policy'}))
            self.assertTrue(pair_auto.kernel_site_log({'site':'hook'}))
            self.assertTrue(pair_auto.kernel_site_log(None))
            self.assertFalse(pair_auto.kernel_site_log('x'))
        self.assertEqual(lines,['PAIR-KERNEL-UNVERIFIED: site route-policy (not repairable)','PAIR-KERNEL-UNVERIFIED: site hook (not repairable)',
                                'PAIR-KERNEL-UNVERIFIED: site ? (not repairable)'])
        with patch.object(pair_auto,'_log',side_effect=OSError('x')),patch.object(pair_auto,'_kernel_site',[None]):
            self.assertFalse(pair_auto.kernel_site_log({'site':'hook'}))
    def test_a1249_vendor_rules_only_is_no_outside_change(self):
        import pair_auto
        base=b"config defaults\n\toption input 'ACCEPT'\n\nconfig zone 'wgclient1'\n\toption name 'wgclient1'\n\toption gl_vpn_rules '1'\n"
        regenerated=b"config defaults\n\toption input 'ACCEPT'\n\nconfig zone 'ovpnclient1'\n\toption name 'ovpnclient1'\n\toption gl_vpn_rules '1'\n"
        foreign=b"config defaults\n\toption input 'DROP'\n\nconfig zone 'wgclient1'\n\toption name 'wgclient1'\n\toption gl_vpn_rules '1'\n"
        state={'protected':{'firewall':'0'*64},'protected_static':{'firewall':pair_auto.static_firewall_digest(base)}}
        observed={'firewall':'1'*64}
        for data,vendor in ((regenerated,True),(foreign,False)):
            with self.subTest(vendor=vendor),patch.object(pair_auto,'firewall_bytes',return_value=data):
                self.assertEqual(pair_auto.vendor_rules_only(state),vendor)
                self.assertEqual(pair_auto.changed(state,observed),not vendor)
                self.assertEqual(pair_auto.changed_packages(state,observed),[] if vendor else ['firewall'])
        with patch.object(pair_auto,'firewall_bytes',return_value=regenerated):
            self.assertTrue(pair_auto.changed({'protected':state['protected']},observed))  # no protected_static: as before
        with patch.object(pair_auto,'firewall_bytes',side_effect=ValueError('PAIR-CONFIG-UNVERIFIED')):
            self.assertFalse(pair_auto.vendor_rules_only(state))

    def test_a1249_cleanup_refusal_runs_the_bounded_rebuild(self):
        """The held journal's rollback refused KERNEL-POLICY-UNVERIFIED: the cleanup asks skeleton_rebuild('cleanup'), raises as before."""
        import pair_auto
        src=Path(pair_auto.__file__).read_text(encoding='utf8')
        # a12-50: both cleanup branches (held and closed journal) go through cleanup_kernel_refused (site line + skeleton_rebuild)
        self.assertEqual(src.count("if str(error)=='KERNEL-POLICY-UNVERIFIED':cleanup_kernel_refused(backend)"),2)
        self.assertIn("return skeleton_rebuild(backend,'cleanup')",src)
        lua=(Path(pair_auto.__file__).parent/'lua/pair.lua').read_text(encoding='utf8')
        self.assertEqual(lua.count("fin.code=='KERNEL-POLICY-UNVERIFIED' then M.cleanup_kernel_refused(env)"),2)
        self.assertEqual(lua.count("rerr.code=='KERNEL-POLICY-UNVERIFIED' then M.cleanup_kernel_refused(env)"),1)
        self.assertIn("pcall(M.skeleton_rebuild,env,'cleanup')",lua)

if __name__=='__main__':unittest.main()
