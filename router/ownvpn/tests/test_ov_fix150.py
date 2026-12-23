# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a13-150: the defects of the logic hunt (private/proof150/logic-hunt) and the late death verdict of the fault matrices.
The REAL daemon tick (py reference) runs in ov_world150; its decision calls are replayed on the Lua twin; the parts of the daemon itself run on
both twins (ov_driver_fix150.lua, ov_driver_judge130app.lua).
  M1  a carrier that passes nothing is judged dead by evidence (its own DNS goes through it, so no name can be asked) in ~11 s, not by the
      30-s timeout; a live tunnel never is: DNS dead, ping blocked, addresses blocked or stale, an idle LAN, a slow or a lossy line
  F5  the reserve's OpenVPN member is probed like every other one, so it can carry the LAN
  F12 a move inside the reserve obeys the held country; F14 a member that answers from abroad never stops the walk to the home server
  F10 a forced way home (failover off, a held country) is executed at once onto a server that does not answer; the main walk goes on
  F1 / F2 / F11 / F13  «hold the country» with «leave after N min»: the LAN on the reserve is judged by the reserve's own state and goes home
      only onto a server that answers there; the wait begins with the death of the reserve's home server, is not begun anew by every server
      change of the walk, and is not held for ever by an OpenVPN host waiting for its next round or by a refused account
  F3 / F4  while another provider carries the LAN no step of a walk waits for a handshake inside the tick
  F6  «both providers dead» (566) ends with its outage, a WAN outage too; F7 while it lasts the blocked servers of the reserve get their turn
  F8  a reserve server that no site confirms is left after 30 s also before a bridge, not only once the main provider is exhausted
  F9  the resting reserve is not put back onto a well pinged server its own walk has just found dead
  F15 the Lua twin judges an asynchronous attempt whose sites are being checked at the same second as the reference
  F17 «switch here» onto a reserve that answers from outside the held country never sends the LAN to and fro: it stays, the reserve goes to its
      server inside the country; F19 «switch here» onto the carrier takes back an older command that still waits
  F16 with the main provider dead the module DNS reaches no server: a reserve on a new server, or after a start with nothing remembered, had
      no address of any site, so never a «yes» and never the LAN. The last known address of any tunnel serves (verified HTTPS only); when
      none was ever learned and the LAN is dark, a verified HTTPS reply of BOTH known addresses is the «yes». Never: a captive page, a wrong
      certificate or body, a tunnel where only the ping answers"""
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
import ov_judge  # noqa: E402
import ov_lossd  # noqa: E402
import ov_main  # noqa: E402
import ov_provctl  # noqa: E402
import ov_stateful111 as sf  # noqa: E402
import ov_world150 as W  # noqa: E402
import test_ov_judge130 as J130  # noqa: E402
import test_ov_online137 as O137  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
SITES = [s[0] for s in ov_judge.SITES]
SITE_ADDR = {'203.0.113.%d' % i for i in range(1, 7)}
PING_ADDR = {'1.1.1.1', '9.9.9.9'}


def lua(op, cases):
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, 'in.jsonl')
        with open(f, 'w', encoding='utf-8') as h:
            h.write('\n'.join(json.dumps(c) for c in cases) + '\n')
        r = subprocess.run([LUA, str(HERE / 'ov_driver_fix150.lua'), str(LIBLUA), op, f], capture_output=True, text=True, encoding='utf-8',
                           timeout=300, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode:
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return [json.loads(x) for x in r.stdout.splitlines()]


def norm(x):
    """cjson: an empty table is {}, a missing value is gone"""
    if isinstance(x, dict):
        return {k: v for k, v in ((k, norm(v)) for k, v in x.items()) if v is not None and v != {}}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    return int(x) if isinstance(x, float) and x == int(x) else x


class Case(unittest.TestCase):
    maxDiff = None

    def sim(self, **kw):
        s = W.Sim(record=LUA is not None, **kw)
        self.addCleanup(s.end)
        self.sims = getattr(self, 'sims', []) + [s]
        return s

    def tearDown(self):
        for s in getattr(self, 'sims', []):
            self.assertEqual(s.probs, [])  # the kill switch, the kernel's state, one session of the reserve's account
            if LUA is not None and s.calls:
                for c, r in zip(s.calls, lua('replay', s.calls)):
                    self.assertNotIn('err', r, c['fn'])
                    self.assertEqual(norm(r['r']), norm(c['out']), c['fn'])


def deaths(s, tid='t1'):
    return sorted(x for k in ('OWN-PROBE-FAIL', 'OWN-HANDSHAKE-NO-TRAFFIC', 'OWN-TX-NO-RX') for x in s.said(k, tid=tid))


NO_NAME = '\n'.join('W %s dns' % h for h in SITES)
SILENT = NO_NAME + '\nA 1.1.1.1 28\nA 9.9.9.9 28'


class M1(Case):
    j7_py, j7_both = J130.Judge.j7_py, J130.Judge.j7_both

    def test_rule_and_parse(self):
        dead = {'sites': ov_judge.web_parse(SILENT), 'rx10': 0, 'quiet': 10, 'age': 9}
        self.assertEqual(dead['sites'], {'ok': 0, 'net': 0, 'asked': 6, 'dns': 6, 'addr': 2, 'addr_net': 2})
        mixed = ov_judge.web_parse(SILENT.replace('%s dns' % SITES[0], '%s 000' % SITES[0]))  # a name still remembered by the resolver
        texts = [SILENT, NO_NAME, SILENT.replace('9.9.9.9 28', '9.9.9.9 0'), SILENT.replace('9.9.9.9 28', '9.9.9.9 7'),
                 SILENT + '\nA 1.1.1.1 0', NO_NAME + '\nA 1.1.1.1 28']
        evs = [(dead, 'dead'), (dict(dead, sites=mixed), 'dead')]
        evs += [(dict(dead, **x), 'unknown') for x in (
            {'rx10': 1}, {'rx10': None}, {'quiet': 9}, {'quiet': None}, {'age': 11}, {'age': None}, {'wan': False},
            {'sites': dict(dead['sites'], ok=1)}, {'sites': dict(dead['sites'], dns=5)}, {'sites': None})]
        evs += [(dict(dead, sites=ov_judge.web_parse(t)), 'unknown') for t in texts[1:]]
        evs += [(dict(dead, ping=True), 'alive'), (dict(dead, rx10=2000), 'alive')]
        self.assertEqual([ov_judge.judge(e)['verdict'] for e, _w in evs], [w for _e, w in evs])
        if LUA is not None:
            addrs = [None, ['1.1.1.1', '9.9.9.9', '8.8.8.8'], ['1.1.1.1', '1.1.1.1'], ['x;y', '1.1.1.1']]
            r = lua('judge', [{'evs': [e for e, _w in evs], 'texts': texts, 'scripts': [a or [] for a in addrs]}])[0]
            js = [ov_judge.judge(e) for e, _w in evs]
            self.assertEqual(r['judged'], [[j['verdict'], j['why'], j['need_sites']] for j in js])
            self.assertEqual(r['parsed'], [ov_judge.web_parse(t) for t in texts])
            self.assertEqual(r['scripts'], [ov_judge.web_script('ovw1', 5358, addrs=a) for a in addrs])

    @unittest.skipUnless(os.name == 'posix', 'the shell of the check needs POSIX')
    def test_the_real_shell(self):
        script = ov_judge.web_script('ovw1', 5358, addrs=['1.1.1.1', '9.9.9.9'])
        with tempfile.TemporaryDirectory() as d:
            for name, text in (('dig', '#!/bin/sh\nexit 9\n'),
                               ('curl', "#!/bin/sh\ncase \"$*\" in *\"--interface if!ovw1 https://\"[19].*/) exit $RC ;; esac\nexit 99\n")):
                (Path(d) / name).write_text(text)
                (Path(d) / name).chmod(0o700)
            for rc, silent in ((28, 2), (0, 0), (52, 0), (7, 0)):
                out = subprocess.check_output(['sh', '-s'], input=script, text=True, timeout=20,
                                              env=dict(os.environ, PATH=d + os.pathsep + os.environ['PATH'], RC=str(rc)))
                self.assertEqual(ov_judge.web_parse(out), dict({'ok': 0, 'net': 0, 'asked': 6, 'dns': 6, 'addr': 2, 'addr_net': silent}, **({} if rc else {'addr_ok': 2})))

    def test_daemon_twins(self):
        """judge_tick of both daemons: the verdict needs 10 s without one received byte, counted since before the check began"""
        def steps(rx):
            out = [{'now': 0, 'rx': [900, 0], 'carriers': ['t1'], 'probes': {'t1': {'ok': True}}}]
            for t in range(1, 13):
                x = {'now': t, 'rx': [rx(t), 0], 'carriers': ['t1'], 'probes': {'t1': {'ok': False}}}
                if t in (5, 10):  # the first check began at 1, the next at 5
                    x['write'] = {'tid': 't1', 'text': SILENT}
                out.append(x)
            return out

        def dead_at(rows):
            return [i for i, r in enumerate(rows) if r['probes']['t1'][4] == 'dead']
        rows = self.j7_both(steps(lambda t: 1000))  # the last byte came at 1
        self.assertEqual(dead_at(rows), [11, 12])
        self.assertTrue(all(r['probes']['t1'][3] for r in rows[1:11]))  # waits for the sites until then
        self.assertEqual(rows[11]['said'], [C('OWN-WEB-CONFIRM-DEAD') + ' tunnel=t1 answered=0 asked=6 net=0 rx_ten=0 addresses=2'])
        self.assertEqual(dead_at(self.j7_both(steps(lambda t: 1000 if t < 7 else 1032))), [])  # one keepalive is no silence

    def test_dead_carrier(self):
        """149: verdict 40 s, bridge 71 s in this world (the router: 33-38 s and 48-55 s)"""
        s = self.sim(q=0)
        s.kill('w', 'v1')
        self.assertLessEqual(s.tick(60, until=lambda: s.on() == 'p1') or 99, 25)
        self.assertLessEqual(deaths(s)[0], 12)
        self.assertEqual(len(s.said('OWN-PROVIDER-BRIDGE')), 1)

    def test_a_live_tunnel_is_never_judged_dead(self):
        def noping(w, s):
            w.noping |= set(s.hosts.values())
        cases = {
            'ping blocked': noping,
            'dns dead': lambda w, s: setattr(w, 'nodns', True),
            'ping blocked, dns dead': lambda w, s: (noping(w, s), setattr(w, 'nodns', True)),
            'and the remembered addresses stale': lambda w, s: (noping(w, s), setattr(w, 'nodns', True), w.blocked.update(SITE_ADDR)),
            'and the known addresses blocked': lambda w, s: (noping(w, s), setattr(w, 'nodns', True), w.blocked.update(PING_ADDR)),
            'all of it, but the LAN works': lambda w, s: (noping(w, s), setattr(w, 'nodns', True), w.blocked.update(PING_ADDR | SITE_ADDR),
                                                         setattr(w, 'lan_bytes', 200)),
            'slow: every reply after the time limits': lambda w, s: setattr(w, 'slow', True),
            'half of the packets lost both ways': lambda w, s: setattr(w, 'loss', 0.5),
            'a WAN outage of 25 s': lambda w, s: (setattr(w, 'wan', False), w.events.append((w.t + 25, lambda: setattr(w, 'wan', True)))),
        }
        for name, change in cases.items():
            with self.subTest(name):
                s = self.sim(q=0)
                s.w.lan_bytes = 0  # nobody in the LAN asks anything
                change(s.w, s)
                s.tick(45)
                self.assertEqual((s.said('OWN-WEB-CONFIRM-DEAD', tid='t1'), deaths(s)), ([], []))
                self.assertEqual(s.on(), 'w1')


def no_wg_reserve(m):
    m['servers'] = [x for x in m['servers'] if x['provider'] == 'nordvpn']
    m['tunnels'] = [x for x in m['tunnels'] if x['id'] == 't1']
    m['channels'][0].pop('reserve', None)


def conf_of(case, model, **settings):
    d = tempfile.mkdtemp(prefix='fix150-')
    case.addCleanup(shutil.rmtree, d, True)
    for x in ('conf', 'ram'):
        os.makedirs(os.path.join(d, x))
    for n, v in (('model', model), ('settings', settings)):
        with open(os.path.join(d, 'conf', n + '.json'), 'w') as f:
            json.dump(v, f)
    return {'conf': d + '/conf', 'ram': d + '/ram', 'model': model}


DE = {'on': True, 'country': 'de', 'leave': False}


class F5(Case):
    def test_lua_daemon(self):
        if LUA is None:
            self.skipTest('no Lua 5.1')
        m = sf.model_two(2, 1, 1, 1)
        no_wg_reserve(m)
        case = conf_of(self, m)
        W.ov_exec.write_json(case['ram'] + '/ctl.json', {'gen': 5, 'prov': {'on': 'primary', 'up': ['v2'], 'rst': {'gen': 7}}}, sync=False)
        self.assertEqual(lua('order', [case]), [{'t1': [False, 5], 'v1': [True, 5], 'v2': [True, 7]}])  # each tier its own generation (F4)

    def test_openvpn_only_reserve(self):
        """149: dark for ever (the member's probe never reached the controller)"""
        s = self.sim(model_fix=no_wg_reserve)
        s.kill('w', 'v1')
        self.assertLessEqual(s.tick(120, until=lambda: s.on() == 'v2h1') or 999, 30)

    def test_the_reserve_walk_ends_on_its_openvpn(self):
        """149: it logged in, was thrown away in the same tick, «all dead», the same again every 300 s"""
        s = self.sim()
        s.kill('w', 'v1', 'p')
        self.assertIsNotNone(s.tick(400, until=lambda: s.on() == 'v2h1'))
        self.assertEqual(s.said('OWN-PROVIDER-ALL-DEAD'), [])

    def test_f12_f14_held_country(self):
        s = self.sim(r=1, settings={'test': 'on'}, hold=DE, countries={'p1': 'de', 'v2': 'us'})
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(60, until=lambda: s.on() == 'p1'))
        s.kill('p1')
        n = len(s.w.lines)
        self.assertIsNone(s.tick(200, until=lambda: s.on() == 'v2h1'))  # F12: v2 answers from abroad, the LAN stays on the kill switch
        self.assertTrue([x for x in s.w.lines[n:] if 'LOGIN v2' in str(x)])
        s.up('p1')
        self.assertIsNotNone(s.tick(200, until=lambda: s.on() == 'p1'))  # F14: its home server is tried again


class F10(Case):
    def on_reserve(self, **kw):
        s = self.sim(q=0, **kw)
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(60, until=lambda: s.on() == 'p1'))
        s.tick(10)
        s.w.stall = 0
        return s

    def after(self, s):
        """the owner's command is executed at once and never holds the tick; the main walk finds the server that is alive again"""
        n = len(s.w.lines)
        self.assertLessEqual(s.tick(10, until=lambda: s.w.route() == 'ovw1') or 99, 3)
        s.tick(30)
        self.assertEqual((s.w.route(), s.on() in ('w1', 'w2', 'w3')), ('ovw1', True))
        self.assertLessEqual(sum('phase=ROLLED-BACK' in str(x) and 'tier=primary' in str(x) for x in s.w.lines[n:]), 0)
        s.up('w')
        self.assertIsNotNone(s.tick(60, until=s.lan))

    def test_failover_off(self):
        """149: the move home was rolled back every 11 s for ever, the main walk stood still"""
        s = self.on_reserve()
        s.app.settings['provider_failover'] = 0
        self.after(s)

    def test_hold_the_country(self):
        s = self.on_reserve(settings={'test': 'on'})
        m = s.saved()
        m['channels'][0]['hold'] = DE
        W.ov_exec.write_json(s.conf + '/model.json', m, sync=False)
        self.after(s)

    def test_daemon_twins(self):
        m = sf.model_two(2, 1, 1, 0)
        back = {'do': 'tier', 'channel': 'c1', 'tunnel': 't1', 'tier': 'primary', 'code': C('OWN-PROVIDER-RETURN'), 'why': 'hold'}
        case = dict(conf_of(self, m), acts=[back, dict(back, forced=True)])
        got = []
        app = ov_main.App(case['conf'], case['ram'], out=lambda _l: None)
        app.save_model, app.want, app.say = (lambda _m: None), (lambda _m: {}), (lambda *_a: None)
        app.converge = lambda *_a, async_devs=None, **_k: got.append(async_devs) or {'phase': 'COMMITTED'}
        for a in case['acts']:
            app.prov_move(m, a, {}, 1000, {})
        self.assertEqual(got, [['ovw2'], ['ovw2', 'ovw1']])
        if LUA is not None:
            self.assertEqual(lua('move', [case]), [got])


class F3(Case):
    def test_the_main_walk_behind_a_bridge_never_waits(self):
        """149: 10 s of the tick per silent server while the reserve carried as a bridge or by the owner's choice"""
        s = self.sim(n=5, r=3, q=0)
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(120, until=lambda: s.on() == 'p1'))
        s.w.stall = 0
        s.tick(40)
        self.assertEqual(s.w.stall, 0)
        self.assertGreaterEqual(len(s.said('OWN-SERVER-CHANGE', tid='t1')), 3)  # the walk goes on
        s.kill('p1')
        s.tick(20)
        self.assertEqual((s.on() in ('p2', 'p3'), s.d0), (True, None))

    def test_f4_the_reserve_at_rest_never_waits(self):
        s = self.sim(q=0, r=3)
        s.kill('p1', 'p2')
        self.assertIsNotNone(s.tick(120, until=lambda: s.w.passes('ovw2')))
        s.tick(60)  # the answer counts for the step: p3 stays, never blocked (each tier has its own generation)
        self.assertEqual((s.w.stall, s.on(), s.w.host_of('ovw2')), (0, 'w1', s.hosts['p3']))
        self.assertNotIn('p3', s.st()['prov']['rst'].get('blocked') or {})


class F6(Case):
    def test_f6_all_dead_ends_with_a_wan_outage(self):
        """149: «both providers dead» outlived the outage; a later one handed the LAN to GL although the reserve was never tried"""
        calls = []
        # after a power cut inside the outage: 566 from flash, no `dark`; the main carrier answers
        m = sf.model_two(2, 1, 2, 0)
        args = [m, {'prov': {'on': 'primary', 'said': 50, 'said566': 50, 'ep': 50}}, {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True}}, 200, {}, True, {}]
        out = json.loads(json.dumps(ov_provctl.decide_providers(*json.loads(json.dumps(args)))))
        self.assertNotIn('said566', out[1]['prov'])
        calls.append({'fn': 'ov_provctl.decide_providers', 'args': args, 'out': out})
        for on, act in (('primary', 't1'), ('reserve', 't3')):
            m = sf.model_two(2, 1, 2, 0)
            m['channels'][0]['active'] = act
            st = {'wan': 'down', 'prov': {'on': on, 'mode': 'full', 'since': 10, 'said': 50, 'said566': 50, 'ep': 50, 'pa': 't1'}}
            if on == 'primary':
                st['prov']['dark'] = 40
            args = [m, st, {k: {'ok': False} for k in ('t1', 'v1', 't3')}, 200, {'all_dead': 'gl'}, True, {}]
            out = json.loads(json.dumps(ov_provctl.decide_providers(*json.loads(json.dumps(args)))))
            self.assertNotIn('said566', out[1]['prov'])
            calls.append({'fn': 'ov_provctl.decide_providers', 'args': args, 'out': out})
        if LUA is not None:
            for c, r in zip(calls, lua('replay', calls)):
                self.assertEqual(norm(r['r']), norm(c['out']))

    def test_f7_blocked_servers_of_the_reserve_get_their_turn(self):
        """149: 1299 s after a server of the reserve was alive again (its block of 30 min)"""
        s = self.sim(q=0)
        s.kill('w', 'v1', 'p')
        s.tick(400)
        self.assertEqual(len(s.said('OWN-PROVIDER-ALL-DEAD')), 1)
        s.up('p1' if s.w.host_of('ovw2') == s.hosts['p2'] else 'p2')  # not the one the reserve stands on
        self.assertIsNotNone(s.tick(330, until=s.lan))

    def test_f8_an_unconfirmed_reserve_moves_on_before_a_bridge(self):
        """149: the kept reserve server answers the ping but opens 1 site of 6: 156 s with 2 OpenVPN hosts, 896 s with 8"""
        s = self.sim(m=8, q=0)
        s.w.partial |= s.ids('p1')
        s.kill('w', 'v1')
        self.assertLessEqual(s.tick(120, until=lambda: s.on() == 'p2') or 999, 70)
        self.assertEqual(s.said('OWN-PROVIDER-EXHAUSTED'), [])


class F15(Case):
    def test_one_deferral_per_attempt(self):
        """149: the same attempt was judged after 31 s on the router (Lua) and after 41 s by the reference: pending_wait + WAIT_MAX is right"""
        m = sf.model_two(3, 0, 1, 0)
        m['openvpn'], m['channels'][0]['members'] = [], ['t1']
        m['channels'][0].pop('reserve', None)
        cfg = {'bridge': 'on', 'fails_needed': 2, 'pending_wait': 11, 'test': 'off'}
        st = {'fails': {'t1': 2}, 'walk_ep': {'t1': 90}, 'pending': {'t1': ['server', 'w1', 100, 0, 0]}}
        calls, at = [], None
        for now in range(101, 150):
            args = [m, st, {'t1': {'ok': False, 'rtt': None, 'wait_sites': True, 'hs_age': 3}}, now, cfg, True, {}]
            args = json.loads(json.dumps(args))
            act, st = ov_ctl.decide(*json.loads(json.dumps(args)))
            calls.append({'fn': 'ov_ctl.decide', 'args': args, 'out': json.loads(json.dumps([act, st]))})
            if act.get('resolved'):
                at = now - 100
                break
        self.assertEqual(at, 11 + ov_judge.WAIT_MAX)
        if LUA is not None:
            for c, r in zip(calls, lua('replay', calls)):
                self.assertEqual(norm(r['r']), norm(c['out']), c['args'][3])


class F9(Case):
    LOSS = {'p1': [40, 60], 'p2': [0, 20]}

    def test_the_resting_reserve_does_not_flap(self):
        """149: the measurement put it back onto the best pinged server, which shakes no hands, every 10 s: usable half of the time"""
        s = self.sim(q=0)
        facts = ov_lossd.facts
        self.addCleanup(setattr, ov_lossd, 'facts', facts)
        ov_lossd.facts = lambda app, model, st, now: dict(st, loss=self.LOSS)
        s.kill('p2')
        s.tick(60)
        up = [bool(s.tick(1) or s.w.passes('ovw2')) for _ in range(200)]
        self.assertEqual(up.count(False), 0)

    def test_daemon_twins(self):
        m = sf.model_two(2, 1, 2, 0)
        rst = [{}, {'failed_at': {'t3': {'p2': 995}}}, {'blocked': {'p2': 2800}}, {'failed_at': {'t3': {'p1': 995}}}]
        sts = [{'loss': self.LOSS, 'prov': {'on': 'primary', 'rst': r}} for r in rst]
        case = dict(conf_of(self, m), sts=sts)
        app = ov_main.App(case['conf'], case['ram'], out=lambda _l: None)
        got = [next(t['active'] for t in app.prov_attach(m, m, s)[0]['tunnels'] if t['id'] == 't3') for s in sts]
        self.assertEqual(got, ['p2', 'p1', 'p1', 'p2'])
        if LUA is not None:
            self.assertEqual(lua('attach', [case]), [got])


def leave(after=1):
    return {'on': True, 'country': 'de', 'leave': True, 'after': after}


class Hold(Case):
    def test_f13_the_leave_comes_with_many_hosts(self):
        """149: with three OpenVPN hosts or more one of them always waited for the login gap - dark for ever"""
        s = self.sim(m=3, q=0, settings={'test': 'on'}, hold=leave(), countries={'p1': 'us', 'p2': 'us'})
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(400, until=lambda: s.on() in ('p1', 'p2')))
        ex, left = s.said('OWN-PROVIDER-EXHAUSTED')[0], s.said('OWN-HOLD-LEFT')
        self.assertEqual(len(left), 1)
        self.assertLessEqual(abs(left[0] - ex - 60), 3)

    def test_f13_rule(self):
        m = sf.model_two(1, 2, 1, 0)
        m['channels'][0]['hold'] = leave()
        st = {'fails': {'t1': 9, 'v1': 9}, 'failed_at': {'t1': {'w1': 90}}, 'walk_ep': {'t1': 80, 'v1': 80}}
        pace, refused = [C('OWN-OVPN-LOGIN-GAP'), 200], [C('OWN-OVPN-AUTH-ACCOUNT'), 9000]
        calls = []
        for facts, waits in (({'ovpn_wait': {'v1': pace}, 'ovpn_untried': {'v1': True}}, False), ({'ovpn_wait': {'v1': pace}}, False),
                             ({'ovpn_next': {'v1': True}}, False), ({'ovpn_wait': {'v1': pace}, 'ovpn_untried': {'v1': False}}, True),
                             ({'ovpn_next': {'v1': True}, 'ovpn_untried': {'v1': False}}, True),
                             ({'ovpn_wait': {'v1': refused}, 'ovpn_untried': {'v1': True}}, True), ({}, True)):
            args = [m, st, 100, None, {}, {}, facts]
            out = json.loads(json.dumps(ov_ctl.hold_track(*json.loads(json.dumps(args)))))
            self.assertEqual('hold' in out, waits, facts)
            calls.append({'fn': 'ov_ctl.hold_track', 'args': args, 'out': out})
        if LUA is not None:
            for c, r in zip(calls, lua('replay', calls)):
                self.assertEqual(norm(r['r']), norm(c['out']))

    def test_f11_servers_without_data(self):
        """149: each server change of the walk read as «answers at home again», the wait began anew, dark for ever"""
        s = self.sim(m=1, q=0, hold=leave(2), countries={'p1': 'us', 'p2': 'us'})
        s.w.hole |= s.ids('w')
        s.kill('v1')
        self.assertIsNotNone(s.tick(300, until=lambda: s.on() in ('p1', 'p2')))
        self.assertEqual((s.said('OWN-HOLD-BACK'), len(s.said('OWN-HOLD-WAIT')), len(s.said('OWN-HOLD-LEFT'))), ([], 1, 1))

    def test_f2_the_reserve_dies_at_home(self):
        """149: the death of the reserve's home server was never seen by the wait - dark for ever"""
        s = self.sim(m=1, q=0, settings={'test': 'on'}, hold=leave(), countries={'p1': 'de', 'p2': 'us'})
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(60, until=lambda: s.on() == 'p1'))
        s.tick(10)
        s.kill('p1')
        self.assertIsNotNone(s.tick(250, until=lambda: s.on() == 'p2'))
        self.assertEqual(len(s.said('OWN-HOLD-LEFT')), 1)

    def test_f1_stays_abroad_until_home_answers(self):
        """149: every return_after s the leave ended by the clock and the LAN went back onto the dead main server for the whole wait"""
        s = self.sim(m=1, q=0, settings={'test': 'on', 'return_after': 120}, hold=leave(), countries={'p1': 'us', 'p2': 'de'})
        s.kill('w', 'v1', 'p2')  # p2: the reserve's own server at home, dead too - «untried» read as «home is alive»
        self.assertIsNotNone(s.tick(300, until=lambda: s.on() == 'p1'))
        n = len(s.dark)
        s.tick(400)
        self.assertEqual((s.on(), len(s.dark), s.d0, s.said('OWN-PROVIDER-RETURN')), ('p1', n, None, []))
        s.up('w')
        self.assertIsNotNone(s.tick(300, until=lambda: s.on() in ('w1', 'w2', 'w3')))
        s.tick(5)
        self.assertEqual((len(s.dark), s.d0), (n, None))  # home without a gap
        self.assertEqual(len(s.said('OWN-HOLD-BACK')), 1)


class F16(Case):
    def test_a_new_server_of_the_reserve(self):
        """149: dark for ever"""
        s = self.sim(q=0)
        s.kill('w', 'v1', 'p1')
        self.assertLessEqual(s.tick(60, until=lambda: s.on() == 'p2') or 999, 30)

    def test_after_a_long_outage_of_both(self):
        s = self.sim(q=0, r=1)
        s.kill('w', 'v1', 'p')
        s.tick(500)  # past the lifetime of every address (300 + 120 s)
        s.up('p')
        self.assertLessEqual(s.tick(60, until=lambda: s.on() == 'p1') or 999, 30)

    def test_the_old_addresses_are_no_use(self):
        """Codex r1 A1: the sites moved during a long outage - one old address kept the reserve out until the main provider came back"""
        s = self.sim(q=0, r=1)
        s.kill('w', 'v1', 'p')
        s.tick(500)
        s.w.blocked |= SITE_ADDR
        s.up('p')
        self.assertLessEqual(s.tick(60, until=lambda: s.on() == 'p1') or 999, 30)

    def test_start_with_the_main_provider_dead(self):
        """nothing was ever learned: both known addresses, verified (149: dark for ever)"""
        s = self.sim(q=0, r=1, warm=0, dead=('w', 'v1'))
        self.assertLessEqual(s.tick(90, until=lambda: s.on() == 'p1') or 999, 40)

    def test_never_a_false_yes(self):
        for boot in (False, True):
            for name in ('captive', 'partial', 'only the ping', 'one known address only'):
                with self.subTest(name, boot=boot):
                    kw = dict(warm=0, dead=('w', 'v1')) if boot else {}
                    s = self.sim(q=0, r=1, **kw)
                    if name == 'captive':
                        s.w.captive |= s.ids('p')
                    elif name == 'partial':
                        s.w.partial |= s.ids('p')
                        s.w.blocked |= PING_ADDR
                    elif name == 'only the ping':
                        s.w.blocked |= PING_ADDR | SITE_ADDR
                    else:
                        s.w.blocked |= {'9.9.9.9'} | SITE_ADDR
                    if not boot:
                        s.tick(130)  # its last «yes» of the good times is over (online_fresh)
                        s.kill('w', 'v1')
                    self.assertIsNone(s.tick(90, until=lambda: s.on() is not None and s.on()[0] == 'p'))

    def test_the_rule(self):
        no = [t.replace('28', '0') for t in (NO_NAME, SILENT.replace('9.9.9.9 28', '9.9.9.9 60'), SILENT.replace('A 9.9.9.9 28', ''),
                                            SILENT + '\nN ' + SITES[0], SILENT.replace('%s dns' % SITES[0], '%s 000' % SITES[0]))]
        texts = [SILENT.replace('28', '0')] + no + [SILENT]
        self.assertEqual([ov_judge.addr_proven(t) for t in texts], [True] + [False] * 6)
        entry = {'key': 'k', 'hosts': {SITES[0]: ('8.8.8.8', 100, 50)}}
        some = [SILENT.replace('28', '0').replace('%s dns' % x, '%s %s' % (x, w)) for x, w in ((SITES[0], '200'), (SITES[1], '204'), (SITES[0], 'body'))]
        self.assertEqual([ov_judge.addr_proven(t) for t in some], [True, True, False])
        texts += some
        last = {SITES[0]: ('9.9.9.9', 0, 10), SITES[1]: ('1.0.0.1', 100, 50)}
        self.assertEqual([ov_judge.dns_fresh(x, t) for x, t in ((last, 5), (last, 120), (last, 150), (None, 1))], [1, 1, 0, 0])
        args = [(last, entry, k, t) for k, t in (('k', 120), ('k', 200), ('x', 120))] + [(None, None, 'k', 1)]
        self.assertEqual([ov_judge.dns_known(*a) for a in args],
                         [{SITES[0]: '8.8.8.8', SITES[1]: '1.0.0.1'}] + [{SITES[0]: '9.9.9.9', SITES[1]: '1.0.0.1'}] * 2 + [{}])
        if LUA is not None:
            r = lua('replay', [{'fn': 'ov_judge.addr_proven', 'args': [t]} for t in texts]
                    + [{'fn': 'ov_judge.dns_known', 'args': list(a)} for a in args])
            self.assertEqual([x['r'] for x in r], [ov_judge.addr_proven(t) for t in texts] + [ov_judge.dns_known(*a) for a in args])

    def test_daemon_twins(self):
        """online_tick of both daemons: the known addresses are asked and count only for the reserve, only with the LAN dark"""
        model = dict(O137.MODEL, channels=[{'id': 'c1', 'role': 'pair', 'active': 't1', 'members': ['t1'], 'reserve': {'members': ['t2']}}])
        proven = SILENT.replace('28', '0')
        for fails, member, want in ((5, 't2', 1.0), (0, 't2', False), (5, 'tx', False)):
            model['channels'][0]['reserve']['members'] = [member]
            steps = [O137.step(t, model=model, st={'fails': {'t1': fails}}, probes={'t1': {'ok': False}, 't2': {'ok': True}},
                               write=[{'tid': 't2', 'text': proven}] if t == 1 else []) for t in (0, 1)]
            with self.subTest(fails=fails, member=member):
                rows = O137.Daemon.both(self, steps)[0]
                self.assertEqual(rows[1]['probes']['t2'][1], want)

    def test_no_request_leaves_the_tunnel(self):
        s = ov_judge.web_script('ovw5', 5358, cached={h: '203.0.113.9' for h in SITES}, addrs=['1.1.1.1', '9.9.9.9'])
        self.assertEqual((s.count('curl '), s.count("--interface 'if!ovw5'"), s.count('--noproxy')), (8, 8, 8))
        self.assertEqual((s.count('dig '), s.count('@127.0.0.1 -p 5358')), (6, 6))
        self.assertFalse('-k ' in s or '--insecure' in s)

    @unittest.skipUnless(os.name == 'posix', 'the shell of the check needs POSIX')
    def test_a_stale_address_with_another_page(self):
        script = ov_judge.web_script('ovw1', 5358, cached={h: '203.0.113.9' for h in SITES})
        with tempfile.TemporaryDirectory() as d:
            for name, text in (('dig', '#!/bin/sh\nexit 9\n'), ('curl', "#!/bin/sh\nprintf 'Welcome\\n200'\nexit $RC\n")):
                (Path(d) / name).write_text(text)
                (Path(d) / name).chmod(0o700)
            for rc in (0, 60):
                out = subprocess.check_output(['sh', '-s'], input=script, text=True, timeout=20,
                                              env=dict(os.environ, PATH=d + os.pathsep + os.environ['PATH'], RC=str(rc)))
                self.assertEqual(ov_judge.web_parse(out), {'ok': 0, 'net': 0, 'asked': 6, 'dns': 6})


class F17(Case):
    def switch(self, s, tid='t3'):
        s.app.cmd_switch('c1', tid)

    def moves(self, s, n):
        on = [s.on()]
        for _ in range(n):
            s.tick(1)
            if s.on() != on[-1]:
                on.append(s.on())
        return on

    def test_switch_here_abroad_while_the_country_is_held(self):
        """149: the command took the LAN to the reserve abroad, the held country sent it back in the next tick: 89 moves in 90 s"""
        s = self.sim(q=0, hold=DE)
        self.switch(s)
        self.assertEqual(self.moves(s, 60), ['w1'])
        self.assertEqual(len(s.said('OWN-PROVIDER-RESERVE-HOLD')), 1)  # said once
        m = s.saved()
        m['channels'][0].pop('hold')
        W.ov_exec.write_json(s.conf + '/model.json', m, sync=False)
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))  # the hold is over: the command that waited is executed

    def test_the_reserve_goes_to_its_home_server_for_the_command(self):
        s = self.sim(q=0, hold=DE, countries={'p2': 'de'})
        self.switch(s)
        self.assertEqual(self.moves(s, 60), ['w1', 'p2'])
        self.assertEqual(s.dark, [])

    def test_the_hold_switched_on_later(self):
        s = self.sim(q=0)
        self.switch(s)
        self.assertEqual(self.moves(s, 30)[-1], 'p1')
        m = s.saved()
        m['channels'][0]['hold'] = DE
        W.ov_exec.write_json(s.conf + '/model.json', m, sync=False)
        self.assertEqual(self.moves(s, 60), ['p1', 'w1'])


class F19(Case):
    def test_the_carrier_takes_back_a_command_that_waits(self):
        """149: «switch here» onto a dead reserve, then onto the main tunnel that carries: the LAN still left it as soon as the reserve answered"""
        s = self.sim(q=0, dead=('p',))
        s.app.cmd_switch('c1', 't3')
        s.tick(20)
        s.app.cmd_switch('c1', 't1')
        s.up('p')
        s.tick(400)
        self.assertEqual((s.on(), s.said('OWN-PROVIDER-FAILOVER')[1:]), ('w1', []))
        self.assertTrue(s.w.passes('ovw2'))

    def test_twins(self):
        m = sf.model_two(2, 1, 1, 0)
        steps = [['c1', 't1'], ['c1', 't3'], ['c1', 't1'], ['c1', 'xx']]
        case = dict(conf_of(self, m), steps=steps)
        W.ov_exec.write_json(case['conf'] + '/mode.json', {'mode': 'on'}, sync=False)
        app = ov_main.App(case['conf'], case['ram'], out=lambda _l: None)
        got = []
        for cid, tid in steps:
            W.ov_exec.write_json(case['ram'] + '/owner-walk.json', {'tunnel': 'v1'}, sync=False)
            code = app.cmd_switch(cid, tid)
            got.append([code, (W.ov_exec.read_json(case['conf'] + '/manual.json') or {}).get('c1') or '-',
                        os.path.exists(case['ram'] + '/owner-walk.json')])
        self.assertEqual(got, [[C('OWN-PLAN-NOOP'), '-', False], [C('OWN-PROVIDER-FAILOVER'), 't3', False], [C('OWN-PLAN-NOOP'), '-', False],
                               [C('OWN-NOT-MEMBER'), '-', True]])
        if LUA is not None:
            try:
                os.remove(case['conf'] + '/manual.json')
            except OSError:
                pass
            self.assertEqual(lua('switch', [case]), [got])


class Round1(Case):
    """the findings of the first review of 150 (private/proof150/codex/r1.json)"""
    def test_a2_all_dead_after_a_move_by_hand(self):
        """no outage was ever said: 566 never came, the blocked servers of the reserve did not get their turn"""
        s = self.sim(q=0)
        s.app.cmd_switch('c1', 't3')
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))
        s.kill('w', 'v1', 'p')
        s.tick(400)
        self.assertEqual(len(s.said('OWN-PROVIDER-ALL-DEAD')), 1)
        s.up('p1' if s.w.host_of('ovw2') == s.hosts['p2'] else 'p2')
        self.assertIsNotNone(s.tick(330, until=s.lan))

    def test_a3_the_memory_of_the_reserve_ends(self):
        s = self.sim(q=0)
        st = s.st()
        st['prov']['rst'].update(failed_at={'t3': {'p2': s.w.t - 99999}}, blocked={'p2': s.w.t - 5})
        W.ov_exec.write_json(s.ram + '/ctl.json', st, sync=False)
        s.tick(1)
        rst = s.st()['prov']['rst']
        self.assertEqual((rst.get('failed_at') or {}, rst.get('blocked') or {}), ({}, {}))

    def test_a4_a_newer_command_that_waits_too(self):
        s = self.sim(q=0, dead=('p',))
        s.app.cmd_switch('c1', 't3')
        s.tick(5)
        self.assertEqual(s.app.cmd_switch('c1', 'v1'), C('OWN-OWNER-WALK'))
        s.up('p')
        s.tick(60)
        self.assertEqual((s.on(), [x for x in s.w.lines[s.n0:] if 'tier=reserve' in str(x) and 'why=owner' in str(x)]), ('v1h1', []))

    def test_r2_a1_back_from_the_reserve_by_hand(self):
        """second round: the older choice of the reserve took the LAN back every few seconds"""
        s = self.sim(q=0)
        s.app.cmd_switch('c1', 't3')
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))
        self.assertEqual(s.app.cmd_switch('c1', 'v1'), C('OWN-OWNER-WALK'))
        self.assertIsNotNone(s.tick(20, until=lambda: s.on() == 'v1h1'))
        for _ in range(60):
            s.tick(1)
            self.assertEqual(s.on(), 'v1h1')
        self.assertEqual(W.ov_exec.read_json(s.conf + '/manual.json'), {'c1': 'v1'})

    def test_r2_a2_the_reserve_is_switched_off(self):
        s = self.sim(q=0, settings={'provider_failover': 0})
        self.assertEqual(s.app.cmd_switch('c1', 't3'), C('OWN-PROVIDER-FAILOVER-OFF'))
        s.app.settings['provider_failover'] = 1
        s.tick(20)
        self.assertEqual(s.on(), 'w1')
        s.app.cmd_switch('c1', 't3')
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))
        s.app.settings['provider_failover'] = 0
        s.tick(10)
        s.app.settings['provider_failover'] = 1
        s.tick(20)
        self.assertEqual(s.on(), 'w1')  # never back by the old command

    def test_the_main_walk_moves_behind_the_reserve(self):
        """found by the random commands: the main tier's own switch while the reserve carries has no all_dead (the Python daemon stopped there)"""
        s = self.sim(q=0)
        s.app.cmd_switch('c1', 't3')
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))
        for x in ('w', 'v1'):
            s.kill(x)
            s.tick(60)
            s.up(x)
            s.tick(60)
        self.assertEqual((s.on(), s.dark), ('p1', []))

    def test_b1_the_swapped_openvpn_of_the_reserve_gives_way(self):
        s = self.sim()
        s.kill('w', 'v1', 'p')
        self.assertIsNotNone(s.tick(400, until=lambda: s.on() == 'v2h1'))
        s.up('w', 'v1')
        self.assertIsNotNone(s.tick(900, until=lambda: s.on() in ('w1', 'w2', 'w3', 'v1h1', 'v1h2')))
        s.up('p')
        s.w.partial |= s.ids('v2')
        s.tick(400)  # past the return flap and its last «yes»
        self.assertEqual(s.st()['prov'].get('up'), ['v2'])
        s.kill('w', 'v1')
        self.assertLessEqual(s.tick(300, until=lambda: s.on() in ('p1', 'p2')) or 999, 90)


class Round2(Case):
    """the findings of the independent review (private/proof150/review2/REPORT.md)"""
    HOME = ('w1', 'w2', 'w3', 'v1h1', 'v1h2')

    def test_r2_2_a_reserve_that_rests_abroad(self):
        """dark 176 s with 2 OpenVPN hosts of the main provider, 896 s with 8"""
        s = self.sim(m=8, q=0, hold=DE, countries={'p2': 'de'})
        s.kill('w', 'v1')
        self.assertLessEqual(s.tick(120, until=lambda: s.on() == 'p2') or 999, 45)

    def test_r2_3_one_click_is_one_command(self):
        """the reserve answers 40 s and is silent 40 s: 30 moves and 150 s of a dark LAN in 20 min beside a healthy main provider"""
        s = self.sim(q=0)
        s.app.cmd_switch('c1', 't3')
        for _ in range(4):
            s.tick(40)
            s.kill('p')
            s.tick(40)
            s.up('p')
        self.assertEqual((len(s.dark), s.on() in self.HOME), (1, True))
        self.assertEqual(W.ov_exec.read_json(s.conf + '/manual.json'), {})

    def test_r2_5_the_chosen_server_is_not_replaced_by_the_measurement(self):
        facts = ov_lossd.facts
        self.addCleanup(setattr, ov_lossd, 'facts', facts)
        ov_lossd.facts = lambda app, model, st, now: dict(st, loss={'p1': [0, 20], 'p2': [40, 30]})
        s = self.sim(q=0)
        m = s.saved()
        t = next(x for x in m['tunnels'] if x['id'] == 't3')
        t['active'] = 'p2'
        W.ov_exec.write_json(s.conf + '/model.json', m, sync=False)
        s.app.cmd_switch('c1', 't3')
        s.tick(30)
        self.assertEqual(s.on(), 'p2')

    def test_r2_6_a_click_on_the_carrier_holds(self):
        s = self.sim(q=0)
        s.kill('w', 'v1')
        self.assertIsNotNone(s.tick(60, until=lambda: s.on() == 'p1'))
        s.app.cmd_switch('c1', 't3')
        s.tick(5)
        s.up('w', 'v1')
        for _ in range(300):
            s.tick(1)
            self.assertEqual(s.on(), 'p1')

    def test_r2_8_back_to_the_wireguard_of_the_reserve(self):
        s = self.sim()
        s.kill('w', 'v1', 'p')
        self.assertIsNotNone(s.tick(400, until=lambda: s.on() == 'v2h1'))
        s.up('')
        self.assertIsNotNone(s.tick(900, until=lambda: s.on() in self.HOME))
        s.tick(60)
        s.app.cmd_switch('c1', 't3')
        self.assertLessEqual(s.tick(120, until=lambda: s.on() in ('p1', 'p2')) or 999, 60)


class Round3(Case):
    """the third review round (private/proof150/codex/r3.json): a reserve with OpenVPN too, the preferred reserve"""
    def test_a1_the_wireguard_of_the_reserve_while_its_openvpn_carries(self):
        s = self.sim()
        s.kill('w', 'v1', 'p')
        self.assertIsNotNone(s.tick(400, until=lambda: s.on() == 'v2h1'))
        s.up('p')
        s.app.cmd_switch('c1', 't3')
        s.tick(5)
        s.up('w', 'v1')
        self.assertIsNotNone(s.tick(900, until=lambda: s.on() in ('p1', 'p2')))  # the way home does not forget the command

    def test_a2_the_owner_keeps_the_openvpn_of_the_reserve(self):
        """reserve_keep 1: nothing was swapped, the command onto the WireGuard member waited for ever"""
        m = sf.model_two(2, 1, 2, 1)
        for up, man, want in ((['v2'], {'c1': 't3'}, ['t3']), (['v2'], {}, None), (['t3'], {'c1': 't3'}, None)):
            args = [m, {'prov': {'on': 'primary', 'up': up}}, {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True}, up[0]: {'ok': up == ['v2']}}, 200, {}, True,
                    {'manual': man}]
            out = json.loads(json.dumps(ov_provctl.decide_providers(*json.loads(json.dumps(args)))))
            self.assertEqual((out[0].get('up') if out[0].get('why') == 'keep-back' else None, out[1]['prov']['up']), (want, want or up))
            if LUA is not None:
                self.assertEqual(norm(lua('replay', [{'fn': 'ov_provctl.decide_providers', 'args': args}])[0]['r']), norm(out))

    def test_a3_the_preferred_reserve_respects_the_owner(self):
        m = sf.model_two(2, 1, 1, 0)
        m['channels'][0]['reserve']['prefer'] = True
        for prov, key in (({'on': 'reserve', 'since': 150}, 'pref_hold'), ({'on': 'reserve', 'since': 199, 'try_to': 't3'}, 'pref_back')):
            args = [m, {'prov': prov}, {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True}, 't3': {'ok': True}}, 200, {}, True, {}]
            out = json.loads(json.dumps(ov_provctl.decide_providers(*json.loads(json.dumps(args)))))
            self.assertEqual({k: v for k, v in out[1]['prov'].items() if k in ('pref_hold', 'pref_back')}, {key: 200})
            if LUA is not None:
                self.assertEqual(norm(lua('replay', [{'fn': 'ov_provctl.decide_providers', 'args': args}])[0]['r']), norm(out))


class Round4(Case):
    def test_a1_an_older_bridge_of_the_main_pair(self):
        """t1 died behind the reserve, v1 bridged it: 60 s after t1 answered again it took the LAN back from v1 the owner had just chosen"""
        s = self.sim(q=0)
        s.app.cmd_switch('c1', 't3')
        self.assertIsNotNone(s.tick(10, until=lambda: s.on() == 'p1'))
        s.kill('w')
        self.assertIsNotNone(s.tick(90, until=lambda: s.st().get('bridge')))
        s.up('w')
        self.assertIsNotNone(s.tick(90, until=lambda: s.w.passes('ovw1')))
        s.app.cmd_switch('c1', 'v1')
        self.assertIsNotNone(s.tick(20, until=lambda: s.on() == 'v1h1'))
        for _ in range(200):
            s.tick(1)
            self.assertEqual(s.on(), 'v1h1')


class Round5(Case):
    """the fifth review (private/proof150/codex/r5.json): whole scenarios"""
    def rows(self, rows, **facts):
        """the ticks (now, wan, t3 answers) one after another from a change of the reserve's server begun at 95 -> the reserve's state after each"""
        m = sf.model_two(2, 1, 2, 0)
        st = {'wan': 'up', 'prov': {'on': 'primary', 'up': ['t3'], 'rst': {'pending': {'t3': ['server', 'p1', 95, 0]}}}}
        out, calls = [], []
        for now, wan, ok in rows:
            pr = {k: {'ok': wan is not False, 'ready': 1.0} for k in ('t1', 'v1')}
            args = json.loads(json.dumps([m, st, dict(pr, t3={'ok': ok}), now, {}, wan, facts]))
            r = json.loads(json.dumps(ov_provctl.decide_providers(*json.loads(json.dumps(args)))))
            calls.append((args, r))
            st = r[1]
            out.append(st['prov']['rst'])
        if LUA is not None:
            for (_a, r), x in zip(calls, lua('replay', [{'fn': 'ov_provctl.decide_providers', 'args': a} for a, _r in calls])):
                self.assertEqual(norm(x.get('r', x)), norm(r))
        return out

    def test_r1_the_reserve_is_not_punished_for_the_provider_line(self):
        """seven outages of about 3 min in the night of 23.12: the first misses after one closed a working server for 30 min"""
        down = [(100 + 2 * i, False, False) for i in range(90)]
        r = self.rows([(98, None, False)] + down + [(280 + 2 * i, True, False) for i in range(5)] + [(290, True, True)])
        self.assertEqual([x.get('pending') or {} for x in r[1:91]], [{}] * 90)  # judged by nobody
        self.assertEqual([(x.get('blocked') or {}, x.get('strikes') or {}) for x in r], [({}, {})] * len(r))
        self.assertEqual((r[1]['wan'], r[-1]['wan'], r[-1]['fails'].get('t3', 0)), ('down', 'up', 0))

    def test_r2_the_reserve_is_not_punished_for_the_clock(self):
        rows = [(98 + 2 * i, True, False) for i in range(30)]
        self.assertNotEqual(self.rows(rows)[-1]['blocked'], {})
        self.assertEqual([x.get('blocked') or {} for x in self.rows(rows, no_penalty=True, jumped=False)], [{}] * len(rows))

    def test_r3_a_refused_click_leaves_the_first_one(self):
        """a second OpenVPN server within a moment is refused: the LAN still moves by the first click"""
        m = sf.model_two(2, 2, 1, 0)
        for i, h in enumerate(m['openvpn'][0]['servers']):
            h.update(id='h%d' % (i + 1), usable=True, country='de')
        got = []
        for _ in ('py', 'lua'):
            case = dict(conf_of(self, m), steps=['h1', 'h2'])
            W.ov_exec.write_json(case['conf'] + '/mode.json', {'mode': 'on'}, sync=False)
            W.ov_exec.write_json(case['ram'] + '/ovpn.json', {'v1': {'dev': 'ovo1', 'verdict': 'alive'}}, sync=False)
            if _ == 'lua':
                got.append(lua('pick', [case])[0] if LUA is not None else got[0])
                continue
            app, out = ov_main.App(case['conf'], case['ram'], out=lambda _l: None), []
            app.lock, app.unlock, app.ctx.clock = (lambda *_a: True), (lambda: None), (lambda: 1000)
            for sid in case['steps']:
                code = app.server_now('v1', sid)
                w = W.ov_exec.read_json(case['ram'] + '/owner-walk.json') or {}
                out.append([code, w.get('tunnel') or '-', (W.ov_exec.read_json(case['ram'] + '/' + app.OWNER_PICK) or {}).get('server')])
            got.append(out)
        self.assertEqual(got[0], [[C('OWN-OWNER-WALK'), 'v1', 'h1'], [C('OWN-GATE-BUSY'), 'v1', 'h1']])
        self.assertEqual(got[1], got[0])


class Load(unittest.TestCase):
    def test_a_decoded_tree_without_a_copy(self):
        """ov_exec.read_json (Lua): nulls are gone at any depth, the lengths are the ones of strip()"""
        if LUA is None:
            self.skipTest('no Lua 5.1')
        trees = [None, 1, [], {}, [1, None, 3], {'a': None, 'b': [None, 5, {'c': None, 'd': [[], {}, [None]]}], 'e': {'f': 'x', 'g': [1, 2]}}]
        self.assertEqual(lua('strip', [{'t': t} for t in trees]), [True] * len(trees))

    def test_the_kernel_takes_others_first(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'adj')
            self.assertTrue(ov_main.App.oom_protect(f))
            self.assertEqual(Path(f).read_text(), '-500')
            self.assertFalse(ov_main.App.oom_protect(os.path.join(d, 'no', 'adj')))
            if LUA is not None:
                self.assertEqual(lua('oom', [{'paths': [f + '2', os.path.join(d, 'no', 'adj')]}]), [[True, False]])
                self.assertEqual(Path(f + '2').read_text(), '-500')


if __name__ == '__main__':
    unittest.main()
