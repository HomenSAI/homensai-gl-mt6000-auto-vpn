# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-111 item 31: a STATEFUL random test of the PROVIDER level (main NordVPN -> reserve Proton and back). Tests only; a small
seeded generator (the same seed = the same run), like ov_stateful110.

One run = the REAL ov_provctl.decide_providers (over the REAL ov_ctl.decide of each tier), its after / pending / prune bookkeeping, the REAL
OpenVPN executor policy per provider (ov_ovprof.pick, ov_ovpn.may_try / started / soft_failed / auth_failed / connected - every provider its
own executor state = its own login pace), the REAL route model (ov_model.switch_tier / switch_member / apply_server) and the REAL provider
memory on flash at a power cut (ov_persist.snapshot / file / restore with st['prov']), one tick = 1 s over a sequence of events of the Nano
matrix vocabulary (failover111/matrix-merged.json): proto_dead / proto_alive (provider, wg|ovpn), srv_dead / srv_alive / test_answer
(provider, server), provider_dead / provider_alive, reserve_down / reserve_up (the reserve's WireGuard servers), wan_down (s), power_cut,
ovpn_refuse / ovpn_accept (provider), proton_session_taken / proton_session_free, owner_failover on|off, owner_reserve_remove, owner_remove
(provider, server), bridge_on / bridge_off, provider_bridge on|off, hold_country cc|off, manual reserve|primary, owner_plan n.

The world: the main provider = WireGuard t1 (servers w1..wn, country de) + OpenVPN v1 (hosts 1..m); the reserve (Proton Free, ONE connection) =
WireGuard t3 (servers p1..pr, country us) + OpenVPN v2 (hosts 1..q). A Proton session = the reserve's WireGuard kept up OR its OpenVPN process.

Invariants (the judge, spec 6.3 G10-G24):
  I-NODIRECT        the pair's carrier is always one of its own tunnels (main or reserve); never gl-restore (G4/G24)
  I-PROV-ONLY-EXHAUSTED  560 why=walk only when every main server alive at that moment was attempted in the episode (G10/G11); the LAN
                    never on the reserve before (only 562 with provider_bridge, 564 flap, owner)
  I-PROV-BRIDGE     562 only with the bridge on, provider_bridge on and the LAN dark >= provider_bridge_after s (a13-146: or why=silent with
                    provider_bridge_silent on and >= SILENT_N silent servers of the main provider; a13-149: 1)
  I-PROV-ORDER      the reserve's OpenVPN login only with its WireGuard down (568 before it, one connection) (G13)
  I-SESS            never two Proton sessions at once with one connection (our WireGuard + our OpenVPN) (G23)
  I-PROV-RETURN     563 why=steady only after the main member answered >= the return window (120, doubled by each 564 up to 960) (G15)
  I-PROV-WAN        no 560 / 562 / 563 / 564 while the WAN is down (G21)
  I-PROV-BOOT       after a power cut no LAN on the reserve before fails_needed verdicts of the main one; 561 / 566 not twice per outage (G20)
  I-PROV-PACE       the logins of each provider keep their own gap; a refusal of one never pauses the other (G23)
  I-PROV-TEST       the main provider alive again is back within a bound while the reserve carries (G14/G15 liveness)
  I-GONE            a server the owner removed is never attempted
  I-TWIN            the Lua twin replays every call of ov_provctl (the same outputs)"""
import copy
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent.parent / 'files' / 'usr' / 'lib' / 'homensai-ov'
LIBLUA = (PKG / 'lua').resolve()
sys.path.insert(0, str(PKG / 'py'))
sys.path.insert(0, str(HERE))
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_main  # noqa: E402
import ov_model  # noqa: E402
import ov_ovpn as O  # noqa: E402
import ov_ovprof as P  # noqa: E402
import ov_persist  # noqa: E402
import ov_prov  # noqa: E402
import ov_provctl as PC  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
ATTEMPT, WG_SILENT = 10, 6
OCFG = {'login_gap': 15, 'unclean_pause': 15}  # shorter account pacing (more walk per simulated minute; the rules are the same)
EVENTS = ('provider_dead', 'provider_alive', 'proto_dead', 'proto_alive', 'srv_dead', 'srv_alive', 'reserve_down', 'reserve_up', 'wan_down',
          'power_cut', 'ovpn_refuse', 'ovpn_accept', 'proton_session_taken', 'proton_session_free', 'owner_failover', 'owner_reserve_remove',
          'owner_remove', 'bridge_on', 'bridge_off', 'provider_bridge', 'hold_country', 'manual', 'owner_plan', 'test_answer')
WEIGHTS = (14, 12, 8, 6, 6, 8, 6, 5, 4, 8, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 1, 2, 1, 4)
CODES_MOVE = ('OWN-PROVIDER-FAILOVER', 'OWN-PROVIDER-BRIDGE', 'OWN-PROVIDER-RETURN', 'OWN-PROVIDER-RETURN-FLAP')


def model_two(n, m, r, q):
    """main: t1 (w1..wn, nordvpn, de) + v1 (m hosts); reserve: t3 (p1..pr, proton, us) + v2 (q hosts); the pair c1 = [t1, v1]."""
    ws = ['w%d' % i for i in range(1, n + 1)]
    ps = ['p%d' % i for i in range(1, r + 1)]
    servers = [{'id': x, 'host': '10.9.0.%d' % (i + 1), 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1', 'pub': 'N%d' % i,
                'keepalive': 25, 'psk': None, 'name': 'de%d.nordvpn.com' % (1000 + i), 'provider': 'nordvpn'} for i, x in enumerate(ws)]
    servers += [{'id': x, 'host': '10.7.0.%d' % (i + 1), 'port': 51820, 'usable': True, 'country': 'us', 'identity': 'i3', 'pub': 'R%d' % i,
                 'keepalive': 25, 'psk': None, 'name': 'US-FREE#%d' % (100 + i), 'provider': 'proton'} for i, x in enumerate(ps)]
    model = {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420, 'provider': 'nordvpn'},
                            {'id': 'i3', 'address': ['10.2.0.2/32'], 'mtu': 1420, 'provider': 'proton'}],
             'servers': servers,
             'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': list(ws), 'active': ws[0], 'identity': 'i1', 'countries': ['de']},
                         {'id': 't3', 'dev': 'ovw2', 'kind': 'wg', 'servers': list(ps), 'active': ps[0], 'identity': 'i3'}],
             'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1', 'provider': 'nordvpn',
                          'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, m + 1)]}],
             'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1', 'prio': 5290, 'table': 5201}],
             'providers': [{'name': 'proton', 'role': 'reserve', 'plan': 1}]}
    if q:
        model['openvpn'].append({'id': 'v2', 'kind': 'ovpn', 'dev': 'ovo2', 'provider': 'proton',
                                 'servers': [{'host': '10.6.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, q + 1)]})
    return ov_prov.attach_reserve(model, 0, 1)


class _T:
    """the OpenVPN executor of one member (entry, idx, st, cfg, ep, carrying)"""
    def __init__(self, entry, cfg):
        self.entry, self.idx, self.st, self.cfg, self.ep, self.carrying = entry, None, {}, cfg, None, False


def gen_spec(seed, nev=None):
    rnd = random.Random(seed)
    n, m, r, q = rnd.randint(2, 5), rnd.randint(1, 3), rnd.randint(1, 3), rnd.randint(0, 2)
    ticks = rnd.choice((900, 1200, 1500))
    evs = []
    t = rnd.randint(20, 60)
    for _ in range(nev if nev is not None else rnd.randint(3, 10)):
        k = rnd.choices(EVENTS, WEIGHTS)[0]
        prov = rnd.choice(('nord', 'nord', 'proton'))
        if k in ('proto_dead', 'proto_alive'):
            arg = [prov, rnd.choice(('wg', 'ovpn'))]
        elif k in ('srv_dead', 'srv_alive', 'test_answer', 'owner_remove'):
            arg = [prov, rnd.randint(1, n if prov == 'nord' else r)]
        elif k in ('provider_dead', 'provider_alive', 'ovpn_refuse', 'ovpn_accept'):
            arg = prov
        elif k == 'wan_down':
            arg = rnd.choice((20, 60, 120))
        elif k in ('owner_failover', 'provider_bridge'):
            arg = rnd.choice(('on', 'off'))
        elif k == 'hold_country':
            arg = rnd.choice(('de', 'us', 'off'))
        elif k == 'manual':
            arg = rnd.choice(('reserve', 'primary'))
        elif k == 'owner_plan':
            arg = rnd.choice((1, 2))
        else:
            arg = None
        evs.append([t, k, arg])
        t += rnd.randint(30, 400)
    # the main scenario of item 31: the main provider dies whole in most runs
    if rnd.random() < 0.6:
        evs.append([rnd.randint(30, 200), 'provider_dead', 'nord'])
        if rnd.random() < 0.7:
            evs.append([rnd.randint(400, ticks - 100), 'provider_alive', 'nord'])
        if rnd.random() < 0.5:  # critic -111: a power cut in a provider phase (the walk, the reserve carrying, the way back)
            evs.append([rnd.randint(150, ticks - 200), 'power_cut', None])
    # critic -111: the account pacing at the real defaults (the login gap 120 s, the owner's new default 60 s)
    return {'seed': seed, 'n': n, 'm': m, 'r': r, 'q': q, 'ticks': ticks, 'bridge': rnd.choice(('on', 'off')),
            'provider_bridge': rnd.choice((0, 1)), 'gap': rnd.choice((60, 120)), 'events': sorted(evs, key=lambda x: x[0])}


class Run:
    def __init__(self, spec, record=False):
        self.spec, self.record = spec, record
        self.d = tempfile.mkdtemp(prefix='sf111-')
        self.calls, self.problems, self.journal, self.attempts = [], [], [], []
        self.moves = []  # (t, code, why, to)
        self._prov_ep = None  # the start of the main provider's outage (its first attempt after the LAN on it went dark)
        self._live = None

    def call(self, fn, *args):
        if self.record:
            self.calls.append({'fn': 'ov_provctl.' + fn, 'args': json.loads(json.dumps(args))})
        out = getattr(PC, fn)(*args)
        if self.record:
            self.calls[-1]['out'] = json.loads(json.dumps(out))
        return out

    def run(self):
        try:
            return self._run()
        finally:
            shutil.rmtree(self.d, ignore_errors=True)

    def say(self, t, code, **kw):
        self.journal.append('%.0f %s %s' % (t, code, ' '.join('%s=%s' % (k, kw[k]) for k in sorted(kw) if kw[k] is not None)))

    def _new_app(self):
        conf, ram = os.path.join(self.d, 'conf'), os.path.join(self.d, 'ram%d' % self.boot)
        os.makedirs(conf, exist_ok=True)
        os.makedirs(ram, exist_ok=True)
        app = ov_main.App(conf, ram, out=lambda line: None)
        app.settings['test'] = 'off'
        return app

    # -- the world ------------------------------------------------------------------------------------------------------------------
    def _run(self):
        sp = self.spec
        model = model_two(sp['n'], sp['m'], sp['r'], sp['q'])
        self.model0 = model
        c0 = model['channels'][0]
        rmem = c0['reserve']['members']
        cfg = {'bridge': sp['bridge'], 'return_primary': 'never', 'test': 'off', 'fails_needed': 3, 'provider_bridge': sp['provider_bridge'],
               'provider_failover': 1, 'provider_return_after': 120, 'provider_bridge_after': 180, 'reserve_plan': 1,
               'provider_bridge_silent': sp.get('provider_bridge_silent', 1)}  # a13-146: the silent-provider bridge (on by default)
        self.cfg = cfg
        need = 3
        self.boot, self.base = 0, 0.0
        app = self._new_app()
        ocfg = dict(OCFG, login_gap=sp['gap'], unclean_pause=sp['gap']) if sp.get('gap') else dict(OCFG)
        ex = {'v1': _T(model['openvpn'][0], dict(ocfg))}
        if sp['q']:
            ex['v2'] = _T(model['openvpn'][1], dict(ocfg))
        ex['v1'].idx, ex['v1'].carrying = 0, True
        app._ov = ex
        alive = {'nord': set(s['id'] for s in model['servers'] if s['identity'] == 'i1'),
                 'proton': set(s['id'] for s in model['servers'] if s['identity'] == 'i3')}
        hosts_alive = {'v1': set(h['host'] for h in ex['v1'].entry['servers']),
                       'v2': set(h['host'] for h in ex['v2'].entry['servers']) if 'v2' in ex else set()}
        refused = {'v1': False, 'v2': False}
        taken = False  # the Proton account is connected elsewhere (proton_session_taken)
        gone = set()
        up = set(c0['reserve']['keep'])  # the reserve tunnels kept up (WireGuard: a kernel peer; OpenVPN: a process)
        st, t_up = {}, 0
        wan, wan_back = True, None
        win = 120  # the expected return window (I-PROV-RETURN), doubled by 564
        dark_since = None
        boot_at = 0
        said561 = []  # (t, ep)
        prim_ok_since = {}
        evs = list(sp['events'])
        ei = 0
        last_login = {'v1': None, 'v2': None}
        man = None
        while self.base + t_up < sp['ticks']:
            now_abs = self.base + t_up
            while ei < len(evs) and evs[ei][0] <= now_abs:
                _, k, arg = evs[ei]
                ei += 1
                pv = 'nord' if (arg == 'nord' or (isinstance(arg, list) and arg[0] == 'nord')) else 'proton'
                tun, vid = ('t1', 'v1') if pv == 'nord' else ('t3', 'v2')
                allw = [s['id'] for s in model['servers'] if s['identity'] == ('i1' if pv == 'nord' else 'i3')]
                if k == 'provider_dead':
                    alive[pv] = set()
                    hosts_alive[vid] = set()
                elif k == 'provider_alive':
                    alive[pv] = set(allw)
                    hosts_alive[vid] = set(h['host'] for h in ex[vid].entry['servers']) if vid in ex else set()
                elif k in ('proto_dead', 'proto_alive'):
                    if arg[1] == 'wg':
                        alive[pv] = set() if k == 'proto_dead' else set(allw)
                    elif vid in ex:
                        hosts_alive[vid] = set() if k == 'proto_dead' else set(h['host'] for h in ex[vid].entry['servers'])
                elif k in ('srv_dead', 'srv_alive', 'test_answer'):
                    sid = ('w%d' if pv == 'nord' else 'p%d') % arg[1]
                    if sid in allw:
                        (alive[pv].discard if k == 'srv_dead' else alive[pv].add)(sid)
                elif k in ('host_dead', 'host_alive'):  # one OpenVPN host i of the provider (the matrix's srv_dead(nord,v1,o1))
                    if vid in ex and 1 <= arg[1] <= len(ex[vid].entry['servers']):
                        h = ex[vid].entry['servers'][arg[1] - 1]['host']
                        (hosts_alive[vid].discard if k == 'host_dead' else hosts_alive[vid].add)(h)
                elif k == 'reserve_down':
                    alive['proton'] = set()
                elif k == 'reserve_up':
                    alive['proton'] = set(s['id'] for s in model['servers'] if s['identity'] == 'i3')
                elif k == 'wan_down' and wan:
                    wan, wan_back = False, now_abs + arg
                elif k == 'ovpn_refuse':
                    refused[vid] = True
                elif k == 'ovpn_accept':
                    refused[vid] = False
                elif k == 'proton_session_taken':
                    taken = True
                elif k == 'proton_session_free':
                    taken = False
                elif k == 'owner_failover':
                    cfg = dict(cfg, provider_failover=1 if arg == 'on' else 0)
                elif k == 'owner_reserve_remove':
                    model = copy.deepcopy(model)
                    model['providers'] = []
                    model['channels'][0].pop('reserve', None)
                elif k == 'owner_remove':
                    sid = ('w%d' if pv == 'nord' else 'p%d') % arg[1]
                    t = ov_model._by_id(model['tunnels'], tun)
                    if t is not None and sid in t['servers'] and sid != t['active'] and len(t['servers']) > 1:
                        model = copy.deepcopy(model)
                        ov_model._by_id(model['tunnels'], tun)['servers'].remove(sid)
                        gone.add(sid)
                elif k in ('bridge_on', 'bridge_off'):
                    cfg = dict(cfg, bridge='on' if k == 'bridge_on' else 'off')
                elif k == 'provider_bridge':
                    cfg = dict(cfg, provider_bridge=1 if arg == 'on' else 0)
                elif k == 'hold_country':
                    model = copy.deepcopy(model)
                    if arg == 'off':
                        model['channels'][0].pop('hold', None)
                    else:
                        model['channels'][0]['hold'] = {'on': True, 'country': arg}
                elif k == 'manual':
                    man = arg
                elif k == 'owner_plan':
                    cfg = dict(cfg, reserve_plan=arg)
                elif k == 'power_cut':
                    st, app, t_up, up, model = self._powercut(st, app, ex, t_up, model, up)
                    boot_at = self.base + t_up
                    now_abs = boot_at
                    dark_since = None
            up = self._daemon_up(model, st, ex)  # critic -111 H1: the kept-up set as the daemon builds it (prov_attach + ov_model.reserve_up)
            for vid in sorted(ex):  # the daemon's ovpn_probe starts a member without a process after the boot (a login under its account's pace)
                tx = ex[vid]
                if getattr(tx, 'boot_start', False) and wan and (vid != 'v2' or 'v2' in up) and tx.idx is not None:
                    hh = tx.entry['servers'][tx.idx]['host']
                    if O.may_try(tx.st, hh, t_up, tx.cfg, {'ev': [], 'ep': tx.ep})[0]:
                        tx.st = O.started(tx.st, t_up, tx.cfg)
                        tx.boot_start = False
                        self.attempts.append((now_abs, vid, hh))
                        if hh in hosts_alive[vid] and not refused[vid]:
                            tx.st, tx.carrying = O.connected(tx.st, hh), True
                        else:
                            tx.st = O.soft_failed(tx.st, hh, t_up, tx.cfg, {'wan_up': wan})[0]
            if not wan and wan_back is not None and now_abs >= wan_back:
                wan, wan_back = True, None
            self.hosts_alive_now, self.refused_now, self.wan_now = hosts_alive, refused, wan  # a12-111 probe: the fake helper's world
            c = model['channels'][0]
            r = c.get('reserve') or {}
            # probes
            probes = {}
            t1 = ov_model._by_id(model['tunnels'], 't1')
            probes['t1'] = {'ok': wan and t1['active'] in alive['nord']}
            e1 = ex['v1']
            probes['v1'] = {'ok': wan and e1.carrying and e1.idx is not None and e1.entry['servers'][e1.idx]['host'] in hosts_alive['v1']}
            t3 = ov_model._by_id(model['tunnels'], 't3')
            if t3 is not None:
                probes['t3'] = {'ok': wan and 't3' in up and t3['active'] in alive['proton']}
            if 'v2' in ex:
                e2 = ex['v2']
                probes['v2'] = {'ok': wan and e2.carrying and e2.idx is not None and e2.entry['servers'][e2.idx]['host'] in hosts_alive['v2']}
            # I-SESS (one Proton connection: our WireGuard kept up + our OpenVPN process)
            sess = int('t3' in up and t3 is not None) + int('v2' in ex and ex['v2'].carrying)
            if sess > int(cfg.get('reserve_plan') or 1):
                self.problems.append(('I-SESS', now_abs, 'two Proton sessions at once (%s)' % sorted(up)))
            carrier = c['active']
            lan_ok = probes.get(carrier, {}).get('ok') is True
            dark_since = None if lan_ok else (dark_since if dark_since is not None else now_abs)
            if lan_ok and carrier in c['members']:
                self._prov_ep = None
            for mm in ('t1', 'v1'):
                prim_ok_since[mm] = (prim_ok_since.get(mm) if prim_ok_since.get(mm) is not None else now_abs) if probes[mm]['ok'] else None
            if carrier not in c['members'] + list(self.model0['channels'][0]['reserve']['members']):  # a removed reserve is released next tick
                self.problems.append(('I-NODIRECT', now_abs, 'the carrier of c1 is %r' % carrier))
            # facts of both executors (per tier: decide_providers narrows them)
            ep = dict((st.get('walk_ep') or {}))
            ep.update(((st.get('prov') or {}).get('rst') or {}).get('walk_ep') or {})
            app.ovpn_ep({'walk_ep': ep})
            nxt = {}
            for vid, tx in ex.items():
                nxt[vid] = self._pick(tx, vid, t_up, None, now_abs)[0] is not None
            w, fr = app.ovpn_waits(t_up)
            unt = app.ovpn_untried(t_up)
            facts = {'ovpn_next': {'v1': nxt['v1']}, 'ovpn_wait': w, 'ovpn_fresh': fr, 'ovpn_untried': unt,
                     'reserve': {'ovpn_next': {k: v for k, v in nxt.items() if k == 'v2'}, 'ovpn_wait': w, 'ovpn_fresh': fr, 'ovpn_untried': unt}}
            if man is not None:
                facts['manual'] = {'tier': man, 'tunnel': (r.get('keep') or [None])[0] if man == 'reserve' else 't1'}
                man = None
            facts = self._facts(facts, t_up, now_abs, ex, cfg)  # a12-111 probe: hook (the fake probe helper's facts)
            act, st = self.call('decide_providers', model, st, probes, t_up, cfg, None if wan else False, facts)
            self._decided(act, st, facts, t_up, now_abs)  # a12-111 probe: hook (the controller's ovprobe_req)
            for e in PC.ev_of(st):
                self.say(now_abs, e['code'], **{k: v for k, v in e.items() if k != 'code' and not isinstance(v, (dict, list))})
                if e['code'] == C('OWN-PROVIDER-EXHAUSTED'):
                    pvv = st.get('prov') or {}
                    if any(x[1] == pvv.get('said') for x in said561) and pvv.get('said') is not None:
                        self.problems.append(('I-PROV-BOOT', now_abs, '561 twice in one outage (ep %s)' % pvv.get('said')))
                    said561.append((now_abs, (st.get('prov') or {}).get('said')))
                if e['code'] == C('OWN-PROVIDER-SESSION-SWAP') and 't3' in up and 'v2' in ex and ex['v2'].carrying:
                    self.problems.append(('I-SESS', now_abs, '568 with both reserve tunnels up'))
            if act.get('do') != 'tier' and c['active'] in (act.get('down') or []) and probes.get(c['active'], {}).get('ok'):
                self.problems.append(('I-PROV-ORDER', now_abs, 'the answering LAN carrier %s taken down by %s %s' % (c['active'], act.get('do'),
                                                                                                                 act.get('tunnel'))))
            if act.get('do') == 'gl-restore':
                self.problems.append(('I-NODIRECT', now_abs, 'gl-restore'))
            dt = 1
            do = act.get('do')
            if do == 'tier':
                code = act['code']
                key = ov_codes.CODES[code]['key']
                if not wan and key in CODES_MOVE:
                    self.problems.append(('I-PROV-WAN', now_abs, '%s while the WAN is down' % code))
                self._judge_move(now_abs, act, model, alive, hosts_alive, ex, cfg, dark_since, prim_ok_since, win, boot_at, need, gone, refused)
                if key == 'OWN-PROVIDER-RETURN-FLAP':
                    win = max(win, min(2 * win, 960))
                frm = c['active']
                model, _code = ov_model.switch_tier(model, 'c1', act['tunnel'])
                for x in act.get('down') or []:
                    up.discard(x)
                    if x in ex:
                        ex[x].carrying = False
                for x in act.get('up') or []:
                    up.add(x)
                self.say(now_abs, code, frm=frm, to=act['tunnel'], why=act.get('why'))
                self.moves.append((now_abs, key, act.get('why'), act['tunnel']))
            elif do == 'keep':
                for x in act.get('down') or []:
                    up.discard(x)
                    if x in ex:
                        ex[x].carrying = False
                for x in act.get('up') or []:
                    up.add(x)
            elif do == 'switch':
                for x in act.get('down') or []:
                    up.discard(x)
                    if x in ex:
                        ex[x].carrying = False
                st = self.call('after_tier', st, act, True, t_up, cfg, model)
                if act.get('tier') == 'reserve':
                    model = ov_model.switch_tier(model, 'c1', act['tunnel'])[0]
                    up.add(act['tunnel'])
                else:
                    model = ov_model.switch_member(model, 'c1', act['tunnel'])[0]
                self.say(now_abs, act.get('code'), to=act['tunnel'], tier=act.get('tier'))
            elif do in ('server', 'restart'):
                tid = act.get('tunnel')
                for x in act.get('down') or []:
                    up.discard(x)
                    if x in ex:
                        ex[x].carrying = False
                for x in act.get('up') or []:
                    up.add(x)
                if tid in ex:
                    st, dt = self._ovpn_step(st, act, ex[tid], tid, t_up, now_abs, cfg, wan, hosts_alive, refused, taken, up, last_login, ex)
                else:
                    st, model, dt = self._wg_step(st, act, model, tid, t_up, now_abs, cfg, wan, alive, gone)
            st = self.call('clear_ev', st)
            st = self.call('prune_tier', st, t_up, cfg)
            # I-PROV-TEST (liveness): a main server alive for long while the reserve carries -> back within the bound
            if c['active'] in (r.get('members') or []) and (st.get('prov') or {}).get('manual') is not True and cfg.get('provider_failover') == 1:
                if alive['nord'] and wan:
                    self._live = self._live if getattr(self, '_live', None) is not None else now_abs
                    if now_abs - self._live > 2400:
                        self.problems.append(('I-PROV-TEST', now_abs, 'the main provider alive %d s, the reserve still carries' % (now_abs - self._live)))
                        self._live = now_abs
                else:
                    self._live = None
            else:
                self._live = None
            t_up += dt
        self.final = {'carrier': model['channels'][0]['active'], 'up': sorted(up)}
        return self

    def _daemon_up(self, model, st, ex):
        """the reserve tunnels the DAEMON keeps up now: prov_attach sets reserve.up = prov.up (else keep), ov_model.reserve_up / ov_mode
        .ovpn_members give the WireGuard peers / the OpenVPN processes - an OpenVPN member outside that set has no process (stopped)"""
        c = model['channels'][0]
        r = c.get('reserve') if isinstance(c.get('reserve'), dict) else None
        if r is None:
            return set()
        pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
        upl = [x for x in (pv.get('up') or r.get('keep') or []) if x in r['members']]
        rv = set(ov_model.reserve_up(dict(c, reserve=dict(r, up=upl))))
        for vid in ('v2',):
            if vid in ex and vid not in rv:
                ex[vid].carrying = False
        return rv

    def _judge_move(self, now_abs, act, model, alive, hosts_alive, ex, cfg, dark_since, prim_ok_since, win, boot_at, need, gone, refused=None):
        key = ov_codes.CODES[act['code']]['key']
        why = act.get('why')
        if key == 'OWN-PROVIDER-FAILOVER' and why == 'walk':
            pv = self._prov_ep
            t0 = pv if pv is not None else 0
            tried = {(x[1], x[2]) for x in self.attempts if x[0] >= t0}
            t1 = ov_model._by_id(model['tunnels'], 't1')
            for sid in t1['servers']:
                if sid in alive['nord'] and ('t1', sid) not in tried and sid != t1['active']:
                    self.problems.append(('I-PROV-ONLY-EXHAUSTED', now_abs, '560 with the live main server %s never tried in the episode' % sid))
            for h in ex['v1'].entry['servers']:
                if h['host'] in hosts_alive['v1'] and ('v1', h['host']) not in tried and not (refused or {}).get('v1'):  # an account refusal ends the walk (F95G-01)
                    self.problems.append(('I-PROV-ONLY-EXHAUSTED', now_abs, '560 with the live main OpenVPN host %s never tried' % h['host']))
            if now_abs - boot_at < need - 1:  # the boot tick is the first verdict
                self.problems.append(('I-PROV-BOOT', now_abs, '560 %d s after the boot (before the main verdicts)' % (now_abs - boot_at)))
        if key == 'OWN-PROVIDER-BRIDGE':
            # a13-146 (owner 20.12): why=silent - earlier than the timer, but only with the rule on and >= SILENT_N silent servers (a13-149: 1)
            early = why == 'silent' and cfg.get('provider_bridge_silent', 1) == 1 and (act.get('silent') or 0) >= PC.SILENT_N  # a13-149: 1 (owner 21.12)
            early = early or why == 'login' and cfg.get('provider_bridge_silent', 1) == 1  # a13-155: instead of a login that takes a lane's session
            if cfg.get('bridge') != 'on' or cfg.get('provider_bridge') != 1 or dark_since is None or (now_abs - dark_since < 180 - 1 and not early):
                self.problems.append(('I-PROV-BRIDGE', now_abs, '562 bridge=%s provider_bridge=%s dark=%s' % (
                    cfg.get('bridge'), cfg.get('provider_bridge'), None if dark_since is None else now_abs - dark_since)))
        if key == 'OWN-PROVIDER-RETURN' and why == 'steady':
            m = act['tunnel']
            ok0 = prim_ok_since.get(m)
            if ok0 is None or now_abs - ok0 < win - 1:
                self.problems.append(('I-PROV-RETURN', now_abs, '563 after %s s of answers (window %d)' % (None if ok0 is None else now_abs - ok0, win)))

    def _wg_step(self, st, act, model, tid, t_up, now_abs, cfg, wan, alive, gone):
        do = act['do']
        t = ov_model._by_id(model['tunnels'], tid)
        sid = act.get('server') if do == 'server' else t['active']
        if sid in gone:
            self.problems.append(('I-GONE', now_abs, 'server %s attempted after the owner took it away' % sid))
        pv = 'nord' if tid == 't1' else 'proton'
        if do == 'server':
            self.attempts.append((now_abs, tid, sid))
        if tid == 't1' and getattr(self, '_prov_ep', None) is None:
            self._prov_ep = now_abs
        ok = wan and sid in alive[pv]
        if act.get('optional') or act.get('fresh') or act.get('async'):
            if do == 'server':
                model = ov_model.apply_server(model, tid, sid)
            st = self.call('start_pending_tier', st, act, t_up, cfg)
            return st, model, 1
        a2 = act if ok else dict(act, silent=WG_SILENT, diag=C('OWN-HS-SILENT'))
        st = self.call('after_tier', st, a2, ok, t_up, cfg, model)
        if do == 'server' and ok:
            model = ov_model.apply_server(model, tid, sid)
        return st, model, 1 if ok else WG_SILENT

    def _ovpn_step(self, st, act, t, tid, t_up, now_abs, cfg, wan, hosts_alive, refused, taken, up, last_login, ex):
        tier = 'reserve' if tid == 'v2' else 'primary'
        if t.carrying and t.idx is not None and t.entry['servers'][t.idx]['host'] not in hosts_alive[tid]:
            t.st = O.soft_failed(t.st, t.entry['servers'][t.idx]['host'], t_up, t.cfg, {'wan_up': wan})[0]
            t.carrying = False
        idx = self._pick(t, tid, t_up, act, now_abs)[0]
        if idx is None:
            st = self.call('after_tier', st, act, False, t_up, cfg, None)
            return st, 1
        h = t.entry['servers'][idx]['host']
        if tid == 'v2' and int(self.cfg.get('reserve_plan') or 1) < 2 and 't3' in up:
            self.problems.append(('I-PROV-ORDER', now_abs, 'the reserve OpenVPN login with its WireGuard up (no 568 break before make)'))
        if tid == 'v1' and getattr(self, '_prov_ep', None) is None:
            self._prov_ep = now_abs
        O.may_try(t.st, h, t_up, t.cfg, {'ev': [], 'ep': t.ep})
        t.st = O.started(t.st, t_up, t.cfg)
        lg = last_login.get(tid)
        if lg is not None and t_up - lg < 0:
            pass
        last_login[tid] = t_up
        st = self.call('start_pending_tier', st, dict(act, tier=tier) if tier == 'reserve' else act, t_up, cfg)
        t.idx = idx
        sess_used = int('t3' in up) + int(any(x.carrying for k, x in ex.items() if k == 'v2' and x is not t))
        limit = tid == 'v2' and (taken or sess_used >= int(self.cfg.get('reserve_plan') or 1))
        ok = wan and h in hosts_alive[tid] and not refused[tid] and not limit
        if ok:
            t.st = O.connected(t.st, h)
            t.carrying = True
            up.add(tid)
        elif wan and (refused[tid] or limit):
            other = ex.get('v1' if tid == 'v2' else 'v2')
            before = copy.deepcopy(other.st.get('paused')) if other is not None else None
            t.st = O.auth_failed(t.st, h, t_up + ATTEMPT, t.cfg, {})[0]
            if other is not None and copy.deepcopy(other.st.get('paused')) != before:
                self.problems.append(('I-PROV-PACE', now_abs, 'a refusal of %s paused the other provider' % tid))
            t.carrying = False
        else:
            t.st = O.soft_failed(t.st, h, t_up + ATTEMPT, t.cfg, {'wan_up': wan})[0]
            t.carrying = False
        self._logged(t, tid, h, ok, t_up, now_abs)  # a12-111 probe: hook (the key calibration after a real login)
        st, _res = self.call('resolve_pending_tier', st, tid, ok, t_up + ATTEMPT, cfg, tier)
        self.attempts.append((now_abs, tid, h))
        return st, ATTEMPT

    # -- a12-111 probe hooks (ov_probe111.ProbeProvRun overrides them; these defaults keep the run of -111 unchanged) --------------
    def _pick(self, t, tid, t_up, act, now_abs):
        return P.pick(t.entry, t.idx, t.st, t_up, t.cfg, ov_main._ovpn_epf(t))

    def _facts(self, facts, t_up, now_abs, ex, cfg):
        return facts

    def _decided(self, act, st, facts, t_up, now_abs):
        return None

    def _logged(self, t, tid, h, ok, t_up, now_abs):
        return None

    def _powercut(self, st, app, ex, t_up, model, up):
        """the power goes: RAM lost (ctl state, executors' processes); the boot restores the walk memory + the provider state from flash"""
        snap = ov_persist.snapshot(st, {})
        saved = json.loads(json.dumps(ov_persist.file(snap, 'b%d' % self.boot, t_up, None, False, ov_persist.used(st, t_up))))
        self.base += t_up + 20
        self.boot += 1
        rs, _info = ov_persist.restore(saved, 'b%d' % self.boot, 0, None, False, ov_ctl._cfg(self.cfg))
        st = rs['ctl'] if rs else {}
        app = self._new_app()
        for vid, t in ex.items():
            lg = [x - t_up - 20 for x in (t.st.get('logins') or [])]
            t.st = {'logins': lg} if lg else {}
            t.carrying = False
            t.boot_start = True  # the daemon starts it again at the first ticks (ovpn_probe)
        app._ov = ex
        # critic -111 C1: the model on flash is the one the last move saved (the LAN may be on the reserve) - the boot normalises it exactly
        # like the daemon's cmd_boot (ov_prov.boot_model), never by hand
        model = ov_prov.boot_model(copy.deepcopy(model))[0]
        c = model['channels'][0]
        pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
        r = c.get('reserve') or {}
        up = set(x for x in (pv.get('up') or r.get('keep') or []) if x in (r.get('members') or []))
        ex['v1'].idx = ex['v1'].idx or 0
        # the episode goes on across the power cut (its walk memory is restored from flash): _prov_ep is kept
        self.say(self.base, 'POWER-CUT', up=','.join(sorted(up)))
        return st, app, 0, up, model


def run_spec(spec, record=False):
    return Run(spec, record).run()


def norm(x):
    if isinstance(x, dict):
        return {k: norm(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [norm(v) for v in x] if x else {}
    if isinstance(x, float) and x == int(x):
        return int(x)
    return x


def lua_replay(calls):
    """-> [] | [(index, fn, python out, lua out)] for the first mismatches (the Lua twin replays every recorded call on its own)."""
    # CI a13137-d7a6e8bd: the calls go as JSON lines in a file next to the tests (the CI /tmp is a 128 MB tmpfs) and the Lua driver decodes
    # one at a time - one JSON document of every call took 1.6 GB in Lua and the slot was killed
    d = tempfile.mkdtemp(dir=str(HERE))
    try:
        path = os.path.join(d, 'calls.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for c in calls:
                f.write(json.dumps({'fn': c['fn'], 'args': c['args']}) + '\n')
        r = subprocess.run([LUA, str(HERE / 'ov_driver_prov111.lua'), str(LIBLUA)], input=json.dumps({'op': 'lines', 'file': path}),
                           capture_output=True, text=True, encoding='utf-8', timeout=900)
    finally:
        shutil.rmtree(d, True)
    if r.returncode != 0:
        raise AssertionError('lua failed: rc %s %s %s' % (r.returncode, r.stdout[-2000:], r.stderr[-3000:]))
    lines = r.stdout.splitlines()
    if len(lines) != len(calls):
        raise AssertionError('lua answered %d of %d calls: %s' % (len(lines), len(calls), r.stderr[-2000:]))
    bad = []
    for i, (c, line) in enumerate(zip(calls, lines)):
        lo = json.loads(line)
        lo = lo[0] if lo else None  # cjson encodes {nil} as []
        if norm(c['out']) != norm(lo):
            bad.append((i, c['fn'], c['out'], lo))
            if len(bad) >= 3:
                break
    return bad


def check(test, seeds=None, specs=None, twin=False):
    """the gate: every run of the seeds / named specs keeps every invariant (twin: the Lua twin replays every call of the run)."""
    bad = []
    for spec in (specs or []) + [gen_spec(x) for x in (seeds or [])]:
        r = Run(spec, record=twin).run()
        if r.problems:
            bad.append((spec['seed'], r.problems[:3]))
        if twin and LUA:
            mis = lua_replay(r.calls)
            if mis:
                bad.append((spec['seed'], 'I-TWIN', mis[:1]))
    test.assertEqual(bad, [])
