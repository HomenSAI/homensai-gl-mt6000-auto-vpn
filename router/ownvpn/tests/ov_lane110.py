# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 stage 2 (golden-rule hunt): the LANE side of the stateful harness. ov_stateful110.Run drives the pair only; this
module drives the pair AND one lane (channel c2 = WireGuard t2 with k servers + an OpenVPN member v2) through the REAL ov_ctl.decide +
ov_ctl.decide_lanes on a 1-s tick, with the event vocabulary of the harness (wg_dead / wg_alive for the pair, l_dead / l_alive / l_all for
the lane servers, v2_dead / v2_alive, wan_down, gone (the owner removes a lane server), pair off). Same recording of the controller calls as
ov_stateful110.Run (.calls) so the Lua twin (ov_driver_stateful110.lua, now with decide_lanes) replays it.
The OpenVPN side is a stub (the pair's v1 always answers, the lane's v2 answers while v2alive; its executor reports no host to try:
ovpn_next false): the OpenVPN walk of a lane is the executor's (stand / test_ov_lane87); what is judged here is the golden rule INSIDE the
lane (every server once, then the second stage) and the independence of the lane and the pair (G8)."""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ov_stateful110 as S  # noqa: E402  (puts the module's py/ on the path)
import ov_ctl  # noqa: E402
import ov_model  # noqa: E402
from test_ov_srv import wg, entry, host  # noqa: E402

PENDING_WAIT = ov_ctl.CFG['pending_wait']


def model(n, k, ids_l=None):
    ids_l = ids_l or ['l%d' % i for i in range(1, k + 1)]
    sv = [wg('s%d' % i, '203.0.113.%d' % i) for i in range(1, n + 1)] + [wg(l, '203.0.114.%d' % (i + 1)) for i, l in enumerate(ids_l)]
    return {'schema': 1, 'country_mode': 'strict',
            'identities': [{'id': 'i1', 'address': ['10.5.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'}],
            'servers': sv,
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'identity': 'i1', 'servers': ['s%d' % i for i in range(1, n + 1)],
                         'active': 's1', 'countries': ['de'], 'cost': 0},
                        {'id': 't2', 'dev': 'ovw2', 'kind': 'wg', 'identity': 'i1', 'servers': list(ids_l), 'active': ids_l[0],
                         'countries': ['de'], 'cost': 0}],
            'openvpn': [entry('v1', [host('198.51.100.1', id='h1', country='de')]), entry('v2', [host('198.51.100.4', id='h4', country='de')])],
            'channels': [{'id': 'c1', 'role': 'pair', 'table': 5201, 'prio': 5290, 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1'},
                         {'id': 'c2', 'role': 'lane', 'table': 5202, 'prio': 5212, 'mark': '0x00020000', 'members': ['t2', 'v2'],
                          'active': 't2', 'targets': {'set': 'dst_net1', 'list': '/etc/x.list'}, 'fallback': {'on': False}}],
            'own': {'v': 1, 'rev': 3, 'edits': True}, 'notes': []}


LANE_CFG = {'dst_net1': {'character': 'normal', 'other_country': False, 'other_protocol': True, 'return_after': 120}}


class LaneRun:
    """spec: {n, k, ticks, bridge, lane_cfg (the set's settings), cfg, order, events: [[t, kind, arg]]}; kinds: wg_dead / wg_alive (pair server
    s<i>), wg_all, l_dead / l_alive (lane server l<i>), l_all (arg dead|alive), v2_dead / v2_alive, wan_down (arg s), gone (arg l<i>: the owner
    removes the lane server), cfg (arg dict), lane_off (the lane channel leaves the model) / lane_on"""

    def __init__(self, spec, record=False):
        self.spec, self.record = spec, record
        self.calls, self.lane_attempts, self.pair_attempts, self.switches, self.problems, self.timeline = [], [], [], [], [], []
        self.gone = set()

    def call(self, fn, *args):
        if self.record:
            self.calls.append({'fn': fn, 'args': json.loads(json.dumps(args))})
        out = getattr(ov_ctl, fn)(*args)
        if self.record:
            self.calls[-1]['out'] = json.loads(json.dumps(out))
        return out

    def run(self):
        sp = self.spec
        n, k = sp['n'], sp['k']
        mdl = model(n, k)
        lane_ids = ['l%d' % i for i in range(1, k + 1)]
        if sp.get('start'):
            mdl['tunnels'][1]['active'] = lane_ids[sp['start'] % k]
        cfg = dict({'bridge': sp.get('bridge', 'off'), 'return_primary': 'never', 'fails_needed': 2, 'restart': 'on', 'attempts_per_min': 99,
                    'budget_lane': 99, 'server_order': sp.get('order', 'fastest')}, **(sp.get('cfg') or {}))
        lcfg = copy.deepcopy(LANE_CFG)
        lcfg['dst_net1'].update(sp.get('lane_cfg') or {})
        st = {}
        wg_alive = {'s%d' % i for i in range(1, n + 1)}
        l_alive = set(lane_ids)
        v2_alive = True
        wan, wan_back = True, None
        lane_in = True
        evs = sorted(sp['events'], key=lambda x: x[0])
        ei, up = 0, 0
        carried_lane = mdl['tunnels'][1]['active']
        while up < sp['ticks']:
            while ei < len(evs) and evs[ei][0] <= up:
                _, kd, arg = evs[ei]
                ei += 1
                if kd == 'wg_dead':
                    wg_alive.discard(arg)
                elif kd == 'wg_alive':
                    wg_alive.add(arg)
                elif kd == 'wg_all':
                    wg_alive = set() if arg == 'dead' else {'s%d' % i for i in range(1, n + 1)}
                elif kd == 'l_dead':
                    l_alive.discard(arg)
                elif kd == 'l_alive':
                    l_alive.add(arg)
                elif kd == 'l_all':
                    l_alive = set() if arg == 'dead' else set(lane_ids)
                elif kd == 'v2_dead':
                    v2_alive = False
                elif kd == 'v2_alive':
                    v2_alive = True
                elif kd == 'wan_down' and wan:
                    wan, wan_back = False, up + arg
                elif kd == 'gone':
                    mdl = copy.deepcopy(mdl)
                    mdl['tunnels'][1]['servers'].remove(arg)
                    self.gone.add(arg)
                elif kd == 'cfg':
                    cfg = dict(cfg, **arg)
                elif kd == 'lane_off':
                    lane_in = False
                elif kd == 'lane_on':
                    lane_in = True
            if not wan and wan_back is not None and up >= wan_back:
                wan, wan_back = True, None
            m = mdl if lane_in else dict(mdl, channels=[c for c in mdl['channels'] if c['role'] == 'pair'])
            t1 = m['tunnels'][0]
            t2 = m['tunnels'][1]
            c1 = m['channels'][0]
            c2 = next((c for c in m['channels'] if c['id'] == 'c2'), None)
            probes = {'t1': {'ok': wan and t1['active'] in wg_alive}, 'v1': {'ok': wan},
                      't2': {'ok': wan and t2['active'] in l_alive}, 'v2': {'ok': wan and v2_alive}}
            facts = {'ovpn_next': {'v1': False, 'v2': False}, 'ovpn_wait': {}, 'ovpn_fresh': {}}
            wan_arg = None if wan else False
            act, st = self.call('decide', m, st, probes, up, cfg, wan_arg, facts)
            dt = 1
            if act.get('do') == 'switch' and act.get('channel') == 'c1':
                st = self.call('after', st, act, True, up, cfg)
                mdl = ov_model.switch_member(mdl, act['channel'], act['tunnel'])[0]
                self.switches.append((up, 'c1', act['tunnel']))
            elif act.get('do') in ('server', 'restart') and act.get('tunnel') == 't1':
                sid = act['server'] if act['do'] == 'server' else t1['active']
                if act['do'] == 'server':
                    self.pair_attempts.append((up, sid))
                if act.get('optional') or act.get('fresh') or act.get('async'):
                    if act['do'] == 'server':
                        mdl = ov_model.apply_server(mdl, 't1', sid)
                    st = self.call('start_pending', st, act, up, cfg)
                else:
                    ok = wan and sid in wg_alive
                    a2 = act if ok else dict(act, silent=6, diag=ov_ctl.C('OWN-HS-SILENT'))
                    st = self.call('after', st, a2, ok, up, cfg)
                    if ok and act['do'] == 'server':
                        mdl = ov_model.apply_server(mdl, 't1', sid)
                    dt = 1 if ok else 6
            if c2 is not None:
                m2 = mdl if lane_in else m
                la, st = self.call('decide_lanes', m2, st, probes, up, cfg, lcfg, wan_arg, facts)
                self.timeline.append((up, c2['active'], probes[c2['active']]['ok'] if c2['active'] in probes else False))
                if la.get('do') == 'switch':
                    st = self.call('after', st, la, True, up, cfg)
                    mdl = ov_model.switch_member(mdl, la['channel'], la['tunnel'])[0]
                    self.switches.append((up, 'c2', la['tunnel']))
                elif la.get('do') in ('server', 'restart'):
                    sid = la.get('server') if la['do'] == 'server' else next((t['active'] for t in mdl['tunnels'] if t['id'] == la['tunnel']), '')  # an OpenVPN member (v2) has no server list here: its executor is a stub
                    if la['do'] == 'server' and la.get('tunnel') == 't2':
                        if sid in self.gone:
                            self.problems.append(('I-GONE', up, 'lane server %s attempted after the owner took it away' % sid))
                        self.lane_attempts.append((up, sid))
                        mdl = ov_model.apply_server(mdl, 't2', sid)
                    elif la['do'] == 'restart' and sid in self.gone:
                        self.problems.append(('I-GONE', up, 'lane server %s restarted after the owner took it away' % sid))
                    st = self.call('start_pending', st, la, up, cfg)
            if self.record:
                self.calls.append({'fn': 'clear_ev'})
            st['ev'] = []
            st = self.call('prune', st, up, cfg)
            up += dt
        self.final = {'lane': mdl['channels'][1]['active'], 'lane_server': mdl['tunnels'][1]['active'], 'pair': mdl['channels'][0]['active'],
                      'pair_server': mdl['tunnels'][0]['active']}
        return self


def lua_replay(run):
    """the Lua twin on the recorded calls (the same driver as ov_stateful110, which knows decide_lanes too)"""
    return S.lua_replay(run)


# -- the lane scenarios (matrix rows ds M051-M075 M083-M085 M098, gl M034-M036 M055 M084 M093 M098) --------------------------------------
LSCN = []


def lsc(sid, nano, title, events, checks, bridges=('off',), **opt):
    LSCN.append(dict(id=sid, nano=nano, title=title, events=events, checks=tuple(checks), bridges=bridges, opt=opt))


lsc('LA01', 'ds M051 M064 gl M035', 'a lane dies completely, other_protocol on, its OpenVPN member answers: every server once, then the other protocol',
    [(30, 'l_all', 'dead')], ('l_all', 'l_once'), n=3, k=5, ticks=300)
lsc('LA02', 'ds M052 M063 gl M034', 'the same with other_protocol OFF: the lane walks its servers and never takes its OpenVPN member',
    [(30, 'l_all', 'dead')], ('l_once', 'l_noswitch'), n=3, k=5, ticks=300, lane_cfg={'other_protocol': False})
lsc('LA03', 'ds M063 gl M041', 'the lane and its other protocol are both dead: the lane walks, never switches to a dead member',
    [(30, 'l_all', 'dead'), (30, 'v2_dead', None)], ('l_once', 'l_noswitch'), n=3, k=4, ticks=300)
lsc('LA04', 'ds M072 M074 M075 gl M034 M098', 'the pair and the lane fail at the same moment: independent walks (the pair walk is the same without the lane)',
    [(30, 'l_all', 'dead'), (30, 'wg_all', 'dead')], ('l_once', 'indep'), bridges=('off', 'on'), n=4, k=4, ticks=300)
lsc('LA05', 'ds M073 gl M034', 'only the pair fails: the lane is not touched (no lane attempt, no lane switch)',
    [(30, 'wg_all', 'dead')], ('l_quiet', 'indep'), bridges=('off', 'on'), n=4, k=4, ticks=300)
lsc('LA06', 'ds M070 gl M025 M026', 'a lane server that failed answers again in the middle of the walk: not tried again in the round',
    [(30, 'l_all', 'dead'), (36, 'l_alive', 'l2')], ('l_once',), n=3, k=5, ticks=300)
lsc('LA07', 'ds M059 M061 gl M005', 'the lane stands on the LAST server, list order: the wrap goes to the first one',
    [(30, 'l_all', 'dead')], ('l_all', 'l_once', 'l_order'), n=3, k=5, ticks=300, start=4, order='list')
lsc('LA08', 'ds M067 M068 gl M016', 'the owner removes a lane server before the walk reaches it',
    [(25, 'gone', 'l3'), (30, 'l_all', 'dead')], ('l_all', 'l_once'), n=3, k=5, ticks=300)
lsc('LA09', 'ds M083 gl M036', 'the lane is on its OpenVPN member, its home WireGuard server answers again: home after return_after, not before',
    [(30, 'l_all', 'dead'), (150, 'l_all', 'alive')], ('l_home',), n=3, k=3, ticks=500)
lsc('LA10', 'ds M084 M085', 'the lane home flaps inside the return window: no early return',
    [(30, 'l_all', 'dead'), (150, 'l_all', 'alive'), (180, 'l_all', 'dead'), (200, 'l_all', 'alive')], ('l_home',), n=3, k=3, ticks=600)
lsc('LA11', 'ds M066 gl M013', 'the WAN goes down in the middle of a lane walk',
    [(30, 'l_all', 'dead'), (40, 'wan_down', 20)], ('l_once', 'l_nowan'), n=3, k=5, ticks=300)
lsc('LA12', 'ds M053 M054 M055 gl M055 M056', 'the lane channel leaves the model (switched off) in the middle of its walk and comes back',
    [(30, 'l_all', 'dead'), (40, 'lane_off', None), (80, 'lane_on', None)], ('l_pair_only',), n=3, k=5, ticks=300)
lsc('LA13', 'ds M062 gl M040', 'a lane list of ONE server, other_protocol on: one attempt (none), then the other protocol',
    [(30, 'l_all', 'dead')], ('l_all',), n=3, k=1, ticks=300)
lsc('LA14', 'ds M071 gl M071', 'all lane servers dead then one comes back (other_protocol off): no crash, no other protocol (the recovery needs the background check: stand)',
    [(30, 'l_all', 'dead'), (200, 'l_alive', 'l3')], ('l_once', 'l_noswitch'), n=3, k=4, ticks=500, lane_cfg={'other_protocol': False})


def lane_runs():
    out = []
    for row in LSCN:
        for br in row['bridges']:
            o = row['opt']
            sp = {'n': o.get('n', 3), 'k': o.get('k', 4), 'ticks': o.get('ticks', 300), 'bridge': br, 'events': [list(e) for e in row['events']]}
            for key in ('start', 'order', 'lane_cfg', 'cfg'):
                if o.get(key) is not None:
                    sp[key] = o[key]
            out.append(('%s-%s' % (row['id'], br), row, sp))
    return out


def lchk_l_all(run):
    """G1/G2 inside the lane: the lane takes its other protocol only after every server of its channel was attempted"""
    sw = next((x for x in run.switches if x[1] == 'c2'), None)
    if sw is None:
        return []
    k = run.spec['k']
    ids = ['l%d' % i for i in range(1, k + 1)]
    start = ids[(run.spec.get('start') or 0) % k]
    need = (set(ids) - {start}) - run.gone
    got = {x[1] for x in run.lane_attempts if x[0] <= sw[0]}
    return ['G1/G2 lane: moved to %s at %d, never attempted: %s' % (sw[2], sw[0], sorted(need - got))] if need - got else []


def lchk_l_once(run):
    """G5 inside the lane: the first round (up to k-1 attempts) tries no server twice"""
    k = run.spec['k']
    first = [x[1] for x in run.lane_attempts][:max(k - 1, 1)]
    return ['G5 lane: a server attempted twice in the first round: %s' % first] if len(first) != len(set(first)) else []


def lchk_l_noswitch(run):
    sw = [x for x in run.switches if x[1] == 'c2']
    return ['lane moved to %s at %d (its other protocol is off / dead)' % (sw[0][2], sw[0][0])] if sw else []


def lchk_l_order(run):
    k = run.spec['k']
    st = run.spec.get('start') or 0
    exp = ['l%d' % (((st + i) % k) + 1) for i in range(1, k)]
    got = [x[1] for x in run.lane_attempts][:len(exp)]
    return ['order lane: tried %s, the list order after the carrier with the wrap is %s' % (got, exp[:len(got)])] if got != exp[:len(got)] else []


def lchk_l_quiet(run):
    return ['the lane was touched: attempts %s switches %s' % (run.lane_attempts[:3], [x for x in run.switches if x[1] == 'c2'])] \
        if run.lane_attempts or any(x[1] == 'c2' for x in run.switches) else []


def lchk_indep(run):
    """G8: the pair's walk (its attempts and switches) is the same as in a run WITHOUT the lane"""
    sp = copy.deepcopy(run.spec)
    sp['events'] = [[0, 'lane_off', None]] + [e for e in sp['events'] if not e[1].startswith('l_') and e[1] not in ('gone',)]
    base = LaneRun(sp).run()
    a = [(x[0], x[1]) for x in run.pair_attempts]
    b = [(x[0], x[1]) for x in base.pair_attempts]
    sa = [x for x in run.switches if x[1] == 'c1']
    sb = [x for x in base.switches if x[1] == 'c1']
    out = []
    if a != b:
        out.append('G8: the pair attempts differ with the lane: %s vs %s without' % (a[:6], b[:6]))
    if sa != sb:
        out.append('G8: the pair switches differ with the lane: %s vs %s without' % (sa, sb))
    return out


def lchk_l_home(run):
    """G7: the lane goes home (switch c2 -> t2) only after the home server answered return_after s without a break"""
    ra = ((run.spec.get('lane_cfg') or {}).get('return_after')) or LANE_CFG['dst_net1']['return_after']
    cur, state = True, {}
    ts = sorted((e[0], e[2]) for e in run.spec['events'] if e[1] == 'l_all')
    for t in range(run.spec['ticks'] + 60):
        for te, a in ts:
            if te == t:
                cur = (a == 'alive')
        state[t] = cur
    out = []
    for t, tun in [(x[0], x[2]) for x in run.switches if x[1] == 'c2']:
        if tun == 't2' and not all(state.get(k, False) for k in range(int(t - ra), int(t))):
            out.append('G7 lane: went home at %d but its home did not answer all of the last %d s' % (t, ra))
    return out


def lchk_l_nowan(run):
    out = []
    for t0, k, arg in run.spec['events']:
        if k == 'wan_down':
            out += ['lane attempt %s at %d inside the WAN outage %d..%d' % (sid, t, t0, t0 + arg) for t, sid in run.lane_attempts
                    if t0 + 5 < t < t0 + arg]
    return out[:2]


def lchk_l_pair_only(run):
    """the lane channel left the model: no lane attempt / switch while it is out (the pair goes on)"""
    out_from = next((e[0] for e in run.spec['events'] if e[1] == 'lane_off'), None)
    back = next((e[0] for e in run.spec['events'] if e[1] == 'lane_on'), 10 ** 9)
    bad = [x for x in run.lane_attempts if out_from is not None and out_from < x[0] < back]
    return ['lane attempts while the lane is off: %s' % bad[:2]] if bad else []


def lchk_l_end_ok(run):
    t = run.timeline[-1]
    return [] if t[2] else ['end state: lane %s does not answer' % t[1]]


LCHECKS = {'l_all': lchk_l_all, 'l_once': lchk_l_once, 'l_noswitch': lchk_l_noswitch, 'l_order': lchk_l_order, 'l_quiet': lchk_l_quiet,
           'indep': lchk_indep, 'l_home': lchk_l_home, 'l_nowan': lchk_l_nowan, 'l_pair_only': lchk_l_pair_only, 'l_end_ok': lchk_l_end_ok}
LRUNS = lane_runs()
LKNOWN = {}


def run_lane(rid, row, sp, twin=True):
    r = LaneRun(sp, record=bool(twin and S.LUA)).run()
    probs = ['%s: %s' % (p[0], p[2]) for p in r.problems]
    for name in row['checks']:
        probs += ['%s: %s' % (name, m) for m in LCHECKS[name](r)]
    if twin and S.LUA:
        d = S.lua_replay(r)
        if d:
            probs.append('TWIN: the Lua twin differs at call %s %s: py=%s lua=%s' % (d['i'], d['fn'], str(d['py'])[:300], str(d['lua'])[:300]))
    return probs, r
