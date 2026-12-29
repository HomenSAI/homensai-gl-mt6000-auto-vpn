# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""a13-150: a WORLD for the real daemon (py reference): ov_main.App.cmd_boot / cmd_tick, the real OpenVPN executor (ov_ovrun.Tunnel) over a fake
process edge, the real plan (ov_plan.build) applied to the kernel emulator, a synchronous handshake wait that really takes its seconds.
One pair c1 = [t1 WireGuard w1.., v1 OpenVPN v1h1..] of the main provider, the reserve [t3 p1.., v2 v2h1..] with ONE connection.
A server (by its host): dead (no handshake, no login) | hole (handshake / login, no data) | partial (ping, 1 of 6 sites) | noping (only ICMP is
blocked) | captive (its own page and certificate for every address). The site checks go the way they go on a router: the names are resolved through the pair's members and its active tunnel, so with
those dead (or with nodns) a check has only its remembered addresses and the known addresses (dnsany: any live tunnel resolves). Received bytes are counted per peer.
Sim.calls: every call of the decision functions with its result, for the Lua twin (test_ov_fix150 replays them)."""
import copy
import json
import os
import random
import re
import shutil
import tempfile

import ov_codes
import ov_ctl
import ov_dns
import ov_emu
import ov_exec
import ov_judge
import ov_model
import ov_ovrun
import ov_plan
import ov_provctl
import ov_sitesim
import ov_stateful111 as sf
import test_ov_provtick111 as PT

C = ov_codes.code
KEYS = {k: v['key'] for k, v in ov_codes.CODES.items()}
TABLE = 5201
CACHED = re.compile(r"\*\) ip='([0-9.]*)'")
ADDR = re.compile(r'https://([0-9.]+)/')
REPLAY = (('ov_provctl', 'decide_providers'), ('ov_ctl', 'hold_track'))


class IO:
    """the process edge of one OpenVPN tunnel"""
    def __init__(self, w):
        self.w = w

    def start(self, entry, idx, dev, run_dir):
        p = {'dev': dev, 'host': entry['servers'][idx]['host'], 't0': self.w.t, 'prov': entry.get('provider'), 'up': False, 'id': entry['id']}
        self.w.procs[dev] = p
        self.w.log('LOGIN %s %s' % (entry['id'], p['host']))
        self.w.relink()
        return p, None

    def poll(self, p, seconds):
        w = self.w
        if p['host'] in w.dead or not w.wan or w.t - p['t0'] < 4:
            return 'pending', None
        if w.sessions(p['prov']) > w.maxs.get(p['prov'], 9):
            return 'auth', {'code': C('OWN-OVPN-AUTH-FAILED'), 'session_limit': True}
        p['up'] = True
        return 'up', None

    def wait(self, p, seconds):
        return self.poll(p, seconds)

    def cmd(self, argv):
        if argv[:2] == ['ip', 'route'] and str(TABLE) in argv:
            try:
                self.w.kernel.run(list(argv), None)
            except ov_emu.EmuError:
                pass
        return True

    def stop(self, p):
        d = p['dev']
        if self.w.procs.get(d) is p:
            self.w.procs.pop(d)
            self.w.relink()
        self.w.log('LOGOUT %s' % p['id'])
        return True, 0.2

    def probe(self, dev, target, tries):
        return self.w.ping(dev)

    def reached(self, p):
        return p['host'] not in self.w.dead

    def wan_up(self):
        return bool(self.w.wan)

    def adopt(self, *_a):
        return None, None, 'foreign'

    def sweep_one(self, _r):
        return []

    rp = spawned = lambda self, _x: True
    dead = refused = lambda self, _p: False
    ended = last_words = lambda self, _p: None

    def tick(self, _p, _s):
        return None


class Lines(list):
    w = None

    def append(self, x):
        list.append(self, x if ' # ' in str(x) else '%d %s' % (self.w.t, x))


class World(PT.World):
    def __init__(self, model):
        super().__init__(model)
        self.dead, self.hole, self.partial, self.noping, self.captive = set(), set(), set(), set(), set()
        self.blocked = set()  # addresses that answer nothing through any tunnel (the site addresses, 1.1.1.1 ...)
        self.nodns = False
        self.dnsany = False  # the names are resolved through any live tunnel (not only the main provider's): see NAMES in test_ov_fix150
        self.loss, self.slow, self.rnd = 0.0, False, random.Random(150)  # both ways, per packet | every reply comes after the check gave up
        self.lan_bytes = 5000  # received between two kernel reads through a tunnel that carries (0 = an idle LAN)
        self.lines = Lines()
        self.lines.w = self
        self.procs, self.maxs, self.hs, self.rx = {}, {'proton': 1}, {}, {}
        self.events, self.sim, self.stall = [], None, 0
        self.busy = 0  # a13-151: s of a tick's own work while it waits for a handshake (the MT3000: a tick of 15-16 s with a wait of 10)
        self.lossy = {}  # a13-151: {server host: the loss through it}
        self.provh = {s['host']: s['provider'] for s in model['servers']}

    def adv(self, sec):
        for _ in range(int(sec)):
            self.t += 1
            for e in [e for e in self.events if e[0] <= self.t]:
                self.events.remove(e)
                e[1]()
            if self.sim is not None:
                self.sim.watch()

    def log(self, x):
        self.lines.append('%d # %s' % (self.t, x))

    def obs(self):
        ov = {d: self.kernel.links.pop(d) for d in list(self.kernel.links) if d.startswith('ovo')}
        try:
            return super().obs()
        finally:
            self.kernel.links.update(ov)

    def relink(self):
        k = self.kernel
        for d in [d for d in k.links if d.startswith('ovo') and d not in self.procs]:
            k.links.pop(d)
            k.peers.pop(d, None)
            for t in [t for t, x in k.routes.items() if x == d]:
                del k.routes[t]
        for d in self.procs:
            k.links.setdefault(d, {'identity': None, 'address': [], 'mtu': 1500, 'up': True})
            k.peers.setdefault(d, {})

    def host_of(self, dev):
        p = self.procs.get(dev)
        if p is not None:
            return p['host'] if p['up'] else None
        link = self.kernel.links.get(dev)
        if not link or not link['up']:
            return None
        return next((x['host'] for x in (self.kernel.peers.get(dev) or {}).values() if x['allowed']), None)

    def shakes(self, dev):
        h = self.host_of(dev)
        return bool(self.wan and h and h not in self.dead)

    def passes(self, dev):
        return self.shakes(dev) and self.host_of(dev) not in self.hole

    def got(self, dev, n):
        k = (dev, self.host_of(dev))
        self.rx[k] = self.rx.get(k, 1000) + n

    def reply(self, dev, n, tries=1):
        """an exchange through the tunnel: n bytes come back (counted) -> it came in time"""
        if not self.passes(dev) or not any(self.rnd.random() < (1 - self.lossy.get(self.host_of(dev), self.loss)) ** 2 for _ in range(tries)):
            return False
        self.got(dev, n)
        return not self.slow

    tcp = False  # a13-153: True = pages and addresses open like real TCP under packet loss (the night of 24.12), not in one lucky exchange

    def fetch(self, dev, n, tls=False, sec=3.0):
        """one page over TCP through the tunnel within `sec` s: every packet is lost by itself both ways, lost ones are sent again (SYN 1, 2 s;
        data 0.25 s doubling); a TLS server's first answer is three packets"""
        if not self.tcp or not self.passes(dev):
            return self.reply(dev, n, 2)
        p, t = self.lossy.get(self.host_of(dev), self.loss), 0.05

        def leg(rto, packs=1):
            left, w = packs, 0.0
            while w < sec:
                left = sum(1 for _ in range(left) if self.rnd.random() < p)
                if not left:
                    return w
                w, rto = w + rto, rto * 2
            return sec
        for up, down, rto in [(1, 1, 1.0)] + ([(1, 3, 0.25), (1, 1, 0.25)] if tls else [(1, 1, 0.25)]):
            t += leg(rto, up) + leg(rto, down)
            if t >= sec:
                return False
        self.got(dev, n)
        return not self.slow

    def ping(self, dev):
        return any([self.host_of(dev) not in self.noping and self.reply(dev, 128) for _ in range(2)])  # two targets

    answers = passes

    def sites(self, dev):
        return self.passes(dev) and self.host_of(dev) not in self.partial

    def sessions(self, prov):
        return sum(1 for p in self.procs.values() if p['prov'] == prov) + sum(
            1 for d in self.kernel.links if d.startswith('ovw')
            and any(x['allowed'] and self.provh.get(x['host']) == prov for x in (self.kernel.peers.get(d) or {}).values()))

    def handshakes(self):
        out = {}
        for d in [d for d in self.kernel.links if d.startswith('ovw')]:
            for pub, x in (self.kernel.peers.get(d) or {}).items():
                k = (d, x['host'])
                if x['allowed'] and x['host'] not in self.dead and self.wan and self.t - self.hs.get(k, -999) >= (
                        15 if x['host'] in self.hole else 120):  # no data back: WireGuard shakes hands anew every ~15 s
                    self.hs[k] = self.t
                    self.got(d, 92)
                out.setdefault(d, {})[pub] = int(1.8e9 + self.hs[k]) if k in self.hs else 0
        return out

    def transfer(self):
        out = {}
        for d in [d for d in self.kernel.links if d.startswith('ovw')]:
            for pub, x in (self.kernel.peers.get(d) or {}).items():
                if x['allowed'] and self.passes(d) and d == self.route() and self.lan_bytes:
                    self.got(d, self.lan_bytes)
                out.setdefault(d, {})[pub] = (self.rx.get((d, x['host']), 1000), int(self.t))
        return out

    def dns_devs(self):
        """the devices the module DNS asks through (ov_dns.pair_devs: the pair's members and its active one)"""
        if self.dnsany:
            return [d for d in self.kernel.links if d[:3] in ('ovw', 'ovo')]
        return ov_dns.pair_devs(self.sim.app.model() if self.sim is not None else self.model, {k: v['dev'] for k, v in self.byid().items()})

    def byid(self):
        return {p['id']: p for p in self.procs.values()}

    def check(self, stdin):
        """the background site check (ov_judge.web_script) as a router answers it -> True when stdin is one"""
        text = stdin if isinstance(stdin, str) else ''
        m, d = ov_sitesim.PATH.search(text), ov_sitesim.DEV.search(text)
        if m is None or d is None or m.group(1) != m.group(2):
            return False
        dev, out = d.group(1), []
        want = {s[0]: s[2] for s in ov_judge.SITES}
        for part in text.split('( reply=')[1:]:
            h = next(x for x in ov_sitesim.HOST.findall(part) if x in want)
            ip = '203.0.113.%d' % (1 + list(want).index(h))  # each site has one address
            dns = not self.nodns and any([self.reply(x, 150) for x in self.dns_devs()])
            asked = ip if dns else CACHED.search(part).group(1)
            ok = bool(asked) and asked == ip and ip not in self.blocked and (self.tcp or self.reply(dev, 60, 2)) and (
                self.sites(dev) or h == ov_judge.SITES[0][0]) and self.fetch(dev, 1500)
            if ok and self.host_of(dev) in self.captive:
                out.append('W %s %s' % (h, 'body' if dns else 'dns'))
                continue
            if ok:
                out.append('D %s %s 300' % (h, ip) if dns else 'H ' + h)
            out.append('W %s %s' % (h, want[h] if ok else ('000' if dns else 'dns')))
        for ip in ADDR.findall(text):
            ok = ip not in self.blocked and self.fetch(dev, 400, tls=True)
            out.append('A %s %d' % (ip, (60 if self.host_of(dev) in self.captive else 0) if ok else 28))
        with open(m.group(1), 'w') as f:
            f.write('\n'.join(out) + '\n')
        return True


def make(w, conf, ram, settings):
    app = PT.make_app(w, conf, ram)
    run0 = app.ctx.run

    def run(argv, stdin=None, timeout=None, max_out=None):
        if list(argv) == ['sh', '-s']:
            if 'X-Pad:' not in str(stdin or ''):  # a13-162: the big packet check is not a site check of this world (test_ov_fix162 has its own)
                w.check(stdin)
            return 0, '', ''
        return run0(argv, stdin, timeout, max_out)
    app.ctx.run = run
    del app.ovpn_probe  # the real executor
    app.settings.update(settings)
    app.ovpn_caps = lambda fresh=False: {'launch': 'mgmt', 'run': True, 'mgmt': True, 'why': None, 'version': '2.6'}
    app.kernel = lambda model: {'code': C('OWN-PLAN-NOOP'), 'observed': w.obs(), 'handshakes': w.handshakes(), 'transfer': w.transfer()}

    def restart(m, tid, a):  # like App.restart: a device that is gone from the kernel (a rolled back boot) is built by the full plan
        dev = next(t['dev'] for t in m['tunnels'] if t['id'] == tid)
        if dev not in w.kernel.links:
            app.converge(m, app.want(m), 'restart', async_devs=ov_model.others_async(m, tid) + ([dev] if a else []))
        return 'pending' if a else w.passes(dev)
    app.restart = restart

    def probe_many(items):
        got = {tid: w.ping(dev) for tid, dev, _t, _g in items}
        return {tid: {'ok': ok, 'rtt': 20.0 if ok else None} for tid, ok in got.items()}
    app.probe_many = probe_many

    def converge(model, desired, kind='apply', fail_closed=True, async_devs=None, hs=None, ready_add=None):
        w.relink()
        plan = ov_plan.build(desired, w.obs(), fail_closed)
        saved, waited, bad = copy.deepcopy(w.kernel), [], None
        ready = list(app._ready or []) + list(ready_add or [])
        for s in plan['steps']:
            if s['kind'] == 'wait':
                d = s.get('dev')
                if s.get('wait') != 'handshake':
                    continue
                if d in (async_devs or []):
                    waited.append([d, 0, None])
                    continue
                ph = ((w.kernel.peers.get(d) or {}).get(s.get('peer')) or {}).get('host')
                if (d in ready and not (w.busy and ph in w.dead)) or (w.wan and ph is not None and ph not in w.dead):
                    waited.append([d, 0.1, True, None])
                    continue
                sec = hs or app.settings['handshake_wait']
                w.stall += sec
                w.adv(sec + w.busy)
                waited.append([d, sec, False, C('OWN-HS-SILENT')])
                if s.get('required') is not False:
                    bad = d
                    break
                continue
            w.kernel.run(s['argv'], s.get('stdin'), plan['texts'].get(s['stdin']) if s.get('stdin') else None)
        if bad is not None:
            w.kernel = saved
            w.relink()
            return {'code': C('OWN-PLAN-NOOP'), 'phase': 'ROLLED-BACK', 'failed': None, 'waited': waited, 'steps': len(plan['steps']), 'conntrack': []}
        app._commit_state(desired)
        return {'code': plan['code'], 'phase': 'COMMITTED', 'failed': None, 'waited': waited, 'steps': len(plan['steps']), 'conntrack': []}
    app.converge = converge
    mem = {'t': -99, 'i': 0}
    srv = {s['id']: s['host'] for s in w.model['servers']}

    def step(model, st, act, wan, facts, now, cfg):  # the continuous test: 4 servers per 6 s, a handshake = an answer
        cd = ov_ctl.test_cands(model, st, now, cfg, facts) if settings.get('test') == 'on' and wan is not False and now - mem['t'] >= 6 else []
        if cd:
            mem['t'] = now
            for k in range(min(4, len(cd))):
                sid = cd[(mem['i'] + k) % len(cd)][1]
                st = ov_ctl.warm_note(st, sid, bool(w.wan and srv.get(sid) not in w.dead), now, cfg)
            mem['i'] += 4
        return st
    app.test_step = step
    app.settings['test'] = settings.get('test', 'off')
    return app


class Sim:
    """n / m = WireGuard servers / OpenVPN hosts of the main provider, r / q = of the reserve; countries {server or profile: country};
    warm = s until the scenario starts (the way of a boot: every member checked)"""
    def __init__(self, n=3, m=2, r=2, q=1, settings=None, hold=None, countries=None, model_fix=None, warm=100, record=False, dnsany=False, dead=()):
        self.d = tempfile.mkdtemp(prefix='w150-')
        self.conf, self.ram = self.d + '/conf', self.d + '/ram'
        os.makedirs(self.conf)
        os.makedirs(self.ram)
        md, cs = sf.model_two(n, m, r, q), countries or {}
        for s in md['servers']:
            s['country'] = cs.get(s['id'], s['country'])
        for e in md['openvpn']:
            for i, h in enumerate(e['servers']):
                h['id'], h['country'] = '%sh%d' % (e['id'], i + 1), cs.get(e['id'], 'de' if e['id'] == 'v1' else 'us')
        if hold:
            md['channels'][0]['hold'] = hold
        if model_fix:
            model_fix(md)
        self.set = dict({'bridge': 'on', 'test': 'off', 'hold_gl': False}, **(settings or {}))
        ov_exec.write_json(self.conf + '/model.json', md, sync=False)
        ov_exec.write_json(self.conf + '/settings.json', self.set, sync=False)
        w = self.w = World(md)
        w.model, w.sim, w.dnsany = md, None, dnsany
        real = self._real = ov_ovrun.Tunnel

        class Tun(real):
            def __init__(self, *a, **k):
                k.pop('io', None)
                a = list(a)
                a[3] = '/var/run/homensai-ov/ovpn'
                real.__init__(self, *a, io=IO(w), **k)
        ov_ovrun.Tunnel = Tun
        self.hosts = {s['id']: s['host'] for s in md['servers']}
        for e in md['openvpn']:
            self.hosts.update({h['id']: h['host'] for h in e['servers']})
        self.calls, self.probs, self.dark, self.d0, self._mods = [], [], [], None, []
        self.app = make(w, self.conf, self.ram, self.set)
        self.kill(*dead)  # already dead at the boot
        self.app.cmd_boot()
        if record:
            for mod, fn in ((ov_provctl, 'decide_providers'), (ov_ctl, 'hold_track')):
                self._mods.append((mod, fn, getattr(mod, fn)))
                setattr(mod, fn, self.spy(mod.__name__ + '.' + fn, getattr(mod, fn)))
        w.sim = self
        self.tick(warm)
        self.n0, self.t0 = len(w.lines), w.t
        del self.calls[:], self.dark[:]

    def spy(self, name, fn):
        def run(*a, **k):
            args = json.loads(json.dumps(a))
            out = fn(*a, **k)
            act = out[0] if isinstance(out, tuple) else None
            if not isinstance(act, dict) or act.get('do') != 'none' or int(self.w.t) % 5 == 0:
                self.calls.append({'fn': name, 'args': args, 'out': json.loads(json.dumps(out))})
            return out
        return run

    def restart(self):
        """a13-151: the daemon was killed and started again: its memory is gone, its files stay"""
        self.app = make(self.w, self.conf, self.ram, self.set)
        self.app.cmd_boot()

    def end(self):
        ov_ovrun.Tunnel = self._real
        for mod, fn, f in self._mods:
            setattr(mod, fn, f)
        shutil.rmtree(self.d, True)

    def ids(self, *kinds):
        return {h for i, h in self.hosts.items() if any(i.startswith(k) for k in kinds)}

    def kill(self, *kinds):
        self.w.dead |= self.ids(*kinds)

    def up(self, *kinds):
        self.w.dead -= self.ids(*kinds)

    def saved(self):
        return ov_exec.read_json(self.conf + '/model.json')

    def st(self):
        return ov_exec.read_json(self.ram + '/ctl.json') or {}

    def on(self):
        """the server the LAN goes through (None: it stands on the kill switch)"""
        h = self.w.host_of(self.w.route()) if self.w.route() else None
        return next((i for i, x in self.hosts.items() if x == h), None)

    def lan(self):
        d = self.w.route()
        return bool(d and self.w.passes(d))

    def tick(self, n=1, until=None):
        """n daemon ticks of 1 s -> s since the call when until() became true | None"""
        t0 = self.w.t
        while self.w.t - t0 < n:
            self.w.adv(1)
            self.app.cmd_tick()
            bad = self.w.kernel.check()
            if bad:
                self.probs.append((self.w.t, 'KERNEL', bad))
            if TABLE not in self.w.kernel.blackholes:
                self.probs.append((self.w.t, 'NO-BLACKHOLE'))
            for p, mx in self.w.maxs.items():
                if self.w.sessions(p) > mx:
                    self.probs.append((self.w.t, 'SESSIONS', p, self.w.sessions(p)))
            self.watch()
            if until is not None and until():
                return int(self.w.t - t0)
        return None

    def watch(self):
        if not self.lan():
            if self.d0 is None:
                self.d0 = self.w.t
        elif self.d0 is not None:
            self.dark.append((int(self.d0), int(self.w.t - self.d0)))
            self.d0 = None

    def said(self, key, tid=None):
        """[s after the scenario's start] of the lines with this code key (of one tunnel)"""
        c = C(key) + ' '
        return [int(float(x.split()[0]) - self.t0) for x in self.w.lines[self.n0:] if c in x + ' ' and (tid is None or 'tunnel=%s ' % tid in x + ' ')]

    def journal(self):
        return [re.sub(r'VPN-OWN-\d+', lambda m: KEYS.get(m.group(0), m.group(0)), re.sub(r' numeric=\S+', '', str(x))) for x in self.w.lines[self.n0:]]
