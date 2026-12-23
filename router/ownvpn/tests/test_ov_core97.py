# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-97 core (critic CRITIC-96-A). Behaviour on both twins (Python is the reference; the Lua twin answers alike
through test_ov_srv.Twin / ov_driver_srv):
  A-01 (high): the cap of an OpenVPN walk (VPN-OWN-159 why=cap) ends only the CURRENT round - the other protocol's untried servers
         go next, then the OpenVPN member's later rounds go through the gate (the executor's login gap / pace keep ovpn_next false
         meanwhile). Before, after the cap decide never changed the OpenVPN host again while the episode stayed open (a process
         running without traffic: the LAN stayed dark for good with every other server dead).
  A-02 (medium): after a power cut the cap counts only the walk time spent in the episode (walk-state.json 'used'), never the
         power-off time (ep_ans restored from it).
  A-03 (medium): the WAN-down freeze moves the pending re-age leaves of the OpenVPN host records too - the holds age by the real
         power-off gap once NTP comes (VPN-OWN-338).
  A-05 / A-07: see the classes below."""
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
LIBLUA = (PKG / 'lua').resolve()
CAP = 300
HOSTS = tuple('h%d' % i for i in range(1, 13))  # 12 distinct IPs: the login pace makes the walk longer than the cap
HOLD = 240  # s: the executor's own hold of a host that just failed
GAP, PACE_N, PACE_W = 30, 6, 600  # the account's login gap and login pace (<= 6 logins per 10 min)


class CapEndsOnlyTheRound(Twin):
    """A-01: v1 (OpenVPN) carries the pair, the bridge is off, EVERY server is dead: the OpenVPN process runs but carries no traffic
    (every probe fails), the WireGuard member t1 (s1..s3) is dead too. 2 x cap + 300 s of 10-s ticks through decide + the executor's
    emulation (holds, login gap, login pace)."""

    def run_sim(self, bridge='off'):
        m = model_owner(3)
        m['channels'][0].update(active='v1', primary='v1')
        cfg = {'server_first': 'on', 'bridge': bridge, 'return_primary': 'always', 'walk_fresh': 120}
        st, now, end = {}, 1000, 1000 + 2 * CAP + 300
        held, logins, tried, job = {}, [], set(), None
        rows = []  # [t, tunnel, server|host, next fact]
        events = []
        while now <= end:
            if job is not None:  # the executor's answer: the host carries nothing either
                st, _r = self.call('ov_ctl.resolve_pending', st, 'v1', False, now, cfg, m)
                held[job] = now + HOLD
                tried.add(job)
                job = None
            avail = [h for h in HOSTS if held.get(h, -1) <= now]
            pace_ok = len([t for t in logins if now - t < PACE_W]) < PACE_N
            gap_ok = not logins or now - logins[-1] >= GAP
            nxt = bool(avail) and pace_ok and gap_ok
            facts = {'ovpn_next': {'v1': nxt}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_cap': {'v1': CAP}}
            if avail and not nxt:
                at = (min(t for t in logins if now - t < PACE_W) + PACE_W) if not pace_ok else logins[-1] + GAP
                facts['ovpn_wait'] = {'v1': [C('OWN-OVPN-LOGIN-PACE') if not pace_ok else C('OWN-OVPN-LOGIN-GAP'), at]}
                if any(h not in tried for h in avail):
                    facts['ovpn_fresh'] = {'v1': True}
            act, st = self.call('ov_ctl.decide', m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, now, cfg, None, facts)
            events += [dict(e, t=now) for e in st.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')]
            st['ev'] = []
            if act['do'] == 'server' and act['tunnel'] == 'v1':
                host = next((h for h in avail if h not in tried), avail[0] if avail else None)
                rows.append([now, 'v1', host, nxt])
                logins.append(now)
                job = host
                st = self.call('ov_ctl.start_pending', st, act, now, cfg)
            elif act['do'] == 'server' and act['tunnel'] == 't1':
                rows.append([now, 't1', act['server'], nxt])
                m['tunnels'][0]['active'] = act['server']
                st = self.call('ov_ctl.after', st, act, False, now, cfg, m)
            now += 10
        return rows, events, st

    def test_later_rounds_change_the_openvpn_host(self):
        rows, events, st = self.run_sim()
        ep0 = (st.get('walk_ep') or {}).get('v1')
        self.assertIsNotNone(ep0)
        caps = [e for e in events if e.get('tunnel') == 'v1' and e.get('why') == 'cap']
        self.assertEqual(len(caps), 1, events)  # ONE VPN-OWN-159 why=cap per episode
        t_cap = caps[0]['t']
        self.assertGreaterEqual(t_cap - ep0, CAP)
        later = [r for r in rows if r[1] == 'v1' and r[0] > t_cap]
        self.assertGreaterEqual(len(later), 1, rows)  # the OpenVPN host changes again after the cap
        # the golden rule: after the cap the other protocol's untried servers go first (s1 died as the carrier's mate before), only then
        # the OpenVPN later round (the WireGuard second round in between is paced like any later round)
        nxt = [r for r in rows if r[0] >= t_cap]
        self.assertEqual([(r[1], r[2]) for r in nxt[:2]], [('t1', 's2'), ('t1', 's3')], rows)
        # before the cap no WireGuard server is walked (bridge off: strict - the OpenVPN walk first)
        self.assertEqual([r for r in rows if r[1] == 't1' and r[0] < t_cap], [])

    def test_the_account_pauses_hold(self):
        rows, _events, _st = self.run_sim()
        ov = [r for r in rows if r[1] == 'v1']
        self.assertTrue(all(r[3] for r in ov), ov)  # never an OpenVPN attempt while the executor says «not now»
        times = [r[0] for r in ov]
        for i, t in enumerate(times):
            self.assertLessEqual(len([x for x in times if t - PACE_W < x <= t]), PACE_N)
            if i:
                self.assertGreaterEqual(t - times[i - 1], GAP)
        held_by = {}
        for t, _tid, host, _n in ov:  # a host is never tried again inside its own hold
            self.assertTrue(host not in held_by or t >= held_by[host], ov)
            held_by[host] = t + 10 + HOLD

    def test_bridge_on_alike(self):
        rows, events, _st = self.run_sim('on')
        caps = [e for e in events if e.get('tunnel') == 'v1' and e.get('why') == 'cap']
        self.assertEqual(len(caps), 1, events)
        self.assertGreaterEqual(len([r for r in rows if r[1] == 'v1' and r[0] > caps[0]['t']]), 1, rows)


class CappedReserveIsRepaired(Twin):
    """A-01: a dead OpenVPN reserve whose cap passed while the WireGuard primary carries is repaired again (an optional action under
    the budget, like before the cap was spread to every walk) - before, it was never tried again while its episode stayed open."""

    def test_capped_reserve_gets_an_optional_attempt(self):
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 50}
        facts = {'ovpn_next': {'v1': True}, 'ovpn_wait': {}, 'ovpn_fresh': {}, 'ovpn_cap': {'v1': CAP}}
        cfg = {'server_first': 'on', 'bridge': 'off', 'return_primary': 'always', 'walk_fresh': 120}
        act, _st = self.call('ov_ctl.decide', model_owner(3), st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 1000, cfg, None, facts)
        self.assertEqual((act['do'], act.get('tunnel'), act.get('optional')), ('server', 'v1', True))

    def test_the_executor_wait_still_holds_it(self):
        st = {'fails': {'v1': 2}, 'walk_ep': {'v1': 100}, 'last_switch': 50}
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-PACE'), 1200]}, 'ovpn_fresh': {},
                 'ovpn_cap': {'v1': CAP}}
        cfg = {'server_first': 'on', 'bridge': 'off', 'return_primary': 'always', 'walk_fresh': 120}
        act, _st = self.call('ov_ctl.decide', model_owner(3), st, {'t1': {'ok': True}, 'v1': {'ok': False}}, 1000, cfg, None, facts)
        self.assertEqual(act['do'], 'none')


W0 = 1800000000


class CapWithoutThePowerOff(Twin):
    """A-02: the walk time spent in the episode is written beside the snapshot (walk-state.json 'used'); the restore puts the cap's
    start at now - used on the new clock - the power-off time never counts into the cap."""
    SAVED_CTL = {'walk_ep': {'v1': 900}, 'fails': {'v1': 2}}

    def test_used_counts_from_the_last_answer(self):
        self.assertEqual(self.call('ov_persist.used', {'walk_ep': {'v1': 900, 't1': 950}, 'ep_ans': {'v1': 940}}, 1000),
                         {'t1': 50, 'v1': 60})
        self.assertEqual(self.call('ov_persist.used', {}, 1000), {})
        f = self.call('ov_persist.file', {'ctl': {}, 'hosts': {}}, 'b1', 1000, None, False, {'v1': 60})
        self.assertEqual(f['used'], {'v1': 60})
        self.assertNotIn('used', self.call('ov_persist.file', {'ctl': {}, 'hosts': {}}, 'b1', 1000, None, False, {}))

    def saved(self, used=True):
        x = {'v': 1, 'boot': 'b1', 't': 1000, 'wall': W0 + 1000, 'ctl': {'walk_ep': {'v1': 900}}, 'hosts': {}}
        if used:
            x['used'] = {'v1': 60}
        return x

    def test_restore_trusted_clock(self):
        # power off 560 s (the clocks synchronised): walk_ep carries the off-time (the tried set ages), the cap's start does not
        snap, info = self.call('ov_persist.restore', self.saved(), 'b2', 40, W0 + 1600, True, None)
        self.assertEqual((info['clock'], info['off']), ('trusted', 560))
        self.assertEqual(snap['ctl']['walk_ep'], {'v1': 900 - 1000 - 560})
        self.assertEqual(snap['ctl']['ep_ans'], {'v1': 40 - 60})

    def test_restore_unknown_clock_and_old_file(self):
        snap, _info = self.call('ov_persist.restore', self.saved(), 'b2', 40, None, False, None)
        self.assertEqual(snap['ctl']['ep_ans'], {'v1': -20})
        snap, _info = self.call('ov_persist.restore', self.saved(False), 'b2', 40, W0 + 1600, True, None)
        self.assertNotIn('ep_ans', snap['ctl'])  # a -96 file: as before (the cap from the episode start)

    def test_long_off_ends_the_episode_and_its_cap(self):
        snap, info = self.call('ov_persist.restore', self.saved(), 'b2', 40, W0 + 1000 + 40 + 4000, True, None)
        self.assertEqual(info['why'], 'off')
        self.assertNotIn('ep_ans', snap['ctl'])
        self.assertNotIn('walk_ep', snap['ctl'])

    def decide(self, ctl, now):
        m = model_owner(3)
        m['channels'][0].update(active='v1', primary='v1')
        st = dict(ctl, fails={'v1': 2, 't1': 2}, last_switch=-5000)
        facts = {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [C('OWN-OVPN-LOGIN-GAP'), now + 30]}, 'ovpn_fresh': {'v1': True},
                 'ovpn_cap': {'v1': CAP}}
        cfg = {'server_first': 'on', 'bridge': 'off', 'return_primary': 'always', 'walk_fresh': 120}
        act, st2 = self.call('ov_ctl.decide', m, st, {'t1': {'ok': False}, 'v1': {'ok': False}}, now, cfg, None, facts)
        return act, [e.get('why') for e in st2.get('ev') or [] if e.get('code') == C('OWN-WALK-DONE')]

    def test_the_walk_goes_on_after_the_power_cut(self):
        # 60 s used before the cut + 160 s since the restore (at 40) = 220 s < cap 300 (from the episode start with the power-off: 860 s):
        # the strict walk still waits for the untried IP
        snap, _info = self.call('ov_persist.restore', self.saved(), 'b2', 40, W0 + 1600, True, None)
        act, done = self.decide(snap['ctl'], 200)
        self.assertEqual((act['do'], act['code']), ('none', C('OWN-OVPN-LOGIN-GAP')))
        self.assertEqual(done, [])
        # ... and the cap still ends the round once the walk time itself passes it (60 + 260 since the restore = 320 s)
        act, done = self.decide(snap['ctl'], 300)
        self.assertEqual(done, ['cap'])

    def test_freeze_moves_the_cap_start(self):
        raw = {'walk_ep': {'v1': -660}, 'ep_ans': {'v1': -20}}
        self.assertEqual(self.call('ov_persist.freeze', raw, 30), {'walk_ep': {'v1': -630}, 'ep_ans': {'v1': 10}})


X1 = '10.8.0.1'


class HoldsAgeAfterTheFreeze(unittest.TestCase):
    """A-03: restore without NTP -> the WAN down 30 s (the freeze moves the walk memory AND the host records) -> NTP: the host holds age
    by the real power-off gap too (before, their re-age leaves stayed behind and the re-age skipped them: VPN-OWN-338 said «expired»)."""
    CASE = {'op': 'freeze_reage', 'saved': {'v': 1, 'boot': 'b1', 't': 1000, 'wall': W0 + 1000, 'ctl': {'walk_ep': {'v1': 800}},
                                            'hosts': {'v1': {'soft': {X1: [1, 900]}, 'held': {X1: 1300}}}},
            'boot': 'b2', 'now': 40, 'd': 30, 'later': 100, 'wall_later': W0 + 1000 + 600 + 100}

    def py(self):
        c = json.loads(json.dumps(self.CASE))
        snap, info = PE.restore(c['saved'], c['boot'], c['now'], 0, False, {})
        PE.freeze(snap['ctl'], c['d'], info['reage'])
        for rec in snap['hosts'].values():  # what the daemon's App._walk_freeze_hosts does at the same moment
            for x in rec.get('soft', {}).values():
                x[1] += c['d']
            for h in rec.get('held', {}):
                rec['held'][h] += c['d']
        return list(PE.reage(snap, info['reage'], c['later'], c['wall_later'], {}))

    def test_python(self):
        snap, info = self.py()
        self.assertEqual((info['off'], info['n'], info['long']), (600, 3, False))
        self.assertEqual(snap['hosts']['v1'], {'soft': {X1: [1, 900 - 1000 + 30 - 600]}, 'held': {X1: 1300 - 1000 + 30 - 600}})
        self.assertEqual(snap['ctl']['walk_ep'], {'v1': 800 - 1000 + 30 - 600})

    @unittest.skipUnless(LUA, 'no lua')
    def test_lua_alike(self):
        r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps({'op': 'unit', 'cases': [self.CASE]}),
                           capture_output=True, text=True, encoding='utf-8', timeout=60, env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(json.loads(r.stdout.strip().splitlines()[-1])[0], json.loads(json.dumps(self.py())))


class LocalStartErrorNoHold(Twin):
    """A-07: a LOCAL start error (no space, no fork, the binary refused) marks the host tried in this episode (the walk goes on to the
    next one, review O1-02) without a soft hold / failure record - and nothing of it reaches the flash walk memory."""
    ENTRY = {'servers': [{'host': X1, 'port': 1194, 'proto': 'udp'}, {'host': '10.8.0.2', 'port': 1194, 'proto': 'udp'}]}

    def test_tried_without_a_hold(self):
        st = self.call('ov_ovpn.start_failed', {}, X1, 1000)
        self.assertEqual((st['ltry'], st['soft'], st['held']), ({X1: 1000}, {}, {}))
        self.assertTrue(self.call('ov_ovpn.tried', st, X1, 1010, 900))
        self.assertFalse(self.call('ov_ovpn.tried', st, X1, 1010, 1005))  # an earlier episode: untried in this one
        self.assertFalse(self.call('ov_ovpn.has_failed', st, X1))
        self.assertEqual(self.call('ov_persist.snapshot', {}, {'v1': st}), {'ctl': {}, 'hosts': {}})

    def test_the_next_start_takes_another_host(self):
        st = self.call('ov_ovpn.start_failed', {}, X1, 1000)
        out = self.call('ov_ovprof.pick', self.ENTRY, None, st, 1010, {}, 900)
        self.assertEqual(out[0], 1)

    def test_the_state_keeps_it(self):
        st = self.call('ov_ovpn.start_failed', {}, X1, 1000)
        st = self.call('ov_ovpn.started', st, 1001, {})
        self.assertEqual(st.get('ltry'), {X1: 1000})
        self.assertNotIn('ltry', self.call('ov_ovpn.started', {}, 1001, {}))


class WalkDoneText(unittest.TestCase):
    """A-08, a13-149 texts: VPN-OWN-159 says in plain words that the walk goes on in a circle when nothing answers; VPN-OWN-338 names the
    OpenVPN servers. The words of the field why stay out of the text (the raw line of the journal carries them)."""

    def test_texts(self):
        r = ov_codes.CODES['VPN-OWN-159']
        for lang, words in (('ru', ('закончен', 'другой протокол', 'если не отвечает никто, ищет дальше по кругу', 'Мимо VPN ничего не выходит')),
                            ('en', ('is over', 'the other protocol', 'if nothing answers, goes on searching in a circle', 'Nothing leaves outside the VPN'))):
            for word in words:
                self.assertIn(word, r[lang], (lang, word))
        self.assertIn('OpenVPN', ov_codes.CODES['VPN-OWN-338']['en'])
        lua = (PKG / 'lua' / 'ov_codes.lua').read_text(encoding='utf-8')
        self.assertIn('ищет дальше по кругу', lua)


class AllDeadClockAfterWanBack(Twin):
    """Nano X5 (on CRITIC-96-A): the WAN back / a late tick reset the failure counters WITHOUT an answer - since O1-05 dead_since stayed,
    and the next «all dead» handed the LAN to GL at once (all_dead=gl) without all_dead_gl_after. Now the GL hand-over clock starts anew
    (no VPN-OWN-059: nothing answered; cdead / walk_done stay - the walk goes on where it stopped)."""
    CFG = {'server_first': 'on', 'bridge': 'off', 'return_primary': 'always', 'walk_fresh': 120, 'all_dead': 'gl',
           'all_dead_gl_after': 60}
    FACTS = {'ovpn_next': {'v1': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
    DEAD = {'t1': {'ok': False}, 'v1': {'ok': False}}

    def walk(self, st, t0, facts=None):
        acts = []
        for i in range(4):  # 10-s ticks: the counters reach fails_needed again, the pair is all dead again
            act, st = self.call('ov_ctl.decide', model_owner(3), st, self.DEAD, t0 + 10 * i, self.CFG, None,
                                dict(self.FACTS, **(facts or {})) if i == 0 else self.FACTS)
            acts.append(act)
            st['ev'] = []
        return acts, st

    def start(self, **k):
        st = {'fails': {'t1': 2, 'v1': 2}, 'dead_since': 500, 'cdead': {'t1': 400}, 'walk_done': 't1', 'last_switch': 100,
              'walk_ep': {'t1': 400, 'v1': 400}}
        st.update(k)
        return st

    def test_wan_back(self):
        acts, st = self.walk(self.start(wan='down'), 1000)
        self.assertNotIn(C('OWN-RECOVERED'), [a['code'] for a in acts])
        self.assertNotIn('gl-restore', [a['do'] for a in acts])  # never handed to GL right after the WAN came back
        self.assertGreaterEqual(st['dead_since'], 1000)

    def test_late_tick(self):
        acts, st = self.walk(self.start(), 1000, {'late': True})
        self.assertEqual(acts[0]['code'], C('OWN-TICK-LATE'))
        self.assertNotIn('gl-restore', [a['do'] for a in acts])
        self.assertGreaterEqual(st['dead_since'], 1000)

    def test_without_a_reset_the_clock_runs_on(self):
        _acts, st = self.walk(self.start(), 1000)
        self.assertEqual(st['dead_since'], 500)  # the real darkness since 500: the clock of the owner's setting is kept


class EnableStartsClean(unittest.TestCase):
    """A-05: cmd_enable forgets a walk memory left by an earlier run (flash walk-state.json, the re-age meta, ctl.json, the OpenVPN host
    memory) before the first change - the first tick of the new run never restores it."""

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
        app = ov_main.App(conf, ram, out=lambda l: None)
        app.mode_allowed = lambda: {'ok': True}
        app.mode = lambda: 'off'
        app.gate = lambda *a: {'ok': True, 'reasons': []}
        app.model = lambda: {'tunnels': []}
        app.gl_backup_read = lambda *a: None
        app.gl_backup = lambda: {}
        app.gl_backup_write = lambda b: True
        app.boot_notes = lambda m: None
        app.wan_mtu_read = lambda: None
        app.enable_claim = lambda kept: None

        def stop(_m):
            raise RuntimeError('STOP')
        app.bring_up = stop
        with self.assertRaises(RuntimeError):
            app.cmd_enable()
        self.assertEqual(self.left(conf, ram), [])

    @unittest.skipUnless(LUA, 'no lua')
    def test_lua(self):
        conf, ram = self.files()
        r = subprocess.run([LUA, str(HERE / 'ov_driver_persist96.lua'), str(LIBLUA)], input=json.dumps(
            {'op': 'enable_clears', 'conf': conf, 'ram': ram}), capture_output=True, text=True, encoding='utf-8', timeout=60,
            env=dict(os.environ, OV_MAIN_LIB='1'))
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        self.assertEqual(self.left(conf, ram), [])


if __name__ == '__main__':
    unittest.main()
