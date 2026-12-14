# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА»: the INVARIANT over all scenarios (all combinations, like the stage-2 run) + its CI guard.
The owner's rule (13.12): «если хоть один сервер проходит судью - у LAN есть интернет через VPN; ничего не идёт мимо VPN».
  I-1 SAFETY   every LAN move (pair decide / lane decide_lanes / leave decide_leave) lands on a member whose probe the readiness map
               stamped with a FRESH «yes» (`ready` a number); a ping, traffic, an old site answer or no check never move the LAN
  I-2 LIVENESS the carrier dies (fails reach the threshold) while the other member has a fresh «yes» -> the LAN is moved onto it within a
               bounded number of ticks, in every combination of return policy, bridge, owner's manual choice, answer window, strikes
  I-3 NO BYPASS after every decision the desired kernel state routes every module table only to OUR tunnel devices, the LAN rule points to
               a module table, the forward chain drops anything leaving the LAN to a device that is not ours (the kill switch)
  I-5 MAP DEATH (a13-137 F2/F8) a tunnel through which no site opens DEAD_N (+1 with data arriving) checks in a row is dead whatever its
               ping / RX; anything inconclusive between breaks the row
  I-4 CI GUARD both daemons stamp every probe after the judge (online_tick, the fallback stamps ready=false), both controllers refuse a move
               without `ready` a number, the defaults are the owner's 5 / 15 / 30 / 120 s, the OpenVPN timings are not part of ov_online
Probes are dicts in production (the daemon builds every probe as a dict and stamps it); a bare True/False is a test form only and not
enumerated here."""
import copy
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
import ov_mode  # noqa: E402
import ov_model  # noqa: E402
import ov_online  # noqa: E402
import ov_plan  # noqa: E402
import test_ov_hold as H  # noqa: E402

LUA = shutil.which('lua5.1') or shutil.which('lua')

NOW = 1000
BASE = {'ok': {'ok': True}, 'passive': {'ok': True, 'passive': True},
        'traffic': {'ok': True, 'passive': True, 'nocap': True, 'judged': 'traffic'},
        'partial': {'ok': True, 'passive': True, 'nocap': True, 'judged': 'sites-partial'},
        'sites0': {'ok': True, 'judged': 'sites', 'web_age': 0}, 'sites12': {'ok': True, 'judged': 'sites', 'web_age': 12},
        'wait': {'ok': False, 'wait_sites': True}, 'dead': {'ok': False, 'judged': 'dead'}, 'fail': {'ok': False}}
READY = {'no': False, 'r0': 0.0, 'r60': 60.0, 'r120': 120.0}
FORMS = {'%s/%s' % (b, r): dict(BASE[b], ready=READY[r]) for b in BASE for r in READY}
FORMS['held/none'] = {'ok': True, 'held': True}  # an OpenVPN member without a session: never stamped, its switch must be a login
PROD = dict({k: ov_main.SETTINGS[k] for k in ov_main.CTL_KEYS}, bridge='on')


def ready_ok(p, model=None, tid=None):
    """the move is allowed: a fresh «yes» - or the target is a held OpenVPN member WITHOUT a device, whose «switch» the daemon refuses
    (ov_mode.switch_refused, VPN-OWN-131: no LAN move happens; _carry_held / the lane claim turns it into a login)"""
    if isinstance(p, dict) and p.get('held') is True:
        return model is not None and ov_mode.switch_refused(model, tid, {}) is not None
    return isinstance(p, dict) and isinstance(p.get('ready'), (int, float)) and not isinstance(p.get('ready'), bool)


def no_bypass(model):
    """I-3 on the model the decision leaves: -> None | why"""
    d = ov_model.desired(model)
    owned = set(d['owned'])
    tables = {c['table'] for c in model['channels']}
    for r in d['routes']:
        if r.get('dev') is not None and r['dev'] not in owned:
            return 'route %s on %s' % (r.get('table'), r['dev'])
    for r in d['rules']:
        if r.get('iif') == 'br-lan' and r.get('table') not in tables and r.get('table') != 'main':
            return 'lan rule to %s' % r.get('table')
    text = ov_plan.nft_text(d['owned'], d['lanes'])
    if not re.search(r'forward [^\n]*oifname != \{ [^}]*\} counter drop comment "hv_ov_out"', text):
        return 'no forward drop'
    return None


CALLS = []  # every controller call of the Safety enumeration: [fn, args, [do, tunnel, code]] - replayed on the Lua twin
# CI a13137-b96014e0: kept as compact JSON lines, not objects - 50 000 calls as Python dicts took 1.9 GB (the CI slot was killed, rc -9)


def call(fn, *args):
    a = json.loads(json.dumps(args))  # the JSON form the Lua twin sees (tuples -> lists)
    if fn == 'ov_provctl_lane':  # a13-137 F3: the provider reserve's lane decision
        import ov_provctl
        act, st = ov_provctl.decide_lane_reserve(*copy.deepcopy(args))
        act = act or {}
        CALLS.append(json.dumps(['ov_provctl.decide_lane_reserve', a, [act.get('do'), act.get('tunnel'), act.get('code')]], separators=(',', ':')))
        return act, st
    act, st = getattr(ov_ctl, fn)(*copy.deepcopy(args))
    CALLS.append(json.dumps(['ov_ctl.' + fn, a, [act.get('do'), act.get('tunnel'), act.get('code')]], separators=(',', ':')))
    return act, st


def apply(model, act):
    if act.get('do') == 'switch' and act.get('channel') and act.get('tunnel'):
        m2, _c = ov_model.switch_member(model, act['channel'], act['tunnel'])
        return m2
    return model


class Safety(unittest.TestCase):
    """I-1 + I-3 over every combination"""

    def test_pair(self):
        bad, n, moves = [], 0, 0
        for carrier, cform, tform, win, tf, ret, bridge, manual, strict in itertools.product(
                ['t1', 'v1'], ['ok/r0', 'ok/no', 'fail/no', 'traffic/no', 'wait/no', 'dead/no'], sorted(FORMS), [0, 60, 900], [0, 2],
                ['always', 'never'], ['on', 'off'], [False, True], [0, 1]):
            other = 'v1' if carrier == 't1' else 't1'
            if tform == 'held/none' and other[0] != 'v':
                continue  # held = an OpenVPN member without a session (a WireGuard member is never held)
            m = H.model()
            m['channels'][0]['active'] = carrier
            cfg = dict(PROD, return_primary=ret, return_after=60, bridge=bridge, online_strict=strict)
            cf = 3 if cform.split('/')[0] in ('fail', 'dead') else 0
            st = {'fails': {carrier: cf, other: tf}, 'stats': {other: {'ring': '1' * 19, 'rtt': 20, 'ok_since': NOW - win},
                                                               carrier: {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
            facts = {'ovpn_next': {'v1': True}}
            if manual:
                facts['manual'] = {'c1': other}
                m['channels'][0]['primary'] = carrier
            probes = {carrier: copy.deepcopy(FORMS[cform]), other: copy.deepcopy(FORMS[tform])}
            act, _s = call('decide', m, st, probes, NOW, cfg, True, facts)
            n += 1
            if act.get('do') == 'switch':
                moves += 1
                if not ready_ok(probes.get(act.get('tunnel')), m, act.get('tunnel')):
                    bad.append(('pair', carrier, cform, tform, win, tf, ret, bridge, manual, strict, act.get('code')))
                why = no_bypass(apply(m, act))
                if why:
                    bad.append(('bypass', why))
        self.assertEqual(bad[:5], [], 'decisions %d moves %d violations %d' % (n, moves, len(bad)))
        self.assertGreater(moves, 100)

    def test_lane(self):
        bad, n, moves = [], 0, 0
        for carrier, cdead, tform, win, nxt, strict, gone in itertools.product(['t2', 'v2'], [True, False], sorted(FORMS), [0, 300, 900],
                                                                              [True, False], [0, 1], [False, True]):
            other = 'v2' if carrier == 't2' else 't2'
            if tform == 'held/none' and other[0] != 'v':
                continue
            m = H.model()
            m['channels'][1]['active'] = carrier
            st = {'fails': {carrier: 2 if cdead else 0, other: 0}, 'stats': {other: {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - win}}}
            cfg = dict(PROD, return_primary='never', fails_needed=2, online_strict=strict)
            if carrier == 't2':
                st['walk'] = {}
                m['tunnels'][1]['servers'] = ['s8']
                m['tunnels'][1]['other'] = []
            probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True, 'ready': 1.0},
                      carrier: {'ok': not cdead, 'ready': False if cdead else 1.0}, other: copy.deepcopy(FORMS[tform])}
            facts = {'ovpn_next': {'v1': True, 'v2': nxt}, 'sessions': 3}
            if gone:
                facts['gone'] = [other]  # a13-137 F10: the owner takes the other member away - never a move onto it
            act, _s = call('decide_lanes', m, st, probes, NOW, cfg, H.LANES, True, facts)
            n += 1
            if act.get('do') == 'switch':
                moves += 1
                if not ready_ok(probes.get(act.get('tunnel')), m, act.get('tunnel')):
                    bad.append(('lane', carrier, cdead, tform, win, nxt, strict, act.get('code')))
                if gone and act.get('tunnel') == other:
                    bad.append(('lane-gone', carrier, cdead, tform, win, nxt, strict, act.get('code')))
                why = no_bypass(apply(m, act))
                if why:
                    bad.append(('bypass', why))
        self.assertEqual(bad[:5], [], 'decisions %d moves %d violations %d' % (n, moves, len(bad)))
        self.assertGreater(moves, 10)

    def test_leave(self):
        bad, moves = [], 0
        for gone, tform, strict in itertools.product(['v1', 't1'], sorted(FORMS), [0, 1]):
            other = 't1' if gone == 'v1' else 'v1'
            if tform == 'held/none' and other[0] != 'v':
                continue
            m = H.model()
            m['channels'][0]['active'] = gone
            probes = {gone: {'ok': True, 'ready': 1.0}, other: copy.deepcopy(FORMS[tform])}
            act, _s = call('decide_leave', m, {'fails': {}, 'stats': {}}, probes, NOW, dict(PROD, online_strict=strict), H.LANES, True, {'ovpn_next': {'v1': True}},
                           [gone])
            if act.get('do') == 'switch':
                moves += 1
                if not ready_ok(probes.get(act.get('tunnel')), m, act.get('tunnel')):
                    bad.append(('leave', gone, tform, act.get('code')))
        self.assertEqual(bad, [])
        self.assertGreater(moves, 0)


    def test_tier(self):
        """a13-137 F3 (review C3): the provider reserve's lane moves (to the reserve: 574; home by steady answers: 575 why=steady) take
        the same criterion - every combination of the reserve's and the home member's probe forms and answer windows"""
        import test_ov_prov111 as PV
        bad, n, moves = [], 0, 0
        for rform, hform, win, on in itertools.product(sorted(FORMS), sorted(FORMS), [0, 200], [False, True]):
            if 'held' in (rform + hform):
                continue
            m, st, _pr = PV.PV6LaneAndSession.lane_world(None)
            probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': False, 'ready': False}, 'v2': {'ok': False, 'ready': False},
                      't3': copy.deepcopy(FORMS[rform]), 't5': copy.deepcopy(FORMS[hform]) if on else {'ok': False, 'ready': False}}
            now = 400
            if on:
                m = ov_model.switch_tier(m, 'l1', 't3')[0]
                m['channels'][1]['targets'] = {'set': 'set'}
                st = {'fails': {}, 'stats': {'t5': {'ok_since': now - win}}, 'prov': {'on': 'primary', 'lanes': {'l1': {'la': 't5', 'since': 100}}}}
            act, _s = call('ov_provctl_lane', m, st, probes, now, PV.CFG, {'set': {'return_after': 120}}, {}, None)
            n += 1
            if act and act.get('do') == 'tier':
                moves += 1
                forced = act.get('why') in ('off', 'reserve_dead')  # the LAN must leave a dead / removed reserve (kill switch holds it)
                if not forced and not ready_ok(probes.get(act.get('tunnel'))):
                    bad.append(('tier', rform, hform, win, on, act.get('why'), act.get('tunnel')))
        self.assertEqual(bad[:5], [], 'decisions %d moves %d violations %d' % (n, moves, len(bad)))
        self.assertGreater(moves, 20)

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_z_lua_twin_decides_the_same(self):
        """every decision of the enumeration replayed on the router's Lua controller: the same do / tunnel / code"""
        if not CALLS:
            self.test_pair()
            self.test_lane()
            self.test_leave()
            self.test_tier()
        # CI a13137-870d1e2e: the replay file is ~275 MB (50 000 decisions) - more than the CI slots' 128 MB /tmp tmpfs (ENOSPC); it is
        # written next to the tests (the CI tree is on disk)
        d = tempfile.mkdtemp(dir=str(HERE))
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, 'calls.json')
        with open(path, 'w') as f:
            for c in CALLS:  # JSON lines: the Lua driver decodes one call at a time (bounded memory)
                f.write(c + '\n')
        r = subprocess.run([LUA, str(HERE / 'ov_driver_online137.lua'), str(PKG / 'lua')], input=json.dumps({'op': 'replay', 'file': path}),
                           capture_output=True, text=True, encoding='utf-8', timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((out['n'], out['bad'], out['first'] or []), (len(CALLS), 0, []))


class Liveness(unittest.TestCase):
    """I-2: a carrier that dies while the other member has a fresh «yes» -> the LAN moves onto that member within K ticks. The walk is
    modelled: every repair attempt of the dead carrier fails (ov_ctl.after), an OpenVPN carrier has no untried host left after 3 attempts.
    Owner 13.12: online_strict 0 (the default) - at once after the death threshold, the bridge on or off, the pair and the lanes (the
    carrier's own protocol is walked BEHIND the move: test_walk_goes_on_behind); online_strict 1 - with the bridge off / in a lane the
    golden rule walks the carrier's own protocol first (CORE switching logic 27.11), bounded by that walk."""
    K = 60

    def walk(self, m, cid, carrier, other, st, cfg, manual=False, rform=None, lane=False):
        tries = 0
        for i in range(self.K):
            facts = {'ovpn_next': {'v1': True, 'v2': True}, 'sessions': 3}
            if ov_mode.is_ovpn(m, carrier):
                facts['ovpn_next'][carrier] = tries < 3
            if manual:
                facts['manual'] = {cid: carrier}
            probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True, 'ready': 1.0}}
            probes.update({carrier: {'ok': False, 'ready': False}, other: dict(rform or {'ok': True, 'ready': 1.0})})
            act, st = call('decide', m, st, probes, NOW + i, cfg, True, facts)
            if lane and act.get('do') == 'none':
                act, st = call('decide_lanes', m, st, probes, NOW + i, cfg, H.LANES, True, facts)
            if act.get('do') == 'switch' and act.get('tunnel') == other:
                self.last = (st, act, i)
                return i, no_bypass(apply(m, act))
            if act.get('do') in ('server', 'restart'):
                tries += act.get('tunnel') == carrier
                st = ov_ctl.after(st, act, False, NOW + i, cfg, m)
            st = ov_ctl.prune(st, NOW + i, cfg)
        return None, None

    def test_pair(self):
        bad, worst = [], {('on', 0): 0, ('off', 0): 0, ('on', 1): 0, ('off', 1): 0}
        for carrier, ret, bridge, manual, win, f0, strict, rform in itertools.product(
                ['t1', 'v1'], ['always', 'never'], ['on', 'off'], [False, True], [0, 60, 900], [0, 1, 2], [0, 1],
                [{'ok': True, 'ready': 1.0}, {'ok': True, 'ready': 119.0}, {'ok': True, 'judged': 'sites', 'web_age': 1, 'ready': 1.0},
                 {'ok': True, 'passive': True, 'ready': 1.0},  # a13-137 F4: ICMP blocked, alive by traffic, the sites fresh «yes»
                 {'ok': True, 'judged': 'sites', 'web_age': 9, 'ready': 30.0}]):  # F4: an old judge result, the map's «yes» fresh
            other = 'v1' if carrier == 't1' else 't1'
            m = H.model()
            m['channels'][0]['active'] = carrier
            if manual:
                m['channels'][0]['primary'] = carrier
            cfg = dict(PROD, return_primary=ret, return_after=60, bridge=bridge, online_strict=strict)
            st = {'fails': {carrier: f0, other: 0}, 'stats': {other: {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - win},
                                                              carrier: {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
            i, why = self.walk(m, 'c1', carrier, other, st, cfg, manual, rform)
            if i is None or why:
                bad.append((carrier, ret, bridge, manual, win, f0, strict, rform, why))
            else:
                worst[(bridge, strict)] = max(worst[(bridge, strict)], i)
        self.assertEqual(bad[:5], [], '%d scenarios without the LAN on the ready member' % len(bad))
        # the tick the threshold is reached (fails_needed 2) - at once: the bridge on, and owner 13.12 the default online_strict 0
        self.assertLessEqual(worst[('on', 0)], 2, worst)
        self.assertLessEqual(worst[('off', 0)], 2, worst)
        self.assertLessEqual(worst[('on', 1)], 2, worst)
        self.assertLessEqual(worst[('off', 1)], 12, worst)  # strict: the own protocol walked first (golden rule 27.11)
        self.assertGreater(worst[('off', 1)], worst[('off', 0)], worst)  # the setting really changes the order

    def test_lane(self):
        bad, worst = [], {0: 0, 1: 0}
        for carrier, win, strict, rform in itertools.product(['t2', 'v2'], [0, 300, 900], [0, 1],
                                                             [None, {'ok': True, 'passive': True, 'ready': 1.0}]):  # F4: passive + fresh yes
            other = 'v2' if carrier == 't2' else 't2'
            m = H.model()
            m['channels'][1]['active'] = carrier
            st = {'fails': {carrier: 0, other: 0}, 'stats': {other: {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - win}}}
            if carrier == 't2':
                m['tunnels'][1]['servers'] = ['s8']
                m['tunnels'][1]['other'] = []
                st['walk'] = {}
            i, why = self.walk(m, 'c2', carrier, other, st, dict(PROD, return_primary='never', fails_needed=2, online_strict=strict),
                               rform=rform, lane=True)
            if i is None or why:
                bad.append((carrier, win, strict, rform, why))
            else:
                worst[strict] = max(worst[strict], i)
        self.assertEqual(bad, [])
        self.assertLessEqual(worst[0], 2, worst)  # owner 13.12 default: at once
        self.assertLessEqual(worst[1], 12, worst)  # strict: the lane's own protocol first

    def test_walk_goes_on_behind(self):
        """owner 13.12: the default move does not end the walk - the dead carrier's own protocol is still walked behind the LAN
        (pair, bridge off: a bridge mark started by online_now; lane: lmove, the dead WireGuard member's next server)"""
        m = H.model()
        m['channels'][0]['active'] = 't1'
        cfg = dict(PROD, return_primary='never', bridge='off', online_strict=0)
        st = {'fails': {'t1': 0, 'v1': 0}, 'stats': {'v1': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
        i, why = self.walk(m, 'c1', 't1', 'v1', st, cfg)
        self.assertEqual((i is not None, why), (True, None))
        st, act, i = self.last
        self.assertEqual((act.get('bridge'), act.get('online'), act.get('code')), ('start', True, 'VPN-OWN-712'))  # F11: own code
        st = ov_ctl.after(st, act, True, NOW + i, cfg, m)
        self.assertEqual(st['bridge'].get('online'), True)
        m['channels'][0]['active'] = 'v1'
        walked = None
        for k in range(1, 30):
            probes = {'t1': {'ok': False, 'ready': False}, 'v1': {'ok': True, 'ready': 1.0}}
            a, st = call('decide', m, st, probes, NOW + i + k, cfg, True, {'ovpn_next': {'v1': True}, 'sessions': 3})
            self.assertNotEqual(a.get('do'), 'switch', a)  # the LAN stays on the live member while t1 is dead
            if a.get('do') == 'server' and a.get('tunnel') == 't1':
                walked = a
                break
            if a.get('do') in ('server', 'restart'):
                st = ov_ctl.after(st, a, False, NOW + i + k, cfg, m)
            st = ov_ctl.prune(st, NOW + i + k, cfg)
        self.assertIsNotNone(walked, 'the dead carrier t1 is not walked behind the move')
        # the lane: t2 (WireGuard) dies, v2 carries a fresh «yes" -> the lane moves, then t2's next server is tried behind it
        m = H.model()
        m['channels'][1]['active'] = 't2'
        lcfg = dict(PROD, return_primary='never', fails_needed=2, online_strict=0)
        st = {'fails': {'t2': 0, 'v2': 0}, 'stats': {'v2': {'ring': '1' * 20, 'rtt': 20, 'ok_since': NOW - 900}}}
        i, why = self.walk(m, 'c2', 't2', 'v2', st, lcfg, lane=True)
        self.assertEqual((i is not None, why), (True, None))
        st, act, i = self.last
        self.assertEqual(act.get('online'), True)
        st = ov_ctl.after(st, act, True, NOW + i, lcfg, m)
        m['channels'][1]['active'] = 'v2'
        walked = None
        for k in range(1, 30):
            probes = {'t1': {'ok': True, 'ready': 1.0}, 'v1': {'ok': True, 'ready': 1.0}, 't2': {'ok': False, 'ready': False},
                      'v2': {'ok': True, 'ready': 1.0}}
            facts = {'ovpn_next': {'v1': True, 'v2': True}, 'sessions': 3}
            a, st = call('decide', m, st, probes, NOW + i + k, lcfg, True, facts)
            if a.get('do') == 'none':
                a, st = call('decide_lanes', m, st, probes, NOW + i + k, lcfg, H.LANES, True, facts)
            self.assertNotEqual((a.get('do'), a.get('lane')), ('switch', True), a)
            if a.get('do') == 'server' and a.get('tunnel') == 't2':
                walked = a
                break
            st = ov_ctl.prune(st, NOW + i + k, lcfg)
        self.assertIsNotNone(walked, 'the dead lane member t2 is not walked behind the move')


class MapDeath(unittest.TestCase):
    """a13-137 F2 + F8 (reviews C2 / P1, C8 / P6): over every sequence of four full checks of one tunnel (sites forms x RX forms) -
    SAFETY: the map calls it dead only when the last DEAD_N checks in a row opened no site through it (DEAD_N + 1 when the last saw data
    arriving); LIVENESS: DEAD_N + 1 such checks in a row are always dead, whatever the RX window (none / quiet / traffic) says."""
    SITES = {'yes': {'ok': 4, 'net': 2, 'asked': 6}, 'part': {'ok': 1, 'net': 5, 'asked': 6}, 'net6': {'ok': 0, 'net': 6, 'asked': 6},
             'stub': {'ok': 0, 'net': 0, 'asked': 6}, 'mix': {'ok': 0, 'net': 3, 'asked': 6, 'dns': 2},
             'noaddr': {'ok': 0, 'net': 0, 'asked': 6, 'dns': 6}, 'few': {'ok': 0, 'net': 2, 'asked': 6, 'dns': 4}}
    FAIL = ('net6', 'stub', 'mix')  # at least SITE_QUORUM sites really tried, none opened
    RX = {'none': None, 'quiet': 0, 'traffic': 5000}

    def runs(self):
        ops, meta = [], []
        for n, seq in enumerate(itertools.product(sorted(self.SITES), repeat=4)):
            for rx in sorted(self.RX):
                key = 'k%d%s' % (n, rx)
                for i, f in enumerate(seq):
                    ops.append(['note', key, key, 's', 'i', 'full', self.SITES[f], self.RX[rx], i])
                ops.append(['dead', key, 'i'])
                meta.append((seq, rx))
        return ops, meta

    def test_safety_and_liveness(self):
        import test_ov_online137 as O
        ops, meta = self.runs()
        r = O.run_py_ops(ops)
        dead = [x for x, op in zip(r, ops) if op[0] == 'dead']
        bad = []
        for (seq, rx), d in zip(meta, dead):
            row = 0
            for f in reversed(seq):
                if f not in self.FAIL:
                    break
                row += 1
            need = ov_online.DEAD_N + (1 if self.RX[rx] is not None and self.RX[rx] >= 1024 else 0)
            if d and row < ov_online.DEAD_N:
                bad.append(('dead without %d failures in a row' % ov_online.DEAD_N, seq, rx))
            if row >= need and not d:
                bad.append(('alive after %d failures in a row' % row, seq, rx))
        self.assertEqual(bad[:5], [], len(bad))
        if LUA:
            self.assertEqual(O.norm(O.run_lua({'op': 'pure', 'ops': ops})), O.norm(r))


class Guard(unittest.TestCase):
    """I-4: the CI guard of the invariant (a change that removes the stamp, the gate or the defaults fails here)"""

    def src(self, rel):
        return (PKG / rel).read_text(encoding='utf-8')

    def test_daemons_stamp_every_probe_after_the_judge(self):
        py, lua = self.src('py/ov_main.py'), self.src('lua/ov_main.lua')
        i, j = py.index('probes = self.judge_tick(probes'), py.index('probes = self.online_tick(probes')
        self.assertLess(i, j)
        self.assertLess(j, py.index('probes = self.analog_step(model, probes'))  # before anything decides
        self.assertIn("probes = self.online_failed(probes)", py)  # no map = no move (Nano D6: a held member keeps stamp's form)
        self.assertIn("return {tid: (dict(p, ready=False) if isinstance(p, dict) and p.get('held') is not True else p) for tid, p in (probes or {}).items()}", py)
        i, j = lua.index('return self:judge_tick(probes'), lua.index('return self:online_tick(probes')
        self.assertLess(i, j)
        self.assertIn("probes=App.online_failed(probes)", lua)
        self.assertIn("for _,p in pairs(probes or {}) do if type(p)=='table' and p.held~=true then p.ready=false end end", lua)

    def test_controllers_refuse_a_move_without_ready(self):
        self.assertIn("if isinstance(p, dict) and 'ready' in p and not _num(p['ready']):", self.src('py/ov_ctl.py'))
        self.assertIn("if type(p)=='table' and p.ready~=nil and type(p.ready)~='number' then return false end", self.src('lua/ov_ctl.lua'))
        for p in ({'ok': True, 'ready': False}, {'ok': True, 'ready': None}, {'ok': True, 'ready': True}, {'ok': True, 'ready': 'x'}):
            self.assertFalse(ov_ctl._fresh_answer({'m': p}, 'm'), p)

    def test_owner_switch_only_on_a_fresh_yes(self):
        """a13-137 F5: both daemons check the map's fresh «yes» before the owner's «switch here» converges; the walk's wait form moves on
        the one criterion"""
        py, lua = self.src('py/ov_main.py'), self.src('lua/ov_main.lua')
        i = py.index('def cmd_switch(')
        body = py[i:py.index('def cmd_resume(')]
        self.assertLess(body.index('if not self.owner_fresh(model, tid):'), body.index("self.converge(m2, self.want(m2), 'switch'"))
        i = lua.index('function App:cmd_switch(')
        body = lua[i:lua.index('function App:cmd_resume(')]
        self.assertLess(body.index('if not self:owner_fresh(model,tid) then'), body.index("self:converge(m2,self:want(m2),'switch'"))
        self.assertIn("p.ok==true and Ctl._fresh_answer(probes,tid) and not (type(st.pending)", lua)

    def test_owner_defaults_and_no_openvpn_timing(self):
        self.assertEqual(ov_online.SETTINGS, {'online_carrier': 5, 'online_reserve': 15, 'online_sweep': 30, 'online_fresh': 120,
                                              'online_strict': 0})
        for k, v in ov_online.SETTINGS.items():
            self.assertEqual(ov_main.SETTINGS[k], v)
        for rel in ('py/ov_online.py', 'lua/ov_online.lua'):
            text = self.src(rel)
            for word in ('login_pace', 'login_gap', 'session_gap', 'unclean_pause', 'ovpn_hold', 'auth_backoff'):
                self.assertNotIn(word, text, rel)  # the OpenVPN timings are the owner's, never touched by the map

    def test_default_moves_at_once(self):
        """owner 13.12: the default is «move at once» (online_strict 0) everywhere - the map, the daemon, both controllers, the UCI
        name; the strict wait only on the owner's choice; the sweep is kept as a setting but not active yet"""
        self.assertEqual(ov_online.SETTINGS['online_strict'], 0)
        self.assertEqual(ov_main.SETTINGS['online_strict'], 0)
        self.assertEqual(ov_ctl.CFG['online_strict'], 0)
        self.assertIn('online_strict', ov_main.CTL_KEYS)
        self.assertIn('online_strict=0,', self.src('lua/ov_ctl.lua'))
        self.assertIn("M.SETTINGS={online_carrier=5,online_reserve=15,online_sweep=30,online_fresh=120,online_strict=0}",
                      self.src('lua/ov_online.lua'))
        self.assertIn("CTL_KEYS[#CTL_KEYS+1]='online_strict'", self.src('lua/ov_main.lua'))
        self.assertEqual(ov_online.UCI['online_strict'], 'online_strict')
        self.assertIn('online_strict', ov_main.App.PRODUCT_UCI)
        self.assertIs(ov_online.SWEEP_ACTIVE, False)
        self.assertIn('M.SWEEP_ACTIVE=false', self.src('lua/ov_online.lua'))
        self.assertNotIn('sweep_pick(', self.src('py/ov_main.py'))  # not wired in -137 (owner 13.12: netns first, on the stand)
        self.assertNotIn('sweep_pick(', self.src('lua/ov_main.lua'))


if __name__ == '__main__':
    unittest.main()
