"""a12-10 early carry: pair_auto.early_carry / carry_watch / carry lock / marker / handover order."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','usr','lib','homensai-vpn')))
import native_switch as n  # noqa: E402
import pair_auto  # noqa: E402


def boot_resume_module(holder):
    module=types.ModuleType('boot_resume')
    module.wanted=lambda:holder[0]
    return module


class Fake:
    """Fake backend: tunnel_up / carry_view / carry_swap / carry_build / carry_pair / recheck / policy; health must never be called."""
    def __init__(self,events):
        self.events=events;self.platform=True;self.settings={}
        self.up={'A':True,'B':True};self.probe={'A':True,'B':True}
        self.graph=True;self.build_busy=False;self.first='t1';self.swap_error=None;self.health_calls=0
    def carry_platform(self):return self.platform
    def policy(self):return {'settings':self.settings}
    def carry_pair(self):return [{'id':'A','interface':'wgclient1'},{'id':'B','interface':'ovpnclient1'}]
    def tunnel_up(self,profile):return self.up[profile['id']]
    def carry_view(self):
        if not self.graph:raise n.Refused('BOOT-CARRY-GRAPH')
        return {'profiles':['A','B'],'tunnels':['t1','t2'],'kernel_first':self.first}
    def carry_build(self):
        if self.build_busy:raise n.Refused('VENDOR-WORKER-BUSY')
        self.events.append(('build',));self.graph=True;self.first='t1';return True
    def recheck(self,ident,seconds):
        self.events.append(('probe',ident,seconds));return self.probe[ident]
    def carry_swap(self,ident):
        self.events.append(('swap',ident))
        if self.swap_error:raise n.Refused(self.swap_error)
        self.first={'A':'t1','B':'t2'}[ident]
    def health(self,ident):
        self.health_calls+=1;raise AssertionError('health must not be called by early_carry')


class Base(unittest.TestCase):
    def setUp(self):
        self.events=[];self.clock=[74.0];self.marker=None
        self.wanted=[True];self.phase=[None];self.state=[None]
        self.backend=Fake(self.events)
        def store(row):
            self.events.append(('marker',dict(row)));self.marker=dict(row,boot_id='b');return self.marker
        patches=(
            mock.patch.object(pair_auto,'_uptime',lambda:self.clock[0]),
            mock.patch.object(pair_auto,'carry_marker',lambda:dict(self.marker) if self.marker else None),
            mock.patch.object(pair_auto,'carry_store',store),
            mock.patch.object(pair_auto,'boot_carry',lambda p,r:self.events.append(('boot_carry',p['id'],r))),
            mock.patch.object(pair_auto,'fast_boot_write',lambda s,c=None:self.events.append(('fbw',s,c))),
            mock.patch.object(pair_auto,'carry_log',lambda t:self.events.append(('log',t))),
            mock.patch.object(pair_auto,'boot_step',lambda t:None),
            mock.patch.object(pair_auto,'read_state',lambda:self.state[0]),
            mock.patch.object(n,'journal_read',lambda:{'phase':self.phase[0]}),
            mock.patch.dict(sys.modules,{'boot_resume':boot_resume_module(self.wanted)}),
        )
        for patcher in patches:
            patcher.start();self.addCleanup(patcher.stop)
    def tearDown(self):
        self.assertEqual(self.backend.health_calls,0,'backend.health was called')
    def names(self):return [e[0] for e in self.events]
    def swaps(self):return [e[1] for e in self.events if e[0]=='swap']
    def markers(self):return [e[1] for e in self.events if e[0]=='marker']


class GateTests(Base):
    def test_platform(self):
        self.backend.platform=False;self.clock[0]=9999
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-PLATFORM')  # first failing gate wins
    def test_window(self):
        self.clock[0]=601.0
        self.assertEqual(pair_auto.early_carry(self.backend),'WINDOW')
    def test_window_edge_is_open(self):
        self.clock[0]=600.0
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-SAVED-FIRST')
    def test_mode_same(self):
        self.backend.settings={'boot_mode':'same'}
        self.assertEqual(pair_auto.early_carry(self.backend),'MODE')
    def test_not_wanted_bool_and_tuple(self):
        self.wanted[0]=False
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-NOT-WANTED')
        self.wanted[0]=(False,'stop-latch')
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-NOT-WANTED')
    def test_stop_latch_does_nothing(self):
        self.wanted[0]=False
        pair_auto.early_carry(self.backend)
        self.assertEqual(self.events,[])  # no probe, no build, no swap, no marker
    def test_session(self):
        # a12-10 review: only a session of THIS boot (the RAM mark of begin / the boot handover) stops the early carry
        with mock.patch.object(pair_auto,'carry_session_live',return_value=True):
            for phase in ('RUNNING','STARTING'):
                self.state[0]={'phase':phase}
                self.assertEqual(pair_auto.early_carry(self.backend),'SESSION')
    def test_a_persisted_running_of_the_cut_boot_is_no_session(self):
        # the pair state on flash still says RUNNING after the power cut: the watcher must carry anyway
        with mock.patch.object(pair_auto,'carry_session_live',return_value=False):
            self.state[0]={'phase':'RUNNING'}
            self.assertNotEqual(pair_auto.early_carry(self.backend),'SESSION')
    def test_done(self):
        self.marker={'done':True,'boot_id':'b'}
        self.assertEqual(pair_auto.early_carry(self.backend),'DONE')
    def test_carrying_when_swapped(self):
        self.marker={'swapped':True,'done':False,'boot_id':'b'}
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRYING')
        self.assertEqual(self.swaps(),[])
    def test_carrying_when_kernel_already_has_the_carrier_first(self):
        self.marker={'carrier':'B','swapped':False,'done':False,'boot_id':'b'};self.backend.first='t2'
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRYING')
    def test_transient_journal_blocks_held_journal_does_not(self):
        self.phase[0]='APPLYING'
        self.assertEqual(pair_auto.early_carry(self.backend),'JOURNAL')
        self.phase[0]='HELD-ON-RESERVE'
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-SAVED-FIRST')
    def test_not_pair(self):
        self.assertEqual(pair_auto.early_carry(self.backend,'wan'),'NOT-PAIR')
        self.assertEqual(self.events,[])
        self.assertEqual(pair_auto.early_carry(self.backend,'wgclient1'),'BOOT-CARRY-SAVED-FIRST')
    def test_never_raises(self):
        self.backend.carry_pair=lambda:(_ for _ in ()).throw(RuntimeError('boom'))
        self.assertEqual(pair_auto.early_carry(self.backend),'ERROR')
    def test_refusal_code_is_returned(self):
        def pair():raise n.Refused('BOOT-CARRY-ORDER')
        self.backend.carry_pair=pair
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-ORDER')


class PickTests(Base):
    def test_saved_first_passes_the_quick_probe(self):
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-SAVED-FIRST')
        self.assertEqual(self.swaps(),[])
        self.assertIn(('probe','A',1),self.events)
        self.assertNotIn(('probe','B',1),self.events)
        self.assertEqual(self.markers()[0]['done'],True)
        self.assertIn(('boot_carry','A','source'),self.events)
        self.assertIn(('fbw','carrying','A'),self.events)
    def test_other_when_the_saved_first_fails_the_quick_probe(self):
        self.backend.probe['A']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        self.assertEqual(self.swaps(),['B'])
        marker=self.markers()[0]
        self.assertEqual({k:marker[k] for k in ('carrier','primary','swapped','used','done','early')},
                         {'carrier':'B','primary':'A','swapped':True,'used':True,'done':False,'early':True})
        self.assertIn(('boot_carry','B','target'),self.events)
        self.assertIn(('fbw','carrying','B'),self.events)
        self.assertTrue(any(e[0]=='log' and 'carry on B at 74 s (no proof)' in e[1] for e in self.events))
    def test_marker_is_written_before_the_swap(self):
        self.backend.probe['A']=False
        pair_auto.early_carry(self.backend)
        self.assertLess(self.names().index('marker'),self.names().index('swap'))
    def test_only_the_other_exists(self):
        self.backend.up['A']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        self.assertNotIn(('probe','A',1),self.events)
        self.assertEqual(self.swaps(),['B'])
    def test_none_exists_waits_without_touching_the_kernel(self):
        self.backend.up['A']=self.backend.up['B']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'WAIT')
        self.assertEqual(self.events,[])
    def test_exists_but_fails_the_quick_probe_waits(self):
        self.backend.probe['A']=self.backend.probe['B']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'WAIT')
        self.assertEqual(self.swaps(),[])
        self.assertEqual(self.markers(),[])
    def test_saved_first_exists_but_fails_and_the_other_is_down(self):
        self.backend.up['B']=False;self.backend.probe['A']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'WAIT')
    def test_kernel_already_routes_the_picked_other_first(self):
        self.backend.probe['A']=False;self.backend.first='t2'
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        self.assertEqual(self.swaps(),[])
        self.assertTrue(self.markers()[0]['swapped'])
    def test_saved_first_picked_but_kernel_has_the_other_first(self):
        self.backend.first='t2'
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        self.assertEqual(self.swaps(),['A'])
    def test_quick_probe_uses_one_second(self):
        pair_auto.early_carry(self.backend)
        self.assertTrue(all(e[2]==1 for e in self.events if e[0]=='probe'))


class BuildTests(Base):
    def test_unrouted_builds_then_swaps_and_builds_before_the_probe(self):
        self.backend.graph=False;self.backend.probe['A']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        names=self.names()
        self.assertLess(names.index('build'),names.index('probe'))
        self.assertLess(names.index('probe'),names.index('swap'))
        self.assertIn(('fbw','waiting-vpn',None),self.events)
    def test_unrouted_saved_first_no_swap(self):
        self.backend.graph=False
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-SAVED-FIRST')
        self.assertEqual(self.swaps(),[])
    def test_unrouted_but_no_tunnel_does_not_build(self):
        self.backend.graph=False;self.backend.up['A']=self.backend.up['B']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'WAIT')
        self.assertNotIn('build',self.names())
    def test_vendor_lock_busy_returns_busy_without_waiting(self):
        self.backend.graph=False;self.backend.build_busy=True
        self.assertEqual(pair_auto.early_carry(self.backend),'BUSY')
        self.assertEqual(self.names(),[])
    def test_nothing_to_build(self):
        self.backend.graph=False;self.backend.carry_build=lambda:False
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-NO-GRAPH')
    def test_swap_refused_busy_resets_the_marker_and_retries(self):
        self.backend.probe['A']=False;self.backend.swap_error='VENDOR-WORKER-BUSY'
        self.assertEqual(pair_auto.early_carry(self.backend),'BUSY')
        self.assertEqual(self.markers()[-1],{'swapped':False,'done':False})
        self.backend.swap_error=None
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
    def test_swap_unverified_keeps_the_intent(self):
        self.backend.probe['A']=False;self.backend.swap_error='BOOT-CARRY-UNVERIFIED'
        self.assertEqual(pair_auto.early_carry(self.backend),'BOOT-CARRY-SWAP-FAILED')
        self.assertTrue(self.markers()[-1]['swapped'])
    def test_held_journal_on_the_reserve_unrouted(self):
        self.phase[0]='HELD-ON-RESERVE';self.backend.graph=False;self.backend.probe['A']=False
        self.assertEqual(pair_auto.early_carry(self.backend),'CARRY')
        self.assertEqual(self.names().count('build'),1)


class WatchTests(Base):
    def watch(self,sleep,token='tok'):
        with mock.patch.object(pair_auto,'carry_lock',lambda:token),\
             mock.patch.object(pair_auto,'carry_unlock',lambda t:self.events.append(('unlock',t))):
            return pair_auto.carry_watch(self.backend,'wan',sleep)
    def test_ends_on_carry(self):
        self.backend.up['A']=self.backend.up['B']=False
        count=[0]
        def sleep(seconds):
            count[0]+=1;self.clock[0]+=seconds
            if count[0]==2:self.backend.up['B']=True
        self.assertEqual(self.watch(sleep),'CARRY' if False else self.watch_result_b())
    def watch_result_b(self):
        return 'CARRY'
    def test_ends_on_carry_real(self):
        self.backend.up['A']=self.backend.up['B']=False;self.backend.probe['A']=False
        count=[0]
        def sleep(seconds):
            count[0]+=1;self.clock[0]+=seconds
            if count[0]==2:self.backend.up['B']=True
        self.assertEqual(self.watch(sleep),'CARRY')
        self.assertEqual(count[0],2)
        self.assertEqual(self.swaps(),['B'])
        self.assertIn(('unlock','tok'),self.events)
    def test_busy_continues_then_carries(self):
        self.backend.graph=False;self.backend.build_busy=True
        count=[0]
        def sleep(seconds):
            count[0]+=1
            if count[0]==2:self.backend.build_busy=False
        self.assertEqual(self.watch(sleep),'BOOT-CARRY-SAVED-FIRST')
        self.assertEqual(count[0],2)
    def test_stop_latch_during_the_loop_ends_it(self):
        self.backend.up['A']=self.backend.up['B']=False
        count=[0]
        def sleep(seconds):
            count[0]+=1
            if count[0]==2:self.wanted[0]=False;self.backend.up['B']=True
        self.assertEqual(self.watch(sleep),'BOOT-CARRY-NOT-WANTED')
        self.assertEqual(self.swaps(),[])
        self.assertIn(('unlock','tok'),self.events)
    def test_window_ends_the_loop(self):
        self.backend.up['A']=self.backend.up['B']=False
        def sleep(seconds):self.clock[0]+=200
        self.assertEqual(self.watch(sleep),'WINDOW')
    def test_locked_does_nothing(self):
        self.assertEqual(self.watch(lambda s:None,token=None),'LOCKED')
        self.assertEqual(self.events,[])
    def test_session_ends_the_loop(self):
        self.state[0]={'phase':'RUNNING'}
        with mock.patch.object(pair_auto,'carry_session_live',return_value=True):
            self.assertEqual(self.watch(lambda s:None),'SESSION')
    def test_early_carry_once_takes_the_lock(self):
        with mock.patch.object(pair_auto,'carry_lock',lambda:None):
            self.assertEqual(pair_auto.early_carry_once(self.backend),'LOCKED')
        self.assertEqual(self.events,[])
        with mock.patch.object(pair_auto,'carry_lock',lambda:'tok'),\
             mock.patch.object(pair_auto,'carry_unlock',lambda t:self.events.append(('unlock',t))):
            self.assertEqual(pair_auto.early_carry_once(self.backend),'BOOT-CARRY-SAVED-FIRST')
        self.assertIn(('unlock','tok'),self.events)
    def test_boot_fast_carry_wrapper(self):
        for status,expected in (('CARRY',True),('BOOT-CARRY-SAVED-FIRST',True),('WAIT',False),('LOCKED',False)):
            with mock.patch.object(pair_auto,'early_carry_once',lambda b,s=status:s):
                self.assertEqual(pair_auto.boot_fast_carry(self.backend),expected)
    def test_boot_fast_carry_never_raises(self):
        with mock.patch.object(pair_auto,'early_carry_once',lambda b:1/0):
            self.assertFalse(pair_auto.boot_fast_carry(self.backend))


class WatcherStartsTunnelsTests(unittest.TestCase):
    """a12-14 A1 (owner 12.11.2026): the hotplug watcher (first WAN/wwan ifup, ~55 s after power-on) brings the pair tunnels up at once
    (pair_own.own_boot_start, same gates as the service start) before its carry loop; a failure there never stops the watcher."""
    def run_watch(self,boot):
        calls=[]
        with mock.patch.object(pair_auto,'carry_lock',lambda:'tok'),mock.patch.object(pair_auto,'carry_unlock',lambda t:None),             mock.patch.object(pair_auto,'own_boot_start',lambda b:(calls.append('boot'),boot())[1]),             mock.patch.object(pair_auto,'own_then_early',lambda b:(calls.append('step'),'HANDED')[1]):
            status=pair_auto.carry_watch(object(),'wwan',sleep=lambda s:None)
        return status,calls
    def test_tunnels_are_started_before_the_first_carry_step(self):
        self.assertEqual(self.run_watch(lambda:'STARTED'),('HANDED',['boot','step']))
    def test_a_failing_start_never_stops_the_watcher(self):
        self.assertEqual(self.run_watch(lambda:1/0),('HANDED',['boot','step']))


class HandoverTests(unittest.TestCase):
    '''boot_handover: its FIRST step undoes a remaining volatile swap (fast_carry_release), before the rebuild and the attestation.'''
    def setUp(self):
        import json
        self.events=[];self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        agent=types.ModuleType('agent');agent.RUNTIME=Path(self.tmp.name)
        def read_json(path,default):
            try:return json.loads(Path(path).read_text())
            except (OSError,ValueError):return default
        def atomic_json(path,row):Path(path).write_text(json.dumps(row))
        agent.read_json=read_json;agent.atomic_json=atomic_json
        forward=types.ModuleType('forward_resume');forward.marked=lambda tx:False
        self.backend=types.SimpleNamespace(boot_rebuild=lambda:self.events.append(('rebuild',)),
                                           carry_swap=lambda ident:self.events.append(('swap',ident)))
        patches=(
            mock.patch.dict(sys.modules,{'agent':agent,'forward_resume':forward}),
            mock.patch.object(pair_auto,'handover_pending',lambda tx=None:(True,100.0,None)),
            mock.patch.object(pair_auto,'_uptime',lambda:140.0),
            mock.patch.object(pair_auto,'boot_step',lambda t:None),
            mock.patch.object(pair_auto,'_handover_refused',lambda why:self.events.append(('refused',why)) or False),
            mock.patch.object(pair_auto,'boot_rebuild_due',lambda *a:True),
            mock.patch.object(pair_auto,'handover_check',lambda *a:('STOP-HERE',None)),
        )
        for patcher in patches:
            patcher.start();self.addCleanup(patcher.stop)
    def run_handover(self):
        return pair_auto.boot_handover(self.backend,{},{'phase':'HELD-ON-RESERVE','tx':'tx1'},{'ctx':1})
    def test_release_is_the_first_step(self):
        with mock.patch.object(pair_auto,'fast_carry_release',lambda b:self.events.append(('release',)) or True):
            self.assertFalse(self.run_handover())
        self.assertEqual([e[0] for e in self.events],['release','rebuild','refused'])
    def test_release_failure_refuses_before_the_rebuild(self):
        with mock.patch.object(pair_auto,'fast_carry_release',lambda b:False):
            self.assertFalse(self.run_handover())
        self.assertEqual(self.events,[('refused','BOOT-CARRY-UNDO-RETRY')])
    def _own(self,marker,released=True):
        import pair_own
        calls=[]
        def rel(backend,m,reason,final=True):
            calls.append(reason);return released
        with mock.patch.object(pair_auto,'carry_marker',lambda:marker),             mock.patch.object(pair_own,'own_release',rel),             mock.patch.object(pair_auto,'fast_carry_release',lambda b:self.events.append(('release',)) or True):
            self.run_handover()
        return calls
    def test_a1213_fresh_own_carry_waits(self):
        calls=self._own({'own':True,'own_at':125.0,'dev':'wgclient1'})
        self.assertEqual(calls,[]);self.assertEqual(self.events,[('refused','BOOT-CARRY-OWN-WAIT')])
    def test_a1219_own_carry_stays_after_the_wait_and_the_handover_goes_on(self):
        # a12-19 (plug 12.11.2026 alpha12-18 P3): past OWN_HANDOVER_WAIT the handover goes on WITHOUT releasing the own carry
        calls=self._own({'own':True,'own_at':100.0,'dev':'wgclient1'})
        self.assertEqual(calls,[]);self.assertEqual([e[0] for e in self.events],['release','rebuild','refused'])
        self.assertNotIn(('refused','BOOT-CARRY-OWN-WAIT'),self.events)
    def test_a1219_unknown_carry_start_is_kept_and_the_handover_goes_on(self):
        calls=self._own({'own':True,'dev':'wgclient1'})
        self.assertEqual(calls,[]);self.assertNotIn(('refused','BOOT-CARRY-OWN-WAIT'),self.events)
        self.assertEqual([e[0] for e in self.events],['release','rebuild','refused'])
    def test_a1219_stay_on_the_primary_is_refused_before_any_change(self):
        # the refusal came AFTER the own release: carry gone and no handover. Now nothing is released, nothing undone
        calls=self._own({'own':True,'own_at':100.0,'dev':'wgclient1','stay':True,'swapped':True})
        self.assertEqual(calls,[]);self.assertEqual(self.events,[('refused','BOOT-CARRY-ON-PRIMARY')])
    def test_a1219_stay_refusal_comes_before_the_own_wait(self):
        calls=self._own({'own':True,'own_at':139.0,'dev':'wgclient1','stay':True,'swapped':True})
        self.assertEqual(calls,[]);self.assertEqual(self.events,[('refused','BOOT-CARRY-ON-PRIMARY')])
    def _bound(self,reason,up,graph=True,own_at=100.0,routes=False):
        import pair_own
        calls=[]
        def rel(backend,m,why,final=True):
            calls.append(why);return True
        def view():
            if not graph:raise n.Refused('BOOT-CARRY-GRAPH')
            return {'profiles':['A','B'],'tunnels':['t1','t2'],'kernel_first':'t1'}
        self.backend.carry_view=view
        marker={'own':True,'own_at':own_at,'dev':'wgclient1','carrier':'A'}
        with mock.patch.object(pair_auto,'carry_marker',lambda:marker),mock.patch.object(pair_own,'own_release',rel),\
             mock.patch.object(pair_own,'_gl_first',lambda b:{'id':'A','interface':'wgclient1'} if routes else None),\
             mock.patch.object(pair_auto,'fast_carry_release',lambda b:True),mock.patch.object(pair_auto,'boot_rebuild_due',lambda *a:False),\
             mock.patch.object(pair_auto,'_uptime',lambda:up),mock.patch.object(pair_auto,'handover_check',lambda *a:(reason,None)):
            self.assertFalse(self.run_handover())
        return calls
    def test_a1219_bound_releases_only_on_a_lasting_kernel_refusal_with_the_stock_graph(self):
        bound=pair_auto.OWN_HANDOVER_BOUND
        K='KERNEL KERNEL-POLICY-UNVERIFIED@rules-source-prior:5000'
        self.assertEqual(self._bound(K,100.0+bound),[],'a12-19 review: at the bound only when GL routes the LAN')
        self.assertEqual(self._bound(K,100.0+bound,routes=True),['HANDOVER'],'GL routes the LAN: no gap, release')
        self.assertEqual(self._bound(K,100.0+bound-1,routes=True),[],'within the bound the carry stays')
        # a12-20 (owner 12.11.2026: no interruption once online): the a12-19 hard bound (a stock graph merely existing) is gone - only
        # GL's path proven for the LAN (pair_own._gl_first) takes the carry; OWN_SESSION_CEILING bounds the hold (own_step)
        self.assertEqual(self._bound(K,100.0+2*bound),[],'a12-20: a stock graph alone never takes the LAN, even at 2x the bound')
        self.assertEqual(self._bound(K,100.0+9*bound,routes=True),['HANDOVER'])
        self.assertEqual(self._bound(K,100.0+2*bound,graph=False),[],'no stock graph: the carry is the only route, even at the hard bound')
        self.assertEqual(self._bound('RESERVE-HEALTH false',100.0+2*bound,routes=True),[],'any other refusal keeps the carry')
        self.assertEqual(self._bound('KERNEL-ROLE source',100.0+bound,own_at=None),[],'a12-20: unknown carry start, GL not proven: kept')
        self.assertEqual(self._bound('KERNEL-ROLE source',100.0+bound,own_at=None,routes=True),['HANDOVER'],'unknown carry start = past the bound')

    def test_real_release_undoes_the_swap_to_the_saved_first(self):
        marker={'carrier':'B','primary':'A','swapped':True,'done':False,'early':True,'boot_id':'b'}
        stored=[]
        with mock.patch.object(pair_auto,'carry_marker',lambda:marker),\
             mock.patch.object(pair_auto,'carry_store',lambda row:stored.append(dict(row))):
            self.run_handover()
        self.assertEqual(self.events[0],('swap','A'))
        self.assertEqual([e[0] for e in self.events],['swap','rebuild','refused'])
        self.assertFalse(stored[0]['swapped']);self.assertTrue(stored[0]['done'])


class BootRebuildRetryTests(unittest.TestCase):
    """a12-19 (plug 12.11.2026 alpha12-18 P3: own carry on at 70 s, released HANDOVER at 72 s, the boot rebuild failed VENDOR-WORKER-BUSY
    at 118 s and was never tried again -> the LAN had no route for 41.5 s until a later handover at 144 s): the own carry stays while the
    rebuild is refused busy; the rebuild is tried again every BOOT_REBUILD_EVERY s (at most BOOT_REBUILD_TRIES); the handover then
    goes on with the carry still on (own_step's SESSION-GL removes it once GL routes the LAN)."""
    def setUp(self):
        import json
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name);self.up=[150.0];self.events=[];self.steps=[];self.busy=[True]
        agent=types.ModuleType('agent');agent.RUNTIME=self.dir
        def read_json(path,default):
            try:return json.loads(Path(path).read_text())
            except (OSError,ValueError):return default
        def atomic_json(path,row):Path(path).write_text(json.dumps(row))
        agent.read_json=read_json;agent.atomic_json=atomic_json
        forward=types.ModuleType('forward_resume');forward.marked=lambda tx:False
        self.graph=[False]
        def rebuild():
            self.events.append(('rebuild',self.up[0]))
            if self.busy[0]:raise n.Refused('VENDOR-WORKER-BUSY')
            self.graph[0]=True
        self.backend=types.SimpleNamespace(boot_rebuild=rebuild,guard=lambda devices:self.events.append(('guard',)),
                                           devices=lambda:['wgclient1'])
        self.marker={'own':True,'own_at':70.0,'dev':'wgclient1','carrier':'A'}
        self.released=[]
        import pair_own
        def rel(backend,m,why,final=True):
            self.released.append(why);return True
        patches=(
            mock.patch.dict(sys.modules,{'agent':agent,'forward_resume':forward}),
            mock.patch.object(pair_auto,'handover_pending',lambda tx=None:(True,self.up[0],None)),
            mock.patch.object(pair_auto,'_uptime',lambda:self.up[0]),
            mock.patch.object(pair_auto,'boot_step',self.steps.append),
            mock.patch.object(pair_auto,'_handover_refused',lambda why:self.events.append(('refused',why)) or False),
            mock.patch.object(pair_auto,'boot_rebuild_due',lambda *a:not self.graph[0]),
            mock.patch.object(pair_auto,'handover_check',lambda *a:(None,{}) if self.graph[0] else ('KERNEL KERNEL-POLICY-UNVERIFIED@prerouting',None)),
            mock.patch.object(pair_auto,'carry_marker',lambda:self.marker),
            mock.patch.object(pair_auto,'fast_carry_release',lambda b:True),
            mock.patch.object(pair_auto,'save',lambda state:None),
            mock.patch.object(pair_own,'own_release',rel),
        )
        for patcher in patches:
            patcher.start();self.addCleanup(patcher.stop)
        self.state={'order':['a','b'],'policy_hash':'h','owned':[]}
    def run_at(self,up):
        self.up[0]=up
        return pair_auto.boot_handover(self.backend,self.state,{'phase':'HELD-ON-RESERVE','tx':'tx1'},{'ctx':1})
    def marker_file(self):
        import json
        return json.loads((self.dir/pair_auto.HANDOVER_FILE).read_text())
    def test_p3_busy_rebuild_keeps_the_carry_and_is_retried_until_it_works(self):
        self.assertFalse(self.run_at(118.0))
        self.assertEqual(self.marker_file()['rebuild_tries'],1);self.assertIs(self.marker_file()['rebuild_busy'],True)
        self.assertIn('pair cleanup kernel rebuild failed VENDOR-WORKER-BUSY (try 1 of 3)',self.steps)
        self.assertFalse(self.run_at(125.0))  # < BOOT_REBUILD_EVERY: no new try
        self.assertEqual([e for e in self.events if e[0]=='rebuild'],[('rebuild',118.0)])
        self.busy[0]=False
        self.assertTrue(self.run_at(128.0))
        self.assertEqual([e for e in self.events if e[0]=='rebuild'],[('rebuild',118.0),('rebuild',128.0)])
        self.assertIn('pair cleanup rebuilt the missing kernel route policy on the reserve',self.steps)
        self.assertEqual(self.released,[],'the own carry stays through the busy rebuild and the handover')
        self.assertEqual(self.state['phase'],'STOPPED');self.assertEqual(self.marker_file()['state'],'handed')
    def test_at_most_three_tries_then_the_carry_still_stays(self):
        for up in (118.0,128.0,138.0,148.0,158.0):self.assertFalse(self.run_at(up))
        self.assertEqual([e[1] for e in self.events if e[0]=='rebuild'],[118.0,128.0,138.0])
        self.assertEqual(self.marker_file()['rebuild_tries'],3)
        self.assertEqual(self.released,[],'no stock graph: the bound never drops the only route')
    def test_another_failure_is_not_retried(self):
        def rebuild():
            self.events.append(('rebuild',self.up[0]));raise n.Refused('RTP-BOOT-PRECONDITION-UNVERIFIED')
        self.backend.boot_rebuild=rebuild
        for up in (118.0,128.0,138.0):self.assertFalse(self.run_at(up))
        self.assertEqual([e[1] for e in self.events if e[0]=='rebuild'],[118.0])
        self.assertNotIn('rebuild_busy',self.marker_file())
    def test_the_marker_is_written_before_the_rebuild(self):
        seen=[]
        def rebuild():
            seen.append(self.marker_file());raise n.Refused('VENDOR-WORKER-BUSY')
        self.backend.boot_rebuild=rebuild
        self.run_at(118.0)
        self.assertEqual(seen[0]['rebuilt'],118.0);self.assertEqual(seen[0]['rebuild_tries'],1);self.assertNotIn('rebuild_busy',seen[0])
    def test_rebuild_open(self):
        o=pair_auto.boot_rebuild_open
        self.assertTrue(o({},100.0));self.assertFalse(o(None,100.0))
        self.assertFalse(o({'rebuilt':100.0},200.0),'an old marker (no busy mark): once per boot as before')
        self.assertFalse(o({'rebuilt':100.0,'rebuild_busy':True,'rebuild_tries':1},109.0))
        self.assertTrue(o({'rebuilt':100.0,'rebuild_busy':True,'rebuild_tries':1},110.0))
        self.assertTrue(o({'rebuilt':100.0,'rebuild_busy':True},110.0))
        self.assertFalse(o({'rebuilt':100.0,'rebuild_busy':True,'rebuild_tries':3},200.0))


class LockTests(unittest.TestCase):
    def test_lock_unlock_and_dead_holder(self):
        with tempfile.TemporaryDirectory() as directory:
            token=pair_auto.carry_lock(directory)
            self.assertIsNotNone(token)
            self.assertIsNone(pair_auto.carry_lock(directory))  # busy: one watcher per boot
            pair_auto.carry_unlock(token)
            self.assertFalse(Path(token).exists())
            Path(directory,'carry.lock').write_text('99999999')  # a dead holder is replaced
            token=pair_auto.carry_lock(directory)
            self.assertIsNotNone(token)
            pair_auto.carry_unlock(token)
    def test_busy_only_for_a_live_other_process(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertFalse(pair_auto.carry_lock_busy(directory))
            Path(directory,'carry.lock').write_text('99999999')
            self.assertFalse(pair_auto.carry_lock_busy(directory))
            with mock.patch.object(pair_auto,'_carry_alive',lambda pid:True):
                self.assertTrue(pair_auto.carry_lock_busy(directory))


class TickTests(unittest.TestCase):
    def test_early_marker_never_swaps_again(self):
        backend=mock.Mock()
        marker={'early':True,'swapped':False,'done':False,'carrier':'A','boot_id':'b'}
        with mock.patch.object(pair_auto,'carry_marker',lambda:marker),\
             mock.patch.object(pair_auto,'_uptime',lambda:90.0):
            self.assertEqual(pair_auto.fast_carry_tick(backend),'DONE')
        backend.carry_swap.assert_not_called()
        backend.health.assert_not_called()


class CarryKickTests(unittest.TestCase):
    """a12-21 (T_lan): the watcher's pause between two passes is CARRY_WAIT_SLICES x CARRY_WAIT_SLICE s and ends at once on the RAM
    kick file the ifup hotplug leaves (61-homensai-carry: tmp + mv). Lua twin: tests/lua/test_early_carry.lua 'a1221 kick ...'."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.kick=Path(self.tmp.name)/'carry.kick'
    def test_slices_add_up_to_the_old_second(self):
        self.assertEqual((pair_auto.CARRY_KICK_FILE,pair_auto.CARRY_WAIT_SLICE,pair_auto.CARRY_WAIT_SLICES),('carry.kick',0.25,4))
        naps=[]
        self.assertEqual(pair_auto.carry_wait(naps.append,self.tmp.name),'SLEPT');self.assertEqual(naps,[0.25]*4)
    def test_a_waiting_kick_ends_the_pause_at_once_and_is_consumed(self):
        self.kick.write_text('71 wgclient1\n');naps=[]
        self.assertEqual(pair_auto.carry_wait(naps.append,self.tmp.name),'KICK');self.assertEqual(naps,[])
        self.assertFalse(self.kick.exists())
        self.assertEqual(pair_auto.carry_wait(naps.append,self.tmp.name),'SLEPT')
    def test_a_kick_during_the_pause_wakes_after_one_slice(self):
        naps=[]
        def nap(seconds):
            naps.append(seconds)
            if len(naps)==1:self.kick.write_text('71 wgclient1\n')
        self.assertEqual(pair_auto.carry_wait(nap,self.tmp.name),'KICK');self.assertEqual(naps,[0.25])
    def test_no_runtime_is_no_kick(self):
        self.assertFalse(pair_auto.carry_kicked(os.path.join(self.tmp.name,'missing')))
    def test_the_watcher_waits_by_carry_wait_and_a_test_sleep_replaces_it(self):
        calls=[];steps=iter(('WAIT','WAIT','HANDED'))
        with mock.patch.object(pair_auto,'carry_lock',lambda:'tok'),mock.patch.object(pair_auto,'carry_unlock',lambda t:None),\
             mock.patch.object(pair_auto,'own_boot_start',lambda b:None),mock.patch.object(pair_auto,'own_then_early',lambda b:next(steps)),\
             mock.patch.object(pair_auto,'carry_wait',lambda:calls.append('wait')):
            self.assertEqual(pair_auto.carry_watch(object(),'wgclient1'),'HANDED')
        self.assertEqual(calls,['wait','wait'])


class CarryHotplugTests(unittest.TestCase):
    """a12-21: 61-homensai-carry leaves the kick (tmp + mv, never a partial file) before it starts the detached watcher; outside the
    boot window or for wan6 / other interfaces nothing. /proc/uptime is pointed at a fixture; 'lua' is a stub that records its args."""
    SCRIPT=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','files','etc','hotplug.d','iface','61-homensai-carry')
    def run_event(self,iface,uptime='71.42 120.00',action='ifup'):
        import shutil
        import subprocess
        import time
        sh=shutil.which('sh')
        if sh is None or os.name=='nt':self.skipTest('needs a POSIX sh')
        tmp=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,tmp,True)
        run=os.path.join(tmp,'run');auto=os.path.join(tmp,'auto.lua');Path(auto).write_text('')
        Path(tmp,'uptime').write_text(uptime+'\n')
        bindir=os.path.join(tmp,'bin');os.mkdir(bindir)
        Path(bindir,'lua').write_text('#!/bin/sh\necho "$@" >> "%s"\n'%os.path.join(tmp,'lua.args'));os.chmod(os.path.join(bindir,'lua'),0o755)
        script=Path(self.SCRIPT).read_text().replace('/proc/uptime',os.path.join(tmp,'uptime'))
        Path(tmp,'hotplug').write_text(script)
        env=dict(os.environ,ACTION=action,INTERFACE=iface,HOMENSAI_CARRY_RUN=run,HOMENSAI_CARRY_AUTO=auto,PATH=bindir+':'+os.environ.get('PATH',''))
        subprocess.run([sh,os.path.join(tmp,'hotplug')],env=env,check=True,timeout=10)
        args=Path(tmp,'lua.args')
        for _ in range(50):
            if args.exists():break
            time.sleep(0.02)
        kick=Path(run,'carry.kick')
        return (kick.read_text() if kick.exists() else None),(args.read_text() if args.exists() else None),(sorted(os.listdir(run)) if os.path.isdir(run) else [])
    def test_tunnel_ifup_leaves_the_kick_then_starts_the_watcher(self):
        kick,args,files=self.run_event('wgclient1')
        self.assertEqual(kick,'71 wgclient1\n');self.assertEqual(args.split()[1:],['carry-watch','wgclient1']);self.assertEqual(files,['carry.kick'])
    def test_wan_ifup_kicks_too(self):
        self.assertEqual(self.run_event('wan')[0],'71 wan\n')
    def test_nothing_outside_the_window_or_for_other_events(self):
        for case in (dict(iface='wgclient1',uptime='600.10 1.00'),dict(iface='wan6'),dict(iface='lan'),dict(iface='wgclient1',action='ifdown'),
                     dict(iface='wgclient1x')):
            kick,args,_=self.run_event(**case)
            self.assertIsNone(kick,case);self.assertIsNone(args,case)


if __name__=='__main__':
    unittest.main()
