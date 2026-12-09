"""a12-72c (stand 23.11.2026 test of -72, Auto only; private/fix-a1270/test72-auto/REPORT.ru.md). Lua twin: tests/lua/test_a1272c_auto.lua.

E3  the give-up with no healthy channel starts the pair clients netifd reports stopped (live_rescue -> revive_pair_clients)
E9  the Lua supervisor crashed three times with 'code OVERSIZE-FILE' (platform.acceleration_key read a config longer than 4096 bytes):
    Python reads the first 4096 bytes (the Lua test checks the same cut)
E11 SERVER-PICKED, WG-SERVER-NO-HANDSHAKE, PAIR-SERVER-FIRST and LANE-SERVER-REPAIR syslog lines carry their numeric code
E3  the lapse line of the failure walk says what the pass saw (round, uplink, first_next, why a hand-off row ended silently); E5 proven WireGuard
    servers first (tests/server_walk_cases.json)
E12 the repair of a missing route-policy graph after a reboot: the lease covers the stock rtp2.sh reserve of the lane budget, and a repair the
    child refused before it wrote anything is not charged (no PAIR-RATE-LIMIT)
"""
import json
from pathlib import Path
import re
import sys
import time
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'files/usr/lib/homensai-vpn'))
sys.path.insert(0,str(HERE))
import native_switch as native
import channel_model as CM
import lane_apply as A
import server_pick as S
import test_a1265_b as base
import test_boot_held as bh
import test_failure_order_review as fo
import pair_auto as pair

CASES=json.loads((HERE/'a1272c_cases.json').read_text(encoding='utf-8'))
LIB=HERE.parent/'files/usr/lib/homensai-vpn'


class NumericCodes(unittest.TestCase):
    """E11: the shared cases (tests/a1272c_cases.json) are the same strings the Lua twin checks."""

    def test_server_pick_log_lines(self):
        tunnel={'tunnel_id':4192,'protocol':'openvpn'}
        for code,prefix in CASES['server_pick_prefix'].items():
            line=S.log_line(getattr(S,code),tunnel,None)
            self.assertTrue(line.startswith(prefix),(code,line))

    def test_server_first_and_lane_repair_tags(self):
        self.assertEqual(CM.SERVER_FIRST_LOG,CASES['server_first_log'])
        self.assertEqual(CM.SERVER_FIRST_CODE,'PAIR-SERVER-FIRST','the state reason keeps the bare code')
        self.assertEqual(A.LOG_NUMERIC[A.REPAIR_OK],CASES['lane_repair_numeric'])

    def test_every_server_first_syslog_line_uses_the_tagged_code(self):
        source=(LIB/'pair_auto.py').read_text(encoding='utf-8')
        for line in source.splitlines():
            if re.search(r"_log\(|io\['log'\]\(",line):
                self.assertNotIn("'PAIR-SERVER-FIRST'",line,'bare code in a log line')
                self.assertNotIn('CM.SERVER_FIRST_CODE',line,'untagged code in a log line')
        lua=(LIB/'lua/pair.lua').read_text(encoding='utf-8')
        for line in lua.splitlines():
            if re.search(r"log\(",line):
                self.assertNotIn('CM.SERVER_FIRST_CODE',line,'untagged code in a Lua log line')
                self.assertNotIn("'PAIR-SERVER-FIRST:",line,'bare code in a Lua log line')

    def test_the_numeric_codes_exist_in_the_error_database(self):
        db=json.loads((HERE.parents[1]/'vendor/errors/errors.VPN.json').read_text(encoding='utf-8'))
        rows={}

        def walk(o):
            if isinstance(o,dict):
                if isinstance(o.get('code'),str) and isinstance(o.get('number'),str):rows[o['code']]=o['number']
                for v in o.values():walk(v)
            elif isinstance(o,list):
                for v in o:walk(v)
        walk(db)
        for code,number in (('VPN-SRV-022','005-010-022'),('VPN-SRV-050','005-010-050'),('VPN-PAIR-401','005-001-401'),('VPN-PAIR-375','005-001-375')):
            self.assertEqual(rows.get(code),number)


class RescueRevive(base.GiveUpRescue):
    """E3: nothing is proven working (the primary's server is dead, the reserve was taken down by the failed switch's rollback)."""

    def profiles(self,journal):
        return {'profiles':[{'id':journal['target'],'interface':'ovpnclient3'},{'id':journal['source'],'interface':'wgclient2'}]}

    def test_e3_no_healthy_channel_starts_the_stopped_pair_clients(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=False;self.b.health_of[journal['target']]=False
        started=[]
        self.b.tunnel_start=lambda profile:(started.append(profile['interface']),True)[1]
        with patch.object(native,'inventory',return_value=self.profiles(journal)),patch.object(native,'safe_log') as log:
            self.assertFalse(native.live_rescue(self.b,journal))
        self.assertEqual(started,['ovpnclient3','wgclient2'])
        self.assertTrue(any('PAIR-RECOVERY-REVIVE: client ovpnclient3 started' in call.args[0] for call in log.call_args_list),log.call_args_list)
        self.assertEqual(native.journal_read()['phase'],'APPLYING','nothing else is touched')

    def test_e3_a_proven_carrier_starts_nothing(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=True
        started=[]
        self.b.tunnel_start=lambda profile:(started.append(profile['interface']),True)[1]
        with patch.object(native,'inventory',return_value=self.profiles(journal)):
            self.assertFalse(native.live_rescue(self.b,journal))
        self.assertEqual(started,[])

    def test_e3_a_raising_or_refusing_starter_never_breaks_the_give_up(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=False;self.b.health_of[journal['target']]=False

        def boom(profile):raise OSError('ubus')
        self.b.tunnel_start=boom
        with patch.object(native,'inventory',return_value=self.profiles(journal)):
            self.assertFalse(native.live_rescue(self.b,journal))
            self.b.tunnel_start=lambda profile:False
            self.assertFalse(native.live_rescue(self.b,journal))
        self.assertEqual(native.revive_pair_clients(object(),journal),[],'a backend without tunnel_start')

    def test_e3_a_revived_reserve_then_carries_the_lan(self):
        journal=self.interrupted_forward()
        self.b.health_of[journal['source']]=False;self.b.health_of[journal['target']]=False
        self.b.tunnel_start=lambda profile:(self.b.health_of.__setitem__(journal['target'],True),True)[1]
        with patch.object(native,'inventory',return_value=self.profiles(journal)):
            self.assertFalse(native.live_rescue(self.b,journal),'this check only starts the client')
            self.assertTrue(native.live_rescue(self.b,journal),'the next check (30 s later) proves it and moves the LAN')
        self.assertEqual(native.journal_read()['phase'],'HELD-ON-RESERVE')



class LaneBackend:
    """A backend with a lane view only (native_switch.budget_of reads lane_budget)."""
    def __init__(self,count):self.count=count
    def lane_budget(self):return native.lane_budget(self.count)


class E12Lease(unittest.TestCase):
    """E12: the lease of a transaction covers RTP_DISPATCH_RESERVE + lane_extra (stand -72: 3 lanes, a 180 s lease, 172.8 s left, 175 s needed)."""

    def test_lease_seconds_follow_the_lane_budget_shared_cases(self):
        for count,want in CASES['lease_seconds'].items():
            self.assertEqual(pair.lease_seconds(LaneBackend(int(count))),want,count)
            self.assertEqual(native.lane_budget(int(count))[3],CASES['lane_extra'][count],count)
        self.assertEqual(pair.lease_seconds(None),180)
        self.assertEqual(pair.lease_seconds(object()),180,'no lane view: the plain pair number')

    def test_a_broken_lane_view_keeps_the_plain_lease(self):
        class Broken:
            def lane_budget(self):raise OSError('uci')
        class Odd:
            def lane_budget(self):return ('x',1,2,'y')
        self.assertEqual(pair.lease_seconds(Broken()),180)
        self.assertEqual(pair.lease_seconds(Odd()),180)
        class Nan:
            def lane_budget(self):return (45,20,20,float('nan'))
        self.assertEqual(pair.lease_seconds(Nan()),180,'NaN is no lane view (Nano D4)')

    def test_the_stock_rebuild_always_fits_the_deadline_the_lease_allows(self):
        """The child refuses rtp2.sh when deadline - now < RTP_DISPATCH_RESERVE + lane_extra; on the stand it reached that check ~4.7 s in."""
        for count in range(0,4):
            extra=native.lane_budget(count)[3]
            lease=pair.lease_seconds(LaneBackend(count))
            deadline=min(lease,native.TRANSACTION_SECONDS+extra)
            self.assertGreaterEqual(deadline-5,native.RTP_DISPATCH_RESERVE+extra,count)
        old=180-2.5  # the stand's journal deadline: the lease minus the ~2.5 s between the lease and the journal
        self.assertLess(old-4.7,native.RTP_DISPATCH_RESERVE+native.lane_budget(3)[3],'the fixed 180 s lease failed on the stand with three lanes')

    def test_configure_lease_writes_the_longer_lease(self):
        import agent,tempfile
        written=[];tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        with patch.object(agent,'RUNTIME',Path(tmp.name)),patch.object(pair,'require_running'),patch('native_switch.forward_dispatch',side_effect=lambda args,rev,timeout=5:written.append(Path(args[1]).read_text(encoding='utf8'))),\
                patch('pair_auto.time.time',return_value=1000.0):
            until=pair.configure_lease({'revision':'r'*32,'id':'i'*32},LaneBackend(3))
            plain=pair.configure_lease({'revision':'r'*32,'id':'i'*32})
        self.assertEqual((until,plain),(1280.0,1180.0))
        self.assertIn('1280.0',written[0]);self.assertIn('1180.0',written[1])


class E12Repair(unittest.TestCase):
    """E12: the reapply (repair of the missing graph) refused TRANSACTION-EXPIRED before any write is refunded and paced by the abort backoff."""
    ID=bh.HeldReattest.ID;REV=bh.HeldReattest.REV
    base=bh.HeldReattest.base;held=bh.HeldReattest.held;reapply=bh.HeldReattest.reapply
    running=bh.GlSettling.running;last=bh.GlSettling.last

    def setUp(self):
        import pair_policy
        bh.HeldReattest.setUp(self)
        pair._gl_settle.clear();self.addCleanup(pair._gl_settle.clear)
        self.attempts=[];self.journal={};self.mode='expired'
        self.up[0]=float(pair.BOOT_GL_SETTLE_UPTIME)  # past the GL settle window: the repair is dispatched
        for target,name,value in ((pair,'own_active',lambda:False),(pair,'carry_session_live',lambda:False),(pair,'carry_boot_id',lambda:'boot-1'),
                                  (pair,'configure_lease',lambda state,*a:time.time()+180),(pair,'require_running',lambda revision:None),
                                  (native,'attempt',self.attempt),(native,'journal_read',lambda:dict(self.journal)),(pair_policy,'role',lambda *a:'target')):
            self.stack.enter_context(patch.object(target,name,side_effect=value))

    def attempt(self,backend,selection,until,trial,**kw):
        self.attempts.append(until)
        kw['on_dispatch']()
        self.journal=dict(phase='ROLLED-BACK',failure_code='TRANSACTION-EXPIRED',confirmed=None,pair_transition={'destination_role':'target'},
                          started=time.time()-5,rtp_dispatched=False,forward_policy_touched=False)
        if self.mode=='written':self.journal['rtp_dispatched']=True
        if self.mode=='other':self.journal['failure_code']='KERNEL-POLICY-UNVERIFIED'
        raise native.Refused('KERNEL-POLICY-UNVERIFIED' if self.mode=='other' else 'TRANSACTION-EXPIRED')

    def ledger(self):return json.loads((self.dir/'pair-auto-budget.json').read_text())

    def test_a_repair_refused_before_any_write_is_refunded_and_logged(self):
        b=bh.GlBackend();state=self.running()
        with self.assertRaisesRegex(native.Refused,'TRANSACTION-EXPIRED'):self.reapply(b,state)
        row=self.ledger()
        self.assertEqual(row['events'],[],'not charged');self.assertEqual(len(row['aborted']),1)
        self.assertEqual(self.lines,[CASES['refund_log']])
        self.assertEqual(len(self.attempts),1)

    def test_the_next_pass_waits_for_the_abort_backoff_and_is_not_rate_limited(self):
        b=bh.GlBackend();state=self.running()
        with self.assertRaises(native.Refused):self.reapply(b,state)
        self.published.clear()
        self.assertTrue(self.reapply(b,state))
        self.assertEqual(len(self.attempts),1,'no second dispatch inside the backoff')
        self.assertEqual(self.last(),('BLOCKED',['KERNEL-POLICY-UNVERIFIED']),'no PAIR-RATE-LIMIT blocker')
        now=time.time()
        with patch('pair_auto.time.time',return_value=now+pair.RETRY_BASE+1):
            with self.assertRaises(native.Refused):self.reapply(b,state)
        self.assertEqual(len(self.attempts),2,'after the backoff the repair is tried again')
        self.assertEqual(len(self.ledger()['aborted']),2)

    def test_boot_replay_five_refused_repairs_never_reach_the_rate_limit(self):
        """The stand's 22:10-22:13 timeline: the repair was refused three times in 2 minutes and the third charge made PAIR-RATE-LIMIT (blocked >5 min)."""
        b=bh.GlBackend();state=self.running()
        base=time.time()
        for i in range(5):
            self.published.clear()
            with patch('pair_auto.time.time',return_value=base+i*70):
                try:self.reapply(b,state)
                except native.Refused as error:self.assertEqual(str(error),'TRANSACTION-EXPIRED')
            self.assertFalse(any('PAIR-RATE-LIMIT' in (row.get('blockers') or []) for row in self.published),i)
        self.assertEqual(len(self.attempts),5,'the repair is dispatched on every pass the backoff allows')
        self.assertEqual(self.ledger()['events'],[],'no charge is left')

    def test_a_charge_stays_when_the_kernel_was_written_or_the_code_is_another(self):
        for mode in ('written','other'):
            with self.subTest(mode=mode):
                (self.dir/'pair-auto-budget.json').unlink(missing_ok=True);self.lines.clear();self.attempts.clear()
                self.mode=mode;b=bh.GlBackend();state=self.running()
                with self.assertRaises(native.Refused):self.reapply(b,state)
                row=self.ledger();self.assertEqual(len(row['events']),1);self.assertNotIn('aborted',row);self.assertEqual(self.lines,[])

    def test_refund_codes_shared_cases(self):
        self.assertEqual(sorted(pair.REAPPLY_REFUND_CODES),CASES['refund_codes_reapply'])
        self.assertEqual(sorted(pair.ABORT_REFUND_CODES),CASES['refund_codes_failover'],'the failover path keeps its codes')



class E3Lapse(unittest.TestCase):
    """E3: stand -72 22:05, "no change could be started within 25 s" and nothing that says why. The line now names what the passes saw."""
    SETTINGS=fo.StepBase.SETTINGS
    setUp=fo.StepBase.setUp
    step=fo.StepBase.step

    def test_the_lapse_line_names_the_passes_and_what_they_saw(self):
        self.assertTrue(self.step(100.0)[0])
        self.assertFalse(self.step(126.0)[0])
        line=next(x for x in self.logs if 'no change could be started' in x)
        self.assertTrue(line.endswith('within 25 s (2 passes, hand-off in the file: yes)) [saw: round missing; wan up]'),line)

    def test_an_empty_first_next_is_named_when_the_monitor_gave_no_hand_off(self):
        self.mem.files.pop('/run/'+S.CHANGE)
        self.mem.files['/run/'+S.RESULT]=json.dumps({'time':99.0,'tunnels':[]})
        self.assertTrue(self.step(100.0)[0]);self.assertFalse(self.step(104.0)[0])
        line=next(x for x in self.logs if 'no hand-off of the monitor' in x)
        self.assertTrue(line.endswith('[saw: round 5 s old; wan up; first_next known no, 0 candidates, hand-off no]'),line)

    def test_a_hand_off_row_that_could_not_be_claimed_is_named(self):
        out={}
        with patch.object(S,'claim',return_value=None),patch.object(pair,'_server_enabled',return_value=True):
            self.assertFalse(pair.server_start(unittest_backend(),self.state,self.SETTINGS,1,{},first='wgclient2',first_deadline=200.0,outcome=out))
        self.assertTrue(out['silent'].startswith('the hand-off row was not claimed'),out)

    def test_silent_is_always_false_and_keeps_the_first_reason(self):
        out={}
        ctx={'first':'wgclient2','outcome':out}
        self.assertFalse(pair._silent(ctx,'one'));self.assertFalse(pair._silent(ctx,'two'));self.assertEqual(out,{'silent':'one'})
        for bad in ({'first':None,'outcome':out2()},{'first':'x','outcome':None},None):
            self.assertFalse(pair._silent(bad,'x'))


def out2():return {}


def unittest_backend():
    from unittest.mock import Mock
    backend=Mock();backend.attest_policy.return_value={'verified':True,'role':'source'};return backend


if __name__=='__main__':unittest.main()
