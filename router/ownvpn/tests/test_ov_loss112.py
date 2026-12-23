# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a12-112 loss (owner 02.12 15:10 «Можем автоматом тестировать ещё на потери? И выбирать лучший?»): the background WAN loss probe of the
servers' endpoints (ov_loss = the rules, ov_lossd = the daemon side, both twins) and the walk that ranks with it (ov_ctl.rank_order).
Measured on the owner's MT6000 02.12: 43 endpoints pinged at once = FAKE 2-57 % loss (ICMP rate limits); <= 7 at once = 0 % everywhere.
Checked here: a batch is at most 7 hosts and one argv the ov_exec guard accepts (no single quote); the ping summaries of BusyBox and
iputils parse alike; only fresh measurements (<= 45 min) reach the walk; a server losing >= loss_bad % goes below every one that loses
less, ties by rtt, no loss facts = exactly the a12-73 order, the 'list' order is never touched; the round never starts during a
switch / walk / WAN down / a running round, is told to stop when a walk begins, says VPN-OWN-700 / 701; the run writes loss.json after
every batch and ends at the stop mark. Every case runs on the Lua twin too (ov_driver_loss112.lua) and must give the same answer."""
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
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_exec  # noqa: E402
import ov_loss as L  # noqa: E402
import ov_lossd as LD  # noqa: E402

LUA = shutil.which('lua5.1')
IPS = ['185.%d.0.%d' % (i // 10 + 1, i % 10 + 1) for i in range(16)]


def srv(i, host, **kw):
    return dict({'id': 's%d' % i, 'host': host, 'usable': True, 'pub': 'P%d=' % i}, **kw)


MODEL = {'servers': [srv(i + 1, h) for i, h in enumerate(IPS[:9])] + [
    srv(20, 'vpn.example.com'), srv(21, IPS[9], enabled=False), srv(22, IPS[10], usable=False), srv(23, IPS[11], **{'del': True}),
    srv(24, IPS[0])],  # s24: the same endpoint as s1 (measured once)
    'tunnels': [{'id': 't1', 'servers': ['s%d' % i for i in range(1, 10)], 'active': 's1'}],
    'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'servers': [{'id': 'o1', 'host': IPS[12]}, {'id': 'o2', 'host': IPS[13], 'enabled': False},
                                                       {'id': 'o3', 'host': IPS[0]}]}]}

def model_n(n_on, n_off):
    """review A06: n_on endpoints the walk takes + n_off switched-off ones (10.1.x.y / 10.2.x.y)."""
    ips_on = ['10.1.%d.%d' % (i // 200, i % 200 + 1) for i in range(n_on)]
    ips_off = ['10.2.%d.%d' % (i // 200, i % 200 + 1) for i in range(n_off)]
    mdl = {'servers': [srv(i + 1, h) for i, h in enumerate(ips_on)] + [srv(5000 + i, h, enabled=False) for i, h in enumerate(ips_off)]}
    return mdl, ips_on, ips_off


M100, ON100, _OFF0 = model_n(100, 0)
MX, ONX, OFFX = model_n(90, 20)

BB = ('{h} PING {h} ({h}): 56 data bytes\n{h} \n{h} --- {h} ping statistics ---\n'
      '{h} 10 packets transmitted, {r} packets received, {p}% packet loss\n{h} round-trip min/avg/max = 10.100/{a}/40.900 ms\n')
GNU = ('{h} PING {h} ({h}) 56(84) bytes of data.\n{h} --- {h} ping statistics ---\n'
       '{h} 10 packets transmitted, {r} received, {p}% packet loss, time 9013ms\n{h} rtt min/avg/max/mdev = 10.1/{a}/40.9/3.2 ms\n')
DEAD = '{h} PING {h} ({h}): 56 data bytes\n{h} --- {h} ping statistics ---\n{h} 10 packets transmitted, 0 packets received, 100% packet loss\n'


def out_of(rows):
    """rows [(host, received, avg ms, fmt)] -> one batch's interleaved output."""
    parts = []
    for h, r, a, fmt in rows:
        parts.append((DEAD if r == 0 else fmt).format(h=h, r=r, p=100 - 10 * r, a=a))
    return ''.join(parts)


def lua_cases(cases):
    r = subprocess.run([LUA, str(HERE / 'ov_driver_loss112.lua'), str(LIBLUA)], input=json.dumps(cases), capture_output=True, text=True,
                       encoding='utf-8', timeout=120)
    if r.returncode != 0:
        raise AssertionError('lua failed: %s %s' % (r.stdout[-2000:], r.stderr[-3000:]))
    return json.loads(r.stdout)


def norm(v):
    """The Lua twin encodes an empty table as {}: [] and {} are the same «nothing» here; absent keys = None."""
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items() if x is not None} or None
    if isinstance(v, list):
        return [norm(x) for x in v] or None
    return v


# ---------------------------------------------------------------------------------------------------------------- the pure rules
def py_call(fn, args):
    if fn == 'targets':
        return L.targets(*args)
    if fn == 'advance':
        return L.advance(*args)
    if fn == 'argv':
        return L.argv(*args)
    if fn == 'batches':
        return L.batches(*args)
    if fn == 'parse':
        return L.parse(*args)
    if fn == 'rank_facts':
        return L.rank_facts(args[0], L.table(args[1]), args[2])
    if fn == 'busy':
        return L.busy(*args)
    if fn == 'due':
        return L.due(*args)
    if fn == 'ended':
        return L.ended(*args)
    if fn == 'every':
        return L.every(*args)
    if fn == 'stale_s':
        return L.stale_s(*args)
    if fn == 'pair_s':
        return L.pair_s(*args)
    if fn == 'merge':
        return L.merge(*args)['hosts']
    if fn == 'rank_facts_bad':
        return L.rank_facts(args[0], L.table(args[1]), args[2], args[3], args[4])
    if fn == 'summary':
        s = L.summary(*args)
        return [s['n'], s['bad'], s['worst'], s['best_ms']]
    if fn == 'view_row':
        return L.view_row(L.table({'hosts': args[0]}), *args[1:])
    if fn == 'rank_order':
        return ov_ctl.rank_order(*args)
    if fn == 'prune_loss':
        return ov_ctl.prune(args[0], args[1]).get('loss')
    if fn == 'walk_pick':
        return ov_ctl.walk_pick(args[0], ov_ctl.prune(args[1], args[3]), args[2], args[3], args[4], {}, [])[0]
    raise KeyError(fn)


B1 = IPS[:7]
DOC = {'run': '100', 't0': 100, 'end': 180, 'hosts': {IPS[0]: [0, 12.5, 110], IPS[1]: [30, 50.0, 120], IPS[2]: [100, -1, 130],
                                                      IPS[3]: [0, 9.0, 50]}}  # IPS[3]: an older round
RANK_CANDS = ['s1', 's2', 's3', 's4', 's5', 's6']
RANK_ST = {'rank': {'s2': [3, 0, 2.0], 's5': [0, 2, 30.0]}}
CFG_FAST = dict(ov_ctl.CFG)
CFG_LIST = dict(ov_ctl.CFG, server_order='list')
WALK_MODEL = {'tunnels': [{'id': 't1', 'servers': ['s1', 's2', 's3', 's4'], 'active': 's1'}],
              'servers': [srv(1, IPS[0]), srv(2, IPS[1]), srv(3, IPS[2]), srv(4, IPS[3])]}

CASES = [
    ('targets: every IPv4 server of the copy (a13-122): the ones the walk takes first, then the switched-off / unusable ones; a removed one never',
     'targets', [MODEL], IPS[:9] + [IPS[12]] + [IPS[9], IPS[10], IPS[13]]),
    ('targets A06: 100 endpoints the walk takes, cursor 0 = the first 96', 'targets', [M100, 0], ON100[:96]),
    ('targets A06: the next round starts where the last one ended (wraps)', 'targets', [M100, 96], (ON100 + ON100)[96:192]),
    ('targets A06: 90 + 20 off, initial window', 'targets', [MX, 0], (ONX + OFFX)[:96]),
    ('targets A06: next window rotates the full list', 'targets', [MX, 6], (ONX + OFFX + ONX + OFFX)[6:102]),
    ('targets A06: wraps over the full list', 'targets', [MX, 18], (ONX + OFFX + ONX + OFFX)[18:114]),
    ('targets A06: under the cap also rotates after STOP', 'targets', [model_n(10, 5)[0], 7], ((model_n(10, 5)[1] + model_n(10, 5)[2])*2)[7:22]),
    ('advance A06: full round', 'advance', [MX, 0, 96], 96),
    ('advance A06: a round stopped after one batch advances', 'advance', [MX, 0, 7], 7),
    ('advance A06: stopped after 93 attempts', 'advance', [MX, 0, 93], 93),
    ('advance A06: next full round', 'advance', [MX, 6, 96], 102),
    ('advance A06: wraps', 'advance', [MX, 18, 96], 4),
    ('advance A06: 100 walk endpoints, a full round', 'advance', [M100, 0, 96], 96),
    ('advance A06: ... and the next wraps', 'advance', [M100, 96, 96], 92),
    ('advance A06: everything fits, full round returns to cursor', 'advance', [model_n(10, 5)[0], 7, 15], 7),
    ('targets: empty model', 'targets', [{}], []),
    ('batches of at most 7', 'batches', [IPS[:16]], [IPS[:7], IPS[7:14], IPS[14:16]]),
    ('argv: sh -c with the hosts as arguments', 'argv', [B1], ['sh', '-c', L.SCRIPT, 'sh'] + B1),
    ('argv: 8 hosts refused', 'argv', [IPS[:8]], None),
    ('argv: a name refused (never resolved)', 'argv', [['vpn.example.com']], None),
    ('argv: an injection refused', 'argv', [['1.2.3.4;reboot']], None),
    ('parse: busybox + iputils + dead + a stray host', 'parse',
     [out_of([(IPS[0], 10, '20.456', BB), (IPS[1], 7, '33.33', GNU), (IPS[2], 0, '', BB), ('9.9.9.9', 10, '1.0', BB)]), IPS[:4]],
     {IPS[0]: [0, 20.5], IPS[1]: [30, 33.3], IPS[2]: [100, -1]}),
    ('parse: garbage', 'parse', ['ping: bad address\nnothing\n', IPS[:2]], {}),
    ('rank_facts: fresh only, by server id (s24 shares s1 endpoint)', 'rank_facts',
     [dict(MODEL, servers=MODEL['servers'] + [srv(30, IPS[3])]), DOC, 100 + L.STALE_S],
     {'s1': [0, 12.5], 's2': [19, 50.0], 's24': [0, 12.5], 'h:185.1.0.1': [0, 12.5]}),  # a12-116: + the OpenVPN host for the page; a12-113: one bad round = just below the bar, 100 % silent = no data
    # a12-113 (review B MED-1): the second bad round in a row = the real loss (the bottom tier); a previous good one = below the bar
    ('rank_facts: two bad rounds in a row', 'rank_facts_bad',
     [MODEL, {'hosts': {IPS[1]: [30, 50.0, 120, 25], IPS[0]: [25, 12.5, 110, 5], IPS[2]: [100, -1, 130, 40]}}, 200, L.STALE_S, 20],
     {'s1': [19, 12.5], 's2': [30, 50.0], 's24': [19, 12.5], 'h:185.1.0.1': [25, 12.5]}),
    ('merge: the previous loss rides along, a silent one is no previous', 'merge',
     [{'hosts': {IPS[0]: [30, 12.5, 100], IPS[1]: [100, -1, 100, 20], IPS[2]: [5, 9.0, 100, 0]}},
      {IPS[0]: [25, 13.0], IPS[1]: [0, 40.0], IPS[3]: [0, 1.0]}, 200],
     {IPS[0]: [25, 13.0, 200, 30], IPS[1]: [0, 40.0, 200, -1], IPS[2]: [5, 9.0, 100, 0], IPS[3]: [0, 1.0, 200, -1]}),
    # a13-149 (audit A7): a measurement of a day ago is no «previous round»; a long list has a longer pair window
    ('merge: a previous loss a day old is no previous', 'merge', [{'hosts': {IPS[0]: [80, 30.0, 1], IPS[1]: [80, 30.0, 86401 - L.STALE_S]}},
                                                                 {IPS[0]: [60, 30.0], IPS[1]: [60, 30.0]}, 86401],
     {IPS[0]: [60, 30.0, 86401, -1], IPS[1]: [60, 30.0, 86401, 80]}),
    ('pair_s: one round holds all', 'pair_s', [300, 90], L.STALE_S),
    ('pair_s: three rounds for the list', 'pair_s', [3600, 200], 3 * 10800),
    # a12-113 (review B LOW-3): loss_every 0 = off, otherwise at least 300; the walk's freshness = max(2700, 3 rounds)
    ('every: off', 'every', [0], 0),
    ('every: too small = 300', 'every', [1], 300),
    ('every: kept', 'every', [900], 900),
    ('stale: the default', 'stale_s', [900], L.STALE_S),
    ('stale: 3 rounds', 'stale_s', [3600], 10800),
    ('rank_facts: all stale', 'rank_facts', [MODEL, DOC, 131 + L.STALE_S], {}),
    ('busy: nothing', 'busy', [{'pending': {}, 'fails': {'t1': 0}}, False], False),
    ('busy: pending switch', 'busy', [{'pending': {'t1': ['server', 's2', 5]}}, False], True),
    ('busy: open episode', 'busy', [{'walk_ep': {'t1': 50}}, False], True),
    ('busy: bridge', 'busy', [{'bridge': {'from': 't1'}}, False], True),
    ('busy: a failing member', 'busy', [{'fails': {'t1': 1}}, False], True),
    ('busy: OpenVPN connecting', 'busy', [{}, True], True),
    ('due: first round after FIRST_S', 'due', [{'start': 10}, 70, 900, False, None], True),
    ('due: too early', 'due', [{'start': 10}, 69, 900, False, None], False),
    ('due: off', 'due', [{'start': 10}, 7000, 0, False, None], False),
    ('due: busy', 'due', [{'start': 10}, 7000, 900, True, None], False),
    ('due: WAN down', 'due', [{'start': 10}, 7000, 900, False, False], False),
    ('due: a round runs', 'due', [{'start': 10, 'run': '5'}, 7000, 900, False, None], False),
    ('due: every', 'due', [{'start': 10, 'last': 100}, 1000, 900, False, True], True),
    ('due: not yet', 'due', [{'start': 10, 'last': 100}, 999, 900, False, True], False),
    ('ended: running', 'ended', [{'run': '100', 't0': 100}, '100', 100, 200], None),
    ('ended: done', 'ended', [DOC, '100', 100, 200], 'done'),
    ('ended: stopped', 'ended', [dict(DOC, stopped=True), '100', 100, 200], 'stopped'),
    ('ended: another round in the file, lost after RUN_MAX', 'ended', [DOC, '7', 100, 100 + L.RUN_MAX], 'lost'),
    ('summary: this round only', 'summary', [DOC, '100', 20], [3, 1, 100, 13]),  # a12-113: the silent IPS[2] = no data, not bad
    ('summary: another token', 'summary', [DOC, '9', 20], [0, 0, None, None]),
    ('view_row: fresh bad', 'view_row', [DOC['hosts'], IPS[1], 200, 20],
     {'loss_pct': 30, 'loss_rtt_ms': 50.0, 'loss_ago': 80, 'loss_old': False, 'loss_bad': False, 'loss_none': False}),  # a12-113: 1 bad round
    ('view_row: fresh bad twice', 'view_row', [{IPS[1]: [30, 50.0, 120, 20]}, IPS[1], 200, 20],
     {'loss_pct': 30, 'loss_rtt_ms': 50.0, 'loss_ago': 80, 'loss_old': False, 'loss_bad': True, 'loss_none': False}),
    ('view_row: silent = no data, old', 'view_row', [DOC['hosts'], IPS[2], 130 + L.STALE_S + 1, 20],
     {'loss_pct': 100, 'loss_rtt_ms': None, 'loss_ago': L.STALE_S + 1, 'loss_old': True, 'loss_bad': False, 'loss_none': True}),
    ('view_row: none', 'view_row', [DOC['hosts'], IPS[9], 200, 20], {}),
    # the walk's order
    ('rank: no loss facts = the a12-73 order', 'rank_order', [RANK_ST, RANK_CANDS, 20], ['s2', 's1', 's3', 's4', 's6', 's5']),
    ('rank: >= 20 % goes below every lesser loss, even the proven fast one', 'rank_order',
     [dict(RANK_ST, loss={'s2': [25, 10.0], 's1': [0, 80.0], 's3': [0, 20.0], 's4': [5, 5.0]}), RANK_CANDS, 20],
     ['s3', 's1', 's6', 's4', 's5', 's2']),
    ('rank: ties by rtt, no measurement after', 'rank_order',
     [{'loss': {'s4': [0, 30.0], 's3': [0, 10.0], 's6': [0, -1]}}, RANK_CANDS, 20], ['s3', 's4', 's1', 's2', 's5', 's6']),
    ('rank: the bar is the setting', 'rank_order',
     [{'loss': {'s1': [10, 5.0], 's2': [0, 50.0]}}, ['s1', 's2', 's3'], 10], ['s2', 's3', 's1']),
    ('rank: under the bar every % adds 0.05 s', 'rank_order',
     [{'rank': {'s1': [1, 0, 3.6], 's2': [1, 0, 4.0]}, 'loss': {'s1': [10, 5.0], 's2': [0, 50.0]}}, ['s1', 's2'], 20], ['s2', 's1']),
    ('rank: one lost ping never outweighs a real handshake difference (a12-113)', 'rank_order',
     [{'rank': {'s1': [1, 0, 3.0], 's2': [1, 0, 4.0]}, 'loss': {'s1': [10, 5.0], 's2': [0, 50.0]}}, ['s1', 's2'], 20], ['s1', 's2']),
    ('prune keeps a well-formed loss', 'prune_loss', [{'loss': {'s1': [0, 12.5], 's2': [1], 'x': 'bad', 's3': [5, -1]}}, 1000],
     {'s1': [0, 12.5], 's3': [5, -1]}),
    ('walk_pick fastest: the lossy next server is skipped', 'walk_pick',
     [WALK_MODEL, {'loss': {'s2': [40, 10.0], 's3': [0, 30.0], 's4': [0, 20.0]}}, 't1', 1000, CFG_FAST], 's4'),
    ('walk_pick list: the loss never reorders', 'walk_pick',
     [WALK_MODEL, {'loss': {'s2': [40, 10.0], 's3': [0, 30.0], 's4': [0, 20.0]}}, 't1', 1000, CFG_LIST], 's2'),
]


class Rules(unittest.TestCase):
    def test_py(self):
        for name, fn, args, want in CASES:
            got = py_call(fn, args)
            self.assertEqual(norm(got) if fn == 'view_row' else got, norm(want) if fn == 'view_row' else want, name)

    def test_every_batch_argv_passes_the_guard(self):
        for b in L.batches(IPS):
            a = L.argv(b)
            self.assertIsNone(ov_exec.argv_problem(a), b)
            self.assertLessEqual(len(a) - 4, 7)
        self.assertNotIn("'", L.SCRIPT)
        self.assertNotIn('\n', L.SCRIPT)

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        got = lua_cases([{'fn': fn, 'args': args} for _n, fn, args, _w in CASES])
        for (name, fn, args, want), g in zip(CASES, got):
            self.assertEqual(norm(g), norm(want), name)


# ---------------------------------------------------------------------------------------------------------------- the daemon side
class FakeCtx:
    def __init__(self, ram, outs, stop_after=None, clock=0):
        self.ram, self.outs, self.stop_after, self.t = ram, outs, stop_after, clock
        self.argvs = []

    def run(self, argv, stdin=None, timeout=None, max_out=None):
        self.argvs.append({'argv': argv, 'timeout': timeout, 'problem': ov_exec.argv_problem(argv)})
        if self.stop_after and len(self.argvs) == self.stop_after:
            with open(os.path.join(self.ram, L.STOP), 'w') as f:
                f.write('1\n')
        o = self.outs[len(self.argvs) - 1] if len(self.argvs) <= len(self.outs) else ''
        self.t += 10
        return 0, o, ''

    def clock(self):
        return self.t


class FakeApp:
    def __init__(self, a):
        self.ram, self.settings, self._daemon, self.root = a['ram'], a.get('settings') or {}, a.get('daemon', False), a.get('root')
        self._ov = {'x': type('T', (), {'job': True})()} if a.get('connecting') else {}
        self.ctx = FakeCtx(a['ram'], a.get('outs') or [], a.get('stop_after'), a.get('clock') or 0)
        self._m = a.get('model')
        self.said, self.events = [], []

    def r(self, n):
        return os.path.join(self.ram, n)

    def say(self, code, fields=()):
        self.said.append([code, [list(f) for f in fields]])
        return code

    def _event(self, line):
        self.events.append(line)

    def model(self):
        return self._m

    def self_argv(self):
        return ['lua', 'ov_main.lua', '--conf', '/c', '--ram', self.ram]


def py_run(a, token):
    app = FakeApp(a)
    n = LD.run(app, token)
    return {'n': n, 'doc': ov_exec.read_json(app.r(L.FILE)), 'argvs': app.ctx.argvs}


def py_step(a, mem, st, ticks):
    app = FakeApp(a)
    if mem is not None:
        app._loss = dict({'start': None, 'last': None, 'run': None, 't0': None, 'told': False}, **mem)
    for now, wan, doc in ticks:
        if doc is not None:
            ov_exec.write_json(app.r(L.FILE), doc, sync=False)
        LD.step(app, a.get('model'), st, wan, now)
    sp = ov_exec.read_json(os.path.join(a['root'], 'loss-spawned.json')) if a.get('root') else None
    return {'mem': {k: v for k, v in app._loss.items()}, 'said': app.said, 'stop': os.path.exists(app.r(L.STOP)), 'spawned': sp,
            'events': app.events}


class Daemon(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='loss112-')
        self.addCleanup(shutil.rmtree, self.d, True)

    def dirs(self, name):
        ram, root = os.path.join(self.d, name, 'ram'), os.path.join(self.d, name, 'root')
        os.makedirs(ram)
        os.makedirs(root)
        return ram, root

    def run_cases(self):
        """[(name, kind, args, check)] -> each case on the py daemon side and, when lua5.1 is there, on the Lua twin (same answer)."""
        ram, root = self.dirs('run1')
        outs = [out_of([(h, 10, '20.0', BB) for h in IPS[:7]]), out_of([(IPS[7], 9, '30.0', GNU), (IPS[8], 0, '', BB), (IPS[12], 10, '5.0', BB), (IPS[9], 10, '6.0', BB), (IPS[10], 10, '7.0', BB), (IPS[13], 10, '8.0', BB)])]
        old = {'run': '1', 't0': 1, 'end': 5, 'hosts': {IPS[0]: [50, 9.0, 3], '203.0.113.9': [0, 1.0, 3]}}  # 203.0.113.9: no longer a server
        ram2, root2 = self.dirs('run2')
        ram3, root3 = self.dirs('step1')
        ram4, root4 = self.dirs('step2')
        ram5, root5 = self.dirs('step3')
        ram6, root6 = self.dirs('step4')
        ramA, _rA = self.dirs('a06full')
        ramB, _rB = self.dirs('a06stop')
        return [
            ('run: two batches, loss.json after each, old hosts of no server dropped', 'lossd_run',
             [{'ram': ram, 'model': MODEL, 'outs': outs, 'clock': 1000, 'prefile': old}, '1000']),
            ('run: the stop mark ends it before the next batch', 'lossd_run',
             [{'ram': ram2, 'model': MODEL, 'outs': outs, 'clock': 1000, 'stop_after': 1}, '1000']),
            ('run: A06 a full round over 90+20 moves the cursor by the rest endpoints it really handled', 'lossd_run',
             [{'ram': ramA, 'model': MX, 'outs': [out_of([])] * 14, 'clock': 1000}, '1000']),
            ('run: A06 a round stopped after the first batch moves nothing (no endpoint is skipped)', 'lossd_run',
             [{'ram': ramB, 'model': MX, 'outs': [out_of([])] * 14, 'clock': 1000, 'stop_after': 1}, '1000']),
            ('step: first round spawned after FIRST_S, never earlier, never busy', 'lossd_step',
             [{'ram': ram3, 'root': root3, 'model': MODEL, 'daemon': True, 'settings': {'loss_every': 900, 'loss_bad': 20}}, None, {},
              [[0, True, None], [59, True, None], [61, True, None]]]),
            ('step: busy holds the start; a walk during a round tells it to stop; the end says 700', 'lossd_step',
             [{'ram': ram4, 'root': root4, 'model': MODEL, 'daemon': True, 'settings': {'loss_every': 900, 'loss_bad': 20}},
              {'start': 0, 'last': 100, 'run': '100', 't0': 100}, {'walk_ep': {'t1': 150}},
              [[150, True, {'run': '100', 't0': 100, 'hosts': {}}], [160, True, dict(DOC, stopped=True)], [2000, True, None]]]),
            ('step: a lost round says 701, the next one waits for loss_every', 'lossd_step',
             [{'ram': ram5, 'root': root5, 'model': MODEL, 'daemon': True, 'settings': {'loss_every': 900, 'loss_bad': 20}},
              {'start': 0, 'last': 100, 'run': '100', 't0': 100}, {}, [[100 + L.RUN_MAX, True, None], [100 + L.RUN_MAX + 1, True, None]]]),
            ('step: a one-shot tick never spawns; off never spawns', 'lossd_step',
             [{'ram': ram6, 'root': root6, 'model': MODEL, 'daemon': False, 'settings': {'loss_every': 900, 'loss_bad': 20}}, None, {},
              [[0, True, None], [5000, True, None]]]),
        ]

    def py_case(self, kind, args):
        if kind == 'lossd_run':
            a = args[0]
            if a.get('prefile'):
                ov_exec.write_json(os.path.join(a['ram'], L.FILE), a['prefile'], sync=False)
            return py_run(a, args[1])
        return py_step(args[0], args[1], args[2], args[3])

    def check(self, name, kind, r):
        if name.startswith('run: two'):
            self.assertEqual(r['n'], 13, name)  # a13-122: the 10 the walk takes + the 3 switched-off / unusable ones
            self.assertEqual(len(r['argvs']), 2, name)
            for x in r['argvs']:
                self.assertIsNone(x['problem'], name)
                self.assertEqual(x['timeout'], L.TIMEOUT_S, name)
            self.assertEqual(r['argvs'][0]['argv'][4:], IPS[:7], name)
            self.assertEqual(r['argvs'][1]['argv'][4:], [IPS[7], IPS[8], IPS[12], IPS[9], IPS[10], IPS[13]], name)
            h = r['doc']['hosts']
            self.assertEqual(h[IPS[0]][:3], [0, 20.0, 1010], name)  # a12-113: [loss, rtt, t, the previous loss]
            self.assertEqual(h[IPS[8]][:3], [100, -1, 1020], name)
            self.assertEqual(h[IPS[7]], [10, 30.0, 1020, -1], name)
            self.assertNotIn('203.0.113.9', h, name)
            self.assertEqual((r['doc']['run'], r['doc']['t0'], r['doc']['end']), ('1000', 1000, 1020), name)
            self.assertNotIn('stopped', r['doc'], name)
        elif name.startswith('run: A06 a full'):
            self.assertEqual((r['doc']['cur'], r['doc']['done'], r['doc']['total'], r['doc']['win']), (96, 96, 110, 96), name)  # round 4: the R3 rotation advances over the attempted prefix of the WHOLE list
        elif name.startswith('run: A06 a round stopped'):
            self.assertEqual((r['doc']['cur'], r['doc']['done'], r['doc']['total']), (7, 7, 110), name)  # round 4: stopped after one batch = 7 attempted, the next round starts there
            self.assertIs(r['doc'].get('stopped'), True, name)
        elif name.startswith('run: the stop'):
            self.assertEqual(len(r['argvs']), 1, name)
            self.assertIs(r['doc'].get('stopped'), True, name)
            self.assertEqual(r['n'], 7, name)
        elif name.startswith('step: first'):
            self.assertEqual(r['mem']['run'], '61', name)
            self.assertEqual(r['spawned'][-2:], ['loss-probe', '61'], name)
            self.assertEqual(r['said'] or [], [], name)
        elif name.startswith('step: busy'):
            self.assertTrue(r['stop'], name)  # the walk began while the round ran: the stop mark
            self.assertEqual(len(r['said']), 1, name)
            code, f = r['said'][0]
            self.assertEqual(code, ov_codes.code('OWN-LOSS-ROUND'), name)
            self.assertEqual(dict((k, v) for k, v in f), {'n': 3, 'bad': 1, 'worst': 100, 'best_ms': 13, 'why': 'stopped', 'bar': 20, 's': 60},
                             name)
            self.assertIsNone(r['mem'].get('run'), name)  # busy (walk_ep) at 2000: no new round
            self.assertFalse(r.get('spawned'), name)
        elif name.startswith('step: a lost'):
            self.assertEqual([x[0] for x in r['said']], [ov_codes.code('OWN-LOSS-HELPER')], name)
            self.assertEqual(dict((k, v) for k, v in r['said'][0][1])['why'], 'lost', name)
            self.assertIsNone(r['mem'].get('run'), name)
            self.assertFalse(r.get('spawned'), name)
        elif name.startswith('step: a one-shot'):
            self.assertFalse(r.get('spawned'), name)
            self.assertIsNone(r['mem'].get('run'), name)

    def test_py(self):
        for name, kind, args in self.run_cases():
            self.check(name, kind, self.py_case(kind, args))

    @unittest.skipUnless(LUA, 'lua5.1 not installed (the Lua twin is checked in the gate image)')
    def test_lua_twin(self):
        cases = self.run_cases()
        for _n, kind, args in cases:
            a = args[0]
            if kind == 'lossd_run' and a.get('prefile'):
                ov_exec.write_json(os.path.join(a['ram'], L.FILE), a['prefile'], sync=False)
        got = lua_cases([{'fn': kind, 'args': args} for _n, kind, args in cases])
        for (name, kind, _a), g in zip(cases, got):
            g = dict(g)
            g['said'] = g.get('said') or []
            g['argvs'] = [dict(x, problem=x.get('problem')) for x in g.get('argvs') or []]
            self.check(name, kind, g)

    def test_facts_only_fresh_and_only_while_on(self):
        ram, _root = self.dirs('facts')
        ov_exec.write_json(os.path.join(ram, L.FILE), DOC, sync=False)
        app = FakeApp({'ram': ram, 'settings': {'loss_every': 900}})
        st = LD.facts(app, MODEL, {'loss': {'zz': [1, 1]}}, 200)
        self.assertEqual(st['loss'], {'s1': [0, 12.5], 's2': [19, 50.0], 's4': [0, 9.0], 's24': [0, 12.5], 'h:185.1.0.1': [0, 12.5]})  # a12-113
        app.settings['loss_every'] = 0
        self.assertNotIn('loss', LD.facts(app, MODEL, {'loss': {'s1': [0, 1]}}, 200))  # off: the walk ranks as before a12-112


class Wiring(unittest.TestCase):
    def test_twins_wire_it(self):
        py = (PKG / 'py' / 'ov_main.py').read_text(encoding='utf-8')
        lua = (PKG / 'lua' / 'ov_main.lua').read_text(encoding='utf-8')
        for x in ('st = ov_lossd.facts(self, model, st, now)', 'ov_lossd.step(self, model, st, wan, now)', 'ov_lossd.stop(self)',
                  "'loss-probe': lambda", "'loss': ov_lossd.read(self)"):
            self.assertIn(x, py)
        for x in ('st=LD.facts(self,model,st,now)', 'LD.step(self,model,st,wan,now)', 'LD.stop(self)', "['loss-probe']=function",
                  'loss=LD.read(self)'):
            self.assertIn(x, lua)
        self.assertLess(py.index('st = ov_lossd.facts('), py.index('act, st = ov_provctl.decide_providers('))
        self.assertLess(lua.index('st=LD.facts('), lua.index('act,st=PC.decide_providers('))

    def test_settings_and_codes(self):
        import ov_main
        self.assertEqual((ov_main.SETTINGS['loss_every'], ov_main.SETTINGS['loss_bad']), (300, 20))  # a13-122: every 5 minutes
        self.assertEqual((ov_main.MIN_SETTING['loss_every'], ov_main.MAX_SETTING['loss_every']), (0, 86400))
        self.assertIn('loss_bad', ov_main.App.PAGE_SAVE)
        self.assertIn('loss_every', ov_main.App.RELOAD_KEYS)
        self.assertEqual(ov_ctl.CFG['loss_bad'], 20)
        self.assertEqual((ov_codes.code('OWN-LOSS-ROUND'), ov_codes.code('OWN-LOSS-HELPER')), ('VPN-OWN-700', 'VPN-OWN-701'))
