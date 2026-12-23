# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 stick week (owner 01.12 ~16:05 «через неделю дам флешку на анализ ... особенно потеря интернета»; ~16:15 «В
Telegram - вариант: ТОЛЬКО когда исчезает интернет»): the internet-loss recorder ov_netlog and its App part.
  NL-1  shared unit cases (step / feed / tell / clean / view): an episode opens after OPEN_S s without an answer (its start = the last
        answer), ends at the first answer; shorter than net_min_s = a blip; the steps (head + tail, 'more'); the WAN time; the gap; the
        handover to GL; a removed channel; the day counters and the daily summary; the Telegram budget folds - both twins alike
  NL-2  the cause precedence (gl > wan > user > auth > provider > all-dead > kernel > server > dns > restart > unknown)
  NL-3  the kernel line kinds, the cleaning of secrets (nothing secret-like survives), the syslog excerpt filter, the rate limits
  NL-4  the flash history (8 days, 600 rows) and the journal fields of every record - both twins alike
  NL-5  the App: a loss -> VPN-OWN-669, VPN-OWN-670 with tell=<id> and ONE Telegram notice 'net-loss'; a blip -> VPN-OWN-676 and no
        notice; over the hourly budget -> held, then ONE fold notice VPN-OWN-672 'a-b' (nothing lost); a syslog excerpt (VPN-OWN-674 +
        cleaned `syslog` lines); a kernel line (VPN-OWN-673); the mode leaving «on» ends the episode (end=gl); core.json 'net';
        netloss.json / netloss-hist.json written; the first daemon of a boot says VPN-OWN-675 (clean stop / pstore tail) - both twins alike
  NL-6  the recorder never decides: the tick's probes and the controller state are not changed; a broken recorder never breaks a tick
Python is the reference; the Lua twin must answer alike."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str((PKG / 'py').resolve()))
import ov_codes  # noqa: E402
import ov_exec  # noqa: E402
import ov_main  # noqa: E402
import ov_netlog as N  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
W0 = 1800000000  # 2027-01-15 08:00 UTC


def _norm(x):
    """the twins' JSON alike: an empty list / object = {} (lua-cjson cannot tell them), a null value = no key"""
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_norm(v) for v in x] if x else {}
    return x


def _live(x):
    """the live values of the test host (MemAvailable, the load) are masked: the twins read them at different moments"""
    if isinstance(x, str):
        return re.sub(r'\b(mem|load)=[0-9]+', r'\1=N', x)
    if isinstance(x, list):
        return [_live(v) for v in x]
    if isinstance(x, dict):
        return {k: ('N' if k in ('mem', 'load') and v is not None else _live(v)) for k, v in x.items()}
    return x


def lua(case):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_netlog111.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def ch(ok, carrier='t1', server='s1', proto='wg', role='pair'):
    return {'role': role, 'carrier': carrier, 'server': server, 'proto': proto, 'ok': ok}


def obs(ok, wan=None, mem=300000, load=12, **kw):
    o = {'mode': 'on', 'chans': {'c0': ch(ok, **kw)}, 'wan': wan, 'bridge': None, 'route': True, 'link': True, 'mem': mem, 'load': load,
         'ct': 800, 'last': 'VPN-OWN-664', 'boot': 'bootB-0123456789'}
    return o


def F(*pairs):
    return [list(p) for p in pairs]


# NL-1: a loss of 41.3 s with steps, a blip of 4 s, a WAN episode, the handover to GL, a removed lane, the day change, the budget
UNIT = [
    {'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True), 'cfg': {'min_s': 10}},
    {'op': 'step', 'now': 101.0, 'wall': W0 + 101, 'obs': obs(True)},
    {'op': 'step', 'now': 102.0, 'wall': W0 + 102, 'obs': obs(False)},
    {'op': 'feed', 'now': 102.5, 'code': C('OWN-PROBE-FAIL'), 'fields': F(('tunnel', 't1'), ('server', 's1'))},  # no episode yet: a PRE line
    {'op': 'step', 'now': 103.0, 'wall': W0 + 103, 'obs': obs(False)},
    {'op': 'step', 'now': 104.0, 'wall': W0 + 104, 'obs': obs(False, mem=250000, load=180)},  # 3 s since the last answer: opens
    {'op': 'feed', 'now': 104.2, 'code': C('OWN-PROBE-FAIL'), 'fields': F(('tunnel', 't1'), ('server', 's1'), ('rtt', 1.5))},
    {'op': 'feed', 'now': 105.0, 'code': C('OWN-SERVER-CHANGE'), 'fields': F(('tunnel', 't1'), ('server', 's2'), ('to', None))},
    {'op': 'feed', 'now': 106.0, 'code': C('OWN-NET-LOST'), 'fields': F(('channel', 'c0'))},  # its own code: never a step
    {'op': 'feed', 'now': 107.0, 'code': C('OWN-SETTING-SAVED'), 'fields': F(('key', 'tg_max_hour'))},  # a user class, later than server
    {'op': 'feed', 'now': 108.0, 'code': C('OWN-OVPN-HOST-TRY'), 'fields': F(('tunnel', 'o1'), ('server', 'h3'), ('password', 'x' * 40))},
    {'op': 'step', 'now': 110.0, 'wall': W0 + 110, 'obs': obs(False, wan=True)},
    {'op': 'feed', 'now': 141.0, 'code': C('OWN-TRANSITION'), 'fields': F(('kind', 'server-change'), ('channel', 'c0'), ('tried', 4),
                                                                         ('seconds', '38.0'))},
    {'op': 'feed', 'now': 141.0, 'code': C('OWN-TRANSITION'), 'fields': F(('kind', 'server-change'), ('channel', 'c9'), ('tried', 9))},
    {'op': 'step', 'now': 142.3, 'wall': W0 + 142, 'obs': obs(True, server='s2')},  # ends: 101.0 .. 142.3 = 41.3 s
    {'op': 'tell', 'now': 142.3, 'cap': 1},
    {'op': 'step', 'now': 143.0, 'wall': W0 + 143, 'obs': obs(False, server='s2')},
    {'op': 'step', 'now': 146.5, 'wall': W0 + 146, 'obs': obs(False, server='s2')},  # opens (3.5 s)
    {'op': 'step', 'now': 147.0, 'wall': W0 + 147, 'obs': obs(True, server='s2')},  # 4.0 s: a blip
    {'op': 'step', 'now': 148.0, 'wall': W0 + 148, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 151.0, 'wall': W0 + 151, 'obs': obs(False, wan=False)},  # opens
    {'op': 'step', 'now': 152.0, 'wall': W0 + 152, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 155.0, 'wall': W0 + 155, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 158.0, 'wall': W0 + 158, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 160.0, 'wall': W0 + 160, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 168.0, 'wall': W0 + 168, 'obs': obs(False, wan=False)},  # a slow tick of 8 s: observed (rc3, < OBS_GAP)
    {'op': 'step', 'now': 171.0, 'wall': W0 + 171, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 174.0, 'wall': W0 + 174, 'obs': obs(False, wan=False)},
    {'op': 'step', 'now': 175.0, 'wall': W0 + 175, 'obs': obs(True)},  # the WAN episode ends: 147 .. 175
    {'op': 'tell', 'now': 175.0, 'cap': 1},  # the budget (1 an hour) is spent: held
    {'op': 'state'},
    {'op': 'step', 'now': 176.0, 'wall': W0 + 176, 'obs': obs(True)},
    {'op': 'step', 'now': 180.0, 'wall': W0 + 180, 'obs': obs(False)},
    {'op': 'step', 'now': 190.0, 'wall': W0 + 190, 'obs': {'mode': 'off'}},  # the LAN went to GL: ends (end=gl), trackers cleared
    {'op': 'step', 'now': 191.0, 'wall': W0 + 191, 'obs': obs(False)},  # back on, no answer yet: nothing opens (unknown history)
    {'op': 'step', 'now': 199.0, 'wall': W0 + 199, 'obs': obs(False)},
    {'op': 'view', 'obs': obs(False)},
    {'op': 'tell', 'now': 3800.0, 'cap': 1},  # an hour later: ONE notice for both held episodes
    {'op': 'step', 'now': 3801.0, 'wall': W0 + 86400, 'obs': {'mode': 'on', 'chans': {'c0': ch(True), 'c1': ch(True, carrier='t2', role='lane')}}},
    {'op': 'step', 'now': 3802.0, 'wall': W0 + 86401, 'obs': {'mode': 'on', 'chans': {'c0': ch(True), 'c1': ch(False, carrier='t2', role='lane')}}},
    {'op': 'step', 'now': 3806.0, 'wall': W0 + 86405, 'obs': {'mode': 'on', 'chans': {'c0': ch(True), 'c1': ch(False, carrier='t2', role='lane')}}},
    {'op': 'step', 'now': 3807.0, 'wall': W0 + 86406, 'obs': {'mode': 'on', 'chans': {'c0': ch(True)}}},  # the lane is removed: end=off
    {'op': 'clean', 'x': {'v': 1, 'seq': 9, 'told': 3, 'open': {'c0': {'id': 9, 'u0': 5.5, 'from': {'t': 't1'}, 'steps': {}, 'cz': []},
                                                                 'bad': {'id': 'x'}, 'c 1': {'id': 2, 'u0': 1, 'from': {}}},
                          'items': [{'id': 1}, 'junk'], 'blips': [[1, 2, 'c0'], [1]], 'trk': {'c0': {'ok': 5, 't': 'x'}},
                          'tg': [1, 'a'], 'days': {'2027-01-15': {'c0': [1, 2, 3, 4, 5], 'c1': [1]}, 'bad': {}}, 'day': '2027-01-15'}},
    {'op': 'clean', 'x': {'v': 2, 'seq': 5}},
]


def unit_py(steps):
    s = N.new()
    r = []
    for st in steps:
        if st['op'] == 'step':
            r.append(json.loads(json.dumps(N.step(s, st['now'], st['wall'], st.get('obs'), st.get('cfg')))))
        elif st['op'] == 'feed':
            r.append(N.feed(s, st['now'], st['code'], st['fields']))
        elif st['op'] == 'tell':
            r.append(N.tell(s, st['now'], st['cap']))
        elif st['op'] == 'clean':
            s = N.clean(st['x'])
            r.append(json.loads(json.dumps(s)))
        elif st['op'] == 'state':
            r.append(json.loads(json.dumps(s)))
        elif st['op'] == 'view':
            r.append(N.view(s, st['obs']))
        elif st['op'] == 'boot_open':
            r.append(N.boot_open(s, st['prev'], st['stop'], st['boot']))
    return {'r': r, 's': json.loads(json.dumps(s))}


class NL1Unit(unittest.TestCase):
    def test_episodes(self):
        out = unit_py(UNIT)
        r = out['r']
        self.assertEqual(r[2], [])
        self.assertFalse(r[3])  # no open episode: no step yet (a13-143: kept as a PRE line, the episode takes it when it opens)
        lost = r[5]
        self.assertEqual([e[0] for e in lost], ['lost'])
        self.assertEqual(lost[0][1]['u0'], 101.0)
        self.assertEqual(lost[0][1]['w0'], W0 + 101)
        back = r[14]
        self.assertEqual([e[0] for e in back], ['back'])
        ep = back[0][1]
        self.assertEqual(ep['ds'], 413)
        self.assertEqual(ep['end'], 'answer')
        self.assertEqual(ep['to'], {'t': 't1', 's': 's2', 'p': 'wg'})
        self.assertEqual(ep['tried'], 4)  # the 203 of its channel (4) beats the counted attempts (2); the c9 one is not its own
        self.assertEqual(ep['cause'], 'user')
        self.assertEqual(ep['code'], C('OWN-SETTING-SAVED'))
        self.assertEqual(ep['mem'], 250000)
        self.assertEqual(ep['load'], 180)
        self.assertEqual([x[1] for x in ep['steps']], [C('OWN-PROBE-FAIL'), C('OWN-PROBE-FAIL'), C('OWN-SERVER-CHANGE'),
                                                     C('OWN-SETTING-SAVED'), C('OWN-OVPN-HOST-TRY'), C('OWN-TRANSITION')])
        self.assertEqual((ep['steps'][0][0], ep['steps'][1][0]), (15, 32))  # a13-143: the PRE line 102.5 - 101.0; 104.2 - 101.0
        self.assertNotIn('x' * 32, json.dumps(ep))  # a secret-like field is never a step field
        self.assertEqual(r[15], [1, 1, 1])
        self.assertEqual([e[0] for e in r[18]], ['blip'])
        wan_ep = r[28][0][1]
        self.assertEqual(wan_ep['cause'], 'wan')
        self.assertEqual(wan_ep['wan_s'], 27)  # rc3: the slow tick's WAN verdict covers its 8 s; a13-143: + the PRE tick 148 (1) and the
        # opening tick 151 (3) - 147 .. 174 under a WAN-down verdict (was 23: the two ticks before the episode opened were dropped)
        self.assertEqual(wan_ep['gap_s'], 0)
        self.assertIsNone(r[29])  # held by the budget
        st = r[30]
        self.assertEqual(st['told'], 1)
        self.assertEqual(st['blips'], [[W0 + 141, 47, 'c0']])
        gl = r[33]
        self.assertEqual(gl[0][1]['end'], 'gl')
        self.assertEqual(gl[0][1]['cause'], 'gl')
        self.assertIsNone(gl[0][1]['to'])
        self.assertEqual(r[34], [])
        self.assertEqual(r[35], [])  # no answer since the mode came back: nothing opens
        self.assertEqual(r[36], {'ok': {'c0': 0}, 'lost': {}})
        self.assertEqual(r[37], [3, 4, 2])  # the fold: episodes 3 (WAN) and 4 (GL); 2 was a blip
        day = r[38]
        self.assertEqual(day[0][0], 'day')
        self.assertEqual(day[0][1], '2027-01-15')
        self.assertEqual(day[0][2]['c0'][2], 3)  # three losses that day, one blip
        self.assertEqual(day[0][2]['c0'][4], 1)
        self.assertEqual([e[0] for e in r[41]], ['back'])
        self.assertEqual(r[41][0][1]['end'], 'off')
        self.assertEqual(r[41][0][1]['role'], 'lane')
        cl = r[42]
        self.assertEqual(sorted(cl['open']), ['c0'])
        self.assertEqual(cl['open']['c0']['steps'], [])
        self.assertEqual(cl['trk'], {'c0': {'ok': 5, 't': None}})
        self.assertEqual(sorted(cl['days']['2027-01-15']), ['c0'])
        self.assertEqual(r[43]['seq'], 0)

    def rc3(self, steps):
        out = unit_py(steps)
        if LUA is not None:
            self.assertEqual(_norm(lua({'op': 'unit', 'steps': steps})), _norm(out))
        return out['r']

    def test_rc3_short_loss_in_one_slow_tick_is_a_blip(self):
        """stand -111 rc2 02:28 (tgloss111 T2): a 6 s cut fell into ONE slow tick without an answer (probes to their timeout + the WAN
        check outside the VPN), the next tick answered - no blip was recorded. rc3: the answer after a tick without one, with the last
        answer >= OPEN_S s old, opens and ends the episode in that tick (a blip here) - both twins alike"""
        r = self.rc3([{'op': 'step', 'now': 3330.0, 'wall': W0 + 3330, 'obs': obs(True), 'cfg': {'min_s': 10}},
                      {'op': 'step', 'now': 3332.0, 'wall': W0 + 3332, 'obs': obs(False, wan=False), 'cfg': {'min_s': 10}},  # 2 s: no open yet
                      {'op': 'step', 'now': 3339.0, 'wall': W0 + 3339, 'obs': obs(True), 'cfg': {'min_s': 10}},
                      {'op': 'state'}])
        self.assertEqual(r[1], [])
        self.assertEqual([e[0] for e in r[2]], ['lost', 'blip'])
        self.assertEqual((r[2][1][1]['u0'], r[2][1][1]['ds']), (3330.0, 90))
        self.assertEqual(r[3]['blips'], [[W0 + 3330, 90, 'c0']])
        self.assertNotIn('f', r[3]['trk']['c0'])
        # a longer late find is a loss (>= net_min_s)
        r = self.rc3([{'op': 'step', 'now': 10.0, 'wall': W0 + 10, 'obs': obs(True)},
                      {'op': 'step', 'now': 12.0, 'wall': W0 + 12, 'obs': obs(False)},
                      {'op': 'step', 'now': 24.0, 'wall': W0 + 24, 'obs': obs(True)}])
        self.assertEqual([e[0] for e in r[2]], ['lost', 'back'])
        self.assertEqual(r[2][1][1]['ds'], 140)

    def test_rc3_no_spurious_episode(self):
        """T1 worry (spurious losses on a working channel): one probe without an answer between two normal ticks (1 s apart) is no
        episode and no blip; a channel with no answer since the start opens nothing; the flag of a failed tick goes with the next answer"""
        r = self.rc3([{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True)},
                      {'op': 'step', 'now': 101.0, 'wall': W0 + 101, 'obs': obs(False)},
                      {'op': 'step', 'now': 102.0, 'wall': W0 + 102, 'obs': obs(True)},
                      {'op': 'step', 'now': 103.2, 'wall': W0 + 103, 'obs': obs(False)},
                      {'op': 'step', 'now': 104.4, 'wall': W0 + 104, 'obs': obs(False)},
                      {'op': 'step', 'now': 104.9, 'wall': W0 + 104, 'obs': obs(True)},  # 2.9 s since the last answer: nothing
                      {'op': 'state'}])
        self.assertEqual(r[0:6], [[], [], [], [], [], []])
        self.assertEqual(r[6]['items'], [])
        self.assertEqual(r[6]['blips'], [])
        self.assertNotIn('f', r[6]['trk']['c0'])
        r = self.rc3([{'op': 'step', 'now': 1.0, 'wall': W0 + 1, 'obs': obs(False)},
                      {'op': 'step', 'now': 9.0, 'wall': W0 + 9, 'obs': obs(True)}])
        self.assertEqual(r, [[], []])  # unknown history: never found late either

    def test_rc3b_planned_switch_no_spurious_episode(self):
        """rc3b (coordinator 02.12 morning, «no spurious episode on transient probe misses during a planned switch»): the channel moved to
        another carrier (return to the primary, the bridge, a server / protocol change) and ONE slow tick of the new carrier gave no answer
        (its own start: handshake / first ping) - no found-late episode, no blip; the same single slow miss on the SAME carrier is a blip
        (676, T2); a miss of >= OPEN_S s seen by a tick of its own opens even across a switch (a real loss is never hidden) - both twins"""
        r = self.rc3([{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True, carrier='t1')},
                      {'op': 'step', 'now': 101.5, 'wall': W0 + 101, 'obs': obs(False, carrier='t2')},  # switched, one slow miss
                      {'op': 'step', 'now': 107.0, 'wall': W0 + 107, 'obs': obs(True, carrier='t2')},
                      {'op': 'state'}])
        self.assertEqual(r[0:3], [[], [], []])
        self.assertEqual((r[3]['items'], r[3]['blips'], r[3]['open']), ([], [], {}))
        self.assertEqual(r[3]['trk']['c0'].get('c'), 't2')
        self.assertNotIn('f', r[3]['trk']['c0'])
        cl = N.clean(json.loads(json.dumps(r[3])))
        self.assertEqual(cl['trk']['c0'].get('c'), 't2')
        # the same pattern on the same carrier = a short loss found late (the stand's 6 s cut, T2)
        r = self.rc3([{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True, carrier='t1')},
                      {'op': 'step', 'now': 101.5, 'wall': W0 + 101, 'obs': obs(False, carrier='t1')},
                      {'op': 'step', 'now': 107.0, 'wall': W0 + 107, 'obs': obs(True, carrier='t1')}])
        self.assertEqual([e[0] for e in r[2]], ['lost', 'blip'])
        # a real loss across a switch: the tick of its own after >= OPEN_S s opens it (never hidden by rc3b)
        r = self.rc3([{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True, carrier='t1')},
                      {'op': 'step', 'now': 104.0, 'wall': W0 + 104, 'obs': obs(False, carrier='t2')},
                      {'op': 'step', 'now': 125.0, 'wall': W0 + 125, 'obs': obs(True, carrier='t2')}])
        self.assertEqual([e[0] for e in r[1]], ['lost'])
        self.assertEqual([e[0] for e in r[2]], ['back'])
        self.assertEqual((r[2][0][1]['u0'], r[2][0][1]['ds'], r[2][0][1]['to']['t']), (100.0, 250, 't2'))

    def test_rc3_slow_ticks_of_a_wan_cut_say_wan(self):
        """stand -111 rc2 02:29 (tgloss111 T3): a 90 s WAN cut, ticks ~7.7 s apart during the cut (probes to timeout + the WAN check)
        -> cause 'restart' (gap_s 69, wan_s 36). rc3: a slow tick observed its whole pause -> cause 'wan', gap_s 0; a stalled tick
        (> OBS_GAP) and the pause across a daemon restart (obs fresh) are not observed - both twins alike"""
        steps = [{'op': 'step', 'now': 3399.9, 'wall': W0 + 3400, 'obs': obs(True)},
                 {'op': 'step', 'now': 3402.0, 'wall': W0 + 3402, 'obs': obs(False, wan=False)}]
        t = 3402.0
        for _ in range(11):
            t += 8.0
            steps.append({'op': 'step', 'now': t, 'wall': W0 + int(t), 'obs': obs(False, wan=False)})
        steps.append({'op': 'step', 'now': 3492.7, 'wall': W0 + 3493, 'obs': obs(True)})
        r = self.rc3(steps)
        ep = r[-1][0][1]
        self.assertEqual((r[-1][0][0], ep['cause'], ep['gap_s'], ep['code']), ('back', 'wan', 0, C('OWN-WAN-DOWN')))
        self.assertEqual(ep['ds'], 928)
        self.assertGreaterEqual(ep['wan_s'] * 20, ep['ds'])
        stall = self.rc3([{'op': 'step', 'now': 10.0, 'wall': W0 + 10, 'obs': obs(True)},
                          {'op': 'step', 'now': 14.0, 'wall': W0 + 14, 'obs': obs(False)},  # opens
                          {'op': 'step', 'now': 54.0, 'wall': W0 + 54, 'obs': obs(False)},  # a stalled tick of 40 s
                          {'op': 'step', 'now': 55.0, 'wall': W0 + 55, 'obs': obs(True)}])
        ep = stall[-1][0][1]
        self.assertEqual((ep['gap_s'], ep['cause']), (39, 'restart'))
        o = obs(False, wan=False)
        o['fresh'] = True
        fr = self.rc3([{'op': 'step', 'now': 10.0, 'wall': W0 + 10, 'obs': obs(True)},
                       {'op': 'step', 'now': 14.0, 'wall': W0 + 14, 'obs': obs(False)},  # opens
                       {'op': 'step', 'now': 24.0, 'wall': W0 + 24, 'obs': o},  # a new daemon 10 s later: not observed, no WAN time
                       {'op': 'step', 'now': 26.0, 'wall': W0 + 26, 'obs': obs(True)}])
        ep = fr[-1][0][1]
        self.assertEqual((ep['gap_s'], ep['wan_s'], ep['ds'], ep['cause']), (9, 0, 160, 'restart'))

    def test_rc3_one_cut_one_message(self):
        """tgloss111 T3/T4: ONE cut of the internet = one episode per channel (the pair c1 AND the lane c2 lose their carriers) and
        exactly ONE Telegram notice - for the pair's episode (contract §3: a lane episode is never told on its own; the product shows it
        inside the pair's message); a lane-only loss is never told - both twins alike"""
        def two(ok1, ok2, wan=None):
            return {'mode': 'on', 'chans': {'c1': ch(ok1), 'c2': ch(ok2, carrier='t2', server='s62', role='lane')}, 'wan': wan,
                    'bridge': None, 'route': True, 'link': True, 'mem': 1, 'load': 1, 'ct': 1, 'last': None, 'boot': 'b'}
        steps = [{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': two(True, True)},
                 {'op': 'step', 'now': 104.0, 'wall': W0 + 104, 'obs': two(False, False, False)},
                 {'op': 'step', 'now': 190.0, 'wall': W0 + 190, 'obs': two(False, False, False)},
                 {'op': 'step', 'now': 192.8, 'wall': W0 + 192, 'obs': two(True, True)},
                 {'op': 'tell', 'now': 192.8, 'cap': 6},
                 {'op': 'tell', 'now': 193.0, 'cap': 6},
                 {'op': 'step', 'now': 300.0, 'wall': W0 + 300, 'obs': two(True, False)},
                 {'op': 'step', 'now': 304.0, 'wall': W0 + 304, 'obs': two(True, False)},
                 {'op': 'step', 'now': 330.0, 'wall': W0 + 330, 'obs': two(True, True)},
                 {'op': 'tell', 'now': 330.0, 'cap': 6}]
        r = self.rc3(steps)
        self.assertEqual(sorted((e[0], e[1]['ch'], e[1]['role']) for e in r[1]), [('lost', 'c1', 'pair'), ('lost', 'c2', 'lane')])
        self.assertEqual(sorted((e[0], e[1]['ch']) for e in r[3]), [('back', 'c1'), ('back', 'c2')])
        pair_id = [e[1]['id'] for e in r[3] if e[1]['ch'] == 'c1'][0]
        self.assertEqual(r[4], [pair_id, pair_id, 1])  # ONE notice: the pair's episode
        self.assertIsNone(r[5])  # the lane's episode is never told on its own
        self.assertEqual([(e[0], e[1]['role']) for e in r[8]], [('back', 'lane')])
        self.assertIsNone(r[9])  # a lane-only loss: no notice

    def test_a143_short_wan_drop_before_the_open_says_wan(self):
        """a13-143 (MT3000 field log 19.12.2026 03:21, version -142): the uplink apclix0 dropped for ~20 s; VPN-OWN-060 .. 061 in the
        journal, but VPN-OWN-670 said cause=unknown wan_s=0 (seconds=22.5). The episode starts at the last answer yet opens only at the
        tick >= OPEN_S s later: the first tick without an answer (1.5 s after it) gave the WAN-down verdict and the daemon said 060 then
        (note_once: ONCE per WAN outage) - both were dropped, and the opening slow tick's own verdict too. Now the PRE facts (the
        verdicts, the lines said since the last answer) belong to the episode: cause wan, code 060, wan_s 10 - both twins alike"""
        steps = [{'op': 'step', 'now': 1000.0, 'wall': W0 + 1000, 'obs': obs(True), 'cfg': {'min_s': 10}},
                 {'op': 'step', 'now': 1001.5, 'wall': W0 + 1001, 'obs': obs(False, wan=False), 'cfg': {'min_s': 10}},  # 1.5 s: no open
                 {'op': 'feed', 'now': 1001.6, 'code': C('OWN-WAN-DOWN'), 'fields': F(('all_dead', False), ('password', 'x' * 40))},
                 {'op': 'state'},
                 {'op': 'step', 'now': 1009.0, 'wall': W0 + 1009, 'obs': obs(False, wan=False), 'cfg': {'min_s': 10}},  # opens (slow tick)
                 {'op': 'step', 'now': 1016.5, 'wall': W0 + 1016, 'obs': obs(False, wan=True), 'cfg': {'min_s': 10}},  # the WAN is back
                 {'op': 'feed', 'now': 1016.6, 'code': C('OWN-WAN-BACK'), 'fields': F(('channel', 'c0'))},
                 {'op': 'step', 'now': 1022.5, 'wall': W0 + 1022, 'obs': obs(True), 'cfg': {'min_s': 10}},  # the tunnel answers again
                 {'op': 'state'}]
        r = self.rc3(steps)
        self.assertFalse(r[2])  # no episode yet: kept as a PRE line, no step
        self.assertEqual([x['c'] for x in r[3]['pre']], [C('OWN-WAN-DOWN')])
        self.assertNotIn('x' * 32, json.dumps(r[3]))  # a secret-like field never reaches the state file
        self.assertEqual(r[3]['trk']['c0'].get('pw'), 2)
        self.assertEqual([e[0] for e in r[4]], ['lost'])
        ep = r[7][0][1]
        self.assertEqual((r[7][0][0], ep['ds'], ep['cause'], ep['code'], ep['wan_s']), ('back', 225, 'wan', C('OWN-WAN-DOWN'), 10))
        self.assertEqual([x[1] for x in ep['steps']], [C('OWN-WAN-DOWN'), C('OWN-WAN-BACK')])
        self.assertEqual(ep['steps'][0][0], 16)  # 1001.6 - 1000.0
        self.assertNotIn('pre', r[8])
        self.assertNotIn('pw', r[8]['trk']['c0'])
        # the verdicts alone (060 said in an earlier outage): the PRE tick + the opening tick count -> 7 of 10 s (was 3: unknown)
        r = self.rc3([{'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': obs(True)},
                      {'op': 'step', 'now': 101.0, 'wall': W0 + 101, 'obs': obs(False, wan=False)},
                      {'op': 'step', 'now': 104.0, 'wall': W0 + 104, 'obs': obs(False, wan=False)},
                      {'op': 'step', 'now': 107.0, 'wall': W0 + 107, 'obs': obs(False, wan=False)},
                      {'op': 'step', 'now': 110.0, 'wall': W0 + 110, 'obs': obs(True)}])
        ep = r[4][0][1]
        self.assertEqual((ep['ds'], ep['wan_s'], ep['cause']), (100, 7, 'wan'))
        # a channel that answers again before OPEN_S: nothing opens, the PRE line and facts go with the answer
        r = self.rc3([{'op': 'step', 'now': 200.0, 'wall': W0 + 200, 'obs': obs(True)},
                      {'op': 'step', 'now': 201.0, 'wall': W0 + 201, 'obs': obs(False, wan=False)},
                      {'op': 'feed', 'now': 201.5, 'code': C('OWN-PROBE-FAIL'), 'fields': F(('tunnel', 't1'))},
                      {'op': 'step', 'now': 202.0, 'wall': W0 + 202, 'obs': obs(True)},
                      {'op': 'feed', 'now': 202.5, 'code': C('OWN-PROBE-FAIL'), 'fields': F(('tunnel', 't1'))},  # nothing pending: dropped
                      {'op': 'state'}])
        self.assertEqual(r[0:5], [[], [], False, [], False])
        self.assertEqual((r[5]['items'], r[5]['blips'], r[5]['open']), ([], [], {}))
        self.assertNotIn('pre', r[5])
        self.assertEqual(r[5]['trk']['c0'], {'ok': 202.0, 't': 202.0, 'c': 't1'})

    def test_hold_keeps_the_episode(self):
        """stick week 2: the return to GL / the hold until GL's VPN answers keeps the LAN dark - the episode goes on through it and ends
        with end=gl only when the mode is off (GL carries the LAN); its duration includes the hold - both twins alike"""
        steps = [{'op': 'step', 'now': 10.0, 'wall': W0 + 10, 'obs': obs(True)},
                 {'op': 'step', 'now': 14.0, 'wall': W0 + 14, 'obs': obs(False)},
                 {'op': 'step', 'now': 20.0, 'wall': W0 + 20, 'obs': {'mode': 'restoring'}},
                 {'op': 'step', 'now': 200.0, 'wall': W0 + 200, 'obs': {'mode': 'restoring'}},
                 {'op': 'step', 'now': 250.0, 'wall': W0 + 250, 'obs': {'mode': 'off'}}]
        out = unit_py(steps)
        r = out['r']
        self.assertEqual(r[2], [])
        self.assertEqual(r[3], [])
        ep = r[4][0][1]
        self.assertEqual((r[4][0][0], ep['end'], ep['cause'], ep['ds']), ('back', 'gl', 'gl', 2400))
        if LUA is not None:
            self.assertEqual(_norm(lua({'op': 'unit', 'steps': steps})), _norm(out))

    def test_loss_across_a_reboot(self):
        """review B L1: a loss that spans a reboot / a power cut is ONE episode: from the last sign of life of the previous boot to the
        first answer of the pair in this boot, closed when the clock is synchronised (else after BOOT_WAIT by uptime), cause power
        (no clean stop) / reboot (a clean stop) - told like any loss; a daemon restart in the new boot keeps it pending - both twins"""
        prev = {'b': 'bootA-1234567', 'u': 5000, 'w': W0, 'net': 1}
        steps = [{'op': 'boot_open', 'prev': prev, 'stop': 'none', 'boot': 'bootB-7654321'},
                 {'op': 'step', 'now': 30.0, 'wall': 0, 'obs': obs(False)},
                 {'op': 'step', 'now': 45.0, 'wall': 0, 'obs': obs(True)},
                 {'op': 'clean', 'x': None},  # placeholder replaced below (a restart keeps the pending loss)
                 {'op': 'step', 'now': 60.0, 'wall': W0 + 1000, 'obs': obs(True)},
                 {'op': 'tell', 'now': 60.0, 'cap': 2},
                 {'op': 'boot_open', 'prev': {'b': 'x', 'w': 0}, 'stop': 'clean', 'boot': None},
                 {'op': 'boot_open', 'prev': dict(prev, net=0), 'stop': 'clean', 'boot': None},
                 {'op': 'step', 'now': 61.0, 'wall': W0 + 1001, 'obs': obs(True)},
                 {'op': 'step', 'now': 990.0, 'wall': 0, 'obs': obs(True)}]
        out0 = unit_py(steps[:3])
        steps[3] = {'op': 'clean', 'x': out0['s']}
        out = unit_py(steps)
        r = out['r']
        self.assertTrue(r[0])
        self.assertEqual(r[1], [])
        self.assertEqual(r[2], [])  # the first answer, the clock not synchronised yet: not closed
        self.assertEqual(r[3]['boot_ep']['u1'], 45.0)  # kept through a daemon restart
        ep = r[4][0][1]
        self.assertEqual((r[4][0][0], ep['cause'], ep['code'], ep['ds'], ep['w0'], ep['w1'], ep['approx']),
                         ('back', 'power', C('OWN-BOOT-PREV'), 9850, W0, W0 + 985, 600))
        self.assertEqual(r[5], [1, 1, 1])  # one message
        self.assertFalse(r[6])  # no sign of life: nothing to open
        self.assertTrue(r[7])
        self.assertEqual((r[8][0][0], r[8][0][1]['cause'], r[8][0][1]['ds'], r[8][0][1]['approx']), ('back', 'reboot', 10010, 0))  # synced: at once
        self.assertEqual(r[9], [])
        if LUA is not None:
            self.assertEqual(_norm(lua({'op': 'unit', 'steps': steps})), _norm(out))

    def test_provider_retired_or_rekeyed_server_is_the_cause(self):
        """VPN-OWN-681 (the provider took the server out of service) / 690 (changed its key) - class server, the code named (by number:
        the rows come with their own branch) - both twins"""
        for code in ('VPN-OWN-681', 'VPN-OWN-690', 'VPN-OWN-692'):  # + 692 the address changed (autopool-low)
            steps = [{'op': 'step', 'now': 10.0, 'wall': W0 + 10, 'obs': obs(True)},
                     {'op': 'step', 'now': 14.0, 'wall': W0 + 14, 'obs': obs(False)},
                     {'op': 'feed', 'now': 15.0, 'code': code, 'fields': F(('server', 's1'), ('reason', 'nxdomain'))},
                     {'op': 'step', 'now': 40.0, 'wall': W0 + 40, 'obs': obs(True, server='s2')}]
            out = unit_py(steps)
            ep = out['r'][3][0][1]
            self.assertEqual((ep['cause'], ep['code'], ep['steps'][0][1]), ('server', code, code))
            if LUA is not None:
                self.assertEqual(_norm(lua({'op': 'unit', 'steps': steps})), _norm(out))

    def test_steps_head_tail(self):
        s = N.new()
        N.step(s, 1, 0, obs(True))
        N.step(s, 5, 0, obs(False))
        for i in range(30):
            N.feed(s, 6 + i, C('OWN-PROBE-FAIL'), [['tunnel', 't%d' % i]])
        ep = s['open']['c0']
        self.assertEqual(len(ep['steps']), 24)
        self.assertEqual(ep['more'], 6)
        self.assertEqual(ep['steps'][11][2], 'tunnel=t11')
        self.assertEqual(ep['steps'][12][2], 'tunnel=t18')
        self.assertEqual(ep['steps'][-1][2], 'tunnel=t29')

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        self.assertEqual(_norm(lua({'op': 'unit', 'steps': UNIT})), _norm(unit_py(UNIT)))


def two(pair, lane):
    return {'mode': 'on', 'chans': {'c1': ch(pair), 'c2': ch(lane, carrier='t3', server='s9', role='lane')}, 'wan': True}


# a13-149 (self-audit 22.12 A2; matrices 148 / 148b r0-07, r0-13, r0-10): the pair c1 and the lane c2 are dark together
FOREIGN = [
    {'op': 'step', 'now': 100.0, 'wall': W0 + 100, 'obs': two(True, True)},
    {'op': 'step', 'now': 101.0, 'wall': W0 + 101, 'obs': two(False, False)},
    {'op': 'feed', 'now': 101.5, 'code': C('OWN-OVPN-AUTH-ACCOUNT'), 'fields': F(('lane', 'c2'), ('tunnel', 'v2'), ('retry_at', 160))},  # PRE
    {'op': 'step', 'now': 104.0, 'wall': W0 + 104, 'obs': two(False, False)},  # both episodes open
    {'op': 'feed', 'now': 104.5, 'code': C('OWN-OVPN-AUTH-ACCOUNT'), 'fields': F(('lane', 'c2'), ('tunnel', 'v2'), ('retry_at', 160))},
    {'op': 'feed', 'now': 105.0, 'code': C('OWN-ONLINE-MOVE'), 'fields': F(('channel', 'c2'), ('to', 't4'), ('lane', True))},
    {'op': 'feed', 'now': 105.5, 'code': C('OWN-SERVER-CHANGE'), 'fields': F(('tunnel', 't3'), ('server', 's8'), ('lane', 'c2'))},
    {'op': 'feed', 'now': 106.0, 'code': C('OWN-PROBE-FAIL'), 'fields': F(('tunnel', 't1'), ('server', 's1'))},  # no lane: as before, both
    {'op': 'feed', 'now': 107.0, 'code': C('OWN-PROVIDER-BRIDGE'), 'fields': F(('channel', 'c1'), ('to', 't5'), ('seconds', 5))},
    {'op': 'step', 'now': 115.0, 'wall': W0 + 115, 'obs': two(True, True)},
]


class NL9Foreign(unittest.TestCase):
    def test_a_lane_line_never_enters_another_episode(self):
        ep = {e[1]['ch']: e[1] for e in unit_py(FOREIGN)['r'][-1] if e[0] == 'back'}
        self.assertEqual((ep['c1']['cause'], ep['c1']['code'], ep['c1']['tried']), ('provider', C('OWN-PROVIDER-BRIDGE'), 0))
        self.assertEqual([x[1] for x in ep['c1']['steps']], [C('OWN-PROBE-FAIL'), C('OWN-PROVIDER-BRIDGE')])
        self.assertEqual((ep['c2']['cause'], ep['c2']['code'], ep['c2']['tried']), ('auth', C('OWN-OVPN-AUTH-ACCOUNT'), 1))
        self.assertEqual([x[1] for x in ep['c2']['steps']], [C('OWN-OVPN-AUTH-ACCOUNT')] * 2 + [C('OWN-ONLINE-MOVE'), C('OWN-SERVER-CHANGE'),
                                                                                           C('OWN-PROBE-FAIL')])

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        self.assertEqual(_norm(lua({'op': 'unit', 'steps': FOREIGN})), _norm(unit_py(FOREIGN)))


def logline(wall, text):
    return time.strftime('%a %b ', time.localtime(wall)) + '%2d' % time.localtime(wall).tm_mday + time.strftime(' %H:%M:%S %Y ',
                                                                                                                time.localtime(wall)) + text


class NL10Window(unittest.TestCase):
    """a13-149 (self-audit 22.12 B2): the syslog excerpt of a loss carries only the lines of that loss."""
    NOW = 5000.0  # uptime; the wall clock = W0 + uptime
    S = {'v': 1, 'seq': 9, 'open': {'c0': {'id': 9, 'u0': 4950.4, 'from': {}}}, 'items': [{'id': 8, 'u0': 4000.0, 'u1': 4030.0}]}

    def pure(self, f, *a):
        case = [{'f': f, 'a': list(a)}]
        out = pure_py(case)['r'][0]
        if LUA:
            self.assertEqual(_norm(lua({'op': 'pure', 'items': case})['r'][0]), _norm(out))
        return out

    def text(self, *rows):
        return '\n'.join(logline(W0 + u, 'kern.info kernel: %s' % t) for u, t in rows) + '\n'

    def names(self, lines):
        return [x.rsplit(' ', 1)[1] for x in lines]

    def test_window(self):
        self.assertEqual(self.pure('syslog_win', self.S, 9, self.NOW, W0 + self.NOW), [W0 + 4950, W0 + 5000, W0])  # open: until now
        self.assertEqual(self.pure('syslog_win', self.S, 8, self.NOW, W0 + self.NOW), [W0 + 4000, W0 + 4030, W0])
        for eid, wall in ((7, W0), (None, W0), (9, 0), (9, None)):  # a restart / boot excerpt has no episode: as before, no window
            self.assertIsNone(self.pure('syslog_win', self.S, eid, self.NOW, wall))

    def test_only_the_lines_of_the_loss(self):
        text = self.text((3961, 'old989'), (4940, 'before'), (4951, 'down'), (4990, 'up'), (5003, 'after'))
        self.assertEqual(self.names(self.pure('syslog_in', text, [W0 + 4950, W0 + 5000, W0])), ['down', 'up'])
        self.assertEqual(self.names(self.pure('syslog_in', text, None)), ['old989', 'before', 'down', 'up', 'after'])

    def test_the_clock_jumped_at_the_boot(self):
        # the lines before NTP carry the clock of the last boot (days back): the loss began at uptime 20, the clock was set at ~40
        old = -5 * 86400
        text = self.text((old + 10, 'presync1'), (old + 30, 'presync2'), (45, 'synced'), (60, 'later'))
        self.assertEqual(self.names(self.pure('syslog_in', text, [W0 + 20, W0 + 50, W0])), ['presync1', 'presync2', 'synced'])
        # a loss long after the clock was set: a newer line is older than its start - the lines before the jump are older still
        text = self.text((old + 10, 'presync1'), (45, 'synced'), (4960, 'down'))
        self.assertEqual(self.names(self.pure('syslog_in', text, [W0 + 4950, W0 + 5000, W0])), ['down'])


EP = {'id': 7, 'ch': 'c0', 'role': 'pair', 'u0': 10.0, 'u1': 51.3, 'w0': W0, 'w1': W0 + 41, 'ds': 413, 'cause': 'server',
      'code': C('OWN-PROBE-FAIL'), 'end': 'answer', 'from': {'t': 't1', 's': 's1', 'p': 'wg'}, 'to': {'t': 'o1', 's': 'h2', 'p': 'ovpn'},
      'wan_s': 0, 'gap_s': 0, 'tried': 3, 'bridge': 1, 'steps': [[5, C('OWN-PROBE-FAIL'), 'tunnel=t1']], 'more': 2, 'mem': 1000,
      'load': None}
PURE = [
    {'f': 'klog_kind', 'a': ['[ 812.3] mtk_soc_eth 15100000.ethernet eth1: Link is Down']},
    {'f': 'klog_kind', 'a': ['mt7530 mdio-bus:1f lan2: Link is Up - 1Gbps/Full - flow control rx/tx']},
    {'f': 'klog_kind', 'a': ['wlan0: link is up']}, {'f': 'klog_kind', 'a': ['br-lan: port 1(lan1) entered forwarding state']},
    {'f': 'klog_kind', 'a': ['NETDEV WATCHDOG: eth0 (mtk_soc_eth): transmit timed out']},
    {'f': 'klog_kind', 'a': ['Out of memory: Killed process 1234 (openvpn)']}, {'f': 'klog_kind', 'a': ['nf_conntrack: table full, dropping packet']},
    {'f': 'klog_kind', 'a': ['UBIFS error (ubi0:1 pid 1): ubifs_read_node: bad node type']}, {'f': 'klog_kind', 'a': ['usb 1-1: USB disconnect, device number 2']},
    {'f': 'klog_kind', 'a': ['openvpn[2211]: segfault at 0 ip 0000 sp 0000 error 4']}, {'f': 'klog_kind', 'a': ['random: crng init done']},
    {'f': 'klog_kind', 'a': ['debug: nothing']}, {'f': 'klog_kind', 'a': [None]},
    {'f': 'klog_line', 'a': ['eth1: Link is Down\tpassword=hunter2 token: abcdef key=K1 ' + 'A' * 40 + ' auth=xyz AUTH: Received AUTH_FAILED']},
    {'f': 'klog_line', 'a': ['wg_private_key=QWERTY psk:9 api-key=1 privatekey= next cookie: c1 ok']},
    {'f': 'syslog_pick', 'a': ['Tue Dec  1 16:02:33 2026 daemon.notice netifd: Interface \'wan\' is now down\n'
                               'Tue Dec  1 16:02:34 2026 daemon.info dnsmasq[1]: read /etc/hosts - 4 names\n'
                               'Tue Dec  1 16:02:35 2026 daemon.warn dnsmasq[1]: failed to send packet: Network unreachable\n'
                               'Tue Dec  1 16:02:36 2026 user.notice homensai-vpn: RESTART-CLEAN token=SECRET123\n'
                               'Tue Dec  1 16:02:37 2026 daemon.err openvpn(ovo1)[9]: AUTH: Received control message: AUTH_FAILED\n'
                               'Tue Dec  1 16:02:38 2026 kern.info hostapd: wlan0: STA aa:bb associated\n'
                               'Tue Dec  1 16:02:39 2026 daemon.info udhcpc: lease of 10.1.2.3 obtained, lease time 3600 \xe2\x80\x93\n']},
    {'f': 'syslog_pick', 'a': ['\n'.join('daemon.notice netifd: line %d' % i for i in range(50))]},
    {'f': 'syslog_pick', 'a': [None]},
    {'f': 'cause', 'a': [{'end': 'gl', 'cz': {'wan': 'X'}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'wan_s': 5, 'cz': {'server': C('OWN-PROBE-FAIL')}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'wan_s': 4, 'cz': {'server': C('OWN-PROBE-FAIL'), 'auth': C('OWN-OVPN-AUTH-FAILED')}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'cz': {'server': C('OWN-PROBE-FAIL'), 'all-dead': C('OWN-ALL-DEAD'),
                                                              'provider': C('OWN-PROVIDER-FAILOVER')}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'cz': {'server': C('OWN-PROBE-FAIL'), 'kernel': C('OWN-KLOG')}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'gap_s': 6, 'cz': {'dns': C('OWN-DNS-FAIL')}}]},
    {'f': 'cause', 'a': [{'end': 'answer', 'ds': 100, 'gap_s': 5, 'cz': {}}]},
    {'f': 'cause', 'a': [{'end': 'off', 'ds': 100}]},
    {'f': 'hist_add', 'a': [None, EP, 'loss', W0 + 100]},
    {'f': 'hist_add', 'a': [{'v': 1, 'e': [[W0 - 9 * 86400, 10, 'loss', 'c0', 1], [0, 10, 'blip', 'c0', 2], [W0 - 86400, 10, 'loss', 'c0', 3],
                                          ['x'], [1, 2, 'zz', 'c0', 4]]}, EP, 'blip', W0]},
    {'f': 'hist_clean', 'a': [{'v': 1, 'e': [[1, 2, 'loss', 'c0', 3]] * 700}]},
    {'f': 'secs', 'a': [413]}, {'f': 'secs', 'a': [5]}, {'f': 'secs', 'a': [-3]}, {'f': 'min_s', 'a': [2]}, {'f': 'min_s', 'a': [30]},
    {'f': 'min_s', 'a': [True]}, {'f': 'day_key', 'a': [W0]}, {'f': 'day_key', 'a': [0]},
    {'f': 'klog_take', 'a': [[['link', 1], ['link', 2], ['link', 3], ['link', 4], ['link', 5], ['link', 6], ['link', 7], ['oom', 7],
                              ['link', 700]]]},
    {'f': 'syslog_take', 'a': [[1, 2, 3, 4, 5, 6, 7, 3700]]},
    {'f': 'dns_parse', 'a': ["Server:\t\t127.0.0.1\nAddress:\t127.0.0.1:53\n\n** server can't find hs1.example.com: NXDOMAIN\n\nrc=1\n"]},
    {'f': 'dns_parse', 'a': ['Server: 127.0.0.1\nName: x.example.com\nAddress: 1.2.3.4\nrc=0']},
    {'f': 'dns_parse', 'a': [';; connection timed out; no servers could be reached\nrc=1']},
    {'f': 'dns_parse', 'a': ["** server can't find hs1.example.com: SERVFAIL\nrc=1"]}, {'f': 'dns_parse', 'a': ['rc=124']},
    {'f': 'dns_parse', 'a': ['sh: nslookup: not found\nrc=127']}, {'f': 'dns_parse', 'a': ['garbage']}, {'f': 'dns_parse', 'a': [None]},
    {'f': 'dns_steps', 'a': [[[100, False, 'timeout'], [115, None, None], [130, False, 'servfail'], [145, False, 'timeout'], [160, True, None],
                              [220, True, None]]]},
    {'f': 'offload', 'a': [[['0', None, 'nf_flow_table 1 0\n'], ['0', None, 'nf_flow_table 1 0\n'], ['1', '1', 'mtkhnat 4 0\nshortcut_fe 1'],
                            [None, None, None]]]},
    {'f': 'dns_name', 'a': [123.4567, 4242]},
    {'f': 'fields', 'a': [EP, {'wan': False, 'route': True, 'link': False, 'bridge': 'o1', 'mem': 5, 'load': 9, 'ct': 7, 'last': None},
                          13.0, 7]},
]


def pure_py(items):
    r = []
    for c in items:
        a = c['a']
        f = c['f']
        if f == 'klog_kind':
            r.append(N.klog_kind(a[0]))
        elif f == 'status_view':  # integ -111
            r.append(N.status_view(*a))
        elif f == 'klog_line':
            r.append(N.klog_line(a[0]))
        elif f == 'syslog_pick':
            r.append(N.syslog_pick(a[0]))
        elif f == 'cause':
            r.append(list(N.cause(a[0])))
        elif f == 'hist_add':
            r.append(N.hist_add(a[0], a[1], a[2], a[3]))
        elif f == 'hist_clean':
            r.append(N.hist_clean(a[0]))
        elif f == 'secs':
            r.append(N.secs(a[0]))
        elif f == 'min_s':
            r.append(N.min_s(a[0]))
        elif f == 'day_key':
            r.append(N.day_key(a[0]))
        elif f == 'klog_take':
            s = N.new()
            r.append([N.klog_take(s, k, t) for k, t in a[0]])
        elif f == 'syslog_take':
            s = N.new()
            r.append([N.syslog_take(s, t) for t in a[0]])
        elif f == 'dns_parse':
            r.append(list(N.dns_parse(a[0])))
        elif f == 'dns_steps':
            s = N.new()
            r.append([[N.dns_step(s, t, ok, why), N.dns_due(s, t + 15), N.dns_due(s, t + 60)] for t, ok, why in a[0]])
        elif f == 'offload':
            s = N.new()
            r.append([[N.offload_view(x, y, z), N.offload_change(s, N.offload_view(x, y, z))] for x, y, z in a[0]])
        elif f == 'syslog_win':
            r.append(N.syslog_win(N.clean(a[0]), a[1], a[2], a[3]))
        elif f == 'syslog_in':
            r.append(N.syslog_pick(a[0], a[1]))
        elif f == 'dns_name':
            r.append(N.dns_name(a[0], a[1]))
        elif f == 'fields':
            fs = [N.lost_fields(a[0], a[1], a[2]), N.back_fields(a[0], a[3]), N.blip_fields(a[0]),
                  N.day_fields('2026-12-02', 'c0', [864000, 413, 3, 300, 7])]
            r.append([[[x for x in p if x is not None] for p in f] for f in fs])  # a Lua pair cannot hold a nil
    return {'r': r}


class NL234Pure(unittest.TestCase):
    def test_pure(self):
        r = pure_py(PURE)['r']
        self.assertEqual(r[:13], ['link', 'link', None, None, 'txto', 'oom', 'ct', 'flash', 'usb', 'segv', None, None, None])
        for line in r[13:15]:
            for bad in ('hunter2', 'abcdef', 'K1', 'A' * 32, 'xyz', 'QWERTY', '=9', 'c1'):
                self.assertNotIn(bad, line)
        self.assertIn('AUTH: Received AUTH_FAILED', r[13])  # OpenVPN's AUTH line stays readable
        sp = r[15]
        self.assertEqual(len(sp), 5)  # netifd, the dnsmasq failure, homensai, openvpn, udhcpc (not hostapd, not the dnsmasq chatter)
        self.assertNotIn('SECRET123', ' '.join(sp))
        self.assertTrue(all(ord(ch) < 127 for line in sp for ch in line))
        self.assertEqual(len(r[16]), 30)
        self.assertEqual(r[17], [])
        self.assertEqual([x[0] for x in r[18:26]], ['gl', 'wan', 'auth', 'provider', 'kernel', 'dns', 'restart', 'unknown'])
        self.assertEqual(r[26]['e'], [[W0, 413, 'loss', 'c0', 7]])
        self.assertEqual([x[4] for x in r[27]['e']], [2, 3, 7])  # the 9-day-old row and the damaged rows went
        self.assertEqual(len(r[28]['e']), 600)
        self.assertEqual(r[29:37], ['41.3', '0.5', '0.0', 10, 30, 10, '2027-01-15', None])
        self.assertEqual(r[37], [0, 0, 0, 0, 0, None, None, 0, 2])  # 5 a kind per 10 min; the dropped ones said with the next
        self.assertEqual(r[38], [True] * 6 + [False, True])
        dp = r[39:47]
        self.assertEqual([x[0] for x in dp], [True, True, False, False, False, None, None, None])
        self.assertEqual([x[1] for x in dp[2:5]], ['timeout', 'servfail', 'timeout'])
        st = r[47]
        self.assertIsNone(st[0][0])
        self.assertEqual(st[2][0][0], 'fail')  # two failures in a row (the unjudged probe in between does not reset)
        self.assertTrue(st[2][1])  # while failing: every 15 s
        self.assertEqual(st[4][0], ['back', [['seconds', '60.0']]])
        self.assertFalse(st[5][1])  # good again: every 60 s
        self.assertTrue(st[5][2])
        off = r[48]
        self.assertEqual(off[0][1], [['sw', 0], ['hw', 0], ['hnat', 0], ['sfe', 0]])
        self.assertIsNone(off[1][1])  # unchanged: nothing said
        self.assertEqual(off[2][0], {'sw': 1, 'hw': 1, 'hnat': 1, 'sfe': 1})
        self.assertEqual(off[3][1], [['sw', 0], ['hw', 0], ['hnat', '-'], ['sfe', '-']])
        self.assertEqual(r[49], 'hs123456-4242.example.com')
        lost, back, blip, day = r[50]
        lost, back, blip, day = [[p if len(p) == 2 else [p[0], None] for p in f] for f in (lost, back, blip, day)]
        self.assertEqual(dict(lost)['wan'], 'down')
        self.assertEqual(dict(back)['tell'], 7)
        self.assertEqual(dict(back)['steps'], 3)
        self.assertEqual(dict(back)['proto'], 'wg/ovpn')
        self.assertEqual(dict(day)['lost_s'], '41.3')
        for x in (lost, back, blip, day):  # every field is a valid journal line in both twins
            ov_main.ov_journal.line(C('OWN-NET-BACK'), x)

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_lua_alike(self):
        self.assertEqual(_norm(lua({'op': 'pure', 'items': PURE})), _norm(pure_py(PURE)))


MODEL = {'channels': [{'id': 'c0', 'role': 'pair', 'active': 't1', 'members': ['t1']}],
         'tunnels': [{'id': 't1', 'active': 's1', 'dev': 'ovw1'}], 'servers': []}
SYSLOG = ("Tue Dec  1 16:02:33 2026 daemon.notice netifd: Interface 'wan' is now down\n"
          "Tue Dec  1 16:02:34 2026 daemon.err openvpn(x)[9]: password=topsecret AUTH: Received control message: AUTH_FAILED\n"
          "Tue Dec  1 16:02:35 2026 daemon.info hostapd: wlan0: STA associated\n")


def ticks_loss():
    t = [{'now': 100 + i, 'probes': {'t1': {'ok': True}}} for i in range(3)]  # answers at 100..102
    t += [{'now': 103 + i, 'probes': {'t1': {'ok': False}}, 'wan': True} for i in range(5)]  # lost at 105 (3 s after 102)
    t += [{'now': 108, 'say': [C('OWN-SERVER-CHANGE'), [['tunnel', 't1'], ['server', 's2'], ['to', None]]], 'probes': {'t1': {'ok': False}}}]
    t += [{'now': 109, 'klog': ['mtk_soc_eth 15100000.ethernet eth1: Link is Down', 'random: crng init done'], 'probes': {'t1': {'ok': False}}}]
    t += [{'now': 125, 'probes': {'t1': {'ok': True}}}]  # back: 102 .. 125 = 23 s -> told (tell=1)
    t += [{'now': 126, 'probes': {'t1': {'ok': False}}}, {'now': 129, 'probes': {'t1': {'ok': False}}},
          {'now': 130, 'probes': {'t1': {'ok': True}}}]  # 5 s: a blip, no notice
    for k in range(3):  # three more losses of 15 s within the hour: the budget (tg_max_hour 2) holds the third
        b = 200 + k * 100
        t += [{'now': b, 'probes': {'t1': {'ok': True}}}, {'now': b + 4, 'probes': {'t1': {'ok': False}}},
              {'now': b + 15, 'probes': {'t1': {'ok': True}}}]
    t += [{'now': 3830, 'probes': {'t1': {'ok': True}}}]  # an hour later: ONE fold notice for the held episode(s)
    t += [{'now': 3831, 'probes': {'t1': {'ok': True}}}, {'now': 3835, 'probes': {'t1': {'ok': False}}},
          {'now': 3837, 'mode': 'restoring'}, {'now': 3839, 'mode': 'off'}]  # the return (the episode goes on), then GL carries the LAN: end=gl
    return t


def app_py(case):
    conf, ram = case['conf'], case['ram']
    said, ran = [], []
    app = ov_main.App(conf, ram, out=said.append)
    clock = {'now': 0, 'wall': case['wall'], 'mode': 'on'}
    app.ctx.clock = lambda: clock['now']
    app.ctx.wall = lambda: clock['wall']
    app.ctx.boot_id = lambda: case['boot']
    app.clock_synced = lambda: True
    app.mode = lambda: clock['mode']

    def run(argv, *a, **k):
        ran.append(argv[0])
        return (0, case.get('syslog') or '', '') if argv[0] == 'logread' else (127, '', '')
    app.ctx.run = run
    app.root = case.get('root')
    app._daemon = True
    if case.get('boot_start'):
        app.bt_start()
    for t in case['ticks']:
        clock['now'] = t['now']
        clock['wall'] = t.get('wall', case['wall'] + t['now'])
        if t.get('mode'):
            clock['mode'] = t['mode']
        if t.get('dnsfile'):
            with open(os.path.join(ram, 'dnsprobe.out'), 'w') as f:
                f.write(t['dnsfile'])
        if t.get('gate_off'):
            app._gate_off = list(t['gate_off'])
            app.nl_offload()
        if t.get('klog'):
            app.nl_klog({'klog': t['klog'], 'route': True, 'carrier': True, 'ct': 100})
        if t.get('say'):
            app.say(t['say'][0], t['say'][1])
        if t.get('probes'):
            app.nl_observe(case['model'], t['probes'], {}, t.get('wan'), t['now'], True)
        app.nl_loop(t['now'])
    core = app.core_build(clock['now'])
    return {'said': said, 'ran': ran, 'core_net': core.get('net')}


class NL5App(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def case(self, name, **kw):
        base = os.path.join(self.tmp, name)
        conf, ram = os.path.join(base, 'conf'), os.path.join(base, 'ram')
        os.makedirs(conf)
        os.makedirs(ram)
        with open(os.path.join(conf, 'settings.json'), 'w') as f:
            json.dump({'tg_max_hour': 2, 'net_min_s': 10}, f)
        c = {'op': 'app', 'conf': conf, 'ram': ram, 'boot': 'boot-B-0123456789', 'wall': W0, 'model': MODEL, 'syslog': SYSLOG,
             'ticks': ticks_loss()}
        c.update(kw)
        return c

    def check(self, out, ram, conf):
        said = out['said']
        codes = [x.split(' ')[0] for x in said]
        self.assertEqual(codes.count(C('OWN-NET-LOST')), 6)
        self.assertEqual(codes.count(C('OWN-NET-BLIP')), 1)
        self.assertEqual(codes.count(C('OWN-NET-BACK')), 5)  # 4 losses + the GL handover
        backs = [x for x in said if x.startswith(C('OWN-NET-BACK'))]
        self.assertIn('tell=1', backs[0])
        self.assertIn('seconds=23.0', backs[0])
        self.assertIn('cause=wan', backs[0])  # the kernel link-down line of the episode
        self.assertIn('tell=-', backs[3])  # the budget (2 an hour) held the 4th... told later in one fold
        self.assertIn('end=gl', backs[4])
        folds = [x for x in said if x.startswith(C('OWN-NET-FOLDED'))]
        self.assertTrue(folds)
        self.assertIn(C('OWN-KLOG') + ' kind=link dropped=0 line=mtk_soc_eth', ' | '.join(said))
        self.assertIn(C('OWN-SYSLOG') + ' why=lost', ' | '.join(said))
        self.assertIn('logread', out['ran'])
        events = open(os.path.join(ram, 'events.log'), encoding='utf-8').read()
        self.assertIn("syslog 1 Tue Dec 1 16:02:33 2026 daemon.notice netifd: Interface 'wan' is now down", events)
        self.assertNotIn('topsecret', events)
        self.assertNotIn('hostapd', events)
        nt = ov_exec.read_json(os.path.join(ram, 'notices.json'))
        kinds = [(x['kind'], x['reason']) for x in nt['items'] if x['kind'] == 'net-loss']
        self.assertEqual(kinds[0], ('net-loss', '1'))
        told = sorted({int(p) for k, rsn in kinds for p in rsn.split('-')})
        nl = ov_exec.read_json(os.path.join(ram, 'netloss.json'))
        ids = [e['id'] for e in nl['items']]
        self.assertEqual(nl['told'], max(ids))  # every finished episode was told (nothing lost)
        self.assertLessEqual(len(kinds), 2 + 2)  # the budget 2 an hour + the folds an hour later
        self.assertTrue(set(told) <= set(ids))
        hist = ov_exec.read_json(os.path.join(conf, 'netloss-hist.json'))
        self.assertEqual([r[2] for r in hist['e']].count('blip'), 1)
        self.assertEqual(_norm(out['core_net']), {'ok': {}, 'lost': {}})  # the mode left «on»: nothing observed, nothing open
        return kinds

    def test_an_old_line_never_rides_a_loss(self):
        for twin, run in (('py', app_py), ('lua', lua)):
            if twin == 'lua' and LUA is None:
                continue
            c = self.case('old-' + twin, syslog=logline(W0 + 5, 'kern.info kernel: eth1: old-in-this-boot') + '\n' + SYSLOG)
            run(c)
            with open(os.path.join(c['ram'], 'events.log'), encoding='utf-8') as f:
                ev = f.read()
            self.assertIn("syslog 1 Tue Dec 1 16:02:33 2026 daemon.notice netifd: Interface 'wan' is now down", ev, twin)
            self.assertNotIn('old-in-this-boot', ev, twin)

    def test_app_py(self):
        c = self.case('py')
        out = app_py(c)
        kinds = self.check(out, c['ram'], c['conf'])
        self.assertTrue(kinds)

    @unittest.skipIf(LUA is None, 'no lua5.1')
    def test_app_lua_alike(self):
        cp, cl = self.case('py'), self.case('lua')
        out_p, out_l = app_py(cp), lua(cl)
        self.check(out_l, cl['ram'], cl['conf'])
        self.assertEqual(_live(out_l['said']), _live(out_p['said']))  # /proc/meminfo and /proc/loadavg are live
        for name in ('netloss.json', 'notices.json'):
            a = _live(ov_exec.read_json(os.path.join(cp['ram'], name)))
            b = _live(ov_exec.read_json(os.path.join(cl['ram'], name)))
            if name == 'notices.json':
                a, b = [x.get('reason') for x in a['items']], [x.get('reason') for x in b['items']]
            self.assertEqual(_norm(b), _norm(a), name)
        self.assertEqual(_norm(ov_exec.read_json(os.path.join(cl['conf'], 'netloss-hist.json'))),
                         _norm(ov_exec.read_json(os.path.join(cp['conf'], 'netloss-hist.json'))))

    def test_a143_short_wan_drop_app(self):
        """a13-143 (field log 19.12.2026 03:21): the App - VPN-OWN-060 said right after the first tick without an answer (the daemon's
        order: observe, then decide / say) reaches the episode that opens at the next tick: VPN-OWN-670 cause=wan code=VPN-OWN-060 wan_s=10
        seconds=22.5 (was cause=unknown wan_s=0) - both twins alike"""
        ticks = [{'now': 998 + i, 'probes': {'t1': {'ok': True}}} for i in range(3)]
        ticks += [{'now': 1001.5, 'probes': {'t1': {'ok': False}}, 'wan': False},
                  {'now': 1001.6, 'say': [C('OWN-WAN-DOWN'), [['all_dead', False]]]},
                  {'now': 1009.0, 'probes': {'t1': {'ok': False}}, 'wan': False},
                  {'now': 1016.5, 'probes': {'t1': {'ok': False}}, 'wan': True},
                  {'now': 1016.6, 'say': [C('OWN-WAN-BACK'), [['channel', 'c0']]]},
                  {'now': 1022.5, 'probes': {'t1': {'ok': True}}}]
        outs = []
        for name, run in (('py', app_py), ('lua', lua)):
            if name == 'lua' and LUA is None:
                continue
            c = self.case('a143' + name, ticks=ticks)
            out = run(c)
            back = [x for x in out['said'] if x.startswith(C('OWN-NET-BACK'))]
            self.assertEqual(len(back), 1, name)
            for want in ('seconds=22.5', 'cause=wan', 'code=' + C('OWN-WAN-DOWN'), 'wan_s=10', 'steps=2'):
                self.assertIn(want, back[0], name)
            outs.append(_live(out['said']))
        if len(outs) == 2:
            self.assertEqual(outs[1], outs[0])

    def test_daemon_restart(self):
        """a restart in the same boot: the open episode goes on (closed by the next answer); the predecessor's last answers never open a
        new one (the tunnels kept running during the restart)"""
        c = self.case('rs', ticks=[{'now': 100, 'probes': {'t1': {'ok': True}}}, {'now': 104, 'probes': {'t1': {'ok': False}}}])
        out1 = app_py(c)
        self.assertEqual([x.split(' ')[0] for x in out1['said']].count(C('OWN-NET-LOST')), 1)
        c2 = dict(c, ticks=[{'now': 130, 'probes': {'t1': {'ok': False}}}, {'now': 140, 'probes': {'t1': {'ok': True}}},
                            {'now': 141, 'probes': {'t1': {'ok': True}}}, {'now': 150, 'probes': {'t1': {'ok': False}}}])
        out2 = app_py(c2)
        codes = [x.split(' ')[0] for x in out2['said']]
        self.assertEqual(codes.count(C('OWN-NET-LOST')), 1)  # only the new loss at 150 (9 s after the answer at 141)
        back = [x for x in out2['said'] if x.startswith(C('OWN-NET-BACK'))]
        self.assertEqual(len(back), 1)
        self.assertIn('id=1 seconds=40.0', back[0])  # the episode of the predecessor: 100 .. 140

    def test_dns_probe_and_offload(self):
        """the DNS probe through the tunnel (VPN-OWN-687 after two failures, 688 at the first answer; a background process, never
        waited for) and the acceleration state (VPN-OWN-689 at the first reading and at a change) - both twins alike"""
        to = ';; connection timed out; no servers could be reached\nrc=1\n'
        nx = "** server can't find hs1.example.com: NXDOMAIN\nrc=1\n"
        ticks = [{'now': 100, 'probes': {'t1': {'ok': True}}, 'gate_off': [None, None]},
                 {'now': 160, 'dnsfile': to, 'probes': {'t1': {'ok': True}}},
                 {'now': 175, 'dnsfile': to, 'probes': {'t1': {'ok': True}}, 'gate_off': [None, None]},
                 {'now': 190, 'dnsfile': nx, 'probes': {'t1': {'ok': True}}, 'gate_off': ['0', '1']},
                 {'now': 200, 'probes': {'t1': {'ok': True}}}]
        def rooted(name):
            root = os.path.join(self.tmp, name, 'root')
            os.makedirs(os.path.join(root, 'proc'))
            with open(os.path.join(root, 'proc', 'modules'), 'w') as f:
                f.write('nf_flow_table 32768 1 - Live 0x0\nwireguard 98304 0 - Live 0x0\n')
            return root
        def no_dnswd(case):  # rc4 integ: the DNS watchdog (dns_watch, on by default) starts its own probes - this test counts the netlog ones only
            with open(os.path.join(case['conf'], 'settings.json'), 'w') as f:
                json.dump({'tg_max_hour': 2, 'net_min_s': 10, 'dns_watch': 0}, f)
            return case
        c = no_dnswd(self.case('dpy', ticks=ticks))
        c['root'] = rooted('dpy')
        out = app_py(c)
        said = [x for x in out['said'] if x.split(' ')[0] in (C('OWN-NET-DNS'), C('OWN-NET-DNS-BACK'), C('OWN-OFFLOAD-STATE'))]
        self.assertEqual(said, [C('OWN-OFFLOAD-STATE') + ' sw=0 hw=0 hnat=0 sfe=0', C('OWN-NET-DNS') + ' why=timeout since=15.0 n=2',
                                C('OWN-OFFLOAD-STATE') + ' sw=0 hw=1 hnat=0 sfe=0', C('OWN-NET-DNS-BACK') + ' seconds=30.0'])
        self.assertEqual(out['ran'].count('sh'), 4)  # one probe started at each due loop (100, 160, 175, 190), none at 200
        if LUA is not None:
            cl = no_dnswd(self.case('dlua', ticks=ticks))
            cl['root'] = rooted('dlua')
            ol = lua(cl)
            self.assertEqual([x for x in ol['said'] if x.split(' ')[0] in (C('OWN-NET-DNS'), C('OWN-NET-DNS-BACK'), C('OWN-OFFLOAD-STATE'))],
                             said)
            self.assertEqual(ol['ran'].count('sh'), 4)

    def boot_case(self, name):
        c = self.case(name, boot_start=True, ticks=[{'now': 30, 'probes': {'t1': {'ok': True}}}])
        root = os.path.join(self.tmp, name, 'root')
        os.makedirs(os.path.join(root, 'etc', 'homensai-vpn'))
        os.makedirs(os.path.join(root, 'sys', 'fs', 'pstore'))
        os.makedirs(os.path.join(root, 'sys', 'class', 'watchdog', 'watchdog0'))
        with open(os.path.join(root, 'etc', 'homensai-vpn', 'service-run.json'), 'w') as f:
            json.dump({'state': 'stopped', 'time': W0 - 100, 'reason': 'reboot'}, f)
        with open(os.path.join(root, 'sys', 'fs', 'pstore', 'dmesg-ramoops-0'), 'w') as f:
            f.write('\n'.join('<0>[ 99.%d] Kernel panic - not syncing: line %d' % (i, i) for i in range(30)) + '\n')
        with open(os.path.join(root, 'sys', 'class', 'watchdog', 'watchdog0', 'bootstatus'), 'w') as f:
            f.write('32\n')
        with open(os.path.join(c['conf'], 'alive.json'), 'w') as f:
            json.dump({'v': 1, 'b': 'boot-A-9999', 'u': 5000, 'w': W0 - 400, 'net': 1}, f)
        c['root'] = root
        return c

    def test_boot_prev(self):
        c = self.boot_case('bpy')
        out = app_py(c)
        line = [x for x in out['said'] if x.startswith(C('OWN-BOOT-PREV'))]
        self.assertEqual(len(line), 1)
        self.assertIn('stop=clean reason=reboot pstore=1 wdt=32 gap_s=400', line[0])
        back = [x for x in out['said'] if x.startswith(C('OWN-NET-BACK'))]  # review B L1: the loss across the reboot - one record, told
        self.assertEqual(len(back), 1)
        self.assertIn('seconds=430.0 cause=reboot code=' + C('OWN-BOOT-PREV'), back[0])
        self.assertIn('tell=', back[0])
        nt = ov_exec.read_json(os.path.join(c['ram'], 'notices.json'))
        self.assertEqual([x['kind'] for x in nt['items'] if x['kind'] == 'net-loss'], ['net-loss'])
        ev = open(os.path.join(c['ram'], 'events.log'), encoding='utf-8').read()
        self.assertEqual(ev.count('syslog pstore'), 20)
        self.assertIn(C('OWN-SYSLOG') + ' why=boot', ' | '.join(out['said']))
        if LUA is not None:
            cl = self.boot_case('blua')
            self.assertEqual(lua(cl)['said'], out['said'])
        self.assertEqual(out['core_net'], {'ok': {'c0': 1}, 'lost': {}})


class NL6NeverDecides(unittest.TestCase):
    def test_observe_reads_only(self):
        tmp = tempfile.mkdtemp()
        try:
            app = ov_main.App(os.path.join(tmp, 'c'), os.path.join(tmp, 'r'), out=lambda line: None)
            os.makedirs(app.conf, exist_ok=True)
            os.makedirs(app.ram, exist_ok=True)
            probes = {'t1': {'ok': False}}
            st = {'bridge': None, 'fails': {'t1': 1}}
            before = json.dumps([MODEL, probes, st], sort_keys=True)
            for i in range(10):
                app.nl_observe(MODEL, probes, st, False, 100 + i, True)
            self.assertEqual(json.dumps([MODEL, probes, st], sort_keys=True), before)
            app.nl_observe({'channels': 'junk'}, None, None, None, 120, True)  # a broken input: said, never raised
            ev = open(os.path.join(app.ram, 'events.log'), encoding='utf-8').read()
            self.assertIn('netlog-observe', ev)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_stick_retention(self):
        """owner 01.12 (the stick week): >= 10 days of the journals on the stick; the 1-second state never fills a small stick"""
        import ov_glog
        import ov_usb
        MB = 1048576
        self.assertEqual(ov_glog.USB_DAYS[2], 10)
        self.assertGreaterEqual(ov_usb.EVENTS_SIZE * ov_usb.EVENTS_KEEP, 40 * MB)
        self.assertEqual(ov_usb.rec_cap(100 * MB, None), ov_usb.STATE_MAX)
        self.assertEqual(ov_usb.rec_cap(100 * MB, 20000), ov_usb.STATE_MAX)  # a 32 GB stick: the full cap (~12 days)
        self.assertEqual(ov_usb.rec_cap(100 * MB, 600), 188 * MB)  # a small stick: never below 512 MB free
        self.assertEqual(ov_usb.rec_cap(100 * MB, 100), 0)  # the newest hour always stays (rec_trim)
        self.assertEqual(ov_usb.rec_trim([['2027-01-15/08.jsonl', 5 * MB], ['2027-01-15/09.jsonl', 5 * MB]], 0), ['2027-01-15/08.jsonl'])
        if LUA is not None:
            code = ("package.path='%s/?.lua;'..package.path;local U=require('ov_usb');local G=require('ov_glog');"
                    "print(U.rec_cap(100*1048576,nil)==U.STATE_MAX,U.rec_cap(100*1048576,600)==188*1048576,U.rec_cap(100*1048576,100),"
                    "G.USB_DAYS[3],U.EVENTS_SIZE*U.EVENTS_KEEP>=40*1048576)") % LIBLUA
            r = subprocess.run([LUA, '-e', code], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.stdout.split(), ['true', 'true', '0', '10', 'true'], r.stderr)

    def test_codes_and_notice_kinds(self):
        for k in ('OWN-NET-LOST', 'OWN-NET-BACK', 'OWN-NET-DAY', 'OWN-NET-FOLDED', 'OWN-KLOG', 'OWN-SYSLOG', 'OWN-BOOT-PREV', 'OWN-NET-BLIP'):
            self.assertIn(C(k), ov_codes.CODES)
        nk = ov_main.App.notice_kind
        self.assertEqual(nk(C('OWN-NET-BACK'), [['tell', 5]]), ('net-loss', '5'))
        self.assertEqual(nk(C('OWN-NET-BACK'), [['tell', None]]), (None, None))
        self.assertEqual(nk(C('OWN-NET-FOLDED'), [['first', 3], ['last', 9]]), ('net-loss', '3-9'))
        self.assertEqual(nk(C('OWN-NET-FOLDED'), [['first', 3], ['last', 3]]), ('net-loss', '3'))
        for k in ('OWN-NET-LOST', 'OWN-NET-DAY', 'OWN-KLOG', 'OWN-SYSLOG', 'OWN-BOOT-PREV', 'OWN-NET-BLIP'):
            self.assertEqual(nk(C(k), [['channel', 'c0']]), (None, None), k)
        self.assertIn('net-loss', ov_main.App.ALERT_NEVER_HELD)
        self.assertIn('net-loss', ov_main.App.NOTICE_EACH)
        self.assertEqual(ov_main.SETTINGS['net_min_s'], 10)
        self.assertIn('net_min_s', ov_main.App.PAGE_SAVE)
        self.assertIn('net_min_s', ov_main.App.RELOAD_KEYS)



class StatusField(unittest.TestCase):
    """integ -111: status.netloss {day, week, last} for the main-page lamp and the status panel (both twins); no / foreign file = None"""

    def test_status_view_both_twins(self):
        W = 1764600000
        x = N.new()
        x['day'] = '2025-12-01'
        x['days'] = {'2025-12-01': {'c0': [100, 20, 2, 15, 1], 'c1': [100, 5, 1, 5, 0]}, '2025-11-30': {'c0': [10, 1, 9, 1, 0]}}
        x['items'] = [{'id': 3, 'w0': W - 50, 'ds': 413, 'cause': 'server', 'code': 'VPN-OWN-012', 'ch': 'c0'},
                      {'id': 4, 'w0': W - 10, 'ds': 40, 'cause': 'wan', 'code': 'VPN-OWN-061', 'ch': 'c1'}]
        h = {'v': N.VERSION, 'e': [[W - 8 * 86400, 30, 'loss', 'c0', 1], [W - 86400, 30, 'loss', 'c0', 2], [W - 50, 413, 'loss', 'c0', 3],
                                   [W - 40, 20, 'blip', 'c0', 9], [W - 10, 40, 'loss', 'c1', 4]]}
        items = [{'f': 'status_view', 'a': [x, h, W]}, {'f': 'status_view', 'a': [x, h, None]}, {'f': 'status_view', 'a': [None, h, W]},
                 {'f': 'status_view', 'a': [{'v': 99}, h, W]}, {'f': 'status_view', 'a': [N.new(), None, W]},
                 {'f': 'status_view', 'a': [x, h, W, 'c0', 15]}, {'f': 'status_view', 'a': [x, {'v': N.VERSION, 'e': []}, W, 'c1', None]},
                 {'f': 'status_view', 'a': [x, {'v': N.VERSION, 'e': [[W - 1000 + i, 200, 'loss', 'c0', 100 + i] for i in range(N.HIST_MAX)]}, W, 'c0', None]}]
        py = pure_py(items)['r']
        # a13-149: the last 24 h by the clock (not the UTC day), the row 24 h old is out; every channel when no pair is named
        # the 4-s record of c1 is a short drop by the limit the page shows, whatever it was called when it was recorded (Codex r6 #10)
        self.assertEqual(py[0], {'min_s': 10, 'day': 1, 'short': 2, 'longest_ds': 413, 'lanes': 0, 'week': 1, 'week_part': False, 'last': {'w0': W - 10, 'ds': 40, 'cause': 'wan', 'code': 'VPN-OWN-061'}})
        self.assertEqual(py[1]['week'], 1)  # no synchronised clock: every loss row
        self.assertEqual(py[2:4], [None, None])  # no file / not ours: the page says «нет данных»
        self.assertEqual(py[4], {'min_s': 10, 'day': 0, 'short': 0, 'longest_ds': 0, 'lanes': 0, 'week': 0, 'week_part': False})  # a new recorder: nothing lost, no last
        self.assertEqual(py[5], {'min_s': 15, 'day': 1, 'short': 1, 'longest_ds': 413, 'lanes': 0, 'week': 1, 'week_part': False,
                                 'last': {'w0': W - 50, 'ds': 413, 'cause': 'server', 'code': 'VPN-OWN-012'}})  # the pair alone
        self.assertEqual((py[6]['day'], py[6]['short'], py[6]['lanes'], py[6]['longest_ds']), (0, 1, 1, 40))  # not on flash yet: counted from RAM
        self.assertEqual((py[7]['week_part'], py[7]['week']), (True, N.HIST_MAX + 1))  # the history is full: «at least»
        if LUA:
            self.assertEqual(_norm(lua({'op': 'pure', 'items': items})['r']), _norm(py))

    def test_149r6_short_drops_and_the_last_loss_survive(self):
        """Codex r6 #9 / #11: a short drop the flash budget did not write yet is counted (once); the last loss of the pair is read from flash when
        RAM no longer holds it"""
        W = 1764600000
        x = N.new()
        x['blips'] = [[W - 300, 55, 'c0'], [W - 200, 61, 'c0'], [W - 100, 70, 'c1']]
        x['items'] = [{'id': 9, 'w0': W - 60, 'ds': 300, 'cause': 'server', 'code': 'VPN-OWN-012', 'ch': 'c1'}]
        h = {'v': N.VERSION, 'e': [[W - 5000, 812, 'loss', 'c0', 4], [W - 300, 55, 'blip', 'c0', 5]]}
        items = [{'f': 'status_view', 'a': [x, h, W, 'c0', 10]}]
        py = pure_py(items)['r']
        self.assertEqual((py[0]['day'], py[0]['short'], py[0]['longest_ds'], py[0]['lanes']), (1, 2, 812, 1))
        self.assertEqual(py[0]['last'], {'w0': W - 5000, 'ds': 812, 'cause': None, 'code': None})
        if LUA:
            self.assertEqual(_norm(lua({'op': 'pure', 'items': items})['r']), _norm(py))


if __name__ == '__main__':
    unittest.main()
