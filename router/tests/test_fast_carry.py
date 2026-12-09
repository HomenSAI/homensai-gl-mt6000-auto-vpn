"""a12-9 early carry: pair_auto.fast_carry_tick / fast_carry_release and native_switch.Linux.carry_view / carry_swap.

Run: HOMENSAI_PY=<dir of the python modules> python3 -m unittest tests/test_fast_carry.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import fast_policy  # noqa: E402
import native_switch as n  # noqa: E402
import pair_auto  # noqa: E402


class Fake:
    def __init__(self):
        self.health_map={'A':False,'B':True}
        self.kernel_first='1';self.swaps=[];self.probes=[];self.graph=True;self.settings={};self.swap_error=None
    def policy(self):return {'settings':self.settings}
    def carry_view(self):
        if not self.graph:raise n.Refused('BOOT-CARRY-GRAPH')
        return {'profiles':['A','B'],'tunnels':['1','2'],'kernel_first':self.kernel_first}
    def carry_swap(self,first):
        if self.swap_error:raise n.Refused(self.swap_error)
        if not self.graph:raise n.Refused('BOOT-CARRY-GRAPH')
        self.swaps.append(first);self.kernel_first={'A':'1','B':'2'}[first]
        return {'changed':True}
    def health(self,profile):
        self.probes.append(profile);return self.health_map[profile]


class CarryTick(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.up=[100.0];self.logs=[];self.carried=[]
        self.wanted=[True];self.journal=[None];self.phase=[None]
        patches=[mock.patch('agent.RUNTIME',Path(self.tmp.name)),
                 mock.patch.object(pair_auto,'_uptime',lambda:self.up[0]),
                 mock.patch.object(pair_auto,'boot_step',lambda text:self.logs.append(text)),
                 mock.patch.object(pair_auto,'_log',lambda text:None),
                 mock.patch.object(pair_auto,'carry_boot_id',lambda:'boot-1'),
                 mock.patch.object(pair_auto,'boot_carry',lambda profile,role:self.carried.append((profile['id'],role)) or True),
                 mock.patch.object(pair_auto,'read_state',lambda:{'phase':self.phase[0]} if self.phase[0] else None),
                 mock.patch.object(n,'journal_read',lambda:{'phase':self.journal[0]}),
                 mock.patch('boot_resume.wanted',lambda:self.wanted[0])]
        for patch in patches:
            patch.start();self.addCleanup(patch.stop)
        pair_auto._carry_checked[0]=None
        self.b=Fake()
    def tick(self,dt=5):
        self.up[0]+=dt
        return pair_auto.fast_carry_tick(self.b)
    def marker(self):return pair_auto.carry_marker()

    def test_carry_on_the_other_when_saved_first_is_down(self):
        self.assertEqual(self.tick(),'CARRY')
        self.assertEqual(self.b.swaps,['B'])
        self.assertEqual(self.carried,[('B','target')])
        self.assertIn('fast boot: carry on B',self.logs)
        marker=self.marker()
        self.assertTrue(marker['swapped']);self.assertEqual(marker['carrier'],'B');self.assertEqual(marker['boot_id'],'boot-1')

    def test_saved_first_healthy_means_no_swap(self):
        self.b.health_map['A']=True
        self.assertEqual(self.tick(),'BOOT-CARRY-SAVED-FIRST')
        self.assertEqual(self.b.swaps,[]);self.assertEqual(self.carried,[('A','source')])
        self.b.health_map['A']=False
        self.assertEqual(self.tick(),'DONE');self.assertEqual(self.b.swaps,[])

    def test_both_down_waits_without_marker(self):
        self.b.health_map['B']=False
        self.assertEqual(self.tick(),'WAIT');self.assertIsNone(self.marker());self.assertEqual(self.b.swaps,[])
        self.b.health_map['B']=True
        self.assertEqual(self.tick(),'CARRY')

    def test_mode_same_forbids(self):
        self.b.settings['boot_mode']='same'
        self.assertEqual(self.tick(),'MODE');self.assertEqual(self.b.probes,[]);self.assertEqual(self.b.swaps,[])

    def test_not_wanted_forbids(self):
        self.wanted[0]=False
        self.assertEqual(self.tick(),'BOOT-CARRY-NOT-WANTED');self.assertEqual(self.b.probes,[]);self.assertIsNone(self.marker())

    def test_held_journal_forbids_but_rolled_back_allows(self):
        self.journal[0]='COMMITTED'
        self.assertEqual(self.tick(),'JOURNAL');self.assertEqual(self.b.swaps,[])
        self.journal[0]='ROLLED-BACK'
        self.assertEqual(self.tick(),'CARRY')

    def test_running_session_closes_the_window_for_the_boot(self):
        self.phase[0]='STARTING'
        self.assertEqual(self.tick(),'SESSION');self.assertEqual(self.b.probes,[])
        self.phase[0]=None
        self.assertEqual(self.tick(),'DONE');self.assertEqual(self.b.swaps,[])

    def test_kernel_not_the_stock_graph(self):
        self.b.graph=False
        self.assertEqual(self.tick(),'BOOT-CARRY-NO-GRAPH');self.assertEqual(self.b.probes,[])
        self.b.graph=True;self.b.kernel_first='2'
        self.assertEqual(self.tick(),'BOOT-CARRY-KERNEL-ORDER');self.assertEqual(self.b.probes,[]);self.assertEqual(self.b.swaps,[])

    def test_rate_limit_five_seconds(self):
        self.b.health_map['B']=False
        self.assertEqual(self.tick(),'WAIT');count=len(self.b.probes)
        self.assertEqual(pair_auto.fast_carry_tick(self.b),'RATE')
        self.up[0]+=4
        self.assertEqual(pair_auto.fast_carry_tick(self.b),'RATE');self.assertEqual(len(self.b.probes),count)
        self.up[0]+=1
        self.assertEqual(pair_auto.fast_carry_tick(self.b),'WAIT')

    def test_no_new_swap_after_600_s(self):
        self.up[0]=600
        self.assertEqual(self.tick(),'WINDOW');self.assertEqual(self.b.probes,[]);self.assertEqual(self.b.swaps,[])

    def test_back_after_60_s_of_stability_once(self):
        self.assertEqual(self.tick(),'CARRY')
        self.b.health_map['A']=True
        self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')
        for _ in range(11):self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')
        self.assertEqual(self.b.swaps,['B'])
        self.assertEqual(self.tick(),'BACK')
        self.assertEqual(self.b.swaps,['B','A']);self.assertEqual(self.b.kernel_first,'1')
        self.assertIn('fast boot: back to the saved order after 60 s',self.logs)
        marker=self.marker();self.assertFalse(marker['swapped']);self.assertTrue(marker['done'])
        self.b.health_map['A']=False
        for _ in range(3):self.assertEqual(self.tick(),'DONE')
        self.assertEqual(self.b.swaps,['B','A'])

    def test_hysteresis_restarts_when_the_primary_flaps(self):
        self.tick();self.b.health_map['A']=True
        self.tick()
        for _ in range(5):self.tick()
        self.b.health_map['A']=False
        self.assertEqual(self.tick(),'BOOT-CARRY-PRIMARY-WAIT');self.assertIsNone(self.marker()['since'])
        self.b.health_map['A']=True
        self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')
        for _ in range(11):self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')
        self.assertEqual(self.b.swaps,['B'])
        self.assertEqual(self.tick(),'BACK')

    def test_back_still_runs_after_the_window(self):
        self.tick();self.b.health_map['A']=True
        self.up[0]=700
        self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')
        self.up[0]=760
        self.assertEqual(self.tick(),'BOOT-CARRY-STABLE-WAIT')  # the sample gap restarts the streak

    def test_swap_failure_is_not_retried(self):
        self.b.swap_error='COMMAND-FAILED'
        self.assertEqual(self.tick(),'BOOT-CARRY-SWAP-FAILED');self.assertEqual(self.carried,[])
        self.b.swap_error=None
        self.assertEqual(self.tick(),'UNDONE')
        self.assertEqual(self.tick(),'DONE');self.assertEqual(self.b.swaps,[])

    def test_owner_stop_undoes_the_swap(self):
        self.tick();self.wanted[0]=False
        self.assertEqual(self.tick(),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.b.swaps,['B','A']);self.assertEqual(self.b.kernel_first,'1')
        marker=self.marker();self.assertFalse(marker['swapped']);self.assertEqual(marker['released'],'BOOT-CARRY-NOT-WANTED')

    def test_owner_stop_never_swaps(self):
        self.wanted[0]=False
        self.tick();self.tick()
        self.assertEqual(self.b.swaps,[])

    def test_stop_with_graph_already_rebuilt_counts_as_undone(self):
        self.tick();self.b.graph=False;self.wanted[0]=False
        self.assertEqual(self.tick(),'BOOT-CARRY-NOT-WANTED');self.assertFalse(self.marker()['swapped'])

    def test_stop_with_vendor_lock_busy_retries(self):
        self.tick();self.wanted[0]=False;self.b.swap_error='VENDOR-WORKER-BUSY'
        self.assertEqual(self.tick(),'BOOT-CARRY-UNDO-RETRY');self.assertTrue(self.marker()['swapped'])
        self.b.swap_error=None
        self.assertEqual(self.tick(),'BOOT-CARRY-NOT-WANTED');self.assertFalse(self.marker()['swapped']);self.assertEqual(self.b.swaps,['B','A'])

    def test_session_start_leaves_the_kernel_to_the_session(self):
        self.tick();self.phase[0]='RUNNING'
        self.assertEqual(self.tick(),'SESSION')
        self.assertEqual(self.b.swaps,['B']);self.assertEqual(self.marker()['released'],'SESSION')

    def test_release_before_begin_undoes_the_swap(self):
        self.tick()
        self.assertTrue(pair_auto.fast_carry_release(self.b))
        self.assertEqual(self.b.swaps,['B','A']);self.assertEqual(self.marker()['released'],'BEGIN')
        self.assertEqual(self.tick(),'DONE')

    def test_release_without_marker_is_a_noop(self):
        self.assertTrue(pair_auto.fast_carry_release(self.b));self.assertEqual(self.b.swaps,[])

    def test_release_failure_is_reported_not_raised(self):
        self.tick();self.b.swap_error='VENDOR-WORKER-BUSY'
        self.assertFalse(pair_auto.fast_carry_release(self.b));self.assertTrue(self.marker()['swapped'])


UCI='\n'.join(["route_policy.@rule[0].tunnel_id='1'","route_policy.@rule[0].enabled='1'","route_policy.@rule[1].tunnel_id='2'",
               "route_policy.@rule[1].enabled='1'","route_policy.gl_process_vpn.tunnel_id='9'","route_policy.gl_process_vpn.mark='0x9000'"])


class Kernel:
    def __init__(self):
        self.route=['-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL1_ROUTE_POLICY','-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL2_ROUTE_POLICY']
        self.local=['-A TUNNEL9_LOCAL_POLICY -m owner --uid-owner 0 -j MARK --set-xmark 0x9000/0xf000']
        self.marks=['-A TUNNEL1_ROUTE_POLICY -m comment --comment t1 -j MARK --set-xmark 0x1000/0xf000',
                    '-A TUNNEL2_ROUTE_POLICY -m comment --comment t2 -j MARK --set-xmark 0x2000/0xf000']
        self.restores=0;self.deleted=[];self.calls=[]
    def save(self):return '\n'.join(['*mangle']+self.route+self.local+self.marks+['COMMIT'])+'\n'
    def command(self,args,timeout=None):
        self.calls.append(args[:2] if args[0]=='uci' else args[:1])
        if args[:2]==['uci','show']:return UCI.encode()
        if args[0]=='iptables-save':return self.save().encode()
        if args[0]=='iptables-restore':
            self.restores+=1
            text=Path(args[-1]).read_text()
            self.route=[l for l in text.splitlines() if l.startswith('-A ROUTE_POLICY ')]
            self.local=[l for l in text.splitlines() if l.startswith('-A TUNNEL9_LOCAL_POLICY ')]
            return b''
        if args[0]=='conntrack':self.deleted.append(args[-1]);return b''
        raise AssertionError(args)


class CarrySwap(unittest.TestCase):
    def setUp(self):
        self.k=Kernel();self.busy=[False]
        self_sections=self.sections=[[{'.type':'rule','enabled':'1','via':'wgclient1','tunnel_id':'1'},{'.type':'rule','enabled':'1','via':'ovpnclient1','tunnel_id':'2'}]]
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        patches=[mock.patch.object(n,'command',self.k.command),mock.patch.object(n,'RUNTIME',Path(self.tmp.name)),
                 mock.patch('device_profile.detect',lambda:'mt3000'),mock.patch('rollback_recovery.rtp_lock_busy',lambda:self.busy[0]),
                 # review a12-9: the profile of each tunnel comes from its rule (via) and the pair selection, not from the policy order
                 mock.patch.object(n.Linux,'policy',lambda self:{'settings':{},'sections':self_sections[0]}),
                 mock.patch.object(n,'choose',lambda data,profiles:{'source':{'id':'A','interface':'wgclient1'},'target':{'id':'B','interface':'ovpnclient1'}}),
                 mock.patch.object(n,'inventory',lambda:{'profiles':[]}),mock.patch.object(n.Linux,'dns_mark_sync',lambda self,mangle=None:None)]
        for patch in patches:
            patch.start();self.addCleanup(patch.stop)
        self.b=object.__new__(n.Linux)

    def test_plan_with_the_swapped_order_swaps_only_the_two_jumps(self):
        payload,old_first,changed=fast_policy.plan(self.k.save(),['2','1'],'9','0x9000')
        self.assertTrue(changed);self.assertEqual(old_first,'1')
        self.assertLess(payload.index('TUNNEL2_ROUTE_POLICY'),payload.index('TUNNEL1_ROUTE_POLICY'))

    def test_view(self):
        self.assertEqual(self.b.carry_view(),{'profiles':['A','B'],'tunnels':['1','2'],'kernel_first':'1'})

    def test_swap_to_the_other_then_back_is_one_restore_each(self):
        self.assertEqual(self.b.carry_swap('B'),{'changed':True,'first':'2'})
        self.assertEqual(self.k.restores,1);self.assertEqual(self.b.carry_view()['kernel_first'],'2')
        self.assertEqual(self.k.deleted,['0x1000/0xf000'])
        self.assertEqual(self.b.carry_swap('A')['changed'],True)
        self.assertEqual(self.k.restores,2);self.assertEqual(self.b.carry_view()['kernel_first'],'1')

    def test_pairing_by_rule_not_by_position(self):
        # the reserve's rule saved first: tunnel 1 belongs to the reserve profile B
        self.sections[0]=[{'.type':'rule','enabled':'1','via':'ovpnclient1','tunnel_id':'1'},{'.type':'rule','enabled':'1','via':'wgclient1','tunnel_id':'2'}]
        self.assertEqual(self.b.carry_view()['profiles'],['B','A'])
        self.sections[0]=[{'.type':'rule','enabled':'1','via':'wgclient1','tunnel_id':'7'},{'.type':'rule','enabled':'1','via':'ovpnclient1','tunnel_id':'2'}]
        with self.assertRaises(n.Refused) as caught:self.b.carry_view()
        self.assertEqual(caught.exception.args[0],'BOOT-CARRY-ORDER')

    def test_swap_to_the_current_first_is_a_noop(self):
        self.assertEqual(self.b.carry_swap('A')['changed'],False);self.assertEqual(self.k.restores,0)

    def test_never_touches_uci_or_rtp(self):
        self.b.carry_swap('B');self.b.carry_swap('A')
        self.assertEqual(sorted({tuple(c) for c in self.k.calls}),[('conntrack',),('iptables-restore',),('iptables-save',),('uci','show')])

    def test_refusals(self):
        with self.assertRaises(n.Refused) as caught:self.b.carry_swap('X')
        self.assertEqual(caught.exception.args[0],'BOOT-CARRY-PROFILE')
        self.busy[0]=True
        with self.assertRaises(n.Refused) as caught:self.b.carry_swap('B')
        self.assertEqual(caught.exception.args[0],'VENDOR-WORKER-BUSY');self.assertEqual(self.k.restores,0)
        self.busy[0]=False
        self.k.route.append('-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL3_ROUTE_POLICY')
        with self.assertRaises(n.Refused) as caught:self.b.carry_swap('B')
        self.assertEqual(caught.exception.args[0],'BOOT-CARRY-GRAPH');self.assertEqual(self.k.restores,0)


LANE_UCI=chr(10).join(["route_policy.@rule[0].tunnel_id='5'","route_policy.@rule[0].enabled='1'","route_policy.@rule[1].tunnel_id='1'",
                    "route_policy.@rule[1].enabled='1'","route_policy.@rule[2].tunnel_id='2'","route_policy.@rule[2].enabled='1'",
                    "route_policy.gl_process_vpn.tunnel_id='5'","route_policy.gl_process_vpn.mark='0x2000'"])


class LaneKernel(Kernel):
    """a12-56 O1 (MT3000 18.11.2026): the lane rule of GL stands above the pair; its jump is in ROUTE_POLICY and its rule is in UCI."""
    def __init__(self):
        Kernel.__init__(self)
        lane='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL5_ROUTE_POLICY'
        self.route=[lane]+self.route
        self.local=['-A TUNNEL5_LOCAL_POLICY -m owner --uid-owner 0 -j MARK --set-xmark 0x2000/0xf000']
        self.marks.append('-A TUNNEL5_ROUTE_POLICY -m set --match-set dst_net5 dst -j MARK --set-xmark 0x2000/0xf000')
    def command(self,args,timeout=None):
        self.calls.append(args[:2] if args[0]=='uci' else args[:1])
        if args[:2]==['uci','show']:return LANE_UCI.encode()
        if args[0]=='iptables-restore':
            self.restores+=1
            text=Path(args[-1]).read_text()
            self.route=[l for l in text.splitlines() if l.startswith('-A ROUTE_POLICY ')]
            self.local=[l for l in text.splitlines() if l.startswith('-A TUNNEL5_LOCAL_POLICY ')]
            return b''
        self.calls.pop()
        return Kernel.command(self,args,timeout)


class CarryWithLanes(CarrySwap):
    """The same view / swap, with a lane rule above the pair (the boot carry must still read and swap the pair)."""
    def setUp(self):
        CarrySwap.setUp(self)
        self.k=LaneKernel()
        patch=mock.patch.object(n,'command',self.k.command);patch.start();self.addCleanup(patch.stop)
        lane={'.type':'rule','enabled':'1','via':'wgclient2','killswitch':'1','tunnel_id':'5','to_type':'ipset','to':'dst_net5'}
        self.sections[0]=[lane,{'.type':'rule','enabled':'1','via':'wgclient1','tunnel_id':'1'},{'.type':'rule','enabled':'1','via':'ovpnclient1','tunnel_id':'2'}]

    def test_plan_with_the_swapped_order_swaps_only_the_two_jumps(self):
        payload,old_first,changed=fast_policy.plan(self.k.save(),['2','1'],'5','0x2000',frozenset({'5'}))
        self.assertTrue(changed);self.assertEqual(old_first,'1')
        self.assertLess(payload.index('TUNNEL2_ROUTE_POLICY'),payload.index('TUNNEL1_ROUTE_POLICY'))
        self.assertLess(payload.index('TUNNEL5_ROUTE_POLICY'),payload.index('TUNNEL2_ROUTE_POLICY'))  # the lane jump stays first
        with self.assertRaises(fast_policy.Unsupported):fast_policy.plan(self.k.save(),['2','1'],'5','0x2000')

    def test_swap_keeps_the_lane_jump_on_top(self):
        self.assertEqual(self.b.carry_swap('B'),{'changed':True,'first':'2'})
        self.assertEqual([l.rsplit('TUNNEL',1)[1][0] for l in self.k.route],['5','2','1'])
        self.assertEqual(self.b.carry_view()['kernel_first'],'2')

    def test_a_lane_that_is_not_constrained_is_not_skipped(self):
        self.sections[0][0].pop('to_type');self.sections[0][0].pop('to')
        with self.assertRaises(n.Refused) as caught:self.b.carry_view()
        self.assertEqual(caught.exception.args[0],'BOOT-CARRY-GRAPH')

    def test_a_third_pair_like_jump_is_still_refused(self):
        self.k.route.append('-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL3_ROUTE_POLICY')
        with self.assertRaises(n.Refused) as caught:self.b.carry_view()
        self.assertEqual(caught.exception.args[0],'BOOT-CARRY-GRAPH')

    def test_refusals(self):pass  # the base refusal case reads the two-rule kernel
    def test_pairing_by_rule_not_by_position(self):pass  # the base case rebuilds the rules without the lane


if __name__=='__main__':
    unittest.main()
