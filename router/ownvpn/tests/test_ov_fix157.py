# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-157: a short loss of the uplink is recorded as cause wan. Replays the MT6000 episodes of 22, 24, 26 and 27.12.2026 (monotonic times of
its events.log) through the daemon's own App.say / nl_observe, not through ov_netlog.feed: the first try of this fix was green in feed()
while say() never passed the line on. Both twins."""
import unittest

import test_ov_netlog111 as T
from test_ov_netlog111 import C, W0

DOWN = [C('OWN-WAN-DOWN'), [['all_dead', False], ['rule', 'wan_down_no_verdict']]]
BACK = [C('OWN-WAN-BACK'), [['channel', 'c0']]]
DEAD = [C('OWN-PROBE-FAIL'), [['tunnel', 't1'], ['server', 's1']]]


def tick(now, ok, wan=None, **kw):
    return dict({'now': now, 'probes': {'t1': {'ok': ok}}, 'wan': wan}, **kw)


# (the last answer, VPN-OWN-060 said, the tick that opens, its WAN verdict, VPN-OWN-061 said, the answer), seconds from the field log
FIELD = {'22.12': (31.0, 37.8, 38.6, True, 46.5, 49.1), '24.12': (52.2, 57.0, 59.4, False, 81.2, 91.2),
         '26.12': (57.0, 62.8, 65.2, False, 76.4, 78.9), '27.12': (107.1, 114.9, 117.5, True, 123.2, 125.8)}


class A157(T.NL5App):
    def backs(self, name, ticks):
        out = []
        for twin, run in (('py', T.app_py), ('lua', T.lua)):
            if twin == 'lua' and T.LUA is None:
                continue
            c = self.case(name + '-' + twin, ticks=ticks, syslog='')
            said = run(c)['said']
            out.append([[f for f in x.split(' ') if f.split('=')[0] in ('cause', 'code', 'seconds')]
                        for x in said if x.startswith(C('OWN-NET-BACK') + ' ')])
        for x in out[1:]:
            self.assertEqual(x, out[0])
        return out[0]

    def one(self, name, ticks):
        r = self.backs(name, ticks)
        self.assertEqual(len(r), 1, r)
        return dict(f.split('=', 1) for f in r[0])

    def test_field_episodes(self):
        for day, (ok, down, opened, wan, back, answer) in FIELD.items():
            r = self.one(day, [tick(ok - 3, True), tick(ok, True, False), {'now': down, 'say': DOWN}, tick(opened, False, wan),
                               {'now': opened + 0.1, 'say': DEAD}, {'now': back, 'say': BACK}, tick(answer, True)])
            self.assertEqual((r['cause'], r['code']), ('wan', C('OWN-WAN-DOWN')), day)

    def test_a_dead_server_after_a_closed_outage_is_the_server(self):
        for n in (20, 50, 70):
            r = self.one('dead%d' % n, [tick(100, True, False), {'now': 100.5, 'say': DOWN}, {'now': 101.5, 'say': BACK}, tick(102, True),
                                        tick(105, True), tick(109, False, True), {'now': 110, 'say': DEAD}, tick(105 + n, True)])
            self.assertEqual(r['cause'], 'server', n)

    def test_a_lan_port_is_no_wan(self):
        r = self.one('lan', [tick(100, True), {'now': 101, 'klog': ['mt7530 mdio-bus:1f lan3: Link is Down']}, tick(104, False, True),
                             {'now': 105, 'say': DEAD}, tick(125, True)])
        self.assertEqual(r['cause'], 'server')

    def test_a_lan_port_inside_the_loss_is_no_wan_either(self):  # Codex round 2
        for port, want in (('lan3', 'server'), ('wan', 'wan')):
            r = self.one('in-' + port, [tick(100, True), tick(104, False, True), {'now': 105, 'klog': ['mt7530 mdio-bus:1f %s: Link is Down' % port]},
                                        {'now': 106, 'say': DEAD}, tick(125, True)])
            self.assertEqual(r['cause'], want, port)

    def said(self, name, ticks, code):
        out = []
        for twin, run in (('py', T.app_py), ('lua', T.lua)):
            if twin == 'py' or T.LUA is not None:
                out.append([x for x in run(self.case(name + '-' + twin, ticks=ticks, syslog=''))['said'] if x.startswith(C(code) + ' ')])
        for x in out[1:]:
            self.assertEqual(x, out[0])
        return out[0]

    def test_a_short_drop_names_the_uplink(self):
        t = [tick(100, True, False), {'now': 105, 'say': DOWN}, tick(106, False, True), tick(107.5, True)]
        r = self.said('blip', t, 'OWN-NET-BLIP')
        self.assertEqual((len(r), 'cause=wan' in r[0]), (1, True), r)
        r = self.said('blip-server', [tick(100, True), {'now': 101, 'say': DEAD}, tick(104, False, True), tick(106, True)], 'OWN-NET-BLIP')
        self.assertEqual((len(r), 'cause=' in r[0]), (1, False), r)

    def test_waiting_for_a_route_or_the_same_tenth_is_no_proof(self):
        wait = [C('OWN-WAN-WAIT'), [['seconds', 1]]]
        for n, first in (('wait', [tick(100, True), {'now': 104, 'say': wait}]),
                         ('tenth', [tick(99, True), {'now': 105.01, 'say': DOWN}, tick(105.04, True)])):
            r = self.one(n, first + [tick(109, False, True), {'now': 110, 'say': DEAD}, tick(125, True)])
            self.assertEqual(r['cause'], 'server', n)

    def test_the_steps_stay_in_time_order(self):
        def ob(a, b, wan=None):
            return {'mode': 'on', 'chans': {'c0': T.ch(a), 'c1': T.ch(b, carrier='t2', role='lane')}, 'wan': wan}
        steps = [{'op': 'step', 'now': 100.0, 'wall': W0, 'obs': ob(True, True)}, {'op': 'step', 'now': 102.0, 'wall': W0, 'obs': ob(False, True)},
                 {'op': 'feed', 'now': 102.2, 'code': DEAD[0], 'fields': DEAD[1]}, {'op': 'step', 'now': 102.5, 'wall': W0, 'obs': ob(True, True)},
                 {'op': 'feed', 'now': 103.5, 'code': DOWN[0], 'fields': DOWN[1]}, {'op': 'step', 'now': 106.0, 'wall': W0, 'obs': ob(True, False, True)}]
        r = T.unit_py(steps)
        for e in r['s']['open'].values():
            self.assertEqual([x[0] for x in e['steps']], sorted(x[0] for x in e['steps']))
        if T.LUA is not None:
            self.assertEqual(T._norm(T.lua({'op': 'unit', 'steps': steps})), T._norm(r))

    def test_two_channels_and_a_restart(self):
        def ob(a, b, wan=None):
            return {'mode': 'on', 'chans': {'c0': T.ch(a), 'c1': T.ch(b, carrier='t2', role='lane')}, 'wan': wan}
        steps = [{'op': 'step', 'now': 100.0, 'wall': W0, 'obs': ob(True, True, False)},
                 {'op': 'feed', 'now': 105.0, 'code': DOWN[0], 'fields': DOWN[1]},
                 {'op': 'step', 'now': 107.0, 'wall': W0, 'obs': ob(False, False, True)},
                 {'op': 'step', 'now': 120.0, 'wall': W0, 'obs': ob(True, True)}]
        r = T.unit_py(steps)
        self.assertEqual([e[1]['cause'] for e in r['r'][3]], ['wan', 'wan'])
        if T.LUA is not None:
            self.assertEqual(T._norm(T.lua({'op': 'unit', 'steps': steps})), T._norm(r))
        self.assertNotIn('wl', T.N.clean(r['s']))  # a new daemon process starts without the old line


# only this file's tests: the inherited ones run in test_ov_netlog111
for _n in [n for n in dir(T.NL5App) if n.startswith('test')]:
    setattr(A157, _n, None)
