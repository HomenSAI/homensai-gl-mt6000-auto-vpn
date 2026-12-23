# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 probewalk (owner 01.12 ~08:45; design private/fix-a1270/ovprobe/DESIGN.ru.md §2.1-2.2, §3, §5): the walk of
OpenVPN reads the pre-auth liveness probe (the daemon's facts ovprobe {IPv4: {alive, at, rtt_ms, proto, port}}, ovprobe_on, ovprobe_cal,
the setting ovpn_probe_fresh 600 s; the producer is not tested here).
  PW-1  ov_ovprof.probe_alive / probe_view: a record is evidence only while fresh, for the row's protocol / port, never from the future;
        the calibration guard - not calibrated and nothing answered = every «dead» is unknown (a wrong key looks like «all dead»)
  PW-2  ov_ovprof.candidates / pick: a fresh-dead row is no candidate (no login, not marked tried - no walk memory, no pace), a fresh-alive
        row goes first among the untried ones; all alive or no view = the order as before; the pin stays first
  PW-3  probe_skipped / probe_ahead: the hosts skipped only by the probe; the next untried hosts without a fresh answer (renewed
        PROBE_RENEW s before the end), IPv4 only, each once, at most PROBE_AHEAD
  PW-4  ov_main.App.ovpn_probe_in: the executors' view + facts ovpn_pdead / ovpn_ahead; ovpn_untried False when every untried host is
        fresh-dead (the walk of the episode ends at once, no waiting for a host that does not answer); the probe off = None everywhere
  PW-5  ov_ctl: the walk asks the probe (facts ovprobe_req, appended in place, at most PROBE_REQ_MAX, each once) for an OpenVPN member that
        missed an answer - pair members, an OpenVPN lane, a lane's dead OpenVPN spare; never with the probe off
  PW-6  ov_ctl: the OpenVPN walk end by the probe is VPN-OWN-159 why=probe_dead (ov_walk_over, bridge=end, the continuous test's ov_said, a
        lane), once per episode (I-ONCE); untried hosts left = no end; no skipped host = why=tried as before
  PW-8  with the producer (agent A, ov_ovprobed): the wiring order on both twins (its facts BEFORE the executors' facts), its facts ->
        the view -> the pick -> the request -> the daemon's request list; the window ovprobe_fresh; VPN-OWN-665 once per host and episode
  PW-7  the stateful harness ov_stateful110 with every host «alive» by the probe (+ the request path) gives the SAME journal as without the
        probe (seeds of SD-1 and the real OpenVPN values, bridge on / off), and its Lua replay agrees (I-TWIN with the probe facts)
Every pure call is replayed on the Lua twin (ov_driver_probewalk111.lua: the returned values AND the arguments after the call)."""
import copy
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
import ov_main  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovprof  # noqa: E402
from test_ov_core import norm  # noqa: E402
from test_ov_srv import entry, host  # noqa: E402
from test_ov_bridgeend110 import pair  # noqa: E402
import test_ov_hold as H  # noqa: E402
from test_ov_lane87 import ON as LON, CFG as LCFG, NOW as LNOW, exhausted  # noqa: E402
import ov_stateful110 as S  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
NOW = 1000.0
DEAD = {'ok': False, 'gen': 0}
LIVE = {'ok': True, 'rtt': 20, 'gen': 0}
FACTS = {'late': False, 'no_penalty': False, 'sessions': 2}
IPS = ['198.51.100.%d' % i for i in range(1, 5)]


def ent(**k):
    """v1: four hosts (h1..h4, udp 1194) + h1 again on tcp 443 (row 4)"""
    return entry('v1', [host(ip, id='h%d' % (i + 1)) for i, ip in enumerate(IPS)] + [host(IPS[0], 443, 'tcp', id='h1t')], **k)


def rec(alive, age=10, **k):
    out = {'alive': alive, 'at': NOW - age, 'rtt_ms': 30 if alive else None}
    out.update(k)
    return out


def tried(*hosts, now=NOW - 50):
    st = {}
    for h in hosts:
        st = ov_ovpn.soft_failed(st, h, now)[0]
    return st


def walk_end(st, **k):
    return [e for e in st.get('ev') or [] if e['code'] == C('OWN-WALK-DONE') and all(e.get(a) == b for a, b in k.items())]


class Twin(unittest.TestCase):
    """call(fn, args...) runs the Python function now (a deep copy of the arguments) and queues it for the Lua twin; tearDown replays the
    queue and compares the returned values AND the arguments after the call (facts.ovprobe_req is appended in place)."""
    maxDiff = None

    def setUp(self):
        self.q = []

    def call(self, fn, *args):
        args = json.loads(json.dumps(list(args)))
        mod, name = fn.split('.')
        a = copy.deepcopy(args)
        out = getattr(__import__(mod), name)(*a)
        out = json.loads(json.dumps(list(out) if isinstance(out, tuple) else [out]))
        # integ -111: a copy of the result goes to the queue - a test that edits the returned state (s['ev'] = []) never edits the expected value
        self.q.append((fn, args, copy.deepcopy(out), json.loads(json.dumps(a))))
        self.after = a
        return out if len(out) > 1 else out[0]

    def tearDown(self):
        if not self.q or not LUA:
            return
        r = subprocess.run([LUA, str(HERE / 'ov_driver_probewalk111.lua'), str(LIBLUA)], capture_output=True, text=True,
                           encoding='utf-8', input=json.dumps([{'fn': f, 'args': a} for f, a, _o, _b in self.q]), timeout=120)
        if r.returncode != 0:
            raise AssertionError(r.stderr[-1500:])
        got = json.loads(r.stdout)
        self.assertEqual(len(got), len(self.q))
        for (f, _a, o, b), g in zip(self.q, got):
            self.assertEqual(norm(g[0]), norm(o), 'Lua twin differs (result): ' + f)
            self.assertEqual(norm(g[1]), norm(b), 'Lua twin differs (arguments after the call): ' + f)


class Verdict(Twin):
    """PW-1"""

    def test_probe_alive(self):
        s = ent()['servers'][0]
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, None, NOW, 600))
        self.assertTrue(self.call('ov_ovprof.probe_alive', s, rec(True), NOW, 600))
        self.assertFalse(self.call('ov_ovprof.probe_alive', s, rec(False), NOW, 600))
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, rec(False, 600), NOW, 600))  # as old as the window: no evidence
        self.assertFalse(self.call('ov_ovprof.probe_alive', s, rec(False, 599), NOW, 600))
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, rec(False, -5), NOW, 600))  # from the future (another boot)
        self.assertFalse(self.call('ov_ovprof.probe_alive', s, rec(False, proto='udp', port=1194), NOW, 600))
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, rec(False, proto='tcp'), NOW, 600))  # another protocol of the host
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, rec(False, port=443), NOW, 600))  # another port
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, {'alive': 'no', 'at': NOW}, NOW, 600))
        self.assertIsNone(self.call('ov_ovprof.probe_alive', s, {'alive': False}, NOW, 600))

    def test_probe_view_and_the_calibration_guard(self):
        e = ent()
        op = {IPS[0]: rec(False, proto='udp', port=1194), IPS[1]: rec(True), IPS[2]: rec(False, 700)}
        self.assertEqual(self.call('ov_ovprof.probe_view', e, op, NOW, 600, None), {'dead': [0], 'alive': [1]})  # h1 tcp row: other proto
        # nothing answered and not calibrated: every «dead» is unknown (a wrong key = «all dead»)
        dead = {IPS[0]: rec(False), IPS[1]: rec(False)}
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, dead, NOW, 600, None))
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, dead, NOW, 600, 'bad'))
        self.assertEqual(self.call('ov_ovprof.probe_view', e, dead, NOW, 600, 'ok'), {'dead': [0, 1, 4], 'alive': []})
        # the setting ovpn_probe_fresh: a 700-s old answer is evidence with 900 s, the default (no / bad setting) is 600 s
        self.assertEqual(self.call('ov_ovprof.probe_view', e, {IPS[2]: rec(False, 700)}, NOW, 900, 'ok'), {'dead': [2], 'alive': []})
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, {IPS[2]: rec(False, 700)}, NOW, None, 'ok'))
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, {IPS[2]: rec(False, 700)}, NOW, 0, 'ok'))
        # a host the owner switched off is no row of the view
        e['servers'][1]['enabled'] = False
        self.assertEqual(self.call('ov_ovprof.probe_view', e, {IPS[1]: rec(False)}, NOW, 600, 'ok'), None)
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, None, NOW, 600, 'ok'))
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, {}, NOW, 600, 'ok'))


class Walk(Twin):
    """PW-2"""

    def cands(self, probe, st=None, cur=None, e=None, ep=None):
        return self.call('ov_ovprof.candidates', e or ent(), cur, st or {}, NOW, ep, probe)

    def test_dead_skipped_alive_first_none_as_before(self):
        self.assertEqual(self.cands(None), [0, 1, 2, 3, 4])
        self.assertEqual(self.cands({'dead': [1], 'alive': []}), [0, 2, 3, 4])
        self.assertEqual(self.cands({'dead': [], 'alive': [2]}), [2, 0, 1, 3, 4])
        self.assertEqual(self.cands({'dead': [], 'alive': [0, 1, 2, 3, 4]}), self.cands(None))  # all alive = the order as before
        self.assertEqual(self.cands({'dead': [0, 1, 2, 3, 4], 'alive': []}), [])

    def test_tried_ones_stay_after_and_the_pin_first(self):
        st = tried(IPS[0])
        self.assertEqual(self.cands(None, st), [1, 2, 3, 0, 4])
        self.assertEqual(self.cands({'dead': [2], 'alive': [3]}, st), [3, 1, 0, 4])  # alive first among the untried, tried ones after
        self.assertEqual(self.cands({'dead': [], 'alive': [3]}, e=ent(pin='h3')), [2, 3, 0, 1, 4])  # the owner's pin stays first
        self.assertEqual(self.cands({'dead': [2], 'alive': [3]}, e=ent(pin='h3')), [3, 0, 1, 4])  # a dead pin is skipped too

    def test_the_current_failed_host_is_not_appended_when_probe_dead(self):
        st = tried(IPS[1])
        self.assertEqual(self.cands(None, st, 1), [0, 2, 3, 4, 1])
        self.assertEqual(self.cands({'dead': [1], 'alive': []}, st, 1), [0, 2, 3, 4])

    def test_pick_skips_without_a_login_and_marks_nothing(self):
        idx, code, why = self.call('ov_ovprof.pick', ent(), None, {}, NOW, None, {'probe': {'dead': [0, 1], 'alive': []}})
        self.assertEqual((idx, code, why), (2, None, []))
        self.assertEqual(self.after[2], {})  # no walk memory, no hold: the skipped hosts are not «tried»
        self.assertFalse(ov_ovpn.tried(self.after[2], IPS[0], NOW))
        idx, code, why = self.call('ov_ovprof.pick', ent(), None, {}, NOW, None, {'probe': {'dead': [0, 1, 2, 3, 4], 'alive': []}})
        self.assertEqual((idx, code, why), (None, C('OWN-OVPN-NO-CANDIDATE'), []))  # every host dead: nothing to try, no wait either


class Ahead(Twin):
    """PW-3"""

    def test_probe_skipped(self):
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, {}, NOW, None, {'dead': [1, 2], 'alive': []}), 2)
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, tried(IPS[1]), NOW, None, {'dead': [1, 2], 'alive': []}), 1)
        # two rows of one host count once (h1 udp + tcp)
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, {}, NOW, None, {'dead': [0, 4], 'alive': []}), 1)
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, {}, NOW, None, None), 0)
        # an EARLIER episode's failure is untried in this one: counted
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, tried(IPS[1], now=NOW - 500), NOW, NOW - 100,
                                   {'dead': [1], 'alive': []}), 1)

    def test_probe_ahead(self):
        self.assertEqual(self.call('ov_ovprof.probe_ahead', ent(), None, {}, NOW, None, {}, 600), IPS)  # h1 once (two rows)
        self.assertEqual(self.call('ov_ovprof.probe_ahead', ent(), None, {}, NOW, None, None, 600, 2), IPS[:2])
        op = {IPS[0]: rec(True, 10), IPS[1]: rec(False, 500), IPS[2]: rec(False, 100)}
        # fresh answers are not asked again; one that ends within PROBE_RENEW s (500 of 600) is
        self.assertEqual(self.call('ov_ovprof.probe_ahead', ent(), None, {}, NOW, None, op, 600), [IPS[1], IPS[3]])
        self.assertEqual(self.call('ov_ovprof.probe_ahead', ent(), None, tried(IPS[3]), NOW, None, op, 600), [IPS[1]])  # tried: no
        e = ent()
        e['servers'][2]['host'] = 'de1.example.net'  # never a name (the probe is keyed by IPv4)
        self.assertEqual(self.call('ov_ovprof.probe_ahead', e, None, {}, NOW, None, {}, 600), [IPS[0], IPS[1], IPS[3]])


class OldDead(Twin):
    """R2 critic M-1 (the golden rule: «every live server of the protocol first»): a «dead» answer from BEFORE the member's failure episode
    began never skips a host - probe_view(ep) does not apply it (the host may have come back), probe_ahead asks for it again at once;
    an older «alive» still orders the walk (ordering never skips). Both twins."""

    def test_view_ignores_a_dead_answer_older_than_the_episode(self):
        e = ent()
        ep = NOW - 30
        op = {IPS[0]: rec(False, 100), IPS[1]: rec(False, 10), IPS[2]: rec(True, 100)}
        # h1: silent 100 s ago (before the failure) - not dead; h2: silent 10 s ago (after it) - dead; h3: alive before it - still alive
        self.assertEqual(self.call('ov_ovprof.probe_view', e, op, NOW, 600, 'ok', ep), {'dead': [1], 'alive': [2]})
        self.assertEqual(self.call('ov_ovprof.probe_view', e, op, NOW, 600, 'ok'), {'dead': [0, 1, 4], 'alive': [2]})  # no episode: as before
        self.assertIsNone(self.call('ov_ovprof.probe_view', e, {IPS[0]: rec(False, 100)}, NOW, 600, 'ok', ep))

    def test_old_dead_hosts_are_walked_and_asked_again(self):
        ep = NOW - 30
        st = tried(IPS[0], IPS[1], now=NOW - 20)  # h1, h2 tried in this episode
        op = {IPS[2]: rec(False, 300), IPS[3]: rec(False, 300)}  # h3, h4 silent 5 min ago - before the failure
        pv = self.call('ov_ovprof.probe_view', ent(), op, NOW, 600, 'ok', ep)
        self.assertIsNone(pv)
        self.assertEqual(self.call('ov_ovprof.probe_skipped', ent(), None, st, NOW, ep, pv), 0)
        self.assertEqual(self.call('ov_ovprof.probe_ahead', ent(), None, st, NOW, ep, op, 600), [IPS[2], IPS[3]])
        self.assertEqual(self.call('ov_ovprof.pick', ent(), 1, st, NOW, None, {'ep': ep, 'probe': pv})[0], 2)  # h3 gets its login


class _Ex:
    def __init__(self, e, st=None, idx=None, ep=None):
        self.entry, self.idx, self.st, self.cfg, self.ep = e, idx, st or {}, {}, ep
        self.dev, self.bad, self.errs, self.again = None, None, [0, None], None


class Daemon(unittest.TestCase):
    """PW-4 (the Python daemon; the pure parts above are twinned)"""

    def app(self, *ex):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for x in ('conf', 'ram'):
            os.makedirs(os.path.join(d, x))
        a = ov_main.App(os.path.join(d, 'conf'), os.path.join(d, 'ram'), out=lambda *_: None)
        a._ov = {'v%d' % (i + 1): x for i, x in enumerate(ex)}
        return a

    def test_every_untried_host_dead_ends_the_walk_without_waiting(self):
        a = self.app(_Ex(ent(), tried(IPS[0], IPS[1])))
        self.assertEqual(a.ovpn_untried(NOW), {'v1': True})
        f = {'ovprobe_on': True, 'ovprobe': {IPS[2]: rec(False), IPS[3]: rec(False)}, 'ovprobe_cal': {'v1': 'ok'}}
        a.ovpn_probe_in(f, NOW)
        self.assertEqual(a._ov['v1'].probe, {'dead': [2, 3], 'alive': []})
        self.assertEqual(a.ovpn_untried(NOW), {'v1': False})
        self.assertEqual(f['ovpn_pdead'], {'v1': 2})
        self.assertNotIn('ovpn_ahead', f)  # every untried host has a fresh answer
        w, fr = a.ovpn_waits(NOW)
        self.assertEqual(fr, {})  # no untried host waits: the walk is not held open

    def test_r2_m1_old_dead_answers_never_end_the_walk(self):
        """R2 critic M-1: every untried host of the episode was silent only BEFORE the failure -> the walk is NOT over (no 159
        why=probe_dead, no 561 / GL on the strength of an old answer): ovpn_untried stays True, no ovpn_pdead, the hosts are asked again"""
        ep = NOW - 30
        a = self.app(_Ex(ent(), tried(IPS[0], IPS[1], now=NOW - 20), ep=ep))
        f = {'ovprobe_on': True, 'ovprobe': {IPS[2]: rec(False, 300), IPS[3]: rec(False, 300)}, 'ovprobe_cal': {'v1': 'ok'}}
        a.ovpn_probe_in(f, NOW)
        self.assertIsNone(a._ov['v1'].probe)
        self.assertEqual(a.ovpn_untried(NOW), {'v1': True})
        self.assertNotIn('ovpn_pdead', f)
        self.assertEqual(f['ovpn_ahead'], {'v1': [IPS[2], IPS[3]]})
        # the same silences AFTER the failure began end the walk as part B made it (159 why=probe_dead)
        f2 = {'ovprobe_on': True, 'ovprobe': {IPS[2]: rec(False, 10), IPS[3]: rec(False, 10)}, 'ovprobe_cal': {'v1': 'ok'}}
        a.ovpn_probe_in(f2, NOW)
        self.assertEqual(a.ovpn_untried(NOW), {'v1': False})
        self.assertEqual(f2['ovpn_pdead'], {'v1': 2})

    def test_ahead_and_alive_first(self):
        a = self.app(_Ex(ent()))
        f = {'ovprobe_on': True, 'ovprobe': {IPS[2]: rec(True)}}
        a.ovpn_probe_in(f, NOW)
        self.assertEqual(f['ovpn_ahead'], {'v1': [IPS[0], IPS[1], IPS[3]]})
        self.assertNotIn('ovpn_pdead', f)
        self.assertEqual(ov_ovprof.pick(a._ov['v1'].entry, None, {}, NOW, None, ov_main._ovpn_epf(a._ov['v1']))[0], 2)

    def test_not_calibrated_all_dead_is_today(self):
        a = self.app(_Ex(ent(), tried(IPS[0])))
        f = {'ovprobe_on': True, 'ovprobe': {h: rec(False) for h in IPS}}
        a.ovpn_probe_in(f, NOW)
        self.assertIsNone(a._ov['v1'].probe)
        self.assertEqual(a.ovpn_untried(NOW), {'v1': True})
        self.assertNotIn('ovpn_pdead', f)

    def test_the_probe_off_changes_nothing(self):
        a = self.app(_Ex(ent()))
        for f in ({}, {'ovprobe_on': False, 'ovprobe': {IPS[0]: rec(False)}, 'ovprobe_cal': {'v1': 'ok'}}, {'ovprobe_on': True}):
            a.ovpn_probe_in(f, NOW)
            self.assertIsNone(a._ov['v1'].probe)
            self.assertNotIn('ovpn_pdead', f)
            self.assertNotIn('ovpn_ahead', f)
            self.assertIsNone(ov_main._ovpn_epf(a._ov['v1']))


class Producer(unittest.TestCase):
    """PW-8 (with the producer of agent A, ov_ovprobed / ov_ovprobe): its facts reach the walk; 665 is said from the walk"""

    def test_wiring_order_both_twins(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        self.assertLess(py.index('ov_ovprobed.facts(self, model, facts, now)'), py.index('self.ovpn_probe_in(facts, now)'))
        self.assertLess(py.index('self.ovpn_probe_in(facts, now)'), py.index("facts['ovpn_untried'] = self.ovpn_untried(now)"))
        self.assertLess(lua.index('OPD.facts(self,model,facts,now)'), lua.index('self:ovpn_probe_in(facts,now)'))
        self.assertLess(lua.index('self:ovpn_probe_in(facts,now)'), lua.index('facts.ovpn_untried=self:ovpn_untried(now)'))

    def test_end_to_end_facts_view_request(self):
        import ov_ovprobe
        import ov_ovprobed
        e = ent()
        model = pair()  # a real-shaped model: the OpenVPN tunnels are in model['openvpn'] (agent D: the producer read model['tunnels'])
        model['openvpn'][0] = e
        self.assertEqual(sorted(t['ip'] for t in ov_ovprobe.targets(model) if t['tunnel'] == 'v1'), IPS)  # every IPv4 of v1 is a probe target
        lines = [{'ip': IPS[0], 'state': 'alive', 'rtt_ms': 30, 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'dt': 0},
                 {'ip': IPS[1], 'state': 'dead', 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'dt': 0},
                 {'ip': IPS[2], 'state': 'refused', 'port': 1194, 'proto': 'udp', 'tunnel': 'v1', 'dt': 0}]
        ps, _sm = ov_ovprobe.absorb({}, [lines[1]], NOW - 90, NOW - 90)  # R2 M-2: h2 silent twice in a row (one silence = unknown)
        ps, _sm = ov_ovprobe.absorb(ps, lines, NOW - 20, NOW - 20)
        a = Daemon.app(self, _Ex(e, tried(IPS[0])))
        a._ovprobe = {'ps': ps, 'run': None, 'req': [], 'keysaid': []}
        f = dict(FACTS)
        ov_ovprobed.facts(a, model, f, NOW)
        self.assertTrue(f['ovprobe_on'])
        a.ovpn_probe_in(f, NOW)
        self.assertEqual(a._ov['v1'].probe, {'dead': [1, 2], 'alive': [0]})  # h1 answered: the key is right; h1 tcp 443: unknown
        self.assertEqual(f['ovpn_pdead'], {'v1': 2})
        self.assertEqual(f['ovpn_ahead'], {'v1': [IPS[3]]})
        pk = ov_ovprof.pick(e, None, a._ov['v1'].st, NOW, None, ov_main._ovpn_epf(a._ov['v1']))[0]
        self.assertEqual(pk, 3)  # h4: h2 / h3 skipped without a login, h1 tried
        f['ovpn_next'], f['ovpn_untried'] = a.ovpn_next(NOW), a.ovpn_untried(NOW)
        self.assertEqual(f['ovpn_untried'], {'v1': True})
        m = pair()
        ov_ctl.decide(m, {'fails': {'v1': 2}}, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'on'}, True, f)
        self.assertEqual(f['ovprobe_req'], [IPS[3]])
        ov_ovprobed.step(a, model, f, True, NOW)  # the daemon takes the request (not a daemon here: no batch is started)
        self.assertEqual(a._ovprobe['req'], [IPS[3]])

    def test_665_once_per_host_and_episode(self):
        import ov_ovrun
        said = []

        class T:
            entry, st, ep, pskip = ent(), tried(IPS[2]), None, None
            probe = {'dead': [1, 2, 3], 'alive': [0]}

            @staticmethod
            def log(code, fields):
                said.append((code, fields))
        t = T()
        code = ov_codes.BY_KEY.get('OWN-OVPN-PROBE-SKIP')
        ov_ovrun.Tunnel._say_pskip(t, NOW)
        ov_ovrun.Tunnel._say_pskip(t, NOW + 1)  # the same episode: nothing again
        if code is None:
            self.assertEqual(said, [])
            return
        self.assertEqual(said, [(code, {'tunnel': 'v1', 'server': 'h2', 'state': 'dead', 'n': 2}),
                                (code, {'tunnel': 'v1', 'server': 'h4', 'state': 'dead', 'n': 2})])  # h3 was tried: not «skipped»
        t.ep = NOW + 5  # a new episode: said again
        ov_ovrun.Tunnel._say_pskip(t, NOW + 6)
        self.assertEqual(len(said), 5)  # h2, h3 (its failure was of an EARLIER episode: untried in this one), h4

    def test_the_fresh_window_comes_from_the_producer(self):
        a = Daemon.app(self, _Ex(ent()))
        f = {'ovprobe_on': True, 'ovprobe': {IPS[2]: rec(False, 700)}, 'ovprobe_cal': {'v1': 'ok'}, 'ovprobe_fresh': 900}
        a.ovpn_probe_in(f, NOW)
        self.assertEqual(a._ov['v1'].probe, {'dead': [2], 'alive': []})
        a.ovpn_probe_in(dict(f, ovprobe_fresh=600), NOW)
        self.assertIsNone(a._ov['v1'].probe)


def ofacts(**k):
    f = dict(FACTS, ovprobe_on=True, ovprobe_req=[], ovpn_ahead={'v1': IPS[:3]})
    f.update(k)
    return f


class Request(Twin):
    """PW-5"""

    def test_a_dead_reserve_and_a_dead_carrier_ask(self):
        st = {'fails': {'v1': 1}}
        self.call('ov_ctl.decide', pair(), st, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'on'}, True,
                  ofacts(ovpn_next={'v1': True}))
        self.assertEqual(self.after[6]['ovprobe_req'], IPS[:3])
        m = pair()
        m['channels'][0]['active'] = 'v1'
        self.call('ov_ctl.decide', m, {'fails': {'v1': 5}}, {'t1': DEAD, 'v1': DEAD}, NOW, {'bridge': 'on'}, True,
                  ofacts(ovpn_next={'v1': True}, ovprobe_req=[IPS[1]]))
        self.assertEqual(self.after[6]['ovprobe_req'], [IPS[1], IPS[0], IPS[2]])  # each once

    def test_no_request_without_a_miss_or_with_the_probe_off(self):
        self.call('ov_ctl.decide', pair(), {}, {'t1': LIVE, 'v1': LIVE}, NOW, {'bridge': 'on'}, True, ofacts(ovpn_next={'v1': True}))
        self.assertEqual(self.after[6]['ovprobe_req'], [])
        self.call('ov_ctl.decide', pair(), {'fails': {'v1': 3}}, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'on'}, True,
                  ofacts(ovpn_next={'v1': True}, ovprobe_on=False))
        self.assertEqual(self.after[6]['ovprobe_req'], [])

    def test_the_cap_and_the_helpers(self):
        f = ofacts(ovpn_ahead={'v1': ['10.0.0.%d' % i for i in range(12)]})
        self.call('ov_ctl.ov_probe_req', f, 'v1')
        self.assertEqual(len(self.after[0]['ovprobe_req']), ov_ctl.PROBE_REQ_MAX)
        self.call('ov_ctl.ov_probe_req', dict(f, ovprobe_req=None), 'v1')  # no list from the daemon: nothing (never raises)
        self.call('ov_ctl.ov_probe_req', f, 'v9')
        self.assertEqual(self.call('ov_ctl.ov_end_why', {'ovpn_pdead': {'v1': 2}, 'ovpn_untried': {'v1': False}}, 'v1'), 'probe_dead')
        self.assertEqual(self.call('ov_ctl.ov_end_why', {'ovpn_pdead': {'v1': 2}, 'ovpn_untried': {'v1': True}}, 'v1'), 'tried')
        self.assertEqual(self.call('ov_ctl.ov_end_why', {'ovpn_untried': {'v1': False}}, 'v1'), 'tried')
        self.assertEqual(self.call('ov_ctl.ov_end_why', None, 'v1'), 'tried')

    def test_lanes_ask_for_their_openvpn_lane_and_spare(self):
        # the lane c2's dead OpenVPN spare v2 is walked by the second stage: it asks for its hosts
        f = dict(FACTS, ovprobe_on=True, ovprobe_req=[], ovpn_next={'v2': True}, ovpn_ahead={'v2': ['198.51.100.4']})
        self.call('ov_ctl.decide_lanes', H.model(), exhausted(), {'t2': False, 'v2': False}, LNOW, LCFG, LON, True, f)
        self.assertEqual(self.after[7]['ovprobe_req'], ['198.51.100.4'])
        # an OpenVPN lane that missed an answer
        m = H.model()
        m['channels'][1]['active'] = 'v2'
        f = dict(f, ovprobe_req=[])
        self.call('ov_ctl.decide_lanes', m, {'fails': {'v2': 1}}, {'t2': False, 'v2': False}, LNOW, LCFG, LON, True, f)
        self.assertEqual(self.after[7]['ovprobe_req'], ['198.51.100.4'])


class End(Twin):
    """PW-6"""

    def carrier_v1(self):
        m = pair()
        m['channels'][0]['active'] = 'v1'
        return m

    def test_walk_over_says_probe_dead_once(self):
        f = dict(FACTS, ovpn_next={'v1': False}, ovpn_fresh={}, ovpn_wait={}, ovpn_untried={'v1': False}, ovpn_pdead={'v1': 2})
        st = {'fails': {'v1': 5}, 'walk_ep': {'v1': NOW - 100}}
        a, s = self.call('ov_ctl.decide', self.carrier_v1(), st, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'off'}, True, f)
        self.assertEqual((a['do'], a['tunnel']), ('switch', 't1'))  # the other protocol at once - nothing waits for a silent host
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'why': 'probe_dead'}])
        s['ev'] = []
        _a, s2 = self.call('ov_ctl.decide', self.carrier_v1(), s, {'t1': LIVE, 'v1': DEAD}, NOW + 1, {'bridge': 'off'}, True, f)
        self.assertEqual(walk_end(s2), [])  # I-ONCE
        # without a host skipped by the probe: why=tried as before
        f2 = dict(f)
        f2.pop('ovpn_pdead')
        _a, s3 = self.call('ov_ctl.decide', self.carrier_v1(), st, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'off'}, True, f2)
        self.assertEqual(walk_end(s3), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'why': 'tried'}])

    def test_an_untried_host_left_keeps_the_walk(self):
        f = dict(FACTS, ovpn_next={'v1': True}, ovpn_fresh={}, ovpn_wait={}, ovpn_untried={'v1': True}, ovpn_pdead={'v1': 2})
        st = {'fails': {'v1': 5}, 'walk_ep': {'v1': NOW - 100}}
        a, s = self.call('ov_ctl.decide', self.carrier_v1(), st, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'off'}, True, f)
        self.assertEqual((a['do'], a['tunnel']), ('server', 'v1'))  # the host that answered (or is unknown) gets its login
        self.assertEqual(walk_end(s), [])

    def test_bridge_end_names_probe_dead(self):
        st = {'bridge': {'from': 'v1', 'since': NOW - 60}, 'fails': {'v1': 5}, 'walk_ep': {'v1': NOW - 70, 't1': NOW - 70},
              'last_switch': NOW - 60, 'stats': {'t1': {'ring': '1' * 10, 'rtt': 20, 'ok_since': NOW - 60}}}
        f = dict(FACTS, ovpn_next={'v1': False}, ovpn_fresh={}, ovpn_untried={'v1': False}, ovpn_pdead={'v1': 3})
        _a, s = self.call('ov_ctl.decide', pair(), st, {'t1': LIVE, 'v1': DEAD}, NOW, {'bridge': 'on'}, True, f)
        self.assertNotIn('bridge', s)
        self.assertEqual(walk_end(s), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'bridge': 'end', 'why': 'probe_dead'}])

    def test_the_continuous_test_says_probe_dead_once(self):
        f = dict(FACTS, ovpn_next={'v1': False}, ovpn_fresh={}, ovpn_wait={}, ovpn_untried={'v1': False}, ovpn_pdead={'v1': 1})
        st = {'fails': {'v1': 5, 't1': 5}, 'walk_ep': {'v1': NOW - 100, 't1': NOW - 100}, 'dead_since': NOW - 90}
        cfg = {'bridge': 'on', 'test': 'on'}
        _a, s = self.call('ov_ctl.decide', self.carrier_v1(), st, {'t1': DEAD, 'v1': DEAD}, NOW, cfg, True, f)
        self.assertEqual(walk_end(s, tunnel='v1'), [{'code': C('OWN-WALK-DONE'), 'tunnel': 'v1', 'why': 'probe_dead'}])
        s['ev'] = []
        _a, s2 = self.call('ov_ctl.decide', self.carrier_v1(), s, {'t1': DEAD, 'v1': DEAD}, NOW + 1, cfg, True, f)
        self.assertEqual(walk_end(s2, tunnel='v1'), [])

    def test_the_code_text_names_probe_dead(self):
        # a13-149 texts: the code says what happened in plain words; the page says why=probe_dead of the line in words (ui/info.js EV_WHY)
        for lang, w in (('ru', 'закончен, рабочий не найден'), ('en', 'is over, none works')):
            self.assertIn(w, ov_codes.describe(C('OWN-WALK-DONE'), lang))
        info = (HERE.parent.parent / 'ui' / 'info.js').read_text(encoding='utf-8')
        self.assertIn("probe_dead:['остальные не ответили на проверку','the others did not answer the check']", info)


class Harness(unittest.TestCase):
    """PW-7: every host «alive» by the probe = the walk of today, on the real harness (journal) and its Lua replay"""

    SEEDS = list(range(1, 31))
    REAL = list(range(101, 109))

    def patched(self, spec, record=False):
        ep0, call0 = ov_main.App.ovpn_ep, S.Run.call

        def ovpn_ep(app, st):
            ep0(app, st)
            for t in app._ov.values():  # every host answered just now (the clock of the view: 0)
                t.probe = ov_ovprof.probe_view(t.entry, {s['host']: {'alive': True, 'at': 0} for s in t.entry['servers']}, 0, 600, None)

        def call(run, fn, *args):
            if fn == 'decide':
                args = list(args)
                hosts = [s['host'] for s in run.ent['servers']]
                args[6] = dict(args[6] or {}, ovprobe_on=True, ovprobe_req=[], ovpn_ahead={'v1': hosts[:4]})
            return call0(run, fn, *args)
        ov_main.App.ovpn_ep, S.Run.call = ovpn_ep, call
        try:
            return S.run_spec(spec, record=record)
        finally:
            ov_main.App.ovpn_ep, S.Run.call = ep0, call0

    def check(self, specs):
        diff = []
        for sp in specs:
            a, b = S.run_spec(copy.deepcopy(sp)), self.patched(copy.deepcopy(sp))
            if a.journal != b.journal:
                diff.append((sp.get('seed'), sp.get('bridge'), next(((x, y) for x, y in zip(a.journal, b.journal) if x != y), None)))
        self.assertEqual(diff, [])

    def test_all_alive_equals_today_random(self):
        self.check([S.gen_spec(s) for s in self.SEEDS])

    def test_all_alive_equals_today_real_openvpn_values(self):
        specs = []
        for bridge in ('on', 'off'):
            for s in self.REAL:
                sp = S.gen_spec(s)
                sp['ocfg'] = {'login_gap': 120, 'unclean_pause': 60}
                sp['bridge'] = bridge
                sp['events'] = [e for e in sp['events'] if e[1] != 'bridge']
                specs.append(sp)
        self.check(specs)

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_replay_with_the_probe_facts(self):
        for s in (3, 7, 12):
            r = self.patched(S.gen_spec(s), record=True)
            self.assertIsNone(S.lua_replay(r), 'seed %d' % s)


if __name__ == '__main__':
    unittest.main()
