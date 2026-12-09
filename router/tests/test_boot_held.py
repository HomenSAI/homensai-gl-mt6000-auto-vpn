"""Power cut with a held journal (MT3000 sysrq-b, 31.10.2026, evidence-alpha13-powercut-held.json), Python line.

Before the cut Auto was on, the journal HELD-ON-RESERVE (OPERATOR-MANUAL), the pair session RUNNING. After the
boot the intent (RAM) is gone, the prepared router leaves the VPN clients down (vendor autostart off; the pair
starts them) and the guard refuses an empty device list (UNSAFE-GUARD-DEVICE). Before the fix the pair cleanup
failed on every pass, the journal stayed held and Start/boot resume was refused TRANSACTION-IN-PROGRESS forever.
Now the supervisor starts the pair's own clients, the journal settles without owner action and Start succeeds.
Lua counterpart: tests/lua/test_boot_held.lua.
"""
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import ExitStack
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import agent
import auto_control
import boot_resume
import native_switch as native
import pair_auto as pair
import retention_settings
from test_failure_matrix import Backend, TX
from test_key_gate import enforce

IDENTITY='b'*64


class Router(Backend):
    """The failure-matrix router with real tunnel devices: down after the boot, the guard refuses an empty list."""
    def __init__(self,rename=None):
        super().__init__()
        rename=rename or {}
        names={role:rename.get(self.selection[role]['interface'],self.selection[role]['interface']) for role in ('source','target')}
        self.up={name:False for name in names.values()}
        self.iface={self.selection[role]['id']:names[role] for role in ('source','target')}
        self.data['settings']['pair_auto_mode']=pair.MODE
    def devices(self):return sorted(name for name,up in self.up.items() if up)
    def guard(self,devices=None,control_revision=None):
        if devices is not None and not devices:raise native.Refused('UNSAFE-GUARD-DEVICE')
        super().guard(devices,control_revision)
    def health(self,identifier):return self.up.get(self.iface.get(identifier),False)
    def use_process_bindings(self,bindings):pass


class Fixture(unittest.TestCase):
    INTERFACES=dict(pair.INTERFACES)   # the pair state's two clients
    RENAME={}                          # fixture interface -> router interface
    OWNED=('wgclient1','ovpnclient1')
    PHASE='HELD-ON-RESERVE'
    STATE_PHASE='RUNNING'
    PROTECTED={}

    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(retention_settings,'configured_days',return_value=7))
        self.dir=Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for name,value in (('PERSIST',self.dir),('RUNTIME',self.dir),('JOURNAL',self.dir/'journal'),('STATE',self.dir/'status'),
                           ('CERT',self.dir/'cert'),('ATTEMPTS',self.dir/'attempts'),('PREPARE',self.dir/'prepare'),('JOURNAL_ALARM',self.dir/'journal-alarm')):
            self.stack.enter_context(patch.object(native,name,value))
            if name in ('RUNTIME','PERSIST'):
                for module in (agent,auto_control):self.stack.enter_context(patch.object(module,name,value))
        self.stack.enter_context(patch.object(native,'RETURN_PAUSE',0))
        self.stack.enter_context(patch.object(native,'STOP',False))
        self.stack.enter_context(patch.object(native,'clear_native_options',return_value=True))
        self.stack.enter_context(patch.object(native.uuid,'uuid4',return_value=MagicMock(hex=TX)))
        self.stack.enter_context(patch.object(native.time,'sleep',lambda s:None))
        self.b=Router(self.RENAME);self.before=self.b.current[:]
        self.ifup=[];self.ifdown=[];self.lines=[];self.live=dict(self.PROTECTED)
        self.rows=rows=[{'.name':name,'proto':proto,'auto':'0','disabled':'0'} for name,proto in self.INTERFACES.items()]
        pair._skip_logged.clear()
        def ubus(args,timeout=5):
            if args[0]=='ifdown':self.ifdown.append(args[1]);self.b.up[args[1]]=False;return b''
            return json.dumps({'up':self.b.up[args[2].rsplit('.',1)[1]],'pending':False}).encode()
        def ifup(argv,revision,timeout=20):
            native.require_control_revision(revision)  # Stop-fenced like the real dispatch
            self.ifup.append(argv[2]);self.b.up[argv[2]]=True
        for target,kwargs in ((pair,dict(network=lambda:[dict(r) for r in rows])),(pair,dict(normalized_network=lambda *a:IDENTITY)),
                              (pair,dict(configs=lambda *a:dict(self.live))),(pair,dict(quiet=lambda *a,**k:None)),(pair,dict(set_disabled=lambda *a,**k:None)),
                              (pair,dict(_log=self.lines.append)),(native,dict(command=ubus)),(native,dict(forward_dispatch=ifup))):
            for name,value in kwargs.items():self.stack.enter_context(patch.object(target,name,side_effect=value))
        # before the cut: the owner's manual switch held on the reserve inside a RUNNING pair session
        self.revision=auto_control.current_revision()
        value={'tx':TX,'phase':self.PHASE,'reason':'OPERATOR-MANUAL' if self.PHASE=='HELD-ON-RESERVE' else None,'before':self.before,
               'after':self.before[:-2]+[self.before[-1],self.before[-2]],'hash':self.b.fingerprint,
               'source':self.b.selection['source']['id'],'target':self.b.selection['target']['id'],
               'deadline':time.time()+60,'monotonic_deadline':None,'trial':False,'pid':None,'started':time.time(),
               'trial_nonce':self.b.data['settings']['native_trial'],'confirmed':time.time()}
        if self.PHASE=='HELD-ON-RESERVE':value['manual_request_id']='ab'*16
        native.journal_write(value);self.b.current=value['after'][:]
        state=dict(id='a'*32,phase=self.STATE_PHASE,ran=True,started=time.time()-600,revision=self.revision,network_identity=IDENTITY,
                   interfaces=dict(self.INTERFACES),protected=dict(self.PROTECTED),owned=list(self.OWNED),
                   before_flags={name:'0' for name in self.INTERFACES},process_bindings=None,order=self.before,policy_hash=self.b.fingerprint)
        if self.STATE_PHASE=='HELD':state['recovery_error']='UNSAFE-GUARD-DEVICE'
        pair.save(state)
        boot_resume.remember(self.dir,now=time.time()-900)
        # the boot: RAM empty (no intent, a new revision), no guard; the tunnels are already down
        (self.dir/'auto-control-revision.json').unlink()
        self.stack.enter_context(patch.object(native,'Linux',return_value=self.b))
        self.stack.enter_context(patch('speed_pause.public',return_value={}))
        self.stack.enter_context(patch('speed_pause.gate',side_effect=self.stop_loop))
        self.stack.enter_context(patch('preparation_control.auto_blocker',return_value=None))
        self.stack.enter_context(patch('preparation_control.auto_prepare',return_value={}))

    def stop_loop(self,name):
        native.STOP=True;return True  # the first loop pass ends serve(): only the boot recovery is under test

    def state(self):return json.loads(native.STATE.read_text())

    def start(self):return auto_control.start(control_revision=auto_control.current_revision(),request_source='programmatic')


class BootHeld(Fixture):

    def test_control_without_the_revive_the_journal_stays_held_and_start_is_refused(self):
        with patch.object(pair,'ensure_devices',return_value=None),patch.object(pair,'boot_devices',return_value=None):
            native.serve()
            for _ in range(5):native.STOP=False;pair.recover(self.b)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')
        # a12-40: the held finish without a tunnel device no longer raises UNSAFE-GUARD-DEVICE (no guard, logged); the pair still waits
        self.assertEqual(self.state()['blockers'],['PAIR-RECOVERY-REQUIRED'])
        self.assertEqual(self.start()['blockers'],['TRANSACTION-IN-PROGRESS'])

    def test_boot_recovery_starts_the_pair_clients_settles_the_journal_and_start_succeeds(self):
        native.serve()
        self.assertEqual(self.ifup,['ovpnclient1','wgclient1'],'the pair started its own two clients')
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason']),('ROLLED-BACK','PAIR-STOPPED'))
        self.assertEqual(self.b.current,self.before)
        self.assertEqual(pair.read_state()['phase'],'STOPPED')
        # R4 (08.11.2026): the recovery releases them by the owner's Stop rule (Option A); both were enabled before Auto ('0'),
        # so they stay up (before: both stopped, "the state before the session")
        self.assertEqual(self.ifdown,[],'the LAN keeps its tunnels')
        self.assertNotEqual(self.b.guarded,'full')
        native.STOP=False
        self.assertTrue(self.start()['accepted'])
        self.assertEqual(pair.intent()['mode'],'on')

    def test_boot_resume_waits_for_the_supervisor_and_survives_an_ntp_step(self):
        # the supervisor has not settled the journal yet when the boot resume first presses Start
        mono=[40.0];slept=[]
        def sleep(seconds):
            slept.append(seconds);mono[0]+=seconds
            if len(slept)==2:
                native.STOP=False;pair.recover(self.b)  # the supervisor's pass: revive + cleanup
        real=time.time
        with patch.object(boot_resume.time,'time',side_effect=lambda:real()+(4*3600 if slept else 0)):
            result=boot_resume.run(self.dir,self.dir,sleep=sleep,uptime=40.0,clock=lambda:mono[0])
        # P5 (plug-cut test 09.11.2026): no supervisor runs the queued pair start in this test, so its session never begins: the
        # accepted Start is watched for the window and ends FAILED / AUTO-RESUME-UNCONFIRMED - never RESUMED without the proof,
        # never pressed a second time while the intent is on
        self.assertEqual(result,'FAILED')
        row=json.loads((self.dir/boot_resume.STATE).read_text())
        self.assertEqual((row['state'],row['code'],row['attempts']),('FAILED','AUTO-RESUME-UNCONFIRMED',3))
        self.assertEqual(pair.intent()['mode'],'on')

    def test_a_changed_profile_definition_is_not_acted_on(self):
        state=pair.read_state();state['protected']={'wireguard':'a','ovpnclient':'b'};pair.save(state)
        self.live.update(wireguard='changed',ovpnclient='b')
        native.serve()
        self.assertEqual(self.ifup,[])
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')
        self.assertIn('PAIR-RECOVERY-REVIVE-SKIPPED: PAIR-EXTERNAL-CONFIG-CHANGE',self.lines)

    def test_a_disabled_or_foreign_row_is_never_started(self):
        self.rows[0]['disabled']='1';self.rows[1]['proto']='static'
        native.serve()
        self.assertEqual(self.ifup,[])
        self.assertTrue(any('PAIR-PROFILES-UNVERIFIED' in line for line in self.lines),self.lines)

    def test_a_client_that_never_comes_up_is_bounded(self):
        clock=[0.0]
        def tick(seconds):clock[0]+=seconds
        with patch.object(native,'forward_dispatch',side_effect=lambda argv,revision,timeout=20:self.ifup.append(argv[2])),\
             patch.object(pair.time,'monotonic',side_effect=lambda:clock[0]),patch.object(pair.time,'sleep',side_effect=tick):
            native.serve()
            for _ in range(5):native.STOP=False;pair.recover(self.b)
        self.assertEqual(self.ifup,['ovpnclient1','wgclient1'],'one attempt per client inside the revive pause')
        self.assertLessEqual(clock[0],pair.DEVICE_WAIT*6+12)
        self.assertNotEqual(self.b.guarded,'full','the LAN is never blocked while waiting')
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def test_owner_decision_extension_supervisor_restart_resumes_unless_stopped(self):
        ids=iter('%032x'%n for n in range(1,100))
        self.stack.enter_context(patch.object(native.uuid,'uuid4',side_effect=lambda:MagicMock(hex=next(ids))))
        native.serve()
        first=json.loads((self.dir/boot_resume.SUPERVISOR).read_text())['id']
        native.STOP=False
        self.assertTrue(self.start()['accepted']);self.assertEqual(pair.intent()['mode'],'on')
        # kill -9 in idle: procd restarts the supervisor; its recovery fences the intent and writes a fresh token
        native.STOP=False;native.serve()
        self.assertEqual(pair.intent()['mode'],'off')
        self.assertNotEqual(json.loads((self.dir/boot_resume.SUPERVISOR).read_text())['id'],first)
        native.STOP=False
        boot_resume.watch(self.dir,self.dir,sleep=lambda s:None,handled=first,rounds=1)
        self.assertEqual(pair.intent()['mode'],'on','the monitor resumed the owner Auto')
        handled=json.loads((self.dir/boot_resume.STATE).read_text())['supervisor']
        # a deliberate Stop, then another kill: Auto stays off
        native.stop_latch(None)
        native.STOP=False;native.serve()
        native.STOP=False
        boot_resume.watch(self.dir,self.dir,sleep=lambda s:None,handled=handled,rounds=1)
        self.assertEqual(json.loads((self.dir/boot_resume.STATE).read_text())['code'],'AUTO-RESUME-STOPPED')
        self.assertEqual(pair.intent()['mode'],'off')


class VariantC(Fixture):
    """Owner decision 01.11.2026 (variant C): healthy clients kept across the boot cleanup for the boot resume Start.
    Lua counterpart: the variant C tests of tests/lua/test_boot_held.lua."""

    def setUp(self):
        super().setUp()
        self.uptime=[40.0]
        self.stack.enter_context(patch.object(pair,'_uptime',side_effect=lambda:self.uptime[0]))
        self.stack.enter_context(patch.object(pair,'interface_up',side_effect=lambda name:self.b.up.get(name,False)))

    def test_boot_cleanup_keeps_the_healthy_clients_and_the_guard(self):
        native.serve()
        self.assertEqual(self.ifup,['ovpnclient1','wgclient1'])
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason']),('ROLLED-BACK','PAIR-STOPPED'),'the route is restored as before')
        self.assertEqual(self.b.current,self.before)
        state=pair.read_state()
        self.assertEqual(state['phase'],'STOPPED')
        self.assertEqual(self.ifdown,[],'kept for the boot resume Start')
        self.assertEqual((state['kept'],state['kept_flags']),(['wgclient1','ovpnclient1'],{'wgclient1':'0','ovpnclient1':'0'}))
        self.assertEqual(self.b.guarded,'vpn-only','the guard stays')
        self.assertIn('BOOT-RECOVERY-STEP: pair cleanup kept wgclient1 ovpnclient1 at 40.0',self.lines)
        native.STOP=False
        self.assertTrue(self.start()['accepted'])

    def test_the_next_start_adopts_the_kept_clients(self):
        native.serve()
        old=pair.read_state()
        selection={'process_bindings':None,'order':self.before,'hash':self.b.fingerprint,
                   'source':{'id':'s','interface':'wgclient1'},'target':{'id':'t','interface':'ovpnclient1'}}
        with patch.object(pair,'preflight',return_value=selection),patch('pair_interfaces.selection',return_value=dict(self.INTERFACES)),\
             patch('pair_policy.proof',return_value=None),patch.object(pair,'require_running'),patch.object(pair,'client_down',side_effect=lambda n:not self.b.up[n]):
            state=pair.begin(self.b,self.b.data['settings'],{'id':'c'*32,'revision':self.revision})
        self.assertNotEqual(state['id'],old['id']);self.assertNotIn('kept',state)
        self.assertEqual(state['owned'],['wgclient1','ovpnclient1'],'still owned: a later Stop returns them')
        self.assertEqual(state['before_flags'],{'wgclient1':'0','ovpnclient1':'0'})
        self.assertEqual(self.ifup,['ovpnclient1','wgclient1'],'no second ifup')

    def test_a_key_on_the_idle_reserve_does_not_stop_the_start(self):
        # owner 05.11.2026: the primary carries the traffic here, the Lua twin in test_boot_held.lua
        native.serve()
        old=pair.read_state();self.assertIn('kept',old)
        enforce(self,self.dir,self.b.selection['target']['id'])
        with patch.object(pair,'preflight',return_value=dict(self.b.selection,process_bindings=None)),patch('pair_interfaces.selection',return_value=dict(self.INTERFACES)),\
             patch.object(pair,'require_running'),patch.object(pair,'client_down',side_effect=lambda n:not self.b.up[n]):
            state=pair.begin(self.b,self.b.data['settings'],{'id':'c'*32,'revision':auto_control.current_revision()})
        self.assertNotEqual(state['id'],old['id']);self.assertEqual(state['owned'],['wgclient1','ovpnclient1'])

    def test_an_unaccepted_key_refuses_the_start_and_the_kept_clients_go_as_after_any_failed_resume(self):
        # review 05.11.2026, the Lua twin in test_boot_held.lua
        native.serve()
        old=pair.read_state();self.assertIn('kept',old)
        enforce(self,self.dir,self.b.selection['source']['id'])
        native.STOP=False
        self.assertTrue(self.start()['accepted'])
        request=pair.intent()
        revision=auto_control.current_revision()
        with patch.object(pair,'preflight',return_value=dict(self.b.selection,process_bindings=None)):
            self.assertTrue(pair.tick(self.b,self.b.data['settings'],revision))
        row=pair.intent()
        self.assertEqual((row['mode'],row['failed_request_id'],row['failure_code']),('off',request['id'],'SERVER-KEY-UNACCEPTED'))
        self.assertEqual(pair.read_state()['id'],old['id'],'no new session');self.assertIn('kept',pair.read_state());self.assertEqual(self.ifdown,[])
        agent.atomic_json(self.dir/boot_resume.STATE,{'state':'FAILED'})
        pair.tick(self.b,self.b.data['settings'],revision)
        # Option A (07.11.2026): released by the rule of an owner Stop - both were enabled before (kept_flags '0'): they stay up
        state=pair.read_state()
        self.assertNotIn('kept',state);self.assertEqual(self.ifdown,[],'never stopped: the LAN keeps its tunnels')
        self.assertEqual((state['owned'],sorted(state['clients_kept'])),([],['ovpnclient1','wgclient1']))

    def test_no_marker_a_newer_stop_or_a_client_down_releases_by_the_stop_rule(self):
        # R4 (08.11.2026): no keep for a Start - the recovery releases like the owner's Stop (Option A): both enabled before
        # Auto, so neither is stopped; before, both were stopped by the old full release
        for case in ('no-marker','stop','down'):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                if case=='no-marker':(self.dir/boot_resume.MARKER).unlink()
                if case=='stop':agent.atomic_json(self.dir/'native-stop.json',{'requested':time.time(),'trial':None})
                if case=='down':self.stack.enter_context(patch.object(pair,'interface_up',side_effect=lambda name:name!='ovpnclient1'))
                native.serve()
                state=pair.read_state()
                self.assertEqual(state['phase'],'STOPPED');self.assertNotIn('kept',state)
                self.assertEqual(self.ifdown,[])
                self.assertEqual((state['owned'],sorted(state['clients_kept'])),([],['ovpnclient1','wgclient1']))
                self.assertIsNone(self.b.guarded)

    def test_without_the_start_the_kept_clients_are_released(self):
        for case in ('expiry','stop','failed'):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                native.serve()
                self.assertEqual(len(pair.read_state()['kept']),2)
                settings=self.b.data['settings']
                self.assertFalse(pair.tick(self.b,settings,auto_control.current_revision()),'kept while the Start is still coming')
                self.assertEqual(self.ifdown,[])
                if case=='expiry':self.uptime[0]+=pair.KEEP_SECONDS
                if case=='stop':agent.atomic_json(self.dir/'native-stop.json',{'requested':time.time(),'trial':None})
                if case=='failed':agent.atomic_json(self.dir/boot_resume.STATE,{'state':'FAILED'})
                self.assertTrue(pair.tick(self.b,settings,auto_control.current_revision()))
                state=pair.read_state()
                # Option A (07.11.2026): kept_flags '0' - the owner had both enabled: they stay up, ownership ends, the guard goes
                self.assertEqual(self.ifdown,[]);self.assertNotIn('kept',state);self.assertEqual(state['phase'],'STOPPED')
                self.assertEqual((state['owned'],sorted(state['clients_kept'])),([],['ovpnclient1','wgclient1']))
                self.assertEqual(self.state()['vpn_up'],True);self.assertEqual(sorted(self.state()['clients_kept']),['ovpnclient1','wgclient1'])
                self.assertIsNone(self.b.guarded)

    def test_the_kept_fields_are_validated(self):
        state=pair.read_state()
        state.update(kept=['wgclient1'],kept_flags={'wgclient1':'0'},kept_at=1.0)
        pair.save(state)
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()  # RUNNING
        state['phase']='STOPPED';state['kept_flags']={'wgclient1':'2'};pair.save(state)
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()
        state['kept_flags']={'wgclient1':'1'};pair.save(state)
        self.assertEqual(pair.read_state()['kept_flags'],{'wgclient1':'1'})


class VariantD(Fixture):
    """Owner decision 01.11.2026 (variant D): a completed switch on the reserve is handed over to the boot resume Start.
    Lua counterpart: the variant D tests of tests/lua/test_boot_held.lua."""

    def setUp(self):
        super().setUp()
        import pair_policy
        self.policy=pair_policy
        self.uptime=[40.0];self.primary_ok=False
        pair.handover_log_reset()
        self.stack.enter_context(patch.object(pair,'_uptime',side_effect=lambda:self.uptime[0]))
        self.stack.enter_context(patch.object(pair,'interface_up',side_effect=lambda name:self.b.up.get(name,False)))
        # the held journal of a pair session (pair_transition), traffic on the reserve
        sel=self.b.selection
        journal=native.journal_read()
        ctx=pair_policy.transition(sel,self.before,'target')
        journal.update(pair_transition=ctx,after=pair_policy.desired_order(ctx,self.before,'target'))
        native.journal_write(journal);self.b.current=journal['after'][:];self.held=journal
        state=pair.read_state();state['policy_roles']=pair_policy.proof(sel);pair.save(state)
        source,target=sel['source']['id'],sel['target']['id']
        def health(identifier):
            if identifier==target:return self.b.up[self.b.iface[target]]
            return self.primary_ok and self.b.up[self.b.iface[source]]
        self.b.health=health
        self.b.recovery_ready=lambda identifier,settings:health(identifier) is True
        self.b.attest_policy=lambda selection=None:{'verified':self.b.current==self.held['after'] or self.b.current==self.before,
            'role':pair_policy.role(pair_policy.proof(sel),self.b.current),'kernel_fingerprint':'f'*64,'order':self.b.current[:],
            'policy_hash':self.b.fingerprint,'time':time.time()}

    def begin(self):
        selection=dict(self.b.selection,process_bindings=None)
        with patch.object(pair,'preflight',return_value=selection),patch('pair_interfaces.selection',return_value=dict(self.INTERFACES)),\
             patch.object(pair,'require_running'),patch.object(pair,'client_down',side_effect=lambda n:not self.b.up[n]):
            return pair.begin(self.b,self.b.data['settings'],{'id':'c'*32,'revision':auto_control.current_revision()})

    def test_the_held_reserve_is_handed_over_and_the_start_adopts_it(self):
        native.serve()
        old=pair.read_state();held=native.journal_read()
        self.assertEqual(old['phase'],'STOPPED');self.assertEqual(old['handover']['tx'],held['tx'])
        self.assertEqual(old['handover']['order'],self.before)
        self.assertEqual((held['phase'],held['reason']),('HELD-ON-RESERVE','OPERATOR-MANUAL'),'the journal is untouched until the Start')
        self.assertEqual(self.b.current,self.held['after'],'traffic stays on the reserve');self.assertEqual(self.b.guarded,'vpn-only')
        self.assertEqual(self.ifdown,[])
        self.assertTrue(pair.tick(self.b,self.b.data['settings'],auto_control.current_revision()),'waits, touches nothing')
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')
        native.STOP=False
        self.assertTrue(self.start()['accepted'],'Start accepted without the primary proof')
        state=self.begin()
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason'],journal['tx']),('COMMITTED','BOOT-RESERVE-ADOPTED',held['tx']))
        self.assertEqual(journal['boot_adopted']['session'],state['id'])
        self.assertEqual((journal['boot_adopted']['from_phase'],journal['boot_adopted']['from_reason']),('HELD-ON-RESERVE','OPERATOR-MANUAL'))
        self.assertNotIn('manual_request_id',journal)
        self.assertEqual(state['order'],self.before,'the old session order');self.assertEqual(state['owned'],['wgclient1','ovpnclient1'])
        self.assertNotIn('handover',pair.read_state())
        self.assertEqual(self.b.current,self.held['after']);self.assertEqual(self.ifup,['ovpnclient1','wgclient1'],'no second ifup')

    def test_a127_the_start_adopts_with_the_live_kernel_proof_not_the_preflight_selection(self):
        """a12-7 (MT3000 plug P3 on alpha12-6, read-only probe 11.11.2026 00:53): attest_policy(preflight selection) fails
        static-source-binding:None on the router (choose() has no live kernel bindings) while attest_policy() of the live selection
        verifies role target. begin()'s adoptable() used the first: handover, BOOT-RESERVE-UNVERIFIED, release, handover... for the
        whole resume window. Red before: the Start was refused BOOT-RESERVE-UNVERIFIED."""
        live=self.b.attest_policy
        def attest(selection=None):
            if selection is not None and not all(isinstance(selection.get(r,{}).get('kernel_binding'),dict) for r in ('source','target')):
                return {'verified':False,'repairable_missing':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'static-source-binding:None'}
            return dict(live(selection),profile_id=self.held['target'],policy_hash=self.held['hash'])
        self.b.attest_policy=attest
        native.serve()
        self.assertIn('handover',pair.read_state())
        native.STOP=False
        self.assertTrue(self.start()['accepted'])
        state=self.begin()
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason']),('COMMITTED','BOOT-RESERVE-ADOPTED'))
        self.assertEqual(journal['boot_adopted']['session'],state['id'])

    def test_a127_a_live_proof_of_another_policy_or_reserve_is_not_adopted(self):
        for key,value in (('policy_hash','f'*64),('profile_id','openvpn:9_9')):
            with self.subTest(key=key):
                self.tearDown();self.setUp()
                live=self.b.attest_policy
                self.b.attest_policy=lambda selection=None,k=key,v=value,live=live:dict(live(selection),**{k:v})
                native.serve()
                self.assertIn('handover',pair.read_state())
                native.STOP=False
                self.assertTrue(self.start()['accepted'])
                with self.assertRaisesRegex(ValueError,'BOOT-RESERVE-UNVERIFIED'):self.begin()

    def test_today_s_path_when_the_reserve_or_kernel_is_not_proven_the_primary_is_or_no_marker(self):
        for case in ('reserve-down','kernel','primary-proven','no-marker'):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                if case=='reserve-down':self.b.health=lambda identifier:False
                if case=='kernel':self.b.attest_policy=lambda selection=None:{'verified':False,'role':None}
                if case=='primary-proven':self.primary_ok=True
                if case=='no-marker':(self.dir/boot_resume.MARKER).unlink()
                with patch.object(native,'finish_committed',return_value=False):native.serve()
                state=pair.read_state()
                self.assertNotIn('handover',state);self.assertEqual(state['phase'],'HELD')
                self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')

    def test_a_reserve_that_fails_the_fresh_check_at_start_falls_back(self):
        native.serve()
        self.assertIn('handover',pair.read_state())
        self.b.health=lambda identifier:False
        with self.assertRaisesRegex(ValueError,'BOOT-RESERVE-UNVERIFIED'):self.begin()
        state=pair.read_state()
        self.assertEqual(state['phase'],'HELD');self.assertNotIn('handover',state)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE','not adopted')

    def test_a_key_on_the_idle_primary_lets_the_start_adopt_the_reserve(self):
        # owner 05.11.2026: the reserve carries the traffic, it is the channel that must be clean; no return onto the primary
        sel=self.b.selection
        native.serve()
        held=native.journal_read();self.assertIn('handover',pair.read_state())
        enforce(self,self.dir,sel['source']['id'])
        native.STOP=False
        self.assertTrue(self.start()['accepted'])
        state=self.begin()
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason'],journal['tx']),('COMMITTED','BOOT-RESERVE-ADOPTED',held['tx']))
        self.assertEqual(state['phase'],'RUNNING');self.assertEqual(self.b.current,self.held['after'],'the traffic stays on the reserve')
        self.assertIn('selected_policy',state,'the route is proved: no BLOCKED first pass')
        self.assertEqual(native.key_unaccepted(journal['source']),'SERVER-KEY-UNACCEPTED','the gate of a return still stands')

    def test_an_unaccepted_key_the_boot_resume_starts_nothing_and_the_code_is_visible(self):
        # review 05.11.2026: the resume's Start meets the same refusal as the owner's; no exception for a power cut. Owner
        # 05.11.2026: the channel that counts is the reserve that carries the traffic
        sel=self.b.selection
        for changed in (sel['target']['id'],):
            with self.subTest(changed=changed):
                self.tearDown();self.setUp()
                native.serve()
                held=native.journal_read();self.assertIn('handover',pair.read_state())
                enforce(self,self.dir,changed)
                native.STOP=False
                ups=list(self.ifup);guards=self.b.guarded
                clock=[0.0]
                def sleep(seconds):
                    clock[0]+=seconds
                    with patch.object(pair,'preflight',return_value=dict(sel,process_bindings=None)):
                        pair.tick(self.b,self.b.data['settings'],auto_control.current_revision())
                state=boot_resume._resume(self.dir,self.dir,sleep,lambda:clock[0],boot_resume.WINDOW,'boot')[0]
                self.assertEqual(state,'FAILED')
                row=json.loads((self.dir/boot_resume.STATE).read_text())
                # the last code: the key, or TRANSACTION-IN-PROGRESS once the failed Start released the handover (HOR-1a: at
                # once, today's path decides; Lua: the same test)
                self.assertEqual(row['state'],'FAILED');self.assertIn(row['code'],('SERVER-KEY-UNACCEPTED','TRANSACTION-IN-PROGRESS'))
                self.assertEqual(pair.intent()['failure_code'],'SERVER-KEY-UNACCEPTED');self.assertEqual(pair.intent()['mode'],'off')
                journal=native.journal_read()
                self.assertEqual((journal['phase'],journal['tx']),('HELD-ON-RESERVE',held['tx']),'not adopted')
                self.assertEqual(self.b.current,self.held['after'],'the traffic stays')
                self.assertEqual(self.b.guarded,guards,'the guard stays');self.assertEqual(self.ifup,ups,'no client started')
                pair.tick(self.b,self.b.data['settings'],auto_control.current_revision())
                state=pair.read_state()
                self.assertNotIn('handover',state);self.assertEqual(state['phase'],'HELD','the failed resume releases it, as every failed resume')

    def test_stop_failed_resume_or_expiry_release_the_handover(self):
        for case in ('stop','failed','expiry'):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                native.serve()
                self.assertIn('handover',pair.read_state())
                if case=='stop':agent.atomic_json(self.dir/'native-stop.json',{'requested':time.time(),'trial':None})
                if case=='failed':agent.atomic_json(self.dir/boot_resume.STATE,{'state':'FAILED'})
                if case=='expiry':self.uptime[0]+=pair.HANDOVER_KEEP
                self.assertTrue(pair.tick(self.b,self.b.data['settings'],auto_control.current_revision()))
                state=pair.read_state()
                self.assertNotIn('handover',state);self.assertEqual(state['phase'],'HELD')
                native.STOP=False
                self.assertEqual(self.start()['blockers'],['TRANSACTION-IN-PROGRESS'])

    def test_interrupted_switch_never_and_start_accepts_only_the_handed_over_journal(self):
        journal=dict(self.held,phase='WAIT-CLIENT')
        self.assertFalse(pair.boot_handover(self.b,pair.read_state(),journal,self.policy.metadata(journal)))
        native.serve()
        state=pair.read_state()
        self.assertTrue(pair.handover_matches(state,native.journal_read()))
        self.assertFalse(pair.handover_matches(state,dict(native.journal_read(),tx='9'*32)))
        self.assertFalse(pair.handover_matches(state,dict(native.journal_read(),phase='WAIT-CLIENT')))

    # 01.11.2026 (MT3000 beta3 cut: no handover, no reason): bounded retry on every cleanup pass, each refusal logged once
    def refusals(self):
        return [m.group(1) for m in (re.match('^BOOT-RECOVERY-STEP: handover refused (.*) at ',l) for l in self.lines) if m]

    def cleanup_pass(self,seconds):
        self.uptime[0]+=seconds
        pair.tick(self.b,self.b.data['settings'],auto_control.current_revision())

    def test_retry_the_reserve_not_healthy_at_the_first_pass_is_handed_over_later(self):
        probe=self.b.health;ready=[False];target=self.b.selection['target']['id']
        self.b.health=lambda identifier:None if identifier==target and not ready[0] else probe(identifier)
        with patch.object(native,'finish_committed',return_value=False):
            native.serve()
            self.assertNotIn('handover',pair.read_state())
            for _ in range(3):self.cleanup_pass(2)
            self.assertEqual(self.refusals(),['RESERVE-HEALTH UNKNOWN'],'one line per reason, not per pass')
            ready[0]=True
            self.cleanup_pass(2)
        state=pair.read_state()
        self.assertEqual(state['phase'],'STOPPED');self.assertIn('handover',state)
        self.assertEqual(json.loads((self.dir/pair.HANDOVER_FILE).read_text())['state'],'handed')

    def test_a125_primary_grace_then_the_first_working_channel(self):
        """a12-5 bounded wait (MT3000 plug P3 on alpha12-4, cycle 1: PRIMARY-PROVEN, then the damped return hold, Auto back only at
        351 s): a proven primary refuses the handover only for PRIMARY_GRACE s from the first check; after it the proven reserve is
        handed over. The marker keeps the history of the refusal reasons (bounded) over the rewrites."""
        probe=self.b.health;ready=[False];target=self.b.selection['target']['id']
        self.b.health=lambda identifier:None if identifier==target and not ready[0] else probe(identifier)
        with patch.object(native,'finish_committed',return_value=False):
            native.serve()                                        # first check at uptime 40: the reserve not proven yet
            self.primary_ok=True;ready[0]=True
            self.cleanup_pass(2)                                  # inside the grace: the proven primary still wins
            self.assertNotIn('handover',pair.read_state())
            self.cleanup_pass(pair.PRIMARY_GRACE-10)
            self.assertNotIn('handover',pair.read_state())
            self.assertEqual(self.refusals(),['RESERVE-HEALTH UNKNOWN','PRIMARY-PROVEN'])
            self.cleanup_pass(10)                                 # the grace is over: the first working channel is kept
        state=pair.read_state()
        self.assertEqual(state['phase'],'STOPPED');self.assertIn('handover',state)
        marker=json.loads((self.dir/pair.HANDOVER_FILE).read_text())
        self.assertEqual(marker['state'],'handed');self.assertEqual(marker['first'],40.0)
        self.assertEqual(marker['history'],[{'reason':'RESERVE-HEALTH UNKNOWN','at':40.0},{'reason':'PRIMARY-PROVEN','at':42.0}])
        self.assertEqual((marker['reason'],marker['reason_at']),('PRIMARY-PROVEN',42.0))

    def test_a126_a_kernel_refusal_names_the_failing_check(self):
        """a12-6 (MT3000 plug P3 #1 on alpha12-5: 'KERNEL KERNEL-POLICY-UNVERIFIED' from uptime 77 s for 10 min, the only reason in
        the history and no log of which check): the reason carries attest_policy's site; a proof without one reads as before."""
        self.b.attest_policy=lambda selection=None:{'verified':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'diag:VENDOR-WORKER-BUSY'}
        with patch.object(native,'finish_committed',return_value=False):native.serve()
        self.assertEqual(self.refusals(),['KERNEL KERNEL-POLICY-UNVERIFIED@diag:VENDOR-WORKER-BUSY'])
        marker=json.loads((self.dir/pair.HANDOVER_FILE).read_text())
        self.assertEqual(marker['history'],[{'reason':'KERNEL KERNEL-POLICY-UNVERIFIED@diag:VENDOR-WORKER-BUSY','at':40.0}])

    def kernel_world(self,graph,applied,busy=False):
        """a12-6: the MT3000 boot state of plug P3 - the stock route-policy graph is missing until backend.apply() rebuilds it."""
        verified=self.b.attest_policy
        self.b.attest_policy=lambda selection=None:(verified(selection) if graph[0] else
                                                    {'verified':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'prerouting'})
        def apply(write_command=None):
            applied.append(list(self.b.current));graph[0]=True
        self.b.apply=apply
        # the two backend methods of native_switch.Linux (their own test: test_kernel_policy test_a126_linux_boot_kernel_unrouted_and_rebuild)
        self.b.boot_kernel_unrouted=lambda:not graph[0] and not busy
        self.b.boot_rebuild=lambda:self.b.apply()
        return []


    def test_a126_the_missing_kernel_graph_is_rebuilt_once_then_the_reserve_is_handed_over(self):
        """a12-6 root cause (MT3000 plug P3 #1/#2 on alpha12-5, read-only probes at uptime 91/153/214 s): after the cold boot the
        mangle table had no route-policy graph; nothing rebuilt it while the journal was held on the reserve, so the handover was
        refused KERNEL-POLICY-UNVERIFIED for ~560 s. Now the boot handover rebuilds the stock graph of the committed (reserve)
        order once and hands over in the same pass. Red before: refused for good, no rebuild."""
        graph=[False];applied=[]
        with ExitStack() as stack:
            for p in self.kernel_world(graph,applied):stack.enter_context(p)
            stack.enter_context(patch.object(native,'finish_committed',return_value=False))
            native.serve()
        self.assertEqual(applied,[self.held['after']],'one rebuild, the reserve order unchanged')
        self.assertTrue(any(l.startswith('BOOT-RECOVERY-STEP: pair cleanup rebuilt the missing kernel route policy on the reserve') for l in self.lines),self.lines)
        state=pair.read_state()
        self.assertEqual(state['phase'],'STOPPED');self.assertIn('handover',state)
        self.assertEqual(json.loads((self.dir/pair.HANDOVER_FILE).read_text())['state'],'handed')
        self.assertEqual(self.refusals(),[],'handed over in the pass that rebuilt the graph')

    def test_a126_the_rebuild_is_tried_once_per_boot_and_never_over_a_routed_or_busy_kernel(self):
        # a routed graph (here one the attestation refuses) is never overwritten
        graph=[True];applied=[]
        with ExitStack() as stack:
            for p in self.kernel_world(graph,applied):stack.enter_context(p)
            stack.enter_context(patch.object(native,'finish_committed',return_value=False))
            self.b.attest_policy=lambda selection=None:{'verified':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'route-policy'}
            native.serve()
        self.assertEqual(applied,[]);self.assertEqual(self.refusals(),['KERNEL KERNEL-POLICY-UNVERIFIED@route-policy'])
        # the vendor lock busy: not now; a rebuild that does not help is not repeated in this boot
        self.tearDown();self.setUp()
        graph=[False];applied=[]
        with ExitStack() as stack:
            for p in self.kernel_world(graph,applied,busy=True):stack.enter_context(p)
            stack.enter_context(patch.object(native,'finish_committed',return_value=False))
            native.serve()
        self.assertEqual(applied,[])
        self.tearDown();self.setUp()
        graph=[False];applied=[]
        with ExitStack() as stack:
            for p in self.kernel_world(graph,applied):stack.enter_context(p)
            stack.enter_context(patch.object(native,'finish_committed',return_value=False))
            self.b.apply=lambda write_command=None:applied.append('no graph')  # rtp2.sh built nothing
            native.serve()
            for _ in range(3):self.cleanup_pass(2)
        self.assertEqual(applied,['no graph'],'once per boot')
        self.assertEqual(self.refusals(),['KERNEL KERNEL-POLICY-UNVERIFIED@prerouting'])
        self.assertNotIn('handover',pair.read_state())

    def test_a128_a_held_reserve_keeps_the_handover_path_no_early_fast_boot(self):
        # a12-8: the fast boot runs at the supervisor start for a settled journal only; a held reserve keeps the a12-6 boot rebuild
        with patch.object(pair,'boot_fast_carry') as carry,patch.object(native,'finish_committed',return_value=False):native.serve()
        carry.assert_not_called()

    def test_a125_hold_reserve_and_a_dead_primary_are_unchanged_by_the_grace(self):
        with patch.object(native,'finish_committed',return_value=False):native.serve()
        self.assertIn('handover',pair.read_state(),'a dead primary: handed over at the first check, no grace wait')

    def test_a125_history_is_bounded_and_a_repeat_adds_nothing(self):
        marker={}
        for i in range(pair.HANDOVER_HISTORY+3):marker['history']=pair._history_add(marker,'R%d'%i,float(i))
        self.assertEqual([x['reason'] for x in marker['history']],['R%d'%i for i in range(3,pair.HANDOVER_HISTORY+3)])
        self.assertEqual(pair._history_add(marker,'R%d'%(pair.HANDOVER_HISTORY+2),99.0),marker['history'])
        self.assertEqual(pair._history_add({'history':'junk'},'X',1.0),[{'reason':'X','at':1.0}])

    def test_retry_the_primary_client_still_connecting_does_not_block(self):
        self.stack.enter_context(patch.object(pair,'interface_up',side_effect=lambda name:name!='wgclient1'))
        native.serve()
        state=pair.read_state()
        self.assertIn('handover',state);self.assertEqual(state['kept'],['wgclient1','ovpnclient1'])

    def test_hor1a_the_retry_goes_on_past_the_old_60_s_for_the_resume_window(self):
        # PC power-cut matrix 10.11.2026 (HOR-1a): HANDOVER_WAIT=60 s refused the handover for good although the reserve became
        # usable later (vendor settling 150 s); every resume Start got TRANSACTION-IN-PROGRESS for the hour and after it
        probe=self.b.health;ready=[False];target=self.b.selection['target']['id']
        self.b.health=lambda identifier:False if identifier==target and not ready[0] else probe(identifier)
        with patch.object(native,'finish_committed',return_value=False):
            native.serve()
            for _ in range(8):self.cleanup_pass(10)
            marker=json.loads((self.dir/pair.HANDOVER_FILE).read_text())
            self.assertEqual(marker['state'],'waiting','still waiting after 80 s')
            self.assertEqual(marker['reason'],'RESERVE-HEALTH false','MT3000 P3: the refusal reason is kept in the RAM marker')
            ready[0]=True
            self.cleanup_pass(2)
        state=pair.read_state()
        self.assertEqual(state['phase'],'STOPPED');self.assertIn('handover',state)
        self.assertEqual(self.refusals(),['RESERVE-HEALTH false'],'one line per reason, no WAIT-OVER')
        native.STOP=False
        self.assertTrue(self.start()['accepted'])

    def test_hor1a_past_the_boot_window_while_the_boot_resume_still_presses(self):
        cases=((('WAITING','TRANSACTION-IN-PROGRESS','boot'),True),(('FAILED','TRANSACTION-IN-PROGRESS','boot'),True),
               (('SKIPPED','AUTO-RESUME-STOPPED','boot'),False),(('FAILED','TRANSACTION-IN-PROGRESS','supervisor-restart'),False),
               (('FAILED','JOURNAL-INTEGRITY-FAILED','boot'),False))
        for (row,want) in cases:
            with self.subTest(row=row):
                self.tearDown();self.setUp()
                probe=self.b.health;ready=[False];target=self.b.selection['target']['id']
                self.b.health=lambda identifier,probe=probe,ready=ready,target=target:False if identifier==target and not ready[0] else probe(identifier)
                with patch.object(native,'finish_committed',return_value=False):
                    native.serve()
                    agent.atomic_json(self.dir/boot_resume.STATE,{'state':row[0],'code':row[1],'attempts':40,'time':time.time(),'trigger':row[2],'supervisor':None})
                    ready[0]=True
                    self.cleanup_pass(1000)  # uptime past BOOT_KEEP_UPTIME (900)
                state=pair.read_state()
                # a12-70 (A70-HANG B): past HOLD_FALLBACK_BOUND of the hold the working reserve is handed over by the bounded fallback
                # (handover.fallback) even without the resume; the boot handover itself still follows the resume window
                fallback='handover' in state and state['handover'].get('fallback') is True
                self.assertEqual('handover' in state and not fallback,want,row)
                self.assertEqual(state['phase'],'STOPPED' if want or fallback else 'HELD')
                if not want:self.assertTrue(fallback,'the hold does not last for ever')
                if want or fallback:self.assertTrue(pair.handover_valid(state['handover']))

    def test_hor1b_hold_reserve_a_proven_primary_does_not_refuse_the_handover(self):
        for policy in ('hold_reserve','healthy_primary'):
            with self.subTest(policy=policy):
                self.tearDown();self.setUp()
                self.primary_ok=True;self.b.data['settings']['recovery_return_policy']=policy
                with patch.object(native,'finish_committed',return_value=False):native.serve()
                state=pair.read_state()
                if policy=='hold_reserve':
                    self.assertEqual(state['phase'],'STOPPED');self.assertIn('handover',state)
                    native.STOP=False
                    self.assertTrue(self.start()['accepted'])
                    self.begin()
                    journal=native.journal_read()
                    self.assertEqual((journal['phase'],journal['reason']),('COMMITTED','BOOT-RESERVE-ADOPTED'))
                    self.assertEqual(self.b.current,self.held['after'],'the policy keeps the reserve')
                else:
                    self.assertNotIn('handover',state);self.assertIn('PRIMARY-PROVEN',self.refusals())

    def test_hor1b_cleanup_reason_rescues_a_failed_reserve_under_hold_reserve_only(self):
        from recovery_settings import RESCUE_REASON
        target=self.b.selection['target']['id']
        for policy,health,want in (('hold_reserve',False,RESCUE_REASON),('hold_reserve',None,'PAIR-STOPPED'),('hold_reserve',True,'PAIR-STOPPED'),
                                   ('healthy_primary',False,'PAIR-STOPPED')):
            with self.subTest(policy=policy,health=health):
                self.b.data['settings']['recovery_return_policy']=policy
                self.b.health=lambda identifier,health=health:health if identifier==target else True
                state=pair.read_state();journal=native.journal_read()
                self.assertEqual(pair.cleanup_reason(self.b,state,journal),want)
                self.assertEqual(pair.cleanup_reason(self.b,state,journal,'a'*32),'PAIR-STOPPED','an owner Stop: as before')

    def test_hor1b_the_cleanup_returns_from_a_failed_reserve_under_hold_reserve(self):
        from recovery_settings import RESCUE_REASON
        self.primary_ok=True;self.b.data['settings']['recovery_return_policy']='hold_reserve'
        target=self.b.selection['target']['id'];health=self.b.health
        self.b.health=lambda identifier:False if identifier==target else health(identifier)
        with patch.object(native,'finish_committed',return_value=False) as finish:native.serve()
        self.assertTrue(finish.called)
        self.assertEqual(finish.call_args[0][2],RESCUE_REASON,'the F-80 rescue reason, not PAIR-STOPPED (pinned)')
        self.assertNotIn('handover',pair.read_state(),'a failed reserve is never handed over')

    def test_a_failed_adoption_lets_a_later_pass_hand_over_again(self):
        native.serve()
        self.assertIn('handover',pair.read_state())
        health=self.b.health
        self.b.health=lambda identifier:False
        with self.assertRaisesRegex(ValueError,'BOOT-RESERVE-UNVERIFIED'):self.begin()
        self.assertEqual(json.loads((self.dir/pair.HANDOVER_FILE).read_text())['state'],'waiting','retried after a changed reserve route')
        self.b.health=health
        with patch.object(native,'finish_committed',return_value=False):self.cleanup_pass(5)
        self.assertIn('handover',pair.read_state())

    def test_review_v055_an_identity_refusal_is_not_retried(self):
        # review a12-3 v055: an identity mismatch handover_check cannot see (here the policy roles) would loop for the window
        native.serve()
        self.assertIn('handover',pair.read_state())
        with patch.object(pair,'adoptable',side_effect=lambda b,s,j,p,why=None:why.append('IDENTITY')):
            with self.assertRaisesRegex(ValueError,'BOOT-RESERVE-UNVERIFIED'):self.begin()
        self.assertEqual(json.loads((self.dir/pair.HANDOVER_FILE).read_text())['state'],'handed','no second handover this boot')
        with patch.object(native,'finish_committed',return_value=False):self.cleanup_pass(5)
        self.assertNotIn('handover',pair.read_state())

    def test_review_v033_a_transient_start_failure_past_its_window_re_arms_the_handover(self):
        # review a12-3 v033: VENDOR-SETTLING beyond TRANSIENT_START_SECONDS: fail_request, the handover released WITH retry
        native.serve()
        self.assertIn('handover',pair.read_state())
        native.STOP=False
        self.assertTrue(self.start()['accepted'])
        row=pair.intent();row['time']=time.time()-pair.TRANSIENT_START_SECONDS-5;agent.atomic_json(pair.paths()[0],row)
        with patch.object(pair,'preflight',side_effect=ValueError('VENDOR-SETTLING')):
            pair.tick(self.b,self.b.data['settings'],auto_control.current_revision())
        self.assertEqual(pair.intent()['mode'],'off');self.assertEqual(pair.read_state()['phase'],'HELD')
        self.assertEqual(json.loads((self.dir/pair.HANDOVER_FILE).read_text())['state'],'waiting','a later pass may hand over again')
        with patch.object(native,'finish_committed',return_value=False):self.cleanup_pass(5)
        self.assertIn('handover',pair.read_state())

    def test_review_v032_a_readopt_that_cannot_be_adopted_keeps_auto_on_and_held(self):
        # review a12-3 v032: no BOOT-RESERVE-UNVERIFIED, no fail_request: the old session HELD with its readopt code, the intent back
        for name in self.b.up:self.b.up[name]=True
        self.b.guard(self.b.devices())  # a running session on the reserve: begin() left its VPN-only guard
        state=pair.read_state()
        revision=auto_control.current_revision()
        row={'mode':'on','revision':revision,'time':time.time(),'id':state['id'],'request_source':'manual'}
        agent.atomic_json(pair.paths()[0],row)
        verdict={'decision':'ADOPT','trigger':'PAIR-EXTERNAL-NETWORK-CHANGE','packages':['network'],'why':'ADOPT-PACKAGES-ONLY','time':time.time()}
        with patch.object(pair,'readopt_class',return_value=verdict):
            self.assertTrue(pair.readopt_running(state,row,revision,'PAIR-EXTERNAL-NETWORK-CHANGE',self.b))
        marker=(self.dir/pair.HANDOVER_FILE).read_text() if (self.dir/pair.HANDOVER_FILE).exists() else None
        self.b.attest_policy=lambda selection=None:{'verified':False,'code':'KERNEL-POLICY-UNVERIFIED'}  # the route not proven at begin
        with self.assertRaisesRegex(ValueError,'PAIR-EXTERNAL-NETWORK-CHANGE'):self.begin()
        held=pair.read_state()
        self.assertEqual((held['phase'],held['recovery_error'],held['id']),('HELD','PAIR-EXTERNAL-NETWORK-CHANGE',state['id']))
        self.assertNotIn('handover',held)
        self.assertEqual((pair.intent()['mode'],pair.intent()['id']),('on',state['id']),'Auto stays on: the old request')
        self.assertNotIn('failure_code',pair.intent())
        self.assertEqual((self.dir/pair.HANDOVER_FILE).read_text() if (self.dir/pair.HANDOVER_FILE).exists() else None,marker,'boot marker untouched')
        self.assertTrue(pair.retry_readopt(held),'the next outside-change pass tries the re-adoption again')

    def test_rn_a_renumbered_peer_on_the_reserve_is_re_adopted_the_journal_stays(self):
        # PC power-cut matrix 10.11.2026 (RN): on the reserve the readopt was refused (journal not none/ROLLED-BACK): HELD for good
        for name in self.b.up:self.b.up[name]=True  # Auto runs on the reserve: both clients up
        state=pair.read_state();held=native.journal_read()
        revision=auto_control.current_revision()
        row={'mode':'on','revision':revision,'time':time.time(),'id':state['id'],'request_source':'manual'}
        agent.atomic_json(pair.paths()[0],row)
        verdict={'decision':'ADOPT','trigger':'PAIR-EXTERNAL-NETWORK-CHANGE','packages':['network'],'why':'ADOPT-PACKAGES-ONLY','time':time.time()}
        with patch.object(pair,'readopt_class',return_value=verdict):
            self.assertFalse(pair.readopt_running(dict(state),row,revision,'PAIR-EXTERNAL-NETWORK-CHANGE'),'control: without the reserve path')
            self.assertTrue(pair.readopt_running(state,row,revision,'PAIR-EXTERNAL-NETWORK-CHANGE',self.b))
        old=pair.read_state()
        self.assertEqual(old['phase'],'STOPPED');self.assertEqual((old['handover']['tx'],old['handover']['readopt']),(held['tx'],True))
        self.assertEqual(old['operator_resolution']['reason'],'AUTOMATIC-EXTERNAL-CHANGE-READOPT')
        self.assertNotEqual(pair.intent()['id'],state['id'],'a new request')
        new=self.begin()
        self.assertEqual(new['phase'],'RUNNING');self.assertEqual(new['order'],self.before);self.assertNotIn('handover',pair.read_state())
        journal=native.journal_read()
        self.assertEqual({k:journal.get(k) for k in ('phase','reason','tx','confirmed')},{k:held.get(k) for k in ('phase','reason','tx','confirmed')},
                         'the journal stays as the switch left it')
        self.assertNotIn('boot_adopted',journal);self.assertEqual(self.b.current,self.held['after'])
        self.assertIn('BOOT-RECOVERY-STEP: pair session re-adopted the reserve '+held['tx'],' '.join(self.lines))

    def test_rn_no_reserve_readopt_without_a_healthy_reserve_or_for_another_policy(self):
        for name in self.b.up:self.b.up[name]=True
        state=pair.read_state()
        self.assertIsNotNone(pair.reserve_readopt(self.b,state))
        self.assertIsNone(pair.reserve_readopt(self.b,dict(state,policy_hash='c'*64)),'another policy')
        self.assertIsNone(pair.reserve_readopt(self.b,dict(state,order=list(reversed(state['order'])))),'another session order')
        self.b.up[self.b.iface[self.b.selection['target']['id']]]=False
        # final matrix 10.11.2026 (dsx-135-3): a reserve that is down is still re-adopted on its kernel route (the running
        # session then rescues it); only a route that is not proven on the reserve is not
        self.assertIsNotNone(pair.reserve_readopt(self.b,state),'the reserve down: re-adopted all the same')
        self.b.attest_policy=lambda selection=None:{'verified':False,'code':'KERNEL-POLICY-UNVERIFIED'}
        self.assertIsNone(pair.reserve_readopt(self.b,state),'the kernel route not proven')

    def test_every_refusal_names_its_reason(self):
        for case,want in (('kernel','KERNEL '),('primary','PRIMARY-PROVEN'),('marker','AUTO-RESUME-NOT-REQUESTED')):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                if case=='kernel':self.b.attest_policy=lambda selection=None:{'verified':False,'code':'KERNEL-POLICY-UNVERIFIED'}
                if case=='primary':self.primary_ok=True
                if case=='marker':(self.dir/boot_resume.MARKER).unlink()
                with patch.object(native,'finish_committed',return_value=False):native.serve()
                self.assertTrue(self.refusals() and self.refusals()[0].startswith(want),self.refusals())

    def test_the_handover_fields_are_validated(self):
        state=pair.read_state()
        state['handover']={'tx':'a'*32,'order':state['order'],'policy_hash':state['policy_hash'],'at':1.0}
        pair.save(state)
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()  # RUNNING
        state['phase']='STOPPED';state['handover']['order']=list(reversed(state['order']));pair.save(state)
        with self.assertRaisesRegex(ValueError,'PAIR-STATE-UNVERIFIED'):pair.read_state()
        state['handover']['order']=state['order'];pair.save(state)
        self.assertEqual(pair.read_state()['handover']['tx'],'a'*32)


class NoReserveDetour(VariantD):
    """a12-22 (owner 13.11.2026: zero LAN gaps once the client is online). Replay of MT3000 plug P3 x2 on alpha12-20 (power cut in
    RESTORING): the journal COMMITTED on the reserve (the restore had not written it), the kernel graph missing, the own carry on the
    healthy primary from 70 s, the ledger damped (earlier plug cycles). Before: boot_handover rebuilt the reserve-first graph at ~102 s,
    the carry followed GL onto the reserve, the session adopted it and returned ~70 s later (FLOW-RESET-DONE 92-119 flows). Now the
    handover waits BOOT-CARRY-PRIMARY-WAIT and the cleanup returns to the proven primary: no reserve graph, no handover, no adoption.
    a12-37 (owner 16.11.2026, no boot fast return): the wait and the cleanup's return use the plain ledger hold, so they apply only
    when the ledger has no damping; with a damped ledger today's path (the reserve kept, the damped hold). Lua: test_boot_held.lua 'a12-22'."""
    BOOT='b00710e5-0000-4000-8000-0000000a1222'
    OWN_AT=70.0
    PROVEN=135.0  # primary_stable 60 s of monitor samples from ~75 s

    def setUp(self):
        super().setUp()
        sel=self.b.selection
        self.source,self.target=sel['source']['id'],sel['target']['id']
        journal=native.journal_read();journal.pop('manual_request_id',None);journal.update(phase='COMMITTED',reason=None)
        native.journal_write(journal);self.held=journal
        self.b.data['settings']['recovery_primary_stable']='60'
        now=time.time()
        agent.atomic_json(self.dir/'pair-auto-budget.json',{'events':[now-3000,now-2000,now-1000]})
        self.damped=pair.ledger_hold(self.b.data['settings'],now)
        self.assertGreater(self.damped,60,'the earlier plug cycles damp the hold')
        pair._boot_return_memo.clear();self.addCleanup(pair._boot_return_memo.clear)
        self.stack.enter_context(patch.object(pair,'carry_boot_id',return_value=self.BOOT))
        self.primary_ok=True  # the primary tunnel works (the carry rides it); proven only by recovery_ready below
        self.proven_at=[self.PROVEN]
        def ready(identifier,settings):
            if identifier!=self.source:return self.b.health(identifier) is True
            need=int(settings.get('recovery_primary_stable',60) or 60)
            return self.uptime[0]>=self.proven_at[0]-60+need  # stable since PROVEN-60 s
        self.b.recovery_ready=ready
        self.graph=[False];self.rebuilt=[];self.restored=[]
        live=self.b.attest_policy
        self.b.attest_policy=lambda selection=None:(live(selection) if self.graph[0] else
                                                    {'verified':False,'code':'KERNEL-POLICY-UNVERIFIED','site':'prerouting'})
        self.b.boot_kernel_unrouted=lambda:not self.graph[0]
        def boot_rebuild():self.rebuilt.append(list(self.b.current));self.graph[0]=True
        self.b.boot_rebuild=boot_rebuild
        # the restore itself (rollback.py, its kernel proof with the carry rule) is not under test here: the decision is
        def rollback(backend,journal,reason,restore_order=None):
            order=list(restore_order or journal['before'])
            self.restored.append((self.uptime[0],order));self.graph[0]=True  # rtp2.sh of the restore builds the graph primary-first
            journal.update(phase='ROLLED-BACK',reason=reason,restored_order=order);native.journal_write(journal);self.b.current=order
        self.stack.enter_context(patch.object(native,'rollback',side_effect=rollback))

    def carry(self,carrier):
        iface=self.b.iface[carrier]
        agent.atomic_json(self.dir/pair.FAST_CARRY_FILE,{'own':True,'early':True,'carrier':carrier,'primary':self.target,'dev':iface,
                                                         'own_at':self.OWN_AT,'swapped':False,'done':False,'used':True,'fails':0,
                                                         'boot_id':self.BOOT,'uptime':self.OWN_AT})

    def boot(self,until=230.0,every=3.0):
        self.uptime[0]=72.0
        native.serve()
        while self.uptime[0]<until and native.journal_read().get('phase')!='ROLLED-BACK' and 'handover' not in pair.read_state():
            native.STOP=False;self.cleanup_pass(every)

    def marker(self):return agent.read_json(self.dir/pair.BOOT_RETURN_FILE,None)

    def undamp(self):
        (self.dir/'pair-auto-budget.json').unlink()
        self.assertLessEqual(pair.ledger_hold(self.b.data['settings'],time.time()),60,'no damping in the ledger')

    def accepted(self):
        """a12-38: the journal follows the own carry onto the working primary - no reserve graph, no adoption, one verified restore."""
        self.assertEqual(self.rebuilt,[],'no reserve-first graph: the own carry never follows GL onto the reserve')
        self.assertNotIn('handover',pair.read_state(),'no adoption of the reserve, so no later return and no flow reset')
        self.assertEqual(len(self.restored),1);at,order=self.restored[0]
        self.assertEqual(order,self.before);self.assertGreaterEqual(at,self.PROVEN);self.assertLess(at,self.PROVEN+3.1)
        self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK');self.assertEqual(self.b.current,self.before)
        self.assertIn(pair.BOOT_PRIMARY_WAIT,self.refusals())
        self.assertTrue(any(pair.BOOT_PRIMARY_KEPT in l for l in self.lines),'one line names the acceptance')

    def test_a12_38_damped_ledger_accepts_the_working_primary(self):
        # a12-38 (owner 16.11.2026 09:50, "keep the channel that works"; MT3000 plug P23 nt10-plugp233329 on -35: FLOW-RESET-MOVED 45
        # flows at 124 s from the working primary carry onto the reserve of the COMMITTED journal, the ledger damped). Was (a12-37): the
        # reserve-first rebuild right after the carry wait, the handover, the damped hold before any return.
        self.carry(self.source)
        self.boot()
        self.accepted()
        self.assertIsNone(self.marker())

    def test_a12_38_hold_reserve_keeps_the_working_primary_too(self):
        # the default "keep the working channel" (hold_reserve): after the power cut the working channel IS the primary carry
        for damped in (True,False):
            with self.subTest(damped=damped):
                self.tearDown();self.setUp()
                self.b.data['settings']['recovery_return_policy']='hold_reserve'
                if not damped:self.undamp()
                self.carry(self.source)
                self.boot()
                self.accepted()

    def test_a12_38_default_policy_is_hold_reserve_and_accepts(self):
        self.b.data['settings'].pop('recovery_return_policy',None)
        self.carry(self.source)
        self.boot()
        self.accepted()

    def test_a12_38_priority_reserve_keeps_today_s_reserve_path(self):
        # priority_channel with the reserve chosen: the reserve of the journal IS the owner's channel - today's path, no wait
        self.b.data['settings'].update(recovery_return_policy='priority_channel',recovery_priority_member='reserve')
        self.carry(self.source)
        self.boot()
        self.assertNotIn(pair.BOOT_PRIMARY_WAIT,self.refusals())
        self.assertEqual(self.rebuilt,[self.held['after']]);self.assertIn('handover',pair.read_state());self.assertEqual(self.restored,[])

    def test_p3_healthy_primary_no_reserve_graph_no_adoption_the_cleanup_returns(self):
        self.undamp()
        self.carry(self.source)
        self.boot()
        self.assertEqual(self.rebuilt,[],'no reserve-first graph: the own carry never follows GL onto the reserve')
        self.assertNotIn('handover',pair.read_state(),'no adoption of the reserve, so no later return and no flow reset')
        self.assertEqual(len(self.restored),1);at,order=self.restored[0]
        self.assertEqual(order,self.before);self.assertGreaterEqual(at,self.PROVEN);self.assertLess(at,self.PROVEN+3.1)
        self.assertEqual(native.journal_read()['phase'],'ROLLED-BACK');self.assertEqual(self.b.current,self.before)
        self.assertEqual(self.refusals(),['BOOT-CARRY-OWN-WAIT',pair.BOOT_PRIMARY_WAIT])
        self.assertIsNone(self.marker(),'a12-37: no boot fast return marker')
        self.assertTrue(pair.carry_session_live(),'the session mark keeps the carry through the restore (kernel proof, live switch)')
        carry=agent.read_json(self.dir/pair.FAST_CARRY_FILE,None)
        self.assertEqual((carry['own'],carry['carrier']),(True,self.source),'the carry stays on the primary (SESSION-GL later)')
        self.assertEqual(self.b.guarded,'vpn-only')
        quiet=[l for l in self.lines if l.startswith('BOOT-RECOVERY-STEP: pair cleanup HELD-ON-RESERVE')]
        self.assertLessEqual(len(quiet),12,'the wait for the proof is quiet (no journal/state write per pass): %d'%len(quiet))
        native.STOP=False
        self.assertTrue(self.start()['accepted'],'the boot resume Start begins a session on the primary')

    def test_unhealthy_primary_today_s_path_after_the_bounded_wait(self):
        self.undamp()
        self.carry(self.source)
        self.proven_at[0]=1e9
        self.boot()
        bound=self.OWN_AT+60+pair.BOOT_PRIMARY_SLACK
        self.assertEqual(self.rebuilt,[self.held['after']],'the reserve-first graph after the wait, as before')
        self.assertIn('handover',pair.read_state());self.assertEqual(self.restored,[])
        self.assertGreaterEqual(self.uptime[0],bound);self.assertLess(self.uptime[0],bound+3.1)
        self.assertEqual(self.refusals()[:2],['BOOT-CARRY-OWN-WAIT',pair.BOOT_PRIMARY_WAIT])
        self.assertIsNone(self.marker())

    def test_carry_on_the_reserve_or_no_carry_or_hold_reserve_or_spent_today_s_path(self):
        # a12-38: hold_reserve now accepts the working primary carry (test_a12_38_hold_reserve_...); the a12-21 'spent' marker is gone
        for case in ('reserve','none','priority_reserve'):
            with self.subTest(case=case):
                self.tearDown();self.setUp()
                self.proven_at[0]=1e9
                self.carry(self.target if case=='reserve' else self.source)
                if case=='none':(self.dir/pair.FAST_CARRY_FILE).unlink()
                if case=='priority_reserve':
                    self.b.data['settings'].update(recovery_return_policy='priority_channel',recovery_priority_member='reserve')
                self.boot()
                self.assertNotIn(pair.BOOT_PRIMARY_WAIT,self.refusals())
                self.assertEqual(self.rebuilt,[self.held['after']]);self.assertIn('handover',pair.read_state())
                self.assertLess(self.uptime[0],self.OWN_AT+pair.OWN_HANDOVER_WAIT+3.1,'handed over right after the carry wait')

    def test_boot_primary_wait_gates(self):
        self.carry(self.source)
        state=pair.read_state();journal=native.journal_read();context=self.policy.metadata(journal)
        wait=lambda:pair.boot_primary_wait(self.b,state,journal,context)  # noqa: E731
        # a12-22 review D1: only a healthy primary is worth the wait
        self.b.health=lambda identifier:identifier==self.source
        self.uptime[0]=100.0;self.assertTrue(wait(),'a12-38: a damped ledger no longer drives the LAN off the working primary carry')
        self.b.data['settings'].update(recovery_return_policy='priority_channel',recovery_priority_member='reserve')
        self.assertFalse(wait(),'priority_channel on the reserve: the journal reserve is the owner channel')
        self.b.data['settings'].update(recovery_priority_member='primary');self.assertTrue(wait())
        self.b.data['settings'].update(recovery_return_policy='hold_reserve');self.assertTrue(wait())
        self.undamp()
        self.assertTrue(wait())
        self.b.health=lambda identifier:False;self.assertFalse(wait(),'a failing primary takes the reserve path at once')
        self.b.health=lambda identifier:identifier==self.source
        self.uptime[0]=self.OWN_AT+60+pair.BOOT_PRIMARY_SLACK;self.assertFalse(wait(),'bounded from the carry start')
        self.uptime[0]=100.0
        self.assertFalse(pair.boot_primary_wait(self.b,state,dict(journal,source='other'),context),'the carry on another channel')
        self.assertFalse(pair.boot_primary_wait(self.b,state,journal,None))
        native.stop_latch(None);self.assertFalse(wait(),'an owner Stop');(self.dir/'native-stop.json').unlink()
        self.assertTrue(wait())
        with patch.object(pair,'carry_marker',side_effect=OSError('ram')):self.assertFalse(wait(),'never raises')
        # a12-40 (Nano round 9, boot-return-window-cap): primary_stable 300 (preset) - the wait goes on past uptime 300 s
        self.b.data['settings'].update(recovery_primary_stable=300)
        self.uptime[0]=self.OWN_AT+299.0;self.assertGreater(self.uptime[0],pair.BOOT_RETURN_WINDOW)
        self.assertTrue(wait(),'primary_stable 300: still waiting for the acceptance after uptime 300 s')
        self.uptime[0]=self.OWN_AT+300+pair.BOOT_PRIMARY_SLACK;self.assertFalse(wait(),'bounded from the carry start')


for _name in [n for n in vars(VariantD) if n.startswith('test_')]:
    if _name not in vars(NoReserveDetour):setattr(NoReserveDetour,_name,None)  # VariantD's own cases run there only


class RebuildPending(NoReserveDetour):
    """a12-22 (plug alpha12-21 P3 10:55, a 12 s client gap): the own carry followed GL onto the reserve at 100 s, SESSION-GL released it
    at 108.5 s, the boot rebuild was refused VENDOR-WORKER-BUSY at 115.5 s and the LAN had no route ~115-127 s. pair.boot_rebuild_pending
    (what own_step's SESSION-GL release now waits for) on the real journal and handover marker: pending while the handover of the held
    reserve is open and the rebuild was never tried or a busy try may come again; free once it finished or was given up. The own_step
    side: test_own_carry.RebuildPendingTests. Lua: test_boot_held.lua 'a12-22 rebuild pending'."""

    def replay(self,busy):
        self.carry(self.target)   # the carry followed GL onto the reserve (no primary wait)
        self.proven_at[0]=1e9;left=[busy]
        def boot_rebuild():
            self.rebuilt.append(self.uptime[0])
            if left[0]>0:left[0]-=1;raise native.Refused('VENDOR-WORKER-BUSY')
            self.graph[0]=True
        self.b.boot_rebuild=boot_rebuild
        self.uptime[0]=72.0;native.serve()
        seen=[(self.uptime[0],)+pair.boot_rebuild_pending()]
        while self.uptime[0]<230.0 and 'handover' not in pair.read_state():
            native.STOP=False;self.cleanup_pass(2.5);seen.append((self.uptime[0],)+pair.boot_rebuild_pending())
        return seen

    def test_p3_pending_through_the_busy_try_free_after_the_rebuild(self):
        seen=self.replay(1)
        self.assertEqual(len(self.rebuilt),2,'one busy try and the retry %s'%self.rebuilt)
        busy,done=self.rebuilt
        self.assertGreaterEqual(done-busy,pair.BOOT_REBUILD_EVERY)
        self.assertEqual(seen[0][1:],(True,None),'never tried, the handover open: no SESSION-GL release')
        for at,pending,rebuilt in seen:
            if at<done:self.assertTrue(pending,'pending at %s (the busy retry window included)'%at)
            if busy<=at<done:self.assertEqual(rebuilt,busy)
        self.assertIn('handover',pair.read_state())
        self.assertFalse(seen[-1][1],'handed over after the rebuild (%s): free'%done)

    def test_given_up_after_the_tries_frees_the_release(self):
        self.replay(pair.BOOT_REBUILD_TRIES)
        self.assertEqual(len(self.rebuilt),pair.BOOT_REBUILD_TRIES)
        self.assertEqual(pair.boot_rebuild_pending(),(False,self.rebuilt[-1]),'given up: SESSION-GL goes by GL proven again')

    def test_gates(self):
        self.carry(self.target);self.uptime[0]=100.0
        path=self.dir/pair.HANDOVER_FILE
        self.assertEqual(pair.boot_rebuild_pending(),(True,None))
        agent.atomic_json(path,{'state':'waiting','first':100.0,'rebuilt':101.0,'rebuild_tries':1})
        self.assertEqual(pair.boot_rebuild_pending(),(False,101.0),'tried, not busy: finished')
        agent.atomic_json(path,{'state':'waiting','first':100.0,'rebuilt':101.0,'rebuild_tries':2,'rebuild_busy':True})
        self.assertEqual(pair.boot_rebuild_pending(),(True,101.0),'busy, a try left (spacing aside)')
        agent.atomic_json(path,{'state':'waiting','first':100.0,'rebuilt':101.0,'rebuild_tries':3,'rebuild_busy':True})
        self.assertEqual(pair.boot_rebuild_pending(),(False,101.0),'given up')
        agent.atomic_json(path,{'state':'handed','first':100.0})
        self.assertEqual(pair.boot_rebuild_pending(),(False,None),'handed over')
        path.unlink();self.uptime[0]=pair.BOOT_KEEP_UPTIME+1
        with patch.object(pair,'_resume_pending',return_value=(False,self.uptime[0],'UPTIME')),\
             patch.object(pair,'handover_pending',return_value=(False,self.uptime[0],'UPTIME')):
            self.assertEqual(pair.boot_rebuild_pending(),(False,None),'the handover window is over')
        self.uptime[0]=100.0
        journal=native.journal_read()
        native.journal_write(dict(journal,phase='ROLLED-BACK'));self.assertEqual(pair.boot_rebuild_pending(),(False,None))
        native.journal_write(journal);self.assertEqual(pair.boot_rebuild_pending(),(True,None))
        with patch.object(native,'journal_read',side_effect=OSError('flash')):self.assertEqual(pair.boot_rebuild_pending(),(False,None))
        self.assertTrue(pair.boot_rebuild_left({}));self.assertTrue(pair.boot_rebuild_left({'rebuilt':None}))
        self.assertFalse(pair.boot_rebuild_left(None));self.assertFalse(pair.boot_rebuild_left({'rebuilt':1.0,'rebuild_busy':True,'rebuild_tries':3}))
        self.assertTrue(pair.boot_rebuild_left({'rebuilt':1.0,'rebuild_busy':True}),'one try without a count')
        # review D3: the tries read leniently as a number (the Lua twin reads num())
        self.assertTrue(pair.boot_rebuild_left({'rebuilt':1.0,'rebuild_busy':True,'rebuild_tries':2.0}))
        self.assertFalse(pair.boot_rebuild_left({'rebuilt':1.0,'rebuild_busy':True,'rebuild_tries':3.0}))
        self.assertTrue(pair.boot_rebuild_left({'rebuilt':1.0,'rebuild_busy':True,'rebuild_tries':True}),'a bool is no count')

    def test_review_d1_the_busy_window_closes_without_a_new_try(self):
        self.carry(self.target);self.uptime[0]=120.0
        agent.atomic_json(self.dir/pair.HANDOVER_FILE,{'state':'waiting','first':100.0,'rebuilt':101.0,'rebuild_tries':1,'rebuild_busy':True})
        window=pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
        self.assertEqual(window,20)
        self.assertEqual(pair.boot_rebuild_pending(101.0+window-0.5),(True,101.0))
        self.assertEqual(pair.boot_rebuild_pending(101.0+window),(False,101.0),'no new try within EVERY+GRACE: closed')
        self.assertFalse(pair.boot_rebuild_left({'rebuilt':101.0,'rebuild_busy':True,'rebuild_tries':1},101.0+window))
        self.assertTrue(pair.boot_rebuild_left({},1e9),'never tried: bounded in own_step (OWN_REBUILD_WAIT), not here')

    def test_post_fix_review_a_stalled_pass_never_tries_after_the_window_closed(self):
        # GLM-5.3 post-fix review: the holds close at last + EVERY + GRACE; a pass stalled past it (the carry may already be released)
        # must not fire a carrier-less try - the same bound in boot_rebuild_open
        busy={'rebuilt':100.0,'rebuild_tries':1,'rebuild_busy':True}
        window=pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
        self.assertFalse(pair.boot_rebuild_open(busy,100.0+pair.BOOT_REBUILD_EVERY-0.1))
        self.assertTrue(pair.boot_rebuild_open(busy,100.0+pair.BOOT_REBUILD_EVERY))
        self.assertTrue(pair.boot_rebuild_open(busy,100.0+window-0.1))
        self.assertFalse(pair.boot_rebuild_open(busy,100.0+window),'closed => no try')
        self.assertTrue(pair.boot_rebuild_open({},1e9),'never tried: as before')
        self.carry(self.target);self.proven_at[0]=1e9
        tries=[]
        self.b.boot_kernel_unrouted=lambda:True  # still unrouted, the vendor lock free
        def boot_rebuild():tries.append(self.uptime[0]);raise native.Refused('VENDOR-WORKER-BUSY')
        self.b.boot_rebuild=boot_rebuild
        self.uptime[0]=72.0;native.serve()
        state=pair.read_state();journal=native.journal_read();context=self.policy.metadata(journal)
        path=self.dir/pair.HANDOVER_FILE
        for at,expect in ((112.0,[112.0]),(124.0,[])):  # a pass 12 s after the try retries; one stalled 24 s after it does not
            tries.clear();marker=agent.read_json(path,{})
            agent.atomic_json(path,dict(marker,state='waiting',first=100.0,**busy))
            self.uptime[0]=at;self.assertFalse(pair.boot_handover(self.b,state,journal,context))
            self.assertEqual(tries,expect,at)

    def test_review_d1_the_handover_bound_fires_after_the_busy_window(self):
        # the plug case: the one try refused VENDOR-WORKER-BUSY, then GL's own reload (boot_rebuild_due no longer fires) while the
        # check still refuses KERNEL: the a12-13 HANDOVER bound is held only inside the busy window, not until the ceiling
        self.carry(self.target);self.proven_at[0]=1e9
        due=[True]
        def boot_rebuild():
            self.rebuilt.append(self.uptime[0]);due[0]=False
            raise native.Refused('VENDOR-WORKER-BUSY')
        self.b.boot_rebuild=boot_rebuild
        self.b.boot_kernel_unrouted=lambda:due[0]
        self.uptime[0]=72.0;native.serve()
        while self.uptime[0]<130.0 and not self.rebuilt:native.STOP=False;self.cleanup_pass(2.5)
        self.assertEqual(len(self.rebuilt),1)
        closed=self.rebuilt[0]+pair.BOOT_REBUILD_EVERY+pair.BOOT_REBUILD_GRACE
        calls=[]
        def bound(backend,reason):calls.append((self.uptime[0],str(reason)));return False
        state=pair.read_state();journal=native.journal_read();context=self.policy.metadata(journal)
        with patch.object(pair,'_own_handover_bound',side_effect=bound):
            for at in (closed-15,closed-0.5,closed,closed+30):
                self.uptime[0]=at;self.assertFalse(pair.boot_handover(self.b,state,journal,context))
        self.assertEqual(len(self.rebuilt),1,'no retry: the kernel is not unrouted any more')
        self.assertEqual([at for at,_ in calls],[closed,closed+30],'held only inside the busy window, not until the ceiling')
        self.assertTrue(all(reason.startswith('KERNEL') for _,reason in calls))


for _name in [n for n in vars(NoReserveDetour) if n.startswith('test_')]:
    if _name not in vars(RebuildPending):setattr(RebuildPending,_name,None)  # NoReserveDetour's own cases run there only

class Alpha14PowerCut(Fixture):
    """evidence-alpha14-powercut-committed.json: COMMITTED journal (reason null), pair HELD with owned [],
    both clients (wgclient1, ovpnclient2) down, no revive ledger; the vendor rewrote wireless and the network."""
    INTERFACES={'wgclient1':'wgclient','ovpnclient2':'ovpnclient'}
    RENAME={'ovpnclient1':'ovpnclient2'}
    OWNED=()
    PHASE='COMMITTED'
    STATE_PHASE='HELD'
    PROTECTED={'wireguard':'w1','ovpnclient':'o1','wireless':'before','dhcp':'d','gl-dns-v2':'g'}

    def test_settles_without_owner_action_and_start_succeeds(self):
        self.live['wireless']='rewritten-by-the-repeater-at-boot'
        self.assertFalse((self.dir/'pair-revive.json').exists())
        with patch.object(pair,'normalized_network',return_value='c'*64):
            native.serve()
        self.assertEqual(self.ifup,['ovpnclient2','wgclient1'],self.lines)
        self.assertIn('PAIR-RECOVERY-REVIVE: ifup ovpnclient2',self.lines)
        journal=native.journal_read()
        self.assertEqual((journal['phase'],journal['reason']),('ROLLED-BACK','PAIR-STOPPED'))
        self.assertEqual(self.b.current,self.before)
        self.assertEqual(pair.read_state()['phase'],'STOPPED')
        self.assertEqual(self.ifdown,[],'clients the session did not own stay up, as before the session')
        native.STOP=False
        self.assertTrue(self.start()['accepted'])

    def test_control_without_the_revive_stays_committed(self):
        with patch.object(pair,'ensure_devices',return_value=None),patch.object(pair,'boot_devices',return_value=None):
            native.serve()  # a12-40: the COMMITTED guard no longer raises on an empty device list (was: a procd restart loop)
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')  # held without a guard, as in Lua
        native.STOP=False
        self.assertEqual(self.start()['blockers'],['TRANSACTION-IN-PROGRESS'])


class HeldBackend:
    """alpha12-17: a diagnostic that tells a fresh view from the idle view; a verified kernel proof."""
    def __init__(self,blockers=()):self.calls=[];self.blockers=list(blockers)
    def selection(self):return {'source':{'id':'s'},'target':{'id':'t'},'order':['r1','r2']}
    def diagnostic(self):self.calls.append('fresh');return list(self.blockers),self.selection()
    def diagnostic_idle(self):self.calls.append('idle');return list(self.blockers),self.selection()
    def view_reused(self):return False
    def order(self):return (['r1','r2'],'d'*64)
    def attest_policy(self,selection=None):
        return {'verified':True,'role':'source','policy_hash':'d'*64,'order':['r1','r2'],'time':time.time()}


class HeldReattest(unittest.TestCase):
    """alpha12-17 (MT3000 plug 12.11.2026: HELD KERNEL-POLICY-UNVERIFIED 4-9 min after a power cut): inside the boot window a HELD
    session re-attests on a fresh view every 3 s at most and resumes RUNNING once verified; the HELD record names the attest site.
    Lua counterpart: the alpha12-17 tests of tests/lua/test_boot_held.lua."""
    ID='a'*32;REV='c'*32

    def setUp(self):
        import pair_policy
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        self.dir=Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for module in (agent,auto_control):
            for name in ('RUNTIME','PERSIST'):
                if hasattr(module,name):self.stack.enter_context(patch.object(module,name,self.dir))
        self.up=[100.0];self.lines=[];self.published=[]
        pair._held_reattest[0]=None;self.addCleanup(pair._held_reattest.__setitem__,0,None)
        for target,name,value in ((pair,'_uptime',lambda:self.up[0]),(pair,'_log',self.lines.append),
                                  (pair,'intent',lambda:{'mode':'on','revision':self.REV,'id':self.ID}),
                                  (pair,'traffic_proof',lambda *a:False),(pair,'remember_selected',lambda *a:False),
                                  (pair,'verify_gap_publish',lambda *a:False),(native,'publish',self.published.append),
                                  (pair_policy,'proof',lambda selection:{'source_id':'s','target_id':'t'}),
                                  (pair_policy,'state_order_matches',lambda *a:True)):
            self.stack.enter_context(patch.object(target,name,side_effect=value))

    def base(self,phase):
        return {'id':self.ID,'phase':phase,'ran':True,'started':time.time()-600,'revision':self.REV,'network_identity':'b'*64,
                'interfaces':dict(pair.INTERFACES),'protected':{},'owned':[],'before_flags':{name:'0' for name in pair.INTERFACES},
                'order':['r1','r2'],'policy_hash':'d'*64}

    def held(self):
        return dict(self.base('HELD'),recovery_error='KERNEL-POLICY-UNVERIFIED',policy_roles={'source_id':'s','target_id':'t'},
                    selected_policy={'role':'source','order':['r1','r2'],'hash':'d'*64,'since':1.0})

    def reapply(self,backend,state,journal=None):
        return pair.reapply_missing_policy(backend,state,{},self.REV,journal if journal is not None else {'phase':'ROLLED-BACK'})

    def test_a1217_the_window_is_the_boot_keep_window(self):
        self.assertEqual((pair.HELD_REATTEST_UPTIME,pair.HELD_REATTEST_EVERY),(pair.BOOT_KEEP_UPTIME,3))

    def test_a1217_held_verified_in_the_boot_window_resumes_once_and_logs(self):
        b=HeldBackend();state=self.held()
        self.assertFalse(self.reapply(b,state))
        self.assertEqual((state['phase'],b.calls),('RUNNING',['fresh']));self.assertNotIn('recovery_error',state)
        self.assertEqual(json.loads((self.dir/'pair-auto-state.json').read_text())['data']['phase'],'RUNNING')
        self.assertEqual(self.lines,['PAIR-HELD-REATTESTED: kernel policy verified (source) at 100 s uptime'])
        self.up[0]=110.0;self.reapply(b,state)
        self.assertEqual(b.calls,['fresh','idle']);self.assertEqual(len(self.lines),1)

    def test_a1217_outside_the_window_the_idle_view_and_held_stay(self):
        self.up[0]=float(pair.BOOT_KEEP_UPTIME+1)
        b=HeldBackend();state=self.held()
        self.assertFalse(self.reapply(b,state))
        self.assertEqual((state['phase'],b.calls,self.lines),('HELD',['idle'],[]))

    def test_a1217_paced_no_second_fresh_diagnostic_within_3_s(self):
        b=HeldBackend(['VENDOR-WORKER-BUSY']);state=self.held()
        for up in (100.0,102.0,103.0):
            self.up[0]=up;self.assertTrue(self.reapply(b,state))
        self.assertEqual(b.calls,['fresh','idle','fresh']);self.assertEqual(state['phase'],'HELD')

    def test_a1217_an_open_armed_journal_is_never_resumed(self):
        b=HeldBackend(['VENDOR-WORKER-BUSY']);state=self.held()
        self.assertTrue(self.reapply(b,state,{'phase':'ARMED'}))
        self.assertEqual((state['phase'],b.calls,self.lines),('HELD',['idle'],[]))

    def test_a1217_fresh_blockers_keep_it_held_and_blocked(self):
        b=HeldBackend(['VENDOR-WORKER-BUSY']);state=self.held()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual((state['phase'],b.calls),('HELD',['fresh']))
        self.assertEqual((self.published[-1]['state'],self.published[-1]['blockers']),('BLOCKED',['VENDOR-WORKER-BUSY']))
        self.assertEqual(self.lines,[])

    def test_a1217_the_held_record_names_the_failing_attest_site(self):
        import kernel_policy
        pair.save(self.base('RUNNING'))
        pair.publish_failure(kernel_policy.Unverified('route-policy'))
        state=pair.read_state()
        self.assertEqual((state['phase'],state['recovery_error'],state['recovery_site']),('HELD','KERNEL-POLICY-UNVERIFIED','route-policy'))
        pair.publish_failure(ValueError('KERNEL-POLICY-UNVERIFIED'))
        self.assertNotIn('recovery_site',pair.read_state(),'no site: none stored')
        pair.publish_failure(kernel_policy.Unverified('route-policy; reboot'))
        self.assertNotIn('recovery_site',pair.read_state(),'never anything but a site name')
        pair.publish_failure(kernel_policy.Unverified('rules-source-prior:5000'))
        state=pair.read_state();self.assertEqual(state['recovery_site'],'rules-source-prior:5000')
        pair.resume_running(state)
        state=pair.read_state();self.assertEqual(state['phase'],'RUNNING');self.assertNotIn('recovery_site',state)


class GlBackend(HeldBackend):
    """alpha12-17 GL settle: the idle view is reused; the graph 'missing' (wholly absent), 'partial' or 'built'."""
    def __init__(self):super().__init__();self.graph='missing'
    def view_reused(self):return self.calls[-1:]==['idle']
    def attest_policy(self,selection=None):
        if self.graph=='built':return super().attest_policy(selection)
        return {'verified':False,'repairable_missing':self.graph=='missing','code':'KERNEL-POLICY-UNVERIFIED'}


class RebuildBackend(GlBackend):
    """alpha12-18: the no-switch stock rebuild (boot_kernel_unrouted / boot_rebuild of native_switch.Linux)."""
    def __init__(self,unrouted=True,build=True,fail=None,marker=None):
        super().__init__();self.unrouted=unrouted;self.build=build;self.fail=fail;self.marker=marker
        self.rebuilds=0;self.marker_first=None
    def boot_kernel_unrouted(self):return self.unrouted
    def boot_rebuild(self):
        self.rebuilds+=1
        if self.marker is not None:self.marker_first=self.marker.exists()
        if self.fail:raise native.Refused(self.fail)
        if self.build:self.graph='built'


class GlSettling(unittest.TestCase):
    """alpha12-17 GL settle (MT3000 plug 12.11.2026 alpha12-16 P1: the reapply attempt blacked the LAN out 17-22 s while GL built the
    graph itself). Lua counterpart: the 'alpha12-17 GL' tests of tests/lua/test_boot_held.lua."""
    ID=HeldReattest.ID;REV=HeldReattest.REV
    base=HeldReattest.base;held=HeldReattest.held;reapply=HeldReattest.reapply

    def setUp(self):
        import pair_policy
        HeldReattest.setUp(self)
        pair._gl_settle.clear();self.addCleanup(pair._gl_settle.clear)
        self.carry=[True];self.attempts=[];self.boot=['boot-1']
        for target,name,value in ((pair,'own_active',lambda:self.carry[0]),(pair,'carry_session_live',lambda:True),
                                  (pair,'carry_boot_id',lambda:self.boot[0]),
                                  (pair,"configure_lease",lambda state,*a:time.time()+180),(pair,'require_running',lambda revision:None),
                                  (native,'attempt',lambda *a,**k:self.attempts.append(k)),(pair_policy,'role',lambda *a:'target')):
            self.stack.enter_context(patch.object(target,name,side_effect=value))

    def running(self):
        state=self.held();state['phase']='RUNNING';state.pop('recovery_error');return state

    def last(self):return self.published[-1]['state'],self.published[-1]['blockers']

    def test_a1217_carry_on_and_a_missing_graph_wait_for_gl(self):
        b=GlBackend();state=self.running()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual(self.last(),('BLOCKED',['GL-SETTLING']))
        self.assertEqual(self.attempts,[]);self.assertFalse((self.dir/'pair-auto-budget.json').exists(),'no ledger charge')
        self.assertEqual(self.lines,['PAIR-GL-SETTLING: waiting for GL to build its route policy (own carry on) at 100 s'])
        self.up[0]=105.0;self.assertTrue(self.reapply(b,state))
        self.assertEqual(len(self.lines),1,'logged once');self.assertEqual(self.attempts,[])

    def test_a1217_gl_settling_is_paced_by_the_shared_3_s(self):
        b=GlBackend();state=self.running()
        for up in (100.0,102.0,103.0):
            self.up[0]=up;self.assertTrue(self.reapply(b,state))
        self.assertEqual(b.calls,['idle','fresh','idle','idle','fresh']);self.assertEqual(self.attempts,[])

    def test_a1217_the_graph_appears_held_resumes_running(self):
        b=GlBackend();state=self.held()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual((state['phase'],self.last()),('HELD',('BLOCKED',['GL-SETTLING'])))
        b.graph='built';self.up[0]=103.0
        self.assertFalse(self.reapply(b,state))
        self.assertEqual(state['phase'],'RUNNING');self.assertEqual(self.attempts,[])
        self.assertIn('PAIR-GL-SETTLED: GL route policy verified at 103 s',self.lines)

    def test_a1217_no_carry_late_or_partial_graph_as_before(self):
        for case in ('no-carry','late','partial'):
            with self.subTest(case=case):
                self.attempts.clear();self.published.clear();self.lines.clear();pair._gl_settle.clear()
                pair._held_reattest[0]=None;self.up[0]=100.0;self.carry[0]=case!='no-carry'
                if case=='late':self.up[0]=float(pair.BOOT_GL_SETTLE_UPTIME)
                b=GlBackend();state=self.running()
                if case=='partial':b.graph='partial'
                self.assertTrue(self.reapply(b,state))
                self.assertFalse(any('GL-SETTLING' in (row.get('blockers') or []) for row in self.published))
                if case=='partial':
                    self.assertEqual(self.attempts,[]);self.assertEqual(self.last(),('BLOCKED',['KERNEL-POLICY-UNVERIFIED']))
                else:self.assertEqual(len(self.attempts),1,'the reapply attempt as before')

    def test_a1217_a_stop_still_wins(self):
        b=GlBackend();state=self.running()
        with patch.object(pair,'intent',return_value={'mode':'off','revision':self.REV,'id':self.ID}):
            with self.assertRaisesRegex(native.Refused,'CLIENT-STOP'):self.reapply(b,state)
        self.assertEqual((self.attempts,self.published),([],[]))

    def test_a1218_the_bound_is_240_s(self):
        self.assertEqual(pair.BOOT_GL_SETTLE_UPTIME,240)

    def test_a1218_the_first_settling_pass_rebuilds_once_and_records_the_marker_first(self):
        marker=self.dir/pair.GL_REBUILD_FILE
        b=RebuildBackend(build=False,marker=marker);state=self.running()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual((b.rebuilds,b.marker_first),(1,True))
        self.assertEqual(json.loads(marker.read_text()),{'boot_id':'boot-1','at':100.0})
        self.assertEqual(self.last(),('BLOCKED',['GL-SETTLING']))
        self.assertIn('PAIR-GL-REBUILT: stock route policy rebuilt without a switch (own carry on) at 100 s',self.lines)
        self.assertEqual(self.attempts,[]);self.assertFalse((self.dir/'pair-auto-budget.json').exists(),'no ledger charge')
        self.up[0]=103.0;self.assertTrue(self.reapply(b,state))
        self.assertEqual(b.rebuilds,1,'once per boot');self.assertEqual(self.last(),('BLOCKED',['GL-SETTLING']))
        self.boot[0]='boot-2';self.up[0]=106.0;self.reapply(b,state)
        self.assertEqual(b.rebuilds,2,'a new boot rebuilds again')

    def test_a1218_a_routed_or_busy_kernel_is_not_rebuilt(self):
        b=RebuildBackend(unrouted=False);state=self.running()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual(b.rebuilds,0);self.assertEqual(self.last(),('BLOCKED',['GL-SETTLING']))
        self.assertFalse((self.dir/pair.GL_REBUILD_FILE).exists());self.assertEqual(self.attempts,[])

    def test_a1218_a_failed_rebuild_is_logged_and_never_retried_this_boot(self):
        b=RebuildBackend(build=False,fail='RTP-BOOT-PRECONDITION-UNVERIFIED');state=self.running()
        self.assertTrue(self.reapply(b,state))
        self.assertIn('PAIR-GL-REBUILD-FAILED: RTP-BOOT-PRECONDITION-UNVERIFIED',self.lines)
        self.assertEqual(self.last(),('BLOCKED',['GL-SETTLING']))
        self.up[0]=103.0;self.assertTrue(self.reapply(b,state))
        self.assertEqual(b.rebuilds,1);self.assertEqual(self.attempts,[])

    def test_a1218_after_the_rebuild_the_graph_verifies_and_held_resumes_running(self):
        b=RebuildBackend();state=self.held()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual((b.rebuilds,state['phase'],self.last()),(1,'HELD',('BLOCKED',['GL-SETTLING'])))
        self.up[0]=103.0
        self.assertFalse(self.reapply(b,state))
        self.assertEqual(state['phase'],'RUNNING');self.assertEqual((self.attempts,b.rebuilds),([],1))

    def test_a1218_past_the_bound_the_reapply_path_as_before(self):
        self.up[0]=float(pair.BOOT_GL_SETTLE_UPTIME)
        b=RebuildBackend();state=self.running()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual((b.rebuilds,len(self.attempts)),(0,1))

    def test_a1218_a_stop_wins_before_any_rebuild(self):
        b=RebuildBackend();state=self.running()
        with patch.object(pair,'intent',return_value={'mode':'off','revision':self.REV,'id':self.ID}):
            with self.assertRaisesRegex(native.Refused,'CLIENT-STOP'):self.reapply(b,state)
        self.assertEqual((b.rebuilds,self.attempts),(0,[]))


class NtpWindow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        for module in (agent,auto_control):
            p=patch.object(module,'RUNTIME',self.root);p.start();self.addCleanup(p.stop)
            if hasattr(module,'PERSIST'):p=patch.object(module,'PERSIST',self.root);p.start();self.addCleanup(p.stop)
        p=patch.object(pair,'intent',return_value={'mode':'off'});p.start();self.addCleanup(p.stop)
        p=patch.object(auto_control,'current_revision',return_value='a'*32);p.start();self.addCleanup(p.stop)
        boot_resume.remember(self.root,now=500)

    def test_a_forward_wall_clock_step_does_not_end_the_window(self):
        busy={'accepted':False,'blockers':['TRANSACTION-IN-PROGRESS']}
        replies=[busy]*5+[{'accepted':True}]
        mono=[60.0]
        def sleep(s):mono[0]+=s
        real=time.time
        rid='1'*32;intent=[{'mode':'off'}]
        def accept(**kw):
            reply=replies.pop(0)
            if reply.get('accepted'):  # P5: the queued request and its pair session (the flash record, ran): the proof
                intent[0]={'mode':'on','id':rid}
                data={'id':rid,'phase':'RUNNING','ran':True,'started':1000.0};agent.atomic_json(self.root/boot_resume.PAIR_STATE,{'data':data,'sha256':agent.checksum(data)})
                agent.atomic_json(self.root/boot_resume.TRAFFIC,{'session':rid,'started':1000.0,'role':'source','time':1000.0})  # 10.11.2026: its channel carries traffic
            return reply
        with patch.object(auto_control,'start',side_effect=accept) as start,patch.object(pair,'intent',side_effect=lambda:intent[0]),\
             patch.object(time,'time',side_effect=lambda:real()+(5*3600 if mono[0]>60 else 0)):
            self.assertEqual(boot_resume.run(self.root,self.root,sleep=sleep,uptime=60.0,clock=lambda:mono[0]),'RESUMED')
        self.assertEqual(start.call_count,6)

    def test_window_lasts_until_fifteen_minutes_of_uptime(self):
        busy={'accepted':False,'blockers':['PAIR-RECOVERY-REQUIRED']}
        mono=[60.0]
        def sleep(s):mono[0]+=s
        with patch.object(auto_control,'start',return_value=busy):
            self.assertEqual(boot_resume.run(self.root,self.root,sleep=sleep,uptime=60.0,clock=lambda:mono[0]),'FAILED')
        # owner decision 09.11.2026: the boot window is HOUR s from the first attempt (never shorter than 15 min of uptime)
        self.assertGreater(mono[0],60+boot_resume.HOUR)
        self.assertLessEqual(mono[0],60+boot_resume.HOUR+boot_resume.REFUSED_EVERY)


if __name__=='__main__':
    unittest.main()
