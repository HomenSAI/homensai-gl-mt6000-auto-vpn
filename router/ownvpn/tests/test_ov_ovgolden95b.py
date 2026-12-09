# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-95 (kernel lab ovgolden on integ/a12-95, private/fix-a1270/lab95; Fable FABLE-REVIEW-95-OVGOLDEN2 / FABLE-95-A,
Nano n95og2). Behaviour on both twins (Python is the reference; the Lua twin answers alike through test_ov_srv.Twin / ov_driver_g3):
  EPISODE (OG2-01 / OG2-02, Fable variant B - ONE source: ov_ctl walk_ep): a NEW failure of the pair (the dead carrier carried the LAN
          walk_fresh s since the last switch and is not the bridge of a walk) opens a new episode for every dead / episode-holding member -
          its IPs / servers are tried once again (lab c episode 2, and the mirror for WireGuard); a bridge that dies (even again and
          again) or a switch that dies within seconds is the same outage - no tried IP becomes fresh.
  CAP     (A95-01): the pacing wait of an OpenVPN walk is bounded - facts ovpn_cap s after the episode start the walk is over
          (VPN-OWN-159 why=cap) and the live other member takes the pair.
  CMD     (A95-01): an attempt that ends with a failed command after CONNECTED leaves the host's soft record (it was tried).
  FILES   (OG2-03 / OG2-04, Nano n95og2): every way out of the mode forgets the walk memory (App.walk_clear: ctl.json + ovpn-hosts.json),
          the host memory is on disk before the attempt's line VPN-OWN-290, a member that leaves the model leaves no host memory.
  SIGN    (Fable, -96 restore): the current server «carries a failure record» whatever the sign of its time."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
from test_ov_srv import Twin, host, entry  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

C = ov_codes.code
X, Y, Z, W = '10.33.0.2', '10.34.0.2', '10.35.0.2', '10.36.0.2'
HOSTS = [host(X, 1231), host(X, 1232), host(X, 1233), host(X, 1234), host(Y, 1231), host(Y, 1232), host(Z, 1231), host(W, 1231)]
CFG = {'server_first': 'on', 'bridge': 'on', 'return_primary': 'always', 'walk_fresh': 120}


def pair(carrier):
    m = model_owner(10)
    m['channels'][0].update(active=carrier)
    return m


def read_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


class EpisodeRule(Twin):
    def ep(self, carrier, st, ok=None, now=1000, cfg=None):
        ok = ok or {}
        probes = {'t1': {'ok': ok.get('t1', False)}, 'v1': {'ok': ok.get('v1', False)}}
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
        _act, st2 = self.call('ov_ctl.decide', pair(carrier), st, probes, now, dict(CFG, **(cfg or {})), None, facts)
        return st2.get('walk_ep') or {}

    def test_a_new_failure_is_a_new_episode_for_every_member(self):
        # lab c episode 2: v1 dead since 100 (its episode open), the pair carried on t1 since 500, t1 dies at 1000
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 500}
        self.assertEqual(self.ep('t1', st), {'t1': 1000, 'v1': 1000})

    def test_the_mirror_for_wireguard(self):
        # OG2-02: t1 dead since 100 (episode open), the pair carried on v1 since 500, v1 dies: t1's servers are tried again
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'t1': 100}, 'last_switch': 500}
        self.assertEqual(self.ep('v1', st), {'t1': 1000, 'v1': 1000})

    def test_a_dying_bridge_is_the_same_outage(self):
        # OG2-01: v1 died at 100, t1 carries as the bridge of v1's walk; t1 dies - v1 keeps 100 (no IP fresh again)
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 300, 'bridge': {'from': 'v1', 'since': 300}}
        self.assertEqual(self.ep('t1', st)['v1'], 100)

    def test_a_flapping_bridge_never_resets_the_walk(self):
        # the bridge dies five times, each time after 150 s of work (> walk_fresh): v1's episode stays 100 every time
        for k in range(5):
            now = 1000 + 400 * k
            st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': now - 150,
                  'bridge': {'from': 'v1', 'since': now - 150}}
            with self.subTest(k=k):
                self.assertEqual(self.ep('t1', st, now=now)['v1'], 100)

    def test_a_bridge_whose_walk_just_ended_counts_from_its_end(self):
        # lab ovgolden-e: the bridge t1 carried since 300, v1's walk ended at 990 (bridge_end), t1 dies at 1000 - the same outage
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 300, 'bridge_end': 990}
        self.assertEqual(self.ep('t1', st)['v1'], 100)
        # ... but once t1 carried walk_fresh s as itself, its death is a new failure
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 300, 'bridge_end': 870}
        self.assertEqual(self.ep('t1', st)['v1'], 1000)

    def test_a_switch_that_dies_within_seconds_is_the_same_outage(self):
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 995}
        self.assertEqual(self.ep('t1', st)['v1'], 100)

    def test_the_next_ticks_of_one_death_change_nothing(self):
        st = {'fails': {'t1': 2, 'v1': 2}, 'walk_ep': {'t1': 990, 'v1': 100}, 'last_switch': 500}
        self.assertEqual(self.ep('t1', st), {'t1': 990, 'v1': 100})

    def test_a_live_member_without_an_episode_gets_none(self):
        # v1 answers (and never failed): no episode is opened for it - the pair moves to it as before
        st = {'fails': {'t1': 2}, 'last_switch': 500}
        self.assertEqual(self.ep('t1', st, ok={'v1': True}), {'t1': 1000})


class Cap(Twin):
    def go(self, ep_start):
        m = pair('v1')
        m['channels'][0]['primary'] = 'v1'
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': ep_start}, 'last_switch': 100}
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), 1050]}, 'ovpn_fresh': {'v1': True},
                 'ovpn_cap': {'v1': 300}}
        act, st2 = self.call('ov_ctl.decide', m, st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 1000, dict(CFG, bridge='off'), None, facts)
        return act, [e for e in st2.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')]

    def test_bridge_off_waits_for_the_untried_ip_within_the_cap(self):
        act, done = self.go(900)
        self.assertEqual((act['do'], act['code'], act.get('rule')), ('none', C('OWN-OVPN-LOGIN-GAP'), 'ovpn_login_gap'))
        self.assertEqual(done, [])

    def test_past_the_cap_the_walk_is_over_and_the_live_member_takes_the_pair(self):
        act, done = self.go(600)
        self.assertEqual((act['do'], act['tunnel']), ('switch', 't1'))
        self.assertEqual([e.get('why') for e in done], ['cap'])


class CmdFailed(unittest.TestCase):
    def test_the_host_of_a_failed_command_was_tried(self):
        # the shared executor case cmd-fail (CONNECTED, then `ip rule add` of the probe table failed) - Python and the Lua twin (test_ov_g3)
        cases = read_json(HERE / 'ov_cases_g3.json')
        o = next(x for x in cases['tunnels'] if x['name'] == 'cmd-fail')['out']
        self.assertEqual(o['out'][0]['code'], C('OWN-OVPN-FATAL'))
        self.assertEqual(sorted(o['st']['soft']), ['203.0.113.10'])
        self.assertEqual(o['out'][0]['hold']['code'], C('OWN-OVPN-HOST-PAUSE'))


class Sign(Twin):
    def test_a_failure_record_of_another_boot_still_counts(self):
        e = entry('v1', HOSTS)
        st = self.call('ov_ovpn.soft_failed', {}, X, -500)[0]  # a record restored from another boot: its time is negative here
        self.assertTrue(self.call('ov_ovpn.has_failed', st, X))
        self.assertFalse(self.call('ov_ovpn.has_failed', st, Y))
        out = self.call('ov_ovprof.candidates', e, 0, st, 100)
        self.assertIn(0, out)   # the current server comes back last (before: «failed_at > 0» left it out)
        self.assertEqual(out[-1], 0)


class Files(unittest.TestCase):
    def app(self):
        import ov_main
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return ov_main.App(d + '/conf', d + '/ram', out=lambda l: None), d + '/ram/'

    def test_every_way_out_of_the_mode_forgets_the_walk(self):
        app, ram = self.app()
        for name in ('ctl.json', app.OVHOSTS_FILE):
            with open(ram + name, 'w') as f:
                f.write('{"v1": {"soft": {"%s": [1, 5]}}}' % X)
        app._ovhosts = {'v1': {'soft': {X: [1, 5]}}}
        app.walk_clear()
        self.assertEqual([n for n in ('ctl.json', app.OVHOSTS_FILE) if (Path(ram) / n).exists()], [])
        self.assertIsNone(app._ovhosts)
        # the four ways out call it (both twins); a12-97 (critic A-05): + the enable (a new run starts every walk clean)
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        # a12-107 (critic M-1): + the RAM-only end of a return on a read-only flash (flash_ro_release)
        self.assertEqual(py.count('self.walk_clear()'), 6)
        self.assertEqual(lua.count('self:walk_clear()'), 6)

    def test_the_unknown_mode_without_a_copy_forgets_the_walk(self):
        app, ram = self.app()
        with open(ram + app.OVHOSTS_FILE, 'w') as f:
            f.write('{}')
        Path(app.p('mode.json')).parent.mkdir(parents=True, exist_ok=True)
        with open(app.p('mode.json'), 'w') as f:
            f.write('"bogus"')
        app.gl_backup_read = lambda by: None
        app.guard_lift = lambda why: None
        self.assertEqual(app._unknown_mode('test'), C('OWN-MODE-UNKNOWN'))
        self.assertFalse((Path(ram) / app.OVHOSTS_FILE).exists())

    def test_the_attempt_is_saved_before_its_line(self):
        import ov_ovpn
        app, ram = self.app()
        t = type('T', (), {})()
        t.st = ov_ovpn.soft_failed({}, Y, app.ctx.clock())[0]
        app._ov = {'v1': t}
        seen = []
        app.say = lambda code, fields: seen.append((code, read_json(ram + app.OVHOSTS_FILE)))
        app._ovlog(C('OWN-OVPN-HOST-TRY'), {'tunnel': 'v1', 'n': 1, 'ok': False})
        self.assertEqual(sorted(seen[0][1]['v1']['soft']), [Y])  # on disk when the line is said


if __name__ == '__main__':
    unittest.main()
