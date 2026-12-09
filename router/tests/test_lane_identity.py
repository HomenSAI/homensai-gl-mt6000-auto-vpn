# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-65 F1 (lane_identity.py / lua/lane_identity.lua: a chosen lane survives GL's renumbering of its tunnel_id) and F7 (net_freeze,
option default off). Shared cases lane_identity_cases.json / net_freeze_cases.json, replayed by tests/lua/test_lane_identity.lua;
the monitor wiring (agent.lane_identity_pass) with a fake uci; the Telegram text of the findings; the setting plumbing."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE=Path(__file__).resolve().parent
LIB=HERE.parent/'files/usr/lib/homensai-vpn'
sys.path.insert(0,str(LIB));sys.path.insert(0,str(HERE))
import lane_identity as L  # noqa: E402
import net_freeze as N  # noqa: E402
import gen_lane_identity_cases as G  # noqa: E402

CASES=json.loads((HERE/'lane_identity_cases.json').read_text(encoding='utf-8'))
FREEZE=json.loads((HERE/'net_freeze_cases.json').read_text(encoding='utf-8'))
LUA=shutil.which('lua5.1') or shutil.which('lua')


class Shared(unittest.TestCase):
    def test_files_current(self):
        self.assertEqual((HERE/'lane_identity_cases.json').read_text(encoding='utf-8'),G.text(),'run python3 router/tests/gen_lane_identity_cases.py')
        self.assertEqual((HERE/'net_freeze_cases.json').read_text(encoding='utf-8'),G.freeze_text(),'run python3 router/tests/gen_lane_identity_cases.py')

    def test_rules(self):
        by={c['name']:c['expect'] for c in CASES['resolve']}
        stand=by['the stand: lanes_auto=7749, nothing remembered -> NOT-FOUND, no guess']
        self.assertEqual((stand['missing'],stand['remaps']),(['7749'],[]),'C2 of the marathon: no identity = only the code, never a guess')
        remap=by['remembered signature, GL renumbered 7749 -> 676: REMAPPED']
        self.assertEqual((remap['remaps'][0]['to'],remap['lanes_auto'],remap['lanes_character']),('676','676','676:stable'))
        self.assertEqual(by['owner turned rebinding off: NOT-FOUND even with the identity']['missing'],['7749'],'the owner setting decides')
        self.assertEqual(by['two lanes with the signature and the interfaces: no guess']['remaps'],[])
        self.assertEqual(by['the matching lane is the pair: never']['remaps'],[])
        self.assertEqual(by['two chosen, one renumbered; comma list and characters rewritten']['lanes_auto'],'676 8065')
        self.assertTrue(L.rebind_on({}),'ON by default (owner decision on lanes 21.11.2026)')
        steps=CASES['steps'][0]['expect']
        self.assertTrue(all(a[:4]==['uci','-q','-t','/var/run/homensai-vpn/lane-rebind'] for a in steps),'a private change directory only')
        self.assertEqual(steps[-1][4:],['commit','homensai_vpn'])
        f=CASES['findings'][0]['expect'][0]
        self.assertEqual((f['code'],f['severity'],f['lane']),('LANE-AUTO-NOT-FOUND','red',7749))
        off=FREEZE['plan'][0]['expect']
        self.assertEqual((off['writes'],off['saved'],off['status']['armed']),([],None,False),'F7: default off touches nothing')
        back=next(c for c in FREEZE['plan'] if c['name'].startswith('turned off: the originals'))['expect']
        self.assertEqual(sorted(back['writes']),[['panic','0'],['reboot','0'],['timeout','120']])
        zero=next(c for c in FREEZE['plan'] if c['name'].startswith('on with kernel.panic 0'))['expect']
        self.assertIn(['reboot',N.REBOOT],zero['writes'],'Nano X2: a panic must reboot')
        three=next(c for c in FREEZE['plan'] if c['name'].startswith('on: arm'))['expect']
        self.assertNotIn('reboot',[w[0] for w in three['writes']],'a positive kernel.panic stays as GL set it')
        self.assertEqual([w[0] for w in zero['writes']],['reboot','timeout','panic'],'Nano round 2 X2: hung_task_panic is armed LAST')
        self.assertEqual([w[0] for w in back['writes']],['panic','timeout','reboot'],'and disarmed FIRST')
        self.assertEqual(next(c for c in FREEZE['plan'] if c['name'].startswith('junk'))['expect']['status']['code'],N.UNSUPPORTED)

    def test_replay_python(self):
        for c in CASES['resolve']:self.assertEqual(L.resolve(copy.deepcopy(c['view']),copy.deepcopy(c['settings']),copy.deepcopy(c['memory']),CASES['now']),c['expect'],c['name'])
        for c in CASES['remember']:
            self.assertEqual(L.remember(copy.deepcopy(c['memory']),copy.deepcopy(c['view']),copy.deepcopy(c['settings']),CASES['now'],copy.deepcopy(c['applied'])),c['expect'],c['name'])
        for c in FREEZE['plan']:self.assertEqual(N.plan(c['enabled'],c['current'],c['saved']),c['expect'],c['name'])

    @unittest.skipUnless(LUA,'lua5.1 not installed')
    def test_lua_twin(self):
        r=subprocess.run([LUA,str(HERE/'lua/test_lane_identity.lua')],capture_output=True,text=True,timeout=300)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


class Telegram(unittest.TestCase):
    def test_finding_words(self):
        import lane_audit
        f=CASES['findings'][0]['expect'][0]
        ru=lane_audit.telegram_text(f,'ru')
        self.assertIn('полоса 7749 "Украина" — красный: Auto полосы не работает',ru)
        self.assertIn('LANE-AUTO-NOT-FOUND',ru)
        self.assertTrue(lane_audit.log_line(f).startswith('LANE-AUTO-NOT-FOUND: lane 7749'))


class Agent(unittest.TestCase):
    """agent.lane_identity_pass: the uci steps through the private delta, the pass settings updated, flash only on change."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();base=Path(self.tmp.name)
        import agent
        self.agent=agent
        self.patches=[mock.patch.object(agent,'RUNTIME',base/'run'),mock.patch.object(agent,'PERSIST',base/'etc')]
        for p in self.patches:p.start()
        agent.LANE_IDENTITY['memory']=None
        (base/'etc').mkdir();(base/'etc'/L.FILE).write_text(json.dumps(G.MEM_UA))
        self.base=base
    def tearDown(self):
        for p in self.patches:p.stop()
        self.agent.LANE_IDENTITY['memory']=None
        self.tmp.cleanup()

    def run_pass(self,rc=0,stored=None):
        calls=[]
        stored=stored or {'lanes_auto':'7749','lanes_character':'7749:stable'}
        def run(argv,**kw):
            calls.append(argv)
            if argv[0]=='uci' and argv[4]=='get':  # the words under the lock (Nano round 2 X1)
                key=argv[5].rsplit('.',1)[1]
                return subprocess.CompletedProcess(argv,0 if key in stored else 1,(stored.get(key,'')+chr(10)).encode())
            return subprocess.CompletedProcess(argv,rc if argv[0]=='uci' and 'revert' not in argv else 0)
        settings=G.settings(config=[{'lane_id':7749,'purpose':'Украина'}]);view=G.stand_view()
        with mock.patch.object(self.agent.subprocess,'run',side_effect=run):
            found=self.agent.lane_identity_pass(view,settings)
        return calls,settings,view,found

    def test_remap_written_and_applied(self):
        calls,settings,view,found=self.run_pass()
        uci=[c for c in calls if c[0]=='uci']
        self.assertEqual([c[4] for c in uci],['get','get','set','set','rename','commit'])
        self.assertEqual((settings['lanes_auto'],settings['lanes_character'],settings['lanes_config'][0]['lane_id']),('676','676:stable',676))
        self.assertEqual(view['identity'],{'rebind':True,'missing':[],'remaps':[{'from':'7749','to':'676'}],'deferred':[]})
        self.assertEqual([f['code'] for f in found],['LANE-AUTO-REMAPPED'])
        kept=json.loads((self.base/'etc'/L.FILE).read_text())
        self.assertIn('676',kept['lanes']);self.assertEqual(kept['remapped'][0]['to'],'676')

    def test_failed_uci_reverts_and_stays_not_found(self):
        calls,settings,view,found=self.run_pass(rc=1)
        self.assertIn('revert',calls[-2] if calls[-1][0]=='logger' else calls[-1])
        self.assertEqual(settings['lanes_auto'],'7749')
        self.assertEqual(view['identity']['missing'],['7749'])
        self.assertEqual([f['code'] for f in found],['LANE-AUTO-NOT-FOUND'])


    def test_busy_control_lock_defers_without_not_found(self):
        """Nano X1: the settings writer holds the control lock: no uci write, no NOT-FOUND, the remap waits for the next pass."""
        import fcntl
        (self.base/'run').mkdir(parents=True,exist_ok=True)
        fd=os.open(str(self.base/'run'/'auto-control.lock'),os.O_CREAT|os.O_RDWR,0o600)
        fcntl.flock(fd,fcntl.LOCK_EX)
        try:calls,settings,view,found=self.run_pass()
        finally:os.close(fd)
        self.assertEqual([c for c in calls if c[0]=='uci'],[])
        self.assertEqual(found,[])
        self.assertEqual((settings['lanes_auto'],view['identity']['deferred'],view['identity']['missing'],found),('7749',['7749'],[],[]))
        calls,settings,view,found=self.run_pass()
        self.assertEqual(settings['lanes_auto'],'676','the next pass writes it')

    def test_owner_save_meanwhile_defers(self):
        """Nano round 2 X1: the owner saved other lanes after the pass read the settings: nothing is written, the remap waits."""
        calls,settings,view,found=self.run_pass(stored={'lanes_auto':'8065','lanes_character':'8065:fast'})
        self.assertEqual([c[4] for c in calls if c[0]=='uci'],['get'])
        self.assertEqual((settings['lanes_auto'],view['identity']['deferred'],found),('7749',['7749'],[]))

    def test_a1266_unexpected_error_releases_the_control_lock(self):
        """Nano -65 p4 X2: an error outside the three handled kinds inside the remap never keeps auto-control.lock."""
        import fcntl
        with mock.patch.object(L,'apply',side_effect=TypeError('shape')):
            with self.assertRaises(TypeError):self.run_pass()
        fd=os.open(str(self.base/'run'/'auto-control.lock'),os.O_CREAT|os.O_RDWR,0o600)
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)  # raises BlockingIOError if the pass kept it
        finally:os.close(fd)


class NetFreezeAgent(unittest.TestCase):
    """agent.net_freeze_step (Lua twin: test_monitor_a1265.lua net_freeze)."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();base=Path(self.tmp.name)
        import agent
        self.agent=agent
        self.files={k:base/('proc_'+k) for k in N.FILES}
        for k,v in {'panic':'0','timeout':'120','reboot':'0'}.items():self.files[k].write_text(v+'\n')
        self.patches=[mock.patch.object(agent,'RUNTIME',base/'run'),mock.patch.object(N,'FILES',{k:str(v) for k,v in self.files.items()}),
                      mock.patch.object(agent.subprocess,'run')]
        for p in self.patches:p.start()
        (base/'run').mkdir()
        agent.NET_FREEZE.update(saved=None,enabled=None,status=None,failed=False)
        self.base=base
    def tearDown(self):
        for p in self.patches:p.stop()
        self.agent.NET_FREEZE.update(saved=None,enabled=None,status=None,failed=False)
        self.tmp.cleanup()

    def test_a1266_originals_not_kept_means_no_proc_write(self):
        """Nano -65 p4 X1: the originals could not be saved -> /proc is not touched, the status is not cached, the next pass arms."""
        with mock.patch.object(self.agent,'atomic_json',side_effect=OSError('ro')):
            status=self.agent.net_freeze_step({'net_freeze_reboot':True})
        self.assertTrue(status['write_failed'])
        self.assertEqual({k:v.read_text().strip() for k,v in self.files.items()},{'panic':'0','timeout':'120','reboot':'0'})
        self.assertIsNone(self.agent.NET_FREEZE['status'])
        status=self.agent.net_freeze_step({'net_freeze_reboot':True})
        self.assertNotIn('write_failed',status)
        self.assertEqual(self.files['panic'].read_text().strip(),N.PANIC)
        self.assertEqual(json.loads((self.base/'run'/self.agent.NET_FREEZE_SAVED).read_text()),{'panic':'0','timeout':'120','reboot':'0'})
        self.assertIsNone(self.agent.net_freeze_step({'net_freeze_reboot':False}))
        self.assertEqual({k:v.read_text().strip() for k,v in self.files.items()},{'panic':'0','timeout':'120','reboot':'0'},'off: originals back')
        self.assertFalse((self.base/'run'/self.agent.NET_FREEZE_SAVED).exists())


class Plumbing(unittest.TestCase):
    def test_setting_payloads(self):
        import setup_config
        main=setup_config.response_payload({'metric':'websites','lanes_rebind':False,'net_freeze_reboot':True})['main']
        self.assertEqual((main['lanes_rebind'],main['net_freeze_reboot']),('0','1'))
        with self.assertRaises(Exception):setup_config.response_payload({'metric':'websites','net_freeze_reboot':'yes'})
        inventory=(LIB/'inventory.lua').read_text(encoding='utf-8')
        self.assertIn("main.lanes_rebind=s.lanes_rebind~='0'",inventory)
        self.assertIn("main.net_freeze_reboot=s.net_freeze_reboot=='1'",inventory,'F7 is OFF unless the owner sets 1')


if __name__=='__main__':
    unittest.main()
