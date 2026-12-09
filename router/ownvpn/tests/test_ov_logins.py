# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-82 (owner decisions 26.11, Fable logic review of -81: L1, L4, L5, L9; architecture review A81-13): the OpenVPN
login rules of the ACCOUNT. NOTHING here needs to be fast (failures are about one a day): the module never hammers the provider.

- rule 1 / L4 (stand 26.11, -80, one account: logins at +0, +2.0, +56.9, +68.4 s -> NordVPN refused the 4th, VPN-OWN-111): the least
  gap between two logins of the account, ovpn_login_gap = 120 s by default (setting ovpn.login_gap), for EVERY cause, said once
  (VPN-OWN-243); the pace 6 per 10 min stays the long ceiling;
- rule 2: an unclean end of a session (SIGKILL, a dead tunnel, a process that died by itself, an orphan / a refused adoption) pauses the
  whole account ovpn_unclean_pause = 60 s, never shorter than the gap (VPN-OWN-244);
- rule 3 / A81-13: a restart of the daemon ADOPTS the live process of the member (ours: pid file + cmdline + run dir + device; healthy:
  probes through it) - zero logins (VPN-OWN-245); anything else is stopped as an unclean end (VPN-OWN-246);
- rule 4 / L5: ONE launcher (Tunnel._open) and no process start without the WAN; the WAN back -> wan_restored for OpenVPN too;
- rule 5 / L1: the current host is a candidate again (last) once its hold ends, a single-host member retries it after ovpn_self_retry
  (120 -> 300 -> ... s), a carrier that died while the WAN was down restarts its own host without a hold; L9: only attempts that reached
  the provider (the host answered) count into the pace.
Every scenario runs the real ov_ovrun.Tunnel over the scripted FakeIO on both twins (ov_driver_logins.lua) and must answer alike; each
group has an assertion that fails on the code before a12-82 (4e6754a2) - noted at the assertion."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ovnm as N  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_ovrun as R  # noqa: E402
import ov_stops as S  # noqa: E402
import test_ov_core as core  # noqa: E402

LUA = shutil.which('lua5.1')
C = ov_codes.code
norm = core.norm

UP = ['up', {'code': C('OWN-OVPN-CONNECTED')}]
TLS = ['down', {'code': C('OWN-OVPN-TLS-ERROR'), 'decide': True}]
RUN = '/var/run/homensai-ov'
TABLE = 5201
TARGET = '198.51.100.1'


def entry(n, tid='v1'):
    return {'id': tid, 'kind': 'ovpn', 'dev': 'ovo1', 'tls': None,
            'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, n + 1)]}


GAP, UNCLEAN, PACE = C('OWN-OVPN-LOGIN-GAP'), C('OWN-OVPN-UNCLEAN'), C('OWN-OVPN-LOGIN-PACE')
SCENS = {
    # rule 1: every cause waits for the gap; the wait is said once
    'gap-every-cause': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True]},
                        'ops': [['connect', 0, 1000], ['restart', 1010], ['restart', 1011], ['leave', 1050], ['leave', 1121]]},
    # rule 2: the old process needed SIGKILL inside a plan - the new login waits for the unclean pause (>= the gap)
    'unclean-kill': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True], 'stop': [[False, 3.0]]},
                     'ops': [['connect', 0, 1000], ['leave', 1200], ['switch', 1250], ['switch', 1320]]},
    # rule 2: a carrier judged dead ends unclean from the death check() saw
    'unclean-dead': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True], 'dead': [True]},
                     'ops': [['connect', 0, 1000], ['check', 1500], ['switch', 1501], ['switch', 1620]]},
    # a12-94 (stand -93 27.11, ovo1 died 67 s after its adoption, the reason was lost): the unclean line names why the carrier ended
    'unclean-dead-exit': {'n': 3, 'script': {'wait': [UP, UP], 'probe': [True, True], 'dead': [True],
                                             'ended': {'ovo1': C('OWN-OVPN-PING-RESTART')}},
                          'ops': [['connect', 0, 1000], ['check', 1500], ['switch', 1501], ['switch', 1620]]},
    # rule 5 / L1: a member with ONE host comes back by itself after its process died (old: VPN-OWN-126 for ever, the LAN in the kill switch)
    'single-host-death': {'n': 1, 'script': {'wait': [UP, UP, UP], 'probe': [True, True, True], 'dead': [True]},
                          'ops': [['connect', 0, 1000], ['check', 2000], ['switch', 2001], ['switch', 2060], ['switch', 2125],
                                  ['set', 'dead', [True]], ['check', 2500], ['switch', 2501], ['switch', 2600], ['switch', 2700]]},
    # rule 5 / L1 + R5: two hosts, the process died while the WAN was down -> the same host again, nobody held (old: host 0 held 30 min)
    'wan-death-same-host': {'n': 2, 'script': {'wait': [UP, UP], 'probe': [True, True], 'dead': [True]},
                            'ops': [['connect', 0, 1000], ['check', 2000], ['wan_restored', 2100], ['switch', 2101], ['switch', 2121]]},
    # rule 4 / L5: no WAN = no start, nothing counted; the WAN back = the start at once
    'no-wan-no-start': {'n': 3, 'script': {'wait': [UP], 'probe': [True], 'wan_up': False},
                        'ops': [['switch', 0], ['switch', 12], ['switch', 24], ['set', 'wan_up', True], ['switch', 100]]},
    # L9: attempts whose host never answered leave the pace (the gap still counts from them)
    'unreached-out-of-pace': {'n': 10, 'script': {'wait': [TLS] * 8, 'unreached': {'ovo1': True, 'ovo51': True}},
                              'ops': [['switch', 1000 + 121 * i] for i in range(8)]},
    'reached-in-pace': {'n': 10, 'script': {'wait': [TLS] * 8},
                        'ops': [['switch', 1000 + 121 * i] for i in range(8)]},
    # rule 3: adoption after a daemon restart
    'adopt-ok': {'n': 3, 'script': {'adopt': {'ovo1': 1}, 'probe': [True, True], 'tick': [{'alive': True}]},
                 'ops': [['adopt', 'ovo1', 1000], ['check', 1001]]},
    'adopt-unhealthy': {'n': 3, 'script': {'adopt': {'ovo1': 1}, 'probe': [False, True], 'wait': [UP]},
                        'ops': [['adopt', 'ovo1', 1000], ['switch', 1001], ['switch', 1120]]},
    'adopt-foreign': {'n': 3, 'script': {'adopt': {'ovo51': 'host'}}, 'ops': [['adopt', 'ovo51', 1000]]},
    # a12-108 (stand -106 29.11 restart82): a live process whose host left the list is adopted (the normal change moves it later, no login
    # now); an adopted process judged dead later says by which verdict and how long after its adoption
    'adopt-away': {'n': 3, 'script': {'adopt': {'ovo1': {'argv': ['openvpn', '--client', '--dev', 'ovo1', '--remote', '10.9.9.9', '1194', 'udp', '--verify-x509-name', 'de1.nordvpn.com', 'name', '--writepid', RUN + '/ovo1/pid']}}, 'probe': [True, True], 'tick': [{'alive': True}]},
                   'ops': [['adopt', 'ovo1', 1000], ['check', 1001]]},
    'adopt-dead-later': {'n': 3, 'script': {'adopt': {'ovo1': 1}, 'probe': [True, False, False, False]},
                         'ops': [['adopt', 'ovo1', 1000], ['check', 1005], ['check', 1010], ['check', 1015], ['switch', 1016]]},
    # the settings: the gap switched off / set to 0 / set to 30 s
    'gap-off': {'n': 3, 'cfg': {'stops': {'rules': {'ovpn_login_gap': False}}}, 'script': {'wait': [UP, UP], 'probe': [True, True]},
                'ops': [['connect', 0, 1000], ['leave', 1010]]},
    'gap-zero': {'n': 3, 'cfg': {'login_gap': 0}, 'script': {'wait': [UP, UP], 'probe': [True, True]},
                 'ops': [['connect', 0, 1000], ['leave', 1010]]},
    'gap-30': {'n': 3, 'cfg': {'login_gap': 30}, 'script': {'wait': [UP, UP], 'probe': [True, True]},
               'ops': [['connect', 0, 1000], ['leave', 1010], ['leave', 1030]]},
}


def run_py(sc):
    io = R.FakeIO(copy.deepcopy(sc['script']))
    logs = []
    t = R.Tunnel(entry(sc['n']), TABLE, None, RUN, TARGET, log=lambda c, f: logs.append([c, f]), io=io, cfg=sc.get('cfg'))
    out = []
    for op in sc['ops']:
        k = op[0]
        if k == 'connect':
            out.append(t.connect(op[1], op[2]))
        elif k == 'switch':
            out.append(t.switch(op[1]))
        elif k == 'leave':
            out.append(t.switch(op[1], True, False))
        elif k == 'restart':
            out.append(t.restart(op[1]))
        elif k == 'check':
            out.append(list(t.check(op[1])))
        elif k == 'wan_restored':
            t.wan_restored(op[1])
            out.append(None)
        elif k == 'adopt':
            out.append(list(t.adopt(op[1], op[2])))
        elif k == 'set':
            io.s[op[1]] = op[2]
            if op[1] in io.n:
                io.n[op[1]] = 0
            out.append(None)
    return {'out': out, 'trace': io.trace, 'st': t.st, 'dev': t.dev, 'idx': t.idx, 'procs': sorted(t.procs), 'logs': logs}


PY = {k: run_py(v) for k, v in SCENS.items()}
STAND = [84620.75, 84622.76, 84677.64, 84689.12]  # the logins of 26.11 (uptime s)
ARGV_OK = ['openvpn', '--client', '--dev', 'ovo1', '--remote', '10.8.0.2', '1194', 'udp', '--writepid', RUN + '/ovo1/pid']
ADOPT_IN = [['ovo1', RUN + '/ovo1', ARGV_OK], ['ovo1', RUN + '/ovo1/', ARGV_OK], ['ovo51', RUN + '/ovo51', ARGV_OK[:9] + [RUN + '/ovo51/pid']],
            ['ovo1', RUN + '/ovo1', ARGV_OK[:5] + ['10.9.9.9'] + ARGV_OK[6:]], ['ovo1', RUN + '/ovo1', ['sh'] + ARGV_OK[1:]],
            ['ovo1', RUN + '/ovo2', ARGV_OK], ['ovo1', RUN + '/ovo1', ARGV_OK[:7] + ['tcp'] + ARGV_OK[8:]], ['ovo1', RUN + '/ovo1', []]]
EVENTS = ['>STATE:1,WAIT,,,,,,', '>STATE:1,AUTH,,,,,,', '>STATE:1,GET_CONFIG,,,,,,', '>STATE:1,CONNECTED,SUCCESS,10.8.0.2,10.8.0.2,1194,,',
          ">PASSWORD:Need 'Auth' username/password", ">PASSWORD:Verification Failed: 'Auth'", '>LOG:1,,AUTH_FAILED', '>STATE:1,RESOLVE,,,,,,',
          '>BYTECOUNT:1,2']
LINES = ['TLS: Initial packet from [AF_INET]10.8.0.2:1194, sid=1', 'UDP link remote: [AF_INET]10.8.0.2:1194',
         'Peer Connection Initiated with [AF_INET]10.8.0.2:1194', 'AUTH: Received control message: AUTH_FAILED',
         'Initialization Sequence Completed', 'Server poll timeout, trying next remote entry...', '']
# a12-94: openvpn's own log lines of a carrier -> the code that ended its session (RealIO.ended); [lines, the process is gone]
END_CASES = [[['Initialization Sequence Completed', 'Inactivity timeout (--ping-restart), restarting',
               'SIGUSR1[soft,ping-restart] received, process restarting', 'Server poll timeout, trying next remote entry...',
               'SIGTERM[soft,connection-timeout] received, process exiting'], True],
             [['Initialization Sequence Completed'], True],
             [['Initialization Sequence Completed', 'SIGUSR1[soft,remote-exit] received, process restarting'], False],
             [['Initialization Sequence Completed', 'TLS Error: TLS key negotiation failed to occur within 60 seconds',
               'SIGUSR1[soft,tls-error] received, process restarting'], False],
             [['Initialization Sequence Completed'], False],
             [['Server poll timeout, trying next remote entry...', 'SIGTERM[soft,connection-timeout] received, process exiting',
               'Initialization Sequence Completed'], False]]
# a12-108: P.adopt_keep - [entry, argv]: on the list (adopt_match would take it), on the list but switched off, gone with a certificate
# name (+ type), gone with a name only, no remote, a port that is no number
_OFF = dict(entry(3), servers=[dict(s, enabled=False) if i == 1 else s for i, s in enumerate(entry(3)['servers'])])
_X = ['--verify-x509-name', 'de1.nordvpn.com', 'name']
KEEP_IN = [[entry(3), ARGV_OK], [_OFF, ARGV_OK], [entry(3), ARGV_OK[:5] + ['10.9.9.9'] + ARGV_OK[6:] + _X],
           [entry(3), ARGV_OK[:5] + ['10.9.9.9'] + ARGV_OK[6:8] + _X[:2] + ARGV_OK[8:]], [entry(3), ARGV_OK[:4] + ARGV_OK[8:]],
           [entry(3), ARGV_OK[:6] + ['x'] + ARGV_OK[7:]]]
MARKS = [[{'boot': 'b1', 't': 500, 'logins': [400], 'last': 450, 'unclean': 480}, 'b1', 510],
         [{'boot': 'b1', 't': 500, 'logins': [400], 'last': 450, 'unclean': 480}, 'b2', 30],
         [{'boot': 'b1', 't': 500, 'logins': [], 'last': 'x'}, 'b1', 600], [[1, 2], 'b1', 5], [None, 'b1', 5],
         [{'boot': 'b1', 't': 500, 'logins': [], 'last': 10}, 'b1', 2500]]


def ended_py(lines, gone):
    sess, vs = N.session('10.8.0.2', 1194), []
    for ln in lines:
        sess, v = N.line(sess, ln)
        if v:
            vs.append(v)
    if gone:
        sess, v = N.gone(sess)
        if v:
            vs.append(v)
    return R.ended_code(vs)


def pure_py():
    st, stand = {}, []
    for t in STAND:
        stand.append(list(O.may_try(st, '10.8.0.%d' % (int(t) % 7 + 1), t, None, {'ev': []})))
        if stand[-1][0]:
            st = O.started(st, t)
    return {'stand': stand,
            'adopt': [list(P.adopt_match(entry(3), d, r, a)) for d, r, a in ADOPT_IN],
            'events': [O.reached(O.parse(x)) for x in EVENTS],
            'lines': [N.reached(x) for x in LINES],
            'marks': [O.marks_load(s, b, n) for s, b, n in MARKS],
            'file': O.logins_file([1, 2], 'b1', 9, {'last': 2, 'unclean': 'x'}),
            'single': [P.single_host(entry(1)), P.single_host(entry(2)),
                       P.single_host(dict(entry(1), servers=entry(1)['servers'] + [{'host': '10.8.0.1', 'port': 443, 'proto': 'tcp'}]))],
            'unclean_wait': [O.unclean_wait(None), O.unclean_wait({'unclean_pause': 200}), O.unclean_wait({'unclean_pause': 0}),
                             O.unclean_wait({'stops': {'rules': {'ovpn_login_gap': False}}}),
                             O.unclean_wait({'stops': {'rules': {'ovpn_unclean_pause': False}}})],
            'unstarted': [O.unstarted(O.started(O.started({}, 10), 200), 200).get('last'), O.unstarted(O.started({}, 10), 10).get('last')],
            'ended': [ended_py(lines, gone) for lines, gone in END_CASES],
            'ended_bad': [R.ended_code(None), R.ended_code([1, 'x', {'decide': True}]), R.ended_code([{'code': 'VPN-OWN-114', 'decide': True}])],
            'adopt_keep': [keep_py(e, a) for e, a in KEEP_IN]}


def keep_py(e, a):
    run, idx = P.adopt_keep(e, a)
    return [idx, run['servers'][-1] if run is not None and run is not e else None]


def lua_all():
    case = {'scens': SCENS, 'entries': {str(n): entry(n) for n in sorted({v['n'] for v in SCENS.values()})}, 'run': RUN, 'table': TABLE,
            'target': TARGET, 'stand': STAND, 'adopt_in': ADOPT_IN, 'entry3': entry(3), 'entry1': entry(1), 'entry2': entry(2),
            'events': EVENTS, 'lines': LINES, 'marks': MARKS, 'end_cases': END_CASES, 'keep_in': KEEP_IN}
    r = subprocess.run([LUA, str(HERE / 'ov_driver_logins.lua'), str(LIBLUA)], input=json.dumps(case), capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-2000:]))
    return json.loads(r.stdout.strip().splitlines()[-1])


def starts(name):
    return [x for x in PY[name]['trace'] if x[0] == 'start']


def said(name, code):
    return [f for c, f in PY[name]['logs'] if c == code]


class Rules(unittest.TestCase):
    def test_table(self):
        for rid, val, code in (('ovpn_login_gap', 120, 'OWN-OVPN-LOGIN-GAP'), ('ovpn_unclean_pause', 60, 'OWN-OVPN-UNCLEAN'),
                               ('ovpn_self_retry', [120, 300, 600, 1200, 1800], 'OWN-OVPN-HOST-PAUSE')):
            r = S.rule(rid)
            self.assertEqual((r['value'], r['code'], r['switchable'], r['golden_exempt'], r['safety']), (val, code, True, True, False), rid)
        self.assertEqual([C(k) for k in ('OWN-OVPN-LOGIN-GAP', 'OWN-OVPN-UNCLEAN', 'OWN-OVPN-ADOPTED', 'OWN-OVPN-ADOPT-REFUSED')],
                         ['VPN-OWN-243', 'VPN-OWN-244', 'VPN-OWN-245', 'VPN-OWN-246'])

    def test_stand_26_11(self):
        # old: all four logins allowed (pace.py of the review); the gap holds the 2nd, 3rd and 4th
        p = pure_py()['stand']
        self.assertEqual(p[0], [True, None, None])
        self.assertEqual([x[1] for x in p[1:]], [GAP] * 3)
        self.assertEqual(p[1][2], 84620.75 + 120)

    def test_an_untried_host_waits_too(self):
        st = O.started({}, 1000)
        self.assertFalse(O.tried(st, 'never', 1001))
        self.assertEqual(O.may_try(st, 'never', 1001, None, {'ev': []})[1], GAP)  # exempt from the golden rule (a provider limit)

    def test_unclean_wait_settings(self):
        self.assertEqual(pure_py()['unclean_wait'], [120, 200, 0, 60, 0])

    def test_unstarted_is_no_anchor(self):
        self.assertEqual(pure_py()['unstarted'], [10, None])


class Gap(unittest.TestCase):
    def test_every_cause_waits_and_says_it_once(self):
        r = PY['gap-every-cause']
        self.assertEqual(len(starts('gap-every-cause')), 2)            # old: 4 starts (restart, restart, owner leave)
        self.assertEqual([o.get('code') for o in r['out'][1:4]], [GAP, GAP, C('OWN-OVPN-NO-CANDIDATE')])
        self.assertEqual(said('gap-every-cause', GAP), [{'retry_in': 110, 'rule': 'ovpn_login_gap', 'idx': 0}])  # once per wait
        self.assertTrue(r['out'][4]['ok'])
        self.assertEqual(r['st']['last'], 1121)

    def test_settings(self):
        self.assertEqual(len(starts('gap-off')), 2)
        self.assertEqual(len(starts('gap-zero')), 2)
        self.assertEqual([o.get('code') for o in PY['gap-30']['out'][1:]], [C('OWN-OVPN-NO-CANDIDATE'), C('OWN-OVPN-SWITCH')])


class Unclean(unittest.TestCase):
    def test_sigkill_pauses_the_next_login(self):
        r = PY['unclean-kill']
        self.assertEqual(r['out'][1]['code'], UNCLEAN)                   # old: the new process started right after the SIGKILL
        self.assertEqual(r['out'][1]['retry_at'], 1320)                  # max(60, gap 120) after the end
        self.assertEqual(len(starts('unclean-kill')), 2)
        self.assertTrue(r['out'][3]['ok'])
        self.assertIn({'why': 'kill', 'retry_in': 120, 'dev': 'ovo1'}, said('unclean-kill', UNCLEAN))

    def test_a_dead_carrier_ends_unclean_from_its_death(self):
        r = PY['unclean-dead']
        self.assertEqual(r['out'][2]['code'], C('OWN-OVPN-NO-CANDIDATE'))  # old: host 1 started at once (no pause after a dead session)
        self.assertEqual({(w['code'], w['at']) for w in r['out'][2]['why'] if w['idx'] != 0}, {(UNCLEAN, 1620)})
        self.assertEqual(r['st']['unclean'], 1500)
        self.assertTrue(r['out'][3]['ok'])
        self.assertEqual([f for f in said('unclean-dead', UNCLEAN) if 'why' in f],
                         [{'why': 'dead', 'retry_in': 119, 'dev': 'ovo1', 'by': C('OWN-OVPN-FATAL')}])  # no exit; a12-108: by

    def test_a_dead_carrier_says_why_it_ended(self):
        # a12-94 (stand -93 27.11 10:48:59, ovo1 left 67 s after its adoption, VPN-OWN-244 why=dead only, its out.log gone with the run
        # dir): the reason from openvpn's own log is in the line; old: no exit field - the cause could not be told afterwards
        r = PY['unclean-dead-exit']
        self.assertEqual([f for f in said('unclean-dead-exit', UNCLEAN) if 'why' in f],
                         [{'why': 'dead', 'retry_in': 119, 'dev': 'ovo1', 'exit': 'VPN-OWN-116', 'by': C('OWN-OVPN-FATAL')}])
        self.assertEqual([o.get('code') if isinstance(o, dict) else o for o in r['out']],
                         [o.get('code') if isinstance(o, dict) else o for o in PY['unclean-dead']['out']])  # the rules stay the same

    def test_the_end_code_from_the_log(self):
        p = pure_py()
        self.assertEqual(p['ended'], [C('OWN-OVPN-PING-RESTART'), C('OWN-OVPN-FATAL'), C('OWN-OVPN-REMOTE-EXIT'), C('OWN-OVPN-TLS-ERROR'),
                                      None, C('OWN-OVPN-TLS-ERROR')])  # the last: it never connected - its first failure stays
        self.assertEqual(p['ended_bad'], [None, None, 'VPN-OWN-114'])


class SingleHost(unittest.TestCase):
    def test_comes_back_by_itself(self):
        r = PY['single-host-death']
        codes = [o.get('code') if isinstance(o, dict) else o for o in r['out']]
        self.assertEqual(codes[2:4], [C('OWN-OVPN-NO-CANDIDATE')] * 2)
        self.assertTrue(r['out'][4]['ok'])                               # old: VPN-OWN-126 here and for ever
        self.assertEqual(r['out'][4]['idx'], 0)
        # a second death after it worked again: the row of failures was reset by the success - again 120 s, the same single host
        self.assertEqual(codes[7], C('OWN-OVPN-NO-CANDIDATE'))
        self.assertEqual(codes[8], C('OWN-OVPN-NO-CANDIDATE'))
        self.assertTrue(r['out'][9]['ok'])
        self.assertEqual(len(starts('single-host-death')), 3)


class WanRule(unittest.TestCase):
    def test_death_in_an_outage_restarts_the_same_host_without_a_hold(self):
        r = PY['wan-death-same-host']
        self.assertEqual(r['out'][3]['code'], UNCLEAN)                   # old: the switch at once to host 1, host 0 held 30 min
        self.assertTrue(r['out'][4]['ok'])
        self.assertEqual((r['idx'], r['st']['held']), (0, {}))

    def test_no_start_without_the_wan(self):
        r = PY['no-wan-no-start']
        self.assertEqual([o.get('code') for o in r['out'][:3]], [C('OWN-WAN-DOWN')] * 3)  # old: a process start (a login) every time
        self.assertEqual(len(starts('no-wan-no-start')), 1)
        self.assertTrue(r['out'][4]['ok'])
        self.assertEqual(r['st']['logins'], [100])


class Pace(unittest.TestCase):
    def test_only_reached_attempts_count(self):
        self.assertEqual(PY['unreached-out-of-pace']['st']['logins'], [])   # old: every start counted
        self.assertEqual(len(starts('unreached-out-of-pace')), 8)
        self.assertEqual(PY['unreached-out-of-pace']['st']['last'], 1000 + 121 * 7)  # the gap still counts from them
        self.assertEqual(len(PY['reached-in-pace']['st']['logins']), 5)    # the window of 600 s

    def test_markers(self):
        p = pure_py()
        self.assertEqual(p['events'], [False, True, True, True, False, True, True, False, False])
        self.assertEqual(p['lines'], [True, False, True, True, True, False, False])


class Adopt(unittest.TestCase):
    def test_zero_logins(self):
        r = PY['adopt-ok']
        self.assertEqual(r['out'][0], [True, None])
        self.assertEqual((r['dev'], r['idx']), ('ovo1', 1))
        self.assertEqual(starts('adopt-ok'), [])
        self.assertEqual(r['out'][1][0], 'alive')
        self.assertEqual(r['st'].get('logins') or [], [])
        self.assertIn(['cmd', 'ip route replace default dev ovo1 table 5201 proto 199'], r['trace'])
        self.assertEqual(said('adopt-ok', C('OWN-OVPN-ADOPTED')), [{'tunnel': 'v1', 'dev': 'ovo1', 'host': '10.8.0.2', 'idx': 1}])

    def test_unhealthy_is_stopped_unclean(self):
        r = PY['adopt-unhealthy']
        self.assertEqual(r['out'][0], [False, 'probe'])
        self.assertIn(['stop', 'ovo1'], r['trace'])
        self.assertEqual(r['out'][1]['code'], C('OWN-OVPN-NO-CANDIDATE'))  # every host waits for the unclean pause
        self.assertTrue(r['out'][2]['ok'])

    def test_foreign_is_swept(self):
        r = PY['adopt-foreign']
        self.assertEqual(r['out'][0], [False, 'host'])
        self.assertIn(['sweep', 'ovo51'], r['trace'])
        self.assertEqual(said('adopt-foreign', C('OWN-OVPN-ADOPT-REFUSED')), [{'tunnel': 'v1', 'dev': 'ovo51', 'why': 'host'}])

    def test_match(self):
        self.assertEqual(pure_py()['adopt'], [[1, None], [1, None], [None, 'dev'], [None, 'host'], [None, 'foreign'], [None, 'foreign'],
                                              [None, 'host'], [None, 'foreign']])


class Adopt108(unittest.TestCase):
    """a12-108 (stand -106 29.11 18:23 restart82): every live OpenVPN process of the earlier run is adopted or stopped with a said reason;
    a host the walk may no longer take is kept until the normal change; the death of an adopted process names its verdict."""

    def test_a_host_that_left_the_list_is_adopted(self):
        r = PY['adopt-away']
        self.assertEqual(r['out'][0], [True, None])                      # old: [False, 'host'] - stopped, unclean, a new login after the gap
        self.assertEqual((r['dev'], r['idx']), ('ovo1', 3))
        self.assertEqual(starts('adopt-away'), [])
        self.assertEqual(r['out'][1][0], 'alive')
        self.assertEqual(said('adopt-away', C('OWN-OVPN-ADOPTED')),
                         [{'tunnel': 'v1', 'dev': 'ovo1', 'host': '10.9.9.9', 'idx': 3, 'leave': True}])
        self.assertEqual(said('adopt-away', C('OWN-OVPN-ADOPT-REFUSED')), [])
        self.assertEqual(said('adopt-away', UNCLEAN), [])

    def test_the_away_row_of_the_process(self):
        self.assertEqual(pure_py()['adopt_keep'], [
            [1, None], [1, None],
            [3, {'host': '10.9.9.9', 'port': 1194, 'proto': 'udp', 'away': True, 'x509': 'de1.nordvpn.com', 'x509_type': 'name'}],
            [3, {'host': '10.9.9.9', 'port': 1194, 'proto': 'udp', 'away': True, 'x509': 'de1.nordvpn.com'}],
            [None, None], [None, None]])
        self.assertEqual(P.adopt_match(_OFF, 'ovo1', RUN + '/ovo1', ARGV_OK), (None, 'host'))  # the off row: refused before a12-108

    def test_an_adopted_death_names_its_verdict(self):
        r = PY['adopt-dead-later']
        self.assertEqual([o[0] for o in r['out'][1:4]], ['wait', 'wait', 'dead'])
        self.assertEqual([f for f in said('adopt-dead-later', UNCLEAN) if f.get('why') == 'dead'],
                         [{'why': 'dead', 'retry_in': 119, 'dev': 'ovo1', 'by': C('OWN-OVPN-PROBE-FAIL'), 'adopted_s': 16}])  # old: no by / adopted_s


class Marks(unittest.TestCase):
    def test_file_and_reboot(self):
        p = pure_py()
        self.assertEqual(p['marks'], [{'last': 450, 'unclean': 480}, {'last': -50, 'unclean': -20}, {}, {}, {}, {}])
        self.assertEqual(p['file'], {'boot': 'b1', 't': 9, 'logins': [1, 2], 'last': 2})
        self.assertEqual(p['single'], [True, False, True])


@unittest.skipUnless(sys.platform.startswith('linux'), 'needs /proc')
class RealRuns(unittest.TestCase):
    """rule 3 with real processes (both twins): live_runs finds only OUR live openvpn of an earlier run, sweep(keep) leaves it running,
    RealIO.adopt checks it (here: no ovo1 device in the test container -> 'dev'; a foreign process -> 'foreign'), sweep(only) stops it."""
    LUA_CODE = "package.path=%r..'/?.lua;'..package.path;local R=require('ov_ovrun');local json=require('cjson');local b=%r;local e=json.decode(%r);local io_=R.RealIO({});local live=R.live_runs(b);local names={};local keep={};for k in pairs(live) do names[#names+1]=k;keep[k]=true end;table.sort(names);local kept=R.sweep(b,1,keep);local _,i1,w1=io_:adopt(e,'ovo1',b..'/ovo1');local _,i2,w2=io_:adopt(e,'ovo51',b..'/ovo51');local alive=io.open('/proc/'..live.ovo1..'/stat')~=nil;local st=R.sweep(b,1,nil,{ovo1=true});io.write(json.encode({live=names,kept=kept,a1={i1 or json.null,w1 or json.null},a2={i2 or json.null,w2 or json.null},alive=alive,stopped=(st[1]==live.ovo1 and #st==1)}))"

    def lab(self, base):
        import os
        sh = 'sleep 30; :'
        procs = {}
        for name, wp in (('ovo1', os.path.join(base, 'ovo1', 'pid')), ('ovo51', '/var/run/gl-ovpnclient/pid')):
            procs[name] = subprocess.Popen(['openvpn', '-c', sh, '--client', '--dev', 'ovo1', '--remote', '10.8.0.2', '1194', 'udp',
                                            '--writepid', wp], executable='sh')
            os.makedirs(os.path.join(base, name))
            with open(os.path.join(base, name, 'pid'), 'w') as f:
                f.write('%d\n' % procs[name].pid)
        os.makedirs(os.path.join(base, 'dead'))
        with open(os.path.join(base, 'dead', 'pid'), 'w') as f:
            f.write('999999\n')
        return procs

    def run_twin(self, impl):
        import tempfile
        with tempfile.TemporaryDirectory() as base:
            procs = self.lab(base)
            try:
                if impl == 'py':
                    io = R.RealIO({})
                    live = R.live_runs(base)
                    kept = R.sweep(base, wait=1, keep=set(live))
                    a1 = list(io.adopt(entry(3), 'ovo1', base + '/ovo1'))[1:]
                    a2 = list(io.adopt(entry(3), 'ovo51', base + '/ovo51'))[1:]
                    alive_after_keep = procs['ovo1'].poll() is None
                    stopped = R.sweep(base, wait=1, only=['ovo1'])
                    out = {'live': sorted(live), 'kept': kept, 'a1': a1, 'a2': a2, 'alive': alive_after_keep,
                           'stopped': stopped == [procs['ovo1'].pid]}
                else:
                    code = self.LUA_CODE % (str(LIBLUA), base, json.dumps(entry(3)))
                    r = subprocess.run([LUA, '-e', code], capture_output=True, text=True, timeout=60)
                    self.assertEqual(r.returncode, 0, r.stderr[-800:])
                    out = json.loads(r.stdout)
                procs['ovo1'].wait(timeout=5)
                self.assertIsNone(procs['ovo51'].poll(), impl)  # not ours: never signalled
                return out
            finally:
                for p in procs.values():
                    if p.poll() is None:
                        p.kill()
                        p.wait()

    def check(self, out):
        self.assertEqual(out['live'], ['ovo1'])                # the dead pid and the foreign process are no candidates
        self.assertEqual(norm(out['kept']), [])                # sweep(keep) stopped nothing
        self.assertEqual(out['a1'], [None, 'dev'])             # ours and its host is on the list - but no device here
        self.assertEqual(out['a2'], [None, 'foreign'])
        self.assertTrue(out['alive'])
        self.assertTrue(out['stopped'])

    def test_py(self):
        self.check(self.run_twin('py'))

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        self.check(self.run_twin('lua'))


def ctl_model():
    servers = [{'id': 's%d' % i, 'host': '10.9.0.%d' % i, 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1',
                'pub': 'P%d' % i, 'keepalive': 25} for i in range(1, 4)]
    return {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420}], 'servers': servers,
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': [x['id'] for x in servers], 'active': 's1',
                         'identity': 'i1', 'countries': ['de']}],
            'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1'}],
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 'v1', 'primary': 't1', 'prio': 5290,
                          'table': 5201}]}


CTL_LUA = r"""package.path=arg[1]..'/?.lua;'..package.path
local json=require('cjson');local ctl=require('ov_ctl');local codes=require('ov_codes')
local m=json.decode(arg[2]);local st={walk_ep={v1=90}};local out={}
for now=100,111 do
  st.att={now-1,now-1,now-1,now-1,now-1,now-1,now-1,now-1}
  st.failed_at={t1={s1=90,s2=91,s3=92}};st.blocked={s1=2000,s2=2000,s3=2000}
  local act
  act,st=ctl.decide(m,st,{t1={ok=false},v1={ok=false}},now,{server_first='on'},true,
    {ovpn_next={v1=false},ovpn_wait={v1={codes.code('OWN-OVPN-UNCLEAN'),200}}})
  out[#out+1]={act['do'],act.code,act.rule or json.null}
  st.ev={}
end
io.write(json.encode(out))"""


def ctl_py():
    import ov_ctl
    st, out = {'walk_ep': {'v1': 90}}, []  # a12-95 (Fable OG2-01/02): v1 died at 90 - the WG walk of THIS outage is over (no new episode)
    for now in range(100, 112):
        st['att'] = [now - 1] * 8                                  # the storm guard is full (a walk of a minute)
        st['failed_at'] = {'t1': {'s1': 90, 's2': 91, 's3': 92}}   # every WG server failed: the WG walk is over
        st['blocked'] = {'s1': 2000, 's2': 2000, 's3': 2000}
        act, st = ov_ctl.decide(ctl_model(), st, {'t1': {'ok': False}, 'v1': {'ok': False}}, now, {'server_first': 'on'}, True,
                                {'ovpn_next': {'v1': False}, 'ovpn_wait': {'v1': [UNCLEAN, 200]}})
        out.append([act['do'], act['code'], act.get('rule')])
        st['ev'] = []
    return out


class CtlWait(unittest.TestCase):
    """kernel lab m73 / indep walk (found by this change): while the OpenVPN carrier only waits for the account's unclean pause, that wait
    is the reason of the held round - the storm guard of the dead WG reserve never overwrites it (old: VPN-OWN-098 rule=storm, no tunnel)."""

    def test_the_wait_is_the_reason(self):
        out = ctl_py()
        self.assertEqual(out[-1], ['none', UNCLEAN, 'ovpn_unclean_pause'])
        self.assertNotIn(C('OWN-ATTEMPT-STORM'), [x[1] for x in out])

    @unittest.skipUnless(LUA, 'lua5.1 not installed')
    def test_lua(self):
        r = subprocess.run([LUA, '-', str(LIBLUA), json.dumps(ctl_model())], input=CTL_LUA, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        self.assertEqual(norm(json.loads(r.stdout)), norm(ctl_py()))


@unittest.skipUnless(LUA, 'lua5.1 not installed')
class LuaTwin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = lua_all()

    def test_scenarios(self):
        for name in sorted(SCENS):
            with self.subTest(name=name):
                self.assertEqual(norm(self.out['scens'][name]), norm(json.loads(json.dumps(PY[name]))))

    def test_pure(self):
        self.assertEqual(norm(self.out['pure']), norm(json.loads(json.dumps(pure_py()))))


if __name__ == '__main__':
    unittest.main()
