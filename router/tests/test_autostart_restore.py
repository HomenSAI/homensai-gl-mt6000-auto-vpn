"""After the owner's Stop the GL VPN dashboard manages the pair's tunnels again (MT3000, 03.11.2026).

Start's preparation sets network.<tunnel>.auto=0 (PREP-*-AUTOSTART) so that only Auto brings the pair up. With Auto
stopped, toggling the tunnel in the GL VPN dashboard did nothing. preparation_control.restore_autostart puts back the
value each before-record saved - only after the owner's own Stop, with a settled route, for flags that still read the
app's '0' - and removes the undone records. Real records are written by preparation_control.apply; the UCI reads and
the Lua writer are fakes (the writer itself: test_preparation_lua.py).
Owner decision 03.11.2026 (integration alpha8): the same Stop also puts back the stock GL vpn-client start link
(/etc/rc.d/S95vpn-client) that the 'vpn-boot' preparation removed - under the same conditions, only while no start link
exists and the other links are as recorded.
Owner requirement 12.11.2026: when that link is re-created in a boot in which the stock client never ran (no
/tmp/run/vpn-client-booted), the pinned stock boot entry runs once in this boot (RAM note first, bounded wait, never while
Auto is on, never for a link the app did not create in this boot). The stock script itself is never executed here.
a12-24 (plug alpha12-20/-21 P4): the autostart flags restored in the same pass reach netifd (`ubus call network reload`,
bounded) right BEFORE that one stock start, so GL's hotplug never applies them after the Wi-Fi uplink has associated (which
reloaded a radio, cost the first handshake and started GL's profile switching with LAN gaps).
"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import agent,auto_control,native_switch,pair_auto  # noqa: E401
import rtp_boot  # noqa: F401  (its pinned-platform contract is patched)
import configuration_guard
import preparation_control as p


class Fixture(unittest.TestCase):
    def start(self,mock):
        result=mock.start();self.addCleanup(mock.stop);return result

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.runtime=self.root/'run';self.persist=self.root/'persist'
        for name in ('run','persist','etc/config','etc/init.d','etc/rc.d','etc/modules.d','tmp/sysinfo','tmp/run','proc/sys/kernel/random'):
            (self.root/name).mkdir(parents=True,exist_ok=True)
        (self.root/'tmp/sysinfo/board_name').write_text('glinet,mt3000-snand')
        (self.root/'etc/glversion').write_text('4.11.0')
        (self.root/'proc/sys/kernel/random/boot_id').write_text('11111111-1111-1111-1111-111111111111')
        for name in p.PACKAGES:(self.root/'etc/config'/name).write_text('private fixture '+name+'\n')
        # wgclient1: auto unset by GL (the owner's new client); ovpnclient1: auto '1'; wgclient2: never prepared
        self.values={'wgclient1':{'proto':'wgclient','auto':None},'ovpnclient1':{'proto':'ovpnclient','auto':'1'},
                     'wgclient2':{'proto':'wgclient','auto':'0'},'hnat':'0','hnat_type':'mtkhnat','defaults':[]}
        for module in (p,agent,auto_control):
            for key,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,key):self.start(patch.object(module,key,value))
        self.start(patch.object(p,'ROOT',self.root))
        self.start(patch.object(p,'inventory',return_value={'settings':{'router_model':'auto'}}))
        self.start(patch.object(configuration_guard,'blocked',return_value=None))
        self.state={};self.intent={};self.journal={}
        self.start(patch.object(pair_auto,'read_state',side_effect=lambda:copy.deepcopy(self.state)))
        self.start(patch.object(pair_auto,'intent',side_effect=lambda:copy.deepcopy(self.intent)))
        self.start(patch.object(native_switch,'journal_read',side_effect=lambda:copy.deepcopy(self.journal)))
        self.start(patch.object(p,'options',side_effect=lambda:copy.deepcopy(self.values)))
        self.start(patch('rpc_throttle.allow',return_value=True))
        self.start(patch.object(p,'write_uci',side_effect=self.prepare_write))
        self.writes=[];self.writer_fails=False;self.logged=[];self.events=[];self.apply_rc=0;self.apply_raises=None
        self.start(patch.object(p.subprocess,'run',side_effect=self.fake_run))
        self.started=[];self.killed=[];self.stock_rc=0;self.stock_marks=True;self.stock_hangs=False
        self.start(patch.object(p.subprocess,'Popen',side_effect=self.fake_popen))
        self.start(patch('rtp_boot.contract',side_effect=lambda root:None))
        self.start(patch('rollback_recovery.unrouted_kernel',return_value=False))  # a12-72c E2: a routed kernel unless a test says otherwise (no iptables-save here)
        self.start(patch('rollback_recovery.rtp_lock_busy',return_value=False))
        self.revision=auto_control.current_revision()
        # the records carry the fixture clock (the Stop latch below is at 2000): this Start prepared before that Stop
        self.prepared_at=1500.0
        # Start's preparation: two autostart records (unset -> 0, '1' -> 0) and the stock vpn-client boot record
        for action in ('wg-autostart','ovpn-autostart'):self.prepare(action)
        self.boot('vpn-client');self.prepare('vpn-boot')
        self.assertEqual(self.values['wgclient1']['auto'],'0');self.assertEqual(len(self.records()),3)
        # the owner's Stop from the page, after the session started
        self.state={'phase':'STOPPED','started':1000.0,'owned':[]};self.intent={'mode':'off','revision':'r'}
        self.latch({'requested':2000.0,'trial':None,'request_source':'manual'})

    def boot(self,service):
        (self.root/'etc/init.d'/service).write_text('never execute this fixture')
        (self.root/'etc/rc.d'/('S95'+service)).symlink_to('../init.d/'+service)

    def prepare(self,action):
        review=p.preview({'action':action});self.assertTrue(review['accepted'],review)
        result=p.apply({k:review[k] for k in ('action','revision','control_revision')})
        self.assertTrue(result.get('verified'),result)
        self.age(self.prepared_at)

    def age(self,at):
        """The record apply just wrote (real clock) gets the fixture time `at`."""
        for path in (self.persist/'preparation-changes').iterdir():
            data=agent.read_json(path,{})['data']
            if data['time']>1e9:
                data['time']=data['verified_at']=at
                agent.atomic_json(path,{'data':data,'sha256':agent.checksum(data)})

    def prepare_write(self,action,plan):
        path=self.root/'etc/config/network';path.write_text(path.read_text()+'# prepared\n')
        for row in plan['before']['options']:self.values[row['section']]['auto']='0'

    def fake_run(self,argv,**kwargs):
        if argv[0]=='logger':self.logged.append(argv[-1]);return subprocess.CompletedProcess(argv,0,b'',b'')
        if list(argv)==list(p.STOCK_APPLY):
            # a12-24: the stock netifd reload only; never a shell, an init script or a wifi command
            self.assertEqual(kwargs.get('timeout'),p.STOCK_APPLY_WAIT)
            self.assertNotEqual(self.intent.get('mode'),'on')
            self.assertEqual(agent.read_json(self.runtime/p.STOCK_NOTE,{}).get('start'),'STARTING','the one try is noted first')
            self.events.append('apply')
            if self.apply_raises:raise self.apply_raises
            return subprocess.CompletedProcess(argv,self.apply_rc,b'',b'')
        self.assertEqual(argv,['/usr/bin/lua','/usr/lib/homensai-vpn/preparation_write.lua'])
        self.events.append('write')
        request=json.loads(kwargs['input'])
        self.assertEqual(request['action'],'restore-autostart')
        self.assertEqual(request['expected'],(self.root/'etc/config/network').read_text())
        self.writes.append(request['changes'])
        if self.writer_fails:return subprocess.CompletedProcess(argv,1,b'',b'')
        for change in request['changes']:
            self.assertEqual(self.values[change['section']]['auto'],change['before'])
            self.values[change['section']]['auto']=change['after']
        return subprocess.CompletedProcess(argv,0,b'OK',b'')

    def fake_popen(self,argv,**kwargs):
        """The stock boot entry. It is never executed: like stock boot() it creates the gate prefix (unless told not to)."""
        self.assertEqual(list(argv),['/etc/init.d/vpn-client','boot'])
        self.assertTrue(kwargs.get('start_new_session'),'a kill of the caller never reaches the stock script')
        self.assertEqual(agent.read_json(self.runtime/p.STOCK_NOTE,{}).get('start'),'STARTING','the one try is noted before it runs')
        self.assertNotEqual(self.intent.get('mode'),'on')
        self.started.append(list(argv));self.events.append('stock')
        if self.stock_marks:
            for name in ('tmp/resolv.conf.d','tmp/hosts.vpn'):(self.root/name).mkdir(mode=0o755,exist_ok=True)
            (self.root/'tmp/run/vpn-client-booted').touch(mode=0o644)
        test=self
        class Process:
            def wait(self,timeout=None):
                test.assertEqual(timeout,p.STOCK_START_WAIT)
                if test.stock_hangs:raise subprocess.TimeoutExpired(argv,timeout)
                return test.stock_rc
            def kill(self):test.killed.append('kill')
            def terminate(self):test.killed.append('terminate')
        return Process()

    def latch(self,value):agent.atomic_json(self.persist/'native-stop.json',value)

    def link(self):
        path=self.root/'etc/rc.d/S95vpn-client'
        return __import__('os').readlink(str(path)) if path.is_symlink() else None

    def records(self):
        directory=self.persist/'preparation-changes'
        return sorted(agent.read_json(path,{})['data']['action'] for path in directory.iterdir())


class Restore(Fixture):
    def test_owner_stop_restores_the_saved_values_and_removes_only_those_records(self):
        self.assertIsNone(self.link(),'preparation removed the stock start link')
        result=p.restore_autostart()
        self.assertEqual(result,{'restored':['ovpnclient1','wgclient1'],'kept':[],'boot_restored':['vpn-boot'],'boot_kept':[],
                                 'stock_start':'STARTED','code':None})
        self.assertEqual(self.writes,[[{'section':'ovpnclient1','type':'interface','option':'auto','before':'0','after':'1'},
                                       {'section':'wgclient1','type':'interface','option':'auto','before':'0','after':None}]])
        self.assertEqual((self.values['wgclient1']['auto'],self.values['ovpnclient1']['auto']),(None,'1'))
        self.assertEqual(self.values['wgclient2']['auto'],'0','a flag the app never changed is not touched')
        self.assertEqual(self.link(),'../init.d/vpn-client','the stock vpn-client starts at boot again (same name and target)')
        self.assertEqual(self.records(),[],'every undone record is removed')
        self.assertTrue(any('PREP-BOOT-RESTORED' in line and 'vpn-client' in line for line in self.logged),self.logged)
        self.assertEqual(self.started,[['/etc/init.d/vpn-client','boot']],'the stock client had not run in this boot: started once')
        self.assertTrue(any(line.startswith('PREP-STOCK-VPN-STARTED') for line in self.logged),self.logged)
        self.assertEqual(p.restore_autostart(),{'restored':[],'kept':[],'boot_restored':[],'boot_kept':[],'stock_start':None,'code':None},
                         'idempotent')
        self.assertEqual(len(self.writes),1);self.assertEqual(len(self.started),1)

    def test_next_start_prepares_again_and_the_history_does_not_grow(self):
        for _ in range(3):
            self.assertEqual(p.restore_autostart()['code'],None)
            self.state={};self.intent={}
            for action in ('wg-autostart','ovpn-autostart','vpn-boot'):self.prepare(action)
            self.assertIsNone(self.link())
            self.state={'phase':'STOPPED','started':1000.0,'owned':[]};self.intent={'mode':'off','revision':'r'}
        self.assertEqual(self.records(),['ovpn-autostart','vpn-boot','wg-autostart'])

    def test_a_stop_that_kept_the_tunnels_restores_the_owners_pre_auto_autostart(self):
        # Option A (07.11.2026): the Stop leaves the tunnels up (pair.release_clients: owned=[], clients_kept). Whether a kept
        # tunnel comes back after a power cut is the owner's pre-Auto autostart: unset/'1' here -> it starts at boot again; a
        # saved '0' would stay '0' (kept). Nothing is started or stopped (fake_run accepts only the writer and logger).
        self.state={'phase':'STOPPED','started':1000.0,'owned':[],'clients_kept':['wgclient1','ovpnclient1']}
        result=p.restore_autostart()
        self.assertEqual((result['restored'],result['code']),(['ovpnclient1','wgclient1'],None))
        self.assertEqual((self.values['wgclient1']['auto'],self.values['ovpnclient1']['auto']),(None,'1'))

    def test_held_by_an_outside_change_and_stopped_by_the_owner_is_restored(self):
        self.state={'phase':'HELD','recovery_error':'PAIR-EXTERNAL-NETWORK-CHANGE','started':1000.0,'owned':['wgclient1']}
        self.assertEqual(p.restore_autostart()['restored'],['ovpnclient1','wgclient1'])

    def refused(self,reason):
        before=copy.deepcopy(self.values)
        result=p.restore_autostart()
        self.assertEqual((result['code'],result.get('skipped')),(None,reason));self.assertEqual(result['restored'],[])
        self.assertEqual(self.writes,[]);self.assertEqual(self.values,before)
        self.assertIsNone(self.link(),'the start link is not restored either')
        self.assertEqual(self.started,[],'the stock client is not started either')
        self.assertEqual(self.records(),['ovpn-autostart','vpn-boot','wg-autostart'])

    def test_auto_on_or_a_running_or_unsettled_session_is_never_touched(self):
        self.intent={'mode':'on','revision':'r'};self.refused('auto-on');self.intent={'mode':'off'}
        for state in ({'phase':'RUNNING','started':1000.0},{'phase':'STARTING'},{'phase':'STOPPING'},
                      {'phase':'HELD','recovery_error':'PAIR-RECOVERY-REQUIRED','started':1000.0},
                      {'phase':'FAILED','owned':['wgclient1']}):
            with self.subTest(state=state):
                self.state=state;self.refused('session-not-stopped')
        self.state={'phase':'STOPPED','kept':['wgclient1'],'kept_flags':{'wgclient1':'0'},'kept_at':5.0}
        self.refused('session-kept')
        self.state={'phase':'STOPPED','started':1000.0}
        for phase in ('COMMITTED','HELD-ON-RESERVE','APPLYING','RESTORING'):
            with self.subTest(journal=phase):
                self.journal={'phase':phase};self.refused('route-not-settled')
        self.journal={'phase':'ROLLED-BACK'}
        self.assertEqual(p.restore_autostart()['restored'],['ovpnclient1','wgclient1'])

    def test_only_the_owners_own_stop_counts(self):
        for latch in ({'requested':2000.0,'request_source':'programmatic'},{'requested':2000.0,'request_source':'test'},
                      {'requested':2000.0,'request_source':'manual','control_revision_failed':True},
                      {'requested':999.0,'request_source':'manual'},  # older than this session
                      {'requested':'2000','request_source':'manual'},[]):
            with self.subTest(latch=latch):
                self.latch(latch);self.refused('no-owner-stop')
        (self.persist/'native-stop.json').unlink();self.refused('no-owner-stop')
        self.latch({'requested':2000.0,'request_source':'manual'})
        agent.atomic_json(self.persist/'auto-resume.json',{'enabled':True,'time':2500.0})
        self.refused('no-owner-stop')  # the owner pressed Start after that Stop (resume marker newer)
        agent.atomic_json(self.persist/'auto-resume.json',{'enabled':True,'time':1500.0})
        self.assertEqual(p.restore_autostart()['code'],None)

    def test_pending_manual_work_waits(self):
        agent.atomic_json(self.runtime/'pair-manual-control.json',{'state':'QUEUED'})
        self.refused('manual-pending')

    def test_a_flag_the_owner_changed_meanwhile_stays_as_it_is(self):
        self.values['wgclient1']['auto']='1'  # switched on in GL after the Stop
        self.values['ovpnclient1']['proto']='wgclient'  # the section was re-created as another client
        result=p.restore_autostart()
        self.assertEqual(result,{'restored':[],'kept':['ovpnclient1','wgclient1'],'boot_restored':['vpn-boot'],'boot_kept':[],
                                 'stock_start':'STARTED','code':None})
        self.assertEqual(self.writes,[]);self.assertEqual(self.records(),['ovpn-autostart','wg-autostart'])

    def test_unconfirmed_write_keeps_every_record(self):
        self.writer_fails=True
        result=p.restore_autostart()
        self.assertEqual(result['code'],'PREPARATION-WRITE-UNCONFIRMED');self.assertEqual(result['restored'],[])
        self.assertEqual(self.records(),['ovpn-autostart','vpn-boot','wg-autostart'])
        self.assertIsNone(self.link(),'nothing further is undone after an unconfirmed write')
        self.assertEqual(self.started,[])

    def test_a_damaged_record_blocks_the_restore(self):
        directory=self.persist/'preparation-changes'
        path=sorted(directory.iterdir())[0];path.write_text('{"data":{},"sha256":"0"}')
        self.assertEqual(p.restore_autostart()['code'],'PREPARATION-RECOVERY-REQUIRED');self.assertEqual(self.writes,[])

    def test_a_start_link_the_owner_made_or_a_changed_boot_setup_stays_as_it_is(self):
        rc=self.root/'etc/rc.d'
        cases=(('owner enabled it again', lambda:(rc/'S95vpn-client').symlink_to('../init.d/vpn-client')),
               ('owner enabled it under another order', lambda:(rc/'S50vpn-client').symlink_to('../init.d/vpn-client')),
               ('a kill link appeared', lambda:(rc/'K10vpn-client').symlink_to('../init.d/vpn-client')),
               ('the init script is gone', lambda:(self.root/'etc/init.d/vpn-client').unlink()))
        for name,change in cases:
            with self.subTest(name):
                saved={path.name:__import__('os').readlink(str(path)) for path in rc.iterdir()}
                change();after={path.name:__import__('os').readlink(str(path)) for path in rc.iterdir()}
                result=p.restore_autostart()
                self.assertEqual((result['boot_restored'],result['boot_kept'],result['code']),([],['vpn-boot'],None))
                self.assertEqual({path.name:__import__('os').readlink(str(path)) for path in rc.iterdir()},after,'links untouched')
                self.assertIn('vpn-boot',self.records(),'the record stays')
                self.assertEqual(self.started,[],'never for a start link the owner made')
                for path in list(rc.iterdir()):
                    if path.name not in saved:path.unlink()
                if not (self.root/'etc/init.d/vpn-client').exists():(self.root/'etc/init.d/vpn-client').write_text('never execute this fixture')

    def test_an_unconfirmed_link_keeps_the_record(self):
        # the link is read back before the record goes: a link that did not appear is PREPARATION-WRITE-UNCONFIRMED
        with patch.object(p.os,'symlink',side_effect=lambda target,path:None):
            result=p.restore_autostart()
        self.assertEqual((result['code'],result['boot_restored']),('PREPARATION-WRITE-UNCONFIRMED',[]))
        self.assertIsNone(self.link());self.assertIn('vpn-boot',self.records())
        self.assertEqual(self.started,[])

    def test_only_a_boot_record_left_restores_the_link_without_reading_uci(self):
        for path in (self.persist/'preparation-changes').iterdir():
            if agent.read_json(path,{})['data']['action']!='vpn-boot':path.unlink()
        with patch.object(p,'options',side_effect=AssertionError('no UCI read needed')):
            result=p.restore_autostart()
        self.assertEqual(result,{'restored':[],'kept':[],'boot_restored':['vpn-boot'],'boot_kept':[],'stock_start':'STARTED','code':None})
        self.assertEqual(self.link(),'../init.d/vpn-client');self.assertEqual(self.records(),[])

    def test_a_record_without_a_start_link_restores_nothing(self):
        # vpn-boot already done (no S link) when Start prepared: its record lists only what it saw; nothing to put back
        directory=self.persist/'preparation-changes'
        for path in directory.iterdir():
            data=agent.read_json(path,{})['data']
            if data['action']=='vpn-boot':
                data['before']['links']=[row for row in data['before']['links'] if not row['name'].startswith('S')]+[{'name':'K10vpn-client','target':'../init.d/vpn-client','inode':1,'device':1}]
                agent.atomic_json(path,{'data':data,'sha256':agent.checksum(data)})
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['boot_kept']),([],[]));self.assertIsNone(self.link())

    def test_supervisor_hook_runs_only_when_a_deciding_file_changed(self):
        calls=[]
        with patch.object(p,'restore_autostart',side_effect=lambda:calls.append(1) or {'code':None}), \
             patch('pair_auto.paths',return_value=(self.runtime/'pair-auto-control.json',self.persist/'pair-auto-state.json')):
            p._after_stop.clear()
            p.autostart_after_stop();p.autostart_after_stop()
            self.assertEqual(len(calls),1,'an idle tick starts nothing')
            self.latch({'requested':3000.0,'request_source':'manual'})
            p.autostart_after_stop();self.assertEqual(len(calls),2,'a new Stop is looked at')
            for path in (self.persist/'preparation-changes').iterdir():path.unlink()
            p._after_stop.clear();p.autostart_after_stop();self.assertEqual(len(calls),2,'no records: nothing to look at')

    def test_a_manual_request_that_completes_later_is_looked_at_again(self):
        # the owner's Stop request was still RUNNING when the tick's hook ran (skipped 'manual-pending'); its completion
        # alone must bring a new pass - before the fix nothing keyed changed, and the restore waited for the next boot
        calls=[]
        with patch.object(p,'restore_autostart',side_effect=lambda:calls.append(1) or {'code':None,'skipped':'manual-pending'}), \
             patch('pair_auto.paths',return_value=(self.runtime/'pair-auto-control.json',self.persist/'pair-auto-state.json')):
            agent.atomic_json(self.runtime/'pair-manual-control.json',{'state':'RUNNING'})
            p._after_stop.clear();p.autostart_after_stop();p.autostart_after_stop()
            self.assertEqual(len(calls),1)
            agent.atomic_json(self.runtime/'pair-manual-control.json',{'state':'COMPLETED'})
            p.autostart_after_stop();self.assertEqual(len(calls),2)

    def test_a_rewritten_session_record_with_the_same_decision_starts_nothing(self):
        # review 04.11.2026 (finding 3): STOPPING + HELD written on a pass of a HELD session (a held journal, a damped return)
        # is a new file with the same fields: the hook runs for a change of what it decides from, not of the file's identity
        calls=[];path=self.persist/'pair-auto-state.json'
        def write(**fields):
            data=dict({'id':'a'*32,'phase':'HELD','recovery_error':'PAIR-RECOVERY-REQUIRED','started':1000.0,'owned':['wgclient1']},**fields)
            agent.atomic_json(path,{'data':data,'sha256':agent.checksum(data)})
        write()
        with patch.object(p,'restore_autostart',side_effect=lambda:calls.append(1) or {'code':None}), \
             patch('pair_auto.paths',return_value=(self.runtime/'pair-auto-control.json',path)):
            p._after_stop.clear()
            p.autostart_after_stop();self.assertEqual(len(calls),1)
            for _ in range(3):
                write(phase='STOPPING');write()
                p.autostart_after_stop()
            self.assertEqual(len(calls),1,'python3 on every pass of the Lua line before the fix')
            write(recovery_error='PAIR-EXTERNAL-NETWORK-CHANGE');p.autostart_after_stop();self.assertEqual(len(calls),2)
            write(recovery_error='PAIR-EXTERNAL-NETWORK-CHANGE',phase='STOPPED');p.autostart_after_stop();self.assertEqual(len(calls),3)
            write(recovery_error='PAIR-EXTERNAL-NETWORK-CHANGE',phase='STOPPED',owned=[]);p.autostart_after_stop();self.assertEqual(len(calls),4)
            write(recovery_error='PAIR-EXTERNAL-NETWORK-CHANGE',phase='STOPPED',owned=[],kept=['wgclient1']);p.autostart_after_stop();self.assertEqual(len(calls),5)



class StartAfterStop(Fixture):
    """Independent review 04.11.2026, finding 1: auto_control.start runs auto_prepare (new before-records, auto=0, the
    S-link removed) BEFORE pair_request writes the 'on' intent. A supervisor pass in that window saw intent off and the
    owner's Stop latch newer than the old session, and undid the preparation of the Start in progress (rows[-1] is the
    newest record) - the new session's begin() then refused PAIR-PROFILES-UNVERIFIED (auto must be '0') or Auto ran
    with the stock vpn-client start link back. Only what was prepared before the Stop is the Stop's to undo."""

    def stop_restores(self):
        self.assertEqual(p.restore_autostart()['restored'],['ovpnclient1','wgclient1'])
        self.assertEqual(self.records(),[])

    def start_prepares(self,at,actions=('wg-autostart','ovpn-autostart','vpn-boot')):
        saved=self.state,self.intent
        self.state={};self.intent={};self.prepared_at=at
        for action in actions:self.prepare(action)
        self.state,self.intent=saved

    def test_a_start_after_the_owner_stop_is_never_undone(self):
        self.stop_restores();writes=len(self.writes)
        self.start_prepares(2500.0)   # the next Start, before its pair intent exists
        before=copy.deepcopy(self.values)
        result=p.restore_autostart()
        self.assertEqual((result['code'],result.get('skipped')),(None,'start-in-progress'),result)
        self.assertEqual(self.values,before,"the Start's auto=0 was put back to 1/unset before the fix")
        self.assertIsNone(self.link(),'the stock start link came back while Auto starts before the fix')
        self.assertEqual(len(self.writes),writes);self.assertEqual(self.records(),['ovpn-autostart','vpn-boot','wg-autostart'])
        # the owner's next Stop (a newer latch) undoes that Start's preparation as before
        self.latch({'requested':3000.0,'request_source':'manual'})
        self.stop_restores();self.assertEqual(self.link(),'../init.d/vpn-client')

    def test_one_newer_record_keeps_the_whole_history(self):
        # the owner changed wgclient1 meanwhile (kept: its old record stays); the next Start writes only the boot record
        self.values['wgclient1']['auto']='1'
        self.assertEqual(p.restore_autostart()['kept'],['wgclient1'])
        self.assertEqual(self.records(),['wg-autostart'])
        self.start_prepares(2500.0,('vpn-boot',))
        result=p.restore_autostart()
        self.assertEqual((result.get('skipped'),result['restored'],result['boot_restored']),('start-in-progress',[],[]))
        self.assertIsNone(self.link());self.assertEqual(self.records(),['vpn-boot','wg-autostart'])

    def test_a_record_from_the_same_instant_as_the_stop_belongs_to_the_start(self):
        self.stop_restores()
        self.start_prepares(2000.0,('vpn-boot',))
        self.assertEqual(p.restore_autostart().get('skipped'),'start-in-progress')


class Crash(BaseException):
    """A kill/power loss in the middle of a pass (not caught by restore_autostart)."""


class StockStart(Fixture):
    """Owner requirement 12.11.2026: a power cut right after the owner's Stop must boot like stock GL. The start link
    restored in a boot in which the stock client never ran gets that client started once in this boot."""

    def note(self):return agent.read_json(self.runtime/p.STOCK_NOTE,None)

    def test_stock_that_already_ran_in_this_boot_is_not_started_again(self):
        (self.root/'tmp/run/vpn-client-booted').touch()
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start'],result['code']),(['vpn-boot'],None,None))
        self.assertEqual(self.started,[]);self.assertEqual(self.link(),'../init.d/vpn-client')
        self.assertFalse(any('PREP-STOCK-VPN' in line for line in self.logged),self.logged)

    def test_never_while_auto_is_on(self):
        calls=[]
        answers=lambda:(calls.append(1),{'mode':'off'} if len(calls)==1 else {'mode':'on'})[1]
        with patch.object(pair_auto,'intent',side_effect=answers):
            result=p.restore_autostart()
        self.assertEqual((result['stock_start'],self.started),('SKIPPED',[]))
        self.assertEqual(self.note()['start'],'SKIPPED')

    def test_a_failed_start_is_logged_and_never_tried_again_in_this_boot(self):
        self.stock_rc=1;self.stock_marks=False
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start'],result['code']),(['vpn-boot'],'FAILED',None))
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-START-EXIT' in line for line in self.logged),self.logged)
        self.assertEqual(self.records(),[])
        # a new Start and owner Stop in the same boot: the link comes back, the stock entry is not run a second time
        self.state={};self.intent={};self.prepared_at=2500.0;self.prepare('vpn-boot')
        self.state={'phase':'STOPPED','started':1000.0,'owned':[]};self.intent={'mode':'off','revision':'r'}
        self.latch({'requested':3000.0,'request_source':'manual'})
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start']),(['vpn-boot'],None))
        self.assertEqual(len(self.started),1)

    def test_a_timeout_leaves_the_stock_entry_running(self):
        self.stock_hangs=True;self.stock_marks=False
        result=p.restore_autostart()
        self.assertEqual((result['stock_start'],result['code']),('FAILED',None))
        self.assertEqual(self.killed,[],'the stock script is never killed half way')
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-START-TIMEOUT' in line for line in self.logged),self.logged)

    def test_an_unpinned_stock_script_is_never_run(self):
        with patch('rtp_boot.contract',side_effect=ValueError('RTP-BOOT-PRECONDITION-UNVERIFIED')):
            result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start']),(['vpn-boot'],'FAILED'))
        self.assertEqual(self.started,[])
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED RTP-BOOT-PRECONDITION-UNVERIFIED' in line for line in self.logged),self.logged)

    def test_a_crash_after_the_link_starts_the_client_on_the_next_pass(self):
        # the link was re-created in THIS boot (rcS never saw it); the pass died before the start: the record is still
        # there and this boot's note proves the link is the app's -> the next pass starts the stock client once
        with patch.object(p,'_start_stock',side_effect=Crash):
            with self.assertRaises(Crash):p.restore_autostart()
        self.assertEqual(self.link(),'../init.d/vpn-client');self.assertIn('vpn-boot',self.records());self.assertEqual(self.started,[])
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['boot_kept'],result['stock_start']),(['vpn-boot'],[],'STARTED'))
        self.assertEqual(len(self.started),1);self.assertEqual(self.records(),[])

    def test_a_crash_during_the_start_is_the_one_try(self):
        def crash(argv,**kwargs):self.started.append(list(argv));raise Crash
        with patch.object(p.subprocess,'Popen',side_effect=crash):
            with self.assertRaises(Crash):p.restore_autostart()
        self.assertEqual(self.note()['start'],'STARTING')
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start']),(['vpn-boot'],None))
        self.assertEqual(len(self.started),1);self.assertEqual(self.records(),[])

    def test_an_owner_link_after_an_interrupted_pass_is_not_the_apps(self):
        with patch.object(p,'_start_stock',side_effect=Crash):
            with self.assertRaises(Crash):p.restore_autostart()
        rc=self.root/'etc/rc.d';(rc/'S95vpn-client').unlink();(rc/'S50vpn-client').symlink_to('../init.d/vpn-client')
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['boot_kept'],result['stock_start']),([],['vpn-boot'],None))
        self.assertEqual(self.started,[])

    def test_a_link_restored_in_an_earlier_boot_was_run_by_rcs_and_is_not_started(self):
        with patch.object(p,'_start_stock',side_effect=Crash):
            with self.assertRaises(Crash):p.restore_autostart()
        # a new boot: rcS saw S95vpn-client; the note belongs to the earlier boot, so the link is not proven the app's
        (self.root/'proc/sys/kernel/random/boot_id').write_text('22222222-2222-2222-2222-222222222222')
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['boot_kept'],result['stock_start']),([],['vpn-boot'],None))
        self.assertEqual(self.started,[])


class ApplyBeforeStockStart(Fixture):
    """a12-24 (plug alpha12-20/-21 P4, 13.11.2026): the flags restored in this pass reach netifd before the one stock start."""

    def note(self):return agent.read_json(self.runtime/p.STOCK_NOTE,None)

    def test_the_restored_flags_are_applied_once_between_the_write_and_the_stock_start(self):
        result=p.restore_autostart()
        self.assertEqual((result['restored'],result['stock_start'],result['code']),(['ovpnclient1','wgclient1'],'STARTED',None))
        self.assertEqual(self.events,['write','apply','stock'],'UCI write -> netifd apply -> stock vpn-client boot')
        note=self.note()
        self.assertEqual((note['start'],note['network'],note['network_sections']),('STARTED','APPLIED',['ovpnclient1','wgclient1']))
        self.assertTrue(any(line.startswith('PREP-STOCK-NETWORK-APPLIED: ubus call network reload for ovpnclient1, wgclient1')
                            for line in self.logged),self.logged)
        self.assertEqual(self.link(),'../init.d/vpn-client')
        p.restore_autostart()
        self.assertEqual(self.events.count('apply'),1,'one apply per boot, with the one start')

    def test_a1243_no_apply_while_gl_tunnel_switch_rotates(self):
        """a12-43 (plug -40/-41 P4: actions inside GL's own rotation made it worse): GL's tunnel-switch runs -> the reload is left out
        (note network SKIPPED, one line), the stock start still runs once."""
        with patch.object(p,"_gl_rotating",lambda:True):result=p.restore_autostart()
        self.assertEqual((result['restored'],result['stock_start']),(['ovpnclient1','wgclient1'],'STARTED'))
        self.assertEqual(self.events,['write','stock'])
        note=self.note()
        self.assertEqual((note['network'],note['network_sections']),('SKIPPED',['ovpnclient1','wgclient1']))
        self.assertTrue(any(line.startswith('PREP-STOCK-NETWORK-APPLY-FAILED: skipped for ovpnclient1, wgclient1') for line in self.logged),
                        self.logged)

    def test_a1243_gl_rotating_probe_never_raises_and_doubt_is_false(self):
        import gl_nudge
        with patch.object(gl_nudge,'switch_lock',lambda:1/0):self.assertFalse(p._gl_rotating())
        with patch.object(gl_nudge,'switch_lock',lambda:True):self.assertTrue(p._gl_rotating())
        with patch.object(gl_nudge,'switch_lock',lambda:False),patch.object(gl_nudge,'_run',lambda argv:'1 root /usr/bin/tunnel-switch.sh 5841'):
            self.assertTrue(p._gl_rotating())

    def test_no_apply_when_the_stock_client_already_ran_in_this_boot(self):
        (self.root/'tmp/run/vpn-client-booted').touch()
        result=p.restore_autostart()
        self.assertEqual((result['restored'],result['stock_start']),(['ovpnclient1','wgclient1'],None))
        self.assertEqual(self.events,['write'],'GL applies the flags as before; nothing is reloaded by the app')
        self.assertFalse(any('PREP-STOCK-NETWORK' in line for line in self.logged),self.logged)

    def test_no_apply_without_a_flag_restored_in_this_pass(self):
        for section in ('wgclient1','ovpnclient1'):self.values[section]['auto']='1'  # the owner changed both meanwhile
        result=p.restore_autostart()
        self.assertEqual((result['restored'],result['kept'],result['stock_start']),([],['ovpnclient1','wgclient1'],'STARTED'))
        self.assertEqual(self.events,['stock'],'no write, no apply: the stock start alone')
        self.assertNotIn('network',self.note())

    def test_no_apply_while_auto_is_on(self):
        calls=[]
        answers=lambda:(calls.append(1),{'mode':'off'} if len(calls)==1 else {'mode':'on'})[1]
        with patch.object(pair_auto,'intent',side_effect=answers):
            result=p.restore_autostart()
        self.assertEqual(result['stock_start'],'SKIPPED');self.assertNotIn('apply',self.events)

    def test_no_apply_on_an_unpinned_platform(self):
        with patch('rtp_boot.contract',side_effect=ValueError('RTP-BOOT-PRECONDITION-UNVERIFIED')):
            result=p.restore_autostart()
        self.assertEqual(result['stock_start'],'FAILED');self.assertEqual(self.events,['write'])

    def test_a_failed_apply_is_logged_and_the_stock_start_still_runs(self):
        for failure in ('rc','timeout','missing'):
            with self.subTest(failure):
                self.setUp()
                if failure=='rc':self.apply_rc=4
                elif failure=='timeout':self.apply_raises=subprocess.TimeoutExpired(list(p.STOCK_APPLY),p.STOCK_APPLY_WAIT)
                else:self.apply_raises=FileNotFoundError('ubus')
                result=p.restore_autostart()
                self.assertEqual((result['stock_start'],result['code']),('STARTED',None))
                self.assertEqual(self.events,['write','apply','stock'])
                self.assertEqual(self.note()['network'],'FAILED')
                self.assertTrue(any(line.startswith('PREP-STOCK-NETWORK-APPLY-FAILED: ubus call network reload') for line in self.logged),
                                self.logged)

    def test_a_pass_that_dies_after_the_flag_write_still_applies_them_before_the_stock_start(self):
        # a12-24 review (P4 follow-up, GLM LOW): the section records went with the write; the next pass restores no flag itself
        # but this boot's stock note names them, so netifd still gets them before the one stock start
        real=p._restore_boot
        with patch.object(p,'_restore_boot',side_effect=Crash):
            with self.assertRaises(Crash):p.restore_autostart()
        self.assertEqual(self.events,['write']);self.assertEqual(self.started,[])
        self.assertEqual(self.note()['restored_sections'],['ovpnclient1','wgclient1'])
        self.assertEqual(self.records(),['vpn-boot'],'only the vpn-boot record waits')
        with patch.object(p,'_restore_boot',side_effect=real):
            result=p.restore_autostart()
        self.assertEqual((result['restored'],result['boot_restored'],result['stock_start'],result['code']),([],['vpn-boot'],'STARTED',None))
        self.assertEqual(self.events,['write','apply','stock'],'the noted flags reach netifd before the stock start')
        self.assertEqual(self.link(),'../init.d/vpn-client','review P1: the minimal note never counts as links already made')
        note=self.note()
        self.assertEqual((note['network'],note['network_sections']),('APPLIED',['ovpnclient1','wgclient1']))
        p.restore_autostart();self.assertEqual(self.events.count('apply'),1)

    def test_a_note_of_an_earlier_boot_applies_nothing(self):
        with patch.object(p,'_restore_boot',side_effect=Crash):
            with self.assertRaises(Crash):p.restore_autostart()
        (self.root/'proc/sys/kernel/random/boot_id').write_text('22222222-2222-2222-2222-222222222222')
        result=p.restore_autostart()
        self.assertEqual(result['stock_start'],'STARTED');self.assertEqual(self.events,['write','stock'])

    def test_noted_sections_take_client_names_only(self):
        self.assertEqual(p._noted_sections({'restored_sections':['wgclient1','lan','../x',3,'ovpnclient2','wgclient1']}),
                         ['ovpnclient2','wgclient1'])
        for value in (None,{},{'restored_sections':'wgclient1'}):self.assertEqual(p._noted_sections(value),[])

    def test_the_lua_caller_waits_long_enough_for_the_whole_pass(self):
        # backend.lua runs `python3 preparation_control.py restore-autostart` with a fixed timeout: the writer (10 s), the
        # apply and the stock wait must fit, or the Lua line would report a timeout for a pass that is still working
        lua=(Path(p.__file__).resolve().parent/'lua/backend.lua').read_text(encoding='utf-8')
        import re
        match=re.search(r"\{'python3',M\.PREPARATION_CONTROL,'restore-autostart'\},\{timeout=([0-9]+)\}",lua)
        self.assertIsNotNone(match,'the Lua restore-autostart call')
        self.assertLess(10+p.STOCK_APPLY_WAIT+max(p.STOCK_START_WAIT,p.STOCK_REBUILD_WAIT)+10,int(match.group(1)))


class StockGraphRebuild(Fixture):
    """a12-72c (E2, stand 23.11 -72: Stop after a hang boot): the stock gate exists only because our own boot prefix made it, GL's rtp2.sh never
    built the route graph (no MARK rules): after PREP-BOOT-RESTORED the stock rebuild /usr/bin/rtp2.sh not_reload_network runs once and is checked."""

    def setUp(self):
        super().setUp()
        self.rebuilt=[];self.unrouted=True;self.rebuild_rc=0;self.rebuild_builds=True;self.lock_busy=False;self.rebuild_hangs=False
        (self.root/'tmp/run/vpn-client-booted').touch()  # our own prefix (rtp_boot.recovery_prefix) made the gate
        self.start(patch('rollback_recovery.unrouted_kernel',side_effect=lambda:self.unrouted))
        self.start(patch('rollback_recovery.rtp_lock_busy',side_effect=lambda:self.lock_busy))
        self.start(patch('rtp_boot.recovery_prefix',return_value=None))

    def fake_popen(self,argv,**kwargs):
        if list(argv)==list(p.STOCK_REBUILD):
            # Nano a12-72c X1/X7: the rebuild is never killed half way: Popen in its own session, bounded wait
            self.assertTrue(kwargs.get('start_new_session'))
            self.assertNotEqual(self.intent.get('mode'),'on')
            self.rebuilt.append(list(argv));self.events.append('rebuild')
            test=self
            class Process:
                def wait(self,timeout=None):
                    test.assertEqual(timeout,p.STOCK_REBUILD_WAIT)
                    if test.rebuild_hangs:raise subprocess.TimeoutExpired(argv,timeout)
                    if test.rebuild_rc==0 and test.rebuild_builds:test.unrouted=False
                    return test.rebuild_rc
                def kill(self):test.killed.append('kill')
                def terminate(self):test.killed.append('terminate')
            return Process()
        return super().fake_popen(argv,**kwargs)

    def note(self):return agent.read_json(self.runtime/p.STOCK_NOTE,None)

    def test_missing_graph_behind_our_own_gate_is_rebuilt_once_and_verified(self):
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start'],result['code']),(['vpn-boot'],'STARTED',None))
        self.assertEqual(self.rebuilt,[list(p.STOCK_REBUILD)]);self.assertEqual(self.started,[],'the stock entry is not run on a gate that exists')
        self.assertTrue(any(line.startswith('PREP-STOCK-VPN-STARTED') and 'rtp2.sh' in line for line in self.logged),self.logged)
        self.assertEqual((self.note()['start'],self.note().get('rebuild')),('STARTED',True))
        self.assertFalse(self.unrouted)

    def test_a_rebuild_that_leaves_the_kernel_unrouted_is_reported_not_claimed(self):
        self.rebuild_builds=False
        result=p.restore_autostart()
        self.assertEqual(result['stock_start'],'FAILED')
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-UNCONFIRMED' in line for line in self.logged),self.logged)

    def test_a_failed_rebuild_is_logged_and_never_repeated_in_this_boot(self):
        self.rebuild_rc=1
        result=p.restore_autostart()
        self.assertEqual(result['stock_start'],'FAILED')
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-START-EXIT' in line for line in self.logged),self.logged)
        self.state={};self.intent={};self.prepared_at=2500.0;self.prepare('vpn-boot')
        self.state={'phase':'STOPPED','started':1000.0,'owned':[]};self.intent={'mode':'off','revision':'r'}
        self.latch({'requested':3000.0,'request_source':'manual'})
        p.restore_autostart()
        self.assertEqual(len(self.rebuilt),1,'one try per boot')

    def test_a_slow_rebuild_is_never_killed(self):
        self.rebuild_hangs=True
        result=p.restore_autostart()
        self.assertEqual((result['stock_start'],self.killed),('FAILED',[]))
        self.assertTrue(any('PREP-STOCK-VPN-START-FAILED PREP-STOCK-VPN-START-TIMEOUT' in line for line in self.logged),self.logged)

    def test_a_graph_check_that_raises_is_told_and_nothing_is_rebuilt(self):
        with patch('rollback_recovery.unrouted_kernel',side_effect=RuntimeError('x')):
            result=p.restore_autostart()
        self.assertEqual((result['stock_start'],self.rebuilt),(None,[]))
        self.assertTrue(any('the kernel route graph could not be checked (RuntimeError)' in line for line in self.logged),self.logged)

    def test_a_graph_that_exists_is_left_alone(self):
        self.unrouted=False
        result=p.restore_autostart()
        self.assertEqual((result['boot_restored'],result['stock_start']),(['vpn-boot'],None))
        self.assertEqual(self.rebuilt,[]);self.assertEqual(self.started,[])

    def test_a_busy_vendor_lock_is_never_raced(self):
        self.lock_busy=True
        result=p.restore_autostart()
        self.assertEqual((result['stock_start'],self.rebuilt),(None,[]))

    def test_never_while_auto_is_on(self):
        calls=[]
        answers=lambda:(calls.append(1),{'mode':'off'} if len(calls)==1 else {'mode':'on'})[1]
        with patch.object(pair_auto,'intent',side_effect=answers):
            result=p.restore_autostart()
        self.assertEqual((result['stock_start'],self.rebuilt),('SKIPPED',[]))


if __name__=='__main__':unittest.main()
