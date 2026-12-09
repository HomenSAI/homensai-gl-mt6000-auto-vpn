"""a12-63 F2: fw_zone_restore.py - a lost GL firewall zone of a pair tunnel: detection (FW3-TUNNEL-ZONE-MISSING), restore from the zone of the same
kind (setting fw_zone_restore, default OFF), backup, ONE reload, limits. The router (uci, reload, flash) is a fake; the pure cases are shared
with the Lua twin (fw_zone_restore_cases.json)."""
import json
import os
import sys
import tempfile
import unittest

HERE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,os.environ.get('HOMENSAI_PY',os.path.join(HERE,'..','files','usr','lib','homensai-vpn')))
import fw_zone_restore as F  # noqa: E402

CASES=json.load(open(os.path.join(HERE,'fw_zone_restore_cases.json'),encoding='utf-8'))['cases']
FULL=CASES[0]['text']


class Fake:
    def __init__(self,text,allowed=False,apply_ok=True):
        self.text=text;self.on=allowed;self.apply_ok=apply_ok;self.calls=[];self.backups=[];self.sig=[1,len(text)];self.want=[]
    def allowed(self):return self.on
    pending=False
    def pending_delta(self):return self.pending
    def firewall_sig(self):return list(self.sig)
    def read_firewall(self):return self.text
    def backup(self,text):self.calls.append('backup');self.backups.append(text);return '/etc/homensai-vpn/firewall-before-zone-restore-1.bak'
    def apply(self,ops):
        self.calls.append('apply')
        if not self.apply_ok:self.calls.append('revert');return False
        self.ops=ops;return True
    def commit(self):
        self.calls.append('commit')
        for t in F.decide(self.text,self.want)['plans']:  # the commit makes the zone visible in the config text
            self.text+="\nconfig zone '%s'\n\toption name '%s'\n"%(t,t)
        self.sig=[self.sig[0]+1,len(self.text)];return True
    def reload(self):self.calls.append('reload');return True


class Case(unittest.TestCase):
    def setUp(self):
        d=tempfile.mkdtemp();F.STATE_PATH=os.path.join(d,'state.json');F.NOTICES_PATH=os.path.join(d,'notices.json')
        self.logs=[];F._log=self.logs.append

    def test_shared_pure_cases(self):
        for c in CASES:
            with self.subTest(c['name']):
                d=F.decide(c['text'],c['tunnels'])
                got={'missing':d['missing'],'no_template':d['no_template'],'plans':{k:{'template':v[0],'ops':[list(o) for o in v[1]]} for k,v in d['plans'].items()}}
                self.assertEqual(got,c['expect'])

    def test_uci_missing_is_the_detection_for_the_status(self):
        self.assertEqual(F.uci_missing(['wgclient1','wgclient2'],Fake(FULL)),['wgclient2'])
        self.assertEqual(F.uci_missing(['wgclient1'],Fake(FULL)),[])
        class Unreadable(Fake):
            def read_firewall(self):return None
        self.assertEqual(F.uci_missing(['wgclient2'],Unreadable('')),[],'unknown is not missing')

    def test_missing_zone_forbidden_gives_the_code_only(self):
        s=Fake(FULL,allowed=False);s.want=['wgclient2']
        self.assertEqual(F.tick(s,tunnels=['wgclient1','wgclient2'],now=100.0),'REPORTED')
        self.assertEqual(s.calls,[],'nothing written, no backup, no reload')
        self.assertTrue(any(l.startswith('FW3-TUNNEL-ZONE-MISSING') and 'wgclient2' in l for l in self.logs))
        items=json.load(open(F.NOTICES_PATH))['items']
        self.assertEqual([(i['code'],i['interface']) for i in items],[('FW3-TUNNEL-ZONE-MISSING','wgclient2')])
        F.tick(s,tunnels=['wgclient1','wgclient2'],now=100.0+F.RECHECK_EVERY+1)
        self.assertEqual(len(json.load(open(F.NOTICES_PATH))['items']),1,'one notice per tunnel and boot')

    def test_missing_zone_allowed_restores_with_backup_and_one_reload(self):
        s=Fake(FULL,allowed=True);s.want=['wgclient2']
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient1','wgclient2'],now=100.0),'RESTORED')
        self.assertEqual(s.calls,['backup','apply','commit','reload'],'backup first, ONE reload last')
        self.assertEqual(s.backups,[FULL])
        self.assertIn(['set','firewall.wgclient2.name','wgclient2'],[list(o) for o in s.ops])
        self.assertTrue(all(o[1].startswith(('firewall.wgclient2','firewall.lan2wgclient2','firewall.guest2wgclient2')) for o in s.ops),
                        'only sections of the new zone are written, no other zone is touched')
        self.assertTrue(any(l.startswith('FW3-TUNNEL-ZONE-RESTORED') and 'wgclient2' in l and 'wgclient1' in l for l in self.logs))
        codes=[i['code'] for i in json.load(open(F.NOTICES_PATH))['items']]
        self.assertEqual(codes,['FW3-TUNNEL-ZONE-MISSING','FW3-TUNNEL-ZONE-RESTORED'])
        self.assertEqual(F.tick(s,tunnels=['wgclient1','wgclient2'],now=100.0+F.RECHECK_EVERY+1),'OK','the zone is there now: no second reload')
        self.assertEqual(s.calls.count('reload'),1)

    def test_no_template_or_busy_or_failed_writes_nothing_more(self):
        s=Fake(CASES[3]['text'],allowed=True);s.want=['wgclient2']
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=1.0),'REPORTED');self.assertEqual(s.calls,[],'no template of the same kind: nothing written')
        s=Fake(FULL,allowed=True);s.want=['wgclient2']
        self.assertEqual(F.tick(s,busy=lambda:True,tunnels=['wgclient2'],now=1.0),'BUSY');self.assertEqual(s.calls,[])
        d=tempfile.mkdtemp();F.STATE_PATH=os.path.join(d,'s2.json')
        s=Fake(FULL,allowed=True,apply_ok=False);s.want=['wgclient2']
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=1.0),'FAILED')
        self.assertEqual(s.calls,['backup','apply','revert'],'no commit, no reload after a refused uci change')

    def test_foreign_pending_uci_change_is_never_published_or_reverted(self):
        s=Fake(FULL,allowed=True);s.want=['wgclient2'];s.pending=True
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=1.0),'REPORTED');self.assertEqual(s.calls,[])

    def test_the_template_network_option_is_not_copied(self):
        text=FULL.replace("	list network 'wgclient1'","	option network 'wgclient1'")
        ops=F.decide(text,['wgclient2'])['plans']['wgclient2'][1]
        self.assertEqual([o for o in ops if o[1]=='firewall.wgclient2.network'],[('add_list','firewall.wgclient2.network','wgclient2')])

    def test_limits_between_tries(self):
        s=Fake(FULL,allowed=True,apply_ok=False);s.want=['wgclient2']
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=1.0),'FAILED')
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=1.0+F.RECHECK_EVERY+1),'LIMIT','at most one try per MIN_BETWEEN s')
        self.assertEqual(s.calls.count('apply'),1)

    def test_own_vpn_mode_is_quiet_then_gl_settles(self):
        # a12-103 (stand -101: VPN-SRV-048 while the own VPN module returned to GL - the zone was back a minute later)
        F._wall=lambda:1000.0
        s=Fake(FULL,allowed=True);s.want=['wgclient2'];s.mode=('restoring',900.0);s.own_mode=lambda:s.mode
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=100.0),'OWN')
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=105.0),'SKIP')
        s.mode=('on',900.0)
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=100.0+F.OWN_RECHECK),'OWN','looked at again after OWN_RECHECK s')
        s.mode=('off',None)  # the return is over: GL gets OWN_SETTLE s from the last pass that saw the module
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=150.0),'SETTLING')
        self.assertEqual((s.calls,self.logs),([],[]),'nothing said, nothing written while the module owns / GL settles')
        self.assertFalse(os.path.exists(F.NOTICES_PATH))
        s.text+="\nconfig zone 'wgclient2'\n\toption name 'wgclient2'\n";s.sig=[2,len(s.text)]  # GL rebuilt it
        self.assertEqual(F.tick(s,busy=lambda:False,tunnels=['wgclient2'],now=170.0),'OK')
        self.assertFalse(os.path.exists(F.NOTICES_PATH),'never said: the zone came back')

    def test_still_missing_after_the_settle_is_said(self):
        F._wall=lambda:1000.0
        s=Fake(FULL,allowed=False);s.want=['wgclient2'];s.mode=('off',1000.0-30);s.own_mode=lambda:s.mode
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=5.0),'SETTLING','the mode file went off 30 s ago (a boot: no pass saw it)')
        F._wall=lambda:1000.0+F.OWN_SETTLE
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=5.0+F.OWN_RECHECK),'REPORTED')
        self.assertEqual([i['code'] for i in json.load(open(F.NOTICES_PATH))['items']],['FW3-TUNNEL-ZONE-MISSING'])
        s.mode=('unknown',None)  # Nano fix103 X2: a damaged mode file never keeps the notice quiet for ever
        d=tempfile.mkdtemp();F.STATE_PATH=os.path.join(d,'s3.json');F.NOTICES_PATH=os.path.join(d,'n3.json')
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=50.0),'REPORTED')
        for m in ('on','enabling','restoring'):
            d=tempfile.mkdtemp();F.STATE_PATH=os.path.join(d,'s4.json');F.NOTICES_PATH=os.path.join(d,'n4.json')
            s.mode=(m,None)
            self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=50.0),'OWN',m)

    def test_a12_106_quiet_until_gls_clients_of_the_copy_are_up(self):
        # stand -105 R2: GL rebuilt the zone of ovpnclient3 only when that client came up, ~110 s after the module went off
        F._wall=lambda:1000.0
        s=Fake(FULL,allowed=False);s.want=['wgclient2'];s.mode=('off',1000.0-100);s.own_mode=lambda:s.mode
        s.waiting=True;s.own_clients_waiting=lambda:s.waiting
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=5.0),'SETTLING','100 s after off, GL clients of the copy not up yet')
        F._wall=lambda:1000.0+F.OWN_SETTLE_MAX-100-1
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=5.0+F.OWN_RECHECK),'SETTLING')
        self.assertFalse(os.path.exists(F.NOTICES_PATH))
        F._wall=lambda:1000.0+F.OWN_SETTLE_MAX-100  # never longer than OWN_SETTLE_MAX after off
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=5.0+2*F.OWN_RECHECK),'REPORTED')
        d=tempfile.mkdtemp();F.STATE_PATH=os.path.join(d,'s5.json');F.NOTICES_PATH=os.path.join(d,'n5.json')
        F._wall=lambda:1000.0
        s.waiting=False  # the clients are up: the zone is judged at once after OWN_SETTLE
        self.assertEqual(F.tick(s,tunnels=['wgclient2'],now=50.0),'REPORTED')
        self.assertEqual(F.OWN_SETTLE_MAX,300)

    def test_a12_106_clients_of_the_copy_on_the_router(self):
        d=tempfile.mkdtemp();old=(F.OWN_COPY,F.OWN_WATCH,F.SYS_NET)
        try:
            F.OWN_COPY=os.path.join(d,'gl-backup.prev.json');F.OWN_WATCH=os.path.join(d,'gl-lan-watch.json');F.SYS_NET=os.path.join(d,'net')
            self.assertEqual(F.copy_clients({'up':['wgclient2','bad'],'lan':['ovpnclient3','wgclient2'],'clients':[{'iface':'wgclient9'}]}),
                             ['ovpnclient3','wgclient2'])
            self.assertTrue(F.System().own_clients_waiting(),'no copy readable: wait (bounded by OWN_SETTLE_MAX)')
            with open(F.OWN_COPY,'w') as f:json.dump({'up':['wgclient2'],'lan':['ovpnclient3']},f)
            self.assertTrue(F.System().own_clients_waiting(),'no device yet')
            for n,flags in (('wgclient2','0x1091'),('ovpnclient3','0x1090')):
                os.makedirs(os.path.join(F.SYS_NET,n));open(os.path.join(F.SYS_NET,n,'flags'),'w').write(flags+'\n')
            self.assertTrue(F.System().own_clients_waiting(),'ovpnclient3 exists but is down')
            open(os.path.join(F.SYS_NET,'ovpnclient3','flags'),'w').write('0x1091\n')
            self.assertFalse(F.System().own_clients_waiting())
            open(F.OWN_WATCH,'w').write('{}')
            self.assertTrue(F.System().own_clients_waiting(),'the module still watches GL\'s LAN clients')
            os.remove(F.OWN_WATCH)
            with open(F.OWN_COPY,'w') as f:json.dump({'up':[],'lan':[]},f)
            self.assertFalse(F.System().own_clients_waiting(),'the copy names no client: nothing to wait for')
        finally:
            F.OWN_COPY,F.OWN_WATCH,F.SYS_NET=old

    @unittest.skipIf(os.name!='posix','auto_control needs fcntl (the router / the CI image)')
    def test_own_mode_of_the_router_reads_the_truth_table(self):
        d=tempfile.mkdtemp();old=F.OWN_MODE_FILE
        try:
            F.OWN_MODE_FILE=os.path.join(d,'mode.json')
            self.assertEqual(F.System().own_mode(),('off',None))
            with open(F.OWN_MODE_FILE,'w') as f:json.dump({'mode':'restoring'},f)
            mode,changed=F.System().own_mode()
            self.assertEqual(mode,'restoring');self.assertIsInstance(changed,float)
            with open(F.OWN_MODE_FILE,'w') as f:f.write('{')
            self.assertEqual(F.System().own_mode()[0],'unknown')
            os.remove(F.OWN_MODE_FILE)
            with open(os.path.join(d,'gl-backup.json'),'w') as f:f.write('{}')  # a takeover mark beside NO mode file: still off here
            self.assertEqual(F.System().own_mode(),('off',None))
        finally:
            F.OWN_MODE_FILE=old

    def tearDown(self):
        F._wall=_WALL


_WALL=F._wall


if __name__=='__main__':unittest.main()
