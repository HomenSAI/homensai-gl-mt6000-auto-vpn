# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-96 integration (fix/a12-95-ovgolden2 + fix/a12-96-persist + fix/a12-96-ui). Behaviour on both twins (Python is
the reference; the Lua twin answers alike through test_ov_srv.Twin / ov_driver_srv, the App part through ov_driver_persist96):
  OG2-06 (Fable FABLE-REVIEW-95-OVGOLDEN2, low): the cap of an OpenVPN walk counts from the carrier's LAST ANSWER inside its open episode
         (ov_ctl ep_ans, RAM only), not from the episode start - a member that kept working with rare losses still gets its strict walk.
  OG2-07 (to the merge with -96): bridge_end is a persisted time (ov_persist.TIMES: moved onto the new boot's clock like last_switch);
         App.walk_clear forgets the flash copy too (walk_forget), so every exit from the mode - also «unknown mode, no GL copy» -
         clears walk-state.json.
  LANE   (Nano n95og2b, medium on 788aac958): a NEW failure of the pair is a new episode also for the dead members of every LANE that
         includes a pair tunnel (before variant B their executor read the channel mates' episode, ov_ovpn.episode_of; since then their
         walk_ep was never created and their hosts stayed «tried» until failed_memory). The same outage keeps their start; a lane
         without a pair tunnel and the ACTIVE member of a lane (it walks its own lane, review O1-04) are the lane's own business.
  O1-01  (review REVIEW-96-O1-CORE, high): the WAN back forgives only the OpenVPN host records made since the WAN-down verdict minus
         WAN_GRACE (a boot before the WAN keeps the restored ones); the walk freeze moves the host records and the verdict time.
  O1-02  (high): a bad executor / a start back-off has no host to try (ovpn_next false, the back-off a non-pacing wait), a start error
         marks the host tried (ov_cases_g3 start-fail), the cap bounds every OpenVPN walk (VPN-OWN-159 why=cap).
  O1-05  (low/medium): «recovered» (VPN-OWN-059) only on a real answer of the carrier."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_persist as PE  # noqa: E402
from test_ov_srv import LUA, Twin  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

C = ov_codes.code
CFG = {'server_first': 'on', 'bridge': 'on', 'return_primary': 'always', 'walk_fresh': 120}
LIBLUA = (PKG / 'lua').resolve()


def pair(carrier='t1'):
    m = model_owner(10)
    m['channels'][0].update(active=carrier)
    return m


class CapFromLastAnswer(Twin):
    """OG2-06: v1 carries (bridge off), its episode opened at 600, the cap is 300 s."""

    def tick(self, st, v1_ok, now, cap=True):
        m = pair('v1')
        m['channels'][0]['primary'] = 'v1'
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), now + 50]}, 'ovpn_fresh': {'v1': True}}
        if cap:
            facts['ovpn_cap'] = {'v1': 300}
        return self.call('ov_ctl.decide', m, st, {'t1': {'ok': True}, 'v1': {'ok': v1_ok}}, now, dict(CFG, bridge='off'), None, facts)

    def test_an_answer_inside_the_episode_is_remembered(self):
        _act, st2 = self.tick({'fails': {'v1': 0}, 'walk_ep': {'v1': 600}, 'last_switch': 100}, True, 950)
        self.assertEqual(st2.get('ep_ans'), {'v1': 950})
        self.assertEqual(st2.get('walk_ep'), {'v1': 600})  # the episode itself (the tried set) is not moved

    def test_no_cap_fact_no_record(self):
        _act, st2 = self.tick({'fails': {'v1': 0}, 'walk_ep': {'v1': 600}, 'last_switch': 100}, True, 950, cap=False)
        self.assertNotIn('ep_ans', st2)

    def test_the_cap_counts_from_the_last_answer(self):
        # dies at 1000: 400 s after the episode start (> cap) but 50 s after its last answer -> the strict walk waits for the untried IP
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': 600}, 'ep_ans': {'v1': 950}, 'last_switch': 100}
        act, st2 = self.tick(st, False, 1000)
        self.assertEqual((act['do'], act['code']), ('none', C('OWN-OVPN-LOGIN-GAP')))
        self.assertEqual([e for e in st2.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')], [])

    def test_past_the_cap_from_the_last_answer_the_walk_is_over(self):
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': 600}, 'ep_ans': {'v1': 650}, 'last_switch': 100}
        act, st2 = self.tick(st, False, 1000)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'))
        self.assertEqual([e.get('why') for e in st2.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')], ['cap'])

    def test_the_record_goes_with_its_episode(self):
        self.assertNotIn('ep_ans', self.call('ov_ctl.prune', {'ep_ans': {'v1': 950}, 'fails': {}}, 1000, {}))
        kept = self.call('ov_ctl.prune', {'ep_ans': {'v1': 950}, 'walk_ep': {'v1': 900}, 'fails': {}}, 1000, {})
        self.assertEqual(kept.get('ep_ans'), {'v1': 950})

    def test_never_persisted(self):
        self.assertNotIn('ep_ans', PE.KEYS)  # positive evidence stays in RAM (the design of ov_persist)


class BridgeEndPersisted(Twin):
    def test_bridge_end_moves_onto_the_new_clock(self):
        self.assertEqual(PE.TIMES.get('bridge_end'), 's')
        saved = {'v': 1, 'boot': 'b1', 't': 1000, 'wall': 1700000000 + 1000,
                 'ctl': {'walk_ep': {'v1': 900}, 'last_switch': 950, 'bridge_end': 990}, 'hosts': {}}
        snap, _info = self.call('ov_persist.restore', saved, 'b2', 40, None, False, None)
        # the other boot, unknown clock: every time moves by -t (the power-off counts as zero) - bridge_end like last_switch
        self.assertEqual((snap['ctl']['last_switch'], snap['ctl']['bridge_end']), (-50, -10))


class WalkClearForgetsTheFlash(unittest.TestCase):
    def files(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        for path in (os.path.join(conf, PE.FILE), os.path.join(ram, PE.META), os.path.join(ram, 'ctl.json'),
                     os.path.join(ram, 'ovpn-hosts.json')):
            with open(path, 'w', encoding='utf-8') as f:
                f.write('{}')
        return conf, ram

    def left(self, conf, ram):
        return [p for p in (os.path.join(conf, PE.FILE), os.path.join(ram, PE.META), os.path.join(ram, 'ctl.json'),
                            os.path.join(ram, 'ovpn-hosts.json')) if os.path.exists(p)]

    def test_python(self):
        import ov_main
        conf, ram = self.files()
        ov_main.App(conf, ram, out=lambda l: None).walk_clear()
        self.assertEqual(self.left(conf, ram), [])

    @unittest.skipUnless(LUA, 'no lua')
    def test_lua(self):
        conf, ram = self.files()
        r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps(
            {'op': 'clear_app', 'conf': conf, 'ram': ram}), capture_output=True, text=True, encoding='utf-8', timeout=60,
            env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(self.left(conf, ram), [])

    def test_the_unknown_mode_without_a_copy_clears_the_flash(self):
        import ov_main
        conf, ram = self.files()
        app = ov_main.App(conf, ram, out=lambda l: None)
        with open(app.p('mode.json'), 'w') as f:
            f.write('"bogus"')
        app.gl_backup_read = lambda by: None
        app.guard_lift = lambda why: None
        self.assertEqual(app._unknown_mode('test'), C('OWN-MODE-UNKNOWN'))
        self.assertFalse(os.path.exists(os.path.join(conf, PE.FILE)))


def lane_model(with_pair_tunnel=True, active='t1'):
    """the pair c1 = t1 + v1; the lane c2 = t1 (the pair's WireGuard tunnel) + v2 (OpenVPN), active `active` (t1 = the lane rides the
    pair: decide_lanes leaves it to the pair), or v2 alone; the lane c3 = v3."""
    m = pair('t1')
    m['openvpn'] += [{'id': 'v2', 'kind': 'ovpn', 'dev': 'ovo2'}, {'id': 'v3', 'kind': 'ovpn', 'dev': 'ovo3'}]
    m['channels'] += [{'id': 'c2', 'role': 'lane', 'members': ['t1', 'v2'] if with_pair_tunnel else ['v2'],
                       'active': active if with_pair_tunnel else 'v2', 'prio': 5291, 'table': 5202, 'targets': {'set': 'l2'}},
                      {'id': 'c3', 'role': 'lane', 'members': ['v3'], 'active': 'v3', 'prio': 5292, 'table': 5203,
                       'targets': {'set': 'l3'}}]
    return m


class LaneWithAPairTunnel(Twin):
    def ep(self, st, now=1000, with_pair_tunnel=True, active='t1'):
        probes = {'t1': {'ok': False}, 'v1': {'ok': False}, 'v2': {'ok': False}, 'v3': {'ok': False}}
        facts = {'ovpn_next': {'v1': False, 'v2': False, 'v3': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
        _act, st2 = self.call('ov_ctl.decide', lane_model(with_pair_tunnel, active), st, probes, now, CFG, None, facts)
        return st2.get('walk_ep') or {}

    def test_a_new_pair_failure_is_a_new_episode_for_the_lane_member(self):
        st = {'fails': {'t1': 2, 'v1': 2, 'v2': 2, 'v3': 2}, 'walk_ep': {'v1': 100, 'v2': 100, 'v3': 100}, 'last_switch': 500}
        self.assertEqual(self.ep(st), {'t1': 1000, 'v1': 1000, 'v2': 1000, 'v3': 100})

    def test_a_dead_lane_member_without_an_episode_gets_one(self):
        st = {'fails': {'t1': 2, 'v1': 2, 'v2': 2}, 'last_switch': 500}
        self.assertEqual(self.ep(st), {'t1': 1000, 'v1': 1000, 'v2': 1000})

    def test_the_same_outage_keeps_the_lane_member_start(self):
        st = {'fails': {'t1': 2, 'v1': 2, 'v2': 2}, 'walk_ep': {'v1': 100, 'v2': 100}, 'last_switch': 995}
        self.assertEqual(self.ep(st), {'t1': 1000, 'v1': 100, 'v2': 100})

    def test_a_lane_without_a_pair_tunnel_is_its_own_business(self):
        st = {'fails': {'t1': 2, 'v1': 2, 'v2': 2}, 'walk_ep': {'v1': 100, 'v2': 100}, 'last_switch': 500}
        self.assertEqual(self.ep(st, with_pair_tunnel=False), {'t1': 1000, 'v1': 1000, 'v2': 100})

    def test_a_lane_walking_its_own_active_member_keeps_its_episode(self):
        # review O1-04: the lane {t1, v2} carried by v2 walks v2 itself (decide_lanes) - a pair failure never resets that walk
        st = {'fails': {'t1': 2, 'v1': 2, 'v2': 2}, 'walk_ep': {'v1': 100, 'v2': 100}, 'last_switch': 500}
        self.assertEqual(self.ep(st, active='v2'), {'t1': 1000, 'v1': 1000, 'v2': 100})


X1, X2 = '10.8.0.1', '10.8.0.2'


class WanBackKeepsTheWalk(Twin):
    """review O1-01: the WAN back forgives only the records made since the WAN-down verdict minus WAN_GRACE; the freeze moves the host
    records with the walk memory (a record before the outage never falls before the moved episode start)."""

    def test_only_the_records_of_the_outage_are_forgiven(self):
        st = {'soft': {X1: [1, 100], X2: [1, 195]}, 'held': {X1: 1900, X2: 1995}}
        out = self.call('ov_ovpn.wan_restored', st, 200 - PE.WAN_GRACE)
        self.assertEqual((out['soft'], out['held']), ({X1: [1, 100]}, {X1: 1900}))
        self.assertEqual(self.call('ov_ovpn.wan_restored', st, None)['soft'], {})  # no verdict time known: the old rule

    def test_a_boot_before_the_wan_keeps_the_restored_records(self):
        # restored from flash: times <= 0 on the new boot's clock; the verdict at the first tick (40) - nothing restored is forgiven
        st = {'soft': {X1: [1, -300], X2: [1, -5]}, 'held': {X1: 1500, X2: 1795}}
        self.assertEqual(sorted(self.call('ov_ovpn.wan_restored', st, 40 - PE.WAN_GRACE)['soft']), [X1, X2])

    def freeze(self, twin):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        st = {'soft': {X1: [1, 100], X2: [1, 195]}, 'held': {X1: 1900}}
        raw = {'wan': 'down', 'wan_since': 200, 'walk_ep': {'v1': 90}}
        if twin == 'lua':
            r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps(
                {'op': 'freeze_hosts', 'conf': conf, 'ram': ram, 'st': st, 'raw': raw, 'd': 30}), capture_output=True, text=True,
                encoding='utf-8', timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            return json.loads(r.stdout.strip().splitlines()[-1])
        import ov_main
        import ov_exec
        app = ov_main.App(conf, ram, out=lambda l: None)
        t = type('T', (), {})()
        t.st = st
        app._ov = {'v1': t}
        app._ovhosts = {'v1': {'soft': st['soft'], 'held': st['held']}}  # the very dicts (like _ovhosts_in)
        app._walk_freeze_hosts(raw, 30)
        return {'raw': raw, 'st': st, 'file': ov_exec.read_json(os.path.join(ram, 'ovpn-hosts.json'))}

    def test_the_freeze_moves_the_host_records_once(self):
        for twin in ['py'] + (['lua'] if LUA else []):
            with self.subTest(twin=twin):
                r = self.freeze(twin)
                self.assertEqual(r['raw']['wan_since'], 230)
                self.assertEqual(r['st']['soft'], {X1: [1, 130], X2: [1, 225]})  # moved once, though shared with the RAM host memory
                self.assertEqual(r['st']['held'], {X1: 1930})
                self.assertEqual(r['file']['v1']['soft'], {X1: [1, 130], X2: [1, 225]})
                # the WAN back after the moved verdict: X2 (failed 5 s before the verdict) forgiven, X1 (before the outage) kept
                kept = self.call('ov_ovpn.wan_restored', r['st'], r['raw']['wan_since'] - PE.WAN_GRACE)['soft']
                self.assertEqual(kept, {X1: [1, 130]})


class StuckExecutor(unittest.TestCase):
    """review O1-02: a bad executor (VPN-OWN-167) or one in its start back-off (VPN-OWN-120) has no host to try - decide lets the pair go
    to the other protocol; the back-off is a wait that is not a pacing one."""
    ENTRY = {'servers': [{'host': X1, 'port': 1194, 'proto': 'udp'}, {'host': X2, 'port': 1194, 'proto': 'udp'}]}
    CASES = [{'idx': None},
             {'idx': None, 'bad': {'code': 'VPN-OWN-167', 'why': 'options'}},
             {'idx': None, 'errs': [1, 1005]},
             {'idx': None, 'errs': [1, 990]}]

    def py(self):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        app = ov_main.App(d + '/conf', d + '/ram', out=lambda l: None)
        app._ovlogins_in = lambda t, now: None
        app._ovacct_in = lambda tid, t, now: None
        out = []
        for x in self.CASES:
            t = type('T', (), {})()
            t.entry, t.idx, t.st, t.cfg, t.ep = self.ENTRY, x['idx'], {}, {}, None
            t.bad, t.errs = x.get('bad'), x.get('errs') or [0, None]
            app._ov = {'v1': t}
            out.append({'next': app.ovpn_next(1000)['v1'], 'wait': app.ovpn_waits(1000)[0].get('v1')})
        return out

    def test_python(self):
        self.assertEqual(self.py(), [{'next': True, 'wait': None}, {'next': False, 'wait': None},
                                     {'next': False, 'wait': [C('OWN-OVPN-FATAL'), 1005]}, {'next': True, 'wait': None}])

    @unittest.skipUnless(LUA, 'no lua')
    def test_lua_alike(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        tun = [dict(x, entry=self.ENTRY) for x in self.CASES]
        r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps(
            {'op': 'ovpn_next', 'conf': d + '/conf', 'ram': d + '/ram', 'tunnels': tun, 'now': 1000}), capture_output=True,
            text=True, encoding='utf-8', timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1]), self.py())


class CapBoundsEveryWalk(Twin):
    """review O1-02 (insurance): the cap bounds a walk whose executor offers a host every tick too - past the cap (from the carrier's
    last answer) the walk is over (VPN-OWN-159 why=cap) and the live WG member takes the pair (bridge off)."""

    def go(self, ep_start):
        m = pair('v1')
        m['channels'][0]['primary'] = 'v1'
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': ep_start}, 'last_switch': 100}
        facts = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_cap': {'v1': 300}}
        act, st2 = self.call('ov_ctl.decide', m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 1000, dict(CFG, bridge='off'), None, facts)
        return act, [e.get('why') for e in st2.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')]

    def test_within_the_cap_the_executor_goes_on(self):
        act, done = self.go(900)
        self.assertEqual((act['do'], act.get('tunnel')), ('server', 'v1'))
        self.assertEqual(done, [])

    def test_past_the_cap_the_live_member_takes_the_pair(self):
        act, done = self.go(600)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'))
        self.assertEqual(done, ['cap'])


class RecoveredOnlyOnAnAnswer(Twin):
    """review O1-05: after a boot / the WAN back / a late tick the failure counters start anew - a tick with fails < fails_needed and
    no answer of the carrier is no recovery: no VPN-OWN-059, dead_since / cdead / walk_done kept; a real answer recovers."""

    def go(self, ok):
        st = {'fails': {}, 'dead_since': 500, 'cdead': {'t1': 400}, 'walk_done': 't1', 'last_switch': 100}
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
        return self.call('ov_ctl.decide', pair('t1'), st, {'t1': {'ok': ok}, 'v1': {'ok': False}}, 1000, CFG, None, facts)

    def test_no_answer_is_no_recovery(self):
        act, st2 = self.go(False)
        self.assertNotEqual(act['code'], C('OWN-RECOVERED'))
        self.assertEqual((st2['dead_since'], st2.get('walk_done')), (500, 't1'))

    def test_an_answer_recovers(self):
        act, st2 = self.go(True)
        self.assertEqual(act['code'], C('OWN-RECOVERED'))
        self.assertIsNone(st2['dead_since'])


if __name__ == '__main__':
    unittest.main()
