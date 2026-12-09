"""a12-37 NO BOOT FAST RETURN (owner decision 16.11.2026 ~09:27, replaces the a12-21 decision of 13.11.2026): "the internet is
given - keep the working channel; the move to the primary only after the stabilisation and only if the owner's settings choose it".
After the power-on the planned return from a HEALTHY reserve waits the usual damped hold (max(primary_stable, hold)) exactly as
at any other time; under return_policy hold_reserve there is no return; the rescue of a failed reserve is unchanged.

Evidence: MT3000 plug P23 on 2.1.0-alpha12-35 (nt10-plugp233329, 16.11.2026): the one undamped return of the boot was refused,
spent, and the return then waited the damped 600 s (rto 735.2 s); the owner chose to keep the working channel instead of a
boot-time return. Replayed through pair_auto.tick and the real committed_recovery_decision (the a12-19 P3 timings: reserve
adopted at 152.6 s, primary healthy from ~105 s, damped hold 240 s): the return comes at ~345.6 s, not at 212.6 s.
Shared cases: boot_fast_return_cases.json; Lua twin: tests/lua/test_boot_fast_return.lua.
"""
import json
from pathlib import Path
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
import pair_auto as pair  # noqa: E402
import pair_policy  # noqa: E402
from recovery_settings import normalized, stable_success, stable_seconds  # noqa: E402
import test_rescue_no_journal  # noqa: E402

CASES=json.loads((HERE/'boot_fast_return_cases.json').read_text(encoding='utf-8'))['cases']
PRIMARY='wireguard:peer_2009';RESERVE='openvpn:40354_2034'
BOOT='3f1c2d4e-0000-4000-8000-0123456789ab'
W0=100000.0        # the wall clock at the adoption
ADOPT=152.6        # P3: 'pair session adopted the reserve ... at 152.6'
HEALTHY=105.0      # P3: the primary healthy since ~105 s (345.6 - 240)
DAMPED=240         # three failovers inside flap_window at primary_stable 60 s (flap_limit 2: 60 * 2^2)


class Base(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name);self.runtime=root/'run';self.persist=root/'persist'
        self.runtime.mkdir();self.persist.mkdir()
        for module in (agent,auto_control,native):
            for name,value in (('RUNTIME',self.runtime),('PERSIST',self.persist)):
                if hasattr(module,name):
                    p=patch.object(module,name,value);p.start();self.addCleanup(p.stop)
        pair._boot_return_memo.clear();self.addCleanup(pair._boot_return_memo.clear)
        self.revision=auto_control.current_revision()

    def marker(self):
        return agent.read_json(self.runtime/pair.BOOT_RETURN_FILE,None)


class Units(Base):
    def test_shared_cases(self):
        for case in CASES:
            with self.subTest(case['name']):
                self.assertEqual(pair.boot_return_hold(case['hold'],normalized(case['settings']),case['uptime'],case['used']),case['expect'])

    def test_a_bool_or_nan_uptime_and_a_non_bool_used_keep_the_damped_hold(self):
        recovery=normalized({'recovery_primary_stable':'60'})
        for uptime,used in ((True,False),(float('nan'),False),(float('inf'),False),('160',False),(160,None),(160,0)):
            with self.subTest(uptime=uptime,used=used):
                self.assertEqual(pair.boot_return_hold(240,recovery,uptime,used),240)

    def test_the_marker_spends_once_per_boot(self):
        with patch.object(pair,'carry_boot_id',return_value=BOOT),patch.object(pair,'_uptime',return_value=200.0), \
             patch.object(pair,'boot_step') as step:
            self.assertFalse(pair.boot_return_used(),'no marker: unused')
            pair.boot_return_mark('returning','hold 60 s instead of 240 s')
            self.assertTrue(pair.boot_return_used())
            self.assertEqual(self.marker(),{'boot_id':BOOT,'state':'returning','at':200.0,'detail':'hold 60 s instead of 240 s'})
            pair.boot_return_mark('aborted','VENDOR-WORKER-BUSY')
            self.assertFalse(pair.boot_return_used(),'a vendor-aborted fast return is not spent')
            pair.boot_return_mark('spent')
            pair._boot_return_memo.clear()  # a restarted supervisor reads the RAM marker
            self.assertTrue(pair.boot_return_used())
            self.assertEqual([c.args[0] for c in step.call_args_list],
                             ['boot fast return returning hold 60 s instead of 240 s','boot fast return aborted VENDOR-WORKER-BUSY','boot fast return spent'])

    def test_another_boot_a_damaged_marker_and_no_boot_id(self):
        with patch.object(pair,'carry_boot_id',return_value=BOOT):
            agent.atomic_json(self.runtime/pair.BOOT_RETURN_FILE,{'boot_id':'old-boot','state':'spent','at':120.0})
            self.assertFalse(pair.boot_return_used(),'the marker of another boot does not count')
            for damaged in ([1],{'boot_id':BOOT},{'boot_id':BOOT,'state':'maybe'}):
                with self.subTest(damaged=damaged):
                    agent.atomic_json(self.runtime/pair.BOOT_RETURN_FILE,damaged);self.assertTrue(pair.boot_return_used())
            (self.runtime/pair.BOOT_RETURN_FILE).write_text('{cut',encoding='utf-8')
            self.assertTrue(pair.boot_return_used(),'an unreadable marker counts as spent')
        (self.runtime/pair.BOOT_RETURN_FILE).unlink()
        for broken in (OSError('no proc'),):
            with patch.object(pair,'carry_boot_id',side_effect=broken):
                self.assertTrue(pair.boot_return_used(),'no boot_id: no fast return')
        with patch.object(pair,'carry_boot_id',return_value=''):self.assertTrue(pair.boot_return_used())

    def test_a_failed_marker_write_still_spends_it_in_this_process(self):
        with patch.object(pair,'carry_boot_id',return_value=BOOT),patch.object(pair,'boot_step'), \
             patch.object(agent,'atomic_json',side_effect=OSError('ram full')):
            pair.boot_return_mark('spent')
        with patch.object(pair,'carry_boot_id',return_value=BOOT):
            self.assertIsNone(self.marker())
            self.assertTrue(pair.boot_return_used())

    def test_boot_return_now_never_reads_the_marker_and_never_shortens(self):
        settings={'recovery_primary_stable':'60','recovery_return_policy':'healthy_primary'}  # a12-38: models healthy_primary (the default before alpha12-38)
        with patch.object(pair,'boot_return_used',side_effect=AssertionError('pair-boot-return.json read')):
            for up in (0.0,212.6,300.0,300.1,1000.0,-5.0):
                with self.subTest(up=up),patch.object(pair,'_uptime',return_value=up):
                    self.assertEqual(pair.boot_return_now(DAMPED,settings),(DAMPED,False))
                    self.assertEqual(pair.boot_return_now(60,settings),(60,False))
                    self.assertEqual(pair.boot_return_now(None,settings),(None,False))


class P3Replay(Base):
    """pair_auto.tick every 2 s from the adoption on. Real: tick's gates, the ledger, return_hold, the boot fast return,
    committed_recovery_decision (min_dwell / cooldown dwell, return_rule) and stable_success over the samples. Fake: the
    transaction (attempt -> COMMITTED, finish_committed -> ROLLED-BACK) and the vendor diagnostic."""
    STEP=2.0

    def run_boot(self,adopt=ADOPT,healthy=HEALTHY,down=(),end=420.0,finish=(),boot=BOOT,forget_after_return=False,policy=None,reserve_down_from=None):
        settings={'pair_auto_mode':pair.MODE,'interval':'10','failure_model':'consecutive','recovery_primary_stable':'60','recovery_return_policy':'healthy_primary'}  # a12-38: models healthy_primary (the default before alpha12-38)
        if policy:settings['recovery_return_policy']=policy
        pair.request(self.revision)
        state=dict(id=pair.intent()['id'],phase='RUNNING',ran=True,owned=[],before_flags={'wgclient1':'0','ovpnclient1':'0'},network_identity='b'*64,
                   protected={},process_bindings=None,order=['a','b'],policy_hash='c'*64,revision=self.revision)
        pair.save(state)
        # the earlier plug cycles: three failovers inside flap_window -> the damped hold DAMPED at primary_stable 60 s
        agent.atomic_json(self.persist/'pair-auto-budget.json',{'events':[W0-3000,W0-2000,W0-1000]})
        selection={'source':{'id':PRIMARY},'target':{'id':RESERVE},'vendor_identity':'d'*64,'order':['a','b']}
        uptime=lambda wall:adopt+(wall-W0)  # noqa: E731
        sim={'now':W0,'samples':[],'switches':[],'returns':[],'published':[],'lines':[],'finish':list(finish),'holds':[],
             'journal':{'phase':'COMMITTED','source':PRIMARY,'target':RESERVE,'started':W0-12,'confirmed':W0,'reason':'BOOT-RESERVE-ADOPTED',
                        'boot_adopted':{'session':state['id'],'time':W0,'from_phase':'HELD-ON-RESERVE','from_reason':'SOURCE-NOT-VERIFIED'}}}

        def reserve_up(up):return reserve_down_from is None or up<reserve_down_from

        def primary_up(up):return up>=healthy and not any(a<=up<b for a,b in down)

        def sample(wall):
            ok=primary_up(uptime(wall))
            sim['samples'].append({'id':PRIMARY,'time':wall,'code':None if ok else 'VPN-003','dns_ok':ok,'https_success':2 if ok else 0})
            rok=reserve_up(uptime(wall))
            sim['samples'].append({'id':RESERVE,'time':wall,'code':None if rok else 'VPN-003','dns_ok':rok,'https_success':2 if rok else 0})

        wall=W0-(adopt-60.0)
        while wall<W0:  # the monitor before the adoption
            sample(wall);wall+=self.STEP
        backend=Mock();backend.diagnostic.return_value=([],selection);backend.order.return_value=(state['order'],state['policy_hash'])
        backend.health.side_effect=lambda identifier:(reserve_up(uptime(sim['now'])) if identifier==RESERVE else True)
        backend.recovery_ready.side_effect=lambda identifier,s:(identifier==PRIMARY and stable_success(
            sim['samples'],PRIMARY,normalized(s)['primary_successes'],stable_seconds(s),sim['now'],30))

        def streak(samples,identifier,count,now,age,good,profile=None):
            if identifier!=PRIMARY:  # the reserve stays healthy unless reserve_down_from
                own=[x for x in sim['samples'] if x['id']==identifier][-count:]
                return len(own)==count and all((x['code'] is None)==good for x in own)
            own=[x for x in sim['samples'] if x['id']==PRIMARY][-count:]
            return len(own)==count and all((x['code'] is None)==good for x in own)

        def attempt(*args,**kwargs):
            kwargs['on_dispatch']()
            if kwargs.get('pair_return'):raise AssertionError('unexpected kernel-target return')
            sim['switches'].append(uptime(sim['now']))
            sim['journal']={'phase':'COMMITTED','source':PRIMARY,'target':RESERVE,'started':sim['now'],'confirmed':sim['now']}

        def finish(backend_,journal,reason):
            how=sim['finish'].pop(0) if sim['finish'] else 'ok'
            if how=='held':return False
            if how!='ok':raise native.Refused(how)
            sim['returns'].append((uptime(sim['now']),reason));sim['journal']={'phase':'ROLLED-BACK'}
            return True

        decide=native.committed_recovery_decision
        def decision(*args,**kwargs):
            sim['holds'].append((uptime(sim['now']),kwargs.get('hold')));return decide(*args,**kwargs)

        patches=[patch.object(pair.time,'time',side_effect=lambda:sim['now']),
                 patch.object(pair,'_uptime',side_effect=lambda:uptime(sim['now'])),
                 patch.object(pair,'carry_boot_id',return_value=boot) if boot else patch.object(pair,'carry_boot_id',side_effect=OSError('no boot_id')),
                 patch.object(pair,'boot_step',side_effect=lambda step,uptime=None:sim['lines'].append(step)),
                 patch.object(native,'journal_read',side_effect=lambda:dict(sim['journal'])),
                 patch.object(pair,'network',return_value=[]),patch.object(pair,'normalized_network',return_value=state['network_identity']),
                 patch.object(pair,'configs',return_value={}),patch.object(pair,'configure_lease',return_value=0),
                 patch('failover_plan.streak',side_effect=streak),patch.object(native,'streak',side_effect=streak),
                 patch('failure_diagnosis.diagnose',return_value={'suppress_switch':False}),
                 patch('failure_diagnosis.resolve_pair',return_value={'coordination':{'state':'READY'},'target':{'id':RESERVE},'source':{'id':PRIMARY}}),
                 patch.object(pair_policy,'current_role',side_effect=lambda j:'target' if j.get('phase')=='COMMITTED' else 'source'),
                 patch.object(pair_policy,'metadata',return_value=None),patch.object(pair_policy,'state_order_matches',return_value=True),
                 patch.object(native,'publish',side_effect=lambda value:sim['published'].append((uptime(sim['now']),value))),
                 patch.object(native,'attempt',side_effect=attempt),patch.object(native,'finish_committed',side_effect=finish),
                 patch.object(native,'committed_recovery_decision',side_effect=decision),
                 patch('pair_manual.consume',return_value=False),patch('pair_manual.held_reserve',return_value=False),
                 patch.object(pair,'revive',return_value=False),patch.object(pair,'server_start',return_value=False)]
        for p in patches:p.start()
        try:
            while uptime(sim['now'])<=end:
                sample(sim['now'])
                returned=len(sim['returns'])
                self.assertTrue(pair.tick(backend,settings,self.revision))
                if forget_after_return and len(sim['returns'])>returned:  # the control run: as if it had never been spent
                    pair._boot_return_memo.clear();(self.runtime/pair.BOOT_RETURN_FILE).unlink(missing_ok=True)
                sim['now']=round(sim['now']+self.STEP,6)
        finally:
            for p in reversed(patches):p.stop()
        return sim

    def test_after_the_boot_a_healthy_reserve_returns_only_after_the_damped_hold(self):
        sim=self.run_boot()
        at=sim['returns'][0][0]
        self.assertGreaterEqual(at,HEALTHY+DAMPED,'not at 212.6 s (the old fast return): the damped hold from the healthy primary')
        self.assertLess(at,HEALTHY+DAMPED+2*self.STEP+1,'~345.6 s as on the router without the exception')
        self.assertEqual(len(sim['returns']),1)
        self.assertEqual({hold for _,hold in sim['holds']},{DAMPED},'every decision got the damped hold, also inside 300 s')
        self.assertIsNone(self.marker(),'no pair-boot-return.json is written')
        self.assertEqual([x for x in sim['lines'] if x.startswith('boot fast return')],[])

    def test_an_old_unused_marker_changes_nothing(self):
        agent.atomic_json(self.runtime/pair.BOOT_RETURN_FILE,{'boot_id':BOOT,'state':'aborted','at':100.0})
        sim=self.run_boot()
        self.assertGreaterEqual(sim['returns'][0][0],HEALTHY+DAMPED)
        self.assertEqual({hold for _,hold in sim['holds']},{DAMPED})

    def test_hold_reserve_never_returns_from_a_healthy_reserve(self):
        sim=self.run_boot(policy='hold_reserve',end=700.0)
        self.assertEqual(sim['returns'],[])
        self.assertIsNone(self.marker())

    def test_a1242_the_priority_return_through_the_journal_is_charged(self):
        # a12-42 journal-return-not-charged: the priority return of the journal path counts in pair-auto-budget.json like pair_return's
        sim=self.run_boot(policy='priority_channel',end=420.0)
        self.assertTrue(sim['returns'],'the priority return happened')
        ledger=json.loads((self.persist/'pair-auto-budget.json').read_text(encoding='utf-8'))
        self.assertGreater(len(ledger['events']),3,'one more charge than the three earlier failovers')
        self.assertTrue(ledger.get('others'),'not a failover charge (failover=False)')

    def test_a1242_a_healthy_primary_return_through_the_journal_is_not_charged(self):
        sim=self.run_boot()
        self.assertTrue(sim['returns'])
        ledger=json.loads((self.persist/'pair-auto-budget.json').read_text(encoding='utf-8'))
        self.assertEqual(len(ledger['events']),3)

    def test_the_rescue_of_a_failed_reserve_is_unchanged(self):
        # the reserve dies at 200 s with the primary healthy: the rescue leaves it without the damped hold, as before
        sim=self.run_boot(reserve_down_from=200.0,end=420.0)
        self.assertTrue(sim['returns'],'the rescue returned')
        at,reason=sim['returns'][0]
        self.assertEqual(reason,'RESERVE-FAILED-PRIMARY-VERIFIED')
        self.assertLess(at,HEALTHY+DAMPED,'the rescue never waits the damped hold')

    def run_boot_fresh(self,**kwargs):
        for folder in (self.runtime,self.persist):
            for path in folder.iterdir():path.unlink()
        pair._boot_return_memo.clear()
        self.revision=auto_control.current_revision()
        return self.run_boot(**kwargs)


class NoJournalPath(test_rescue_no_journal.NoJournalRescue):
    """The path without an open journal (traffic on the reserve per selected_policy): no boot exception either (a12-37)."""

    def setUp(self):
        super().setUp()
        pair._boot_return_memo.clear();self.addCleanup(pair._boot_return_memo.clear)
        for p in (patch.object(pair,'carry_boot_id',return_value=BOOT),patch.object(pair,'boot_step')):
            p.start();self.addCleanup(p.stop)

    # the inherited tests run in test_rescue_no_journal
    test_shared_cases=test_the_rescue_waits_for_the_cooldown_after_its_own_dispatch=None
    test_bh06_a_dead_reserve_is_probed_once_per_interval_of_one_failure_episode=None

    def case(self,uptime,**extra):
        # three failovers in the hour (-3000/-2000/-1000 s): damped 240 s at primary_stable 60 s; the primary stable 60 s
        return dict({'name':'boot fast return','settings':{'recovery_primary_stable':'60','recovery_return_policy':'healthy_primary'},'events':[-3000,-2000,-1000],
                     'reserve_failed':False,'ready_upto':60,'steps':[(uptime,False)]},**extra)

    def marker(self):return agent.read_json(self.runtime/pair.BOOT_RETURN_FILE,None)

    def test_inside_the_old_window_the_planned_return_waits_the_damped_hold(self):
        for uptime in (200.0,300.5):
            with self.subTest(uptime):
                got=self.run_case(self.case(uptime))
                self.assertEqual(got['asked'][:1],[DAMPED]);self.assertEqual(got['dispatched'],[]);self.assertIsNone(self.marker())


if __name__=='__main__':unittest.main()
