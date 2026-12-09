# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-80: the pair controller and the bridge (ov_ctl).
F79-7  one lost probe is never a verdict: VPN-OWN-062 needs fails_needed (2) lost checks in a row = loss=10 of the 20-probe window
       (the stand's 16 bridge starts; a pin of the rule, not a fix).
F79-1  a total outage (every server failed) is refuted by a failed server that answers again: the next failure walks all of them behind
       the bridge (before: VPN-OWN-159 tried=10 without one attempt, no bridge, the traffic back only by the return policy).
M2     the bridge's member died while servers of the walked channel are untried: they go first, not the other protocol.
M4     the OpenVPN executor only WAITS (the login pace VPN-OWN-174) with an untried host left: the bridge neither ends nor is it skipped.
M7     the owner's choice of a member survives the bridge; a FAILED way back keeps the bridge.
L5     the login memory follows the pace's own window (settings ovpn.login_window).
Python is the reference; the Lua twin must answer alike."""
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
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402
from test_ov_stops import model_owner  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
# a12-82: these scenarios pin the F79/M mechanics at the -80 confirmation of the way back (10 s); the default (60 s, owner 26.11) and
# the limiter: test_ov_bridge82
CFG = {'bridge': 'on', 'return_primary': 'never', 'pending_wait': 11, 'bridge_confirm': 10}
ALL = ['s%d' % i for i in range(1, 11)]


def run_py(spec):
    """One tick = 1 s; phases [{'alive': WG servers that answer, 'v1': bool, 'next': bool, 'wait': [code, at] | None, 'ticks': n,
    'okswitch': bool}]. A synchronous WG attempt takes 1 s (answered) or 10 s (silent); an asynchronous one is judged by the probes; an
    OpenVPN rotation is a pending job nobody answers within the phase. Rows [t, do, target, code, ok, bridge, events, mark, loss]."""
    model, st, now, rows, last = model_owner(10), {}, spec.get('t0', 0), [], None
    if spec.get('carrier'):
        model['channels'][0]['active'] = spec['carrier']
    if spec.get('primary'):
        model['channels'][0]['primary'] = spec['primary']
    for s in model['servers']:
        s['port'] = 51820
    cfg = dict(CFG, **spec.get('cfg', {}))
    for ph in spec['phases']:
        end = now + ph['ticks']
        while now < end:
            a = model['tunnels'][0]['active']
            facts = {'ovpn_next': {'v1': ph.get('next', True)}}
            if ph.get('wait'):
                facts['ovpn_wait'] = {'v1': ph['wait']}
            if ph.get('manual'):
                facts['manual'] = {'c1': ph['manual']}
            act, st = ov_ctl.decide(model, st, {'t1': {'ok': a in ph['alive']}, 'v1': {'ok': ph['v1']}}, now, cfg, None, facts)
            ev = [e['code'] + (':%d' % e['tried'] if 'tried' in e else '') for e in st['ev']]
            st['ev'] = []
            dead = [d['code'] for d in act.get('dead_now') or []]
            do, ok, dt, target = act['do'], None, 1, act.get('server') or act.get('tunnel')
            if do == 'switch':
                ok = ph.get('okswitch', True)
                st = ov_ctl.after(st, act, ok, now, cfg)
                if ok:
                    model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
            elif do in ('server', 'restart') and act['tunnel'] == 'v1':
                st = ov_ctl.start_pending(st, dict(act, do='restart', server=None, rotate=True), now, cfg)
            elif do in ('server', 'restart') and (act.get('optional') or act.get('fresh')):
                if do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                st = ov_ctl.start_pending(st, act, now, cfg)
            elif do in ('server', 'restart'):
                ok = (act['server'] if do == 'server' else a) in ph['alive']
                st = ov_ctl.after(st, act if ok else dict(act, silent=10, diag=C('OWN-HS-SILENT')), ok, now, cfg)
                if ok and do == 'server':
                    model = ov_model.apply_server(model, 't1', act['server'])
                dt = 1 if ok else 10
            ev += [e['code'] for e in st['ev']]
            st['ev'] = []
            note = [act['code'], act.get('retry_at'), act.get('rule')]
            if do != 'none' or dead or ev or note != last:
                rows.append([now, do, target, act['code'], ok, act.get('bridge'), dead + ev, (st.get('bridge') or {}).get('from'),
                             ov_ctl.loss(st, 't1'), act.get('retry_at'), act.get('rule')])
            last = note
            st = ov_ctl.prune(st, now, cfg)
            now += dt
    return {'rows': rows, 'carrier': model['channels'][0]['active'], 'server': model['tunnels'][0]['active'],
            'bridge': (st.get('bridge') or {}).get('from'), 'failed': sorted((st.get('failed_at') or {}).get('t1') or {}),
            'again': sorted((st.get('again') or {}).items())}


def run_lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_ctl80.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True,
                       text=True, encoding='utf-8', timeout=180, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def ph(alive, v1, ticks, **kw):
    return dict({'alive': alive, 'v1': v1, 'ticks': ticks}, **kw)


OUT = ph([], False, 220, next=False)  # nothing answers (WG blocked, OpenVPN without a host): the whole WG list fails
PACE = [C('OWN-OVPN-LOGIN-PACE'), 600]
OFF = {'stops': {'master': 'off', 'rules': {}}}
SPECS = {
    # F79-7: one lost check, then two in a row
    'one-lost': {'phases': [ph(ALL, True, 30), ph([], True, 1), ph(ALL, True, 30)]},
    'two-lost': {'phases': [ph(ALL, True, 30), ph([], True, 2), ph(ALL, True, 30)]},
    # F79-1: a total outage, the path back (s1 answers by itself), minutes later s1 dies
    'outage': {'phases': [ph(ALL, True, 60), OUT, ph(ALL, True, 300), ph(ALL[1:], True, 60)]},
    'outage-off': {'cfg': OFF, 'phases': [ph(ALL, True, 60), OUT, ph(ALL, True, 300), ph(ALL[1:], True, 60)]},
    'outage-no-bridge': {'cfg': {'bridge': 'off'}, 'phases': [ph(ALL, True, 60), OUT, ph(ALL, True, 300), ph(ALL[1:], True, 60)]},
    # F79-1 the second way back: a later round's attempt on a failed server answered (its failure record leaves, the others stay)
    'outage-round2': {'cfg': OFF, 'phases': [ph(ALL, True, 60), OUT, ph(['s5'], False, 140, next=False), ph(['s5'], True, 60),
                                                  ph(ALL[:4] + ALL[5:], True, 60)]},
    # the memory stays when the failures came one by one (s2..s10 never failed before they died): no second walk of the dead
    # a12-82: the bridge budget (3 per hour) would hold the 4th way back 300 s here - the -80 memory mechanics are pinned without it
    'one-by-one': {'cfg': {'stops': {'master': 'on', 'rules': {'bridge_budget': False}}},
                   'phases': [ph(ALL[k:], True, 60) for k in range(10)] + [ph([], True, 60)]},
    # ... and an answer shorter than BRIDGE_CONFIRM s refutes nothing
    'short-answer': {'phases': [ph(ALL, True, 60), OUT, ph(ALL, True, 8), ph(ALL[1:], True, 30)]},
    # M2: the bridge's member dies after a few servers, s9 is alive
    'm2': {'phases': [ph(ALL, True, 20), ph([], True, 25), ph(['s9'], False, 130)]},
    'm2-all-dead': {'phases': [ph(ALL, True, 20), ph([], True, 25), ph([], False, 150)]},
    'm2-ovpn-from': {'carrier': 'v1', 'primary': 'v1', 'phases': [ph(ALL, True, 20), ph(ALL, False, 8), ph(ALL[1:], False, 30)]},
    # M4: the carrier and primary v1 dies; the pace holds the next login until t=600, then a host answers
    'm4': {'carrier': 'v1', 'primary': 'v1', 'phases': [
        ph(ALL, True, 20), ph(ALL, False, 20), ph(ALL, False, 100, next=False, wait=PACE), ph(ALL, True, 40)]},
    'm4-at-once': {'carrier': 'v1', 'primary': 'v1', 'phases': [
        ph(ALL, True, 20), ph(ALL, False, 100, next=False, wait=PACE), ph(ALL, True, 40)]},
    'm4-no-bridge': {'carrier': 'v1', 'primary': 'v1', 'cfg': {'bridge': 'off'}, 'phases': [
        ph(ALL, True, 20), ph(ALL, False, 60, next=False, wait=PACE)]},
    'm4-no-host': {'carrier': 'v1', 'primary': 'v1', 'phases': [  # no wait: nothing is left - the bridge ends as before
        ph(ALL, True, 20), ph(ALL, False, 20), ph(ALL, False, 60, next=False)]},
    # M7: the way back fails (the plan rolled back), later it works
    'back-fails': {'phases': [ph(ALL, True, 20), ph([], True, 5), ph(ALL, True, 25, okswitch=False), ph(ALL, True, 20)]},
}


class Ctl80(unittest.TestCase):
    def rows(self, name):
        return run_py(SPECS[name])

    def test_one_lost_probe_is_never_a_verdict(self):
        # F79-7 pin: 062 and the bridge need fails_needed = 2 lost checks in a row; loss=10 = exactly 2 of 20 (the stand's 16 lines)
        r = self.rows('one-lost')
        self.assertEqual([x for x in r['rows'] if x[1] != 'none' or x[6]], [])
        r = self.rows('two-lost')
        first = next(x for x in r['rows'] if x[6])
        self.assertEqual((first[6], first[8], first[3], first[1]), ([C('OWN-PROBE-FAIL')], 10, C('OWN-BRIDGE'), 'switch'))
        # the tunnel itself answers again: no server change, back after BRIDGE_CONFIRM s of unbroken answers (never at once, never later)
        acts = [x for x in r['rows'] if x[1] != 'none']
        self.assertEqual([(x[1], x[2], x[5]) for x in acts], [('switch', 'v1', 'start'), ('switch', 't1', 'back')])
        self.assertEqual(acts[1][0] - acts[0][0], 1 + ov_ctl.BRIDGE_CONFIRM)

    def test_total_outage_memory_is_refuted_by_an_answer(self):
        for name in ('outage', 'outage-off'):
            with self.subTest(name=name):
                r = self.rows(name)
                late = [x for x in r['rows'] if x[0] >= 280 + 300 - 10 and x[1] != 'none']
                self.assertEqual((late[0][1], late[0][3], late[0][5]), ('switch', C('OWN-BRIDGE'), 'start'), late)  # the bridge at once
                self.assertEqual((late[1][1], late[1][4]), ('server', True), late)        # a WG server is tried behind it ...
                self.assertEqual((late[2][1], late[2][2], late[2][5]), ('switch', 't1', 'back'))  # ... and takes the LAN back
                self.assertLess(late[2][0] - late[0][0], 20)                                # (the stand: 142 s)
                self.assertEqual(r['carrier'], 't1')

    def test_total_outage_without_the_bridge_walks_the_channel_first(self):
        r = self.rows('outage-no-bridge')
        late = [x for x in r['rows'] if x[0] >= 570 and x[1] != 'none']
        self.assertEqual((late[0][1], late[0][4]), ('server', True), late)
        self.assertEqual(r['carrier'], 't1')

    def test_total_outage_second_way_back(self):
        r = self.rows('outage-round2')
        i = next(k for k, x in enumerate(r['rows']) if x[1] == 'server' and x[2] == 's5' and x[4])
        late = [x for x in r['rows'][i + 1:] if x[1] != 'none' and x[0] > 300]
        self.assertEqual(late[0][3], C('OWN-BRIDGE'), late)
        self.assertEqual((late[1][1], late[1][4]), ('server', True), late)
        self.assertEqual(r['carrier'], 't1')

    def test_one_by_one_failures_keep_the_memory(self):
        r = self.rows('one-by-one')
        i = next(k for k, x in enumerate(r['rows']) if C('OWN-WALK-DONE') + ':10' in x[6])
        tried = [x[2] for x in r['rows'][:i] if x[1] == 'server']
        self.assertEqual(sorted(set(tried), key=lambda x: int(x[1:])), ALL[1:])  # every other server once, the 10th failure: 159,
        self.assertEqual((r['rows'][i][1], r['rows'][i][2]), ('switch', 'v1'))     # ... the other protocol
        self.assertEqual(r['carrier'], 'v1')

    def test_a_short_answer_refutes_nothing(self):
        r = self.rows('short-answer')
        late = [x for x in r['rows'] if x[0] >= 280 and x[1] == 'switch']
        self.assertEqual((late[0][3], late[0][5]), (C('OWN-CHANNEL-SWITCH'), None))

    def test_m2_the_walked_channel_goes_first(self):
        r = self.rows('m2')
        t = next(x[0] for x in r['rows'] if x[0] >= 45 and x[1] != 'none')
        i = next(k for k, x in enumerate(r['rows']) if x[5] == 'back')
        walk = [x for x in r['rows'][:i] if x[0] >= t and x[1] in ('server', 'restart')]
        self.assertNotIn('v1', [x[2] for x in walk])                                         # no OpenVPN attempt in between ...
        self.assertEqual((walk[-1][2], walk[-1][4]), ('s9', True))
        tried = [x[2] for x in r['rows'][:i] if x[1] == 'server']
        self.assertEqual(len(tried), len(set(tried)))                                        # ... every WG server once ...
        self.assertEqual(r['rows'][i][1:4], ['switch', 't1', C('OWN-CHANNEL-SWITCH')])        # ... the way back
        self.assertEqual((r['carrier'], r['server'], r['bridge']), ('t1', 's9', None))

    def test_m2_nothing_left_the_other_protocol(self):
        r = self.rows('m2-all-dead')
        seq = [(x[1], x[2]) for x in r['rows'] if x[1] in ('server', 'restart')]
        i = seq.index(('server', 'v1'))
        self.assertEqual(sorted({s for d, s in seq[:i]}, key=lambda x: int(x[1:])), ALL[1:])  # all of WG before the first OpenVPN host
        self.assertIn(C('OWN-WALK-DONE') + ':10', [e for x in r['rows'] for e in x[6]])
        self.assertIsNone(r['bridge'])                                                       # never «the bridge works» over a kill switch

    def test_m2_an_openvpn_attempt_in_flight_does_not_hold_the_walk(self):
        # v1 was the carrier, the bridge went to t1, its server dies while the OpenVPN host connects (up to 30 s): WG is walked meanwhile
        r = self.rows('m2-ovpn-from')
        wg = [x for x in r['rows'] if x[0] >= 28 and x[1] == 'server' and x[2] != 'v1']
        self.assertTrue(wg and wg[0][0] <= 32 and wg[0][4], r['rows'])

    def test_m4_a_login_wait_never_ends_the_bridge(self):
        r = self.rows('m4')
        sw = [(x[2], x[3], x[5]) for x in r['rows'] if x[1] == 'switch']
        self.assertEqual(sw, [('t1', C('OWN-BRIDGE'), 'start'), ('v1', C('OWN-CHANNEL-SWITCH'), 'back')])
        notes = [x for x in r['rows'] if x[3] == C('OWN-OVPN-LOGIN-PACE')]
        self.assertTrue(notes and all((x[5], x[7], x[9], x[10]) == ('walk', 'v1', 600, 'ovpn_login_pace') for x in notes), r['rows'])
        self.assertEqual(r['carrier'], 'v1')

    def test_m4_the_final_carrier_does_not_depend_on_the_pace_window(self):
        r = self.rows('m4-at-once')
        self.assertEqual([(x[2], x[5]) for x in r['rows'] if x[1] == 'switch'], [('t1', 'start'), ('v1', 'back')])
        self.assertEqual(r['carrier'], 'v1')

    def test_m4_without_the_bridge_or_a_host_as_before(self):
        r = self.rows('m4-no-bridge')
        self.assertEqual([(x[2], x[3]) for x in r['rows'] if x[1] == 'switch'], [('t1', C('OWN-CHANNEL-SWITCH'))])
        r = self.rows('m4-no-host')
        self.assertEqual((r['carrier'], r['bridge']), ('t1', None))

    def test_m4_all_dead_names_the_wait(self):
        # every WG server blocked, v1 dead and only waiting for its login: the pace and ITS time, not VPN-OWN-055 with a block's end
        m = model_owner(10)
        m['channels'][0].update(active='v1', primary='v1')
        # a12-95 (Fable OG2-01/02): the WG servers were blocked in THIS outage - v1's death was seen before (walk_ep): no new episode
        st = {'fails': {'t1': 2, 'v1': 2}, 'blocked': {s: 900 for s in ALL}, 'restarts': {'t1': 95}, 'walk_ep': {'v1': 90}}
        case = {'model': m, 'st': st, 'probes': {'t1': {'ok': False}, 'v1': {'ok': False}}, 'now': 100, 'cfg': CFG,
                'facts': {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': PACE}}}
        got = [ov_ctl.decide(m, st, case['probes'], 100, CFG, None, case['facts'])[0]]
        if LUA:
            import test_ov_m72 as m72
            got.append(m72.lua(dict(case, op='decide')))
        for a in got:
            self.assertEqual((a['do'], a['code'], a['retry_at'], a['rule'], a['all_dead']),
                             ('none', C('OWN-OVPN-LOGIN-PACE'), 600, 'ovpn_login_pace', True))

    def test_failed_way_back_keeps_the_bridge(self):
        r = self.rows('back-fails')
        sw = [(x[2], x[4], x[5], x[7]) for x in r['rows'] if x[1] == 'switch']
        self.assertEqual(sw[0], ('v1', True, 'start', 't1'))
        self.assertGreaterEqual(sw.count(('t1', False, 'back', 't1')), 1)     # refused: the mark stays
        self.assertEqual(sw[-1], ('t1', True, 'back', None))                   # return_primary=never: only the bridge brings it back
        self.assertEqual((r['carrier'], r['bridge']), ('t1', None))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua_twin_alike(self):
        for name, spec in sorted(SPECS.items()):
            with self.subTest(name=name):
                self.assertEqual(run_lua({'op': 'run', 'spec': spec, 'base': CFG}), json.loads(json.dumps(run_py(spec))))


# M7: the owner's choice in manual.json over the bridge - [manual before, carrier, bridge.from] -> [holds, file after]
MODEL = {'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'primary': 't1', 'active': 't1'}], 'tunnels': [], 'servers': []}
HOLDS = [[{'c1': 'v1'}, 'v1', None], [{'c1': 'v1'}, 't1', 'v1'], [{'c1': 'v1'}, 't1', None], [{'c1': 'v1'}, 't1', 't1'],
         [{'c1': 'v9'}, 't1', 'v9'], [{}, 't1', 'v1'], [{'c1': 't1'}, 'v1', 't1']]
HOLDS_OUT = [[{'c1': 'v1'}, {'c1': 'v1'}], [{}, {'c1': 'v1'}], [{}, {}], [{}, {}], [{}, {}], [{}, {}], [{}, {}]]


def app_py(conf, ram):
    import ov_main
    return ov_main.App(conf, ram, out=lambda l: None)


class Callers(unittest.TestCase):
    """ov_main: manual_holds (M7), ovpn_wait (M4), the login list (L5) - py and the Lua twin."""

    def both(self, case, py):
        for twin in ('py', 'lua'):
            if twin == 'lua' and not LUA:
                continue
            with self.subTest(twin=twin), tempfile.TemporaryDirectory() as d:
                conf, ram = os.path.join(d, 'conf'), os.path.join(d, 'ram')
                os.makedirs(conf)
                os.makedirs(ram)
                yield twin, (py(conf, ram) if twin == 'py' else run_lua(dict(case, conf=conf, ram=ram)))

    def test_m7_the_owners_choice_survives_the_bridge(self):
        def py(conf, ram):
            app, out = app_py(conf, ram), []
            f = Path(conf) / 'manual.json'
            for raw, active, walked in HOLDS:
                f.write_text(json.dumps(raw), encoding='utf-8')
                m = json.loads(json.dumps(MODEL))
                m['channels'][0]['active'] = active
                got = app.manual_holds(m, walked)
                out.append([got, json.loads(f.read_text(encoding='utf-8'))])
            return out
        for twin, got in self.both({'op': 'holds', 'model': MODEL, 'steps': HOLDS}, py):
            got = [[x or {}, y or {}] for x, y in got]  # (an empty Lua table is [] in JSON)
            self.assertEqual(got, HOLDS_OUT, twin)

    ENTRY = {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, 4)]}
    # [state, now, cfg]: six logins in the window with untried hosts left = a wait until the first is 10 min old; every host tried and
    # held = no wait; a free host = no wait; the account pause (AUTH_FAILED) = a wait too
    WAITS = [[{'logins': [0, 10, 20, 30, 40, 50]}, 100, {}],
             [{'soft': {'10.8.0.%d' % i: [1, 90] for i in range(1, 4)}, 'held': {'10.8.0.%d' % i: 2000 for i in range(1, 4)},
               'logins': [0, 10, 20, 30, 40, 50]}, 100, {}],
             [{'logins': [0, 10]}, 100, {}],
             [{'account': {'n': 1, 'until': 400, 'last': 90, 'hosts': ['10.8.0.1'], 'acct': False}}, 100, {}],
             [{'logins': [0, 10, 20, 30, 40, 50]}, 100, {'stops': {'master': 'off'}}]]
    WAITS_OUT = [['VPN-OWN-174', 600], None, None, ['VPN-OWN-111', 400], None]

    def test_m4_the_executors_wait_is_a_fact(self):
        def py(conf, ram):
            app, out = app_py(conf, ram), []
            for st, now, cfg in self.WAITS:
                app._ov = {'v1': type('T', (), {'entry': self.ENTRY, 'idx': 0, 'st': st, 'cfg': cfg})()}
                out.append(app.ovpn_wait(now).get('v1'))
            return out
        for twin, got in self.both({'op': 'waits', 'entry': self.ENTRY, 'steps': self.WAITS}, py):
            self.assertEqual(got, self.WAITS_OUT, twin)

    # L5: login_window = 1200 s, pace 3: logins at 0, 100, 900; at 1000 the 4th waits until 1200 - the account list of a fresh daemon too
    def test_l5_the_login_memory_follows_the_window(self):
        cfg = {'login_window': 1200, 'login_pace': 3}

        def py(conf, ram):
            st = {}
            for t in (0, 100, 900):
                st = ov_ovpn.started(st, t, cfg)
            a = ov_ovpn.may_try(st, 'h9', 1000, cfg, {'ev': []})
            app = app_py(conf, ram)
            app.settings['ovpn'] = cfg
            t = type('T', (), {})()
            t.st = st
            app._ovlg, app._ovlg_t = [], None  # what _ovlogins_in sets (a12-80: the file has its own time)
            app._ovlogins_out(t, 1000)
            app2 = app_py(conf, ram)
            app2.settings['ovpn'] = cfg
            t2 = type('T', (), {})()
            t2.st = {}
            app2._ovlogins_in(t2, 1000)
            return [st['logins'], list(a), t2.st['logins'], ov_ovpn.started({'logins': [0]}, 700)['logins']]
        for twin, got in self.both({'op': 'logins', 'cfg': cfg}, py):
            self.assertEqual(got, [[0, 100, 900], [False, C('OWN-OVPN-LOGIN-PACE'), 1200], [0, 100, 900], [700]], twin)


if __name__ == '__main__':
    unittest.main()
