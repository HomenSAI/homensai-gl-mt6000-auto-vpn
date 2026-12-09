# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-71 (B2, MT3000 22.11.2026 stand -70 with 3 lanes, private/fix-a1270/test70-B, private/fix-a1270/MULTI-71.ru.md): the restore of a pair
(RESERVE-FAILED-PRIMARY-VERIFIED) took the stock rtp2.sh behind a 60 s vendor_settled wait (the two-tunnel fast path refuses a lane layout),
COMMAND-FAILED -> SUPERVISOR-EXIT-RECOVERY -> KERNEL-POLICY-UNVERIFIED x2 -> ROLLBACK-GIVEN-UP, LAN dead 4-7 min (3 of 3).
Python twin of tests/lua/test_a1271_multi_restore.lua; shared cases: switch_nowait_cases.json (restore_lanes, restore_tolerated)."""
import json
import sys
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
sys.path.insert(0,str(HERE))
import copy  # noqa: E402
import native_switch as n  # noqa: E402
import pair_auto as pair  # noqa: E402
import rollback_recovery as rr  # noqa: E402
import switch_nowait as S  # noqa: E402


class SharedCases(unittest.TestCase):
    def test_cases(self):
        c=json.loads((HERE/'switch_nowait_cases.json').read_text(encoding='utf-8'))
        self.assertGreater(len(c['restore_lanes']),5);self.assertGreater(len(c['restore_tolerated']),50)
        for row in c['restore_lanes']:self.assertEqual(S.restore_lanes(row['facts']),row['expect'],row)
        for row in c['restore_tolerated']:self.assertEqual(S.restore_tolerated(row['blockers'],row['has_current'],row['fast_used']),row['expect'],row)


class LaneBackend:
    """A 3-lane router: the two-tunnel fast path refuses (FAST-RULES) unless fast_lanes, then the stock rtp2.sh runs."""
    fast_lanes=False
    def __init__(self,setting=True,busy=False):
        self.setting=setting;self.busy=busy;self.log=[];self.fast_path=None
    def switch_nowait_enabled(self):return self.setting
    def fast_switch_enabled(self):return True
    def fast_ready(self,lanes=False):return (lanes is True),(None if lanes is True else 'FAST-RULES')
    def apply(self,write_command=None):
        lanes=self.fast_lanes is True
        self.log.append('direct' if lanes else 'rtp2')
        self.fast_path={'used':lanes}
    def apply_lanes(self,write_command=None,lanes=False):
        previous=self.fast_lanes;self.fast_lanes=lanes is True
        try:self.apply(write_command=write_command)
        finally:self.fast_lanes=previous is True
    def diagnostic(self):
        return (['VENDOR-WORKER-BUSY'],{'source':{}}) if self.busy else ([],{'source':{}})


PAIR={'pair_transition':{'x':1}}


class PairApply(unittest.TestCase):
    def test_restore_takes_the_direct_write_of_the_lane_layout(self):
        b=LaneBackend();n.pair_apply(b,dict(PAIR))
        self.assertEqual(b.log,['direct']);self.assertIs(b.fast_lanes,False,'the flag never outlives the apply')
        n.pair_apply(b,dict(PAIR),lambda *a,**k:b'')
        self.assertEqual(b.log,['direct','direct'])

    def test_flag_reset_on_error(self):
        b=LaneBackend()
        def boom(write_command=None):raise n.Refused('COMMAND-FAILED')
        b.apply=boom
        with self.assertRaises(n.Refused):n.pair_apply(b,dict(PAIR))
        self.assertIs(b.fast_lanes,False)

    def test_old_paths_unchanged(self):
        for backend,journal in ((LaneBackend(setting=False),dict(PAIR)),(LaneBackend(),dict(PAIR,activation_reapply=True)),(LaneBackend(),{})):
            n.pair_apply(backend,journal);self.assertEqual(backend.log,['rtp2'],journal)

    def test_direct_ready_only_for_a_plannable_pair_switch(self):
        self.assertTrue(n.direct_ready(LaneBackend(),dict(PAIR)))
        self.assertFalse(n.direct_ready(LaneBackend(setting=False),dict(PAIR)))
        self.assertFalse(n.direct_ready(LaneBackend(),dict(PAIR,activation_reapply=True)))
        self.assertFalse(n.direct_ready(object(),dict(PAIR)))

    def test_fast_used(self):
        b=LaneBackend();self.assertFalse(n.fast_used(b));n.pair_apply(b,dict(PAIR));self.assertTrue(n.fast_used(b))


class Settled(unittest.TestCase):
    def run_settled(self,fast_used):
        b=LaneBackend(busy=True);t=[0.0]
        def clock():return t[0]
        def sleep(s):t[0]+=s
        result=rr.settled(b,clock=clock,sleep=sleep,fast_used=fast_used)
        return result,t[0]
    def test_busy_gl_after_the_direct_write_is_no_wait(self):
        (blockers,current),waited=self.run_settled(True)
        self.assertEqual(blockers,['VENDOR-WORKER-BUSY']);self.assertEqual(waited,0)

    def test_without_the_direct_write_the_old_bounded_wait_runs(self):
        _,waited=self.run_settled(False)
        self.assertGreaterEqual(waited,rr.SETTLE_SECONDS)


class RestoreSelection(unittest.TestCase):
    """nano-review l71b: the Python vendor-rebuild selection takes the allowance of Lua recovery.rebuild.selection (settled without the GL-busy wait,
    GL busy is no blocker) when the direct write is plannable; the cases are the shared restore_tolerated rows."""
    def run_selection(self,blockers,has_current,direct):
        class B:
            def diagnostic(self):return list(blockers),({'source':{}} if has_current else None)
        t=[0.0]
        def sleep(s):t[0]+=s
        got=rr.restore_selection(B(),direct,clock=lambda:t[0],sleep=sleep)
        return got,t[0]

    def test_shared_cases(self):
        c=json.loads((HERE/'switch_nowait_cases.json').read_text(encoding='utf-8'))
        used=0
        for row in c['restore_tolerated']:
            if not (isinstance(row['blockers'],list) and row['blockers'] and row['fast_used'] in (True,False) and row['has_current'] in (True,False)):continue
            used+=1
            (blockers,_),waited=self.run_selection(row['blockers'],row['has_current'],row['fast_used'])
            self.assertEqual(blockers,[] if row['expect'] else row['blockers'],row)
            if row['expect']:self.assertEqual(waited,0,row)
        self.assertGreater(used,20)

    def test_busy_gl_after_the_direct_write_is_no_blocker_and_no_wait(self):
        (blockers,current),waited=self.run_selection(['VENDOR-WORKER-BUSY'],True,True)
        self.assertEqual(blockers,[]);self.assertEqual(waited,0);self.assertIsInstance(current,dict)

    def test_without_the_direct_write_it_waits_and_refuses_as_before(self):
        (blockers,_),waited=self.run_selection(['VENDOR-WORKER-BUSY'],True,False)
        self.assertEqual(blockers,['VENDOR-WORKER-BUSY']);self.assertGreaterEqual(waited,rr.SETTLE_SECONDS)

    def test_a_real_blocker_stays_even_with_the_direct_write(self):
        (blockers,_),_=self.run_selection(['KERNEL-POLICY-UNVERIFIED'],True,True)
        self.assertEqual(blockers,['KERNEL-POLICY-UNVERIFIED'])

    def test_rebuild_uses_the_selection_and_direct_ready(self):
        import inspect
        src=inspect.getsource(rr.rebuild)
        self.assertIn('restore_selection(backend,direct)',src);self.assertIn('n.direct_ready(backend,journal)',src)

GAP=json.loads((HERE/'verify_gap_cases.json').read_text(encoding='utf-8'))


def gap_input(age):
    case=next(c for c in GAP['cases'] if c['expect'] is not None)
    previous=copy.deepcopy(GAP['base']);previous.update(copy.deepcopy(case.get('previous',{})))
    previous['channel_path'].update(copy.deepcopy(case.get('path',{})))
    roles=case.get('roles',{'source_id':GAP['source'],'target_id':GAP['target']})
    return previous,case['blockers'],previous['channel_path']['checked_at']+age,roles


class LaneGap(unittest.TestCase):
    """B4: the pair lamp flashed BLOCKED 4-30 s while an own lane apply restarted a lane tunnel (stand -70): the gap lasts longer then."""
    def test_limit(self):
        self.assertEqual(pair.lane_gap_limit(None,100),pair.VERIFY_GAP_SECONDS)
        self.assertEqual(pair.lane_gap_limit({'phase':'APPLYING','time':1},100),pair.LANE_GAP_SECONDS)
        self.assertEqual(pair.lane_gap_limit({'phase':'DONE','time':80},100),pair.LANE_GAP_SECONDS)
        self.assertEqual(pair.lane_gap_limit({'phase':'DONE','time':60},100),pair.VERIFY_GAP_SECONDS)
        self.assertEqual(pair.lane_gap_limit({'phase':'DONE','time':200},100),pair.VERIFY_GAP_SECONDS,'a time in the future is no lane apply')
        self.assertEqual(pair.lane_gap_limit('x',100),pair.VERIFY_GAP_SECONDS)

    def test_gap_outlives_the_old_bound_only_with_the_longer_limit(self):
        previous,blockers,now,roles=gap_input(40)
        self.assertIsNone(pair.verify_gap(previous,list(blockers),now,roles),'without a lane apply: BLOCKED as before')
        self.assertIsNone(pair.verify_gap(previous,list(blockers),now,roles,pair.VERIFY_GAP_SECONDS))
        got=pair.verify_gap(previous,list(blockers),now,roles,pair.LANE_GAP_SECONDS)
        self.assertIsNotNone(got);self.assertEqual(got['blockers'],[]);self.assertIs(got['verifying'],True)
        previous,blockers,now,roles=gap_input(61)
        self.assertIsNone(pair.verify_gap(previous,list(blockers),now,roles,pair.LANE_GAP_SECONDS),'bounded')

    def test_a_real_blocker_is_never_kept(self):
        previous,_,now,roles=gap_input(40)
        self.assertIsNone(pair.verify_gap(previous,['KERNEL-POLICY-UNVERIFIED'],now,roles,pair.LANE_GAP_SECONDS))


if __name__=='__main__':
    unittest.main()
