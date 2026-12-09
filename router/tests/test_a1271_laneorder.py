"""a12-71 laneorder (owner 23.11.2026, golden rule; stand -71d test P4, WG lane 676):
1. the lane repair walks the servers of GL's own list in order (No.1 -> No.2 -> No.3, wrapping), never the latency order of the view: a block
   of No.1 (2061) took No.3 (2056) instead of the live No.2 (2057); the product's own re-sort of the profiles file by latency does not run while
   the current server of a lane is dead (server_pick job, plan_profiles_order);
2. the pair lamp does not flash BLOCKED while a lane is repaired: the gap of the verification waits (VENDOR-WORKER-BUSY of GL's own worker)
   continues on the proof the gap itself published (gap_proof), because the channel path of a gap publication is unconfirmed after 15 s, and
   a lane under repair (status.lanes.dispatches) or an apply in the journal lifts the bound to LANE_GAP_SECONDS;
3. SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059) reaches the log once per lane episode.
The shared decision cases are in a1271_lanes_cases.json (gen_a1271_lanes_cases.py), the Lua twin is lua/test_a1271_laneorder.lua."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB))
import agent  # noqa: E402
import lane_dispatch as D  # noqa: E402
import native_switch as n  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_pick as S  # noqa: E402
import test_pair_manual_directions as fixture  # noqa: E402
import test_server_pick as TSP  # noqa: E402
import test_verify_gap as V  # noqa: E402

CASES=json.loads((HERE/'server_pick_cases.json').read_text(encoding='utf-8'))
NOW=fixture.NOW


def _jobs():
    return {c['name']:c for c in CASES['job']}


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))


class ListOrder(unittest.TestCase):
    """Error 1: the repair target follows GL's list order (the shared cases are run by test_a1271_lanes_repair too; here the named scenarios)."""
    def decide(self,name):
        data=json.loads((HERE/'a1271_lanes_cases.json').read_text(encoding='utf-8'))
        c=next(x for x in data['cases'] if x['name'].startswith(name))
        dispatch,_=D.decide_all(c['view'],c['settings'],c['ctx'],c['now'],c['memories'] or None)
        want=c['expect']['decision']
        return next(d for d in dispatch['decisions'] if d['lane_id']==want['lane_id']),want

    def test_p4_wg1_the_failed_no1_is_followed_by_no2_not_by_the_faster_no3(self):
        got,want=self.decide('GL list order: the failed No.1 is followed by No.2')
        self.assertEqual((got['to'],got['verified'],got['execute']),(want['to'],False,True))
        self.assertEqual(got['to'],'676_2')

    def test_the_failed_last_server_wraps_to_no1_and_a_middle_one_goes_on(self):
        self.assertEqual(self.decide('GL list order: the failed LAST server wraps')[0]['to'],'676_1')
        self.assertEqual(self.decide('GL list order: the failed No.2 of four')[0]['to'],'676_3')

    def test_dead_and_rejected_entries_are_skipped_not_the_order_changed(self):
        self.assertEqual(self.decide('GL list order: a known-dead No.2')[0]['to'],'676_3')
        self.assertEqual(self.decide('GL list order: a rejected No.2')[0]['to'],'676_3')

    def test_liveness_never_jumps_the_order_and_never_skips_the_probe(self):
        got,_=self.decide('GL list order: an unchecked No.2')
        self.assertEqual((got['to'],got['verified']),('676_2',False),'the unchecked No.2 is probed first, the live No.3 waits')

    def test_a_lanes_auto_lane_follows_gl_list_too_the_pair_is_not_in_this_rule(self):
        """Owner 23.11 15:40 'pair by latency, lanes by list': a lanes_auto lane no longer takes its own latency advice (No.3) for a failed server."""
        got,_=self.decide('lanes_auto lane, failed server: the next server of GL list')
        self.assertEqual((got['to'],got['reason'],got['verified']),('676_2','repair',False))
        self.assertEqual(self.decide('lanes_auto lane of the Stable character')[0]['to'],'676_2')
        wait,_=self.decide('lanes_auto lane, the measuring round is not there yet')
        self.assertEqual((wait['action'],wait['reason'],wait['execute']),('wait','measuring',False))

    def test_repair_context_carries_the_list_in_file_order(self):
        picked={'tunnels':[{'tunnel_id':676,'measured_at':NOW,'candidates':[{'profile':'10004_2061'},{'profile':'10004_2057'},{'profile':'10004_2056'}]}]}
        self.assertEqual(D.repair_context(picked,{},NOW)['676']['list'],['10004_2061','10004_2057','10004_2056'])

    def test_server_order_fastest_is_the_default_and_keeps_the_latency_walk(self):
        """Owner 23.11 15:42: the new setting server_order, DEFAULT fastest = what the lanes did before the list walk."""
        got,_=self.decide('server_order fastest (default): the failed No.1')
        self.assertEqual((got['to'],got['verified']),('676_3',False),'the fastest live server (No.3), GL list not used')
        self.assertEqual(self.decide('server_order fastest (explicit)')[0]['to'],'676_2')
        self.assertEqual(self.decide('a live server goes before an unchecked one')[0]['to'],'676_3','fastest: live before unchecked, as before')
        own,_=self.decide('server_order fastest (default), a lanes_auto lane')
        self.assertEqual((own['reason'],own['to']),('server','676_3'),'a lanes_auto lane keeps its own latency advice in fastest')
        self.assertEqual(D.server_order({}),'fastest');self.assertEqual(D.server_order({'server_order':'bogus'}),'fastest');self.assertEqual(D.server_order(None),'fastest')
        self.assertEqual(D.server_order({'server_order':'list'}),'list')
        self.assertEqual((S.order_name(None),S.order_name('list'),S.order_name('LIST')),('fastest','list','fastest'))

    def test_server_pick_job_list_mode_keeps_gl_list_and_walks_it_fastest_re_sorts(self):
        """The profiles file is re-sorted so that the best live server follows the current one (the firmware's round robin): with 'list' that is
        never done (it would turn No.3 into No.2 behind the owner's back), with 'fastest' (default) it stays as it was. The failure walk of a pair
        tunnel (the hand-off to Auto) takes the next server of GL list in 'list' and the fastest in 'fastest'."""
        base=copy.deepcopy(_jobs()['best not next in the file: the order is written'])
        path='/etc/vpn_profiles.d/profile4192'
        def run(case,**request):
            case=copy.deepcopy(case);case['request']=dict(case['request'],**request)
            w=TSP.World(case);result=S.job(w.io,case['request'],case['now'])
            return w,next(t for t in result['tunnels'] if t['tunnel_id']==4192)
        w,row=run(base)
        self.assertIn(path,w.writes,'control: default fastest, a healthy current - the best one is moved next (as before)');self.assertTrue(row['ordered'])
        w,row=run(base,server_order='list')
        self.assertNotIn(path,w.writes,'list: the GL list stays as the owner has it, even with a healthy current');self.assertFalse(row['ordered'])
        dead=copy.deepcopy(base)
        for key in [k for k in dead['tcp'] if k.startswith('185.1.1.20:')]:del dead['tcp'][key]  # the current server (2020) no longer answers
        w,row=run(dead,server_order='fastest')
        self.assertIn(path,w.writes,'fastest: the sort is as before also with a dead current')
        w,row=run(dead,server_order='list')
        self.assertNotIn(path,w.writes);self.assertEqual(w.files[path],base['files'][path])
        def hand(order):
            w,row=run(dead,failed=['ovpnclient2'],pair=['ovpnclient2'],server_order=order)
            rows=json.loads(w.writes['/run/server-pick-change.json'])['rows']
            return rows['4192']['to'],row['code']
        self.assertEqual(hand('fastest'),('40354_2016','SERVER-PICK-REQUESTED'),'fastest: 2016 answers in 21 ms')
        self.assertEqual(hand('list'),('40354_2011','SERVER-PICK-REQUESTED'),'list: 2011 follows the failed 2020 in the file (60 ms, slower)')

    def test_decide_list_follows_the_list_with_the_exclusions_of_decide(self):
        def row(p,alive,current=False,**kw):return dict({'profile':p,'alive':alive,'current':current,'latency_ms':20 if alive else None,'endpoint_ip':'10.0.0.%s'%p[-1]},**kw)
        rows=[row('a1',False,True),row('a2',True,latency_ms=50),row('a3',True,latency_ms=5)]
        self.assertEqual(S.decide_list(rows)['profile'],'a2');self.assertEqual(S.decide(S.rank(copy.deepcopy(rows)))['profile'],'a3')
        rows=[row('a1',True,latency_ms=9),row('a2',True,latency_ms=5),row('a3',False,True)]
        self.assertEqual(S.decide_list(rows)['profile'],'a1','wraps round the end of the list')
        rows=[row('a1',False,True),row('a2',True,rejected=True),row('a3',True,switchable=False),row('a4',True),row('a5',True)]
        self.assertEqual(S.decide_list(rows)['profile'],'a4','rejected and not switchable are passed over')
        rows=[row('a1',False,True),row('a2',True,same_host=True),row('a3',True)]
        self.assertEqual(S.decide_list(rows)['profile'],'a3','a same_host row (the host of the other pair tunnel) only as the last reserve')
        self.assertEqual(S.decide_list([row('a1',False,True),row('a2',True,same_host=True)])['profile'],'a2')
        self.assertIsNone(S.decide_list([row('a1',False,True),row('a2',False)]))
        rows=[row('a1',False,True),row('a2',True),row('a3',True)]
        self.assertEqual(S.decide_list(rows,avoid=[S.host_of(rows[1])])['profile'],'a3','a host of a failed channel is passed over while another exists')


class SettingPlumbing(unittest.TestCase):
    """The setting server_order reaches UCI through setup_detector (enum, stop Auto first), the inventory, the supervisor's settings and the page."""
    def test_setup_detector_accepts_only_the_two_values(self):
        import setup_config as setup
        self.assertEqual(setup.detector_payload({'server_order':'list'})['main'],{'server_order':'list'})
        self.assertEqual(setup.detector_payload({'server_order':'fastest'})['main'],{'server_order':'fastest'})
        for bad in ('LIST','random','',True,None,1):
            with self.assertRaises(ValueError,msg=repr(bad)):setup.detector_payload({'server_order':bad})
        self.assertIn('server_order',setup.DETECTOR_STOP)

    def test_every_layer_knows_the_option(self):
        root=HERE.parent
        for rel in ('files/usr/lib/homensai-vpn/inventory.lua','files/usr/lib/homensai-vpn/native_policy.lua','files/usr/lib/homensai-vpn/setup_save.lua',
                    'files/usr/lib/homensai-vpn/agent.py','files/usr/lib/homensai-vpn/lua/monitor.lua','files/usr/share/homensai-vpn/rpc-list.json','learn_scenes.inc.js'):
            self.assertIn('server_order',(root/rel).read_text(encoding='utf-8'),rel)
        listed=json.loads((root/'files/usr/share/homensai-vpn/rpc-list.json').read_text(encoding='utf-8'))
        self.assertIn('server_order',listed['setup_detector'])
        scenes=(root/'learn_scenes.inc.js').read_text(encoding='utf-8')
        self.assertIn("{k:'server_order',g:1,ty:'s',d:'fastest'",scenes)


class NoLiveLog(unittest.TestCase):
    """Error 3: SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059) in the log once per episode."""
    def decision(self,lane,code=D.CODE_NO_LIVE,reason='no-server'):
        return {'lane_id':lane,'tunnel_id':lane,'action':'wait','reason':reason,'code':code}

    def test_one_line_per_episode_with_the_numeric_code_and_the_meaning(self):
        lines,seen=D.no_live_lines([self.decision(676)],None)
        self.assertEqual(len(lines),1)
        self.assertIn('SERVER-DEAD-NO-ALTERNATIVE (VPN-SRV-059, 005-010-059)',lines[0]);self.assertIn('lane 676',lines[0])
        self.assertIn('no live server is left in the channel',lines[0])
        again,seen2=D.no_live_lines([self.decision(676)],seen)
        self.assertEqual(again,[],'no spam while the lane keeps the code');self.assertEqual(seen2,seen)
        gone,seen3=D.no_live_lines([self.decision(676,code=None,reason='healthy')],seen2)
        self.assertEqual((gone,seen3),([],{}),'the episode ends when the code is gone')
        new,_=D.no_live_lines([self.decision(676)],seen3)
        self.assertEqual(len(new),1,'a new episode logs again')

    def test_lanes_are_independent_and_other_codes_are_not_logged(self):
        lines,seen=D.no_live_lines([self.decision(676),self.decision(8065,reason='no-spare'),self.decision(9231,code='LANE-AUTO-NOT-FOUND')],None)
        self.assertEqual(len(lines),2);self.assertEqual(sorted(seen),['676','8065'])
        self.assertIn('holds no other server',lines[1])
        later,_=D.no_live_lines([self.decision(676),self.decision(8065,reason='no-spare'),self.decision(1,code=D.CODE_NO_LIVE)],seen)
        self.assertEqual(len(later),1);self.assertIn('lane 1 ',later[0])


class LaneEpisode(unittest.TestCase):
    def status(self,reason,now=1000,at=None,**extra):
        d={'lane_id':676,'action':'wait','reason':reason,'execute':False};d.update(extra)
        return {'time':now if at is None else at,'lanes':{'dispatches':[d]}}

    def test_a_lane_under_repair_lifts_the_gap_bound(self):
        for reason in ('confirming','measuring','repair','apply-pending','no-server','vendor-busy'):
            self.assertEqual(pair.lane_gap_limit(None,1000,self.status(reason)),pair.LANE_GAP_SECONDS,reason)
        self.assertEqual(pair.lane_gap_limit(None,1000,self.status('server',action='server',execute=True)),pair.LANE_GAP_SECONDS)
        self.assertEqual(pair.lane_gap_limit(None,1000,self.status('measuring',at=950)),pair.LANE_GAP_SECONDS,'a status written 50 s ago (a paused pass) still counts')

    def test_a_healthy_lane_the_internet_a_stale_or_missing_status_do_not(self):
        for status in (self.status('healthy'),self.status('wan'),self.status('standard'),self.status('measuring',at=900),None,{},{'time':1000,'lanes':None},'x'):
            self.assertEqual(pair.lane_gap_limit(None,1000,status),pair.VERIFY_GAP_SECONDS,status)

    def test_the_journal_still_counts(self):
        self.assertEqual(pair.lane_gap_limit({'phase':'VERIFYING','time':1},1000,self.status('healthy')),pair.LANE_GAP_SECONDS)


class GapProof(unittest.TestCase):
    """Error 2, the mechanism: the NEXT pass of a gap reads the proof the gap published, not the channel path (unconfirmed after 15 s)."""
    def previous(self,age):
        previous,blockers,_,roles=V.case_input(next(c for c in V.DATA['cases'] if c['expect'] is not None))
        checked=previous['channel_path']['checked_at']
        gap=pair.verify_gap(previous,list(blockers),checked+2,roles,pair.LANE_GAP_SECONDS)
        self.assertEqual(gap['gap_proof'],{'time':checked,'role':gap['kernel_proof']['role'],'profile_id':gap['kernel_proof']['profile_id']})
        # what native_switch.publish stores of that gap: its channel path is confirmed only while the proof is <= 15 s old
        stale=dict(gap,channel_path=dict(previous['channel_path'],confirmed=False,kernel_policy_verified=False,active_profile_id=None))
        stale.pop('kernel_proof')
        return stale,blockers,checked+age,roles

    def test_a_gap_goes_on_past_15_s_with_the_lane_limit_and_ends_at_it(self):
        previous,blockers,now,roles=self.previous(20)
        self.assertIsNone(pair.verify_gap(previous,list(blockers),now,roles),'no lane: BLOCKED after 15 s as before')
        got=pair.verify_gap(previous,list(blockers),now,roles,pair.LANE_GAP_SECONDS)
        self.assertIsNotNone(got);self.assertIs(got['verifying'],True);self.assertEqual(got['blockers'],[])
        self.assertEqual(got['kernel_proof']['time'],previous['gap_proof']['time'],'the ORIGINAL proof time, never renewed')
        previous,blockers,now,roles=self.previous(61)
        self.assertIsNone(pair.verify_gap(previous,list(blockers),now,roles,pair.LANE_GAP_SECONDS),'bounded')

    def test_a_forged_or_foreign_gap_proof_keeps_nothing(self):
        previous,blockers,now,roles=self.previous(20)
        for patch_ in ({'gap_proof':{'time':previous['gap_proof']['time'],'role':'target','profile_id':previous['source']}},
                       {'gap_proof':{'time':'x','role':'source','profile_id':previous['source']}},
                       {'gap_proof':{'time':previous['gap_proof']['time'],'role':'source','profile_id':'other'}}):
            self.assertIsNone(pair.verify_gap(dict(previous,**patch_),list(blockers),now,roles,pair.LANE_GAP_SECONDS),patch_)
        moved=dict(previous,channel_path=dict(previous['channel_path'],transitioning=True))
        self.assertIsNone(pair.verify_gap(moved,list(blockers),now,roles,pair.LANE_GAP_SECONDS))
        self.assertIsNone(pair.verify_gap(previous,['KERNEL-POLICY-UNVERIFIED'],now,roles,pair.LANE_GAP_SECONDS),'a real blocker is never kept')


class LaneGapTick(unittest.TestCase):
    """Error 2, through the real tick and native_switch.publish (as stand -71d: GL's worker busy 25-50 s while a lane is repaired)."""
    enterContext=fixture.PairManualDirections.enterContext
    setUp=V.TickSequence.setUp
    kernel_proof=fixture.PairManualDirections.kernel_proof
    reorder=fixture.PairManualDirections.reorder
    apply=fixture.PairManualDirections.apply
    process=fixture.PairManualDirections.process
    tick=V.TickSequence.tick
    assert_confirmed=V.TickSequence.assert_confirmed

    def lane_journal(self,phase='VERIFYING'):
        agent.atomic_json(self.persist/'lane-journal.json',{'phase':phase,'time':self.clock[0],'kind':'server','lane_id':676})

    def monitor_status(self,reason=None):
        rows=[] if reason is None else [{'lane_id':676,'action':'wait','reason':reason,'execute':False}]
        agent.atomic_json(self.runtime/'status.json',{'time':self.clock[0],'lanes':{'dispatches':rows},'profiles':[],'samples':[]})

    def states(self,count,reason=None,journal=False):
        out=[]
        for _ in range(count):
            if journal:self.lane_journal()
            self.monitor_status(reason)
            out.append(self.tick(2,['VENDOR-WORKER-BUSY'])['state'])
        return out

    def test_a_lane_apply_in_the_journal_keeps_the_lamp_for_the_lane_bound(self):
        self.tick(0);proof=self.clock[0]
        states=self.states(30,journal=True)
        self.assertEqual(states,['OBSERVING']*30,'busy for 60 s of proof age: never BLOCKED (before the fix BLOCKED from the 8th pass, at 16 s)')
        status=agent.read_json(n.STATE,{})
        self.assertEqual((status['verifying'],status['gap_proof']['time']),(True,proof))
        self.assertEqual(self.states(1,journal=True),['BLOCKED'],'bounded by LANE_GAP_SECONDS')
        self.assertGreater(self.clock[0]-proof,pair.LANE_GAP_SECONDS)

    def test_a_lane_under_repair_without_an_apply_keeps_the_lamp_too(self):
        """Stand -71d WG-1 14:34:15-29: no apply pending (the monitor was measuring the failed lane), GL's worker busy."""
        self.tick(0);proof=self.clock[0]
        self.assertEqual(self.states(20,reason='measuring'),['OBSERVING']*20)
        self.assertEqual(agent.read_json(n.STATE,{})['gap_proof']['time'],proof)

    def test_without_a_lane_the_bound_stays_15_s(self):
        self.tick(0)
        self.assertEqual(self.states(8),['OBSERVING']*7+['BLOCKED'],'unchanged: kept for 14 s, BLOCKED at 16 s')
        self.assertEqual(self.states(8,reason='healthy')[0],'BLOCKED','a healthy lane is no lane episode')

    def test_a_real_blocker_is_still_published_at_once_during_a_lane_repair(self):
        self.tick(0);self.lane_journal();self.monitor_status('repair')
        self.assertEqual(self.tick(2,['TERMS-NOT-ACCEPTED'])['state'],'BLOCKED')


if __name__=='__main__':
    unittest.main()
