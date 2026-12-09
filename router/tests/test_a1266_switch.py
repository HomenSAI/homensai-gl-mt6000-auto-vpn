# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-66 (private/fix-a1266/SWITCH-FIX.ru.md): the pair switch that never waits for GL's rtp2.sh. Python twin of
tests/lua/test_a1266_switch.lua: the shared cases are current, the pair-only direct write of the lane layout (Linux.apply_fast lanes),
the no-wait gate / re-assert rules of native_switch, and the owner setting switch_nowait (default on)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
sys.path.insert(0,str(HERE))
import gen_switch_nowait_cases as G  # noqa: E402
import native_switch as n  # noqa: E402
import setup_config  # noqa: E402
import switch_nowait as S  # noqa: E402
from test_fast_policy import MANGLE  # noqa: E402

J='-A ROUTE_POLICY -m addrtype ! --dst-type LOCAL -j TUNNEL%s_ROUTE_POLICY'
J5,J4=J%'5841',J%'4192'
LMANGLE=MANGLE.replace(J5,J%'676'+'\n'+J%'9231'+'\n'+J5)
LOCAL_HEAD=':TUNNEL10100_LOCAL_POLICY - [0:0]'
LOCAL_RULE='-A TUNNEL10100_LOCAL_POLICY -m comment --comment "TUNNEL10100 rule for set mark" -m connmark --mark 0x0/0xf000 -m mark --mark 0x0/0xf000 -m owner --gid-owner 20000 -j MARK --set-xmark 0x1000/0xf000'


def full_lanes(first='5841',second='4192'):
    """GL's full live lane layout (gen_switch_nowait_cases.full) plus the router's own process chain of gl_process_vpn."""
    text=G.full(first,second)
    return text.replace(':ROUTE_POLICY - [0:0]\n',':ROUTE_POLICY - [0:0]\n'+LOCAL_HEAD+'\n').replace('COMMIT\n',LOCAL_RULE+'\nCOMMIT\n')


LUCI=("route_policy.gl_process_vpn=rule_process\nroute_policy.gl_process_vpn.tunnel_id='10100'\nroute_policy.gl_process_vpn.enabled='1'\n"
      "route_policy.gl_process_vpn.mark='0x1000'\nroute_policy.@rule[0].tunnel_id='676'\nroute_policy.@rule[1].tunnel_id='9231'\n"
      "route_policy.@rule[2].tunnel_id='4192'\nroute_policy.@rule[3].tunnel_id='5841'\n")


class SharedCases(unittest.TestCase):
    def test_file_current(self):
        self.assertEqual((HERE/'switch_nowait_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_switch_nowait_cases.py')

    def test_rules(self):
        self.assertTrue(S.enabled({}) and S.enabled(None) and not S.enabled({'switch_nowait':False}))
        self.assertEqual(S.gate(['VENDOR-WORKER-BUSY'],True),'tolerated')
        self.assertEqual(S.gate(['VENDOR-SETTLING'],True),'blocked')
        self.assertEqual(S.gate(['VENDOR-WORKER-BUSY'],False),'blocked','without a resolved pair nothing is tolerated')
        self.assertFalse(S.active({'pair':True,'reapply':True,'setting':True,'fast':True,'ready':True}),'a kernel repair never')
        state=None
        for _ in range(S.REASSERT_LIMIT):
            action,state=S.reassert(state,{'drift':True,'now':100+10*state['count'] if state else 100})
            self.assertEqual(action,'reassert')
        self.assertEqual(S.reassert(state,{'drift':True,'now':1000})[0],'limit')
        self.assertEqual(S.reassert(None,{'drift':None,'now':1})[0],'wait','an unplannable graph is never counted')


class ApplyFastLanes(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(n,'RUNTIME',Path(self.tmp.name));p.start();self.addCleanup(p.stop)

    def backend(self):
        b=n.Linux.__new__(n.Linux)
        b._lane_tunnels=lambda data=None:frozenset({'676','9231'})
        return b

    def run_fast(self,lanes,mangle=None):
        mangle=mangle if mangle is not None else full_lanes()
        state={'mangle':mangle};writes=[];deleted=[]
        def command(args,timeout=5):
            if args[:2]==['uci','show']:return LUCI.encode()
            if args[0]=='iptables-save':return state['mangle'].encode()
            if args[0]=='conntrack':deleted.append(args[3]);return b''
            raise AssertionError(args)
        def write(args,timeout=5):
            writes.append(args[0])
            payload=open(args[2]).read()
            route=[l for l in payload.splitlines() if l.startswith('-A ROUTE_POLICY ')]
            lines=state['mangle'].splitlines();at=next(i for i,l in enumerate(lines) if l.startswith('-A ROUTE_POLICY '))
            rest=[l for l in lines if not l.startswith('-A ROUTE_POLICY ')]
            state['mangle']='\n'.join(rest[:at]+route+rest[at:])+'\n'
            return b''
        with patch.object(n,'command',side_effect=command):
            result=self.backend().apply_fast(write,lanes=lanes)
        return result,writes,deleted,state['mangle']

    def test_not_asked_the_lane_layout_stays_with_the_vendor_rebuild(self):
        import fast_policy
        with self.assertRaises(fast_policy.Unsupported) as caught:self.run_fast(False)
        self.assertEqual(str(caught.exception),'FAST-RULES')

    def test_asked_only_the_pair_jumps_swap(self):
        result,writes,deleted,after=self.run_fast(True)
        self.assertEqual((result['used'],result['changed'],result['lanes']),(True,True,2))
        self.assertEqual(writes,['iptables-restore']);self.assertEqual(deleted,['0x2000/0xf000'],'the flows of the WG channel just left')
        route=[l for l in after.splitlines() if l.startswith('-A ROUTE_POLICY ')]
        self.assertEqual(route[2:],[J%'676',J%'9231',J4,J5])

    def test_codex_r3_a_half_built_graph_is_never_written(self):
        import fast_policy
        full=full_lanes();luci=LUCI
        def command(args,timeout=5):
            if args[:2]==['uci','show']:return luci.encode()
            if args[0]=='iptables-save':return state.encode()
            raise AssertionError(args)
        for broken in (full.replace(' -m set --match-set dst_net676 dst -j DROP',' -j DROP'),
                       full.replace('-A TUNNEL4192_ROUTE_POLICY -m mark --mark 0x0/0xf000 -j DROP\n','')):
            state=broken
            with patch.object(n,'command',side_effect=command):
                with self.assertRaises(fast_policy.Unsupported) as caught:self.backend().apply_fast(lambda a,timeout=5:b'',lanes=True)
                self.assertEqual(str(caught.exception),'FAST-GRAPH-SHAPE')
                self.assertIsNone(self.backend().fast_drift(True),'GL mid-rebuild: unknown, never counted')

    def test_a_lane_below_the_pair_is_not_the_lane_layout(self):
        import fast_policy
        below=MANGLE.replace(J5,J%'676'+'\n'+J5).replace(J4,J4+'\n'+J%'9231')
        with self.assertRaises(fast_policy.Unsupported):self.run_fast(True,below)


class Fake:
    """The no-wait part of a backend: UCI order, kernel order, drift and re-assert."""
    def __init__(self):
        self.uci=['r2','r1'];self.kernel=['r1','r2'];self.hash='h';self.reasserts=0
    def order(self):return list(self.uci),self.hash
    def fast_drift(self,lanes=False):return self.kernel!=self.uci
    def fast_reassert(self,write,lanes=False):self.reasserts+=1;self.kernel=list(self.uci)
    def switch_nowait_enabled(self):return True
    def fast_switch_enabled(self):return True
    def fast_ready(self,lanes=False):return (lanes is True),None


class NowaitRules(unittest.TestCase):
    def setUp(self):
        p=patch.object(n,'_flog',lambda line:self.lines.append(line));p.start();self.addCleanup(p.stop)
        self.lines=[]

    def test_nowait_on(self):
        b=Fake();journal={'pair_transition':{'destination_role':'target'}}
        self.assertTrue(n.nowait_on(b,journal))
        self.assertFalse(n.nowait_on(b,dict(journal,activation_reapply=True)))
        self.assertFalse(n.nowait_on(object(),journal),'a backend without the methods: the old path')
        b.fast_ready=lambda lanes=False:(False,'FAST-GRAPH-SHAPE')
        self.assertFalse(n.nowait_on(b,journal));self.assertTrue(self.lines[-1].startswith('PAIR-FAST-FALLBACK: '))

    def test_a1268_every_decision_is_recorded_in_ram(self):
        """a12-68 (OVPN-FAST-FIX F2): the stand saw no PAIR-FAST-* code - the decision is now in RAM for every pair switch, with
        the reason (setting off and fast_switch off included, they used to leave no trace). Lua twin: test_a1266_switch.lua (a1268)."""
        import tempfile
        from pathlib import Path
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        p=patch.object(n,'RUNTIME',Path(temp.name));p.start();self.addCleanup(p.stop)
        read=lambda:json.loads((Path(temp.name)/n.FAST_DECISION).read_text())
        journal={'tx':'ab'*16,'pair_transition':{'destination_role':'target'}}
        b=Fake();n.nowait_on(b,journal)
        self.assertEqual({k:v for k,v in read().items() if k!='time'},{'tx':'ab'*16,'on':True,'setting':True,'fast':True,'ready':True,'reason':'READY'})
        b.fast_ready=lambda lanes=False:(False,'FAST-RULES');n.nowait_on(b,journal);self.assertEqual((read()['on'],read()['reason']),(False,'FAST-RULES'))
        b.fast_switch_enabled=lambda:False;n.nowait_on(b,journal);self.assertEqual(read()['reason'],'FAST-SWITCH-OFF')
        b.switch_nowait_enabled=lambda:False;n.nowait_on(b,journal);self.assertEqual(read()['reason'],'FAST-NOWAIT-OFF')

    def test_gate(self):
        with self.assertRaises(n.Refused):n.nowait_gate(None,['VENDOR-WORKER-BUSY'],{})
        ctx={'nowait':True}
        n.nowait_gate(ctx,['VENDOR-WORKER-BUSY'],{});n.nowait_gate(ctx,['VENDOR-WORKER-BUSY'],{})
        self.assertEqual([l.split(':')[0] for l in self.lines],['PAIR-FAST-VENDOR-BUSY-IGNORED'],'one line per transaction')
        with self.assertRaises(n.Refused):n.nowait_gate(ctx,['VENDOR-SETTLING'],None)

    def test_watch_bounded(self):
        b=Fake();ctx={'fast':True};journal={'after':['r2','r1'],'hash':'h','rtp_dispatched':True,'control_revision':'7'*32}
        clock=[100.0]
        with patch.object(n.time,'monotonic',lambda:clock[0]),patch.object(n,'require_control_revision',lambda r:None),patch('auto_control.control_lock'):
            for _ in range(S.REASSERT_LIMIT):
                b.kernel=['r1','r2'];self.assertEqual(n.fast_watch(b,ctx,journal,None),'reasserted');clock[0]+=S.REASSERT_SPACING
            b.kernel=['r1','r2']
            with self.assertRaises(n.Refused) as caught:n.fast_watch(b,ctx,journal,None)
        self.assertEqual(str(caught.exception),'PAIR-FAST-REASSERT-LIMIT');self.assertEqual(b.reasserts,S.REASSERT_LIMIT)
        # Codex R1/R2: rtp_dispatched journaled before the re-assert write; the DNS mark follows under the control fence
        written=[];b3=Fake();b3.dns_mark_sync=lambda:'dns'
        journal3={'after':['r2','r1'],'hash':'h','rtp_dispatched':False,'control_revision':'7'*32}
        with patch.object(n,'journal_write',lambda j:written.append(dict(j))),patch.object(n,'require_control_revision',lambda r:None),\
                patch('auto_control.control_lock') as lock:
            self.assertEqual(n.fast_watch(b3,{'fast':True},journal3,None),'reasserted')
        self.assertEqual([w['rtp_dispatched'] for w in written],[True]);self.assertEqual(b3.dns_mark,'dns');self.assertTrue(lock.called)
        b2=Fake();b2.uci=['r1','r2']  # UCI is not ours any more: nothing to re-assert (the order checks refuse)
        self.assertEqual(n.fast_watch(b2,{'fast':True},journal,None),'none')
        self.assertEqual(n.fast_watch(Fake(),{'fast':False},journal,None),'none')


class FormalModel(unittest.TestCase):
    """tools/formal/switch_nowait_check.py: exhaustive interleaving with GL rebuilds, GL busy, Stop and power cuts."""
    def setUp(self):
        sys.path.insert(0,str(HERE.parents[1]/'tools/formal'))
        import switch_nowait_check as M
        self.M=M

    def test_no_violation(self):
        count,terminal,found=self.M.run()
        self.assertEqual(found,{});self.assertGreater(terminal['COMMITTED'],0);self.assertGreater(count,1000)

    def test_the_model_sees_the_old_failure(self):
        # mutation: the old rule (any GL-busy blocker refuses) -> a healthy switch rolls back: the a3/a5 give-up of 21.11
        with patch.object(self.M.S,'gate',lambda blockers,has_current:'blocked' if blockers else 'clear'):
            found=self.M.run()[2]
        self.assertIn('NO-GIVE-UP',found)
        # mutation: a rollback that releases the guard is seen as an open kill switch
        real=self.M.rollback
        with patch.object(self.M,'rollback',lambda st:real(st)[:3]+('none',)+real(st)[4:]):
            found=self.M.run()[2]
        self.assertIn('KILL-SWITCH-OPEN',found)
        # mutation (Codex R1): a re-assert that does not journal rtp_dispatched -> the rollback undoes only UCI, the kernel stays on the destination
        with patch.object(self.M,'REASSERT_JOURNALS',False):
            found=self.M.run()[2]
        self.assertIn('ROLLBACK-INCONSISTENT',found)


class Setting(unittest.TestCase):
    def test_write_paths_and_default_on(self):
        main=setup_config.response_payload({'metric':'websites','switch_nowait':False})['main']
        self.assertEqual(main['switch_nowait'],'0')
        with self.assertRaises(Exception):setup_config.response_payload({'metric':'websites','switch_nowait':'no'})
        inventory=(LIB/'inventory.lua').read_text(encoding='utf-8')
        self.assertIn("main.switch_nowait=s.switch_nowait~='0'",inventory,'absent = on')
        for path in ('lua/setup.lua','setup_save.lua'):self.assertIn('switch_nowait=true',(LIB/path).read_text(encoding='utf-8'))
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);cfg=Path(tmp.name)/'homensai_vpn'
        b=n.Linux.__new__(n.Linux)
        with patch.object(n,'FAST_SWITCH_CONFIG',cfg):
            self.assertFalse(b.switch_nowait_enabled(),'no package config: off')
            cfg.write_text("config main 'main'\n    option enabled '1'\n");self.assertTrue(b.switch_nowait_enabled())
            cfg.write_text("config main 'main'\n    option switch_nowait '0'\n");self.assertFalse(b.switch_nowait_enabled())


if __name__=='__main__':
    unittest.main()
