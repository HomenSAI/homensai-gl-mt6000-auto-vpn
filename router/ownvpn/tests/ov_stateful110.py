# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, a12-110 test methods #2 / #3 / #10 (TEST-METHODS-RESEARCH-110): a STATEFUL random test of the pair controller.
Tests only. Hypothesis is not in the gate image (homensai-vpn-python39:local) and the gate has no network, so this is a small seeded
generator with its own shrinking (ddmin over the event list): the same seed always gives the same run.

One run = the REAL ov_ctl.decide / after / start_pending / resolve_pending / prune, the REAL OpenVPN executor policy (ov_ovprof.pick,
ov_ovpn.may_try / started / soft_failed / connected, ov_main.App.ovpn_ep / ovpn_waits), the REAL walk memory on flash at a power cut
(ov_persist.snapshot / file / restore, the executor's host memory) and the REAL transition stopwatch (ov_trans.feed / observe), driven
one tick = 1 s over a random sequence of events: a WireGuard server dies / answers again, an OpenVPN host dies / answers again, the WAN
goes down / up, the owner takes a spare WireGuard server away, the bridge setting is toggled, the power is cut (a new boot: the RAM is
lost, the walk memory comes back from flash). The run writes the journal the product would write (the codes of ov_main: 012 / 290 /
034 / 175 / 159 / 054 / 060 / 061 / 203) and every invariant is judged on it by trace_conform.py (the same checker as for the stand's
real journals) plus direct invariants:
  I-NODIRECT  the channel is never handed to the WAN / GL (act do='gl-restore' with the default all_dead='killswitch') and its
              carrier is always one of its own tunnels (the kill switch holds the LAN when nothing answers)
  I-GONE      a server the owner took away is never attempted again
  I-ROUND     (a12-110, the owner's golden rule «every server of the protocol once, THEN the other protocol; a new round only when every
              server of BOTH protocols was tried»): with every member dead, no LATER round of the WireGuard member t1 (a server already
              tried in its walk again, a restart) while the dead OpenVPN member v1 has an untried host (the executor's ovpn_next, or one
              that only waits for its pacing) - found by the -110 mutation tests (WireGuard's 2nd round interleaved with the OpenVPN walk);
              (a12-111: with the bridge ON and the test off it fires on the bridge's revival probe - F5, open, owner decision)
  I-PROBE     (a12-111 F5, owner 01.12 option A) a bridge probe (a tried WireGuard server again while the OpenVPN walk waits for its
              pacing) only with the bridge on and the test off, at most one per OpenVPN gap; it is no later round (I-ROUND skips it)
  I-ONCE      (a12-111 F7, G9) the walk end VPN-OWN-159 why=... of the OpenVPN member v1 is said once per failure episode - also across a
              power cut (the episode's start moves with the restore's clock shift: the harness moves the said one with it)
  TEST        (a12-110, owner 30.11 ~16:30: the continuous test while every member is dead) spec 'test': 'on' runs the REAL
              ov_main.App.test_step on a fake command runner: the throw-away interface's peers answer their handshake at WireGuard's
              initiation times (the link up + every 5 s) when the server is alive and the WAN is up; every answer / stop / start is a
              journal line (VPN-OWN-540..542); self.recover = [(the time the path came back, seconds until the channel carried)]
  I-TWIN      (differential, #3) the Lua twin replays every controller call of the run on its own state: the same action and the
              same state after every call (ov_driver_stateful110.lua)
  I-OUTAGE    (a12-112, owner 30.11 ~18:55 «не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы
              живые»; the bridge on): the LAN is never dark (WAN-up seconds; a power cut restarts the clock with the boot) for more than
              outage_max s and then still OUTAGE_SLACK s while a server of the channel is KNOWN alive - the other member answers its
              probe, or a WireGuard server that really is alive answered a check (the continuous test / the event 'warm' = the background
              check) within walk_fresh s and did not fail after it. self.outl keeps (t, WAN up, bridge on, carried, some server really alive) per tick:
              the measured outage with live servers (outages())
  the golden rule (G-WG / G-OV / P-ORDER / B-*), the 203 records (T-*) - trace_conform rules
a12-111 sessgap: the executor's process exits are the account's session-gap anchor (ov_ovpn.session_end: the reaped dead carrier, a failed
attempt at its end, a live carrier's break-before-make stop when the gap is on); spec 'ocfg' {'session_gap': N} turns it on - a host change
that waits for it is a wait like the product's (065 live=wait code=VPN-OWN-586, no after()); gap 0 = the runs of before, seed for seed
Metamorphic relations (#10): permuting the server list order keeps the SET of tried servers of the first walk; renaming every server
id changes nothing but the names; bridge on vs off keeps the order of the WireGuard walk of a WireGuard carrier."""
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
import ov_trans  # noqa: E402
import trace_conform  # noqa: E402

C = ov_codes.code
LUA = shutil.which('lua5.1')
ATTEMPT, WG_SILENT = 10, 6
OCFG = {'login_gap': 15, 'unclean_pause': 15}  # shorter account pacing: more walk per simulated minute (the rules are the same)
NIGHTLY = os.environ.get('HS_TEST_NIGHTLY') == '1'
# a12-110 stage 2 (golden-rule hunt, test_ov_golden110): events of the spec added to the vocabulary, never drawn by gen_spec (so the seeds
# of the stateful / twin tests stay what they were): order / cfg (an owner's setting changed), add (the owner adds a WireGuard server),
# gone_now (the owner removes a server even under the carrier), ov_refuse / ov_accept (the provider refuses the login of OpenVPN host i:
# AUTH_FAILED -> the account pause of ov_ovpn.auth_failed)
EXTRA_EVENTS = ('order', 'cfg', 'add', 'gone_now', 'ov_refuse', 'ov_accept', 'warm')
# a12-112 outage: 'warm' [sid, ok] = the background check of the spare WireGuard servers answered (ok True) / stayed silent (False) for
# server sid (ov_ctl.warm_note; never drawn by gen_spec). OUTAGE_MAX = the product default of outage_max (ov_main.SETTINGS); OUTAGE_SLACK =
# the guard's own steps after the limit: its fresh change (1 tick), the member's answer and the bridge move (1-2 ticks, an OpenVPN attempt
# of the harness runs ATTEMPT s without a tick)
OUTAGE_MAX = ov_main.SETTINGS['outage_max']
OUTAGE_SLACK = 2 * ATTEMPT + 10
WALK_FRESH = ov_main.SETTINGS['walk_fresh']
EVENT_KINDS = ('wg_dead', 'wg_alive', 'ov_dead', 'ov_alive', 'wan_down', 'gone', 'bridge', 'powercut', 'wg_all', 'ov_all')


def model_pair(n, ids=None):
    """the pair c1 = t1 (WireGuard, n servers) + v1 (OpenVPN); ids = the server ids in list order (metamorphic relations)"""
    ids = ids or ['s%d' % i for i in range(1, n + 1)]
    servers = [{'id': sid, 'host': '10.9.0.%d' % (i + 1), 'port': 51820, 'usable': True, 'country': 'de', 'identity': 'i1',
                'pub': 'P%d' % (i + 1), 'keepalive': 25} for i, sid in enumerate(ids)]
    return {'identities': [{'id': 'i1', 'address': ['10.66.0.2/32'], 'mtu': 1420}], 'servers': servers,
            'tunnels': [{'id': 't1', 'dev': 'ovw1', 'kind': 'wg', 'servers': list(ids), 'active': ids[0], 'identity': 'i1',
                         'countries': ['de']}],
            'openvpn': [{'id': 'v1', 'kind': 'ovpn', 'dev': 'ovo1'}],
            'channels': [{'id': 'c1', 'role': 'pair', 'members': ['t1', 'v1'], 'active': 't1', 'primary': 't1', 'prio': 5290,
                          'table': 5201}]}


class _T:
    """the OpenVPN executor of v1 as ov_main keeps it (entry, idx, st, cfg, ep)"""
    def __init__(self, entry, cfg):
        self.entry, self.idx, self.st, self.cfg, self.ep = entry, 0, {}, cfg, None


def gen_spec(seed, n=None, m=None, ticks=None, nev=None):
    """a random scenario from the seed: {seed, n, m, ticks, bridge, carrier, events: [[t, kind, arg]]}"""
    r = random.Random(seed)
    n = n or r.randint(3, 6)
    m = m or r.randint(2, 4)
    ticks = ticks or (900 if not NIGHTLY else r.choice((900, 1500, 2400)))
    nev = nev if nev is not None else r.randint(4, 12)
    ev = []
    for _ in range(nev):
        t = r.randint(5, ticks - 60)
        k = r.choices(EVENT_KINDS, weights=(6, 4, 4, 3, 1, 1, 1, 1, 2, 2))[0]
        if k in ('wg_dead', 'wg_alive', 'gone'):
            arg = 's%d' % r.randint(1, n)
        elif k in ('ov_dead', 'ov_alive'):
            arg = r.randint(1, m)
        elif k == 'wan_down':
            arg = r.randint(5, 40)  # seconds without the WAN
        elif k == 'bridge':
            arg = r.choice(('on', 'off'))
        elif k in ('wg_all', 'ov_all'):
            arg = r.choice(('dead', 'alive'))  # every server of the protocol at once (an outage of the provider / its return)
        else:
            arg = None
        ev.append([t, k, arg])
    ev.sort(key=lambda x: (x[0], EVENT_KINDS.index(x[1]), str(x[2])))
    out = {'seed': seed, 'n': n, 'm': m, 'ticks': ticks, 'bridge': r.choice(('on', 'off')), 'carrier': r.choice(('t1', 'v1')),
           'events': ev}
    out['test'] = r.choice(('on', 'off'))  # a12-110: the continuous test (the last draw: the earlier values of a seed never change)
    return out


class Run:
    """one run of a spec; .journal (lines), .calls (the controller calls for the Lua replay), .attempts, .problems"""

    def __init__(self, spec, ids=None, record=False):
        self.spec, self.record = spec, record
        self.d = tempfile.mkdtemp(prefix='sf110-')
        self.ids = ids or ['s%d' % i for i in range(1, spec['n'] + 1)]
        self.ren = dict(zip(['s%d' % i for i in range(1, spec['n'] + 1)], self.ids))  # spec name -> the id in this model
        self.journal, self.calls, self.problems, self.attempts = [], [], [], []
        self.gone = set()
        self.refused = set()  # OpenVPN hosts that refuse the login (AUTH_FAILED)
        self.timeline = []  # (t, carrier, carrier_ok, wg_ok, ov_ok) per tick
        self.outl = []  # (t, wan up, bridge on, the carrier answered, some server of the channel alive, a WireGuard one) per tick (I-OUTAGE)
        self.gone_at = {}
        self.probes = set()  # a12-111 F5 (I-PROBE): the OpenVPN gaps that had their bridge probe
        self.said = {}  # a12-111 F7 (I-ONCE): {tid: the walk_ep of the episode whose VPN-OWN-159 why= was said}
        self.known = []  # (key, t, text): the KNOWN product findings this run hit (pinned by test_ov_methods110, reported 30.11)
        self.recover = []  # a12-110: [(t the path came back, seconds until the channel carried again)]
        self.tp = None  # a12-110: the fake test interface {'peers': {pub: sid}, 'up': t | None}
        self.fnow, self.wg_since, self.wan_now, self.batches = 0.0, {}, True, 0
        self.dark, self.dark_last, self.dark_said = None, None, False  # a12-112: the I-OUTAGE clock (WAN-up seconds of a dark LAN)
        self.wan_prev, self.known_t = True, None

    # -- the journal --------------------------------------------------------------------------------------------------------------
    def say(self, t, code, fields):
        self.journal.append('%.3f %s %s' % (t, code, ' '.join('%s=%s' % (k, v) for k, v in fields if v is not None)))
        tr = ov_trans.feed(self.trans, t - self.base, t - self.base, code,
                           [[k, (True if v == 'true' else v)] for k, v in fields if v is not None])
        for rec in tr:
            self.rec203(t, rec)

    def rec203(self, t, rec):
        f = ov_trans.fields(rec)
        self.journal.append('%.3f %s %s' % (t, C('OWN-TRANSITION'), ' '.join('%s=%s' % (k, v) for k, v in f)))

    # -- a controller call (recorded for the Lua twin) ------------------------------------------------------------------------------
    def call(self, fn, *args):
        if self.record:
            self.calls.append({'fn': fn, 'args': json.loads(json.dumps(args))})
        out = getattr(ov_ctl, fn)(*args)
        if self.record:
            self.calls[-1]['out'] = json.loads(json.dumps(out))
        return out

    def run(self):
        try:
            return self._run()
        finally:
            shutil.rmtree(self.d, ignore_errors=True)

    def _new_app(self):
        conf, ram = os.path.join(self.d, 'conf'), os.path.join(self.d, 'ram%d' % self.boot)
        os.makedirs(conf, exist_ok=True)
        os.makedirs(ram, exist_ok=True)
        app = ov_main.App(conf, ram, out=self._app_line)
        app.ctx.run = self._fake_run  # a12-110: only test_step runs commands in this harness (the fake test interface)
        app.ctx.secrets = {'key:i1': 'FAKE-KEY-sf110'}
        app.settings['test'] = self.spec.get('test', 'off')
        self.tp = None
        return app

    def _app_line(self, line):
        """a12-110: a journal line of the App (only test_step says anything here) -> the run's journal on the absolute clock"""
        m = trace_conform.LINE.match('0 ' + (line or '').strip()) if line else None
        if m is not None:
            self.journal.append('%.3f %s%s' % (self.fnow, m.group(2), m.group(3)))

    def _fake_run(self, argv, stdin=None, timeout=None, max_out=None):
        """a12-110: the kernel of the continuous test: a peer of the throw-away interface answers when its server is alive and the WAN
        is up at one of WireGuard's initiations (the link up, then every 5 s) - the answer is read at the first read after it"""
        dev = 'ovwp2'
        if argv[:2] == ['ip', 'link'] and dev in argv:
            if argv[2] == 'add':
                self.tp = {'peers': {}, 'up': None}
            elif argv[2] == 'del':
                self.tp = None
            elif argv[2] == 'set' and argv[-1] == 'up' and self.tp is not None:
                self.tp['up'] = self.fnow
                self.batches += 1
            return 0, '', ''
        if argv[:3] == ['wg', 'set', dev] and 'peer' in argv and self.tp is not None:
            pub = argv[argv.index('peer') + 1]
            self.tp['peers'][pub] = next((s['id'] for s in self.model['servers'] if s['pub'] == pub), None)
            return 0, '', ''
        if argv[:3] == ['wg', 'show', dev]:
            if self.tp is None:
                return 1, '', 'no such device'
            out = []
            for pub, sid in self.tp['peers'].items():
                hs = 0
                if self.tp['up'] is not None and self.wan_now and sid in self.wg_alive_now:
                    last_init = self.tp['up'] + 5 * int((self.fnow - self.tp['up']) // 5)
                    if last_init >= self.wg_since.get(sid, -1e9):
                        hs = 1700000000
                out.append('%s\t%d' % (pub, hs))
            return 0, '\n'.join(out) + '\n', ''
        return 0, '', ''

    def _test(self, app, model, st, act, wan, facts, up, cfg, now_abs):
        """a12-110: the REAL ov_main.App.test_step; its ov_ctl calls (test_cands, warm_note) are recorded for the Lua twin"""
        run = self

        class Rec:
            def __getattr__(self, k):
                return getattr(ov_ctl, k)

            def test_cands(self, *a):
                return run.call('test_cands', *a)

            def warm_note(self, *a):
                return run.call('warm_note', *a)
        self.fnow, self.model = now_abs, model
        keep = ov_main.ov_ctl
        ov_main.ov_ctl = Rec()
        try:
            return app.test_step(model, st, act, None if wan else False, facts, up, cfg)
        finally:
            ov_main.ov_ctl = keep

    def _run(self):
        sp = self.spec
        n, m = sp['n'], sp['m']
        self.ent = ent = {'servers': [{'host': '10.8.0.%d' % i, 'port': 1194, 'proto': 'udp'} for i in range(1, m + 1)]}
        if sp.get('order') == 'list':  # the owner's list mode: the OpenVPN walk takes the hosts after the current one, wrapping (ov_ovprof.candidates)
            ent['mode'] = 'list'
        for i, j in (sp.get('dup') or {}).items():  # {i: j}: profile i is another profile of the SAME host as profile j (1-based)
            ent['servers'][int(i) - 1]['host'] = ent['servers'][j - 1]['host']
        model = self._model(model_pair(n, self.ids), ent)  # a12-111 probe: hook (ov_probe111 names the OpenVPN hosts in the model)
        model['channels'][0]['active'] = sp['carrier']
        st0 = sp.get('start') or 0  # the index (0-based) of the server the carrier stands on at the start (the end of the list = the wrap)
        model['tunnels'][0]['active'] = self.ids[st0 % n]
        cfg = dict({'bridge': sp['bridge'], 'return_primary': 'never', 'test': sp.get('test', 'off'),
                    'outage_max': sp.get('outage_max', OUTAGE_MAX)}, **(sp.get('cfg') or {}))  # a12-112: the product's outage guard
        if sp.get('order'):
            cfg['server_order'] = sp['order']
        self.boot, self.base = 0, 0.0  # base = the absolute time of this boot's uptime 0 (the journal is on the absolute clock)
        app = self._new_app()
        t = _T(ent, dict(OCFG, **(sp.get('ocfg') or {})))  # a12-112: spec 'ocfg' = the executor's own values (e.g. the old 30-min hold)
        t.idx = (st0 % m) if m else None
        app._ov = {'v1': t}
        st, up = {}, 0  # up = the uptime clock of this boot (the controller's `now`)
        self.trans = ov_trans.new()
        self.journal.append('# hs-trace: members_c1=t1,v1 carrier_c1=%s' % sp['carrier'])
        wg_alive = set(self.ids)
        self.wg_alive_now = wg_alive
        back = None  # a12-110: the time the WireGuard path came back during an outage of every member (the recovery clock)
        ov_alive = set(h['host'] for h in ent['servers'])
        wan, wan_back = True, None
        carrying = True  # the OpenVPN process stands on host 0
        ovn, ovep = 0, None  # VPN-OWN-290 n= of the episode (ov_ovrun._attempt)
        evs = sorted(sp['events'], key=lambda x: x[0])
        ei = 0
        last_walk = {}
        while self.base + up < sp['ticks']:
            now_abs = self.base + up
            need = ov_ctl._cfg(cfg)['fails_needed']
            dead_all = all(int((st.get('fails') or {}).get(x) or 0) >= need for x in ('t1', 'v1'))
            returned = None
            while ei < len(evs) and evs[ei][0] <= now_abs:
                _, k, arg = evs[ei]
                ei += 1
                if dead_all and wan and returned is None and (k in ('wg_alive', 'ov_alive') or (k in ('wg_all', 'ov_all') and arg == 'alive')):
                    returned = evs[ei - 1][0]  # a12-110: the recovery clock (self.recover) starts at the return of a server
                if k == 'wg_dead':
                    wg_alive.discard(self.ren.get(arg, arg))
                elif k == 'wg_alive':
                    name = self.ren.get(arg, arg)
                    if name not in wg_alive:
                        self.wg_since[name] = now_abs
                    wg_alive.add(name)
                elif k == 'ov_dead':
                    ov_alive.discard(ent['servers'][arg - 1]['host'])
                elif k == 'ov_alive':
                    ov_alive.add(ent['servers'][arg - 1]['host'])
                elif k == 'order':
                    cfg = dict(cfg, server_order=arg)
                    if arg == 'list':
                        ent['mode'] = 'list'
                    else:
                        ent.pop('mode', None)
                elif k == 'cfg':
                    cfg = dict(cfg, **arg)
                elif k == 'warm':  # a12-112: the background check's verdict of a spare WireGuard server (ov_main.warm_step)
                    st = self.call('warm_note', st, self.ren.get(arg[0], arg[0]), arg[1], up, cfg)
                elif k == 'add':
                    sid = self.ren.get(arg, arg)
                    model = copy.deepcopy(model)
                    nk = len(model['servers']) + 1
                    model['servers'].append({'id': sid, 'host': '10.9.1.%d' % nk, 'port': 51820, 'usable': True, 'country': 'de',
                                             'identity': 'i1', 'pub': 'PX%d' % nk, 'keepalive': 25})
                    model['tunnels'][0]['servers'].append(sid)
                    wg_alive.add(sid)
                    self.gone.discard(sid)  # the owner adds it back
                elif k == 'gone_now':
                    sid = self.ren.get(arg, arg)
                    model = copy.deepcopy(model)
                    model['tunnels'][0]['servers'].remove(sid)
                    self.gone.add(sid)
                    self.gone_at[sid] = now_abs
                elif k == 'ov_refuse':
                    self.refused.add(ent['servers'][arg - 1]['host'])
                elif k == 'ov_accept':
                    self.refused.discard(ent['servers'][arg - 1]['host'])
                elif k == 'wg_all':
                    for x in self.ids:
                        if arg != 'dead' and x not in wg_alive:
                            self.wg_since[x] = now_abs
                    wg_alive = set() if arg == 'dead' else set(self.ids)
                    self.wg_alive_now = wg_alive
                elif k == 'ov_all':
                    ov_alive = set() if arg == 'dead' else set(h['host'] for h in ent['servers'])
                elif k == 'wan_down' and wan:
                    wan, wan_back = False, now_abs + arg
                elif k == 'gone':
                    sid = self.ren.get(arg, arg)
                    tun = model['tunnels'][0]
                    if sid != tun['active'] and sid in tun['servers'] and len(tun['servers']) > 2:
                        model = copy.deepcopy(model)
                        model['tunnels'][0]['servers'].remove(sid)
                        self.gone.add(sid)
                        self.gone_at[sid] = now_abs
                elif k == 'bridge':
                    cfg = dict(cfg, bridge=arg)
                    self.journal.append('%.3f product-settings {"bridge":"%s"}' % (now_abs, arg))
                elif k == 'powercut':
                    st, app, t, up, carrying, ovn = self._powercut(st, app, t, up, cfg)
                    self.dark = None  # a12-112: I-OUTAGE - the boot restarts the dark clock (like the product: the RAM state is lost)
                    ovep = None
                    now_abs = self.base + up
            if not wan and wan_back is not None and now_abs >= wan_back:
                wan, wan_back = True, None
            self.ov_alive_now, self.wan_now, self.carrying_now = ov_alive, wan, carrying  # a12-111 probe: the world the fake helper sees
            tun = model['tunnels'][0]
            host = ent['servers'][t.idx]['host'] if t.idx is not None else None
            ov_ok = wan and carrying and host in ov_alive
            wg_ok = wan and tun['active'] in wg_alive
            probes = {'t1': {'ok': wg_ok}, 'v1': {'ok': ov_ok}}
            self.timeline.append((now_abs, model['channels'][0]['active'], probes[model['channels'][0]['active']]['ok'], wg_ok, ov_ok))
            wglive = bool([x for x in tun['servers'] if x in wg_alive and x not in self.gone])
            live = wglive or bool([h for h in ov_alive if h not in self.refused])
            self.outl.append((now_abs, wan, cfg.get('bridge') == 'on', probes[model['channels'][0]['active']]['ok'], live, wglive))
            self._outage(now_abs, wan, cfg, probes, model, st, wg_alive, up)
            self.wan_now = wan
            carried = probes[model['channels'][0]['active']]['ok']
            if back is None and returned is not None and carried:
                self.recover.append((returned, now_abs - returned))  # the carrier's own server came back: carried at once
                returned = None
            if back is None and returned is not None and not carried:
                back = returned  # a server came back while every member was dead: the clock of the recovery runs from its return
            if back is not None and carried:
                self.recover.append((back, now_abs - back))
                back = None
            app.ovpn_ep(st)
            nxt = self._pick(ent, t, up, None, now_abs)[0]
            w, fr = app.ovpn_waits(up)
            facts = {'ovpn_next': {'v1': nxt is not None}, 'ovpn_wait': w, 'ovpn_fresh': fr, 'ovpn_untried': app.ovpn_untried(up)}
            facts = self._facts(facts, up, now_abs, app, t, ent, cfg)  # a12-111 probe: hook (the fake probe helper's facts)
            if tun['active'] in self.gone:  # a12-110 golden3: the daemon's facts['gone'] (ov_main.own_gone: the member on a removed server)
                facts['gone'] = ['t1']
            # ov_trans: the tick's view BEFORE decide (the carrier answered in this tick?)
            ch = model['channels'][0]
            view = {'wan': 'up' if wan else 'down', 'bridge': (st.get('bridge') or {}).get('from') if isinstance(st.get('bridge'), dict) else None,
                    'channels': {'c1': {'carrier': ch['active'], 'members': ['t1', 'v1'], 'ok': probes[ch['active']]['ok']}},
                    'tunnels': {'t1': {'server': tun['active'], 'proto': 'wg'},
                                'v1': {'server': 'h%d' % (t.idx + 1) if t.idx is not None else None, 'proto': 'ovpn'}}}
            for rec in ov_trans.observe(self.trans, up, view):
                self.rec203(now_abs, rec)
            br0 = (st.get('bridge') or {}).get('from') if isinstance(st.get('bridge'), dict) else None
            j0 = len(self.journal)
            act, st = self.call('decide', model, st, probes, up, cfg, None if wan else False, facts)
            self._decided(act, st, facts, up, now_abs)  # a12-111 probe: hook (the controller's ovprobe_req)
            if act.get('code') == C('OWN-WAN-DOWN') and not getattr(self, '_wan_said', False):
                self._wan_said = True
                self.say(now_abs, C('OWN-WAN-DOWN'), [('rule', 'wan_down_no_verdict')])
            elif wan and getattr(self, '_wan_said', False):
                self._wan_said = False
                self.say(now_abs, C('OWN-WAN-BACK'), [('channel', 'c1')])
            for dn in act.get('dead_now') or []:
                self.say(now_abs, dn['code'], [('tunnel', dn['tunnel'])])
            # I-NODIRECT
            if act.get('do') == 'gl-restore':
                self.problems.append(('I-NODIRECT', now_abs, 'decide hands the LAN to GL (gl-restore) with all_dead=killswitch'))
            dt = 1
            do = act['do']
            if do == 'switch':
                st = self.call('after', st, act, True, up, cfg)
                frm = model['channels'][0]['active']
                model = ov_model.switch_member(model, act['channel'], act['tunnel'])[0]
                b = act.get('bridge')
                code = C('OWN-BRIDGE') if b == 'start' else C('OWN-CHANNEL-SWITCH')
                self.say(now_abs, code, [('channel', act['channel']), ('to', act['tunnel']), ('from', frm), ('phase', 'COMMITTED'),
                                         ('bridge', b if b in ('start', 'back') else None)])
            elif do in ('server', 'restart') and act.get('tunnel') == 'v1':
                app.ovpn_ep(st)  # ov_main 4698 (R82-06): the episode decide just opened counts for this very change
                stopped = False
                if carrying and not ov_ok:
                    t.st = O.soft_failed(t.st, ent['servers'][t.idx]['host'], up, t.cfg, {'wan_up': wan})[0]
                    carrying = False
                    t.st = O.session_end(t.st, up)  # a12-111 sessgap: the dead carrier's process is reaped now (ov_ovrun Tunnel._reap)
                elif carrying and O.session_wait(t.cfg) > 0:
                    # a12-111 sessgap: a change of a live carrier is break-before-make - its process exits before the next login
                    t.st = O.session_end(t.st, up)
                    stopped = True
                idx, _pc, pwhy = self._pick(ent, t, up, act, now_abs)  # a12-111 probe: hook (= P.pick with the epf facts)
                sgw = [x for x in pwhy or [] if x.get('code') == C('OWN-OVPN-SESSION-GAP') and isinstance(x.get('at'), (int, float))] \
                    if idx is None else []
                if stopped and idx is None:
                    carrying = False  # the old process is gone (product: Tunnel._run stop step, then the start waits)
                if sgw:
                    # a12-111 sessgap: like the product (Tunnel.switch -> {'wait': True}; ov_main.ovpn_action says 065 live=wait and calls no
                    # after(): nobody failed) - the facts of the next ticks name the wait (ovpn_wait VPN-OWN-586, ovpn_fresh)
                    self.say(now_abs, C('OWN-SERVER-CHANGE'), [('tunnel', 'v1'), ('live', 'wait'), ('ovpn', 'true'),
                                                               ('code', C('OWN-OVPN-SESSION-GAP'))])
                elif idx is None:
                    st = self.call('after', st, act, False, up, cfg)
                    self.say(now_abs, C('OWN-SERVER-CHANGE'), [('tunnel', 'v1'), ('live', 'wait'), ('ovpn', 'true'),
                                                               ('code', C('OWN-OVPN-NO-CANDIDATE'))])
                else:
                    h = ent['servers'][idx]['host']
                    self.say(now_abs, C('OWN-SERVER-CHANGE'), [('tunnel', 'v1'), ('live', 'pending'), ('ovpn', 'true'), ('async', 'true')])
                    O.may_try(t.st, h, up, t.cfg, {'ev': [], 'ep': t.ep, 'testing': getattr(t, 'testing', False) is True})
                    t.st = O.started(t.st, up, t.cfg)
                    st = self.call('start_pending', st, act, up, cfg)
                    t.idx = idx
                    ok = wan and h in ov_alive and h not in self.refused
                    if ok:
                        t.st = O.connected(t.st, h)
                        carrying = True
                    elif wan and h in self.refused:
                        t.st = O.auth_failed(t.st, h, up + ATTEMPT, t.cfg, {})[0]
                        carrying = False
                    else:
                        t.st = O.soft_failed(t.st, h, up + ATTEMPT, t.cfg, {'wan_up': wan})[0]
                        carrying = False
                    if not ok:
                        t.st = O.session_end(t.st, up + ATTEMPT)  # a12-111 sessgap: the failed attempt's process exits at its end
                    self._logged(t, h, ok, up, now_abs)  # a12-111 probe: hook (the key calibration after a real login)
                    st, _ = self.call('resolve_pending', st, 'v1', ok, up + ATTEMPT, cfg)
                    if ovep != t.ep:  # ov_ovrun._attempt: n counts the attempts of the member's current failure episode (Tunnel.ep)
                        ovep, ovn = t.ep, 0
                    ovn += 1
                    self.attempts.append((now_abs, 'v1', h))
                    self.say(now_abs, C('OWN-OVPN-HOST-TRY'), [('addr', '%s:1194/udp' % h), ('n', ovn), ('ok', 'true' if ok else 'false'),
                                                                         ('server', 'h%d' % (idx + 1)), ('tunnel', 'v1')])
                    dt = ATTEMPT
            elif do in ('server', 'restart'):
                if app._test is not None and app._test.get('batch'):
                    # a12-110: like ov_main.run_action - the test's interface goes before a real WireGuard change; a12-112: with the bridge on
                    # only a batch that holds the step's server (ov_main.test_beside)
                    beside, clash = ov_main.test_beside(model, act, True, ov_ctl._cfg(cfg))
                    if not beside or any(clash(x['server']) for x in app._test['batch']):
                        app.test_stop()
                sid = act['server'] if do == 'server' else tun['active']
                if sid in self.gone:
                    self.problems.append(('I-GONE', now_abs, 'server %s attempted after the owner took it away' % sid))
                wv = (w or {}).get('v1') if isinstance(w, dict) else None
                paced = (fr or {}).get('v1') is True and isinstance(wv, list) and len(wv) == 2 and isinstance(wv[1], (int, float)) and \
                    wv[1] > up and ov_ctl.OVPN_WAIT_RULE.get(wv[0]) in ov_ctl.PACE_RULES  # an untried host waiting for its pace
                if act.get('probe'):
                    # a12-111 F5 (owner 01.12, option A): a bridge probe - only with the bridge on and the test off, while the OpenVPN walk
                    # waits for its pacing, at most ONE per OpenVPN gap (the wait's retry_at)
                    key = wv[1] if paced else None
                    if key is None or cfg.get('bridge') != 'on' or sp.get('test') == 'on' or key in self.probes:
                        self.problems.append(('I-PROBE', now_abs, 'bridge probe of t1 (%s) outside its rule (gap %s, seen %s)'
                                              % (sid, key, sorted(self.probes))))
                    self.probes.add(key)
                elif act.get('all_dead') and not act.get('guard') and not act.get('test') and (nxt is not None or paced) and (
                        do == 'restart' or sid in ov_ctl._walk_tried(st, 't1', up, ov_ctl._cfg(cfg))):
                    self.problems.append(('I-ROUND', now_abs, 'a later round of t1 (%s %s, already tried in its walk) while the dead v1 has an '
                                                              'untried host to try now' % (do, sid)))
                if do == 'server':
                    self.attempts.append((now_abs, 't1', sid))
                if act.get('optional') or act.get('fresh') or act.get('async'):
                    if do == 'server':
                        model = ov_model.apply_server(model, 't1', act['server'])
                        self.say(now_abs, C('OWN-SERVER-CHANGE'), [('tunnel', 't1'), ('server', sid), ('phase', 'COMMITTED'), ('async', 'true')])
                    else:
                        self.say(now_abs, C('OWN-TUNNEL-RESTART'), [('tunnel', 't1'), ('live', 'pending'), ('async', 'true')])
                    st = self.call('start_pending', st, act, up, cfg)
                else:
                    ok = wan and sid in wg_alive
                    a2 = act if ok else dict(act, silent=WG_SILENT, diag=C('OWN-HS-SILENT'))
                    st = self.call('after', st, a2, ok, up, cfg)
                    if do == 'server':
                        if ok:
                            model = ov_model.apply_server(model, 't1', act['server'])
                        self.say(now_abs, C('OWN-SERVER-CHANGE'),
                                 [('tunnel', 't1'), ('server', sid), ('phase', 'COMMITTED' if ok else 'ROLLED-BACK'),
                                  ('probe', 'true' if act.get('probe') else None)])
                    else:
                        self.say(now_abs, C('OWN-TUNNEL-RESTART'), [('tunnel', 't1'), ('live', 'true' if ok else 'false')])
                    dt = 1 if ok else WG_SILENT
            for x in act.get('resolved') or []:
                if x.get('tunnel') == 't1' and x.get('ok') is not None:
                    self.say(now_abs, C('OWN-ASYNC-OK') if x['ok'] else C('OWN-ASYNC-FAIL'),
                             [('tunnel', 't1'), ('do', x.get('do')), ('server', x.get('server') or '')])
            for e in st.get('ev') or []:
                if e.get('code') == C('OWN-WALK-DONE') and e.get('tunnel') == 'v1' and e.get('why') and not e.get('bridge'):
                    ep = (st.get('walk_ep') or {}).get('v1')  # I-ONCE (a12-111 F7)
                    if ep is not None and self.said.get('v1') == ep:
                        self.problems.append(('I-ONCE', now_abs, 'VPN-OWN-159 tunnel=v1 why=%s said again in the episode %s' % (e['why'], ep)))
                    self.said['v1'] = ep
                if e.get('code') == C('OWN-OUTAGE-GUARD'):  # a12-112: ov_main.flush_ev says it like every controller event
                    self.say(now_abs, e['code'], [(k, e[k]) for k in ('rule', 'seconds', 'server', 'tunnel')])
                if e.get('code') == C('OWN-WALK-DONE'):
                    self.say(now_abs, e['code'], [('bridge', e.get('bridge')), ('tried', e.get('tried')), ('tunnel', e.get('tunnel')),
                                                    ('why', e.get('why'))])
                    last_walk[e.get('tunnel')] = now_abs
            br1 = (st.get('bridge') or {}).get('from') if isinstance(st.get('bridge'), dict) else None
            if br0 is not None and br1 is None and not any(
                    (' VPN-OWN-034 ' in ln and 'bridge=back' in ln) or (' VPN-OWN-159 ' in ln and 'bridge=end' in ln) or ' VPN-OWN-175 ' in ln
                    for ln in self.journal[j0:]):
                # K110-1: the bridge of the walked member br0 ended with no journal line (ov_ctl: «if not ovpn_known(bf)» - an OpenVPN
                # member's walk end behind the bridge is never said; the code text of 175 promises VPN-OWN-159 bridge=end)
                self.known.append(('K110-1', now_abs, 'the bridge from %s ended without VPN-OWN-159 bridge=end' % br0))
                self.journal.append('%.3f HS-WALK-END tunnel=%s' % (now_abs, br0))
            if sp.get('test') == 'on':
                st = self._test(app, model, st, act, wan, facts, up, cfg, now_abs)
            if self.record:
                self.calls.append({'fn': 'clear_ev'})
            st['ev'] = []
            st = self.call('prune', st, up, cfg)
            ca = model['channels'][0]['active']
            if ca not in ('t1', 'v1'):
                self.problems.append(('I-NODIRECT', now_abs, 'the carrier of c1 is %r' % ca))
            up += dt
        if back is not None:
            self.recover.append((back, None))  # a12-110: the path came back and the channel never carried until the end of the run
        self.final = {'carrier': model['channels'][0]['active'], 'server': model['tunnels'][0]['active']}
        return self

    # -- a12-111 probe hooks (ov_probe111.ProbeRun overrides them; these defaults keep the run of -110 unchanged) -----------------
    def _model(self, model, ent):
        return model

    def _pick(self, ent, t, up, act, now_abs):
        """the executor's next host (ov_ovprof.pick with the member's episode facts); act = the controller's action (None: the fact)"""
        return P.pick(ent, t.idx, t.st, up, t.cfg, ov_main._ovpn_epf(t))

    def _facts(self, facts, up, now_abs, app, t, ent, cfg):
        return facts

    def _decided(self, act, st, facts, up, now_abs):
        return None

    def _logged(self, t, h, ok, up, now_abs):
        return None

    def _outage(self, now_abs, wan, cfg, probes, model, st, wg_alive, up):
        """a12-112 I-OUTAGE (see the header): one tick of the dark clock; a finding once per dark period"""
        ch = model['channels'][0]
        if cfg.get('bridge') != 'on' or probes[ch['active']]['ok']:
            self.dark, self.dark_last, self.dark_said, self.known_t = None, None, False, None
            return
        if self.dark is None:
            self.dark, self.dark_last = 0.0, now_abs
        elif self.dark_last is not None:
            self.dark += min(now_abs - self.dark_last, 10) if self.wan_prev else 0
        self.dark_last, self.wan_prev = now_abs, wan
        if not wan or self.dark_said or self.dark < cfg.get('outage_max', OUTAGE_MAX):
            self.known_t = None
            return
        other = [m for m in ch['members'] if m != ch['active']]
        known = [m for m in other if probes[m]['ok']]
        tun = model['tunnels'][0]
        ok = ((st.get('warm') or {}).get('ok') or {})
        fa = ((st.get('failed_at') or {}).get('t1') or {})
        for x in tun['servers']:
            o = ok.get(x)
            if x != tun['active'] and x in wg_alive and x not in self.gone and isinstance(o, (int, float)) and 0 <= up - o < WALK_FRESH \
                    and not (isinstance(fa.get(x), (int, float)) and fa[x] > o):
                known.append(x)
        if not known:
            self.known_t = None
            return
        if self.known_t is None:
            self.known_t = now_abs  # known alive while dark >= outage_max: the guard (or the test's take) has OUTAGE_SLACK s
        if now_abs - self.known_t >= OUTAGE_SLACK:
            self.dark_said = True
            self.problems.append(('I-OUTAGE', now_abs, 'the LAN dark %.0f s (>= outage_max %s) and %s known alive for %.0f s (> %d)'
                                  % (self.dark, cfg.get('outage_max', OUTAGE_MAX), ','.join(known), now_abs - self.known_t,
                                     OUTAGE_SLACK)))

    def _powercut(self, st, app, t, up, cfg):
        """the power goes: the RAM (ctl.json, the executor) is lost; the boot restores the walk memory from flash"""
        snap = ov_persist.snapshot(st, app._walk_hosts() if t is None else dict(app._walk_hosts(), v1={k: t.st[k] for k in ('soft', 'held')
                                                                                                         if isinstance(t.st.get(k), dict) and t.st[k]}))
        saved = json.loads(json.dumps(ov_persist.file(snap, 'b%d' % self.boot, up, None, False, ov_persist.used(st, up))))
        old_boot, old_now = 'b%d' % self.boot, up
        self.base += up + 20  # 20 s without power; the new boot's uptime starts at 0 ... the module runs from 30 s
        self.boot += 1
        up = 30
        rest, _info = ov_persist.restore(saved, 'b%d' % self.boot, up, None, False, cfg)
        old_ep = st.get('walk_ep') if isinstance(st.get('walk_ep'), dict) else {}
        st = rest['ctl'] if rest else {}
        new_ep = st.get('walk_ep') if isinstance(st.get('walk_ep'), dict) else {}
        for tid in list(self.said):  # I-ONCE (a12-111 F7): the same episode on the new boot's clock
            if tid in old_ep and self.said[tid] == old_ep[tid] and tid in new_ep:
                self.said[tid] = new_ep[tid]
        if self.record:
            self.calls.append({'fn': 'powercut', 'saved': saved, 'old_boot': old_boot, 'old_now': old_now, 'boot': 'b%d' % self.boot,
                               'now': up, 'cfg': cfg})
        app = self._new_app()
        if rest and rest.get('hosts'):
            app._ovhosts = json.loads(json.dumps(rest['hosts']))
        t2 = _T(self.ent, dict(OCFG, **(self.spec.get('ocfg') or {})))
        app._ovhosts_in('v1', t2)
        app._ov = {'v1': t2}
        self.trans = ov_trans.new()
        od, we = st.get('ovdone') or {}, st.get('walk_ep') or {}
        said = ['v1'] if od.get('v1') is not None and od.get('v1') == we.get('v1') else []
        # a12-111 F7: walk_said = the OpenVPN tunnel whose walk end of the restored episode was said before the cut (trace_conform)
        self.journal.append('# power cut: boot b%d at %.3f%s' % (self.boot, self.base + up, ' walk_said=' + ','.join(said) if said else ''))
        self.journal.append('# hs-trace: boot=b%d' % self.boot)  # a12-112: trace_conform starts a new boot segment (like the uptime going back)
        return st, app, t2, up, False, 0


def outages(run, wg_only=False):
    """a12-112: the LAN outages of a run while some server of the channel REALLY is alive and the bridge is on -> [(t0, WAN-up seconds)]
    (a tick's length capped at 10 s: a power cut's gap is no module time). wg_only = only while a WIREGUARD server is alive (one the
    continuous test can find; a live OpenVPN host is found only by a login, at the account's pace)"""
    out, cur, t0 = [], None, None
    tl = run.outl
    for i, (t, wan, br, ok, live, wgl) in enumerate(tl):
        nxt = tl[i + 1][0] if i + 1 < len(tl) else t + 1
        if br and (wgl if wg_only else live) and not ok:
            if cur is None:
                cur, t0 = 0.0, t
            if wan:
                cur += min(nxt - t, 10)
        elif cur is not None:
            out.append((t0, cur))
            cur = None
    if cur is not None:
        out.append((t0, cur))
    return out


def judge(run):
    """-> the findings: the direct invariants + trace_conform over the run's journal (the product's own rules)"""
    out = [{'rule': p[0], 'sev': 'product', 't': p[1], 'msg': p[2], 'lines': []} for p in run.problems]
    found, _ = trace_conform.check_lines('sf110-seed%s' % run.spec.get('seed'), run.journal,
                                         hints={'bridge': run.spec['bridge']})
    return out + found


def run_spec(spec, ids=None, record=False):
    return Run(spec, ids, record).run()


def shrink(spec, fails):
    """ddmin over the events: the smallest event list (and the shortest run) that still fails (`fails(spec) -> bool`)"""
    cur = copy.deepcopy(spec)
    changed = True
    while changed:
        changed = False
        for i in range(len(cur['events'])):
            cand = dict(cur, events=cur['events'][:i] + cur['events'][i + 1:])
            if fails(cand):
                cur, changed = cand, True
                break
    last = max([e[0] for e in cur['events']] + [60])
    for ticks in sorted({min(cur['ticks'], last + x) for x in (120, 300, 600)}):
        cand = dict(cur, ticks=ticks)
        if ticks < cur['ticks'] and fails(cand):
            cur = cand
            break
    return cur


# -- the Lua twin replay (#3 differential) ---------------------------------------------------------------------------------------
def _norm(x):
    """JSON of both twins made comparable: no None / empty containers (Lua cannot tell {} from []), floats rounded, ints as floats"""
    if isinstance(x, dict):
        o = {}
        for k, v in x.items():
            v = _norm(v)
            if v is not None:
                o[str(k)] = v
        return o or None
    if isinstance(x, (list, tuple)):
        o = [_norm(v) for v in x]
        return o or None
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, (int, float)):
        return round(float(x), 6)
    return x


def lua_replay(run):
    """-> None (the twins agree on every call) or the first difference {i, fn, py, lua}"""
    if LUA is None:
        return 'no lua5.1'
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'calls.json')
        with open(path, 'w') as f:
            json.dump({'calls': run.calls}, f)
        r = subprocess.run([LUA, str(HERE / 'ov_driver_stateful110.lua'), str(LIBLUA), path], capture_output=True, text=True,
                           encoding='utf-8', timeout=600, env=dict(os.environ, OV_MAIN_LIB='1'))
    if r.returncode != 0 or not r.stdout.strip():
        raise AssertionError('lua driver: rc=%d %s' % (r.returncode, r.stderr[-1500:]))
    outs = json.loads(r.stdout.strip().splitlines()[-1])
    k = 0
    for i, c in enumerate(run.calls):
        if c['fn'] in ('clear_ev', 'powercut'):
            continue
        lo = outs[k]
        k += 1
        if _norm(c['out']) != _norm(lo):
            return {'i': i, 'fn': c['fn'], 'now': c['args'][3] if c['fn'] == 'decide' else None, 'py': _norm(c['out']), 'lua': _norm(lo)}
    if k != len(outs):
        return {'i': k, 'fn': 'count', 'py': k, 'lua': len(outs)}
    return None

