"""a12-38 (owner decisions 16.11.2026): the default return policy "keep the working channel" (hold_reserve) and the third setting
priority_channel + priority_member. recovery_settings (defaults, the explicit choice kept, payload), the journal decider
native_switch.committed_recovery_decision, the readiness proof of the move (source_ready), the limit pair_auto.priority_room /
priority_paused. healthy_primary and hold_reserve keep their rules (test_committed_recovery, test_rescue_stable, test_stop_hold_reserve).
Lua twin: tests/lua/test_priority_channel.lua."""
from pathlib import Path
import copy
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'files/usr/lib/homensai-vpn'))
import recovery_settings as rs  # noqa: E402
from native_switch import committed_recovery_decision as decide_journal  # noqa: E402
import native_switch  # noqa: E402
import pair_auto  # noqa: E402
from vendor_fixture import attach  # noqa: E402

CASES=Path(__file__).resolve().parent/'priority_channel_cases.json'


class Settings(unittest.TestCase):
    def test_default_is_keep_the_working_channel(self):
        self.assertEqual(rs.DEFAULTS['return_policy'],'hold_reserve')
        self.assertEqual(rs.normalized({})['return_policy'],'hold_reserve','a router without the option reads the new default')
        self.assertEqual(rs.normalized({})['priority_member'],'primary')

    def test_an_explicit_choice_is_kept(self):
        for value in rs.RETURN_POLICIES:
            self.assertEqual(rs.normalized({'recovery_return_policy':value})['return_policy'],value)
        self.assertEqual(rs.normalized({'recovery_return_policy':'healthy_primary'})['return_policy'],'healthy_primary',
                         'a saved healthy_primary (an older page) survives the upgrade')
        for bad in ('x','',None,1,'hold_working'):
            self.assertEqual(rs.normalized({'recovery_return_policy':bad})['return_policy'],'hold_reserve')
        self.assertEqual(rs.normalized({'recovery_priority_member':'reserve'})['priority_member'],'reserve')
        self.assertEqual(rs.normalized({'recovery_priority_member':'other'})['priority_member'],'primary')

    def test_roles(self):
        n=lambda **k:rs.normalized({'recovery_'+a:b for a,b in k.items()})  # noqa: E731
        self.assertIsNone(rs.priority_role(n()));self.assertIsNone(rs.priority_role(n(return_policy='healthy_primary')))
        self.assertEqual(rs.priority_role(n(return_policy='priority_channel')),'source')
        self.assertEqual(rs.priority_role(n(return_policy='priority_channel',priority_member='reserve')),'target')
        self.assertTrue(rs.returns_primary(n(return_policy='healthy_primary')));self.assertTrue(rs.returns_primary(n(return_policy='priority_channel')))
        self.assertTrue(rs.keeps_reserve(n()));self.assertTrue(rs.keeps_reserve(n(return_policy='priority_channel',priority_member='reserve')))

    def test_payload(self):
        base={'failures':3,'successes':2,'cooldown':60,'min_dwell':60,'return_policy':'priority_channel','primary_successes':2,'primary_stable':120}
        out=rs.payload(dict(base,priority_member='reserve'))['main']
        self.assertEqual((out['recovery_return_policy'],out['recovery_priority_member']),('priority_channel','reserve'))
        self.assertNotIn('recovery_priority_member',rs.payload(base)['main'],'an older page without the field leaves it untouched')
        with self.assertRaises(ValueError):rs.payload(dict(base,priority_member='both'))
        with self.assertRaises(ValueError):rs.payload(dict(base,return_policy='fastest'))

    def test_the_priority_rule_is_the_short_check(self):
        ready,gate=rs.return_rule({'recovery_primary_stable':'300'},'priority',600)
        self.assertTrue(ready.get('rescue_return'));self.assertFalse(gate)
        self.assertEqual(rs.stable_seconds(ready),10,'rescue_stable 10 s, no damping hold')

    def test_shared_cases(self):
        for case in json.loads(CASES.read_text(encoding='utf-8'))['normalized']:
            got=rs.normalized(case['settings'])
            self.assertEqual({k:got[k] for k in ('return_policy','priority_member')},case['expect'],case['name'])


class JournalDecision(unittest.TestCase):
    def setUp(self):
        self.backend=MagicMock();self.backend.health.return_value=True;self.backend.recovery_ready.return_value=True
        self.journal={'source':'openvpn:a','target':'wireguard:b','confirmed':900}
        self.failing=[{'id':'wireguard:b','time':stamp,'code':'DNS-001'} for stamp in (940,970,990)]
        self.status=attach({'profiles':[{'id':'openvpn:a','interface':'vpn1','protocol':'openvpn'},
                                      {'id':'wireguard:b','interface':'vpn2','protocol':'wireguard','code':'DNS-001'}],
                            'samples':self.failing})

    def decide(self,settings,samples,now,hold=None,open_=True):
        settings=dict({'failure_model':'consecutive'},**settings)
        status=copy.deepcopy(self.status);status['time']=now;status['vendor_observation']['time']=now
        for row in status['profiles']:row['time']=now
        for group in status['vendor_observation']['groups']:group['time']=now
        return decide_journal(self.backend,self.journal,settings,samples,now,status,hold=hold,priority_open=open_)

    PRIMARY={'recovery_return_policy':'priority_channel','recovery_priority_member':'primary'}
    RESERVE={'recovery_return_policy':'priority_channel','recovery_priority_member':'reserve'}

    def test_priority_primary_leaves_a_working_reserve_after_the_short_check_without_the_hold(self):
        result=self.decide(self.PRIMARY,[],960,hold=600)
        self.assertEqual((result['action'],result['reason']),('RESTORE-PRIMARY','PRIORITY-CHANNEL-HEALTHY'))
        ready=self.backend.recovery_ready.call_args[0][1]
        self.assertTrue(ready.get('rescue_return'),'recovery_ready over rescue_stable');self.assertNotIn('recovery_primary_stable',ready)
        self.assertEqual(self.decide(self.PRIMARY,[],959,hold=600)['action'],'OBSERVE','min_dwell stays')

    def test_healthy_primary_still_waits_the_damped_hold(self):
        result=self.decide({'recovery_return_policy':'healthy_primary'},[],960,hold=600)
        self.assertEqual(result['action'],'RESTORE-PRIMARY')
        self.assertEqual(self.backend.recovery_ready.call_args[0][1]['recovery_primary_stable'],600)

    def test_the_limit_pauses_the_priority_move_never_the_rescue(self):
        result=self.decide(self.PRIMARY,[],1000,open_=False)
        self.assertEqual((result['action'],result['reason']),('OBSERVE','PRIORITY-CHANNEL-LIMIT'))
        self.backend.recovery_ready.assert_not_called()
        self.backend.health.return_value=False
        result=self.decide(self.PRIMARY,self.failing,1000,open_=False)
        self.assertEqual((result['action'],result['reason']),('RESTORE-PRIMARY','RESERVE-FAILED-PRIMARY-VERIFIED'))

    def test_priority_reserve_keeps_a_working_reserve(self):
        self.assertEqual(self.decide(self.RESERVE,[],1000)['action'],'OBSERVE')
        self.backend.recovery_ready.assert_not_called()
        self.backend.health.return_value=False
        self.assertEqual(self.decide(self.RESERVE,self.failing,1000)['reason'],'RESERVE-FAILED-PRIMARY-VERIFIED','the rescue stays')

    def test_default_keeps_a_working_reserve(self):
        self.assertEqual(self.decide({},[],1000)['action'],'OBSERVE');self.backend.recovery_ready.assert_not_called()

    def test_the_move_is_proven_with_the_same_short_check(self):
        backend=MagicMock();backend.recovery_ready.return_value=True
        native_switch.source_ready(backend,{'source':'openvpn:a'},{'recovery_primary_stable':'300'},'PRIORITY-CHANNEL-HEALTHY')
        self.assertTrue(backend.recovery_ready.call_args[0][1].get('rescue_return'))
        native_switch.source_ready(backend,{'source':'openvpn:a'},{'recovery_primary_stable':'300'},'PAIR-STOPPED')
        self.assertNotIn('rescue_return',backend.recovery_ready.call_args[0][1])


class Limit(unittest.TestCase):
    def setUp(self):
        self.dir=Path(tempfile.mkdtemp());self.addCleanup(lambda:__import__('shutil').rmtree(self.dir,ignore_errors=True))
        p=patch('agent.PERSIST',self.dir);p.start();self.addCleanup(p.stop)

    def ledger(self,ages):
        now=time.time()
        (self.dir/'pair-auto-budget.json').write_text(json.dumps({'events':[now-a for a in ages]}),encoding='utf-8')
        return now

    def test_three_switches_in_fifteen_minutes_pause(self):
        now=self.ledger([60,300,600]);self.assertFalse(pair_auto.priority_room({},now))
        now=self.ledger([60,300]);self.assertTrue(pair_auto.priority_room({},now))
        now=self.ledger([60,300,901]);self.assertTrue(pair_auto.priority_room({},now),'the oldest left the 15 min window')
        now=self.ledger([60,300,600]);self.assertTrue(pair_auto.priority_room({'recovery_attempt_limit':'4'},now))
        (self.dir/'pair-auto-budget.json').write_text('{bad',encoding='utf-8')
        self.assertFalse(pair_auto.priority_room({},time.time()),'an unreadable ledger pauses')

    def test_paused_is_published_only_when_a_move_would_go(self):
        self.assertFalse(pair_auto.priority_paused(None,False,True,False,True))
        self.assertFalse(pair_auto.priority_paused('source',True,True,False,True))
        self.assertTrue(pair_auto.priority_paused('source',False,True,False,True))
        self.assertFalse(pair_auto.priority_paused('source',False,False,True,True))
        self.assertTrue(pair_auto.priority_paused('target',False,False,True,True))
        self.assertFalse(pair_auto.priority_paused('target',False,False,True,False))


if __name__=='__main__':unittest.main()
