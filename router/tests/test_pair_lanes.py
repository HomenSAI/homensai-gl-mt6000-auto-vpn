"""Lanes step 3b part 2: the lane apply INSIDE the pair supervisor's control lock with the pair session re-bound
(pair_auto.lane_start / lane_restore / lane_resume / lane_resume_boot; Lua twin tests/lua/test_auto_lanes.lua).

A fake GL router (tools/formal/lanes_apply_check.Router: route_policy with staged uci changes, network, rtp2.sh), the
REAL pair section ids and policy hash (native_switch.policy_order / policy_hash on anonymous rules: the enable flag and
the server are part of a rule's id), the REAL session checks of every pass (pair_policy.state_order_matches,
pair_auto.changed, the network identity). Proven here:
  * after a protocol jump, a return and a server move the pair sees no outside edit: the order and hash follow the
    live router, only the two rules of the lane moved, the selected policy and a finished ROLLED-BACK journal follow;
  * a failed verification, a foreign edit in between, a failed step roll back and the session is exactly as before;
  * a crash or a power cut after EVERY step, then the supervisor start (lane_resume_boot): the router is exactly
    "before" (or the verified "after" with the journal DONE) and the session matches it - never a mixed state;
  * option lanes off: nothing is read or written; the pair is not at rest: nothing happens.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import contextlib

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'));sys.path.insert(0,str(ROOT/'tools/formal'))
import lane_apply as A  # noqa: E402
import lanes_apply_check as F  # noqa: E402
import native_switch as n  # noqa: E402
import pair_auto as pair  # noqa: E402
import pair_policy  # noqa: E402

REVISION='r'*32
MANAGED={'wgclient1':'wgclient','ovpnclient2':'ovpnclient'}


def sha(value):return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


class World:
    """The router, the backend, the flash/RAM files and the session store of one test."""
    def __init__(self,lanes=2,healthy=True,start='before',lane=1):
        self.router=F.Router(F.start_rows(lanes,lane,'return') if start=='jumped' else F.sections(lanes))
        self.lanes=lanes;self.healthy=healthy;self.checked=[];self.files={};self.logs=[];self.wireguard='wg-0';self.journal={}
        self.saved=None;self.foreign=None;self.process_bindings=None;self.on_provider=None;self.deleted=set();self.probes=[]
    # backend
    def sections(self):
        return [dict({'.name':name,'.type':kind,'.anonymous':True},**copy.deepcopy(opts)) for name,kind,opts in self.router.committed]
    def policy(self):return {'settings':{},'sections':self.sections()}
    def order(self):
        s=self.sections();return n.policy_order(s,None),n.policy_hash(s,None)
    def health(self,identifier):self.checked.append(identifier);return self.healthy
    # network and configs as the pair reads them
    def rows(self):
        out=[{'.name':'wgclient1','proto':'wgclient','config':'peer_3','disabled':'0'},{'.name':'ovpnclient2','proto':'ovpnclient','config':'1_2','disabled':'0'}]
        for i in range(1,self.lanes+1):
            out.append({'.name':'wgclient%d'%(i+1),'proto':'wgclient','config':'peer_%d'%(100+i),'disabled':'0'})
            out.append({'.name':'ovpnclient%d'%(i+2),'proto':'ovpnclient','config':'1_%d'%(200+i),'disabled':'0'})
        for row in out:row.update(self.router.net.get(row['.name'],{}))
        return [row for row in out if row['.name'] not in self.deleted]
    def identity(self,rows,managed=None):
        return sha([{k:v for k,v in r.items() if not (r['.name'] in (managed or MANAGED) and k=='disabled')} for r in rows])
    def configs(self,managed=None):
        rules=[r for r in self.router.committed if r[1]=='rule']
        return {'route_policy':sha(F.show(self.router.committed)),'wireguard':sha(self.wireguard),'ovpnclient':sha('ov'),
                'firewall':sha(['static',[r[0] for r in rules]]),'wireless':sha('wl'),'dhcp':sha('dhcp'),'gl-dns-v2':sha('dns')}
    # the io of the supervisor (RAM hand-off, flash journal) over the fake router
    def exec(self,argv,seconds):
        if self.foreign and argv==['uci','commit','route_policy']:
            rc=self.router.exec(argv,seconds);self.foreign(self.router);return rc
        if argv[:2]==['sh','-c'] and argv[3:4] in (['wg_probe'],['ovpn_probe']):  # a12-66 (SRV-NOHS): the probe handshake
            self.probes.append(argv[4:]);return getattr(self,'probe_rc',0),''
        if argv[:2]==['sh','-c']:
            self.wireguard='wg-'+argv[5]  # GL may rewrite wireguard (update_provider_config)
            if self.on_provider:self.on_provider(self)  # W5: GL rewrote the pair's tunnel
        return self.router.exec(argv,seconds)
    def write(self,path,text):self.files[path]=text;return True
    def io(self):return {'runtime':'/run','persist':'/persist','exec':self.exec,'read':self.files.get,'write':self.write}
    def lane_record(self):return json.loads(self.files.get('/persist/'+A.JOURNAL,'null'))
    # the session at Start (begin()): everything read fresh
    def session(self,journal=None):
        order,hash_=self.order();s=self.sections()
        names=[x['.name'] for x in s]
        rule=lambda name:order[names.index(name)]
        selection={'source_rule':rule('pair_wg'),'target_rule':rule('pair_ov'),'direction':'first','generic_rules':[rule('pair_wg'),rule('pair_ov')],
                   'source':{'id':'wireguard:peer_3'},'target':{'id':'openvpn:1_2'},'order':order}
        state={'id':'i'*32,'phase':'RUNNING','revision':REVISION,'order':list(order),'policy_hash':hash_,'interfaces':dict(MANAGED),
               'network_identity':self.identity(self.rows()),'protected':self.configs(),'policy_roles':pair_policy.proof(selection),
               'selected_policy':{'role':'source','order':list(order),'hash':hash_,'since':5.0}}
        self.saved=copy.deepcopy(state)
        if journal=='rolled-back':
            context=pair_policy.transition(selection,list(order),'target')
            self.journal={'phase':'ROLLED-BACK','tx':'1'*32,'hash':hash_,'before':list(order),'after':pair_policy.desired_order(pair_policy.proof(selection),order,'target'),
                          'restored_order':list(order),'source':'wireguard:peer_3','target':'openvpn:1_2','pair_transition':context}
        elif journal=='committed':self.journal={'phase':'COMMITTED','tx':'2'*32}
        return state
    def pair_sees_nothing(self,test,state):
        """The checks of every pass (tick): network identity, protected configs, the live order (state_order_matches),
        the remembered selected policy (remember_selected would not restart its dwell)."""
        live=self.order()
        test.assertEqual(self.identity(self.rows()),state['network_identity'],'PAIR-EXTERNAL-NETWORK-CHANGE')
        with patch.object(pair,'firewall_bytes',return_value=b'x'):test.assertFalse(pair.changed(state,self.configs()),'PAIR-EXTERNAL-CONFIG-CHANGE')
        test.assertTrue(pair_policy.state_order_matches(state,self.journal,live),'PAIR-EXTERNAL-POLICY-CHANGE')
        test.assertEqual((state['selected_policy']['order'],state['selected_policy']['hash']),live)
        test.assertNotIn('lane_change',state)
        if self.journal.get('pair_transition'):
            test.assertIsNotNone(pair_policy.metadata(self.journal))
            test.assertEqual(self.journal['pair_transition']['session_order'],state['order'])
            test.assertEqual(self.journal['hash'],state['policy_hash'])
    @contextlib.contextmanager
    def patched(self,state):
        store={'state':state}
        def save(value):store['state']=value;self.saved=copy.deepcopy(value)
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(pair,'LANE_IO',self.io()))
            clock=[1000.0];self.clock=clock
            stack.enter_context(patch.object(pair,'_lane_clock',lambda:clock[0]))
            stack.enter_context(patch.object(pair,'_lane_sleep',lambda s:clock.__setitem__(0,clock[0]+s)))
            stack.enter_context(patch.object(pair,'network',side_effect=self.rows))
            stack.enter_context(patch.object(pair,'normalized_network',side_effect=self.identity))
            stack.enter_context(patch.object(pair,'configs',side_effect=self.configs))
            stack.enter_context(patch.object(pair,'firewall_bytes',return_value=b'x'))
            stack.enter_context(patch.object(pair,'static_firewall_digest',return_value=sha('static')))
            stack.enter_context(patch.object(pair,'save',side_effect=save))
            stack.enter_context(patch.object(pair,'read_state',side_effect=lambda:copy.deepcopy(self.saved)))
            stack.enter_context(patch.object(pair,'intent',return_value={'mode':'on','revision':REVISION,'id':state['id']}))
            stack.enter_context(patch.object(pair,'_log',side_effect=self.logs.append))
            stack.enter_context(patch.object(pair,'boot_step',lambda *a,**k:None))
            stack.enter_context(patch('auto_control.control_lock',contextlib.nullcontext))
            stack.enter_context(patch('auto_control.revision_locked',return_value=REVISION))
            stack.enter_context(patch.object(n,'journal_read',side_effect=lambda:copy.deepcopy(self.journal)))
            stack.enter_context(patch.object(n,'journal_write',side_effect=lambda value:setattr(self,'journal',copy.deepcopy(value))))
            yield store


ON={'lanes':'1','lanes_auto':'6010'}


def hand_off(world,kind,lane=1,now=None):
    row=dict(F.row_of(kind,lane),time=now if now is not None else pair.time.time())
    world.files['/run/'+A.REQUEST]=json.dumps(row)
    return row


class LaneApplyInsideThePairLock(unittest.TestCase):
    def apply(self,world,state,kind,lane=1,settings=None):
        hand_off(world,kind,lane)
        with world.patched(state):
            return pair.lane_start(world,state,dict(settings or ON,lanes_auto=str(6000+10*lane)),REVISION,world.journal)

    def test_protocol_jump_rebinds_the_session(self):
        for lanes,lane,journal in ((1,1,None),(2,2,None),(3,2,'rolled-back')):
            with self.subTest(lanes=lanes,lane=lane,journal=journal):
                w=World(lanes);state=w.session(journal);before=w.order()
                self.assertTrue(self.apply(w,state,'protocol',lane))
                self.assertEqual(w.lane_record()['phase'],'DONE');self.assertEqual(w.lane_record()['carrying_after'],2)
                names=[r[0] for r in w.router.committed]
                self.assertEqual(names.index('lane%d_ov'%lane)+1,names.index('lane%d_wg'%lane))  # protocol 2 right before protocol 1
                self.assertNotEqual(w.order(),before)
                w.pair_sees_nothing(self,state)
                self.assertEqual(w.checked,['openvpn:1_%d'%(200+lane)])  # verified through the lane's own tunnel

    def test_return_after_the_jump(self):
        w=World(2,start='jumped');state=w.session('rolled-back')
        self.assertTrue(self.apply(w,state,'return'))
        self.assertEqual(w.lane_record()['phase'],'DONE');self.assertEqual(w.lane_record()['carrying_after'],1)
        names=[r[0] for r in w.router.committed];self.assertLess(names.index('lane1_wg'),names.index('lane1_ov'))
        w.pair_sees_nothing(self,state)

    def test_server_move_rebinds_order_network_and_wireguard(self):
        w=World(2);state=w.session('rolled-back')
        self.assertTrue(self.apply(w,state,'server'))
        self.assertEqual(w.lane_record()['phase'],'DONE')
        self.assertEqual(w.router.net['wgclient2']['config'],'peer_999');self.assertEqual(w.wireguard,'wg-999')
        w.pair_sees_nothing(self,state)
        self.assertEqual(w.checked,['wireguard:peer_999'])

    def test_failed_verification_rolls_back_and_the_session_is_as_before(self):
        for kind in ('protocol','server'):
            with self.subTest(kind=kind):
                w=World(2,healthy=False);state=w.session('rolled-back');snapshot=copy.deepcopy(state);rules=copy.deepcopy(w.router.committed)
                journal=copy.deepcopy(w.journal)
                self.assertTrue(self.apply(w,state,kind))
                self.assertEqual(w.lane_record()['phase'],'ROLLED-BACK');self.assertEqual(w.router.committed,rules)
                # a12-54: a failed verification pauses the same lane (300 s), else the dispatcher re-requests it next pass (flap)
                rec=w.lane_record()
                self.assertEqual((rec['note'],rec['backoff']),(A.VERIFY,300))
                self.assertAlmostEqual(rec['retry_after']-rec['time'],300,places=3)
                if kind=='server':snapshot['protected']['wireguard']=w.configs()['wireguard']  # GL's provider step ran again
                self.assertEqual(state,snapshot);self.assertEqual(w.journal,journal)
                w.pair_sees_nothing(self,state)

    def test_w5_pair_damage_by_the_provider_step_is_undone_and_refused(self):
        """W5 (MT3000 19.11.2026): GL's update_provider_config rewrote the pair's rule and deleted network.wgclient1."""
        def delete_interface(w):w.deleted.add('wgclient1')
        def rewrite_rule(w):
            for name,kind,opts in w.router.committed:
                if name=='pair_wg':opts['via']='wgclient2'
        for label,damage in (('interface deleted',delete_interface),('rule rewritten',rewrite_rule)):
            with self.subTest(label):
                w=World(2);state=w.session('rolled-back');w.on_provider=damage
                self.assertTrue(self.apply(w,state,'server'))
                rec=w.lane_record()
                self.assertEqual((rec['phase'],rec['note']),('ROLLED-BACK',A.PAIR_DAMAGED))
                self.assertTrue(A.paused(rec['note']));self.assertEqual(rec['backoff'],300)
                self.assertEqual(w.checked,[],'the lane verification is not even tried on a damaged pair')

    def test_w5_pair_intact_helper_only_for_server_moves(self):
        w=World(2);state=w.session('rolled-back')
        self.assertTrue(pair._lane_pair_intact(w,state,{'kind':'protocol'},None))

    def test_foreign_edit_meanwhile_is_never_adopted(self):
        def foreign(router):
            row=next(r for r in router.committed if r[0]=='pair_ov');row[2]['enabled']='0'  # somebody turns a pair rule off
        w=World(2);state=w.session();snapshot=copy.deepcopy(state);w.foreign=foreign
        self.assertTrue(self.apply(w,state,'protocol'))
        self.assertEqual(w.lane_record()['phase'],'ROLLED-BACK')
        self.assertEqual({k:state[k] for k in ('order','policy_hash','selected_policy')},{k:snapshot[k] for k in ('order','policy_hash','selected_policy')})
        self.assertFalse(pair_policy.state_order_matches(state,w.journal,w.order()))  # the pair's own check sees the foreign edit

    def test_refusals_write_nothing(self):
        w=World(2);state=w.session()
        hand_off(w,'protocol');w.files['/run/'+A.REQUEST]=json.dumps(dict(json.loads(w.files['/run/'+A.REQUEST]),to_tunnel_id=6021))
        with w.patched(state):self.assertTrue(pair.lane_start(w,state,ON,REVISION,w.journal))
        self.assertEqual((w.lane_record()['phase'],w.lane_record()['note']),('REFUSED','PAIR-LANE-NOT-ONE-LANE'))
        self.assertEqual(w.router.committed,F.sections(2))
        with w.patched(state):self.assertFalse(pair.lane_start(w,state,ON,REVISION,w.journal))  # acted on once

    def test_lanes_off_reads_nothing_and_busy_pair_waits(self):
        class Untouchable(dict):
            def __getitem__(self,key):raise AssertionError('lanes off must not touch the lane io')
        w=World(2);state=w.session()
        with w.patched(state),patch.object(pair,'LANE_IO',Untouchable()):
            # a12-65: with option lanes on and lanes_auto empty the dead-server repair (default on) reads the lane io; off: nothing
            for settings in ({},{'lanes':'0','lanes_auto':'6010'},{'lanes':'1','lanes_auto':'','lane_server_repair':'0'},{'server_pick':'1'}):
                self.assertFalse(pair.lane_start(w,state,settings,REVISION,w.journal))
        for journal,extra in (('committed',{}),(None,{'manual_hold':{'role':'target'}}),(None,{'server_change':{}}),(None,{'phase':'STARTING'})):
            w=World(2);state=dict(w.session(journal),**extra)
            self.assertFalse(self.apply(w,state,'protocol'))
            self.assertEqual(w.router.committed,F.sections(2));self.assertIsNone(w.lane_record())

    def test_stale_or_foreign_hand_off_is_ignored(self):
        w=World(2);state=w.session()
        hand_off(w,'protocol',now=pair.time.time()-A.REQUEST_AGE-5)
        with w.patched(state):self.assertFalse(pair.lane_start(w,state,ON,REVISION,w.journal))
        hand_off(w,'protocol',lane=2)  # the owner chose lane 1
        with w.patched(state):self.assertFalse(pair.lane_start(w,state,ON,REVISION,w.journal))
        self.assertIsNone(w.lane_record())


class OwnerFirstAndUnknownProfile(unittest.TestCase):
    """Coordinator 09.11.2026: the owner's Stop never waits behind a lane verification; a lane profile Auto does not know
    gives a catalogued reason and a back-off, never an endless retry loop."""
    def test_owner_request_aborts_the_verification_within_seconds(self):
        for kind in ('protocol','server'):
            with self.subTest(kind=kind):
                w=World(2);state=w.session('rolled-back');snapshot=copy.deepcopy(state);rules=copy.deepcopy(w.router.committed)
                journal=copy.deepcopy(w.journal);arrived={};noticed={}
                def recheck(identifier,seconds,w=w,arrived=arrived):
                    self.assertLessEqual(seconds,pair.LANE_PROBE_SECONDS)   # one probe is bounded
                    w.clock[0]+=seconds                                   # ... and uses all of its bound
                    if 'at' not in arrived and w.clock[0]>=1010:arrived['at']=w.clock[0]-1.5  # Stop pressed 1.5 s into this probe
                    return False
                w.recheck=recheck
                def owner(directory=None,w=w,arrived=arrived,noticed=noticed):
                    waiting='at' in arrived and w.clock[0]>=arrived['at']
                    if waiting:noticed.setdefault('at',w.clock[0])
                    return waiting
                hand_off(w,kind)
                with w.patched(state),patch.object(pair,'_lane_owner',side_effect=owner):
                    self.assertTrue(pair.lane_start(w,state,ON,REVISION,w.journal))
                rec=w.lane_record()
                self.assertEqual((rec['phase'],rec['note']),('ROLLED-BACK',A.ABORTED))
                self.assertLessEqual(noticed['at']-arrived['at'],pair.LANE_PROBE_SECONDS+pair.LANE_SLICE)  # <= 4.5 s + the rollback
                self.assertLess(noticed['at']-1000,30)
                self.assertEqual(w.router.committed,rules);self.assertEqual(w.journal,journal)
                if kind=='server':snapshot['protected']['wireguard']=w.configs()['wireguard']
                self.assertEqual(state,snapshot);w.pair_sees_nothing(self,state)
                self.assertNotIn('retry_after',rec)  # the owner is no reason for a pause

    def test_owner_lock_announces_and_the_marker_is_seen(self):
        import tempfile
        import threading
        import auto_control
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            self.assertIsNone(auto_control.owner_waiting(root))
            got=threading.Event();release=threading.Event()
            def holder():
                with auto_control.control_lock(root):
                    got.set();release.wait(10)
            t=threading.Thread(target=holder);t.start();got.wait(5)
            seen={}
            def owner():
                with auto_control.owner_lock(root,'stop'):seen['inside']=auto_control.owner_waiting(root)
            o=threading.Thread(target=owner);o.start()
            for _ in range(100):
                if auto_control.owner_waiting(root):break
                pair.time.sleep(0.02)
            self.assertEqual(auto_control.owner_waiting(root),'stop')   # announced while it waits for the lock
            release.set();t.join(5);o.join(5)
            self.assertIsNone(seen['inside']);self.assertIsNone(auto_control.owner_waiting(root))  # removed once held
            (root/auto_control.OWNER_WAITING).write_text(json.dumps({'token':'x','time':pair.time.time()-500,'kind':'stop'}))
            self.assertIsNone(auto_control.owner_waiting(root))  # a request that died long ago is stale

    def test_unknown_lane_profile_refused_with_back_off(self):
        import lane_dispatch as D
        w=World(2);state=w.session();w.profile_known=lambda identifier:False
        t0=pair.time.time()
        hand_off(w,'protocol',now=t0)
        with w.patched(state):self.assertTrue(pair.lane_start(w,state,ON,REVISION,w.journal))
        rec=w.lane_record()
        self.assertEqual((rec['phase'],rec['note'],rec['backoff']),('REFUSED',A.UNKNOWN,300))
        self.assertAlmostEqual(rec['retry_after']-rec['time'],300,places=3)
        self.assertEqual(w.router.committed,F.sections(2))
        ctx=A.journal_context(rec,6010,rec['time']+10)
        self.assertEqual(ctx['lane_retry_after'],rec['retry_after'])
        view={'lanes':[]}  # the dispatcher waits 'backoff' for a wanted apply (shared cases: lane_dispatch_cases.json)
        hand_off(w,'protocol',now=t0+1)
        with w.patched(state):self.assertFalse(pair.lane_start(w,state,ON,REVISION,w.journal))  # no retry loop
        self.assertEqual(w.lane_record(),rec)
        with patch.object(pair.time,'time',return_value=t0+301):
            hand_off(w,'protocol',now=t0+301)
            with w.patched(state):self.assertTrue(pair.lane_start(w,state,ON,REVISION,w.journal))
        self.assertEqual((w.lane_record()['note'],w.lane_record()['backoff']),(A.UNKNOWN,600))   # doubled
        self.assertEqual(A.backoff({'lane_id':6010,'note':A.UNKNOWN,'backoff':3000},6010,A.UNKNOWN,0)['backoff'],3600)  # bounded

    def test_unknown_profile_after_a_server_move_rolls_back(self):
        w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
        w.profile_known=lambda identifier:identifier!='wireguard:peer_999'
        hand_off(w,'server')
        with w.patched(state):self.assertTrue(pair.lane_start(w,state,ON,REVISION,w.journal))
        rec=w.lane_record()
        self.assertEqual((rec['phase'],rec['note'],rec['backoff']),('ROLLED-BACK',A.UNKNOWN,300))
        self.assertEqual(w.router.committed,rules);w.pair_sees_nothing(self,state)


class AllLanes(unittest.TestCase):
    """Step 4: several lanes opt-in (lanes_auto '6010 6020'); one apply at a time; the journal keeps every lane's memory."""
    def test_two_lanes_one_after_the_other_and_the_memory_of_both(self):
        w=World(2);state=w.session('rolled-back');both={'lanes':'1','lanes_auto':'6010 6020'}
        hand_off(w,'protocol',lane=2)
        with w.patched(state):self.assertTrue(pair.lane_start(w,state,both,REVISION,w.journal))
        self.assertEqual((w.lane_record()['lane_id'],w.lane_record()['phase']),(6020,'DONE'))
        names=[r[0] for r in w.router.committed];self.assertEqual(names.index('lane2_ov')+1,names.index('lane2_wg'))
        self.assertEqual(next(r for r in w.router.committed if r[0]=='lane2_ov')[2]['enabled'],'1')  # turned on, the filter kept
        w.pair_sees_nothing(self,state)
        hand_off(w,'protocol',lane=1)
        with w.patched(state):self.assertTrue(pair.lane_start(w,state,both,REVISION,w.journal))
        rec=w.lane_record();self.assertEqual((rec['lane_id'],rec['phase']),(6010,'DONE'))
        self.assertEqual(rec['lanes']['6020']['carrying'],2)   # lane 2 remembered after lane 1 wrote the record
        self.assertEqual((A.journal_context(rec,6020,rec['time'])['lane_carrying'],A.journal_context(rec,6010,rec['time'])['lane_carrying']),(2,2))
        w.pair_sees_nothing(self,state)
        hand_off(w,'protocol',lane=3)   # not in lanes_auto: never taken
        with w.patched(state):self.assertFalse(pair.lane_start(w,state,both,REVISION,w.journal))


class CrashAtEveryStep(unittest.TestCase):
    """A crash (the process dies; staged uci changes stay) or a power cut (staged changes lost) after every exec step of
    the apply, also inside the rollback; then the supervisor start: lane_resume_boot. Exactly before, or the verified
    after with a DONE record; the session always matches the router (the pair sees no outside edit)."""
    def run_one(self,kind,mode,at,healthy=True,journal='rolled-back'):
        w=World(2,healthy=healthy,start='jumped' if kind=='return' else 'before');state=w.session(journal)
        rules=copy.deepcopy(w.router.committed);saved_journal=copy.deepcopy(w.journal)
        hand_off(w,kind)
        calls={'n':0}
        real=w.router.exec
        def dying(argv,seconds):
            calls['n']+=1
            if calls['n']==at:raise SystemExit('died')
            return real(argv,seconds)
        w.router.exec=dying
        died=False
        with w.patched(state):
            try:pair.lane_start(w,state,ON,REVISION,w.journal)
            except SystemExit:died=True
        w.router.exec=real
        if mode=='cut':w.router.staged=None;w.router.net_staged=None
        with w.patched(copy.deepcopy(w.saved)) as store:
            pair.lane_resume_boot(w)
            after=w.saved
        rec=w.lane_record()
        return w,rules,saved_journal,rec,after,died

    def test_matrix(self):
        runs=0
        for kind in ('protocol','return','server'):
            for healthy in (True,False):
                for mode in ('crash','cut'):
                    for at in range(1,26):
                        w,rules,journal,rec,state,died=self.run_one(kind,mode,at,healthy);runs+=1
                        name=(kind,healthy,mode,at,rec and rec.get('phase'))
                        done=isinstance(rec,dict) and rec.get('phase')=='DONE'
                        if not done:
                            self.assertEqual(w.router.committed,rules,name)
                            self.assertEqual(w.journal,journal,name)
                        self.assertFalse(A.pending(rec) and rec.get('phase')!='FAILED',name)
                        if isinstance(rec,dict) and rec.get('phase')=='FAILED':continue
                        w.pair_sees_nothing(self,state)
        self.assertGreaterEqual(runs,300)


REPAIR={'lanes':'1','lanes_auto':''}  # a12-65: the dead-server repair works with an empty (or stale) lanes_auto


def repair_off(world,lane=1,tunnel=None,origin=None):
    row=dict(F.row_of('server',lane),time=pair.time.time(),reason='repair')
    if tunnel is not None:row.update(tunnel_id=tunnel,lane_id=tunnel)
    if origin is not None:row['from']=origin
    world.files['/run/'+A.REQUEST]=json.dumps(row)
    return row


def committed(world,state):
    """The traffic on the reserve after an automatic switch: the journal COMMITTED, GL's order with the reserve rule first."""
    journal=dict(copy.deepcopy(world.journal),phase='COMMITTED');journal.pop('restored_order',None)
    names=[r[0] for r in world.router.committed];rows=world.router.committed
    i,j=names.index('pair_wg'),names.index('pair_ov');rows[i],rows[j]=rows[j],rows[i]
    world.journal=journal
    state['protected']=world.configs()  # the switch re-recorded the fingerprints and remembered the selected policy
    order,hash_=world.order();state['selected_policy']={'role':'target','order':list(order),'hash':hash_,'since':6.0}
    world.saved=copy.deepcopy(state)
    return journal


class LaneRepairWithoutTheLock(unittest.TestCase):
    """a12-65 (A-DESIGN §4.3, roots A1/A7): the dead-server repair is applied in the lock with the session re-bound at once,
    verified WITHOUT the lock from the monitor's check rows (lane_verify_step), rolled back by the reverse move only while the
    pair rests, re-bound to the CURRENT session and pair journal (Nano F2), counted in the hourly limit (F4)."""
    def start(self,w,state,settings=REPAIR):
        with w.patched(state):return pair.lane_start(w,state,settings,REVISION,w.journal)

    def look(self,w,state,rows=(),at=None,settings=REPAIR):
        with w.patched(state):
            if at is None:return pair.lane_verify_step(w,state,{'lane_checks':list(rows)},settings)
            with patch('pair_auto.time.time',return_value=at):return pair.lane_verify_step(w,state,{'lane_checks':list(rows)},settings)

    def test_repair_at_rest_is_verified_by_the_monitor_row_without_the_lock(self):
        w=World(2);state=w.session('rolled-back')
        repair_off(w)
        self.assertTrue(self.start(w,state))
        rec=w.lane_record()
        self.assertEqual((rec['phase'],rec['verify_async'],rec['reason'],rec['interface']),('VERIFYING',True,'repair','wgclient2'))
        self.assertEqual(w.router.net['wgclient2']['config'],'peer_999');self.assertEqual(w.checked,[],'no probe inside the lock')
        w.pair_sees_nothing(self,state)  # the session already follows the NEW server: the pair decides freely meanwhile
        self.assertEqual(json.loads(w.files['/run/server-pick-state.json'])['changes'].get('6010',[]),[],'a12-71: the repair of a failed lane is not counted in the hourly limit (Nano F4 counts the other lane moves)')
        self.assertFalse(self.look(w,state,[{'interface':'wgclient2','time':rec['changed_at']+2,'code':None}]))
        self.assertEqual(w.lane_record()['phase'],'VERIFYING','a row inside the settle time does not count')
        self.assertFalse(self.look(w,state,[{'interface':'wgclient2','time':rec['changed_at']+10,'code':None}]))
        done=w.lane_record()
        self.assertEqual((done['phase'],done['code'],done['verified']),('DONE',A.REPAIR_OK,True))
        self.assertTrue(any(line.startswith('LANE-SERVER-REPAIR VPN-PAIR-375 (005-001-375): lane 6010 tunnel 6010') for line in w.logs),w.logs)
        w.pair_sees_nothing(self,state)

    def test_repair_on_the_reserve_with_a_committed_journal(self):
        w=World(2);state=w.session('rolled-back');committed(w,state)
        self.assertTrue(pair_policy.state_order_matches(state,w.journal,w.order()),'fixture: the pair on the reserve')
        repair_off(w)
        self.assertTrue(self.start(w,state))
        self.assertEqual(w.lane_record()['phase'],'VERIFYING')
        self.assertEqual(w.journal['phase'],'COMMITTED');self.assertEqual(w.journal['after'],w.order()[0],'the journal follows the renamed rule')
        w.pair_sees_nothing(self,state)

    def test_failed_repair_waits_for_the_pair_then_reverses_onto_the_current_journal(self):
        w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
        repair_off(w);self.assertTrue(self.start(w,state))
        rec=w.lane_record()
        self.assertFalse(self.look(w,state,[{'interface':'wgclient2','time':rec['changed_at']+30,'code':'VPN-001'}],at=rec['changed_at']+61))
        rb=w.lane_record()
        # WireGuard without a handshake since the change: WG-SERVER-NO-HANDSHAKE (LANE-SERVER-REPAIR-FAILED: shared cases 'verify')
        self.assertEqual((rb['phase'],rb['note'],rb['code']),('ROLLING-BACK','WG-SERVER-NO-HANDSHAKE','WG-SERVER-NO-HANDSHAKE'))
        self.assertEqual(json.loads(w.files['/run/server-pick-state.json'])['rejected'],{'6010:10004_999':rec['changed_at']+61})
        self.assertEqual(w.router.net['wgclient2']['config'],'peer_999','nothing reversed outside the lock')
        busy=dict(state,server_change={'phase':'CONNECTING'})  # the pair is busy: the reverse move waits
        self.assertFalse(self.start(w,busy));self.assertEqual(w.lane_record()['phase'],'ROLLING-BACK')
        w.journal=dict(w.journal,tx='3'*32)  # the pair closed another transaction meanwhile (Nano F2: never the old snapshot)
        self.assertTrue(self.start(w,state))
        back=w.lane_record()
        self.assertEqual(back['phase'],'ROLLED-BACK');self.assertEqual(w.router.committed,rules)
        self.assertEqual(w.router.net['wgclient2']['config'],'peer_101');self.assertEqual(w.journal['tx'],'3'*32)
        w.pair_sees_nothing(self,state)

    def test_wireguard_without_a_handshake_is_rolled_back_after_20_s(self):
        w=World(2);state=w.session('rolled-back')
        repair_off(w);self.assertTrue(self.start(w,state))
        rec=w.lane_record()
        self.assertFalse(self.look(w,state,[],at=rec['changed_at']+19));self.assertEqual(w.lane_record()['phase'],'VERIFYING')
        self.assertFalse(self.look(w,state,[],at=rec['changed_at']+20))
        self.assertEqual((w.lane_record()['phase'],w.lane_record()['note']),('ROLLING-BACK','WG-SERVER-NO-HANDSHAKE'))

    def test_a_lane_server_without_an_answer_to_the_probe_is_refused_before_any_write(self):
        """a12-66 (SRV-NOHS): the probe handshake of the lane's new WireGuard server runs before any write; no answer ->
        REFUSED WG-SERVER-SILENT (a12-70; before: the superseded 052), nothing written, the server rejected."""
        w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
        repair_off(w);w.probe_rc=1
        self.assertTrue(self.start(w,state))
        self.assertEqual(w.probes,[['peer_999','wgclient2','12','15']])  # Codex 22.11: + the hvp<N> lock wait (Auto: PROBE_LOCK_WAIT)
        rec=w.lane_record()
        self.assertEqual((rec['phase'],rec['note']),('REFUSED','WG-SERVER-SILENT'))
        self.assertEqual(w.router.committed,rules);self.assertEqual(w.router.net.get('wgclient2',{}).get('config','peer_101'),'peer_101')
        self.assertIn('6010:10004_999',json.loads(w.files['/run/server-pick-state.json'])['rejected'])

    def test_a1271_a_failed_probe_without_an_uplink_or_a_synced_clock_is_no_evidence(self):
        """a12-71 (the gates of pair_auto._server_start_row, Lua twin test_auto_lanes.lua): the lane move's probe that failed
        (rc 1 = silent) with no uplink or before the clock sync records nothing, rejects nothing, refuses nothing, writes nothing;
        the next pass (uplink and clock fine) refuses the silent server as before."""
        import server_health as H
        import server_pick as S
        # (patches, log line, probes started, the candidate held for CLOCK_HOLD s): no uplink -> not even probed (a WireGuard probe has no
        # 'wait' window: it would hold the control lock up to 12 s on every pass); the uplink lost DURING the probe -> the verdict is
        # no evidence; the clock not synced -> no evidence and the candidate is not asked again for CLOCK_HOLD s (server_pick.rejected)
        for patches,line,probes,held in (({'wan_ok':False},'WAN-001: lane 6010 tunnel 6010: no uplink',0,False),
                                         ({'wan_ok':[True,False]},'WAN-001: lane 6010 tunnel 6010: no uplink',1,False),
                                         ({'clock_ok':False},'SERVER-CHECK-CLOCK-UNSYNCED: lane 6010 tunnel 6010',1,True)):
            w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
            repair_off(w);w.probe_rc=1
            with contextlib.ExitStack() as stack:
                for name,value in patches.items():
                    stack.enter_context(patch.object(S,name,**({'side_effect':value} if isinstance(value,list) else {'return_value':value})))
                self.assertFalse(self.start(w,state),patches)
            self.assertEqual(len(w.probes),probes,patches)
            self.assertEqual('6010:10004_999' in json.loads(w.files.get('/run/server-pick-state.json') or '{}').get('clock_hold',{}),held,patches)
            self.assertIsNone(w.lane_record(),'nothing refused, nothing journaled: %s'%patches)
            self.assertNotIn('rejected',json.loads(w.files.get('/run/server-pick-state.json') or '{}'),patches)
            self.assertEqual(H.read(w.io())['servers'],{},'no evidence: %s'%patches)
            self.assertEqual(w.router.committed,rules,patches)
            self.assertTrue(any(l.startswith(line) for l in w.logs),w.logs)
            # the gates open: the same request is asked again and the silent server is refused as before
            self.assertTrue(self.start(w,state))
            self.assertEqual((w.lane_record()['phase'],w.lane_record()['note']),('REFUSED','WG-SERVER-SILENT'))
            self.assertIn('6010:10004_999',json.loads(w.files['/run/server-pick-state.json'])['rejected'])

    def test_a_power_cut_during_the_verification_reverses_when_the_pair_rests(self):
        w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
        repair_off(w);self.assertTrue(self.start(w,state))
        with w.patched(state):self.assertTrue(pair.lane_resume(w,state))
        self.assertEqual(w.lane_record()['phase'],'ROLLING-BACK');self.assertEqual(w.router.net['wgclient2']['config'],'peer_999')
        self.assertTrue(self.start(w,state))
        self.assertEqual(w.lane_record()['phase'],'ROLLED-BACK');self.assertEqual(w.router.committed,rules)
        w.pair_sees_nothing(self,state)

    def test_never_a_pair_tunnel_and_the_refused_server_is_rejected(self):
        w=World(2);state=w.session('rolled-back');rules=copy.deepcopy(w.router.committed)
        repair_off(w,tunnel=5841,origin='10004_3')
        self.assertTrue(self.start(w,state))
        self.assertEqual((w.lane_record()['phase'],w.lane_record()['note']),('REFUSED','PAIR-LANE-RULE-MISSING'))
        self.assertEqual(w.router.committed,rules)
        self.assertIn('5841:10004_999',json.loads(w.files['/run/server-pick-state.json'])['rejected'])

    # ---- a12-70 (owner 22.11: the lane repair follows the rules of the pair's server change; Lua twin test_auto_lanes.lua) ----
    def failed_look(self,w,state,verdict=None,**patches):
        """Start a repair and fail its verification (WireGuard, no good row, 61 s) with server_health.change_verdict -> verdict."""
        import server_health as H
        import server_pick as S
        repair_off(w);self.assertTrue(self.start(w,state))
        rec=w.lane_record()
        with contextlib.ExitStack() as stack:
            if verdict is not None:stack.enter_context(patch.object(H,'change_verdict',return_value=verdict))
            for name,value in patches.items():stack.enter_context(patch.object(S,name,return_value=value))
            self.assertFalse(self.look(w,state,[{'interface':'wgclient2','time':rec['changed_at']+30,'code':'VPN-001'}],at=rec['changed_at']+61))
        self.assertEqual(w.lane_record()['phase'],'ROLLING-BACK','the move itself is always undone')
        return rec,json.loads(w.files.get('/run/server-pick-state.json') or '{}')

    def test_a1270_auth_failed_below_the_threshold_pauses_the_lane_server(self):
        import server_health as H
        w=World(2);state=w.session('rolled-back')
        rec,st=self.failed_look(w,state,(H.AUTH_FAILED,'Session limit (2)'))
        self.assertNotIn('6010:10004_999',st.get('rejected') or {},'no 30-min exclusion on the 1st AUTH_FAILED')
        self.assertEqual(st['auth']['6010:10004_999']['n'],1)
        self.assertTrue(any(line.startswith('OVPN-AUTH-RETRY-PAUSED: lane 6010 tunnel 6010: 10004_101 -> 10004_999; AUTH_FAILED 1 of 3 in a row')
                            and 'reason: Session limit (2)' in line for line in w.logs),w.logs)

    def test_a1270_auth_failed_at_the_threshold_excludes_the_lane_server(self):
        import server_health as H
        w=World(2);state=w.session('rolled-back')
        w.files['/run/server-pick-state.json']=json.dumps({'auth':{'6010:10004_999':{'n':2,'t':1.0}}})
        with patch('server_pick.AUTH_WINDOW',10**12):rec,st=self.failed_look(w,state,(H.AUTH_FAILED,''))
        self.assertIn('6010:10004_999',st['rejected'],'the 3rd AUTH_FAILED in a row excludes it (server_auth_fails default 3)')
        self.assertFalse(any(line.startswith('OVPN-AUTH-RETRY-PAUSED') for line in w.logs))

    def test_a1270_auth_failed_at_the_account_budget_is_the_account(self):
        import server_health as H
        w=World(2);state=w.session('rolled-back')
        rec,st=self.failed_look(w,state,(H.AUTH_FAILED,''),budget_near=True)
        self.assertNotIn('6010:10004_999',st.get('rejected') or {},'the account, never the server')
        self.assertIn('account',st)
        self.assertTrue(any(line.startswith('ACCOUNT-SESSION-LIMIT-SUSPECTED: lane 6010 tunnel 6010') for line in w.logs),w.logs)

    def test_a1270_no_verdict_before_the_clock_sync_or_without_an_uplink(self):
        for patches,code in (({'clock_ok':False},'SERVER-CHECK-CLOCK-UNSYNCED'),({'wan_ok':False},None)):
            w=World(2);state=w.session('rolled-back')
            rec,st=self.failed_look(w,state,None,**patches)
            self.assertNotIn('6010:10004_999',st.get('rejected') or {},'no rejection: %s'%patches)
            if code:self.assertTrue(any(line.startswith(code+': lane 6010') for line in w.logs),w.logs)
            else:self.assertTrue(any('no uplink with the default route' in line for line in w.logs),w.logs)

    def test_a1270_account_hold_takes_a_failed_ovpn_lane_down_for_the_pause(self):
        """Coordinator 22.11 (stand 12:07: GL retried the login every ~7 s, 74 AUTH_FAILED in a row): while the account is
        suspected the failed OpenVPN lane client goes down (ifdown), never a pair tunnel or a lane under repair; ifup after."""
        files={'/rt/server-pick-state.json':json.dumps({'account':{'since':900.0,'until':2700.0,'hosts':['a','b']}})};calls=[];logs=[]
        io={'runtime':'/rt','read':lambda p:files.get(p),'write':lambda p,t:files.__setitem__(p,t) or True,
            'exec':lambda argv,timeout:(calls.append(list(argv)) or (0,''))}
        st={'lane_checks':[{'interface':'ovpnclient2','code':'VPN-001'},{'interface':'ovpnclient3','code':'VPN-001'},{'interface':'ovpnclient4','code':'VPN-001'},
                           {'interface':'wgclient3','code':'VPN-001'},{'interface':'ovpnclient5','code':None}]}
        settings={'plan_source_tunnel':'wireguard:wgclient1','plan_target_tunnel':'openvpn:ovpnclient3'}
        rec={'phase':'VERIFYING','interface':'ovpnclient4'}
        with patch.object(pair,'_log',side_effect=logs.append):
            out=pair.lane_account_hold(io,st,settings,rec,1000.0)
            self.assertEqual(out,{'down':['ovpnclient2'],'up':[]},'only the failed lane OpenVPN client: not the pair reserve, not the lane under repair, not WireGuard, not a healthy lane')
            self.assertEqual(calls,[['ifdown','ovpnclient2']])
            # Codex L5: the stepped retry (server_pick.account_retry_until, 300/600/1200/1800 s) - the first refusal at 900 holds
            # a new OpenVPN session until 900 + 300 = 1200, never the whole ACCOUNT_HOLD (the old 2700)
            self.assertTrue(logs[0].startswith('OVPN-AUTH-CLIENT-HELD: lane interface ovpnclient2 taken down until 1200'),logs)
            self.assertEqual(pair.lane_account_hold(io,st,settings,rec,1100.0),{'down':[],'up':[]},'held once, no ifdown loop')
            out=pair.lane_account_hold(io,st,settings,rec,1200.0)  # the stepped retry ended (the account record lasts to 2700)
            self.assertEqual(out,{'down':[],'up':['ovpnclient2']});self.assertEqual(calls[-1],['ifup','ovpnclient2'])
            self.assertEqual(json.loads(files['/rt/lane-account-hold.json']),{})

    def test_codex_l5_account_retry_step_table(self):
        """Codex L5: the shared step table of the account retry (Lua twin: test_auto_lanes.lua): the n-th refusal of one hold
        waits 300, 600, 1200, 1800 s after the last refusal, at most ACCOUNT_HOLD and never past the account record."""
        import server_pick as S
        for events,step in ((1,300),(2,600),(3,1200),(4,1800),(5,1800),(9,1800)):
            state={'account':{'since':900.0,'last':1000.0,'events':events,'until':1000.0+S.ACCOUNT_HOLD,'hosts':['a']}}
            self.assertEqual(S.account_retry_until(state,1000.0),1000.0+step,events)
            self.assertIsNone(S.account_retry_until(state,1000.0+step),events)
        self.assertEqual(S.account_retry_until({'account':{'since':900.0,'until':1100.0,'hosts':['a']}},1000.0),1100.0,'never past until')

    def test_codex_m8_failed_ifdown_or_ifup_keeps_the_record(self):
        """Codex M8 (review 22.11, reproduced with rc=1): the hold record follows the confirmed rc 0 - a failed ifdown is not
        held (retried, at most ACCOUNT_HOLD_TRIES times in one pause), a failed ifup stays held (retried, then dropped)."""
        files={'/rt/server-pick-state.json':json.dumps({'account':{'since':900.0,'until':2700.0,'hosts':['a','b']}})};calls=[];logs=[]
        rcs={'ifdown':[1,1,1],'ifup':[1,0]};ubus={'text':None}
        def ex(argv,timeout):
            if argv[0]=='ubus':return (0,ubus['text']) if ubus['text'] is not None else (1,'')  # OP-L1: the interface state (unknown by default)
            calls.append(list(argv))
            if argv[0]=='ifdown' and rcs['ifdown']==['raise']:raise OSError('exec')
            return (rcs[argv[0]].pop(0) if rcs[argv[0]] else 0),''
        io={'runtime':'/rt','read':lambda p:files.get(p),'write':lambda p,t:files.__setitem__(p,t) or True,'exec':ex}
        st={'lane_checks':[{'interface':'ovpnclient2','code':'VPN-001'}]};settings={};hold='/rt/lane-account-hold.json'
        with patch.object(pair,'_log',side_effect=logs.append):
            for n in (1,2,3):
                self.assertEqual(pair.lane_account_hold(io,st,settings,None,1000.0+n),{'down':[],'up':[]},'rc 1: not taken down')
                doc=json.loads(files[hold]);self.assertNotIn('ovpnclient2',doc);self.assertEqual(doc['errors']['down'],{'ovpnclient2':n})
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,1010.0),{'down':[],'up':[]})
            self.assertEqual(len(calls),3,'bounded: no fourth ifdown in this pause')
            self.assertTrue(any('ifdown failed (rc 1), attempt 3 of 3, not held: no more attempts' in l for l in logs),logs)
            # a new pause: the counts of the old one end, ifdown confirmed -> held
            files['/rt/server-pick-state.json']=json.dumps({});pair.lane_account_hold(io,st,settings,None,3000.0)
            self.assertEqual(json.loads(files[hold]),{})
            files['/rt/server-pick-state.json']=json.dumps({'account':{'since':3000.0,'until':4800.0,'hosts':['a']}})
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,3001.0),{'down':['ovpnclient2'],'up':[]})
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':3300.0})
            # ifup rc 1 -> still held, retried; rc 0 -> released
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,3300.0),{'down':[],'up':[]})
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':3300.0,'errors':{'up':{'ovpnclient2':1}}})
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,3301.0),{'down':[],'up':['ovpnclient2']})
            self.assertEqual(json.loads(files[hold]),{})
            # OP-L1 (Opus review 22.11): ifup failing while the interface is not seen up keeps the record - ACCOUNT_HOLD_TRIES quick tries,
            # then one try per ACCOUNT_HOLD_RETRY_EVERY s, ACCOUNT_HOLD_MAX failures in all drop it (bounded, never an endless loop)
            files[hold]=json.dumps({'ovpnclient2':3300.0});rcs['ifup']=[1]*30;del calls[:]
            for _ in range(pair.ACCOUNT_HOLD_TRIES):pair.lane_account_hold(io,st,settings,None,4900.0)
            doc=json.loads(files[hold])
            self.assertEqual((doc['ovpnclient2'],doc['errors']['up']['ovpnclient2'],doc['retry']),(3300.0,3,{'ovpnclient2':4900.0+pair.ACCOUNT_HOLD_RETRY_EVERY}))
            pair.lane_account_hold(io,st,settings,None,4910.0);self.assertEqual(len(calls),pair.ACCOUNT_HOLD_TRIES,'paced: no try inside the retry gap')
            clock=4900.0
            while 'ovpnclient2' in json.loads(files[hold]) and clock<4900.0+40*pair.ACCOUNT_HOLD_RETRY_EVERY:
                clock+=pair.ACCOUNT_HOLD_RETRY_EVERY;pair.lane_account_hold(io,st,settings,None,clock)
            self.assertEqual(json.loads(files[hold]),{});self.assertEqual(len(calls),pair.ACCOUNT_HOLD_MAX,'bounded in all')
            self.assertTrue(any('ifup failed %d times (rc 1) and the interface is not up, the hold record is dropped'%pair.ACCOUNT_HOLD_MAX in l for l in logs),logs)
            # an exec error is a failure too (never held)
            files[hold]='{}';rcs['ifdown']=['raise']
            files['/rt/server-pick-state.json']=json.dumps({'account':{'since':5000.0,'until':6800.0,'hosts':['a']}})
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,5001.0),{'down':[],'up':[]})
            self.assertEqual(json.loads(files[hold]),{'errors':{'down':{'ovpnclient2':1}}})

    def test_opm_l1_a_command_that_returned_not_0_but_did_its_work_is_confirmed_by_the_interface_state(self):
        """OP-L1 (Opus review 22.11; Lua twin: test_auto_lanes.lua): ifdown / ifup are asynchronous netifd calls; killed after 5 s (rc != 0) they
        may have worked. ifdown rc 1 with the interface down -> held (the ifup after the pause finds it); ifup rc 1 with the interface up ->
        released; ifup rc 1 with the interface seen down keeps the record (also past ACCOUNT_HOLD_TRIES, paced)."""
        files={'/rt/server-pick-state.json':json.dumps({'account':{'since':900.0,'until':2700.0,'hosts':['a','b']}})};calls=[];logs=[]
        rcs={'ifdown':[1],'ifup':[1,1,1,1,1,1]};ubus={'text':'{"up": false}'}
        def ex(argv,timeout):
            if argv[0]=='ubus':return 0,ubus['text']
            calls.append(list(argv));return rcs[argv[0]].pop(0),''
        io={'runtime':'/rt','read':lambda p:files.get(p),'write':lambda p,t:files.__setitem__(p,t) or True,'exec':ex}
        st={'lane_checks':[{'interface':'ovpnclient2','code':'VPN-001'}]};settings={};hold='/rt/lane-account-hold.json'
        with patch.object(pair,'_log',side_effect=logs.append):
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,1000.0),{'down':['ovpnclient2'],'up':[]},'rc 1, the interface is down: held')
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':1200.0})
            self.assertTrue(any('ifdown rc 1; the interface is down all the same' in l for l in logs),logs)
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,1100.0),{'down':[],'up':[]},'held once')
            ubus['text']='{"up": true}'  # the ifup did its work (rc 1 after the kill)
            self.assertEqual(pair.lane_account_hold(io,st,settings,None,1300.0),{'down':[],'up':['ovpnclient2']})
            self.assertEqual(json.loads(files[hold]),{})
            # the same record, ifup rc 1 and the interface seen down: stays held, counted
            files[hold]=json.dumps({'ovpnclient2':1300.0});ubus['text']='{"up": false}'
            pair.lane_account_hold(io,st,settings,None,1400.0)
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':1300.0,'errors':{'up':{'ovpnclient2':1}}})
            # the interface state unknown (ubus fails): not confirmed, a failure as before
            ubus['text']='no json';files[hold]=json.dumps({'ovpnclient2':1300.0});rcs['ifup'][:]=[1]
            pair.lane_account_hold(io,st,settings,None,1500.0)
            self.assertEqual(json.loads(files[hold])['errors']['up'],{'ovpnclient2':1})

    def test_repair_switched_off_reads_nothing(self):
        class Untouchable(dict):
            def __getitem__(self,key):raise AssertionError('repair off and no lane chosen: the lane io is never read')
        w=World(2);state=w.session()
        with w.patched(state),patch.object(pair,'LANE_IO',Untouchable()):
            off=dict(REPAIR,lane_server_repair='0')
            self.assertFalse(pair.lane_start(w,state,off,REVISION,w.journal));self.assertFalse(pair.lane_verify_step(w,state,{},off))

    def test_fable_f_m1_held_lane_comes_back_on_stop_lanes_off_and_expiry(self):
        """a12-70 Fable F-M1 (Lua twin: test_auto_lanes.lua): the ifup of a held lane no longer depends on lane_verify_step of a
        running session - lane_account_settle (top of every tick) brings all held lanes back when Auto is not running or lanes
        are off, and an expired record (until + ACCOUNT_HOLD_GRACE) while Auto runs; Codex M8 rules (confirmed rc 0, bounded)."""
        hold='/rt/lane-account-hold.json';files={};calls=[];rcs=[];logs=[]
        def ex(argv,timeout):
            if argv[0]=='ubus':return 1,''  # OP-L1: the interface state is unknown here
            calls.append(' '.join(argv));return (rcs.pop(0) if rcs else 0),''
        io={'runtime':'/rt','read':lambda p:files.get(p),'write':lambda p,t:files.__setitem__(p,t) or True,'exec':ex}
        on={'lanes':'1','lanes_auto':'6010'};clock=[1000.0]
        with patch.object(pair,'LANE_IO',io),patch.object(pair,'_log',side_effect=logs.append),\
             patch.object(pair.time,'time',side_effect=lambda:clock[0]):
            self.assertEqual(pair.lane_account_settle(on,True),[]);self.assertEqual(calls,[])
            files[hold]=json.dumps({'ovpnclient2':1200.0,'ovpnclient3':5000.0})
            self.assertEqual(pair.lane_account_settle(on,True),[]);self.assertEqual(calls,[],'the pause is not over: lane_verify_step owns it')
            clock[0]=1200.0+pair.ACCOUNT_HOLD_GRACE
            self.assertEqual(pair.lane_account_settle(on,True),['ovpnclient2']);self.assertEqual(calls,['ifup ovpnclient2'])
            self.assertEqual(json.loads(files[hold]),{'ovpnclient3':5000.0})
            self.assertTrue(any('ovpnclient2 brought back up (ifup rc 0): the hold expired' in l for l in logs),logs)
            self.assertEqual(pair.lane_account_settle(on,False),['ovpnclient3']);self.assertEqual(json.loads(files[hold]),{})
            self.assertTrue(any('ovpnclient3 brought back up (ifup rc 0): Auto is not running' in l for l in logs),logs)
            files[hold]=json.dumps({'ovpnclient4':9000.0})
            self.assertEqual(pair.lane_account_settle({'lanes':'0','lanes_auto':'6010'},True),['ovpnclient4'])
            self.assertTrue(any('ovpnclient4 brought back up (ifup rc 0): the lanes option is off' in l for l in logs),logs)
            files[hold]=json.dumps({'ovpnclient2':900.0});rcs[:]=[1]
            self.assertEqual(pair.lane_account_settle(on,False),[])
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':900.0,'errors':{'up':{'ovpnclient2':1}}})
            self.assertEqual(pair.lane_account_settle(on,False),['ovpnclient2']);self.assertEqual(json.loads(files[hold]),{})
            files[hold]=json.dumps({'ovpnclient2':900.0});rcs[:]=[1]*30;del calls[:]
            for _ in range(pair.ACCOUNT_HOLD_TRIES):pair.lane_account_settle(on,False)
            self.assertEqual(len(calls),pair.ACCOUNT_HOLD_TRIES);self.assertIn('ovpnclient2',json.loads(files[hold]),'OP-L1: not up, the record stays')
            pair.lane_account_settle(on,False);self.assertEqual(len(calls),pair.ACCOUNT_HOLD_TRIES,'paced: no try inside the retry gap')
            for _ in range(60):
                clock[0]+=pair.ACCOUNT_HOLD_RETRY_EVERY;pair.lane_account_settle(on,False)
            self.assertEqual(json.loads(files[hold]),{});self.assertEqual(len(calls),pair.ACCOUNT_HOLD_MAX,'no endless ifup')
            self.assertTrue(any('ifup failed %d times (rc 1, Auto is not running) and the interface is not up, the hold record is dropped'%pair.ACCOUNT_HOLD_MAX in l for l in logs),logs)
            files[hold]='not json';self.assertEqual(pair.lane_account_settle(on,False),[])
            io['exec']=lambda argv,timeout:(_ for _ in ()).throw(OSError('fork'));files[hold]=json.dumps({'ovpnclient2':900.0})
            self.assertEqual(pair.lane_account_settle(on,False),[])
            self.assertEqual(json.loads(files[hold]),{'ovpnclient2':900.0,'errors':{'up':{'ovpnclient2':1}}})


if __name__=='__main__':
    unittest.main()
