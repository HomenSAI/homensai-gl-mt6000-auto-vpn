"""a12-72d (stand 24.11.2026 test of -72c, Auto only; private/ownvpn/stage-v-72c/REPORT.ru.md, section "Ошибки Auto -72c"). Lua twin: tests/lua/test_a1272d_auto.lua
(shared cases: tests/a1272d_cases.json).

A1  the diagnostic line of the failure walk used string.format('%d') on a fractional age: the router's Lua raised (crash x3, LUA-AUTO-FALLBACK). Whole
    seconds by floor + '%.0f'; the Lua twin runs under the Lua 5.3 string.format emulation (tests/lua/strict_fmt.lua)
A3  a hand-off row of the monitor whose `from` is not the server the tunnel has now can never be claimed; it was counted as a hand-off ("hand-off in the
    file: yes") and blocked the walk's own first_next until the lapse: one dead WireGuard server ended on OpenVPN. A stale row is no hand-off
A2  an episode that has begun (the walk waits for its hand-off) releases the waiting blockers (VENDOR-SETTLING held every pass for gap_starve)
"""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(HERE))
import agent  # noqa: E402
import auto_control  # noqa: E402
import native_switch as native  # noqa: E402
import mt3000_manual_platform as platform  # noqa: E402
import pair_auto as pair  # noqa: E402
import server_pick as S  # noqa: E402
import test_failure_order_review as fo  # noqa: E402

CASES=json.loads((HERE/'a1272d_cases.json').read_text(encoding='utf-8'))
IFACE='wgclient1'
IDENT='wireguard:peer_2002'


class A1FloatTimes(fo.StepBase):
    """A1: the lapse line with the fractional times the stand really has (the monitor's round time and the wall clock are floats)."""
    def test_the_age_of_the_round_is_whole_seconds_whatever_the_fraction(self):
        for case in CASES['diag_age']:
            pair.server_first_reset();self.logs.clear()
            self.mem.files.pop('/run/'+S.CHANGE,None)
            self.mem.files['/run/'+S.RESULT]=json.dumps({'time':case['round'],'tunnels':[]})
            self.assertTrue(self.step(case['now']-4.0)[0])
            self.assertFalse(self.step(case['now'])[0])
            line=next(x for x in self.logs if 'no hand-off of the monitor' in x)
            self.assertIn('[saw: '+case['text']+';',line,case)

    def test_no_integer_format_directive_in_the_walk_of_pair_lua(self):
        """Lua 5.3 raises on a '%d' with a fractional number: the walk (server_first_step .. server_start) of pair.lua formats whole numbers with %.0f only."""
        text=(HERE.parent/'files/usr/lib/homensai-vpn/lua/pair.lua').read_text(encoding='utf-8')
        body=re.sub(r'--[^\n]*','',text[text.index('function M.server_first_step('):text.index('function M.server_start(')])
        found=[m.group(0) for m in re.finditer(r"string\.format\('[^']*%[-+ #0-9.]*[dixXcou]",body)]
        self.assertEqual(found,[])


class A3Stale(fo.StepBase):
    """A3: the hand-off row of the monitor names a server the tunnel no longer has (the round began before the previous change of this tunnel)."""
    def setUp(self):
        super().setUp()
        self.stale=dict(CASES['stale_row'][1]['row'])  # from 2001, the tunnel has 2002 now
        self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'5841':self.stale}})
        cands=[{'profile':'10004_2002','alive':False,'latency_ms':None},{'profile':'10004_2000','alive':True,'latency_ms':20},
               {'profile':'10004_2003','alive':True,'latency_ms':30}]
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[{'tunnel_id':5841,'protocol':'wireguard','interface':IFACE,'current':'10004_2002','candidates':cands}]})
        io=self.mem.io();io['persist']='/etc/hv';io['exec']=lambda argv,t=None:(0,CASES['uci']) if argv[:4]==['uci','-q','-X','show'] else (1,'')
        p=patch.object(pair,'SERVER_IO',io);p.start();self.addCleanup(p.stop)
        self.io=io;self.claims=[]

    def start_and_claim(self,*a,**k):
        for r in S.hand_rows(self.io['read']('/run/'+S.CHANGE)):
            if r['interface']==k['first']:self.claims.append(S.claim(self.io,r,100.0))
        return False

    def run_step(self,now):
        with patch.object(pair,'server_start',side_effect=self.start_and_claim):
            return pair.server_first_step(Mock(),self.state,self.SETTINGS,1,{},IDENT,IFACE,now)

    def test_a_stale_row_is_replaced_by_the_walks_own_hand_off_and_can_be_claimed(self):
        self.assertTrue(self.run_step(100.0))
        self.assertEqual(len(self.claims),1);self.assertIsNotNone(self.claims[0],'the row the walk starts from is claimable')
        row=S.hand_rows(self.io['read']('/run/'+S.CHANGE))[0]
        self.assertEqual((row['from'],row['to']),('10004_2002','10004_2000'),'built from the last round: the live one with the lowest latency')

    def test_a_stale_row_alone_does_not_keep_the_walk_waiting_for_the_whole_limit(self):
        """No round to build from: before the fix the stale row counted as "hand-off in the file: yes" and the walk waited 25 s for nothing."""
        self.mem.files.pop('/run/'+S.RESULT)
        self.assertTrue(self.run_step(100.0));self.assertTrue(self.run_step(102.9))
        self.assertFalse(self.run_step(103.0),'no hand-off proves a change possible: the pair does not wait 25 s for a row nobody can claim')
        line=next(x for x in self.logs if 'no hand-off of the monitor' in x)
        self.assertIn('1 stale hand-off row ignored',line)

    def test_a_claimable_row_is_left_alone(self):
        self.mem.files['/run/'+S.CHANGE]=json.dumps({'rows':{'5841':CASES['stale_row'][0]['row']}})
        self.assertTrue(self.run_step(100.0))
        self.assertEqual(S.hand_rows(self.io['read']('/run/'+S.CHANGE))[0]['to'],'10004_2003','the monitor\'s row stays')
        self.assertTrue(self.claims and all(c is not None for c in self.claims))

    def test_an_unreadable_uci_keeps_the_old_behaviour(self):
        self.io['exec']=lambda argv,t=None:(1,'')
        self.assertTrue(self.run_step(100.0))
        self.assertEqual(S.hand_rows(self.io['read']('/run/'+S.CHANGE))[0]['from'],'10004_2001','not known: the row counts, nothing is replaced')

    def test_stale_row_shared_cases(self):
        for case in CASES['stale_row']:
            io={'exec':lambda argv,t=None,rc=case['rc']:(rc,CASES['uci'])}
            self.assertEqual(S.stale_row(io,case['row'],case['now']),case['stale'],case['name'])


class A2Episode(fo.StepBase):
    """A2: an episode that has begun releases the waiting blockers."""
    def test_the_waiting_walk_is_an_episode(self):
        self.mem.files.pop('/run/'+S.CHANGE)
        self.assertFalse(pair.server_first_tried(100.0))
        self.assertTrue(self.step(100.0)[0])  # no proof: "waiting up to 3 s"
        self.assertTrue(pair.server_first_tried(101.0),'the walk has begun: VENDOR-SETTLING does not hold the next passes')
        self.assertTrue(pair.server_first_tried(149.0))
        self.assertFalse(pair.server_first_tried(151.0),'the episode is forgotten after 2 * wait without a pass')
        pair.server_first_reset();self.assertFalse(pair.server_first_tried(100.0))


class A4PreWait(unittest.TestCase):
    """A4: the vendor worker is busy for minutes after a boot."""
    SEL={'source':{'id':'wireguard:peer_1','interface':'wgclient1'},'target':{'id':'openvpn:1_1','interface':'ovpnclient1'},
         'source_rule':'a','target_rule':'b','direction':'first','process_bindings':None,'order':['a','b'],'hash':'c'*64}

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.runtime=root/'run';self.persist=root/'persist'
        self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control,native):
            for name,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,name):
                    p=patch.object(module,name,value);p.start();self.addCleanup(p.stop)
        self.revision=auto_control.current_revision()
        self.logs=[]
        p=patch.object(pair,'_log',self.logs.append);p.start();self.addCleanup(p.stop)
        pair.PRE_BUSY.clear();self.addCleanup(pair.PRE_BUSY.clear)
        self.rows=[{'.name':k,'proto':v,'auto':'0','disabled':'1','config':'selected'} for k,v in pair.INTERFACES.items()]

    def begin(self,busy,wait):
        backend=Mock();backend.devices.return_value=['wgclient1','ovpnclient1']
        workers=Mock(side_effect=busy) if isinstance(busy,Exception) else Mock(return_value={'busy':busy,'verified':True,'time':1.0})
        with patch.object(pair,'preflight',return_value=self.SEL),patch.object(pair,'network',return_value=self.rows),patch.object(pair,'configs',return_value={}),\
                patch.object(pair,'quiet'),patch.object(pair,'set_disabled'),patch.object(native,'forward_dispatch'),\
                patch('mt3000_manual_platform._workers',workers),patch('native_platform.wait_quiet',wait) as w,\
                patch('mt3000_manual_platform.busy_names',return_value=['ovpnclient.sh','tunnel-switch.lock']):
            try:return pair.begin(backend,{},{'id':'a'*32,'revision':self.revision}),backend,w
            except ValueError as error:return error,backend,w

    def test_a_busy_worker_is_waited_for_before_anything_is_acquired(self):
        got,backend,wait=self.begin(2,Mock(side_effect=ValueError('VENDOR-WORKER-BUSY')))
        self.assertIsInstance(got,ValueError);self.assertEqual(str(got),'VENDOR-WORKER-BUSY')
        wait.assert_called_once()
        self.assertFalse((self.persist/'pair-auto-state.json').exists(),'no STARTING record: nothing to clean up, no STARTING -> STOPPED cycle')
        backend.guard.assert_not_called()
        line=next(x for x in self.logs if x.startswith('PAIR-WAITING-VENDOR'))
        self.assertIn('ovpnclient.sh, tunnel-switch.lock',line);self.assertIn('before it acquires anything',line)
        self.assertTrue(line.startswith('PAIR-WAITING-VENDOR VPN-PAIR-163 (005-001-163): '),'code + numeric code + decoding')

    def test_the_log_line_comes_once_per_minute_not_per_tick(self):
        for _ in range(3):self.begin(2,Mock(side_effect=ValueError('VENDOR-WORKER-BUSY')))
        self.assertEqual(len([x for x in self.logs if x.startswith('PAIR-WAITING-VENDOR')]),1)

    def test_a_worker_that_becomes_quiet_lets_the_start_go_on(self):
        got,backend,wait=self.begin(2,Mock(return_value=None))
        self.assertIsInstance(got,dict);self.assertEqual(got['phase'],'RUNNING');wait.assert_called_once()
        self.assertEqual(pair.PRE_BUSY,{},'the episode is over')

    def test_a_quiet_worker_costs_one_read_and_no_wait(self):
        got,backend,wait=self.begin(0,Mock(side_effect=AssertionError('no wait for a quiet worker')))
        self.assertEqual(got['phase'],'RUNNING');wait.assert_not_called()

    def test_an_unreadable_worker_state_is_no_evidence_of_busy(self):
        got,backend,wait=self.begin(ValueError('unverified lock record'),Mock(side_effect=AssertionError('unknown is not busy')))
        self.assertEqual(got['phase'],'RUNNING');wait.assert_not_called()

    def test_the_wait_publishes_the_waiting_reason(self):
        published=[]
        def waiting(seconds,sample=None):
            sample(1e12);raise ValueError('VENDOR-WORKER-BUSY')
        with patch.object(native,'publish',side_effect=published.append):
            self.begin(1,waiting)
        self.assertEqual(published[0]['reason'],'PAIR-WAITING-VENDOR');self.assertEqual(published[0]['blockers'],['VENDOR-WORKER-BUSY']);self.assertEqual(published[0]['state'],'ARMED')


class A4Names(unittest.TestCase):
    """A4: what holds the vendor worker, by name (shared with the Lua twin: tests/a1272d_cases.json busy_names)."""
    def make_proc(self,root,pid,comm,args):
        d=Path(root)/'proc'/str(pid);d.mkdir(parents=True)
        (d/'stat').write_text('%d (%s) S 1 1 1 0 -1 4194560 '%(pid,comm)+' '.join(['0']*14)+'\n')
        (d/'cmdline').write_bytes(b'\0'.join(a.encode() for a in args)+b'\0')
        (d/'wchan').write_text('do_wait')

    def test_busy_names_shared_cases(self):
        for case in CASES['busy_names']:
            with tempfile.TemporaryDirectory() as root:
                (Path(root)/'proc').mkdir();(Path(root)/'run').mkdir()
                for pid,comm,args in case['procs']:self.make_proc(root,pid,comm,args)
                for name in case.get('run_files',[]):(Path(root)/'run'/name).write_text('')
                with patch.object(platform,'PROC_ROOT',Path(root)/'proc'),patch.object(platform,'RUN_ROOT',Path(root)/'run'),\
                        patch.object(platform,'RTP_LOCK',Path(root)/'tmp'/'rtp2.lock'),patch.object(platform,'FIREWALL_LOCKS',()):
                    self.assertEqual(platform.busy_names(),case['names'],case['name'])
                    self.assertEqual(platform._process_walk(),case['busy'],case['name'])


class A4Holders(unittest.TestCase):
    def test_the_holders_travel_to_the_log_line(self):
        row={'kind':'workers','mark':'no-file','workers':1,'holders':['ovpnclient.sh','hotplug-call']}
        lines=[]
        backend=Mock();backend.vendor_busy_seen=lambda scan:dict(row)
        pair.BUSY_TRACK[0]=None;self.addCleanup(lambda:pair.BUSY_TRACK.__setitem__(0,None))
        with patch.object(pair,'_log',lines.append):
            for now in range(0,160,20):
                with patch.object(pair.time,'monotonic',return_value=now):
                    pair.busy_fields(backend,['VENDOR-WORKER-BUSY'],{})
        self.assertTrue(any('vendor workers seen 1 (ovpnclient.sh, hotplug-call); observed only' in x for x in lines),lines)


if __name__=='__main__':unittest.main()
